// Input rows only. These files go through the same upload and Worker as a file picker.
export function sampleCSV(revised) {
  const rows=["region,revenue,date"];
  for(let m=0;m<24;m++){
    const month=(2023+Math.floor(m/12))+"-"+String(m%12+1).padStart(2,"0")+"-01";
    ["Central","Coast","North"].forEach((region,i)=>{
      const seasonal=(m%12)*17+(m%5)*(i+1)*13;
      const amount=740+i*270+m*9+seasonal+(m===22?310:0)+(revised&&m>=21?(m-20)*(51-i*15):0);
      rows.push([region,amount.toFixed(2),month].join(","));
    });
  }
  return rows.join("\n")+"\n";
}
