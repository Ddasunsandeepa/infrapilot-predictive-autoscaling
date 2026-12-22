import {test} from 'node:test';
import assert from 'node:assert/strict';
import {segments} from '../src/history.ts';
test('missing samples break series and legitimate zero remains visible',()=>{
 const result=segments([{timestamp:1,rps:5},{timestamp:3,rps:null},{timestamp:9,rps:0},{timestamp:12,rps:NaN}],'rps');
 assert.deepEqual(result,[[{timestamp:1,value:5}],[{timestamp:9,value:0}]]);
});
test('timestamps are sorted without substituting index positions',()=>{
 assert.deepEqual(segments([{timestamp:90,rps:2},{timestamp:10,rps:3},{timestamp:NaN,rps:4}],'rps',100),[[{timestamp:10,value:3},{timestamp:90,value:2}]]);
});
test('missing timestamp intervals cannot bridge a monitoring outage',()=>{
 assert.deepEqual(segments([{timestamp:1,rps:2},{timestamp:60,rps:3}],'rps'),[[{timestamp:1,value:2}],[{timestamp:60,value:3}]]);
});
