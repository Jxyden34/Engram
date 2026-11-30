import assert from 'node:assert/strict';
import test from 'node:test';
import { clearOfflineTimeline, readOfflineTimeline, saveOfflineTimeline } from './timelineCache.ts';

function storage() {
  const values = new Map();
  return {
    values,
    async getItemAsync(key) { return values.get(key) ?? null; },
    async setItemAsync(key, value) { values.set(key, value); },
    async deleteItemAsync(key) { values.delete(key); },
  };
}

const session = { origin: 'https://engram.example', username: 'a', projectId: 'personal', token: 'private' };
const event = (id, description = 'Event text') => ({
  id, title: `Event ${id}`, description, event_type: 'milestone', occurred_at: '2026-11-30T20:00:00Z',
  source_memory_id: 'source-1', entities: ['Engram'],
});

test('offline events cannot leak across server, user or project', async () => {
  const device = storage();
  await saveOfflineTimeline(device, session, [event('one')]);
  assert.deepEqual((await readOfflineTimeline(device, session)).events.map(item => item.id), ['one']);
  for (const change of [{ origin: 'https://other.example' }, { username: 'b' }, { projectId: 'work' }]) {
    const foreign = await readOfflineTimeline(device, { ...session, ...change });
    assert.deepEqual(foreign, { events: [], savedAt: null });
  }
  for (const value of device.values.values()) assert.doesNotMatch(value, /private/);
});

test('offline timeline remains bounded and oversized descriptions are marked excerpts', async () => {
  const device = storage();
  const all = Array.from({ length: 30 }, (_, i) => event(`event-${i}`, '🔥'.repeat(3000)));
  const saved = await saveOfflineTimeline(device, session, all);
  assert.equal(saved.events.length, 20);
  assert.equal(saved.events[0].id, 'event-0');
  assert.match(saved.events[0].description, /offline excerpt/);
  assert.equal(saved.events[0].source_memory_id, 'source-1');
  assert.ok(saved.events.every(item => encodeURIComponent(JSON.stringify(item)).length <= 1800));
  assert.equal((await readOfflineTimeline(device, session)).events.length, 20);
  for (const [key, value] of device.values) if (!key.endsWith('_index')) {
    assert.ok(encodeURIComponent(value).length <= 1800);
  }
});

test('a refresh prunes stale entries and an explicit clear removes this account and project only', async () => {
  const device = storage();
  await saveOfflineTimeline(device, session, [event('old'), event('keep')]);
  await saveOfflineTimeline(device, { ...session, projectId: 'work' }, [event('work')]);
  const saved = await saveOfflineTimeline(device, session, [event('keep'), event('new')]);
  assert.deepEqual(saved.events.map(item => item.id), ['keep', 'new']);
  assert.equal([...device.values.keys()].some(key => key.endsWith('_old')), false);
  await clearOfflineTimeline(device, session);
  assert.deepEqual(await readOfflineTimeline(device, session), { events: [], savedAt: null });
  assert.deepEqual((await readOfflineTimeline(device, { ...session, projectId: 'work' })).events.map(item => item.id), ['work']);
});

test('corrupted index and event entries are ignored rather than served to another project', async () => {
  const device = storage();
  await saveOfflineTimeline(device, session, [event('one'), event('two')]);
  const key = [...device.values.keys()].find(name => name.endsWith('_index'));
  device.values.set(key, '{bad');
  assert.deepEqual(await readOfflineTimeline(device, session), { events: [], savedAt: null });
  await saveOfflineTimeline(device, session, [event('one'), event('two')]);
  const keyOne = [...device.values.keys()].find(name => name.endsWith('_one'));
  device.values.set(keyOne, JSON.stringify(event('different')));
  assert.deepEqual((await readOfflineTimeline(device, session)).events.map(item => item.id), ['two']);
});

test('duplicate and invalid event identifiers do not overwrite other cache entries', async () => {
  const device = storage();
  const saved = await saveOfflineTimeline(device, session, [event('one'), event('one'), event('../bad'), event('two')]);
  assert.deepEqual(saved.events.map(item => item.id), ['one', 'two']);
});
