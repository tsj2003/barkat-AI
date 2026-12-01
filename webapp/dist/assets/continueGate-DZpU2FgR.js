let e=null;function r(t,n){return n.trim()?t.trim().length<2?"name":null:"type"}function i(t){const n=t.finally(()=>{e===n&&(e=null)});return e=n,n}function u(){return e}export{r as c,u as p,i as t};
