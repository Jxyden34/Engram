import test from 'node:test';
import assert from 'node:assert/strict';
import {filterGraph,layoutGraph,graphBounds,matchesEntity,nodeRadius,eventsForEntity,timelineEventCounts,timelineEventPage,GRAPH_TIMELINE_SAMPLE_LIMIT,graphClusters} from './graph.ts';
const node=(id,type='concept',count=1)=>({id,name:id,entity_type:type,memory_count:count});
const edge=(id,a,b,confidence=.95)=>({id,from_entity_id:a,to_entity_id:b,relation_type:'relates to',confidence});
const graph={nodes:[node('alpha','project'),{...node('beta','server'),aliases:['homelab']},node('gamma','server'),node('isolated')],edges:[edge('a','alpha','beta'),edge('b','beta','gamma',.6),edge('broken','alpha','missing')]};

test('search retains direct neighbours but does not expand transitively or leak missing endpoints',()=>{
 const result=filterGraph(graph,'ALPHA','',0);
 assert.deepEqual(result.nodes.map(n=>n.id),['alpha','beta']);
 assert.deepEqual(result.edges.map(e=>e.id),['a']);
 assert(matchesEntity(graph.nodes[1],'HOMElaB'));
 assert.deepEqual(filterGraph(graph,'homelab','',.7).nodes.map(n=>n.id),['alpha','beta']);
 assert.equal(filterGraph(graph,'unmatched','',0).nodes.length,0);
});

test('type, confidence and focus apply to both ends of every returned relationship',()=>{
 const typed=filterGraph(graph,'','server',.7);
 assert.deepEqual(typed.nodes.map(n=>n.id),['beta','gamma']);
 assert.equal(typed.edges.length,0);
 assert.deepEqual(filterGraph(graph,'','',.7,'beta').nodes.map(n=>n.id),['alpha','beta']);
 assert.deepEqual(filterGraph(graph,'','',0,'isolated').nodes.map(n=>n.id),['isolated']);
 for(const result of [typed,filterGraph(graph,'','',0)]){
  const ids=new Set(result.nodes.map(n=>n.id));
  assert(result.edges.every(e=>ids.has(e.from_entity_id)&&ids.has(e.to_entity_id)));
 }
});

test('layout is stable across response ordering, finite, and fits labels including disconnected nodes',()=>{
 const positions=layoutGraph(graph);
 assert.deepEqual(positions,layoutGraph({nodes:[...graph.nodes].reverse(),edges:[...graph.edges].reverse()}));
 const bounds=graphBounds(graph.nodes,positions);
 for(const p of positions.values()){
  assert(Number.isFinite(p.x)&&Number.isFinite(p.y));
  assert(p.x>=bounds.x+99&&p.x<=bounds.x+bounds.width-99);
  assert(p.y>=bounds.y+64&&p.y<=bounds.y+bounds.height-64);
 }
 assert.deepEqual(layoutGraph({nodes:[],edges:[]}),new Map());
 assert(graphBounds([],new Map()).width>0);
 assert.equal(layoutGraph({nodes:[node('alone')],edges:[edge('self','alone','alone')]}).size,1);
 assert.equal(nodeRadius(node('negative','other',-2)),13);
});

test('the maximum API sample stays separated and linked pairs are pulled together',()=>{
 const nodes=Array.from({length:120},(_,i)=>node(String(i).padStart(3,'0'),'server',i%12));
 const edges=Array.from({length:60},(_,i)=>edge(String(i),nodes[i*2].id,nodes[i*2+1].id));
 const positions=layoutGraph({nodes,edges});
 let closest=Infinity;
 for(let i=0;i<nodes.length;i++)for(let j=i+1;j<nodes.length;j++){
  const a=positions.get(nodes[i].id),b=positions.get(nodes[j].id);
  closest=Math.min(closest,Math.hypot(a.x-b.x,a.y-b.y));
 }
 assert(closest>28,`closest nodes ${closest}`);
 const mean=edges.reduce((sum,e)=>{const a=positions.get(e.from_entity_id),b=positions.get(e.to_entity_id);return sum+Math.hypot(a.x-b.x,a.y-b.y)},0)/edges.length;
 assert(mean<150,`mean linked distance ${mean}`);
});

