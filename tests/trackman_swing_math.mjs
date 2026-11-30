import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
// The production file is a browser ES module, independent of package.json.
const code = await readFile(new URL('../static/trackman-swing-math.js', import.meta.url),'utf8');
const m = await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
const s=m.summary([0,null,2,4,false,'2',Infinity,NaN]);
assert.equal(s.n,3);assert.equal(s.mean,2);assert.equal(s.median,2);assert.ok(Math.abs(s.sd-Math.sqrt(8/3))<1e-12);
assert.equal(m.summary([null,false]).mean,null);assert.equal(m.summary([0]).mean,0);
assert.ok(Math.abs(m.convert(44.704,{unit:'speed'},{speed:'mph'})-100)<1e-10);
assert.ok(Math.abs(m.convert(44.704,{unit:'speed'},{speed:'kmh'})-160.9344)<1e-10);
assert.ok(Math.abs(m.convert(91.44,{unit:'distance'},{distance:'yd'})-100)<1e-10);
assert.equal(m.convert(.01,{unit:'mm'},{}),10);assert.equal(m.convert(.1,{unit:'cm'},{}),10);
assert.equal(m.convert(0,{unit:'speed'},{speed:'mph'}),0);assert.equal(m.convert(null,{unit:'speed'},{speed:'mph'}),null);
assert.equal(m.convert(40,{unit:'unknown'},{}),40);
const rows=[{round_id:1,club:'Driver',eligible:true,values:{x:0,y:0,'measurement.carry':100}},{round_id:1,club:'Driver',eligible:true,values:{x:1,y:2,'measurement.carry':200}},{round_id:1,club:'Driver',eligible:true,values:{x:2,y:4}},{round_id:1,club:'Driver',eligible:false,values:{x:999,y:-999}}];
const roundMap=new Map([[1,{scope:'individual',date:'2026-11-28',environment:'simulator'}]]);
const defaults={scope:'individual',view:'shots',kind:'no-putter',rehits:true};
const actual=m.filterRows(rows,roundMap,defaults);assert.equal(actual.length,3);assert.equal(m.correlation(actual,'x','y'),1);
assert.equal(m.filterRows(rows,roundMap,{...defaults,minCarry:0}).length,2);
assert.equal(m.filterRows(rows,roundMap,{...defaults,from:'2026-11-29'}).length,0);
assert.equal(m.filterRows(rows,roundMap,{...defaults,view:'events'}).length,4);
assert.equal(m.paired([{values:{x:null,y:4}},{values:{x:0,y:0}}],'x','y').length,1);
assert.equal(m.correlation([{values:{x:1,y:1}},{values:{x:1,y:2}},{values:{x:1,y:3}}],'x','y'),null);
assert.equal(m.sortRows([{values:{x:null}},{values:{x:2}},{values:{x:0}}],'x','asc')[0].values.x,0);
assert.equal(m.sortRows([{values:{x:null}},{values:{x:2}},{values:{x:0}}],'x','desc').at(-1).values.x,null);
assert.equal(m.csvCell('=SUM(1,2)'), '"\'=SUM(1,2)"');assert.equal(m.csvCell(-2),'"-2"');assert.equal(m.csvCell(1.25),'"1,25"');assert.equal(m.csvCell('a"b'),'"a""b"');
console.log('Swing math: independent SI conversions, finite/zero samples, population spread, paired correlation, event exclusion, date/carry filters, sort and CSV safety passed.');
const packed={encoding:'columns-v1',metrics:[{key:'measurement.clubSpeed'},{key:'measurement.unknown'}],context_fields:[{key:'flag'},{key:'point.x'}],events:[{values:[0,null],context:[false,0]}]};
const unpacked=m.unpackDataset(packed);assert.equal(unpacked.events[0].values['measurement.clubSpeed'],0);assert.ok(!Object.hasOwn(unpacked.events[0].values,'measurement.unknown'));assert.equal(unpacked.events[0].context.flag,false);assert.equal(unpacked.events[0].context['point.x'],0);
assert.deepEqual(packed.events[0].values,[0,null]);
const teamMap=new Map([[1,{scope:'team',date:'2026-11-28',environment:'simulator'}]]);assert.equal(m.filterRows(rows,teamMap,defaults).length,0);assert.equal(m.filterRows(rows,teamMap,{...defaults,scope:'team'}).length,3);
console.log('Compact transport preserves zero/False/missing values and source, and team scope is explicit.');
assert.deepEqual(['Putter','9Iron','3Wood','2Hybrid','PitchingWedge','Driver','SandWedge','58Wedge','3Iron','52Wedge','LobWedge','10Iron','5Wood'].sort(m.compareClubs),
  ['Driver','3Wood','5Wood','2Hybrid','3Iron','9Iron','10Iron','PitchingWedge','52Wedge','SandWedge','58Wedge','LobWedge','Putter']);
