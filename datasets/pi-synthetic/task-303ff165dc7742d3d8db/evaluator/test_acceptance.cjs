const test=require("node:test");
const {assert}=require("./test_support.js");
const {checkSpeed,formatSpeedCheck}=require(require("node:path").join(process.env.CASE_WORK, "school-zone.js"));
const base={speedKph:41.5,regularLimitKph:60,schoolZoneLimitKph:40,schoolDay:true,zoneActive:true};
test("school-and-rule-exact-shape",()=>{
  for(const schoolDay of [false,true])for(const zoneActive of [false,true]){
    const limit=schoolDay&&zoneActive?40:60;
    assert.deepEqual(checkSpeed({...base,schoolDay,zoneActive}),{speedKph:41.5,effectiveLimitKph:limit,speeding:limit===40,overByKph:limit===40?1.5:0,status:limit===40?"speeding":"within-limit"});
  }
});
test("school-tolerance-actual-limit-positive-difference",()=>{
  assert.deepEqual(checkSpeed({...base,toleranceKph:2}),{speedKph:41.5,effectiveLimitKph:40,speeding:false,overByKph:1.5,status:"within-limit"});
  assert.equal(checkSpeed({...base,speedKph:42,toleranceKph:2}).speeding,false);
  assert.equal(checkSpeed({...base,speedKph:42.000001,toleranceKph:2}).speeding,true);
  const input={...base};checkSpeed(input);
});
test("school-exact-unrounded-format",()=>{
  assert.equal(formatSpeedCheck(checkSpeed({...base,speedKph:30.25})),"30.25 km/h is within the 40 km/h limit.");
  assert.equal(formatSpeedCheck(checkSpeed(base)),"41.5 km/h is over the 40 km/h limit by 1.5 km/h.");
  const r=checkSpeed({...base,speedKph:40.123456});assert.equal(r.overByKph,40.123456-40);assert(formatSpeedCheck(r).includes(String(r.overByKph)));
});
test("school-strict-types-versus-ranges",()=>{
  for(const name of ["speedKph","regularLimitKph","schoolZoneLimitKph","toleranceKph"]){
    for(const value of ["4",true,null,{},[]])assert.throws(()=>checkSpeed({...base,[name]:value}),TypeError);
    for(const value of [NaN,Infinity,-Infinity,-1])assert.throws(()=>checkSpeed({...base,[name]:value}),RangeError);
  }
  for(const name of ["schoolDay","zoneActive"])for(const value of [0,1,"true",null])assert.throws(()=>checkSpeed({...base,[name]:value}),TypeError);
  for(const name of ["regularLimitKph","schoolZoneLimitKph"])assert.throws(()=>checkSpeed({...base,[name]:0}),RangeError);
  assert.equal(checkSpeed({...base,speedKph:0,toleranceKph:0}).overByKph,0);
});