test('timeline overlay uses explicit project event links, not title substring guesses',()=>{
 const nodes=[{...node('a'),name:'Blackwall',aliases:['Blackwall Host']},{...node('b'),name:'DarkMatter'}];
 const events=[
  {id:'direct',title:'Health check',event_type:'deployment',occurred_at:'2026-11-30T12:00:00Z',entities:[' Blackwall HOST '],source_memory_id:'memory-1'},
  {id:'unrelated',title:'Blackwall appeared in an unrelated title',event_type:'note',entities:['DarkMatter']},
  {id:'exact',title:'Host restarted',event_type:'incident',occurred_at:'2026-11-30T13:00:00Z',entities:['Blackwall']},
  {id:'false-match',title:'Not the same machine',event_type:'note',entities:['Blackwall-Backup']},
 ];
 assert.deepEqual(eventsForEntity(events,nodes[0]).map(x=>x.id),['exact','direct']);
 assert.deepEqual(eventsForEntity(events,nodes[1]).map(x=>x.id),['unrelated']);
 assert.deepEqual([...timelineEventCounts(events,nodes)], [['a',2],['b',1]]);
 assert.deepEqual(eventsForEntity(events,null),[]);
});

test('timeline pages expose every linked event in the bounded sample in stable order',()=>{
 const entity=node('alpha');
 const input=Array.from({length:GRAPH_TIMELINE_SAMPLE_LIMIT},(_,i)=>({
  id:String(i).padStart(3,'0'),
  title:'Event',
  event_type:'note',
  occurred_at: i < 2 ? null : new Date(Date.UTC(2026,11,5,0,i)).toISOString(),
  entities:i===3?['unrelated']:['alpha'],
 })).reverse();
 const events=eventsForEntity(input,entity);
 assert.equal(events.length,GRAPH_TIMELINE_SAMPLE_LIMIT-1);
 assert.equal(events.length,timelineEventCounts(input,[entity]).get(entity.id));
 const first=timelineEventPage(events,0);
 const last=timelineEventPage(events,first.pageCount-1);
 const pageIds=Array.from({length:first.pageCount},(_,i)=>timelineEventPage(events,i).events.map(e=>e.id)).flat();
 assert.deepEqual(pageIds,Array.from({length:GRAPH_TIMELINE_SAMPLE_LIMIT-2},(_,i)=>i+2).reverse()
  .filter(i=>i!==3).concat(0,1).map(i=>String(i).padStart(3,'0')));
 assert.equal(new Set(pageIds).size,events.length);
 assert.deepEqual([first.first,first.last,last.first,last.last],[1,15,196,199]);
 assert.equal(timelineEventPage(events,-2).page,0);
 assert.equal(timelineEventPage(events,999).page,first.pageCount-1);
 assert.deepEqual(timelineEventPage([],1),{events:[],page:0,pageCount:0,total:0,first:0,last:0});
});

test('graph clusters include only connected project-scoped sample nodes',()=>{
 const g={nodes:[node('one','server',4),node('two'),node('three'),node('solo')],edges:[
  edge('e1','one','two'),edge('e2','two','three'),edge('dangling','one','external')
 ]};
 const clusters=graphClusters(g);
 assert.deepEqual(clusters.map(c=>c.entityIds),[['one','three','two'],['solo']]);
 assert.equal(clusters[0].label,'one');
 assert.equal(clusters[0].edgeCount,2);
 assert.deepEqual(graphClusters({nodes:[...g.nodes].reverse(),edges:[...g.edges].reverse()}),clusters);
 const reduced=filterGraph(g,'','',.97);
 assert.equal(graphClusters(reduced).every(c=>c.entityIds.length===1),true);
 assert.deepEqual(graphClusters({nodes:[],edges:[]}),[]);
});

import {arrangeSpace,homeView,project} from './spatial.ts';

