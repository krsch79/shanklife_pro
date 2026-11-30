/* Lazy, owner-scoped shot geometry over OpenStreetMap. Tiles use normal HTTP caching. */
let leaflet;
export function createShotMap(container, status, tileUrl) {
  let map, resizeObserver, generation = 0;
  const reset = () => {generation++;resizeObserver?.disconnect();resizeObserver=null;if(map){map.remove();map=null;} container.replaceChildren();container.hidden=true;status.textContent='';};
  async function show(geometry, language='nb') {
    reset();const ticket=generation;
    const valid=p=>p&&Number.isFinite(p.lat)&&Number.isFinite(p.lng)&&Math.abs(p.lat)<=90&&Math.abs(p.lng)<=180;
    const points=['start','end','pin'].filter(k=>valid(geometry?.[k]));
    if(!points.length){status.textContent='Ingen registrerte geografiske posisjoner på denne hendelsen.';return;}
    container.hidden=false;status.textContent='Laster kart …';
    try {
      leaflet??=import('./vendor/leaflet-1.9.4/leaflet-src.esm.js?v=2.1.11');
      const L=await leaflet;if(ticket!==generation)return;
      map=L.map(container,{scrollWheelZoom:false,attributionControl:true});
      const tiles=L.tileLayer(tileUrl,{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors',referrerPolicy:'strict-origin-when-cross-origin'}).addTo(map);
      tiles.on('tileerror',()=>{if(ticket===generation)status.textContent='Kartbakgrunnen kunne ikke lastes. Registrerte posisjoner vises fortsatt.';});
      const anchor=geometry[points[0]].lng;
      const point=p=>[p.lat,anchor+((p.lng-anchor+540)%360)-180];
      const colors={start:'#285d93',end:'#e76a22',pin:'#248146'};
      const labels=language==='en'?{start:'Start',end:'End',pin:'Pin'}:{start:'Start',end:'Slutt',pin:'Flagg'};
      const bounds=[];
      for(const kind of points){const latlng=point(geometry[kind]);bounds.push(latlng);const marker=L.circleMarker(latlng,{radius:kind==='pin'?5:7,color:colors[kind],weight:3,fillColor:colors[kind],fillOpacity:.85}).addTo(map);marker.bindTooltip(labels[kind],{direction:'top'});}
      if(geometry.physical&&valid(geometry.start)&&valid(geometry.end))L.polyline([point(geometry.start),point(geometry.end)],{color:'#285d93',weight:3}).addTo(map);
      if(valid(geometry.end)&&valid(geometry.pin))L.polyline([point(geometry.end),point(geometry.pin)],{color:'#248146',weight:2,dashArray:'5 5'}).addTo(map);
      const fit=()=>{if(ticket!==generation||!map)return;map.invalidateSize();map.fitBounds(L.latLngBounds(bounds),{paddingTopLeft:[58,34],paddingBottomRight:[24,24],maxZoom:19});};
      fit();L.control.scale({imperial:false}).addTo(map);
      if(typeof ResizeObserver!=='undefined'){resizeObserver=new ResizeObserver(fit);resizeObserver.observe(container);}
      map.invalidateSize();status.textContent=geometry.physical?(language==='en'?'Blue: Start. Orange: End. Green: Pin. Solid line: recorded start to end. Dashed line: end to pin.':'Blått punkt: start. Oransje: slutt. Grønt: flagg. Heltrukken linje forbinder registrert start og slutt; stiplet linje viser avstand til flagget.'):'Registrerte posisjoner for hendelsen. Hendelsen regnes ikke som et fysisk slag.';
    } catch {if(ticket===generation)status.textContent='Kartet kunne ikke lastes. Slagdataene er fortsatt tilgjengelige.';}
  }
  return {reset,show};
}
