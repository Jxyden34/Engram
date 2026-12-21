export const navigationGroups = [
  {title:"Library",links:[
    ["/","Overview"],["/memories","Memories"],["/documents","Documents"],
    ["/knowledge","Knowledge graph"],["/timeline","Timeline"],
  ]},
  {title:"Workspace",links:[
    ["/intelligence","Intelligence"],["/projects","Projects"],["/agent","Memory Agent"],["/dreams","Dream Lab"],
  ]},
  {title:"Capture & review",links:[
    ["/imports","Memory Inbox"],["/connectors","Connectors"],["/approvals","Approvals"],["/notifications","Notifications"],
  ]},
  {title:"System",links:[
    ["/system","Health & about"],["/observability","Observability"],
    ["/disaster-recovery","Disaster Recovery"],["/audit","Audit trail"],["/settings","Settings"],
    ["/licence","Licence"],["/team","Team workspace"],["/branding","Company branding"],["/handover","Project handover"],["/setup","Setup wizard"],["/reminders","Reminders"],
  ]},
] as const;

export function isNavigationPage(pathname:string,href:string) {
  return pathname===href || (href!=="/" && pathname.startsWith(href+"/"));
}

export function navigationGroup(pathname:string) {
  return navigationGroups.find(group=>group.links.some(([href])=>isNavigationPage(pathname,href)));
}