test('orbit layout handles missing links, is stable and fits every entity on screen',()=>{
  const layout=arrangeSpace(graph);
  assert.deepEqual(layout,arrangeSpace({...graph,nodes:[...graph.nodes].reverse()}));
  assert.equal(layout.size,graph.nodes.length);
  assert.equal(arrangeSpace({nodes:[],edges:[]}).size,0);
  assert.deepEqual(arrangeSpace({nodes:[node('solo')],edges:[]}).get('solo'),{x:0,y:0,z:0});
  for(const [w,h] of [[280,410],[950,630]]){
    for(const p of layout.values())for(const a of [0,1,3,5]){
      const {x,y,z}=project(p,{...homeView,yaw:a,pitch:a/2},w,h);
      assert(x>=0 && x<w && y>=0 && y<h && Math.abs(z)<=1.00001);
    }
  }
});

test('quarter turn brings depth into view and pan translates projected coordinates',()=>{
  const camera={...homeView,yaw:Math.PI/2};
  const front={x:0,y:0,z:1};
  const start=project(front,homeView,600,600);
  const turned=project(front,camera,600,600);
  assert(turned.x>start.x && Math.abs(turned.z)<.0001);
  const moved=project(front,{...camera,x:-30,y:12},600,600);
  assert.equal(moved.x,turned.x-30);assert.equal(moved.y,turned.y+12);
});

import {buildMap, loadMap} from './graph.ts';


test('one map joins independent batches and includes unlinked memories and late entities',async()=>{
  const items = {
    memories: [{id:'a',title:'Unlinked',entity_ids:[],mine:true},
      {id:'b',title:'Manual',entity_ids:['a','z'],mine:true},
      {id:'other',title:'Shared',entity_ids:['z'],mine:false}],
    entities: [node('a'),node('z','project')],
    relations: [{...edge('e','a','z'),source_memory_id:'b'}, {...edge('other','a','z'),source_memory_id:'other'}],
  };
  const data=await loadMap(async url=>{
    const u=new URL(url,'https://example.org');
    assert.equal(u.searchParams.get('include_archived'),'false');
    const rows=items[u.pathname.split('/').pop()];
    const i=Number(u.searchParams.get('after')||0);
    return {rows:[rows[i]],next:i+1<rows.length?String(i+1):null};
  },false,()=>{});
  const all=buildMap(data,false,'');
  assert.equal(all.nodes.length,5);
  assert.equal(all.edges.length,5);
  assert.equal(all.nodes.find(n=>n.id==='z').memory_count,2);
  assert.deepEqual(filterGraph(all,'Unlinked','',0).nodes.map(n=>n.id),['memory-a']);
  assert.deepEqual(filterGraph(all,'Manual','',0).nodes.map(n=>n.id),['memory-b','a','z']);
  const mine=buildMap(data,true,'');
  assert.equal(mine.nodes.length,4);
  assert.equal(mine.edges.length,3);
  assert.equal(mine.nodes.find(n=>n.id==='z').memory_count,1);
  assert.equal(mine.edges.some(e=>e.id==='other'),false);
  assert.deepEqual(buildMap(data,true,'project').nodes.map(n=>n.id),['memory-b','z']);
  await assert.rejects(loadMap(async()=>({rows:[],next:'same'}),false,()=>{}),/stalled/);
});

test('large map keeps every point in frame and clears the profile at fit zoom',()=>{
  const memories=Array.from({length:10000},(_,i)=>({id:String(i),title:'Note '+i,entity_ids:[],memory_type:'note'}));
  const points=arrangeSpace(buildMap({memories,entities:[],relations:[]},false,''));
  assert.equal(points.size,10000);
  for(const [w,h,hub] of [[280,400,51],[1000,690,65]]){
    for(const p of points.values()){
      const {x,y}=project(p,{...homeView,yaw:.9,pitch:-.33},w,h,hub);
      assert(x>10 && x<w-10 && y>60 && y<h-60);
      assert(Math.hypot(x-w/2,y-h/2)>hub);
    }
  }
});
