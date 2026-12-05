// DOM-control smoke test only; native browser audio playback is not claimed.
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const html=fs.readFileSync(path.join(root,'outputs/reviews/automatic_realization_preparation_20261110/눈가림_검토준비.html'),'utf8');
const source=html.split('<script>')[1].split('</script>')[0];
const nodes=new Map();let exported;
function node(){return {value:0,children:[],appendChild(n){this.children.push(n)},click(){this.clicked=true}}}
const context={document:{getElementById(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id)},createElement:node},
 Blob,URL:{createObjectURL(blob){exported=blob;return 'blob:synthetic'},revokeObjectURL(){}},setTimeout(){},console};
vm.runInNewContext(source,context);
assert.equal(nodes.get('cases').children.length,808);
assert.match(nodes.get('audio').src,/^file:/);
assert.ok(nodes.get('context').textContent.length>0);
nodes.get('cases').value=807;nodes.get('cases').onchange();
nodes.get('demo').onclick();nodes.get('demo').onclick();
assert.equal(JSON.parse(nodes.get('events').textContent).length,2);
nodes.get('export').onclick();
exported.text().then(text=>{const data=JSON.parse(text);assert.equal(data.demo_only,true);
 assert.ok(data.events.every(e=>e.case_id==='DEMO_ONLY'));console.log('PASS: 808 options, context selection, audio URI, synthetic event append and JSON export; no real judgment writes');});
