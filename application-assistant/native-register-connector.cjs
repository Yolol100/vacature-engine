'use strict';
// Shapes of the native Google Drive/Sheets connector; no API token or direct network.
const {digest}=require('./runner.cjs');
const {planRegistration,verifyFreshPlan,verifyRegistrationReadback}=require('./register-reconciliation.cjs');
const REGISTER_ID='1Owg3s5ZzPuCYTucp6ArgUNoWijKDr2TwvgbAUsJWdz0';
const required=['Config','Vacatures','Applications','ApplicationEvents','Feedback'];
const fail=m=>{throw Error(m);};
function col(n){let s='';while(n>0){n--;s=String.fromCharCode(65+n%26)+s;n=Math.floor(n/26);}return s;}
function readSpec(metadata,mode='connector_snapshot'){
  if(!metadata||!Array.isArray(metadata.sheets)||typeof metadata.spreadsheetId!=='string'||!['connector_snapshot','synthetic_fixture'].includes(mode))fail('INVALID_METADATA');
  if((mode==='connector_snapshot'&&metadata.spreadsheetId!==REGISTER_ID)||(mode==='synthetic_fixture'&&metadata.spreadsheetId===REGISTER_ID))fail('WRONG_REGISTER_TARGET');
  const reads=required.map(sheet_name=>{
    const found=metadata.sheets.filter(s=>s.properties?.title===sheet_name);
    if(found.length!==1)fail('MISSING_OR_DUPLICATE_SHEET');
    const p=found[0].properties,g=p.gridProperties;
    if(!g||!Number.isInteger(g.rowCount)||g.rowCount<2||!Number.isInteger(g.columnCount)||g.columnCount<2||!Number.isInteger(p.sheetId)||p.sheetId<0)fail('INVALID_GRID');
    const cols=sheet_name==='Config'?2:g.columnCount;
    if(g.rowCount*cols>50000)fail('REGISTER_RANGE_REQUIRES_CHUNKED_READ');
    return {sheet_name,sheetId:p.sheetId,rowCount:g.rowCount,columnCount:cols,range:'A1:'+col(cols)+g.rowCount,
      connector_args:{spreadsheet_id:metadata.spreadsheetId,sheet_name,range:'A1:'+col(cols)+g.rowCount,value_render_option:'FORMULA'}};
  });
  if(new Set(reads.map(x=>x.sheetId)).size!==reads.length)fail('DUPLICATE_SHEET_IDS');
  return {schema:'application-assistant.connector-read.v2',mode,spreadsheet_id:metadata.spreadsheetId,reads};
}
function snapshotFromReadback(spec,results){
  if(!spec||spec.schema!=='application-assistant.connector-read.v2'||!Array.isArray(results)||results.length!==required.length||
     spec.reads.map(x=>x.sheet_name).join('|')!==required.join('|'))fail('INCOMPLETE_NATIVE_READ');
  if((spec.mode==='connector_snapshot'&&spec.spreadsheet_id!==REGISTER_ID)||(spec.mode==='synthetic_fixture'&&spec.spreadsheet_id===REGISTER_ID))fail('WRONG_REGISTER_TARGET');
  const tables={};
  for(let i=0;i<spec.reads.length;i++){
    const read=spec.reads[i],data=results[i]?.result;
    if(!data||data.range!==read.sheet_name+'!'+read.range||data.majorDimension!=='ROWS'||!Array.isArray(data.values)||
      !Array.isArray(data.values[0])||data.values.length>read.rowCount||
      data.values.some(r=>!Array.isArray(r)||r.length>read.columnCount))fail('NATIVE_RANGE_MISMATCH');
    tables[read.sheet_name]={sheetId:read.sheetId,rowCount:read.rowCount,complete_grid_read:true,values:data.values};
  }
  return {mode:spec.mode,spreadsheet_id:spec.spreadsheet_id,tables};
}
function prepareNativeBatch(plan,freshSnapshot,input){
  verifyFreshPlan(plan,freshSnapshot,input);
  if(plan.status!=='review_required'||!plan.requests.length)fail('NO_NEW_REGISTRATION');
  // This is a review envelope, not permission to run the native connector.
  return {schema:'application-assistant.native-write-review.v2',mode:plan.mode,plan_sha256:digest(plan),
    register_write_allowed:false,requires_owner_original_evidence:true,requires_exclusive_writer:true,
    proposed_connector_args:{spreadsheet_id:plan.spreadsheet_id,requests:plan.requests,
      include_spreadsheet_in_response:false}};
}
module.exports={readSpec,snapshotFromReadback,prepareNativeBatch};
