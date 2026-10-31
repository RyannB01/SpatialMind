type Layout = {entities:Array<{key:string;observed_bounds:number[][]}>};
// Floor-origin presets use model units and the calibrated 2 cm burner clearance.
export function floorIgnitionPoint(layout:Layout,metersPerUnit:number,target="chair"):number[] {
  const floor=layout.entities.find(e=>e.key==="floor"),bed=layout.entities.find(e=>e.key==="bed"),chair=layout.entities.find(e=>e.key==="chair");
  const selected=layout.entities.find(e=>e.key===target) ?? floor;
  const center=selected?selected.observed_bounds[0].map((v,i)=>(v+selected.observed_bounds[1][i])/2):[0,0,0];
  if (target==="aisle" && bed && chair) {
    center[0]=(bed.observed_bounds[1][0]+chair.observed_bounds[0][0])/2;
    center[2]=(chair.observed_bounds[0][2]+chair.observed_bounds[1][2])/2;
  }
  center[1]=(floor?.observed_bounds[1][1] ?? 0)+.02/metersPerUnit;
  return center;
}
