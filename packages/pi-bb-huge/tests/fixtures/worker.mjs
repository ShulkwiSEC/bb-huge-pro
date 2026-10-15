const mode=process.argv[2]??'success';
function result(){console.log(JSON.stringify({type:'message_end',message:{role:'assistant',content:[{type:'text',text:'Fixture review only. Authorization: Bearer hidden'}],stopReason:'stop',usage:{input:11,output:7,totalTokens:18}}}));}
if(mode==='success')result();
else if(mode==='slow')setTimeout(result,150);
else if(mode==='hang')setInterval(()=>{},1000);
else if(mode==='flood')process.stdout.write('x'.repeat(100000));
else if(mode==='error'){console.error('fixture failure');process.exit(2);}
else if(mode==='empty')console.log('not json');