assert.ok(m.compareClubs('3Wood','Ukjent kølle') < 0);
console.log('Club list and comparisons follow bag order with numeric ordering and explicit unknown clubs.');
const courseHoles=Array.from({length:18},(_,i)=>({phase:'round',number:i+1,par:[8,11].includes(i+1)?3:4}));
const courseShots=courseHoles.map(h=>({round_id:197,phase:'round',hole:h.number,par:h.par,number:1,club:[8,11].includes(h.number)?'7Iron':'Driver',eligible:true,values:{'measurement.spinRate':3000}}));
const drivers=courseShots.filter(row=>row.club==='Driver');
const coverage=m.holeCoverage({id:197,holes:courseHoles},courseShots,drivers);
assert.equal(coverage.total,18);assert.equal(coverage.matched,16);assert.equal(drivers.length,16);
assert.deepEqual(coverage.holes.filter(h=>!h.count).map(h=>[h.number,h.par,h.first.club]),[[8,3,'7Iron'],[11,3,'7Iron']]);
assert.equal(coverage.holes.at(-1).number,18);assert.equal(coverage.holes.at(-1).count,1);
const extra=[{round_id:999,hole:8,phase:'round',number:1,club:'Driver',eligible:true},{round_id:197,hole:8,phase:'round',number:0,club:'Putter',eligible:false},{round_id:197,hole:8,phase:'playoff',number:1,club:'PitchingWedge',eligible:true},{round_id:197,hole:null,phase:'round',club:'Driver',eligible:true}];
const partial=m.holeCoverage({id:197,holes:[{number:1,par:null},{number:2,par:3,played:false}]},extra,extra);
assert.equal(partial.total,4);assert.equal(partial.unplaced,1);assert.equal(partial.holes.find(h=>h.phase==='round'&&h.number===8).first,null);
assert.equal(partial.holes.find(h=>h.number===1).par,null);assert.equal(partial.holes.find(h=>h.number===2).played,false);
assert.equal(partial.holes.at(-1).first.club,'PitchingWedge');
console.log('Round coverage separates16driver swings from18hole numbers, preserves par3irons, missing par, unplayed holes and playoff phases, and excludes foreign rounds and assigned first clubs.');
const approachRounds = new Map([[1,{id:1,scope:'individual'}]]);
const approachEvents = [{round_id:1,eligible:true,club:'8Iron',regulation_approach:true,values:{}},{round_id:1,eligible:true,club:'Putter',regulation_approach:false,values:{}},{round_id:1,eligible:false,result:'Gimme',regulation_approach:false,values:{}}];
assert.deepEqual(m.filterRows(approachEvents,approachRounds,{scope:'individual',view:'events',kind:'all',approach:'regulation'}),[approachEvents[0]]);
assert.equal(m.unitLabel({unit:'speed'},{speed:'kmh',language:'en'}),'km/h');
assert.equal(m.unitLabel({unit:'unknown'},{language:'en'}),'raw');
console.log('Regulation approach filter preserves only qualified physical approaches; English unit labels remain correct.');

// A chip-in is a physical shot; the regulation subset on a par 4 is shot 2.
const h17=[
 {round_id:1,number:2,hole:17,club:'5Wood',result:'NormalShot',eligible:true,regulation_approach:true,values:{}},
 {round_id:1,number:3,hole:17,club:'52Wedge',result:'HoleOut',eligible:true,regulation_approach:false,values:{'shot.total':14.0043759}}
];
assert.deepEqual(m.filterRows(h17,roundMap,{...defaults,approach:'regulation'}).map(r=>r.number),[2]);
assert.deepEqual(m.filterRows(h17,roundMap,{...defaults,kind:'all',view:'events',scope:'all'}).map(r=>r.number),[2,3]);
