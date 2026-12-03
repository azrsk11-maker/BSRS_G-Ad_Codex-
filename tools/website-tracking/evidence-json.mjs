/** Reject ambiguous JSON before trusting reviewed evidence bytes. */
export function parseStrictJSON(text) {
  let at=0;
  const whitespace=()=>{while (at<text.length && /[\x20\t\r\n]/.test(text[at])) at++;};
  const string=()=>{
    const start=at++; if (text[start]!=='"') throw Error();
    while (at<text.length) {
      if (text[at]==='"') {at++;return JSON.parse(text.slice(start,at));}
      if (text[at]==='\\') at++;
      at++;
    }
    throw Error();
  };
  const scalar=/(?:true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)/y;
  const value=depth=>{
    if (depth>64) throw Error(); whitespace();
    if (text[at]==='"') {string();return;}
    if (text[at]==='{' || text[at]==='[') {
      const isObject=text[at++]==='{',end=isObject?'}':']',keys=new Set(); whitespace();
      if (text[at]===end) {at++;return;}
      while (true) {
        if (isObject) {whitespace();const key=string();if(keys.has(key))throw Error();keys.add(key);whitespace();if(text[at++]!==':')throw Error();}
        value(depth+1);whitespace();if(text[at]===end){at++;return;}if(text[at++]!==',')throw Error();
      }
    }
    scalar.lastIndex=at;const match=scalar.exec(text);if(!match)throw Error();at=scalar.lastIndex;
  };
  value(0);whitespace();if(at!==text.length)throw Error();
  return JSON.parse(text,(_key,item)=>{if(typeof item==='number' && !Number.isFinite(item))throw Error();return item;});
}
