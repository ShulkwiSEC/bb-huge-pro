import {sha,stable} from './util.mjs';
export class Supervisor {
  constructor(repeatLimit=3){this.limit=repeatLimit;this.last=null;this.count=0;this.errors=0;}
  check(tool,input){
    const fingerprint=sha(stable([tool,input]));
    if(fingerprint===this.last)this.count++;else{this.last=fingerprint;this.count=1;}
    if(this.count>this.limit)return{block:true,reason:'Repeated identical operation. Read its saved evidence or change the hypothesis; do not rerun without new input.'};
    if(this.errors>=4){this.errors=0;return{block:true,reason:'Four consecutive tool failures. Diagnose the integration before continuing.'};}
  }
  result(isError){this.errors=isError?this.errors+1:0;}
  reset(){this.last=null;this.count=0;this.errors=0;}
}
