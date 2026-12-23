export type Command = readonly [string,string]
export function normalize(text:string){
  return text.normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().trim()
}
export function matches(list:Command[],query:string) {
  const words=normalize(query).split(/\s+/)
  return list.filter(([url,name])=>words.every(word=>normalize(name+' '+url).includes(word)))
}
