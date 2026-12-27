const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(__dirname+'/index.html','utf8');
const code = source.slice(source.indexOf('function scores('),source.indexOf('function board('));
const {scores,rank}=vm.runInNewContext(code+';({scores,rank})');
function row(seconds,passed,rate){
 const checks=Object.fromEntries(Array.from({length:5},(_,i)=>[i,i<passed]));
 const tests=Array(3).fill({passed:true,seconds:2});
 return {takes:[{generation_seconds:seconds,observed_rate:rate,ttft_seconds:1/rate,checks}],registry:tests,agent:tests};
}
const rows=[row(1,4,50),row(10,5,8),row(7,5,9),row(7,5,10)];
const http=scores(rows,0);
const sorted=rank(http,'quality');
assert.deepEqual(sorted.map(r=>r.index),[2,3,1,0]);
assert.deepEqual(sorted.map(r=>r.place),[1,1,3,4]);
for(const mode of ['time','rate','first'])assert.equal(rank(http,mode)[0].index,0);
assert.equal(scores(rows,3)[0].seconds,12);
assert.throws(()=>scores([{...rows[0],agent:[]}],3));
const frame=vm.runInNewContext(source.slice(source.indexOf('function splitFrame('),source.indexOf('function layoutSwitch('))+';splitFrame');
const calls=[];
frame({getContext:()=>({drawImage:(_, ...rect)=>calls.push(rect)})},{});
assert.deepEqual(calls,[[804,0,796,230,0,0,796,230],[0,454,796,446,0,230,796,446]]);
assert.throws(()=>scores([{...rows[0],agent:[{passed:true,seconds:null},...rows[0].agent.slice(1)]}],3));
assert.throws(()=>scores([{...rows[0],takes:[{checks:{}}]}],0));
new vm.Script(source.split('<script>')[1].split('</script>')[0]);
