import assert from 'node:assert/strict';
import test from 'node:test';
import { eventDateLabel, filterTimeline, timelineTypes } from './timeline.ts';

const items = [
  { id: 'a', title: 'Project Alpha shipped', event_type: 'release', description: 'First public version', occurred_at: '2026-11-01T10:00:00Z', entities: ['Engram'], source_memory_id: 'm1' },
  { id: 'b', title: 'Team meeting', event_type: 'meeting', description: null, occurred_at: null, entities: ['FORGE'] },
];

test('timeline filters by event type and multiple search terms', () => {
  assert.deepEqual(timelineTypes(items), ['All', 'meeting', 'release']);
  assert.deepEqual(filterTimeline(items, 'release', '  Engram   PUBLIC ').map(event => event.id), ['a']);
  assert.deepEqual(filterTimeline(items, 'All', 'forge').map(event => event.id), ['b']);
  assert.deepEqual(filterTimeline(items, 'meeting', 'Engram'), []);
  assert.deepEqual(filterTimeline(items, 'All', '').map(event => event.id), ['a', 'b']);
});

test('dates without a valid timestamp remain explicitly unknown', () => {
  assert.equal(eventDateLabel(null), 'Date unknown');
  assert.equal(eventDateLabel('invalid timestamp'), 'Date unknown');
  assert.match(eventDateLabel('2026-11-01T10:00:00Z'), /2026/);
});
