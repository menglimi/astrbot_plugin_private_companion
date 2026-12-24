(()=>{var rs={LEFT:0,MIDDLE:1,RIGHT:2,ROTATE:0,DOLLY:1,PAN:2},ss={ROTATE:0,PAN:1,DOLLY_PAN:2,DOLLY_ROTATE:3},cm=0,ud=1,hm=2;var Cs=1,um=2,Da=3,Ua=0,di=1,ci=2,ar=0,sl=1,Rs=2,dd=3,pd=4,dm=5;var Na=100,pm=101,fm=102,mm=103,gm=104,vm=200,_m=201,xm=202,ym=203,Mm=204,bm=205,Sm=206,Em=207,Tm=208,wm=209,Am=210,Cm=211,Rm=212,Pm=213,Im=214,fd=0,md=1,gd=2,mh=3,vd=4,_d=5,xd=6,yd=7,Lm=0,Dm=1,Um=2,ji=0,Md=1,bd=2,Sd=3,al=4,Ed=5,Td=6,wd=7;var Ad=300,Fa=301,Ps=302,gh=303,vh=304,ol=306,xa=1e3,Jr=1001,bc=1002,Ui=1003,Nm=1004;var ll=1005;var Bn=1006,_h=1007;var Is=1008;var Ei=1009,Cd=1010,Rd=1011,Oa=1012,xh=1013,Xi=1014,Fi=1015,Oi=1016,yh=1017,Mh=1018,Ba=1020,Pd=35902,Id=35899,Fm=1021,Om=1022,qi=1023,as=1026,Ls=1027,bh=1028,Sh=1029,za=1030,Ld=1031;var Dd=1033,Eh=33776,Th=33777,wh=33778,Ah=33779,Ud=35840,Nd=35841,Fd=35842,Od=35843,Bd=36196,zd=37492,kd=37496,Hd=37488,Gd=37489,Vd=37490,Wd=37491,jd=37808,Xd=37809,qd=37810,Yd=37811,Zd=37812,Jd=37813,Kd=37814,$d=37815,Qd=37816,ep=37817,tp=37818,np=37819,ip=37820,rp=37821,sp=36492,ap=36494,op=36495,lp=36283,cp=36284,hp=36285,up=36286;var Ro=2300,Sc=2301,yc=2302,Ku=2303,$u=2400,Qu=2401,ed=2402;var Bm=0,zm=1,Ds="",An="srgb",Ms="srgb-linear",Po="linear",tn="srgb";var ys=7680;var km=512,Hm=513,Gm=514,Ch=515,Vm=516,Wm=517,Rh=518,jm=519,td=35044,Ph=35048;var dp="300 es",Ir=2e3,ya=2001;function _g(r){return ArrayBuffer.isView(r)&&!(r instanceof DataView)}function Ma(r){return document.createElementNS("http://www.w3.org/1999/xhtml",r)}function Xm(){let r=Ma("canvas");return r.style.display="block",r}var wf={},ba=null;function pp(...r){let e="THREE."+r.shift();ba?ba("log",e,...r):console.log(e,...r)}function qm(r){let e=r[0];if(typeof e=="string"&&e.startsWith("TSL:")){let t=r[1];t&&t.isStackTrace?r[0]+=" "+t.getLocation():r[1]='Stack trace not available. Enable "THREE.Node.captureStackTrace" to capture stack traces.'}return r}function _t(...r){let e="THREE."+(r=qm(r)).shift();if(ba)ba("warn",e,...r);else{let t=r[0];t&&t.isStackTrace?console.warn(t.getError(e)):console.warn(e,...r)}}function bt(...r){let e="THREE."+(r=qm(r)).shift();if(ba)ba("error",e,...r);else{let t=r[0];t&&t.isStackTrace?console.error(t.getError(e)):console.error(e,...r)}}function Io(...r){let e=r.join(" ");e in wf||(wf[e]=!0,_t(...r))}function Ym(r,e,t){return new Promise(function(n,i){setTimeout(function s(){switch(r.clientWaitSync(e,r.SYNC_FLUSH_COMMANDS_BIT,0)){case r.WAIT_FAILED:i();break;case r.TIMEOUT_EXPIRED:setTimeout(s,t);break;default:n()}},t)})}var Zm={[fd]:1,[gd]:6,[vd]:7,[mh]:5,[md]:0,[xd]:2,[yd]:4,[_d]:3},ir=class{addEventListener(e,t){this._listeners===void 0&&(this._listeners={});let n=this._listeners;n[e]===void 0&&(n[e]=[]),n[e].indexOf(t)===-1&&n[e].push(t)}hasEventListener(e,t){let n=this._listeners;return n!==void 0&&n[e]!==void 0&&n[e].indexOf(t)!==-1}removeEventListener(e,t){let n=this._listeners;if(n===void 0)return;let i=n[e];if(i!==void 0){let s=i.indexOf(t);s!==-1&&i.splice(s,1)}}dispatchEvent(e){let t=this._listeners;if(t===void 0)return;let n=t[e.type];if(n!==void 0){e.target=this;let i=n.slice(0);for(let s=0,a=i.length;s<a;s++)i[s].call(this,e);e.target=null}}},Zn=["00","01","02","03","04","05","06","07","08","09","0a","0b","0c","0d","0e","0f","10","11","12","13","14","15","16","17","18","19","1a","1b","1c","1d","1e","1f","20","21","22","23","24","25","26","27","28","29","2a","2b","2c","2d","2e","2f","30","31","32","33","34","35","36","37","38","39","3a","3b","3c","3d","3e","3f","40","41","42","43","44","45","46","47","48","49","4a","4b","4c","4d","4e","4f","50","51","52","53","54","55","56","57","58","59","5a","5b","5c","5d","5e","5f","60","61","62","63","64","65","66","67","68","69","6a","6b","6c","6d","6e","6f","70","71","72","73","74","75","76","77","78","79","7a","7b","7c","7d","7e","7f","80","81","82","83","84","85","86","87","88","89","8a","8b","8c","8d","8e","8f","90","91","92","93","94","95","96","97","98","99","9a","9b","9c","9d","9e","9f","a0","a1","a2","a3","a4","a5","a6","a7","a8","a9","aa","ab","ac","ad","ae","af","b0","b1","b2","b3","b4","b5","b6","b7","b8","b9","ba","bb","bc","bd","be","bf","c0","c1","c2","c3","c4","c5","c6","c7","c8","c9","ca","cb","cc","cd","ce","cf","d0","d1","d2","d3","d4","d5","d6","d7","d8","d9","da","db","dc","dd","de","df","e0","e1","e2","e3","e4","e5","e6","e7","e8","e9","ea","eb","ec","ed","ee","ef","f0","f1","f2","f3","f4","f5","f6","f7","f8","f9","fa","fb","fc","fd","fe","ff"],Af=1234567,va=Math.PI/180,Sa=180/Math.PI;function Us(){let r=4294967295*Math.random()|0,e=4294967295*Math.random()|0,t=4294967295*Math.random()|0,n=4294967295*Math.random()|0;return(Zn[255&r]+Zn[r>>8&255]+Zn[r>>16&255]+Zn[r>>24&255]+"-"+Zn[255&e]+Zn[e>>8&255]+"-"+Zn[e>>16&15|64]+Zn[e>>24&255]+"-"+Zn[63&t|128]+Zn[t>>8&255]+"-"+Zn[t>>16&255]+Zn[t>>24&255]+Zn[255&n]+Zn[n>>8&255]+Zn[n>>16&255]+Zn[n>>24&255]).toLowerCase()}function Ut(r,e,t){return Math.max(e,Math.min(t,r))}function nd(r,e){return(r%e+e)%e}function wo(r,e,t){return(1-t)*r+t*e}function ga(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return r/4294967295;case Uint16Array:return r/65535;case Uint8Array:return r/255;case Int32Array:return Math.max(r/2147483647,-1);case Int16Array:return Math.max(r/32767,-1);case Int8Array:return Math.max(r/127,-1);default:throw new Error("Invalid component type.")}}function ai(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return Math.round(4294967295*r);case Uint16Array:return Math.round(65535*r);case Uint8Array:return Math.round(255*r);case Int32Array:return Math.round(2147483647*r);case Int16Array:return Math.round(32767*r);case Int8Array:return Math.round(127*r);default:throw new Error("Invalid component type.")}}var ct={DEG2RAD:va,RAD2DEG:Sa,generateUUID:Us,clamp:Ut,euclideanModulo:nd,mapLinear:function(r,e,t,n,i){return n+(r-e)*(i-n)/(t-e)},inverseLerp:function(r,e,t){return r!==e?(t-r)/(e-r):0},lerp:wo,damp:function(r,e,t,n){return wo(r,e,1-Math.exp(-t*n))},pingpong:function(r,e=1){return e-Math.abs(nd(r,2*e)-e)},smoothstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*(3-2*r)},smootherstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*r*(r*(6*r-15)+10)},randInt:function(r,e){return r+Math.floor(Math.random()*(e-r+1))},randFloat:function(r,e){return r+Math.random()*(e-r)},randFloatSpread:function(r){return r*(.5-Math.random())},seededRandom:function(r){r!==void 0&&(Af=r);let e=Af+=1831565813;return e=Math.imul(e^e>>>15,1|e),e^=e+Math.imul(e^e>>>7,61|e),((e^e>>>14)>>>0)/4294967296},degToRad:function(r){return r*va},radToDeg:function(r){return r*Sa},isPowerOfTwo:function(r){return!(r&r-1)&&r!==0},ceilPowerOfTwo:function(r){return Math.pow(2,Math.ceil(Math.log(r)/Math.LN2))},floorPowerOfTwo:function(r){return Math.pow(2,Math.floor(Math.log(r)/Math.LN2))},setQuaternionFromProperEuler:function(r,e,t,n,i){let s=Math.cos,a=Math.sin,o=s(t/2),h=a(t/2),l=s((e+n)/2),d=a((e+n)/2),f=s((e-n)/2),v=a((e-n)/2),g=s((n-e)/2),M=a((n-e)/2);switch(i){case"XYX":r.set(o*d,h*f,h*v,o*l);break;case"YZY":r.set(h*v,o*d,h*f,o*l);break;case"ZXZ":r.set(h*f,h*v,o*d,o*l);break;case"XZX":r.set(o*d,h*M,h*g,o*l);break;case"YXY":r.set(h*g,o*d,h*M,o*l);break;case"ZYZ":r.set(h*M,h*g,o*d,o*l);break;default:_t("MathUtils: .setQuaternionFromProperEuler() encountered an unknown order: "+i)}},normalize:ai,denormalize:ga},Ne=class r{constructor(e=0,t=0){r.prototype.isVector2=!0,this.x=e,this.y=t}get width(){return this.x}set width(e){this.x=e}get height(){return this.y}set height(e){this.y=e}set(e,t){return this.x=e,this.y=t,this}setScalar(e){return this.x=e,this.y=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y)}copy(e){return this.x=e.x,this.y=e.y,this}add(e){return this.x+=e.x,this.y+=e.y,this}addScalar(e){return this.x+=e,this.y+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this}subScalar(e){return this.x-=e,this.y-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this}multiply(e){return this.x*=e.x,this.y*=e.y,this}multiplyScalar(e){return this.x*=e,this.y*=e,this}divide(e){return this.x/=e.x,this.y/=e.y,this}divideScalar(e){return this.multiplyScalar(1/e)}applyMatrix3(e){let t=this.x,n=this.y,i=e.elements;return this.x=i[0]*t+i[3]*n+i[6],this.y=i[1]*t+i[4]*n+i[7],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this}clamp(e,t){return this.x=Ut(this.x,e.x,t.x),this.y=Ut(this.y,e.y,t.y),this}clampScalar(e,t){return this.x=Ut(this.x,e,t),this.y=Ut(this.y,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Ut(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this}negate(){return this.x=-this.x,this.y=-this.y,this}dot(e){return this.x*e.x+this.y*e.y}cross(e){return this.x*e.y-this.y*e.x}lengthSq(){return this.x*this.x+this.y*this.y}length(){return Math.sqrt(this.x*this.x+this.y*this.y)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)}normalize(){return this.divideScalar(this.length()||1)}angle(){return Math.atan2(-this.y,-this.x)+Math.PI}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(Ut(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y;return t*t+n*n}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this}equals(e){return e.x===this.x&&e.y===this.y}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this}rotateAround(e,t){let n=Math.cos(t),i=Math.sin(t),s=this.x-e.x,a=this.y-e.y;return this.x=s*n-a*i+e.x,this.y=s*i+a*n+e.y,this}random(){return this.x=Math.random(),this.y=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y}},_n=class{constructor(e=0,t=0,n=0,i=1){this.isQuaternion=!0,this._x=e,this._y=t,this._z=n,this._w=i}static slerpFlat(e,t,n,i,s,a,o){let h=n[i+0],l=n[i+1],d=n[i+2],f=n[i+3],v=s[a+0],g=s[a+1],M=s[a+2],x=s[a+3];if(f!==x||h!==v||l!==g||d!==M){let u=h*v+l*g+d*M+f*x;u<0&&(v=-v,g=-g,M=-M,x=-x,u=-u);let m=1-o;if(u<.9995){let _=Math.acos(u),S=Math.sin(_);m=Math.sin(m*_)/S,h=h*m+v*(o=Math.sin(o*_)/S),l=l*m+g*o,d=d*m+M*o,f=f*m+x*o}else{h=h*m+v*o,l=l*m+g*o,d=d*m+M*o,f=f*m+x*o;let _=1/Math.sqrt(h*h+l*l+d*d+f*f);h*=_,l*=_,d*=_,f*=_}}e[t]=h,e[t+1]=l,e[t+2]=d,e[t+3]=f}static multiplyQuaternionsFlat(e,t,n,i,s,a){let o=n[i],h=n[i+1],l=n[i+2],d=n[i+3],f=s[a],v=s[a+1],g=s[a+2],M=s[a+3];return e[t]=o*M+d*f+h*g-l*v,e[t+1]=h*M+d*v+l*f-o*g,e[t+2]=l*M+d*g+o*v-h*f,e[t+3]=d*M-o*f-h*v-l*g,e}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get w(){return this._w}set w(e){this._w=e,this._onChangeCallback()}set(e,t,n,i){return this._x=e,this._y=t,this._z=n,this._w=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._w)}copy(e){return this._x=e.x,this._y=e.y,this._z=e.z,this._w=e.w,this._onChangeCallback(),this}setFromEuler(e,t=!0){let n=e._x,i=e._y,s=e._z,a=e._order,o=Math.cos,h=Math.sin,l=o(n/2),d=o(i/2),f=o(s/2),v=h(n/2),g=h(i/2),M=h(s/2);switch(a){case"XYZ":this._x=v*d*f+l*g*M,this._y=l*g*f-v*d*M,this._z=l*d*M+v*g*f,this._w=l*d*f-v*g*M;break;case"YXZ":this._x=v*d*f+l*g*M,this._y=l*g*f-v*d*M,this._z=l*d*M-v*g*f,this._w=l*d*f+v*g*M;break;case"ZXY":this._x=v*d*f-l*g*M,this._y=l*g*f+v*d*M,this._z=l*d*M+v*g*f,this._w=l*d*f-v*g*M;break;case"ZYX":this._x=v*d*f-l*g*M,this._y=l*g*f+v*d*M,this._z=l*d*M-v*g*f,this._w=l*d*f+v*g*M;break;case"YZX":this._x=v*d*f+l*g*M,this._y=l*g*f+v*d*M,this._z=l*d*M-v*g*f,this._w=l*d*f-v*g*M;break;case"XZY":this._x=v*d*f-l*g*M,this._y=l*g*f-v*d*M,this._z=l*d*M+v*g*f,this._w=l*d*f+v*g*M;break;default:_t("Quaternion: .setFromEuler() encountered an unknown order: "+a)}return t===!0&&this._onChangeCallback(),this}setFromAxisAngle(e,t){let n=t/2,i=Math.sin(n);return this._x=e.x*i,this._y=e.y*i,this._z=e.z*i,this._w=Math.cos(n),this._onChangeCallback(),this}setFromRotationMatrix(e){let t=e.elements,n=t[0],i=t[4],s=t[8],a=t[1],o=t[5],h=t[9],l=t[2],d=t[6],f=t[10],v=n+o+f;if(v>0){let g=.5/Math.sqrt(v+1);this._w=.25/g,this._x=(d-h)*g,this._y=(s-l)*g,this._z=(a-i)*g}else if(n>o&&n>f){let g=2*Math.sqrt(1+n-o-f);this._w=(d-h)/g,this._x=.25*g,this._y=(i+a)/g,this._z=(s+l)/g}else if(o>f){let g=2*Math.sqrt(1+o-n-f);this._w=(s-l)/g,this._x=(i+a)/g,this._y=.25*g,this._z=(h+d)/g}else{let g=2*Math.sqrt(1+f-n-o);this._w=(a-i)/g,this._x=(s+l)/g,this._y=(h+d)/g,this._z=.25*g}return this._onChangeCallback(),this}setFromUnitVectors(e,t){let n=e.dot(t)+1;return n<1e-8?(n=0,Math.abs(e.x)>Math.abs(e.z)?(this._x=-e.y,this._y=e.x,this._z=0,this._w=n):(this._x=0,this._y=-e.z,this._z=e.y,this._w=n)):(this._x=e.y*t.z-e.z*t.y,this._y=e.z*t.x-e.x*t.z,this._z=e.x*t.y-e.y*t.x,this._w=n),this.normalize()}angleTo(e){return 2*Math.acos(Math.abs(Ut(this.dot(e),-1,1)))}rotateTowards(e,t){let n=this.angleTo(e);if(n===0)return this;let i=Math.min(1,t/n);return this.slerp(e,i),this}identity(){return this.set(0,0,0,1)}invert(){return this.conjugate()}conjugate(){return this._x*=-1,this._y*=-1,this._z*=-1,this._onChangeCallback(),this}dot(e){return this._x*e._x+this._y*e._y+this._z*e._z+this._w*e._w}lengthSq(){return this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w}length(){return Math.sqrt(this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w)}normalize(){let e=this.length();return e===0?(this._x=0,this._y=0,this._z=0,this._w=1):(e=1/e,this._x=this._x*e,this._y=this._y*e,this._z=this._z*e,this._w=this._w*e),this._onChangeCallback(),this}multiply(e){return this.multiplyQuaternions(this,e)}premultiply(e){return this.multiplyQuaternions(e,this)}multiplyQuaternions(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=t._x,h=t._y,l=t._z,d=t._w;return this._x=n*d+a*o+i*l-s*h,this._y=i*d+a*h+s*o-n*l,this._z=s*d+a*l+n*h-i*o,this._w=a*d-n*o-i*h-s*l,this._onChangeCallback(),this}slerp(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=this.dot(e);o<0&&(n=-n,i=-i,s=-s,a=-a,o=-o);let h=1-t;if(o<.9995){let l=Math.acos(o),d=Math.sin(l);h=Math.sin(h*l)/d,t=Math.sin(t*l)/d,this._x=this._x*h+n*t,this._y=this._y*h+i*t,this._z=this._z*h+s*t,this._w=this._w*h+a*t,this._onChangeCallback()}else this._x=this._x*h+n*t,this._y=this._y*h+i*t,this._z=this._z*h+s*t,this._w=this._w*h+a*t,this.normalize();return this}slerpQuaternions(e,t,n){return this.copy(e).slerp(t,n)}random(){let e=2*Math.PI*Math.random(),t=2*Math.PI*Math.random(),n=Math.random(),i=Math.sqrt(1-n),s=Math.sqrt(n);return this.set(i*Math.sin(e),i*Math.cos(e),s*Math.sin(t),s*Math.cos(t))}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._w===this._w}fromArray(e,t=0){return this._x=e[t],this._y=e[t+1],this._z=e[t+2],this._w=e[t+3],this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._w,e}fromBufferAttribute(e,t){return this._x=e.getX(t),this._y=e.getY(t),this._z=e.getZ(t),this._w=e.getW(t),this._onChangeCallback(),this}toJSON(){return this.toArray()}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._w}},P=class r{constructor(e=0,t=0,n=0){r.prototype.isVector3=!0,this.x=e,this.y=t,this.z=n}set(e,t,n){return n===void 0&&(n=this.z),this.x=e,this.y=t,this.z=n,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this}multiplyVectors(e,t){return this.x=e.x*t.x,this.y=e.y*t.y,this.z=e.z*t.z,this}applyEuler(e){return this.applyQuaternion(Cf.setFromEuler(e))}applyAxisAngle(e,t){return this.applyQuaternion(Cf.setFromAxisAngle(e,t))}applyMatrix3(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[3]*n+s[6]*i,this.y=s[1]*t+s[4]*n+s[7]*i,this.z=s[2]*t+s[5]*n+s[8]*i,this}applyNormalMatrix(e){return this.applyMatrix3(e).normalize()}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=e.elements,a=1/(s[3]*t+s[7]*n+s[11]*i+s[15]);return this.x=(s[0]*t+s[4]*n+s[8]*i+s[12])*a,this.y=(s[1]*t+s[5]*n+s[9]*i+s[13])*a,this.z=(s[2]*t+s[6]*n+s[10]*i+s[14])*a,this}applyQuaternion(e){let t=this.x,n=this.y,i=this.z,s=e.x,a=e.y,o=e.z,h=e.w,l=2*(a*i-o*n),d=2*(o*t-s*i),f=2*(s*n-a*t);return this.x=t+h*l+a*f-o*d,this.y=n+h*d+o*l-s*f,this.z=i+h*f+s*d-a*l,this}project(e){return this.applyMatrix4(e.matrixWorldInverse).applyMatrix4(e.projectionMatrix)}unproject(e){return this.applyMatrix4(e.projectionMatrixInverse).applyMatrix4(e.matrixWorld)}transformDirection(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[4]*n+s[8]*i,this.y=s[1]*t+s[5]*n+s[9]*i,this.z=s[2]*t+s[6]*n+s[10]*i,this.normalize()}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this}divideScalar(e){return this.multiplyScalar(1/e)}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this}clamp(e,t){return this.x=Ut(this.x,e.x,t.x),this.y=Ut(this.y,e.y,t.y),this.z=Ut(this.z,e.z,t.z),this}clampScalar(e,t){return this.x=Ut(this.x,e,t),this.y=Ut(this.y,e,t),this.z=Ut(this.z,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Ut(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this}cross(e){return this.crossVectors(this,e)}crossVectors(e,t){let n=e.x,i=e.y,s=e.z,a=t.x,o=t.y,h=t.z;return this.x=i*h-s*o,this.y=s*a-n*h,this.z=n*o-i*a,this}projectOnVector(e){let t=e.lengthSq();if(t===0)return this.set(0,0,0);let n=e.dot(this)/t;return this.copy(e).multiplyScalar(n)}projectOnPlane(e){return Su.copy(this).projectOnVector(e),this.sub(Su)}reflect(e){return this.sub(Su.copy(e).multiplyScalar(2*this.dot(e)))}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(Ut(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y,i=this.z-e.z;return t*t+n*n+i*i}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)+Math.abs(this.z-e.z)}setFromSpherical(e){return this.setFromSphericalCoords(e.radius,e.phi,e.theta)}setFromSphericalCoords(e,t,n){let i=Math.sin(t)*e;return this.x=i*Math.sin(n),this.y=Math.cos(t)*e,this.z=i*Math.cos(n),this}setFromCylindrical(e){return this.setFromCylindricalCoords(e.radius,e.theta,e.y)}setFromCylindricalCoords(e,t,n){return this.x=e*Math.sin(t),this.y=n,this.z=e*Math.cos(t),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this}setFromMatrixScale(e){let t=this.setFromMatrixColumn(e,0).length(),n=this.setFromMatrixColumn(e,1).length(),i=this.setFromMatrixColumn(e,2).length();return this.x=t,this.y=n,this.z=i,this}setFromMatrixColumn(e,t){return this.fromArray(e.elements,4*t)}setFromMatrix3Column(e,t){return this.fromArray(e.elements,3*t)}setFromEuler(e){return this.x=e._x,this.y=e._y,this.z=e._z,this}setFromColor(e){return this.x=e.r,this.y=e.g,this.z=e.b,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this}randomDirection(){let e=Math.random()*Math.PI*2,t=2*Math.random()-1,n=Math.sqrt(1-t*t);return this.x=n*Math.cos(e),this.y=t,this.z=n*Math.sin(e),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z}},Su=new P,Cf=new _n,Dt=class r{constructor(e,t,n,i,s,a,o,h,l){r.prototype.isMatrix3=!0,this.elements=[1,0,0,0,1,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,h,l)}set(e,t,n,i,s,a,o,h,l){let d=this.elements;return d[0]=e,d[1]=i,d[2]=o,d[3]=t,d[4]=s,d[5]=h,d[6]=n,d[7]=a,d[8]=l,this}identity(){return this.set(1,0,0,0,1,0,0,0,1),this}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],this}extractBasis(e,t,n){return e.setFromMatrix3Column(this,0),t.setFromMatrix3Column(this,1),n.setFromMatrix3Column(this,2),this}setFromMatrix4(e){let t=e.elements;return this.set(t[0],t[4],t[8],t[1],t[5],t[9],t[2],t[6],t[10]),this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[3],h=n[6],l=n[1],d=n[4],f=n[7],v=n[2],g=n[5],M=n[8],x=i[0],u=i[3],m=i[6],_=i[1],S=i[4],w=i[7],A=i[2],C=i[5],z=i[8];return s[0]=a*x+o*_+h*A,s[3]=a*u+o*S+h*C,s[6]=a*m+o*w+h*z,s[1]=l*x+d*_+f*A,s[4]=l*u+d*S+f*C,s[7]=l*m+d*w+f*z,s[2]=v*x+g*_+M*A,s[5]=v*u+g*S+M*C,s[8]=v*m+g*w+M*z,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[3]*=e,t[6]*=e,t[1]*=e,t[4]*=e,t[7]*=e,t[2]*=e,t[5]*=e,t[8]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8];return t*a*d-t*o*l-n*s*d+n*o*h+i*s*l-i*a*h}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8],f=d*a-o*l,v=o*h-d*s,g=l*s-a*h,M=t*f+n*v+i*g;if(M===0)return this.set(0,0,0,0,0,0,0,0,0);let x=1/M;return e[0]=f*x,e[1]=(i*l-d*n)*x,e[2]=(o*n-i*a)*x,e[3]=v*x,e[4]=(d*t-i*h)*x,e[5]=(i*s-o*t)*x,e[6]=g*x,e[7]=(n*h-l*t)*x,e[8]=(a*t-n*s)*x,this}transpose(){let e,t=this.elements;return e=t[1],t[1]=t[3],t[3]=e,e=t[2],t[2]=t[6],t[6]=e,e=t[5],t[5]=t[7],t[7]=e,this}getNormalMatrix(e){return this.setFromMatrix4(e).invert().transpose()}transposeIntoArray(e){let t=this.elements;return e[0]=t[0],e[1]=t[3],e[2]=t[6],e[3]=t[1],e[4]=t[4],e[5]=t[7],e[6]=t[2],e[7]=t[5],e[8]=t[8],this}setUvTransform(e,t,n,i,s,a,o){let h=Math.cos(s),l=Math.sin(s);return this.set(n*h,n*l,-n*(h*a+l*o)+a+e,-i*l,i*h,-i*(-l*a+h*o)+o+t,0,0,1),this}scale(e,t){return this.premultiply(Eu.makeScale(e,t)),this}rotate(e){return this.premultiply(Eu.makeRotation(-e)),this}translate(e,t){return this.premultiply(Eu.makeTranslation(e,t)),this}makeTranslation(e,t){return e.isVector2?this.set(1,0,e.x,0,1,e.y,0,0,1):this.set(1,0,e,0,1,t,0,0,1),this}makeRotation(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,n,t,0,0,0,1),this}makeScale(e,t){return this.set(e,0,0,0,t,0,0,0,1),this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<9;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<9;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e}clone(){return new this.constructor().fromArray(this.elements)}},Eu=new Dt,Rf=new Dt().set(.4123908,.3575843,.1804808,.212639,.7151687,.0721923,.0193308,.1191948,.9505322),Pf=new Dt().set(3.2409699,-1.5373832,-.4986108,-.9692436,1.8759675,.0415551,.0556301,-.203977,1.0569715);function xg(){let r={enabled:!0,workingColorSpace:Ms,spaces:{},convert:function(i,s,a){return this.enabled!==!1&&s!==a&&s&&a&&(this.spaces[s].transfer===tn&&(i.r=Pr(i.r),i.g=Pr(i.g),i.b=Pr(i.b)),this.spaces[s].primaries!==this.spaces[a].primaries&&(i.applyMatrix3(this.spaces[s].toXYZ),i.applyMatrix3(this.spaces[a].fromXYZ)),this.spaces[a].transfer===tn&&(i.r=_a(i.r),i.g=_a(i.g),i.b=_a(i.b))),i},workingToColorSpace:function(i,s){return this.convert(i,this.workingColorSpace,s)},colorSpaceToWorking:function(i,s){return this.convert(i,s,this.workingColorSpace)},getPrimaries:function(i){return this.spaces[i].primaries},getTransfer:function(i){return i===""?Po:this.spaces[i].transfer},getToneMappingMode:function(i){return this.spaces[i].outputColorSpaceConfig.toneMappingMode||"standard"},getLuminanceCoefficients:function(i,s=this.workingColorSpace){return i.fromArray(this.spaces[s].luminanceCoefficients)},define:function(i){Object.assign(this.spaces,i)},_getMatrix:function(i,s,a){return i.copy(this.spaces[s].toXYZ).multiply(this.spaces[a].fromXYZ)},_getDrawingBufferColorSpace:function(i){return this.spaces[i].outputColorSpaceConfig.drawingBufferColorSpace},_getUnpackColorSpace:function(i=this.workingColorSpace){return this.spaces[i].workingColorSpaceConfig.unpackColorSpace},fromWorkingColorSpace:function(i,s){return Io("ColorManagement: .fromWorkingColorSpace() has been renamed to .workingToColorSpace()."),r.workingToColorSpace(i,s)},toWorkingColorSpace:function(i,s){return Io("ColorManagement: .toWorkingColorSpace() has been renamed to .colorSpaceToWorking()."),r.colorSpaceToWorking(i,s)}},e=[.64,.33,.3,.6,.15,.06],t=[.2126,.7152,.0722],n=[.3127,.329];return r.define({[Ms]:{primaries:e,whitePoint:n,transfer:Po,toXYZ:Rf,fromXYZ:Pf,luminanceCoefficients:t,workingColorSpaceConfig:{unpackColorSpace:An},outputColorSpaceConfig:{drawingBufferColorSpace:An}},[An]:{primaries:e,whitePoint:n,transfer:tn,toXYZ:Rf,fromXYZ:Pf,luminanceCoefficients:t,outputColorSpaceConfig:{drawingBufferColorSpace:An}}}),r}var Xt=xg();function Pr(r){return r<.04045?.0773993808*r:Math.pow(.9478672986*r+.0521327014,2.4)}function _a(r){return r<.0031308?12.92*r:1.055*Math.pow(r,.41666)-.055}var ia,Ec=class{static getDataURL(e,t="image/png"){if(/^data:/i.test(e.src)||typeof HTMLCanvasElement>"u")return e.src;let n;if(e instanceof HTMLCanvasElement)n=e;else{ia===void 0&&(ia=Ma("canvas")),ia.width=e.width,ia.height=e.height;let i=ia.getContext("2d");e instanceof ImageData?i.putImageData(e,0,0):i.drawImage(e,0,0,e.width,e.height),n=ia}return n.toDataURL(t)}static sRGBToLinear(e){if(typeof HTMLImageElement<"u"&&e instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&e instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&e instanceof ImageBitmap){let t=Ma("canvas");t.width=e.width,t.height=e.height;let n=t.getContext("2d");n.drawImage(e,0,0,e.width,e.height);let i=n.getImageData(0,0,e.width,e.height),s=i.data;for(let a=0;a<s.length;a++)s[a]=255*Pr(s[a]/255);return n.putImageData(i,0,0),t}if(e.data){let t=e.data.slice(0);for(let n=0;n<t.length;n++)t instanceof Uint8Array||t instanceof Uint8ClampedArray?t[n]=Math.floor(255*Pr(t[n]/255)):t[n]=Pr(t[n]);return{data:t,width:e.width,height:e.height}}return _t("ImageUtils.sRGBToLinear(): Unsupported image type. No color space conversion applied."),e}},yg=0,Ea=class{constructor(e=null){this.isSource=!0,Object.defineProperty(this,"id",{value:yg++}),this.uuid=Us(),this.data=e,this.dataReady=!0,this.version=0}getSize(e){let t=this.data;return typeof HTMLVideoElement<"u"&&t instanceof HTMLVideoElement?e.set(t.videoWidth,t.videoHeight,0):typeof VideoFrame<"u"&&t instanceof VideoFrame?e.set(t.displayHeight,t.displayWidth,0):t!==null?e.set(t.width,t.height,t.depth||0):e.set(0,0,0),e}set needsUpdate(e){e===!0&&this.version++}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.images[this.uuid]!==void 0)return e.images[this.uuid];let n={uuid:this.uuid,url:""},i=this.data;if(i!==null){let s;if(Array.isArray(i)){s=[];for(let a=0,o=i.length;a<o;a++)i[a].isDataTexture?s.push(Tu(i[a].image)):s.push(Tu(i[a]))}else s=Tu(i);n.url=s}return t||(e.images[this.uuid]=n),n}};function Tu(r){return typeof HTMLImageElement<"u"&&r instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&r instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&r instanceof ImageBitmap?Ec.getDataURL(r):r.data?{data:Array.from(r.data),width:r.width,height:r.height,type:r.data.constructor.name}:(_t("Texture: Unable to serialize Texture."),{})}var Mg=0,wu=new P,Kn=class r extends ir{constructor(e=r.DEFAULT_IMAGE,t=r.DEFAULT_MAPPING,n=1001,i=1001,s=1006,a=1008,o=1023,h=1009,l=r.DEFAULT_ANISOTROPY,d=""){super(),this.isTexture=!0,Object.defineProperty(this,"id",{value:Mg++}),this.uuid=Us(),this.name="",this.source=new Ea(e),this.mipmaps=[],this.mapping=t,this.channel=0,this.wrapS=n,this.wrapT=i,this.magFilter=s,this.minFilter=a,this.anisotropy=l,this.format=o,this.internalFormat=null,this.type=h,this.offset=new Ne(0,0),this.repeat=new Ne(1,1),this.center=new Ne(0,0),this.rotation=0,this.matrixAutoUpdate=!0,this.matrix=new Dt,this.generateMipmaps=!0,this.premultiplyAlpha=!1,this.flipY=!0,this.unpackAlignment=4,this.colorSpace=d,this.userData={},this.updateRanges=[],this.version=0,this.onUpdate=null,this.renderTarget=null,this.isRenderTargetTexture=!1,this.isArrayTexture=!!(e&&e.depth&&e.depth>1),this.pmremVersion=0}get width(){return this.source.getSize(wu).x}get height(){return this.source.getSize(wu).y}get depth(){return this.source.getSize(wu).z}get image(){return this.source.data}set image(e=null){this.source.data=e}updateMatrix(){this.matrix.setUvTransform(this.offset.x,this.offset.y,this.repeat.x,this.repeat.y,this.rotation,this.center.x,this.center.y)}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}clone(){return new this.constructor().copy(this)}copy(e){return this.name=e.name,this.source=e.source,this.mipmaps=e.mipmaps.slice(0),this.mapping=e.mapping,this.channel=e.channel,this.wrapS=e.wrapS,this.wrapT=e.wrapT,this.magFilter=e.magFilter,this.minFilter=e.minFilter,this.anisotropy=e.anisotropy,this.format=e.format,this.internalFormat=e.internalFormat,this.type=e.type,this.offset.copy(e.offset),this.repeat.copy(e.repeat),this.center.copy(e.center),this.rotation=e.rotation,this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrix.copy(e.matrix),this.generateMipmaps=e.generateMipmaps,this.premultiplyAlpha=e.premultiplyAlpha,this.flipY=e.flipY,this.unpackAlignment=e.unpackAlignment,this.colorSpace=e.colorSpace,this.renderTarget=e.renderTarget,this.isRenderTargetTexture=e.isRenderTargetTexture,this.isArrayTexture=e.isArrayTexture,this.userData=JSON.parse(JSON.stringify(e.userData)),this.needsUpdate=!0,this}setValues(e){for(let t in e){let n=e[t];if(n===void 0){_t(`Texture.setValues(): parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&n&&i.isVector2&&n.isVector2||i&&n&&i.isVector3&&n.isVector3||i&&n&&i.isMatrix3&&n.isMatrix3?i.copy(n):this[t]=n:_t(`Texture.setValues(): property '${t}' does not exist.`)}}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.textures[this.uuid]!==void 0)return e.textures[this.uuid];let n={metadata:{version:4.7,type:"Texture",generator:"Texture.toJSON"},uuid:this.uuid,name:this.name,image:this.source.toJSON(e).uuid,mapping:this.mapping,channel:this.channel,repeat:[this.repeat.x,this.repeat.y],offset:[this.offset.x,this.offset.y],center:[this.center.x,this.center.y],rotation:this.rotation,wrap:[this.wrapS,this.wrapT],format:this.format,internalFormat:this.internalFormat,type:this.type,colorSpace:this.colorSpace,minFilter:this.minFilter,magFilter:this.magFilter,anisotropy:this.anisotropy,flipY:this.flipY,generateMipmaps:this.generateMipmaps,premultiplyAlpha:this.premultiplyAlpha,unpackAlignment:this.unpackAlignment};return Object.keys(this.userData).length>0&&(n.userData=this.userData),t||(e.textures[this.uuid]=n),n}dispose(){this.dispatchEvent({type:"dispose"})}transformUv(e){if(this.mapping!==Ad)return e;if(e.applyMatrix3(this.matrix),e.x<0||e.x>1)switch(this.wrapS){case xa:e.x=e.x-Math.floor(e.x);break;case Jr:e.x=e.x<0?0:1;break;case bc:Math.abs(Math.floor(e.x)%2)===1?e.x=Math.ceil(e.x)-e.x:e.x=e.x-Math.floor(e.x)}if(e.y<0||e.y>1)switch(this.wrapT){case xa:e.y=e.y-Math.floor(e.y);break;case Jr:e.y=e.y<0?0:1;break;case bc:Math.abs(Math.floor(e.y)%2)===1?e.y=Math.ceil(e.y)-e.y:e.y=e.y-Math.floor(e.y)}return this.flipY&&(e.y=1-e.y),e}set needsUpdate(e){e===!0&&(this.version++,this.source.needsUpdate=!0)}set needsPMREMUpdate(e){e===!0&&this.pmremVersion++}};Kn.DEFAULT_IMAGE=null,Kn.DEFAULT_MAPPING=Ad,Kn.DEFAULT_ANISOTROPY=1;var an=class r{constructor(e=0,t=0,n=0,i=1){r.prototype.isVector4=!0,this.x=e,this.y=t,this.z=n,this.w=i}get width(){return this.z}set width(e){this.z=e}get height(){return this.w}set height(e){this.w=e}set(e,t,n,i){return this.x=e,this.y=t,this.z=n,this.w=i,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this.w=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setW(e){return this.w=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;case 3:this.w=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;case 3:return this.w;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z,this.w)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this.w=e.w!==void 0?e.w:1,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this.w+=e.w,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this.w+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this.w=e.w+t.w,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this.w+=e.w*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this.w-=e.w,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this.w-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this.w=e.w-t.w,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this.w*=e.w,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this.w*=e,this}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=this.w,a=e.elements;return this.x=a[0]*t+a[4]*n+a[8]*i+a[12]*s,this.y=a[1]*t+a[5]*n+a[9]*i+a[13]*s,this.z=a[2]*t+a[6]*n+a[10]*i+a[14]*s,this.w=a[3]*t+a[7]*n+a[11]*i+a[15]*s,this}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this.w/=e.w,this}divideScalar(e){return this.multiplyScalar(1/e)}setAxisAngleFromQuaternion(e){this.w=2*Math.acos(e.w);let t=Math.sqrt(1-e.w*e.w);return t<1e-4?(this.x=1,this.y=0,this.z=0):(this.x=e.x/t,this.y=e.y/t,this.z=e.z/t),this}setAxisAngleFromRotationMatrix(e){let t,n,i,s,h=e.elements,l=h[0],d=h[4],f=h[8],v=h[1],g=h[5],M=h[9],x=h[2],u=h[6],m=h[10];if(Math.abs(d-v)<.01&&Math.abs(f-x)<.01&&Math.abs(M-u)<.01){if(Math.abs(d+v)<.1&&Math.abs(f+x)<.1&&Math.abs(M+u)<.1&&Math.abs(l+g+m-3)<.1)return this.set(1,0,0,0),this;t=Math.PI;let S=(l+1)/2,w=(g+1)/2,A=(m+1)/2,C=(d+v)/4,z=(f+x)/4,V=(M+u)/4;return S>w&&S>A?S<.01?(n=0,i=.707106781,s=.707106781):(n=Math.sqrt(S),i=C/n,s=z/n):w>A?w<.01?(n=.707106781,i=0,s=.707106781):(i=Math.sqrt(w),n=C/i,s=V/i):A<.01?(n=.707106781,i=.707106781,s=0):(s=Math.sqrt(A),n=z/s,i=V/s),this.set(n,i,s,t),this}let _=Math.sqrt((u-M)*(u-M)+(f-x)*(f-x)+(v-d)*(v-d));return Math.abs(_)<.001&&(_=1),this.x=(u-M)/_,this.y=(f-x)/_,this.z=(v-d)/_,this.w=Math.acos((l+g+m-1)/2),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this.w=t[15],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this.w=Math.min(this.w,e.w),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this.w=Math.max(this.w,e.w),this}clamp(e,t){return this.x=Ut(this.x,e.x,t.x),this.y=Ut(this.y,e.y,t.y),this.z=Ut(this.z,e.z,t.z),this.w=Ut(this.w,e.w,t.w),this}clampScalar(e,t){return this.x=Ut(this.x,e,t),this.y=Ut(this.y,e,t),this.z=Ut(this.z,e,t),this.w=Ut(this.w,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Ut(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this.w=Math.floor(this.w),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this.w=Math.ceil(this.w),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this.w=Math.round(this.w),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this.w=Math.trunc(this.w),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this.w=-this.w,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z+this.w*e.w}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)+Math.abs(this.w)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this.w+=(e.w-this.w)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this.w=e.w+(t.w-e.w)*n,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z&&e.w===this.w}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this.w=e[t+3],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e[t+3]=this.w,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this.w=e.getW(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this.w=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z,yield this.w}},Tc=class extends ir{constructor(e=1,t=1,n={}){super(),n=Object.assign({generateMipmaps:!1,internalFormat:null,minFilter:Bn,depthBuffer:!0,stencilBuffer:!1,resolveDepthBuffer:!0,resolveStencilBuffer:!0,depthTexture:null,samples:0,count:1,depth:1,multiview:!1},n),this.isRenderTarget=!0,this.width=e,this.height=t,this.depth=n.depth,this.scissor=new an(0,0,e,t),this.scissorTest=!1,this.viewport=new an(0,0,e,t),this.textures=[];let i={width:e,height:t,depth:n.depth},s=new Kn(i),a=n.count;for(let o=0;o<a;o++)this.textures[o]=s.clone(),this.textures[o].isRenderTargetTexture=!0,this.textures[o].renderTarget=this;this._setTextureOptions(n),this.depthBuffer=n.depthBuffer,this.stencilBuffer=n.stencilBuffer,this.resolveDepthBuffer=n.resolveDepthBuffer,this.resolveStencilBuffer=n.resolveStencilBuffer,this._depthTexture=null,this.depthTexture=n.depthTexture,this.samples=n.samples,this.multiview=n.multiview}_setTextureOptions(e={}){let t={minFilter:Bn,generateMipmaps:!1,flipY:!1,internalFormat:null};e.mapping!==void 0&&(t.mapping=e.mapping),e.wrapS!==void 0&&(t.wrapS=e.wrapS),e.wrapT!==void 0&&(t.wrapT=e.wrapT),e.wrapR!==void 0&&(t.wrapR=e.wrapR),e.magFilter!==void 0&&(t.magFilter=e.magFilter),e.minFilter!==void 0&&(t.minFilter=e.minFilter),e.format!==void 0&&(t.format=e.format),e.type!==void 0&&(t.type=e.type),e.anisotropy!==void 0&&(t.anisotropy=e.anisotropy),e.colorSpace!==void 0&&(t.colorSpace=e.colorSpace),e.flipY!==void 0&&(t.flipY=e.flipY),e.generateMipmaps!==void 0&&(t.generateMipmaps=e.generateMipmaps),e.internalFormat!==void 0&&(t.internalFormat=e.internalFormat);for(let n=0;n<this.textures.length;n++)this.textures[n].setValues(t)}get texture(){return this.textures[0]}set texture(e){this.textures[0]=e}set depthTexture(e){this._depthTexture!==null&&(this._depthTexture.renderTarget=null),e!==null&&(e.renderTarget=this),this._depthTexture=e}get depthTexture(){return this._depthTexture}setSize(e,t,n=1){if(this.width!==e||this.height!==t||this.depth!==n){this.width=e,this.height=t,this.depth=n;for(let i=0,s=this.textures.length;i<s;i++)this.textures[i].image.width=e,this.textures[i].image.height=t,this.textures[i].image.depth=n,this.textures[i].isData3DTexture!==!0&&(this.textures[i].isArrayTexture=this.textures[i].image.depth>1);this.dispose()}this.viewport.set(0,0,e,t),this.scissor.set(0,0,e,t)}clone(){return new this.constructor().copy(this)}copy(e){this.width=e.width,this.height=e.height,this.depth=e.depth,this.scissor.copy(e.scissor),this.scissorTest=e.scissorTest,this.viewport.copy(e.viewport),this.textures.length=0;for(let t=0,n=e.textures.length;t<n;t++){this.textures[t]=e.textures[t].clone(),this.textures[t].isRenderTargetTexture=!0,this.textures[t].renderTarget=this;let i=Object.assign({},e.textures[t].image);this.textures[t].source=new Ea(i)}return this.depthBuffer=e.depthBuffer,this.stencilBuffer=e.stencilBuffer,this.resolveDepthBuffer=e.resolveDepthBuffer,this.resolveStencilBuffer=e.resolveStencilBuffer,e.depthTexture!==null&&(this.depthTexture=e.depthTexture.clone()),this.samples=e.samples,this}dispose(){this.dispatchEvent({type:"dispose"})}},Gn=class extends Tc{constructor(e=1,t=1,n={}){super(e,t,n),this.isWebGLRenderTarget=!0}},Lo=class extends Kn{constructor(e=null,t=1,n=1,i=1){super(null),this.isDataArrayTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=Ui,this.minFilter=Ui,this.wrapR=Jr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1,this.layerUpdates=new Set}addLayerUpdate(e){this.layerUpdates.add(e)}clearLayerUpdates(){this.layerUpdates.clear()}};var wc=class extends Kn{constructor(e=null,t=1,n=1,i=1){super(null),this.isData3DTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=Ui,this.minFilter=Ui,this.wrapR=Jr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}};var lt=class r{constructor(e,t,n,i,s,a,o,h,l,d,f,v,g,M,x,u){r.prototype.isMatrix4=!0,this.elements=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,h,l,d,f,v,g,M,x,u)}set(e,t,n,i,s,a,o,h,l,d,f,v,g,M,x,u){let m=this.elements;return m[0]=e,m[4]=t,m[8]=n,m[12]=i,m[1]=s,m[5]=a,m[9]=o,m[13]=h,m[2]=l,m[6]=d,m[10]=f,m[14]=v,m[3]=g,m[7]=M,m[11]=x,m[15]=u,this}identity(){return this.set(1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1),this}clone(){return new r().fromArray(this.elements)}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],t[9]=n[9],t[10]=n[10],t[11]=n[11],t[12]=n[12],t[13]=n[13],t[14]=n[14],t[15]=n[15],this}copyPosition(e){let t=this.elements,n=e.elements;return t[12]=n[12],t[13]=n[13],t[14]=n[14],this}setFromMatrix3(e){let t=e.elements;return this.set(t[0],t[3],t[6],0,t[1],t[4],t[7],0,t[2],t[5],t[8],0,0,0,0,1),this}extractBasis(e,t,n){return this.determinant()===0?(e.set(1,0,0),t.set(0,1,0),n.set(0,0,1),this):(e.setFromMatrixColumn(this,0),t.setFromMatrixColumn(this,1),n.setFromMatrixColumn(this,2),this)}makeBasis(e,t,n){return this.set(e.x,t.x,n.x,0,e.y,t.y,n.y,0,e.z,t.z,n.z,0,0,0,0,1),this}extractRotation(e){if(e.determinant()===0)return this.identity();let t=this.elements,n=e.elements,i=1/ra.setFromMatrixColumn(e,0).length(),s=1/ra.setFromMatrixColumn(e,1).length(),a=1/ra.setFromMatrixColumn(e,2).length();return t[0]=n[0]*i,t[1]=n[1]*i,t[2]=n[2]*i,t[3]=0,t[4]=n[4]*s,t[5]=n[5]*s,t[6]=n[6]*s,t[7]=0,t[8]=n[8]*a,t[9]=n[9]*a,t[10]=n[10]*a,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromEuler(e){let t=this.elements,n=e.x,i=e.y,s=e.z,a=Math.cos(n),o=Math.sin(n),h=Math.cos(i),l=Math.sin(i),d=Math.cos(s),f=Math.sin(s);if(e.order==="XYZ"){let v=a*d,g=a*f,M=o*d,x=o*f;t[0]=h*d,t[4]=-h*f,t[8]=l,t[1]=g+M*l,t[5]=v-x*l,t[9]=-o*h,t[2]=x-v*l,t[6]=M+g*l,t[10]=a*h}else if(e.order==="YXZ"){let v=h*d,g=h*f,M=l*d,x=l*f;t[0]=v+x*o,t[4]=M*o-g,t[8]=a*l,t[1]=a*f,t[5]=a*d,t[9]=-o,t[2]=g*o-M,t[6]=x+v*o,t[10]=a*h}else if(e.order==="ZXY"){let v=h*d,g=h*f,M=l*d,x=l*f;t[0]=v-x*o,t[4]=-a*f,t[8]=M+g*o,t[1]=g+M*o,t[5]=a*d,t[9]=x-v*o,t[2]=-a*l,t[6]=o,t[10]=a*h}else if(e.order==="ZYX"){let v=a*d,g=a*f,M=o*d,x=o*f;t[0]=h*d,t[4]=M*l-g,t[8]=v*l+x,t[1]=h*f,t[5]=x*l+v,t[9]=g*l-M,t[2]=-l,t[6]=o*h,t[10]=a*h}else if(e.order==="YZX"){let v=a*h,g=a*l,M=o*h,x=o*l;t[0]=h*d,t[4]=x-v*f,t[8]=M*f+g,t[1]=f,t[5]=a*d,t[9]=-o*d,t[2]=-l*d,t[6]=g*f+M,t[10]=v-x*f}else if(e.order==="XZY"){let v=a*h,g=a*l,M=o*h,x=o*l;t[0]=h*d,t[4]=-f,t[8]=l*d,t[1]=v*f+x,t[5]=a*d,t[9]=g*f-M,t[2]=M*f-g,t[6]=o*d,t[10]=x*f+v}return t[3]=0,t[7]=0,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromQuaternion(e){return this.compose(bg,e,Sg)}lookAt(e,t,n){let i=this.elements;return xi.subVectors(e,t),xi.lengthSq()===0&&(xi.z=1),xi.normalize(),Gr.crossVectors(n,xi),Gr.lengthSq()===0&&(Math.abs(n.z)===1?xi.x+=1e-4:xi.z+=1e-4,xi.normalize(),Gr.crossVectors(n,xi)),Gr.normalize(),Vl.crossVectors(xi,Gr),i[0]=Gr.x,i[4]=Vl.x,i[8]=xi.x,i[1]=Gr.y,i[5]=Vl.y,i[9]=xi.y,i[2]=Gr.z,i[6]=Vl.z,i[10]=xi.z,this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[4],h=n[8],l=n[12],d=n[1],f=n[5],v=n[9],g=n[13],M=n[2],x=n[6],u=n[10],m=n[14],_=n[3],S=n[7],w=n[11],A=n[15],C=i[0],z=i[4],V=i[8],F=i[12],J=i[1],ae=i[5],ie=i[9],Q=i[13],re=i[2],ce=i[6],ue=i[10],ee=i[14],ve=i[3],_e=i[7],ze=i[11],Be=i[15];return s[0]=a*C+o*J+h*re+l*ve,s[4]=a*z+o*ae+h*ce+l*_e,s[8]=a*V+o*ie+h*ue+l*ze,s[12]=a*F+o*Q+h*ee+l*Be,s[1]=d*C+f*J+v*re+g*ve,s[5]=d*z+f*ae+v*ce+g*_e,s[9]=d*V+f*ie+v*ue+g*ze,s[13]=d*F+f*Q+v*ee+g*Be,s[2]=M*C+x*J+u*re+m*ve,s[6]=M*z+x*ae+u*ce+m*_e,s[10]=M*V+x*ie+u*ue+m*ze,s[14]=M*F+x*Q+u*ee+m*Be,s[3]=_*C+S*J+w*re+A*ve,s[7]=_*z+S*ae+w*ce+A*_e,s[11]=_*V+S*ie+w*ue+A*ze,s[15]=_*F+S*Q+w*ee+A*Be,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[4]*=e,t[8]*=e,t[12]*=e,t[1]*=e,t[5]*=e,t[9]*=e,t[13]*=e,t[2]*=e,t[6]*=e,t[10]*=e,t[14]*=e,t[3]*=e,t[7]*=e,t[11]*=e,t[15]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[4],i=e[8],s=e[12],a=e[1],o=e[5],h=e[9],l=e[13],d=e[2],f=e[6],v=e[10],g=e[14],M=e[3],x=e[7],u=e[11],m=e[15],_=h*g-l*v,S=o*g-l*f,w=o*v-h*f,A=a*g-l*d,C=a*v-h*d,z=a*f-o*d;return t*(x*_-u*S+m*w)-n*(M*_-u*A+m*C)+i*(M*S-x*A+m*z)-s*(M*w-x*C+u*z)}transpose(){let e=this.elements,t;return t=e[1],e[1]=e[4],e[4]=t,t=e[2],e[2]=e[8],e[8]=t,t=e[6],e[6]=e[9],e[9]=t,t=e[3],e[3]=e[12],e[12]=t,t=e[7],e[7]=e[13],e[13]=t,t=e[11],e[11]=e[14],e[14]=t,this}setPosition(e,t,n){let i=this.elements;return e.isVector3?(i[12]=e.x,i[13]=e.y,i[14]=e.z):(i[12]=e,i[13]=t,i[14]=n),this}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8],f=e[9],v=e[10],g=e[11],M=e[12],x=e[13],u=e[14],m=e[15],_=t*o-n*a,S=t*h-i*a,w=t*l-s*a,A=n*h-i*o,C=n*l-s*o,z=i*l-s*h,V=d*x-f*M,F=d*u-v*M,J=d*m-g*M,ae=f*u-v*x,ie=f*m-g*x,Q=v*m-g*u,re=_*Q-S*ie+w*ae+A*J-C*F+z*V;if(re===0)return this.set(0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0);let ce=1/re;return e[0]=(o*Q-h*ie+l*ae)*ce,e[1]=(i*ie-n*Q-s*ae)*ce,e[2]=(x*z-u*C+m*A)*ce,e[3]=(v*C-f*z-g*A)*ce,e[4]=(h*J-a*Q-l*F)*ce,e[5]=(t*Q-i*J+s*F)*ce,e[6]=(u*w-M*z-m*S)*ce,e[7]=(d*z-v*w+g*S)*ce,e[8]=(a*ie-o*J+l*V)*ce,e[9]=(n*J-t*ie-s*V)*ce,e[10]=(M*C-x*w+m*_)*ce,e[11]=(f*w-d*C-g*_)*ce,e[12]=(o*F-a*ae-h*V)*ce,e[13]=(t*ae-n*F+i*V)*ce,e[14]=(x*S-M*A-u*_)*ce,e[15]=(d*A-f*S+v*_)*ce,this}scale(e){let t=this.elements,n=e.x,i=e.y,s=e.z;return t[0]*=n,t[4]*=i,t[8]*=s,t[1]*=n,t[5]*=i,t[9]*=s,t[2]*=n,t[6]*=i,t[10]*=s,t[3]*=n,t[7]*=i,t[11]*=s,this}getMaxScaleOnAxis(){let e=this.elements,t=e[0]*e[0]+e[1]*e[1]+e[2]*e[2],n=e[4]*e[4]+e[5]*e[5]+e[6]*e[6],i=e[8]*e[8]+e[9]*e[9]+e[10]*e[10];return Math.sqrt(Math.max(t,n,i))}makeTranslation(e,t,n){return e.isVector3?this.set(1,0,0,e.x,0,1,0,e.y,0,0,1,e.z,0,0,0,1):this.set(1,0,0,e,0,1,0,t,0,0,1,n,0,0,0,1),this}makeRotationX(e){let t=Math.cos(e),n=Math.sin(e);return this.set(1,0,0,0,0,t,-n,0,0,n,t,0,0,0,0,1),this}makeRotationY(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,0,n,0,0,1,0,0,-n,0,t,0,0,0,0,1),this}makeRotationZ(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,0,n,t,0,0,0,0,1,0,0,0,0,1),this}makeRotationAxis(e,t){let n=Math.cos(t),i=Math.sin(t),s=1-n,a=e.x,o=e.y,h=e.z,l=s*a,d=s*o;return this.set(l*a+n,l*o-i*h,l*h+i*o,0,l*o+i*h,d*o+n,d*h-i*a,0,l*h-i*o,d*h+i*a,s*h*h+n,0,0,0,0,1),this}makeScale(e,t,n){return this.set(e,0,0,0,0,t,0,0,0,0,n,0,0,0,0,1),this}makeShear(e,t,n,i,s,a){return this.set(1,n,s,0,e,1,a,0,t,i,1,0,0,0,0,1),this}compose(e,t,n){let i=this.elements,s=t._x,a=t._y,o=t._z,h=t._w,l=s+s,d=a+a,f=o+o,v=s*l,g=s*d,M=s*f,x=a*d,u=a*f,m=o*f,_=h*l,S=h*d,w=h*f,A=n.x,C=n.y,z=n.z;return i[0]=(1-(x+m))*A,i[1]=(g+w)*A,i[2]=(M-S)*A,i[3]=0,i[4]=(g-w)*C,i[5]=(1-(v+m))*C,i[6]=(u+_)*C,i[7]=0,i[8]=(M+S)*z,i[9]=(u-_)*z,i[10]=(1-(v+x))*z,i[11]=0,i[12]=e.x,i[13]=e.y,i[14]=e.z,i[15]=1,this}decompose(e,t,n){let i=this.elements;e.x=i[12],e.y=i[13],e.z=i[14];let s=this.determinant();if(s===0)return n.set(1,1,1),t.identity(),this;let a=ra.set(i[0],i[1],i[2]).length(),o=ra.set(i[4],i[5],i[6]).length(),h=ra.set(i[8],i[9],i[10]).length();s<0&&(a=-a),Hi.copy(this);let l=1/a,d=1/o,f=1/h;return Hi.elements[0]*=l,Hi.elements[1]*=l,Hi.elements[2]*=l,Hi.elements[4]*=d,Hi.elements[5]*=d,Hi.elements[6]*=d,Hi.elements[8]*=f,Hi.elements[9]*=f,Hi.elements[10]*=f,t.setFromRotationMatrix(Hi),n.x=a,n.y=o,n.z=h,this}makePerspective(e,t,n,i,s,a,o=2e3,h=!1){let l=this.elements,d=2*s/(t-e),f=2*s/(n-i),v=(t+e)/(t-e),g=(n+i)/(n-i),M,x;if(h)M=s/(a-s),x=a*s/(a-s);else if(o===Ir)M=-(a+s)/(a-s),x=-2*a*s/(a-s);else{if(o!==ya)throw new Error("THREE.Matrix4.makePerspective(): Invalid coordinate system: "+o);M=-a/(a-s),x=-a*s/(a-s)}return l[0]=d,l[4]=0,l[8]=v,l[12]=0,l[1]=0,l[5]=f,l[9]=g,l[13]=0,l[2]=0,l[6]=0,l[10]=M,l[14]=x,l[3]=0,l[7]=0,l[11]=-1,l[15]=0,this}makeOrthographic(e,t,n,i,s,a,o=2e3,h=!1){let l=this.elements,d=2/(t-e),f=2/(n-i),v=-(t+e)/(t-e),g=-(n+i)/(n-i),M,x;if(h)M=1/(a-s),x=a/(a-s);else if(o===Ir)M=-2/(a-s),x=-(a+s)/(a-s);else{if(o!==ya)throw new Error("THREE.Matrix4.makeOrthographic(): Invalid coordinate system: "+o);M=-1/(a-s),x=-s/(a-s)}return l[0]=d,l[4]=0,l[8]=0,l[12]=v,l[1]=0,l[5]=f,l[9]=0,l[13]=g,l[2]=0,l[6]=0,l[10]=M,l[14]=x,l[3]=0,l[7]=0,l[11]=0,l[15]=1,this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<16;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<16;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e[t+9]=n[9],e[t+10]=n[10],e[t+11]=n[11],e[t+12]=n[12],e[t+13]=n[13],e[t+14]=n[14],e[t+15]=n[15],e}},ra=new P,Hi=new lt,bg=new P(0,0,0),Sg=new P(1,1,1),Gr=new P,Vl=new P,xi=new P,If=new lt,Lf=new _n,$n=class r{constructor(e=0,t=0,n=0,i=r.DEFAULT_ORDER){this.isEuler=!0,this._x=e,this._y=t,this._z=n,this._order=i}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get order(){return this._order}set order(e){this._order=e,this._onChangeCallback()}set(e,t,n,i=this._order){return this._x=e,this._y=t,this._z=n,this._order=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._order)}copy(e){return this._x=e._x,this._y=e._y,this._z=e._z,this._order=e._order,this._onChangeCallback(),this}setFromRotationMatrix(e,t=this._order,n=!0){let i=e.elements,s=i[0],a=i[4],o=i[8],h=i[1],l=i[5],d=i[9],f=i[2],v=i[6],g=i[10];switch(t){case"XYZ":this._y=Math.asin(Ut(o,-1,1)),Math.abs(o)<.9999999?(this._x=Math.atan2(-d,g),this._z=Math.atan2(-a,s)):(this._x=Math.atan2(v,l),this._z=0);break;case"YXZ":this._x=Math.asin(-Ut(d,-1,1)),Math.abs(d)<.9999999?(this._y=Math.atan2(o,g),this._z=Math.atan2(h,l)):(this._y=Math.atan2(-f,s),this._z=0);break;case"ZXY":this._x=Math.asin(Ut(v,-1,1)),Math.abs(v)<.9999999?(this._y=Math.atan2(-f,g),this._z=Math.atan2(-a,l)):(this._y=0,this._z=Math.atan2(h,s));break;case"ZYX":this._y=Math.asin(-Ut(f,-1,1)),Math.abs(f)<.9999999?(this._x=Math.atan2(v,g),this._z=Math.atan2(h,s)):(this._x=0,this._z=Math.atan2(-a,l));break;case"YZX":this._z=Math.asin(Ut(h,-1,1)),Math.abs(h)<.9999999?(this._x=Math.atan2(-d,l),this._y=Math.atan2(-f,s)):(this._x=0,this._y=Math.atan2(o,g));break;case"XZY":this._z=Math.asin(-Ut(a,-1,1)),Math.abs(a)<.9999999?(this._x=Math.atan2(v,l),this._y=Math.atan2(o,s)):(this._x=Math.atan2(-d,g),this._y=0);break;default:_t("Euler: .setFromRotationMatrix() encountered an unknown order: "+t)}return this._order=t,n===!0&&this._onChangeCallback(),this}setFromQuaternion(e,t,n){return If.makeRotationFromQuaternion(e),this.setFromRotationMatrix(If,t,n)}setFromVector3(e,t=this._order){return this.set(e.x,e.y,e.z,t)}reorder(e){return Lf.setFromEuler(this),this.setFromQuaternion(Lf,e)}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._order===this._order}fromArray(e){return this._x=e[0],this._y=e[1],this._z=e[2],e[3]!==void 0&&(this._order=e[3]),this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._order,e}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._order}};$n.DEFAULT_ORDER="XYZ";var Ta=class{constructor(){this.mask=1}set(e){this.mask=1<<e>>>0}enable(e){this.mask|=1<<e}enableAll(){this.mask=-1}toggle(e){this.mask^=1<<e}disable(e){this.mask&=~(1<<e)}disableAll(){this.mask=0}test(e){return(this.mask&e.mask)!==0}isEnabled(e){return!!(this.mask&1<<e)}},Eg=0,Df=new P,sa=new _n,Er=new lt,Wl=new P,_o=new P,Tg=new P,wg=new _n,Uf=new P(1,0,0),Nf=new P(0,1,0),Ff=new P(0,0,1),Of={type:"added"},Ag={type:"removed"},aa={type:"childadded",child:null},Au={type:"childremoved",child:null},En=class r extends ir{constructor(){super(),this.isObject3D=!0,Object.defineProperty(this,"id",{value:Eg++}),this.uuid=Us(),this.name="",this.type="Object3D",this.parent=null,this.children=[],this.up=r.DEFAULT_UP.clone();let e=new P,t=new $n,n=new _n,i=new P(1,1,1);t._onChange(function(){n.setFromEuler(t,!1)}),n._onChange(function(){t.setFromQuaternion(n,void 0,!1)}),Object.defineProperties(this,{position:{configurable:!0,enumerable:!0,value:e},rotation:{configurable:!0,enumerable:!0,value:t},quaternion:{configurable:!0,enumerable:!0,value:n},scale:{configurable:!0,enumerable:!0,value:i},modelViewMatrix:{value:new lt},normalMatrix:{value:new Dt}}),this.matrix=new lt,this.matrixWorld=new lt,this.matrixAutoUpdate=r.DEFAULT_MATRIX_AUTO_UPDATE,this.matrixWorldAutoUpdate=r.DEFAULT_MATRIX_WORLD_AUTO_UPDATE,this.matrixWorldNeedsUpdate=!1,this.layers=new Ta,this.visible=!0,this.castShadow=!1,this.receiveShadow=!1,this.frustumCulled=!0,this.renderOrder=0,this.animations=[],this.customDepthMaterial=void 0,this.customDistanceMaterial=void 0,this.static=!1,this.userData={},this.pivot=null}onBeforeShadow(){}onAfterShadow(){}onBeforeRender(){}onAfterRender(){}applyMatrix4(e){this.matrixAutoUpdate&&this.updateMatrix(),this.matrix.premultiply(e),this.matrix.decompose(this.position,this.quaternion,this.scale)}applyQuaternion(e){return this.quaternion.premultiply(e),this}setRotationFromAxisAngle(e,t){this.quaternion.setFromAxisAngle(e,t)}setRotationFromEuler(e){this.quaternion.setFromEuler(e,!0)}setRotationFromMatrix(e){this.quaternion.setFromRotationMatrix(e)}setRotationFromQuaternion(e){this.quaternion.copy(e)}rotateOnAxis(e,t){return sa.setFromAxisAngle(e,t),this.quaternion.multiply(sa),this}rotateOnWorldAxis(e,t){return sa.setFromAxisAngle(e,t),this.quaternion.premultiply(sa),this}rotateX(e){return this.rotateOnAxis(Uf,e)}rotateY(e){return this.rotateOnAxis(Nf,e)}rotateZ(e){return this.rotateOnAxis(Ff,e)}translateOnAxis(e,t){return Df.copy(e).applyQuaternion(this.quaternion),this.position.add(Df.multiplyScalar(t)),this}translateX(e){return this.translateOnAxis(Uf,e)}translateY(e){return this.translateOnAxis(Nf,e)}translateZ(e){return this.translateOnAxis(Ff,e)}localToWorld(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(this.matrixWorld)}worldToLocal(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(Er.copy(this.matrixWorld).invert())}lookAt(e,t,n){e.isVector3?Wl.copy(e):Wl.set(e,t,n);let i=this.parent;this.updateWorldMatrix(!0,!1),_o.setFromMatrixPosition(this.matrixWorld),this.isCamera||this.isLight?Er.lookAt(_o,Wl,this.up):Er.lookAt(Wl,_o,this.up),this.quaternion.setFromRotationMatrix(Er),i&&(Er.extractRotation(i.matrixWorld),sa.setFromRotationMatrix(Er),this.quaternion.premultiply(sa.invert()))}add(e){if(arguments.length>1){for(let t=0;t<arguments.length;t++)this.add(arguments[t]);return this}return e===this?(bt("Object3D.add: object can't be added as a child of itself.",e),this):(e&&e.isObject3D?(e.removeFromParent(),e.parent=this,this.children.push(e),e.dispatchEvent(Of),aa.child=e,this.dispatchEvent(aa),aa.child=null):bt("Object3D.add: object not an instance of THREE.Object3D.",e),this)}remove(e){if(arguments.length>1){for(let n=0;n<arguments.length;n++)this.remove(arguments[n]);return this}let t=this.children.indexOf(e);return t!==-1&&(e.parent=null,this.children.splice(t,1),e.dispatchEvent(Ag),Au.child=e,this.dispatchEvent(Au),Au.child=null),this}removeFromParent(){let e=this.parent;return e!==null&&e.remove(this),this}clear(){return this.remove(...this.children)}attach(e){return this.updateWorldMatrix(!0,!1),Er.copy(this.matrixWorld).invert(),e.parent!==null&&(e.parent.updateWorldMatrix(!0,!1),Er.multiply(e.parent.matrixWorld)),e.applyMatrix4(Er),e.removeFromParent(),e.parent=this,this.children.push(e),e.updateWorldMatrix(!1,!0),e.dispatchEvent(Of),aa.child=e,this.dispatchEvent(aa),aa.child=null,this}getObjectById(e){return this.getObjectByProperty("id",e)}getObjectByName(e){return this.getObjectByProperty("name",e)}getObjectByProperty(e,t){if(this[e]===t)return this;for(let n=0,i=this.children.length;n<i;n++){let s=this.children[n].getObjectByProperty(e,t);if(s!==void 0)return s}}getObjectsByProperty(e,t,n=[]){this[e]===t&&n.push(this);let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].getObjectsByProperty(e,t,n);return n}getWorldPosition(e){return this.updateWorldMatrix(!0,!1),e.setFromMatrixPosition(this.matrixWorld)}getWorldQuaternion(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(_o,e,Tg),e}getWorldScale(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(_o,wg,e),e}getWorldDirection(e){this.updateWorldMatrix(!0,!1);let t=this.matrixWorld.elements;return e.set(t[8],t[9],t[10]).normalize()}raycast(){}traverse(e){e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverse(e)}traverseVisible(e){if(this.visible===!1)return;e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverseVisible(e)}traverseAncestors(e){let t=this.parent;t!==null&&(e(t),t.traverseAncestors(e))}updateMatrix(){this.matrix.compose(this.position,this.quaternion,this.scale);let e=this.pivot;if(e!==null){let t=e.x,n=e.y,i=e.z,s=this.matrix.elements;s[12]+=t-s[0]*t-s[4]*n-s[8]*i,s[13]+=n-s[1]*t-s[5]*n-s[9]*i,s[14]+=i-s[2]*t-s[6]*n-s[10]*i}this.matrixWorldNeedsUpdate=!0}updateMatrixWorld(e){this.matrixAutoUpdate&&this.updateMatrix(),(this.matrixWorldNeedsUpdate||e)&&(this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),this.matrixWorldNeedsUpdate=!1,e=!0);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].updateMatrixWorld(e)}updateWorldMatrix(e,t){let n=this.parent;if(e===!0&&n!==null&&n.updateWorldMatrix(!0,!1),this.matrixAutoUpdate&&this.updateMatrix(),this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),t===!0){let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].updateWorldMatrix(!1,!0)}}toJSON(e){let t=e===void 0||typeof e=="string",n={};t&&(e={geometries:{},materials:{},textures:{},images:{},shapes:{},skeletons:{},animations:{},nodes:{}},n.metadata={version:4.7,type:"Object",generator:"Object3D.toJSON"});let i={};function s(o,h){return o[h.uuid]===void 0&&(o[h.uuid]=h.toJSON(e)),h.uuid}if(i.uuid=this.uuid,i.type=this.type,this.name!==""&&(i.name=this.name),this.castShadow===!0&&(i.castShadow=!0),this.receiveShadow===!0&&(i.receiveShadow=!0),this.visible===!1&&(i.visible=!1),this.frustumCulled===!1&&(i.frustumCulled=!1),this.renderOrder!==0&&(i.renderOrder=this.renderOrder),this.static!==!1&&(i.static=this.static),Object.keys(this.userData).length>0&&(i.userData=this.userData),i.layers=this.layers.mask,i.matrix=this.matrix.toArray(),i.up=this.up.toArray(),this.pivot!==null&&(i.pivot=this.pivot.toArray()),this.matrixAutoUpdate===!1&&(i.matrixAutoUpdate=!1),this.morphTargetDictionary!==void 0&&(i.morphTargetDictionary=Object.assign({},this.morphTargetDictionary)),this.morphTargetInfluences!==void 0&&(i.morphTargetInfluences=this.morphTargetInfluences.slice()),this.isInstancedMesh&&(i.type="InstancedMesh",i.count=this.count,i.instanceMatrix=this.instanceMatrix.toJSON(),this.instanceColor!==null&&(i.instanceColor=this.instanceColor.toJSON())),this.isBatchedMesh&&(i.type="BatchedMesh",i.perObjectFrustumCulled=this.perObjectFrustumCulled,i.sortObjects=this.sortObjects,i.drawRanges=this._drawRanges,i.reservedRanges=this._reservedRanges,i.geometryInfo=this._geometryInfo.map(o=>({...o,boundingBox:o.boundingBox?o.boundingBox.toJSON():void 0,boundingSphere:o.boundingSphere?o.boundingSphere.toJSON():void 0})),i.instanceInfo=this._instanceInfo.map(o=>({...o})),i.availableInstanceIds=this._availableInstanceIds.slice(),i.availableGeometryIds=this._availableGeometryIds.slice(),i.nextIndexStart=this._nextIndexStart,i.nextVertexStart=this._nextVertexStart,i.geometryCount=this._geometryCount,i.maxInstanceCount=this._maxInstanceCount,i.maxVertexCount=this._maxVertexCount,i.maxIndexCount=this._maxIndexCount,i.geometryInitialized=this._geometryInitialized,i.matricesTexture=this._matricesTexture.toJSON(e),i.indirectTexture=this._indirectTexture.toJSON(e),this._colorsTexture!==null&&(i.colorsTexture=this._colorsTexture.toJSON(e)),this.boundingSphere!==null&&(i.boundingSphere=this.boundingSphere.toJSON()),this.boundingBox!==null&&(i.boundingBox=this.boundingBox.toJSON())),this.isScene)this.background&&(this.background.isColor?i.background=this.background.toJSON():this.background.isTexture&&(i.background=this.background.toJSON(e).uuid)),this.environment&&this.environment.isTexture&&this.environment.isRenderTargetTexture!==!0&&(i.environment=this.environment.toJSON(e).uuid);else if(this.isMesh||this.isLine||this.isPoints){i.geometry=s(e.geometries,this.geometry);let o=this.geometry.parameters;if(o!==void 0&&o.shapes!==void 0){let h=o.shapes;if(Array.isArray(h))for(let l=0,d=h.length;l<d;l++){let f=h[l];s(e.shapes,f)}else s(e.shapes,h)}}if(this.isSkinnedMesh&&(i.bindMode=this.bindMode,i.bindMatrix=this.bindMatrix.toArray(),this.skeleton!==void 0&&(s(e.skeletons,this.skeleton),i.skeleton=this.skeleton.uuid)),this.material!==void 0)if(Array.isArray(this.material)){let o=[];for(let h=0,l=this.material.length;h<l;h++)o.push(s(e.materials,this.material[h]));i.material=o}else i.material=s(e.materials,this.material);if(this.children.length>0){i.children=[];for(let o=0;o<this.children.length;o++)i.children.push(this.children[o].toJSON(e).object)}if(this.animations.length>0){i.animations=[];for(let o=0;o<this.animations.length;o++){let h=this.animations[o];i.animations.push(s(e.animations,h))}}if(t){let o=a(e.geometries),h=a(e.materials),l=a(e.textures),d=a(e.images),f=a(e.shapes),v=a(e.skeletons),g=a(e.animations),M=a(e.nodes);o.length>0&&(n.geometries=o),h.length>0&&(n.materials=h),l.length>0&&(n.textures=l),d.length>0&&(n.images=d),f.length>0&&(n.shapes=f),v.length>0&&(n.skeletons=v),g.length>0&&(n.animations=g),M.length>0&&(n.nodes=M)}return n.object=i,n;function a(o){let h=[];for(let l in o){let d=o[l];delete d.metadata,h.push(d)}return h}}clone(e){return new this.constructor().copy(this,e)}copy(e,t=!0){if(this.name=e.name,this.up.copy(e.up),this.position.copy(e.position),this.rotation.order=e.rotation.order,this.quaternion.copy(e.quaternion),this.scale.copy(e.scale),e.pivot!==null&&(this.pivot=e.pivot.clone()),this.matrix.copy(e.matrix),this.matrixWorld.copy(e.matrixWorld),this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrixWorldAutoUpdate=e.matrixWorldAutoUpdate,this.matrixWorldNeedsUpdate=e.matrixWorldNeedsUpdate,this.layers.mask=e.layers.mask,this.visible=e.visible,this.castShadow=e.castShadow,this.receiveShadow=e.receiveShadow,this.frustumCulled=e.frustumCulled,this.renderOrder=e.renderOrder,this.static=e.static,this.animations=e.animations.slice(),this.userData=JSON.parse(JSON.stringify(e.userData)),t===!0)for(let n=0;n<e.children.length;n++){let i=e.children[n];this.add(i.clone())}return this}};En.DEFAULT_UP=new P(0,1,0),En.DEFAULT_MATRIX_AUTO_UPDATE=!0,En.DEFAULT_MATRIX_WORLD_AUTO_UPDATE=!0;var Sn=class extends En{constructor(){super(),this.isGroup=!0,this.type="Group"}},Cg={type:"move"},wa=class{constructor(){this._targetRay=null,this._grip=null,this._hand=null}getHandSpace(){return this._hand===null&&(this._hand=new Sn,this._hand.matrixAutoUpdate=!1,this._hand.visible=!1,this._hand.joints={},this._hand.inputState={pinching:!1}),this._hand}getTargetRaySpace(){return this._targetRay===null&&(this._targetRay=new Sn,this._targetRay.matrixAutoUpdate=!1,this._targetRay.visible=!1,this._targetRay.hasLinearVelocity=!1,this._targetRay.linearVelocity=new P,this._targetRay.hasAngularVelocity=!1,this._targetRay.angularVelocity=new P),this._targetRay}getGripSpace(){return this._grip===null&&(this._grip=new Sn,this._grip.matrixAutoUpdate=!1,this._grip.visible=!1,this._grip.hasLinearVelocity=!1,this._grip.linearVelocity=new P,this._grip.hasAngularVelocity=!1,this._grip.angularVelocity=new P),this._grip}dispatchEvent(e){return this._targetRay!==null&&this._targetRay.dispatchEvent(e),this._grip!==null&&this._grip.dispatchEvent(e),this._hand!==null&&this._hand.dispatchEvent(e),this}connect(e){if(e&&e.hand){let t=this._hand;if(t)for(let n of e.hand.values())this._getHandJoint(t,n)}return this.dispatchEvent({type:"connected",data:e}),this}disconnect(e){return this.dispatchEvent({type:"disconnected",data:e}),this._targetRay!==null&&(this._targetRay.visible=!1),this._grip!==null&&(this._grip.visible=!1),this._hand!==null&&(this._hand.visible=!1),this}update(e,t,n){let i=null,s=null,a=null,o=this._targetRay,h=this._grip,l=this._hand;if(e&&t.session.visibilityState!=="visible-blurred"){if(l&&e.hand){a=!0;for(let x of e.hand.values()){let u=t.getJointPose(x,n),m=this._getHandJoint(l,x);u!==null&&(m.matrix.fromArray(u.transform.matrix),m.matrix.decompose(m.position,m.rotation,m.scale),m.matrixWorldNeedsUpdate=!0,m.jointRadius=u.radius),m.visible=u!==null}let d=l.joints["index-finger-tip"],f=l.joints["thumb-tip"],v=d.position.distanceTo(f.position),g=.02,M=.005;l.inputState.pinching&&v>g+M?(l.inputState.pinching=!1,this.dispatchEvent({type:"pinchend",handedness:e.handedness,target:this})):!l.inputState.pinching&&v<=g-M&&(l.inputState.pinching=!0,this.dispatchEvent({type:"pinchstart",handedness:e.handedness,target:this}))}else h!==null&&e.gripSpace&&(s=t.getPose(e.gripSpace,n),s!==null&&(h.matrix.fromArray(s.transform.matrix),h.matrix.decompose(h.position,h.rotation,h.scale),h.matrixWorldNeedsUpdate=!0,s.linearVelocity?(h.hasLinearVelocity=!0,h.linearVelocity.copy(s.linearVelocity)):h.hasLinearVelocity=!1,s.angularVelocity?(h.hasAngularVelocity=!0,h.angularVelocity.copy(s.angularVelocity)):h.hasAngularVelocity=!1));o!==null&&(i=t.getPose(e.targetRaySpace,n),i===null&&s!==null&&(i=s),i!==null&&(o.matrix.fromArray(i.transform.matrix),o.matrix.decompose(o.position,o.rotation,o.scale),o.matrixWorldNeedsUpdate=!0,i.linearVelocity?(o.hasLinearVelocity=!0,o.linearVelocity.copy(i.linearVelocity)):o.hasLinearVelocity=!1,i.angularVelocity?(o.hasAngularVelocity=!0,o.angularVelocity.copy(i.angularVelocity)):o.hasAngularVelocity=!1,this.dispatchEvent(Cg)))}return o!==null&&(o.visible=i!==null),h!==null&&(h.visible=s!==null),l!==null&&(l.visible=a!==null),this}_getHandJoint(e,t){if(e.joints[t.jointName]===void 0){let n=new Sn;n.matrixAutoUpdate=!1,n.visible=!1,e.joints[t.jointName]=n,e.add(n)}return e.joints[t.jointName]}},Jm={aliceblue:15792383,antiquewhite:16444375,aqua:65535,aquamarine:8388564,azure:15794175,beige:16119260,bisque:16770244,black:0,blanchedalmond:16772045,blue:255,blueviolet:9055202,brown:10824234,burlywood:14596231,cadetblue:6266528,chartreuse:8388352,chocolate:13789470,coral:16744272,cornflowerblue:6591981,cornsilk:16775388,crimson:14423100,cyan:65535,darkblue:139,darkcyan:35723,darkgoldenrod:12092939,darkgray:11119017,darkgreen:25600,darkgrey:11119017,darkkhaki:12433259,darkmagenta:9109643,darkolivegreen:5597999,darkorange:16747520,darkorchid:10040012,darkred:9109504,darksalmon:15308410,darkseagreen:9419919,darkslateblue:4734347,darkslategray:3100495,darkslategrey:3100495,darkturquoise:52945,darkviolet:9699539,deeppink:16716947,deepskyblue:49151,dimgray:6908265,dimgrey:6908265,dodgerblue:2003199,firebrick:11674146,floralwhite:16775920,forestgreen:2263842,fuchsia:16711935,gainsboro:14474460,ghostwhite:16316671,gold:16766720,goldenrod:14329120,gray:8421504,green:32768,greenyellow:11403055,grey:8421504,honeydew:15794160,hotpink:16738740,indianred:13458524,indigo:4915330,ivory:16777200,khaki:15787660,lavender:15132410,lavenderblush:16773365,lawngreen:8190976,lemonchiffon:16775885,lightblue:11393254,lightcoral:15761536,lightcyan:14745599,lightgoldenrodyellow:16448210,lightgray:13882323,lightgreen:9498256,lightgrey:13882323,lightpink:16758465,lightsalmon:16752762,lightseagreen:2142890,lightskyblue:8900346,lightslategray:7833753,lightslategrey:7833753,lightsteelblue:11584734,lightyellow:16777184,lime:65280,limegreen:3329330,linen:16445670,magenta:16711935,maroon:8388608,mediumaquamarine:6737322,mediumblue:205,mediumorchid:12211667,mediumpurple:9662683,mediumseagreen:3978097,mediumslateblue:8087790,mediumspringgreen:64154,mediumturquoise:4772300,mediumvioletred:13047173,midnightblue:1644912,mintcream:16121850,mistyrose:16770273,moccasin:16770229,navajowhite:16768685,navy:128,oldlace:16643558,olive:8421376,olivedrab:7048739,orange:16753920,orangered:16729344,orchid:14315734,palegoldenrod:15657130,palegreen:10025880,paleturquoise:11529966,palevioletred:14381203,papayawhip:16773077,peachpuff:16767673,peru:13468991,pink:16761035,plum:14524637,powderblue:11591910,purple:8388736,rebeccapurple:6697881,red:16711680,rosybrown:12357519,royalblue:4286945,saddlebrown:9127187,salmon:16416882,sandybrown:16032864,seagreen:3050327,seashell:16774638,sienna:10506797,silver:12632256,skyblue:8900331,slateblue:6970061,slategray:7372944,slategrey:7372944,snow:16775930,springgreen:65407,steelblue:4620980,tan:13808780,teal:32896,thistle:14204888,tomato:16737095,turquoise:4251856,violet:15631086,wheat:16113331,white:16777215,whitesmoke:16119285,yellow:16776960,yellowgreen:10145074},Vr={h:0,s:0,l:0},jl={h:0,s:0,l:0};function Cu(r,e,t){return t<0&&(t+=1),t>1&&(t-=1),t<1/6?r+6*(e-r)*t:t<.5?e:t<2/3?r+6*(e-r)*(2/3-t):r}var Ze=class{constructor(e,t,n){return this.isColor=!0,this.r=1,this.g=1,this.b=1,this.set(e,t,n)}set(e,t,n){if(t===void 0&&n===void 0){let i=e;i&&i.isColor?this.copy(i):typeof i=="number"?this.setHex(i):typeof i=="string"&&this.setStyle(i)}else this.setRGB(e,t,n);return this}setScalar(e){return this.r=e,this.g=e,this.b=e,this}setHex(e,t=An){return e=Math.floor(e),this.r=(e>>16&255)/255,this.g=(e>>8&255)/255,this.b=(255&e)/255,Xt.colorSpaceToWorking(this,t),this}setRGB(e,t,n,i=Xt.workingColorSpace){return this.r=e,this.g=t,this.b=n,Xt.colorSpaceToWorking(this,i),this}setHSL(e,t,n,i=Xt.workingColorSpace){if(e=nd(e,1),t=Ut(t,0,1),n=Ut(n,0,1),t===0)this.r=this.g=this.b=n;else{let s=n<=.5?n*(1+t):n+t-n*t,a=2*n-s;this.r=Cu(a,s,e+1/3),this.g=Cu(a,s,e),this.b=Cu(a,s,e-1/3)}return Xt.colorSpaceToWorking(this,i),this}setStyle(e,t=An){function n(s){s!==void 0&&parseFloat(s)<1&&_t("Color: Alpha component of "+e+" will be ignored.")}let i;if(i=/^(\w+)\(([^\)]*)\)/.exec(e)){let s,a=i[1],o=i[2];switch(a){case"rgb":case"rgba":if(s=/^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(255,parseInt(s[1],10))/255,Math.min(255,parseInt(s[2],10))/255,Math.min(255,parseInt(s[3],10))/255,t);if(s=/^\s*(\d+)\%\s*,\s*(\d+)\%\s*,\s*(\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(100,parseInt(s[1],10))/100,Math.min(100,parseInt(s[2],10))/100,Math.min(100,parseInt(s[3],10))/100,t);break;case"hsl":case"hsla":if(s=/^\s*(\d*\.?\d+)\s*,\s*(\d*\.?\d+)\%\s*,\s*(\d*\.?\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setHSL(parseFloat(s[1])/360,parseFloat(s[2])/100,parseFloat(s[3])/100,t);break;default:_t("Color: Unknown color model "+e)}}else if(i=/^\#([A-Fa-f\d]+)$/.exec(e)){let s=i[1],a=s.length;if(a===3)return this.setRGB(parseInt(s.charAt(0),16)/15,parseInt(s.charAt(1),16)/15,parseInt(s.charAt(2),16)/15,t);if(a===6)return this.setHex(parseInt(s,16),t);_t("Color: Invalid hex color "+e)}else if(e&&e.length>0)return this.setColorName(e,t);return this}setColorName(e,t=An){let n=Jm[e.toLowerCase()];return n!==void 0?this.setHex(n,t):_t("Color: Unknown color "+e),this}clone(){return new this.constructor(this.r,this.g,this.b)}copy(e){return this.r=e.r,this.g=e.g,this.b=e.b,this}copySRGBToLinear(e){return this.r=Pr(e.r),this.g=Pr(e.g),this.b=Pr(e.b),this}copyLinearToSRGB(e){return this.r=_a(e.r),this.g=_a(e.g),this.b=_a(e.b),this}convertSRGBToLinear(){return this.copySRGBToLinear(this),this}convertLinearToSRGB(){return this.copyLinearToSRGB(this),this}getHex(e=An){return Xt.workingToColorSpace(Jn.copy(this),e),65536*Math.round(Ut(255*Jn.r,0,255))+256*Math.round(Ut(255*Jn.g,0,255))+Math.round(Ut(255*Jn.b,0,255))}getHexString(e=An){return("000000"+this.getHex(e).toString(16)).slice(-6)}getHSL(e,t=Xt.workingColorSpace){Xt.workingToColorSpace(Jn.copy(this),t);let n=Jn.r,i=Jn.g,s=Jn.b,a=Math.max(n,i,s),o=Math.min(n,i,s),h,l,d=(o+a)/2;if(o===a)h=0,l=0;else{let f=a-o;switch(l=d<=.5?f/(a+o):f/(2-a-o),a){case n:h=(i-s)/f+(i<s?6:0);break;case i:h=(s-n)/f+2;break;case s:h=(n-i)/f+4}h/=6}return e.h=h,e.s=l,e.l=d,e}getRGB(e,t=Xt.workingColorSpace){return Xt.workingToColorSpace(Jn.copy(this),t),e.r=Jn.r,e.g=Jn.g,e.b=Jn.b,e}getStyle(e=An){Xt.workingToColorSpace(Jn.copy(this),e);let t=Jn.r,n=Jn.g,i=Jn.b;return e!==An?`color(${e} ${t.toFixed(3)} ${n.toFixed(3)} ${i.toFixed(3)})`:`rgb(${Math.round(255*t)},${Math.round(255*n)},${Math.round(255*i)})`}offsetHSL(e,t,n){return this.getHSL(Vr),this.setHSL(Vr.h+e,Vr.s+t,Vr.l+n)}add(e){return this.r+=e.r,this.g+=e.g,this.b+=e.b,this}addColors(e,t){return this.r=e.r+t.r,this.g=e.g+t.g,this.b=e.b+t.b,this}addScalar(e){return this.r+=e,this.g+=e,this.b+=e,this}sub(e){return this.r=Math.max(0,this.r-e.r),this.g=Math.max(0,this.g-e.g),this.b=Math.max(0,this.b-e.b),this}multiply(e){return this.r*=e.r,this.g*=e.g,this.b*=e.b,this}multiplyScalar(e){return this.r*=e,this.g*=e,this.b*=e,this}lerp(e,t){return this.r+=(e.r-this.r)*t,this.g+=(e.g-this.g)*t,this.b+=(e.b-this.b)*t,this}lerpColors(e,t,n){return this.r=e.r+(t.r-e.r)*n,this.g=e.g+(t.g-e.g)*n,this.b=e.b+(t.b-e.b)*n,this}lerpHSL(e,t){this.getHSL(Vr),e.getHSL(jl);let n=wo(Vr.h,jl.h,t),i=wo(Vr.s,jl.s,t),s=wo(Vr.l,jl.l,t);return this.setHSL(n,i,s),this}setFromVector3(e){return this.r=e.x,this.g=e.y,this.b=e.z,this}applyMatrix3(e){let t=this.r,n=this.g,i=this.b,s=e.elements;return this.r=s[0]*t+s[3]*n+s[6]*i,this.g=s[1]*t+s[4]*n+s[7]*i,this.b=s[2]*t+s[5]*n+s[8]*i,this}equals(e){return e.r===this.r&&e.g===this.g&&e.b===this.b}fromArray(e,t=0){return this.r=e[t],this.g=e[t+1],this.b=e[t+2],this}toArray(e=[],t=0){return e[t]=this.r,e[t+1]=this.g,e[t+2]=this.b,e}fromBufferAttribute(e,t){return this.r=e.getX(t),this.g=e.getY(t),this.b=e.getZ(t),this}toJSON(){return this.getHex()}*[Symbol.iterator](){yield this.r,yield this.g,yield this.b}},Jn=new Ze;Ze.NAMES=Jm;var Do=class r{constructor(e,t=1,n=1e3){this.isFog=!0,this.name="",this.color=new Ze(e),this.near=t,this.far=n}clone(){return new r(this.color,this.near,this.far)}toJSON(){return{type:"Fog",name:this.name,color:this.color.getHex(),near:this.near,far:this.far}}},Lr=class extends En{constructor(){super(),this.isScene=!0,this.type="Scene",this.background=null,this.environment=null,this.fog=null,this.backgroundBlurriness=0,this.backgroundIntensity=1,this.backgroundRotation=new $n,this.environmentIntensity=1,this.environmentRotation=new $n,this.overrideMaterial=null,typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}copy(e,t){return super.copy(e,t),e.background!==null&&(this.background=e.background.clone()),e.environment!==null&&(this.environment=e.environment.clone()),e.fog!==null&&(this.fog=e.fog.clone()),this.backgroundBlurriness=e.backgroundBlurriness,this.backgroundIntensity=e.backgroundIntensity,this.backgroundRotation.copy(e.backgroundRotation),this.environmentIntensity=e.environmentIntensity,this.environmentRotation.copy(e.environmentRotation),e.overrideMaterial!==null&&(this.overrideMaterial=e.overrideMaterial.clone()),this.matrixAutoUpdate=e.matrixAutoUpdate,this}toJSON(e){let t=super.toJSON(e);return this.fog!==null&&(t.object.fog=this.fog.toJSON()),this.backgroundBlurriness>0&&(t.object.backgroundBlurriness=this.backgroundBlurriness),this.backgroundIntensity!==1&&(t.object.backgroundIntensity=this.backgroundIntensity),t.object.backgroundRotation=this.backgroundRotation.toArray(),this.environmentIntensity!==1&&(t.object.environmentIntensity=this.environmentIntensity),t.object.environmentRotation=this.environmentRotation.toArray(),t}},Gi=new P,Tr=new P,Ru=new P,wr=new P,oa=new P,la=new P,Bf=new P,Pu=new P,Iu=new P,Lu=new P,Du=new an,Uu=new an,Nu=new an,Rr=class r{constructor(e=new P,t=new P,n=new P){this.a=e,this.b=t,this.c=n}static getNormal(e,t,n,i){i.subVectors(n,t),Gi.subVectors(e,t),i.cross(Gi);let s=i.lengthSq();return s>0?i.multiplyScalar(1/Math.sqrt(s)):i.set(0,0,0)}static getBarycoord(e,t,n,i,s){Gi.subVectors(i,t),Tr.subVectors(n,t),Ru.subVectors(e,t);let a=Gi.dot(Gi),o=Gi.dot(Tr),h=Gi.dot(Ru),l=Tr.dot(Tr),d=Tr.dot(Ru),f=a*l-o*o;if(f===0)return s.set(0,0,0),null;let v=1/f,g=(l*h-o*d)*v,M=(a*d-o*h)*v;return s.set(1-g-M,M,g)}static containsPoint(e,t,n,i){return this.getBarycoord(e,t,n,i,wr)!==null&&wr.x>=0&&wr.y>=0&&wr.x+wr.y<=1}static getInterpolation(e,t,n,i,s,a,o,h){return this.getBarycoord(e,t,n,i,wr)===null?(h.x=0,h.y=0,"z"in h&&(h.z=0),"w"in h&&(h.w=0),null):(h.setScalar(0),h.addScaledVector(s,wr.x),h.addScaledVector(a,wr.y),h.addScaledVector(o,wr.z),h)}static getInterpolatedAttribute(e,t,n,i,s,a){return Du.setScalar(0),Uu.setScalar(0),Nu.setScalar(0),Du.fromBufferAttribute(e,t),Uu.fromBufferAttribute(e,n),Nu.fromBufferAttribute(e,i),a.setScalar(0),a.addScaledVector(Du,s.x),a.addScaledVector(Uu,s.y),a.addScaledVector(Nu,s.z),a}static isFrontFacing(e,t,n,i){return Gi.subVectors(n,t),Tr.subVectors(e,t),Gi.cross(Tr).dot(i)<0}set(e,t,n){return this.a.copy(e),this.b.copy(t),this.c.copy(n),this}setFromPointsAndIndices(e,t,n,i){return this.a.copy(e[t]),this.b.copy(e[n]),this.c.copy(e[i]),this}setFromAttributeAndIndices(e,t,n,i){return this.a.fromBufferAttribute(e,t),this.b.fromBufferAttribute(e,n),this.c.fromBufferAttribute(e,i),this}clone(){return new this.constructor().copy(this)}copy(e){return this.a.copy(e.a),this.b.copy(e.b),this.c.copy(e.c),this}getArea(){return Gi.subVectors(this.c,this.b),Tr.subVectors(this.a,this.b),.5*Gi.cross(Tr).length()}getMidpoint(e){return e.addVectors(this.a,this.b).add(this.c).multiplyScalar(1/3)}getNormal(e){return r.getNormal(this.a,this.b,this.c,e)}getPlane(e){return e.setFromCoplanarPoints(this.a,this.b,this.c)}getBarycoord(e,t){return r.getBarycoord(e,this.a,this.b,this.c,t)}getInterpolation(e,t,n,i,s){return r.getInterpolation(e,this.a,this.b,this.c,t,n,i,s)}containsPoint(e){return r.containsPoint(e,this.a,this.b,this.c)}isFrontFacing(e){return r.isFrontFacing(this.a,this.b,this.c,e)}intersectsBox(e){return e.intersectsTriangle(this)}closestPointToPoint(e,t){let n=this.a,i=this.b,s=this.c,a,o;oa.subVectors(i,n),la.subVectors(s,n),Pu.subVectors(e,n);let h=oa.dot(Pu),l=la.dot(Pu);if(h<=0&&l<=0)return t.copy(n);Iu.subVectors(e,i);let d=oa.dot(Iu),f=la.dot(Iu);if(d>=0&&f<=d)return t.copy(i);let v=h*f-d*l;if(v<=0&&h>=0&&d<=0)return a=h/(h-d),t.copy(n).addScaledVector(oa,a);Lu.subVectors(e,s);let g=oa.dot(Lu),M=la.dot(Lu);if(M>=0&&g<=M)return t.copy(s);let x=g*l-h*M;if(x<=0&&l>=0&&M<=0)return o=l/(l-M),t.copy(n).addScaledVector(la,o);let u=d*M-g*f;if(u<=0&&f-d>=0&&g-M>=0)return Bf.subVectors(s,i),o=(f-d)/(f-d+(g-M)),t.copy(i).addScaledVector(Bf,o);let m=1/(u+x+v);return a=x*m,o=v*m,t.copy(n).addScaledVector(oa,a).addScaledVector(la,o)}equals(e){return e.a.equals(this.a)&&e.b.equals(this.b)&&e.c.equals(this.c)}},Pn=class{constructor(e=new P(1/0,1/0,1/0),t=new P(-1/0,-1/0,-1/0)){this.isBox3=!0,this.min=e,this.max=t}set(e,t){return this.min.copy(e),this.max.copy(t),this}setFromArray(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t+=3)this.expandByPoint(Vi.fromArray(e,t));return this}setFromBufferAttribute(e){this.makeEmpty();for(let t=0,n=e.count;t<n;t++)this.expandByPoint(Vi.fromBufferAttribute(e,t));return this}setFromPoints(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t++)this.expandByPoint(e[t]);return this}setFromCenterAndSize(e,t){let n=Vi.copy(t).multiplyScalar(.5);return this.min.copy(e).sub(n),this.max.copy(e).add(n),this}setFromObject(e,t=!1){return this.makeEmpty(),this.expandByObject(e,t)}clone(){return new this.constructor().copy(this)}copy(e){return this.min.copy(e.min),this.max.copy(e.max),this}makeEmpty(){return this.min.x=this.min.y=this.min.z=1/0,this.max.x=this.max.y=this.max.z=-1/0,this}isEmpty(){return this.max.x<this.min.x||this.max.y<this.min.y||this.max.z<this.min.z}getCenter(e){return this.isEmpty()?e.set(0,0,0):e.addVectors(this.min,this.max).multiplyScalar(.5)}getSize(e){return this.isEmpty()?e.set(0,0,0):e.subVectors(this.max,this.min)}expandByPoint(e){return this.min.min(e),this.max.max(e),this}expandByVector(e){return this.min.sub(e),this.max.add(e),this}expandByScalar(e){return this.min.addScalar(-e),this.max.addScalar(e),this}expandByObject(e,t=!1){e.updateWorldMatrix(!1,!1);let n=e.geometry;if(n!==void 0){let s=n.getAttribute("position");if(t===!0&&s!==void 0&&e.isInstancedMesh!==!0)for(let a=0,o=s.count;a<o;a++)e.isMesh===!0?e.getVertexPosition(a,Vi):Vi.fromBufferAttribute(s,a),Vi.applyMatrix4(e.matrixWorld),this.expandByPoint(Vi);else e.boundingBox!==void 0?(e.boundingBox===null&&e.computeBoundingBox(),Xl.copy(e.boundingBox)):(n.boundingBox===null&&n.computeBoundingBox(),Xl.copy(n.boundingBox)),Xl.applyMatrix4(e.matrixWorld),this.union(Xl)}let i=e.children;for(let s=0,a=i.length;s<a;s++)this.expandByObject(i[s],t);return this}containsPoint(e){return e.x>=this.min.x&&e.x<=this.max.x&&e.y>=this.min.y&&e.y<=this.max.y&&e.z>=this.min.z&&e.z<=this.max.z}containsBox(e){return this.min.x<=e.min.x&&e.max.x<=this.max.x&&this.min.y<=e.min.y&&e.max.y<=this.max.y&&this.min.z<=e.min.z&&e.max.z<=this.max.z}getParameter(e,t){return t.set((e.x-this.min.x)/(this.max.x-this.min.x),(e.y-this.min.y)/(this.max.y-this.min.y),(e.z-this.min.z)/(this.max.z-this.min.z))}intersectsBox(e){return e.max.x>=this.min.x&&e.min.x<=this.max.x&&e.max.y>=this.min.y&&e.min.y<=this.max.y&&e.max.z>=this.min.z&&e.min.z<=this.max.z}intersectsSphere(e){return this.clampPoint(e.center,Vi),Vi.distanceToSquared(e.center)<=e.radius*e.radius}intersectsPlane(e){let t,n;return e.normal.x>0?(t=e.normal.x*this.min.x,n=e.normal.x*this.max.x):(t=e.normal.x*this.max.x,n=e.normal.x*this.min.x),e.normal.y>0?(t+=e.normal.y*this.min.y,n+=e.normal.y*this.max.y):(t+=e.normal.y*this.max.y,n+=e.normal.y*this.min.y),e.normal.z>0?(t+=e.normal.z*this.min.z,n+=e.normal.z*this.max.z):(t+=e.normal.z*this.max.z,n+=e.normal.z*this.min.z),t<=-e.constant&&n>=-e.constant}intersectsTriangle(e){if(this.isEmpty())return!1;this.getCenter(xo),ql.subVectors(this.max,xo),ca.subVectors(e.a,xo),ha.subVectors(e.b,xo),ua.subVectors(e.c,xo),Wr.subVectors(ha,ca),jr.subVectors(ua,ha),gs.subVectors(ca,ua);let t=[0,-Wr.z,Wr.y,0,-jr.z,jr.y,0,-gs.z,gs.y,Wr.z,0,-Wr.x,jr.z,0,-jr.x,gs.z,0,-gs.x,-Wr.y,Wr.x,0,-jr.y,jr.x,0,-gs.y,gs.x,0];return!!Fu(t,ca,ha,ua,ql)&&(t=[1,0,0,0,1,0,0,0,1],!!Fu(t,ca,ha,ua,ql)&&(Yl.crossVectors(Wr,jr),t=[Yl.x,Yl.y,Yl.z],Fu(t,ca,ha,ua,ql)))}clampPoint(e,t){return t.copy(e).clamp(this.min,this.max)}distanceToPoint(e){return this.clampPoint(e,Vi).distanceTo(e)}getBoundingSphere(e){return this.isEmpty()?e.makeEmpty():(this.getCenter(e.center),e.radius=.5*this.getSize(Vi).length()),e}intersect(e){return this.min.max(e.min),this.max.min(e.max),this.isEmpty()&&this.makeEmpty(),this}union(e){return this.min.min(e.min),this.max.max(e.max),this}applyMatrix4(e){return this.isEmpty()||(Ar[0].set(this.min.x,this.min.y,this.min.z).applyMatrix4(e),Ar[1].set(this.min.x,this.min.y,this.max.z).applyMatrix4(e),Ar[2].set(this.min.x,this.max.y,this.min.z).applyMatrix4(e),Ar[3].set(this.min.x,this.max.y,this.max.z).applyMatrix4(e),Ar[4].set(this.max.x,this.min.y,this.min.z).applyMatrix4(e),Ar[5].set(this.max.x,this.min.y,this.max.z).applyMatrix4(e),Ar[6].set(this.max.x,this.max.y,this.min.z).applyMatrix4(e),Ar[7].set(this.max.x,this.max.y,this.max.z).applyMatrix4(e),this.setFromPoints(Ar)),this}translate(e){return this.min.add(e),this.max.add(e),this}equals(e){return e.min.equals(this.min)&&e.max.equals(this.max)}toJSON(){return{min:this.min.toArray(),max:this.max.toArray()}}fromJSON(e){return this.min.fromArray(e.min),this.max.fromArray(e.max),this}},Ar=[new P,new P,new P,new P,new P,new P,new P,new P],Vi=new P,Xl=new Pn,ca=new P,ha=new P,ua=new P,Wr=new P,jr=new P,gs=new P,xo=new P,ql=new P,Yl=new P,vs=new P;function Fu(r,e,t,n,i){for(let s=0,a=r.length-3;s<=a;s+=3){vs.fromArray(r,s);let o=i.x*Math.abs(vs.x)+i.y*Math.abs(vs.y)+i.z*Math.abs(vs.z),h=e.dot(vs),l=t.dot(vs),d=n.dot(vs);if(Math.max(-Math.max(h,l,d),Math.min(h,l,d))>o)return!1}return!0}var e_=Rg();function Rg(){let r=new ArrayBuffer(4),e=new Float32Array(r),t=new Uint32Array(r),n=new Uint32Array(512),i=new Uint32Array(512);for(let h=0;h<256;++h){let l=h-127;l<-27?(n[h]=0,n[256|h]=32768,i[h]=24,i[256|h]=24):l<-14?(n[h]=1024>>-l-14,n[256|h]=1024>>-l-14|32768,i[h]=-l-1,i[256|h]=-l-1):l<=15?(n[h]=l+15<<10,n[256|h]=l+15<<10|32768,i[h]=13,i[256|h]=13):l<128?(n[h]=31744,n[256|h]=64512,i[h]=24,i[256|h]=24):(n[h]=31744,n[256|h]=64512,i[h]=13,i[256|h]=13)}let s=new Uint32Array(2048),a=new Uint32Array(64),o=new Uint32Array(64);for(let h=1;h<1024;++h){let l=h<<13,d=0;for(;!(8388608&l);)l<<=1,d-=8388608;l&=-8388609,d+=947912704,s[h]=l|d}for(let h=1024;h<2048;++h)s[h]=939524096+(h-1024<<13);for(let h=1;h<31;++h)a[h]=h<<23;a[31]=1199570944,a[32]=2147483648;for(let h=33;h<63;++h)a[h]=2147483648+(h-32<<23);a[63]=3347054592;for(let h=1;h<64;++h)h!==32&&(o[h]=1024);return{floatView:e,uint32View:t,baseTable:n,shiftTable:i,mantissaTable:s,exponentTable:a,offsetTable:o}}var wn=new P,Zl=new Ne,Pg=0,on=class{constructor(e,t,n=!1){if(Array.isArray(e))throw new TypeError("THREE.BufferAttribute: array should be a Typed Array.");this.isBufferAttribute=!0,Object.defineProperty(this,"id",{value:Pg++}),this.name="",this.array=e,this.itemSize=t,this.count=e!==void 0?e.length/t:0,this.normalized=n,this.usage=td,this.updateRanges=[],this.gpuType=Fi,this.version=0}onUploadCallback(){}set needsUpdate(e){e===!0&&this.version++}setUsage(e){return this.usage=e,this}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}copy(e){return this.name=e.name,this.array=new e.array.constructor(e.array),this.itemSize=e.itemSize,this.count=e.count,this.normalized=e.normalized,this.usage=e.usage,this.gpuType=e.gpuType,this}copyAt(e,t,n){e*=this.itemSize,n*=t.itemSize;for(let i=0,s=this.itemSize;i<s;i++)this.array[e+i]=t.array[n+i];return this}copyArray(e){return this.array.set(e),this}applyMatrix3(e){if(this.itemSize===2)for(let t=0,n=this.count;t<n;t++)Zl.fromBufferAttribute(this,t),Zl.applyMatrix3(e),this.setXY(t,Zl.x,Zl.y);else if(this.itemSize===3)for(let t=0,n=this.count;t<n;t++)wn.fromBufferAttribute(this,t),wn.applyMatrix3(e),this.setXYZ(t,wn.x,wn.y,wn.z);return this}applyMatrix4(e){for(let t=0,n=this.count;t<n;t++)wn.fromBufferAttribute(this,t),wn.applyMatrix4(e),this.setXYZ(t,wn.x,wn.y,wn.z);return this}applyNormalMatrix(e){for(let t=0,n=this.count;t<n;t++)wn.fromBufferAttribute(this,t),wn.applyNormalMatrix(e),this.setXYZ(t,wn.x,wn.y,wn.z);return this}transformDirection(e){for(let t=0,n=this.count;t<n;t++)wn.fromBufferAttribute(this,t),wn.transformDirection(e),this.setXYZ(t,wn.x,wn.y,wn.z);return this}set(e,t=0){return this.array.set(e,t),this}getComponent(e,t){let n=this.array[e*this.itemSize+t];return this.normalized&&(n=ga(n,this.array)),n}setComponent(e,t,n){return this.normalized&&(n=ai(n,this.array)),this.array[e*this.itemSize+t]=n,this}getX(e){let t=this.array[e*this.itemSize];return this.normalized&&(t=ga(t,this.array)),t}setX(e,t){return this.normalized&&(t=ai(t,this.array)),this.array[e*this.itemSize]=t,this}getY(e){let t=this.array[e*this.itemSize+1];return this.normalized&&(t=ga(t,this.array)),t}setY(e,t){return this.normalized&&(t=ai(t,this.array)),this.array[e*this.itemSize+1]=t,this}getZ(e){let t=this.array[e*this.itemSize+2];return this.normalized&&(t=ga(t,this.array)),t}setZ(e,t){return this.normalized&&(t=ai(t,this.array)),this.array[e*this.itemSize+2]=t,this}getW(e){let t=this.array[e*this.itemSize+3];return this.normalized&&(t=ga(t,this.array)),t}setW(e,t){return this.normalized&&(t=ai(t,this.array)),this.array[e*this.itemSize+3]=t,this}setXY(e,t,n){return e*=this.itemSize,this.normalized&&(t=ai(t,this.array),n=ai(n,this.array)),this.array[e+0]=t,this.array[e+1]=n,this}setXYZ(e,t,n,i){return e*=this.itemSize,this.normalized&&(t=ai(t,this.array),n=ai(n,this.array),i=ai(i,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this}setXYZW(e,t,n,i,s){return e*=this.itemSize,this.normalized&&(t=ai(t,this.array),n=ai(n,this.array),i=ai(i,this.array),s=ai(s,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this.array[e+3]=s,this}onUpload(e){return this.onUploadCallback=e,this}clone(){return new this.constructor(this.array,this.itemSize).copy(this)}toJSON(){let e={itemSize:this.itemSize,type:this.array.constructor.name,array:Array.from(this.array),normalized:this.normalized};return this.name!==""&&(e.name=this.name),this.usage!==td&&(e.usage=this.usage),e}};var Uo=class extends on{constructor(e,t,n){super(new Uint16Array(e),t,n)}};var No=class extends on{constructor(e,t,n){super(new Uint32Array(e),t,n)}};var st=class extends on{constructor(e,t,n){super(new Float32Array(e),t,n)}},Ig=new Pn,yo=new P,Ou=new P,Ni=class{constructor(e=new P,t=-1){this.isSphere=!0,this.center=e,this.radius=t}set(e,t){return this.center.copy(e),this.radius=t,this}setFromPoints(e,t){let n=this.center;t!==void 0?n.copy(t):Ig.setFromPoints(e).getCenter(n);let i=0;for(let s=0,a=e.length;s<a;s++)i=Math.max(i,n.distanceToSquared(e[s]));return this.radius=Math.sqrt(i),this}copy(e){return this.center.copy(e.center),this.radius=e.radius,this}isEmpty(){return this.radius<0}makeEmpty(){return this.center.set(0,0,0),this.radius=-1,this}containsPoint(e){return e.distanceToSquared(this.center)<=this.radius*this.radius}distanceToPoint(e){return e.distanceTo(this.center)-this.radius}intersectsSphere(e){let t=this.radius+e.radius;return e.center.distanceToSquared(this.center)<=t*t}intersectsBox(e){return e.intersectsSphere(this)}intersectsPlane(e){return Math.abs(e.distanceToPoint(this.center))<=this.radius}clampPoint(e,t){let n=this.center.distanceToSquared(e);return t.copy(e),n>this.radius*this.radius&&(t.sub(this.center).normalize(),t.multiplyScalar(this.radius).add(this.center)),t}getBoundingBox(e){return this.isEmpty()?(e.makeEmpty(),e):(e.set(this.center,this.center),e.expandByScalar(this.radius),e)}applyMatrix4(e){return this.center.applyMatrix4(e),this.radius=this.radius*e.getMaxScaleOnAxis(),this}translate(e){return this.center.add(e),this}expandByPoint(e){if(this.isEmpty())return this.center.copy(e),this.radius=0,this;yo.subVectors(e,this.center);let t=yo.lengthSq();if(t>this.radius*this.radius){let n=Math.sqrt(t),i=.5*(n-this.radius);this.center.addScaledVector(yo,i/n),this.radius+=i}return this}union(e){return e.isEmpty()?this:this.isEmpty()?(this.copy(e),this):(this.center.equals(e.center)===!0?this.radius=Math.max(this.radius,e.radius):(Ou.subVectors(e.center,this.center).setLength(e.radius),this.expandByPoint(yo.copy(e.center).add(Ou)),this.expandByPoint(yo.copy(e.center).sub(Ou))),this)}equals(e){return e.center.equals(this.center)&&e.radius===this.radius}clone(){return new this.constructor().copy(this)}toJSON(){return{radius:this.radius,center:this.center.toArray()}}fromJSON(e){return this.radius=e.radius,this.center.fromArray(e.center),this}},Lg=0,Di=new lt,Bu=new En,da=new P,yi=new Pn,Mo=new Pn,On=new P,zt=class r extends ir{constructor(){super(),this.isBufferGeometry=!0,Object.defineProperty(this,"id",{value:Lg++}),this.uuid=Us(),this.name="",this.type="BufferGeometry",this.index=null,this.indirect=null,this.indirectOffset=0,this.attributes={},this.morphAttributes={},this.morphTargetsRelative=!1,this.groups=[],this.boundingBox=null,this.boundingSphere=null,this.drawRange={start:0,count:1/0},this.userData={}}getIndex(){return this.index}setIndex(e){return Array.isArray(e)?this.index=new((function(t){for(let n=t.length-1;n>=0;--n)if(t[n]>=65535)return!0;return!1})(e)?No:Uo)(e,1):this.index=e,this}setIndirect(e,t=0){return this.indirect=e,this.indirectOffset=t,this}getIndirect(){return this.indirect}getAttribute(e){return this.attributes[e]}setAttribute(e,t){return this.attributes[e]=t,this}deleteAttribute(e){return delete this.attributes[e],this}hasAttribute(e){return this.attributes[e]!==void 0}addGroup(e,t,n=0){this.groups.push({start:e,count:t,materialIndex:n})}clearGroups(){this.groups=[]}setDrawRange(e,t){this.drawRange.start=e,this.drawRange.count=t}applyMatrix4(e){let t=this.attributes.position;t!==void 0&&(t.applyMatrix4(e),t.needsUpdate=!0);let n=this.attributes.normal;if(n!==void 0){let s=new Dt().getNormalMatrix(e);n.applyNormalMatrix(s),n.needsUpdate=!0}let i=this.attributes.tangent;return i!==void 0&&(i.transformDirection(e),i.needsUpdate=!0),this.boundingBox!==null&&this.computeBoundingBox(),this.boundingSphere!==null&&this.computeBoundingSphere(),this}applyQuaternion(e){return Di.makeRotationFromQuaternion(e),this.applyMatrix4(Di),this}rotateX(e){return Di.makeRotationX(e),this.applyMatrix4(Di),this}rotateY(e){return Di.makeRotationY(e),this.applyMatrix4(Di),this}rotateZ(e){return Di.makeRotationZ(e),this.applyMatrix4(Di),this}translate(e,t,n){return Di.makeTranslation(e,t,n),this.applyMatrix4(Di),this}scale(e,t,n){return Di.makeScale(e,t,n),this.applyMatrix4(Di),this}lookAt(e){return Bu.lookAt(e),Bu.updateMatrix(),this.applyMatrix4(Bu.matrix),this}center(){return this.computeBoundingBox(),this.boundingBox.getCenter(da).negate(),this.translate(da.x,da.y,da.z),this}setFromPoints(e){let t=this.getAttribute("position");if(t===void 0){let n=[];for(let i=0,s=e.length;i<s;i++){let a=e[i];n.push(a.x,a.y,a.z||0)}this.setAttribute("position",new st(n,3))}else{let n=Math.min(e.length,t.count);for(let i=0;i<n;i++){let s=e[i];t.setXYZ(i,s.x,s.y,s.z||0)}e.length>t.count&&_t("BufferGeometry: Buffer size too small for points data. Use .dispose() and create a new geometry."),t.needsUpdate=!0}return this}computeBoundingBox(){this.boundingBox===null&&(this.boundingBox=new Pn);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return bt("BufferGeometry.computeBoundingBox(): GLBufferAttribute requires a manual bounding box.",this),void this.boundingBox.set(new P(-1/0,-1/0,-1/0),new P(1/0,1/0,1/0));if(e!==void 0){if(this.boundingBox.setFromBufferAttribute(e),t)for(let n=0,i=t.length;n<i;n++){let s=t[n];yi.setFromBufferAttribute(s),this.morphTargetsRelative?(On.addVectors(this.boundingBox.min,yi.min),this.boundingBox.expandByPoint(On),On.addVectors(this.boundingBox.max,yi.max),this.boundingBox.expandByPoint(On)):(this.boundingBox.expandByPoint(yi.min),this.boundingBox.expandByPoint(yi.max))}}else this.boundingBox.makeEmpty();(isNaN(this.boundingBox.min.x)||isNaN(this.boundingBox.min.y)||isNaN(this.boundingBox.min.z))&&bt('BufferGeometry.computeBoundingBox(): Computed min/max have NaN values. The "position" attribute is likely to have NaN values.',this)}computeBoundingSphere(){this.boundingSphere===null&&(this.boundingSphere=new Ni);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return bt("BufferGeometry.computeBoundingSphere(): GLBufferAttribute requires a manual bounding sphere.",this),void this.boundingSphere.set(new P,1/0);if(e){let n=this.boundingSphere.center;if(yi.setFromBufferAttribute(e),t)for(let s=0,a=t.length;s<a;s++){let o=t[s];Mo.setFromBufferAttribute(o),this.morphTargetsRelative?(On.addVectors(yi.min,Mo.min),yi.expandByPoint(On),On.addVectors(yi.max,Mo.max),yi.expandByPoint(On)):(yi.expandByPoint(Mo.min),yi.expandByPoint(Mo.max))}yi.getCenter(n);let i=0;for(let s=0,a=e.count;s<a;s++)On.fromBufferAttribute(e,s),i=Math.max(i,n.distanceToSquared(On));if(t)for(let s=0,a=t.length;s<a;s++){let o=t[s],h=this.morphTargetsRelative;for(let l=0,d=o.count;l<d;l++)On.fromBufferAttribute(o,l),h&&(da.fromBufferAttribute(e,l),On.add(da)),i=Math.max(i,n.distanceToSquared(On))}this.boundingSphere.radius=Math.sqrt(i),isNaN(this.boundingSphere.radius)&&bt('BufferGeometry.computeBoundingSphere(): Computed radius is NaN. The "position" attribute is likely to have NaN values.',this)}}computeTangents(){let e=this.index,t=this.attributes;if(e===null||t.position===void 0||t.normal===void 0||t.uv===void 0)return void bt("BufferGeometry: .computeTangents() failed. Missing required attributes (index, position, normal or uv)");let n=t.position,i=t.normal,s=t.uv;this.hasAttribute("tangent")===!1&&this.setAttribute("tangent",new on(new Float32Array(4*n.count),4));let a=this.getAttribute("tangent"),o=[],h=[];for(let V=0;V<n.count;V++)o[V]=new P,h[V]=new P;let l=new P,d=new P,f=new P,v=new Ne,g=new Ne,M=new Ne,x=new P,u=new P;function m(V,F,J){l.fromBufferAttribute(n,V),d.fromBufferAttribute(n,F),f.fromBufferAttribute(n,J),v.fromBufferAttribute(s,V),g.fromBufferAttribute(s,F),M.fromBufferAttribute(s,J),d.sub(l),f.sub(l),g.sub(v),M.sub(v);let ae=1/(g.x*M.y-M.x*g.y);isFinite(ae)&&(x.copy(d).multiplyScalar(M.y).addScaledVector(f,-g.y).multiplyScalar(ae),u.copy(f).multiplyScalar(g.x).addScaledVector(d,-M.x).multiplyScalar(ae),o[V].add(x),o[F].add(x),o[J].add(x),h[V].add(u),h[F].add(u),h[J].add(u))}let _=this.groups;_.length===0&&(_=[{start:0,count:e.count}]);for(let V=0,F=_.length;V<F;++V){let J=_[V],ae=J.start;for(let ie=ae,Q=ae+J.count;ie<Q;ie+=3)m(e.getX(ie+0),e.getX(ie+1),e.getX(ie+2))}let S=new P,w=new P,A=new P,C=new P;function z(V){A.fromBufferAttribute(i,V),C.copy(A);let F=o[V];S.copy(F),S.sub(A.multiplyScalar(A.dot(F))).normalize(),w.crossVectors(C,F);let J=w.dot(h[V])<0?-1:1;a.setXYZW(V,S.x,S.y,S.z,J)}for(let V=0,F=_.length;V<F;++V){let J=_[V],ae=J.start;for(let ie=ae,Q=ae+J.count;ie<Q;ie+=3)z(e.getX(ie+0)),z(e.getX(ie+1)),z(e.getX(ie+2))}}computeVertexNormals(){let e=this.index,t=this.getAttribute("position");if(t!==void 0){let n=this.getAttribute("normal");if(n===void 0)n=new on(new Float32Array(3*t.count),3),this.setAttribute("normal",n);else for(let v=0,g=n.count;v<g;v++)n.setXYZ(v,0,0,0);let i=new P,s=new P,a=new P,o=new P,h=new P,l=new P,d=new P,f=new P;if(e)for(let v=0,g=e.count;v<g;v+=3){let M=e.getX(v+0),x=e.getX(v+1),u=e.getX(v+2);i.fromBufferAttribute(t,M),s.fromBufferAttribute(t,x),a.fromBufferAttribute(t,u),d.subVectors(a,s),f.subVectors(i,s),d.cross(f),o.fromBufferAttribute(n,M),h.fromBufferAttribute(n,x),l.fromBufferAttribute(n,u),o.add(d),h.add(d),l.add(d),n.setXYZ(M,o.x,o.y,o.z),n.setXYZ(x,h.x,h.y,h.z),n.setXYZ(u,l.x,l.y,l.z)}else for(let v=0,g=t.count;v<g;v+=3)i.fromBufferAttribute(t,v+0),s.fromBufferAttribute(t,v+1),a.fromBufferAttribute(t,v+2),d.subVectors(a,s),f.subVectors(i,s),d.cross(f),n.setXYZ(v+0,d.x,d.y,d.z),n.setXYZ(v+1,d.x,d.y,d.z),n.setXYZ(v+2,d.x,d.y,d.z);this.normalizeNormals(),n.needsUpdate=!0}}normalizeNormals(){let e=this.attributes.normal;for(let t=0,n=e.count;t<n;t++)On.fromBufferAttribute(e,t),On.normalize(),e.setXYZ(t,On.x,On.y,On.z)}toNonIndexed(){function e(o,h){let l=o.array,d=o.itemSize,f=o.normalized,v=new l.constructor(h.length*d),g=0,M=0;for(let x=0,u=h.length;x<u;x++){g=o.isInterleavedBufferAttribute?h[x]*o.data.stride+o.offset:h[x]*d;for(let m=0;m<d;m++)v[M++]=l[g++]}return new on(v,d,f)}if(this.index===null)return _t("BufferGeometry.toNonIndexed(): BufferGeometry is already non-indexed."),this;let t=new r,n=this.index.array,i=this.attributes;for(let o in i){let h=e(i[o],n);t.setAttribute(o,h)}let s=this.morphAttributes;for(let o in s){let h=[],l=s[o];for(let d=0,f=l.length;d<f;d++){let v=e(l[d],n);h.push(v)}t.morphAttributes[o]=h}t.morphTargetsRelative=this.morphTargetsRelative;let a=this.groups;for(let o=0,h=a.length;o<h;o++){let l=a[o];t.addGroup(l.start,l.count,l.materialIndex)}return t}toJSON(){let e={metadata:{version:4.7,type:"BufferGeometry",generator:"BufferGeometry.toJSON"}};if(e.uuid=this.uuid,e.type=this.type,this.name!==""&&(e.name=this.name),Object.keys(this.userData).length>0&&(e.userData=this.userData),this.parameters!==void 0){let h=this.parameters;for(let l in h)h[l]!==void 0&&(e[l]=h[l]);return e}e.data={attributes:{}};let t=this.index;t!==null&&(e.data.index={type:t.array.constructor.name,array:Array.prototype.slice.call(t.array)});let n=this.attributes;for(let h in n){let l=n[h];e.data.attributes[h]=l.toJSON(e.data)}let i={},s=!1;for(let h in this.morphAttributes){let l=this.morphAttributes[h],d=[];for(let f=0,v=l.length;f<v;f++){let g=l[f];d.push(g.toJSON(e.data))}d.length>0&&(i[h]=d,s=!0)}s&&(e.data.morphAttributes=i,e.data.morphTargetsRelative=this.morphTargetsRelative);let a=this.groups;a.length>0&&(e.data.groups=JSON.parse(JSON.stringify(a)));let o=this.boundingSphere;return o!==null&&(e.data.boundingSphere=o.toJSON()),e}clone(){return new this.constructor().copy(this)}copy(e){this.index=null,this.attributes={},this.morphAttributes={},this.groups=[],this.boundingBox=null,this.boundingSphere=null;let t={};this.name=e.name;let n=e.index;n!==null&&this.setIndex(n.clone());let i=e.attributes;for(let l in i){let d=i[l];this.setAttribute(l,d.clone(t))}let s=e.morphAttributes;for(let l in s){let d=[],f=s[l];for(let v=0,g=f.length;v<g;v++)d.push(f[v].clone(t));this.morphAttributes[l]=d}this.morphTargetsRelative=e.morphTargetsRelative;let a=e.groups;for(let l=0,d=a.length;l<d;l++){let f=a[l];this.addGroup(f.start,f.count,f.materialIndex)}let o=e.boundingBox;o!==null&&(this.boundingBox=o.clone());let h=e.boundingSphere;return h!==null&&(this.boundingSphere=h.clone()),this.drawRange.start=e.drawRange.start,this.drawRange.count=e.drawRange.count,this.userData=e.userData,this}dispose(){this.dispatchEvent({type:"dispose"})}};var t_=new P;var Dg=0,Wi=class extends ir{constructor(){super(),this.isMaterial=!0,Object.defineProperty(this,"id",{value:Dg++}),this.uuid=Us(),this.name="",this.type="Material",this.blending=1,this.side=0,this.vertexColors=!1,this.opacity=1,this.transparent=!1,this.alphaHash=!1,this.blendSrc=204,this.blendDst=205,this.blendEquation=100,this.blendSrcAlpha=null,this.blendDstAlpha=null,this.blendEquationAlpha=null,this.blendColor=new Ze(0,0,0),this.blendAlpha=0,this.depthFunc=3,this.depthTest=!0,this.depthWrite=!0,this.stencilWriteMask=255,this.stencilFunc=519,this.stencilRef=0,this.stencilFuncMask=255,this.stencilFail=ys,this.stencilZFail=ys,this.stencilZPass=ys,this.stencilWrite=!1,this.clippingPlanes=null,this.clipIntersection=!1,this.clipShadows=!1,this.shadowSide=null,this.colorWrite=!0,this.precision=null,this.polygonOffset=!1,this.polygonOffsetFactor=0,this.polygonOffsetUnits=0,this.dithering=!1,this.alphaToCoverage=!1,this.premultipliedAlpha=!1,this.forceSinglePass=!1,this.allowOverride=!0,this.visible=!0,this.toneMapped=!0,this.userData={},this.version=0,this._alphaTest=0}get alphaTest(){return this._alphaTest}set alphaTest(e){this._alphaTest>0!=e>0&&this.version++,this._alphaTest=e}onBeforeRender(){}onBeforeCompile(){}customProgramCacheKey(){return this.onBeforeCompile.toString()}setValues(e){if(e!==void 0)for(let t in e){let n=e[t];if(n===void 0){_t(`Material: parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&i.isColor?i.set(n):i&&i.isVector3&&n&&n.isVector3?i.copy(n):this[t]=n:_t(`Material: '${t}' is not a property of THREE.${this.type}.`)}}toJSON(e){let t=e===void 0||typeof e=="string";t&&(e={textures:{},images:{}});let n={metadata:{version:4.7,type:"Material",generator:"Material.toJSON"}};function i(s){let a=[];for(let o in s){let h=s[o];delete h.metadata,a.push(h)}return a}if(n.uuid=this.uuid,n.type=this.type,this.name!==""&&(n.name=this.name),this.color&&this.color.isColor&&(n.color=this.color.getHex()),this.roughness!==void 0&&(n.roughness=this.roughness),this.metalness!==void 0&&(n.metalness=this.metalness),this.sheen!==void 0&&(n.sheen=this.sheen),this.sheenColor&&this.sheenColor.isColor&&(n.sheenColor=this.sheenColor.getHex()),this.sheenRoughness!==void 0&&(n.sheenRoughness=this.sheenRoughness),this.emissive&&this.emissive.isColor&&(n.emissive=this.emissive.getHex()),this.emissiveIntensity!==void 0&&this.emissiveIntensity!==1&&(n.emissiveIntensity=this.emissiveIntensity),this.specular&&this.specular.isColor&&(n.specular=this.specular.getHex()),this.specularIntensity!==void 0&&(n.specularIntensity=this.specularIntensity),this.specularColor&&this.specularColor.isColor&&(n.specularColor=this.specularColor.getHex()),this.shininess!==void 0&&(n.shininess=this.shininess),this.clearcoat!==void 0&&(n.clearcoat=this.clearcoat),this.clearcoatRoughness!==void 0&&(n.clearcoatRoughness=this.clearcoatRoughness),this.clearcoatMap&&this.clearcoatMap.isTexture&&(n.clearcoatMap=this.clearcoatMap.toJSON(e).uuid),this.clearcoatRoughnessMap&&this.clearcoatRoughnessMap.isTexture&&(n.clearcoatRoughnessMap=this.clearcoatRoughnessMap.toJSON(e).uuid),this.clearcoatNormalMap&&this.clearcoatNormalMap.isTexture&&(n.clearcoatNormalMap=this.clearcoatNormalMap.toJSON(e).uuid,n.clearcoatNormalScale=this.clearcoatNormalScale.toArray()),this.sheenColorMap&&this.sheenColorMap.isTexture&&(n.sheenColorMap=this.sheenColorMap.toJSON(e).uuid),this.sheenRoughnessMap&&this.sheenRoughnessMap.isTexture&&(n.sheenRoughnessMap=this.sheenRoughnessMap.toJSON(e).uuid),this.dispersion!==void 0&&(n.dispersion=this.dispersion),this.iridescence!==void 0&&(n.iridescence=this.iridescence),this.iridescenceIOR!==void 0&&(n.iridescenceIOR=this.iridescenceIOR),this.iridescenceThicknessRange!==void 0&&(n.iridescenceThicknessRange=this.iridescenceThicknessRange),this.iridescenceMap&&this.iridescenceMap.isTexture&&(n.iridescenceMap=this.iridescenceMap.toJSON(e).uuid),this.iridescenceThicknessMap&&this.iridescenceThicknessMap.isTexture&&(n.iridescenceThicknessMap=this.iridescenceThicknessMap.toJSON(e).uuid),this.anisotropy!==void 0&&(n.anisotropy=this.anisotropy),this.anisotropyRotation!==void 0&&(n.anisotropyRotation=this.anisotropyRotation),this.anisotropyMap&&this.anisotropyMap.isTexture&&(n.anisotropyMap=this.anisotropyMap.toJSON(e).uuid),this.map&&this.map.isTexture&&(n.map=this.map.toJSON(e).uuid),this.matcap&&this.matcap.isTexture&&(n.matcap=this.matcap.toJSON(e).uuid),this.alphaMap&&this.alphaMap.isTexture&&(n.alphaMap=this.alphaMap.toJSON(e).uuid),this.lightMap&&this.lightMap.isTexture&&(n.lightMap=this.lightMap.toJSON(e).uuid,n.lightMapIntensity=this.lightMapIntensity),this.aoMap&&this.aoMap.isTexture&&(n.aoMap=this.aoMap.toJSON(e).uuid,n.aoMapIntensity=this.aoMapIntensity),this.bumpMap&&this.bumpMap.isTexture&&(n.bumpMap=this.bumpMap.toJSON(e).uuid,n.bumpScale=this.bumpScale),this.normalMap&&this.normalMap.isTexture&&(n.normalMap=this.normalMap.toJSON(e).uuid,n.normalMapType=this.normalMapType,n.normalScale=this.normalScale.toArray()),this.displacementMap&&this.displacementMap.isTexture&&(n.displacementMap=this.displacementMap.toJSON(e).uuid,n.displacementScale=this.displacementScale,n.displacementBias=this.displacementBias),this.roughnessMap&&this.roughnessMap.isTexture&&(n.roughnessMap=this.roughnessMap.toJSON(e).uuid),this.metalnessMap&&this.metalnessMap.isTexture&&(n.metalnessMap=this.metalnessMap.toJSON(e).uuid),this.emissiveMap&&this.emissiveMap.isTexture&&(n.emissiveMap=this.emissiveMap.toJSON(e).uuid),this.specularMap&&this.specularMap.isTexture&&(n.specularMap=this.specularMap.toJSON(e).uuid),this.specularIntensityMap&&this.specularIntensityMap.isTexture&&(n.specularIntensityMap=this.specularIntensityMap.toJSON(e).uuid),this.specularColorMap&&this.specularColorMap.isTexture&&(n.specularColorMap=this.specularColorMap.toJSON(e).uuid),this.envMap&&this.envMap.isTexture&&(n.envMap=this.envMap.toJSON(e).uuid,this.combine!==void 0&&(n.combine=this.combine)),this.envMapRotation!==void 0&&(n.envMapRotation=this.envMapRotation.toArray()),this.envMapIntensity!==void 0&&(n.envMapIntensity=this.envMapIntensity),this.reflectivity!==void 0&&(n.reflectivity=this.reflectivity),this.refractionRatio!==void 0&&(n.refractionRatio=this.refractionRatio),this.gradientMap&&this.gradientMap.isTexture&&(n.gradientMap=this.gradientMap.toJSON(e).uuid),this.transmission!==void 0&&(n.transmission=this.transmission),this.transmissionMap&&this.transmissionMap.isTexture&&(n.transmissionMap=this.transmissionMap.toJSON(e).uuid),this.thickness!==void 0&&(n.thickness=this.thickness),this.thicknessMap&&this.thicknessMap.isTexture&&(n.thicknessMap=this.thicknessMap.toJSON(e).uuid),this.attenuationDistance!==void 0&&this.attenuationDistance!==1/0&&(n.attenuationDistance=this.attenuationDistance),this.attenuationColor!==void 0&&(n.attenuationColor=this.attenuationColor.getHex()),this.size!==void 0&&(n.size=this.size),this.shadowSide!==null&&(n.shadowSide=this.shadowSide),this.sizeAttenuation!==void 0&&(n.sizeAttenuation=this.sizeAttenuation),this.blending!==1&&(n.blending=this.blending),this.side!==0&&(n.side=this.side),this.vertexColors===!0&&(n.vertexColors=!0),this.opacity<1&&(n.opacity=this.opacity),this.transparent===!0&&(n.transparent=!0),this.blendSrc!==204&&(n.blendSrc=this.blendSrc),this.blendDst!==205&&(n.blendDst=this.blendDst),this.blendEquation!==100&&(n.blendEquation=this.blendEquation),this.blendSrcAlpha!==null&&(n.blendSrcAlpha=this.blendSrcAlpha),this.blendDstAlpha!==null&&(n.blendDstAlpha=this.blendDstAlpha),this.blendEquationAlpha!==null&&(n.blendEquationAlpha=this.blendEquationAlpha),this.blendColor&&this.blendColor.isColor&&(n.blendColor=this.blendColor.getHex()),this.blendAlpha!==0&&(n.blendAlpha=this.blendAlpha),this.depthFunc!==3&&(n.depthFunc=this.depthFunc),this.depthTest===!1&&(n.depthTest=this.depthTest),this.depthWrite===!1&&(n.depthWrite=this.depthWrite),this.colorWrite===!1&&(n.colorWrite=this.colorWrite),this.stencilWriteMask!==255&&(n.stencilWriteMask=this.stencilWriteMask),this.stencilFunc!==519&&(n.stencilFunc=this.stencilFunc),this.stencilRef!==0&&(n.stencilRef=this.stencilRef),this.stencilFuncMask!==255&&(n.stencilFuncMask=this.stencilFuncMask),this.stencilFail!==ys&&(n.stencilFail=this.stencilFail),this.stencilZFail!==ys&&(n.stencilZFail=this.stencilZFail),this.stencilZPass!==ys&&(n.stencilZPass=this.stencilZPass),this.stencilWrite===!0&&(n.stencilWrite=this.stencilWrite),this.rotation!==void 0&&this.rotation!==0&&(n.rotation=this.rotation),this.polygonOffset===!0&&(n.polygonOffset=!0),this.polygonOffsetFactor!==0&&(n.polygonOffsetFactor=this.polygonOffsetFactor),this.polygonOffsetUnits!==0&&(n.polygonOffsetUnits=this.polygonOffsetUnits),this.linewidth!==void 0&&this.linewidth!==1&&(n.linewidth=this.linewidth),this.dashSize!==void 0&&(n.dashSize=this.dashSize),this.gapSize!==void 0&&(n.gapSize=this.gapSize),this.scale!==void 0&&(n.scale=this.scale),this.dithering===!0&&(n.dithering=!0),this.alphaTest>0&&(n.alphaTest=this.alphaTest),this.alphaHash===!0&&(n.alphaHash=!0),this.alphaToCoverage===!0&&(n.alphaToCoverage=!0),this.premultipliedAlpha===!0&&(n.premultipliedAlpha=!0),this.forceSinglePass===!0&&(n.forceSinglePass=!0),this.allowOverride===!1&&(n.allowOverride=!1),this.wireframe===!0&&(n.wireframe=!0),this.wireframeLinewidth>1&&(n.wireframeLinewidth=this.wireframeLinewidth),this.wireframeLinecap!=="round"&&(n.wireframeLinecap=this.wireframeLinecap),this.wireframeLinejoin!=="round"&&(n.wireframeLinejoin=this.wireframeLinejoin),this.flatShading===!0&&(n.flatShading=!0),this.visible===!1&&(n.visible=!1),this.toneMapped===!1&&(n.toneMapped=!1),this.fog===!1&&(n.fog=!1),Object.keys(this.userData).length>0&&(n.userData=this.userData),t){let s=i(e.textures),a=i(e.images);s.length>0&&(n.textures=s),a.length>0&&(n.images=a)}return n}clone(){return new this.constructor().copy(this)}copy(e){this.name=e.name,this.blending=e.blending,this.side=e.side,this.vertexColors=e.vertexColors,this.opacity=e.opacity,this.transparent=e.transparent,this.blendSrc=e.blendSrc,this.blendDst=e.blendDst,this.blendEquation=e.blendEquation,this.blendSrcAlpha=e.blendSrcAlpha,this.blendDstAlpha=e.blendDstAlpha,this.blendEquationAlpha=e.blendEquationAlpha,this.blendColor.copy(e.blendColor),this.blendAlpha=e.blendAlpha,this.depthFunc=e.depthFunc,this.depthTest=e.depthTest,this.depthWrite=e.depthWrite,this.stencilWriteMask=e.stencilWriteMask,this.stencilFunc=e.stencilFunc,this.stencilRef=e.stencilRef,this.stencilFuncMask=e.stencilFuncMask,this.stencilFail=e.stencilFail,this.stencilZFail=e.stencilZFail,this.stencilZPass=e.stencilZPass,this.stencilWrite=e.stencilWrite;let t=e.clippingPlanes,n=null;if(t!==null){let i=t.length;n=new Array(i);for(let s=0;s!==i;++s)n[s]=t[s].clone()}return this.clippingPlanes=n,this.clipIntersection=e.clipIntersection,this.clipShadows=e.clipShadows,this.shadowSide=e.shadowSide,this.colorWrite=e.colorWrite,this.precision=e.precision,this.polygonOffset=e.polygonOffset,this.polygonOffsetFactor=e.polygonOffsetFactor,this.polygonOffsetUnits=e.polygonOffsetUnits,this.dithering=e.dithering,this.alphaTest=e.alphaTest,this.alphaHash=e.alphaHash,this.alphaToCoverage=e.alphaToCoverage,this.premultipliedAlpha=e.premultipliedAlpha,this.forceSinglePass=e.forceSinglePass,this.allowOverride=e.allowOverride,this.visible=e.visible,this.toneMapped=e.toneMapped,this.userData=JSON.parse(JSON.stringify(e.userData)),this}dispose(){this.dispatchEvent({type:"dispose"})}set needsUpdate(e){e===!0&&this.version++}};var n_=new P,i_=new P,r_=new P,s_=new Ne,a_=new Ne,o_=new lt,l_=new P,c_=new P,h_=new P,u_=new Ne,d_=new Ne,p_=new Ne;var f_=new P,m_=new P;var Cr=new P,zu=new P,Jl=new P,Xr=new P,ku=new P,Kl=new P,Hu=new P,rr=class{constructor(e=new P,t=new P(0,0,-1)){this.origin=e,this.direction=t}set(e,t){return this.origin.copy(e),this.direction.copy(t),this}copy(e){return this.origin.copy(e.origin),this.direction.copy(e.direction),this}at(e,t){return t.copy(this.origin).addScaledVector(this.direction,e)}lookAt(e){return this.direction.copy(e).sub(this.origin).normalize(),this}recast(e){return this.origin.copy(this.at(e,Cr)),this}closestPointToPoint(e,t){t.subVectors(e,this.origin);let n=t.dot(this.direction);return n<0?t.copy(this.origin):t.copy(this.origin).addScaledVector(this.direction,n)}distanceToPoint(e){return Math.sqrt(this.distanceSqToPoint(e))}distanceSqToPoint(e){let t=Cr.subVectors(e,this.origin).dot(this.direction);return t<0?this.origin.distanceToSquared(e):(Cr.copy(this.origin).addScaledVector(this.direction,t),Cr.distanceToSquared(e))}distanceSqToSegment(e,t,n,i){zu.copy(e).add(t).multiplyScalar(.5),Jl.copy(t).sub(e).normalize(),Xr.copy(this.origin).sub(zu);let s=.5*e.distanceTo(t),a=-this.direction.dot(Jl),o=Xr.dot(this.direction),h=-Xr.dot(Jl),l=Xr.lengthSq(),d=Math.abs(1-a*a),f,v,g,M;if(d>0)if(f=a*h-o,v=a*o-h,M=s*d,f>=0)if(v>=-M)if(v<=M){let x=1/d;f*=x,v*=x,g=f*(f+a*v+2*o)+v*(a*f+v+2*h)+l}else v=s,f=Math.max(0,-(a*v+o)),g=-f*f+v*(v+2*h)+l;else v=-s,f=Math.max(0,-(a*v+o)),g=-f*f+v*(v+2*h)+l;else v<=-M?(f=Math.max(0,-(-a*s+o)),v=f>0?-s:Math.min(Math.max(-s,-h),s),g=-f*f+v*(v+2*h)+l):v<=M?(f=0,v=Math.min(Math.max(-s,-h),s),g=v*(v+2*h)+l):(f=Math.max(0,-(a*s+o)),v=f>0?s:Math.min(Math.max(-s,-h),s),g=-f*f+v*(v+2*h)+l);else v=a>0?-s:s,f=Math.max(0,-(a*v+o)),g=-f*f+v*(v+2*h)+l;return n&&n.copy(this.origin).addScaledVector(this.direction,f),i&&i.copy(zu).addScaledVector(Jl,v),g}intersectSphere(e,t){Cr.subVectors(e.center,this.origin);let n=Cr.dot(this.direction),i=Cr.dot(Cr)-n*n,s=e.radius*e.radius;if(i>s)return null;let a=Math.sqrt(s-i),o=n-a,h=n+a;return h<0?null:o<0?this.at(h,t):this.at(o,t)}intersectsSphere(e){return!(e.radius<0)&&this.distanceSqToPoint(e.center)<=e.radius*e.radius}distanceToPlane(e){let t=e.normal.dot(this.direction);if(t===0)return e.distanceToPoint(this.origin)===0?0:null;let n=-(this.origin.dot(e.normal)+e.constant)/t;return n>=0?n:null}intersectPlane(e,t){let n=this.distanceToPlane(e);return n===null?null:this.at(n,t)}intersectsPlane(e){let t=e.distanceToPoint(this.origin);return t===0?!0:e.normal.dot(this.direction)*t<0}intersectBox(e,t){let n,i,s,a,o,h,l=1/this.direction.x,d=1/this.direction.y,f=1/this.direction.z,v=this.origin;return l>=0?(n=(e.min.x-v.x)*l,i=(e.max.x-v.x)*l):(n=(e.max.x-v.x)*l,i=(e.min.x-v.x)*l),d>=0?(s=(e.min.y-v.y)*d,a=(e.max.y-v.y)*d):(s=(e.max.y-v.y)*d,a=(e.min.y-v.y)*d),n>a||s>i?null:((s>n||isNaN(n))&&(n=s),(a<i||isNaN(i))&&(i=a),f>=0?(o=(e.min.z-v.z)*f,h=(e.max.z-v.z)*f):(o=(e.max.z-v.z)*f,h=(e.min.z-v.z)*f),n>h||o>i?null:((o>n||n!=n)&&(n=o),(h<i||i!=i)&&(i=h),i<0?null:this.at(n>=0?n:i,t)))}intersectsBox(e){return this.intersectBox(e,Cr)!==null}intersectTriangle(e,t,n,i,s){ku.subVectors(t,e),Kl.subVectors(n,e),Hu.crossVectors(ku,Kl);let a,o=this.direction.dot(Hu);if(o>0){if(i)return null;a=1}else{if(!(o<0))return null;a=-1,o=-o}Xr.subVectors(this.origin,e);let h=a*this.direction.dot(Kl.crossVectors(Xr,Kl));if(h<0)return null;let l=a*this.direction.dot(ku.cross(Xr));if(l<0||h+l>o)return null;let d=-a*Xr.dot(Hu);return d<0?null:this.at(d/o,s)}applyMatrix4(e){return this.origin.applyMatrix4(e),this.direction.transformDirection(e),this}equals(e){return e.origin.equals(this.origin)&&e.direction.equals(this.direction)}clone(){return new this.constructor().copy(this)}},Tn=class extends Wi{constructor(e){super(),this.isMeshBasicMaterial=!0,this.type="MeshBasicMaterial",this.color=new Ze(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new $n,this.combine=0,this.reflectivity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.fog=e.fog,this}},zf=new lt,_s=new rr,$l=new Ni,kf=new P,Ql=new P,ec=new P,tc=new P,Gu=new P,nc=new P,Hf=new P,ic=new P,Gt=class extends En{constructor(e=new zt,t=new Tn){super(),this.isMesh=!0,this.type="Mesh",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.count=1,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),e.morphTargetInfluences!==void 0&&(this.morphTargetInfluences=e.morphTargetInfluences.slice()),e.morphTargetDictionary!==void 0&&(this.morphTargetDictionary=Object.assign({},e.morphTargetDictionary)),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}getVertexPosition(e,t){let n=this.geometry,i=n.attributes.position,s=n.morphAttributes.position,a=n.morphTargetsRelative;t.fromBufferAttribute(i,e);let o=this.morphTargetInfluences;if(s&&o){nc.set(0,0,0);for(let h=0,l=s.length;h<l;h++){let d=o[h],f=s[h];d!==0&&(Gu.fromBufferAttribute(f,e),a?nc.addScaledVector(Gu,d):nc.addScaledVector(Gu.sub(t),d))}t.add(nc)}return t}raycast(e,t){let n=this.geometry,i=this.material,s=this.matrixWorld;if(i!==void 0){if(n.boundingSphere===null&&n.computeBoundingSphere(),$l.copy(n.boundingSphere),$l.applyMatrix4(s),_s.copy(e.ray).recast(e.near),$l.containsPoint(_s.origin)===!1&&(_s.intersectSphere($l,kf)===null||_s.origin.distanceToSquared(kf)>(e.far-e.near)**2))return;zf.copy(s).invert(),_s.copy(e.ray).applyMatrix4(zf),n.boundingBox!==null&&_s.intersectsBox(n.boundingBox)===!1||this._computeIntersections(e,t,_s)}}_computeIntersections(e,t,n){let i,s=this.geometry,a=this.material,o=s.index,h=s.attributes.position,l=s.attributes.uv,d=s.attributes.uv1,f=s.attributes.normal,v=s.groups,g=s.drawRange;if(o!==null)if(Array.isArray(a))for(let M=0,x=v.length;M<x;M++){let u=v[M],m=a[u.materialIndex];for(let _=Math.max(u.start,g.start),S=Math.min(o.count,Math.min(u.start+u.count,g.start+g.count));_<S;_+=3)i=rc(this,m,e,n,l,d,f,o.getX(_),o.getX(_+1),o.getX(_+2)),i&&(i.faceIndex=Math.floor(_/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let M=Math.max(0,g.start),x=Math.min(o.count,g.start+g.count);M<x;M+=3)i=rc(this,a,e,n,l,d,f,o.getX(M),o.getX(M+1),o.getX(M+2)),i&&(i.faceIndex=Math.floor(M/3),t.push(i));else if(h!==void 0)if(Array.isArray(a))for(let M=0,x=v.length;M<x;M++){let u=v[M],m=a[u.materialIndex];for(let _=Math.max(u.start,g.start),S=Math.min(h.count,Math.min(u.start+u.count,g.start+g.count));_<S;_+=3)i=rc(this,m,e,n,l,d,f,_,_+1,_+2),i&&(i.faceIndex=Math.floor(_/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let M=Math.max(0,g.start),x=Math.min(h.count,g.start+g.count);M<x;M+=3)i=rc(this,a,e,n,l,d,f,M,M+1,M+2),i&&(i.faceIndex=Math.floor(M/3),t.push(i))}};function rc(r,e,t,n,i,s,a,o,h,l){r.getVertexPosition(o,Ql),r.getVertexPosition(h,ec),r.getVertexPosition(l,tc);let d=(function(f,v,g,M,x,u,m,_){let S;if(S=v.side===1?M.intersectTriangle(m,u,x,!0,_):M.intersectTriangle(x,u,m,v.side===0,_),S===null)return null;ic.copy(_),ic.applyMatrix4(f.matrixWorld);let w=g.ray.origin.distanceTo(ic);return w<g.near||w>g.far?null:{distance:w,point:ic.clone(),object:f}})(r,e,t,n,Ql,ec,tc,Hf);if(d){let f=new P;Rr.getBarycoord(Hf,Ql,ec,tc,f),i&&(d.uv=Rr.getInterpolatedAttribute(i,o,h,l,f,new Ne)),s&&(d.uv1=Rr.getInterpolatedAttribute(s,o,h,l,f,new Ne)),a&&(d.normal=Rr.getInterpolatedAttribute(a,o,h,l,f,new P),d.normal.dot(n.direction)>0&&d.normal.multiplyScalar(-1));let v={a:o,b:h,c:l,normal:new P,materialIndex:0};Rr.getNormal(Ql,ec,tc,v.normal),d.face=v,d.barycoord=f}return d}var g_=new P,v_=new an,__=new an,x_=new P,y_=new lt,M_=new P,b_=new Ni,S_=new lt,E_=new rr;var Fo=class extends Kn{constructor(e=null,t=1,n=1,i,s,a,o,h,l=1003,d=1003,f,v){super(null,a,o,h,l,d,i,s,f,v),this.isDataTexture=!0,this.image={data:e,width:t,height:n},this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}},T_=new lt,w_=new lt;var Oo=class extends on{constructor(e,t,n,i=1){super(e,t,n),this.isInstancedBufferAttribute=!0,this.meshPerAttribute=i}copy(e){return super.copy(e),this.meshPerAttribute=e.meshPerAttribute,this}toJSON(){let e=super.toJSON();return e.meshPerAttribute=this.meshPerAttribute,e.isInstancedBufferAttribute=!0,e}},pa=new lt,Gf=new lt,sc=[],Vf=new Pn,Ug=new lt,bo=new Gt,So=new Ni,In=class extends Gt{constructor(e,t,n){super(e,t),this.isInstancedMesh=!0,this.instanceMatrix=new Oo(new Float32Array(16*n),16),this.previousInstanceMatrix=null,this.instanceColor=null,this.morphTexture=null,this.count=n,this.boundingBox=null,this.boundingSphere=null;for(let i=0;i<n;i++)this.setMatrixAt(i,Ug)}computeBoundingBox(){let e=this.geometry,t=this.count;this.boundingBox===null&&(this.boundingBox=new Pn),e.boundingBox===null&&e.computeBoundingBox(),this.boundingBox.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,pa),Vf.copy(e.boundingBox).applyMatrix4(pa),this.boundingBox.union(Vf)}computeBoundingSphere(){let e=this.geometry,t=this.count;this.boundingSphere===null&&(this.boundingSphere=new Ni),e.boundingSphere===null&&e.computeBoundingSphere(),this.boundingSphere.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,pa),So.copy(e.boundingSphere).applyMatrix4(pa),this.boundingSphere.union(So)}copy(e,t){return super.copy(e,t),this.instanceMatrix.copy(e.instanceMatrix),e.previousInstanceMatrix!==null&&(this.previousInstanceMatrix=e.previousInstanceMatrix.clone()),e.morphTexture!==null&&(this.morphTexture=e.morphTexture.clone()),e.instanceColor!==null&&(this.instanceColor=e.instanceColor.clone()),this.count=e.count,e.boundingBox!==null&&(this.boundingBox=e.boundingBox.clone()),e.boundingSphere!==null&&(this.boundingSphere=e.boundingSphere.clone()),this}getColorAt(e,t){t.fromArray(this.instanceColor.array,3*e)}getMatrixAt(e,t){t.fromArray(this.instanceMatrix.array,16*e)}getMorphAt(e,t){let n=t.morphTargetInfluences,i=this.morphTexture.source.data.data,s=e*(n.length+1)+1;for(let a=0;a<n.length;a++)n[a]=i[s+a]}raycast(e,t){let n=this.matrixWorld,i=this.count;if(bo.geometry=this.geometry,bo.material=this.material,bo.material!==void 0&&(this.boundingSphere===null&&this.computeBoundingSphere(),So.copy(this.boundingSphere),So.applyMatrix4(n),e.ray.intersectsSphere(So)!==!1))for(let s=0;s<i;s++){this.getMatrixAt(s,pa),Gf.multiplyMatrices(n,pa),bo.matrixWorld=Gf,bo.raycast(e,sc);for(let a=0,o=sc.length;a<o;a++){let h=sc[a];h.instanceId=s,h.object=this,t.push(h)}sc.length=0}}setColorAt(e,t){this.instanceColor===null&&(this.instanceColor=new Oo(new Float32Array(3*this.instanceMatrix.count).fill(1),3)),t.toArray(this.instanceColor.array,3*e)}setMatrixAt(e,t){t.toArray(this.instanceMatrix.array,16*e)}setMorphAt(e,t){let n=t.morphTargetInfluences,i=n.length+1;this.morphTexture===null&&(this.morphTexture=new Fo(new Float32Array(i*this.count),i,this.count,bh,Fi));let s=this.morphTexture.source.data.data,a=0;for(let l=0;l<n.length;l++)a+=n[l];let o=this.geometry.morphTargetsRelative?1:1-a,h=i*e;s[h]=o,s.set(n,h+1)}updateMorphTargets(){}dispose(){this.dispatchEvent({type:"dispose"}),this.morphTexture!==null&&(this.morphTexture.dispose(),this.morphTexture=null)}},Vu=new P,Ng=new P,Fg=new Dt,Hn=class{constructor(e=new P(1,0,0),t=0){this.isPlane=!0,this.normal=e,this.constant=t}set(e,t){return this.normal.copy(e),this.constant=t,this}setComponents(e,t,n,i){return this.normal.set(e,t,n),this.constant=i,this}setFromNormalAndCoplanarPoint(e,t){return this.normal.copy(e),this.constant=-t.dot(this.normal),this}setFromCoplanarPoints(e,t,n){let i=Vu.subVectors(n,t).cross(Ng.subVectors(e,t)).normalize();return this.setFromNormalAndCoplanarPoint(i,e),this}copy(e){return this.normal.copy(e.normal),this.constant=e.constant,this}normalize(){let e=1/this.normal.length();return this.normal.multiplyScalar(e),this.constant*=e,this}negate(){return this.constant*=-1,this.normal.negate(),this}distanceToPoint(e){return this.normal.dot(e)+this.constant}distanceToSphere(e){return this.distanceToPoint(e.center)-e.radius}projectPoint(e,t){return t.copy(e).addScaledVector(this.normal,-this.distanceToPoint(e))}intersectLine(e,t){let n=e.delta(Vu),i=this.normal.dot(n);if(i===0)return this.distanceToPoint(e.start)===0?t.copy(e.start):null;let s=-(e.start.dot(this.normal)+this.constant)/i;return s<0||s>1?null:t.copy(e.start).addScaledVector(n,s)}intersectsLine(e){let t=this.distanceToPoint(e.start),n=this.distanceToPoint(e.end);return t<0&&n>0||n<0&&t>0}intersectsBox(e){return e.intersectsPlane(this)}intersectsSphere(e){return e.intersectsPlane(this)}coplanarPoint(e){return e.copy(this.normal).multiplyScalar(-this.constant)}applyMatrix4(e,t){let n=t||Fg.getNormalMatrix(e),i=this.coplanarPoint(Vu).applyMatrix4(e),s=this.normal.applyMatrix3(n).normalize();return this.constant=-i.dot(s),this}translate(e){return this.constant-=e.dot(this.normal),this}equals(e){return e.normal.equals(this.normal)&&e.constant===this.constant}clone(){return new this.constructor().copy(this)}},xs=new Ni,Og=new Ne(.5,.5),ac=new P,Kr=class{constructor(e=new Hn,t=new Hn,n=new Hn,i=new Hn,s=new Hn,a=new Hn){this.planes=[e,t,n,i,s,a]}set(e,t,n,i,s,a){let o=this.planes;return o[0].copy(e),o[1].copy(t),o[2].copy(n),o[3].copy(i),o[4].copy(s),o[5].copy(a),this}copy(e){let t=this.planes;for(let n=0;n<6;n++)t[n].copy(e.planes[n]);return this}setFromProjectionMatrix(e,t=2e3,n=!1){let i=this.planes,s=e.elements,a=s[0],o=s[1],h=s[2],l=s[3],d=s[4],f=s[5],v=s[6],g=s[7],M=s[8],x=s[9],u=s[10],m=s[11],_=s[12],S=s[13],w=s[14],A=s[15];if(i[0].setComponents(l-a,g-d,m-M,A-_).normalize(),i[1].setComponents(l+a,g+d,m+M,A+_).normalize(),i[2].setComponents(l+o,g+f,m+x,A+S).normalize(),i[3].setComponents(l-o,g-f,m-x,A-S).normalize(),n)i[4].setComponents(h,v,u,w).normalize(),i[5].setComponents(l-h,g-v,m-u,A-w).normalize();else if(i[4].setComponents(l-h,g-v,m-u,A-w).normalize(),t===Ir)i[5].setComponents(l+h,g+v,m+u,A+w).normalize();else{if(t!==ya)throw new Error("THREE.Frustum.setFromProjectionMatrix(): Invalid coordinate system: "+t);i[5].setComponents(h,v,u,w).normalize()}return this}intersectsObject(e){if(e.boundingSphere!==void 0)e.boundingSphere===null&&e.computeBoundingSphere(),xs.copy(e.boundingSphere).applyMatrix4(e.matrixWorld);else{let t=e.geometry;t.boundingSphere===null&&t.computeBoundingSphere(),xs.copy(t.boundingSphere).applyMatrix4(e.matrixWorld)}return this.intersectsSphere(xs)}intersectsSprite(e){xs.center.set(0,0,0);let t=Og.distanceTo(e.center);return xs.radius=.7071067811865476+t,xs.applyMatrix4(e.matrixWorld),this.intersectsSphere(xs)}intersectsSphere(e){let t=this.planes,n=e.center,i=-e.radius;for(let s=0;s<6;s++)if(t[s].distanceToPoint(n)<i)return!1;return!0}intersectsBox(e){let t=this.planes;for(let n=0;n<6;n++){let i=t[n];if(ac.x=i.normal.x>0?e.max.x:e.min.x,ac.y=i.normal.y>0?e.max.y:e.min.y,ac.z=i.normal.z>0?e.max.z:e.min.z,i.distanceToPoint(ac)<0)return!1}return!0}containsPoint(e){let t=this.planes;for(let n=0;n<6;n++)if(t[n].distanceToPoint(e)<0)return!1;return!0}clone(){return new this.constructor().copy(this)}},Qi=new lt,er=new Kr,Ac=class r{constructor(){this.coordinateSystem=Ir}intersectsObject(e,t){if(!t.isArrayCamera||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Qi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),er.setFromProjectionMatrix(Qi,i.coordinateSystem,i.reversedDepth),er.intersectsObject(e))return!0}return!1}intersectsSprite(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Qi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),er.setFromProjectionMatrix(Qi,i.coordinateSystem,i.reversedDepth),er.intersectsSprite(e))return!0}return!1}intersectsSphere(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Qi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),er.setFromProjectionMatrix(Qi,i.coordinateSystem,i.reversedDepth),er.intersectsSphere(e))return!0}return!1}intersectsBox(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Qi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),er.setFromProjectionMatrix(Qi,i.coordinateSystem,i.reversedDepth),er.intersectsBox(e))return!0}return!1}containsPoint(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Qi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),er.setFromProjectionMatrix(Qi,i.coordinateSystem,i.reversedDepth),er.containsPoint(e))return!0}return!1}clone(){return new r}};var id=class{constructor(){this.index=0,this.pool=[],this.list=[]}push(e,t,n,i){let s=this.pool,a=this.list;this.index>=s.length&&s.push({start:-1,count:-1,z:-1,index:-1});let o=s[this.index];a.push(o),this.index++,o.start=e,o.count=t,o.z=n,o.index=i}reset(){this.list.length=0,this.index=0}},A_=new lt,C_=new Ze(1,1,1),R_=new Kr,P_=new Ac,I_=new Pn,L_=new Ni,D_=new P,U_=new P,N_=new P,F_=new id,O_=new Gt;var Dr=class extends Wi{constructor(e){super(),this.isLineBasicMaterial=!0,this.type="LineBasicMaterial",this.color=new Ze(16777215),this.map=null,this.linewidth=1,this.linecap="round",this.linejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.linewidth=e.linewidth,this.linecap=e.linecap,this.linejoin=e.linejoin,this.fog=e.fog,this}},Cc=new P,Rc=new P,Wf=new lt,Eo=new rr,oc=new Ni,Wu=new P,jf=new P,bs=class extends En{constructor(e=new zt,t=new Dr){super(),this.isLine=!0,this.type="Line",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[0];for(let i=1,s=t.count;i<s;i++)Cc.fromBufferAttribute(t,i-1),Rc.fromBufferAttribute(t,i),n[i]=n[i-1],n[i]+=Cc.distanceTo(Rc);e.setAttribute("lineDistance",new st(n,1))}else _t("Line.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Line.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),oc.copy(n.boundingSphere),oc.applyMatrix4(i),oc.radius+=s,e.ray.intersectsSphere(oc)===!1)return;Wf.copy(i).invert(),Eo.copy(e.ray).applyMatrix4(Wf);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),h=o*o,l=this.isLineSegments?2:1,d=n.index,f=n.attributes.position;if(d!==null){let v=Math.max(0,a.start),g=Math.min(d.count,a.start+a.count);for(let M=v,x=g-1;M<x;M+=l){let u=d.getX(M),m=d.getX(M+1),_=lc(this,e,Eo,h,u,m,M);_&&t.push(_)}if(this.isLineLoop){let M=d.getX(g-1),x=d.getX(v),u=lc(this,e,Eo,h,M,x,g-1);u&&t.push(u)}}else{let v=Math.max(0,a.start),g=Math.min(f.count,a.start+a.count);for(let M=v,x=g-1;M<x;M+=l){let u=lc(this,e,Eo,h,M,M+1,M);u&&t.push(u)}if(this.isLineLoop){let M=lc(this,e,Eo,h,g-1,v,g-1);M&&t.push(M)}}}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function lc(r,e,t,n,i,s,a){let o=r.geometry.attributes.position;if(Cc.fromBufferAttribute(o,i),Rc.fromBufferAttribute(o,s),t.distanceSqToSegment(Cc,Rc,Wu,jf)>n)return;Wu.applyMatrix4(r.matrixWorld);let h=e.ray.origin.distanceTo(Wu);return h<e.near||h>e.far?void 0:{distance:h,point:jf.clone().applyMatrix4(r.matrixWorld),index:a,face:null,faceIndex:null,barycoord:null,object:r}}var Xf=new P,qf=new P,Bo=class extends bs{constructor(e,t){super(e,t),this.isLineSegments=!0,this.type="LineSegments"}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[];for(let i=0,s=t.count;i<s;i+=2)Xf.fromBufferAttribute(t,i),qf.fromBufferAttribute(t,i+1),n[i]=i===0?0:n[i-1],n[i+1]=n[i]+Xf.distanceTo(qf);e.setAttribute("lineDistance",new st(n,1))}else _t("LineSegments.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}};var $r=class extends Wi{constructor(e){super(),this.isPointsMaterial=!0,this.type="PointsMaterial",this.color=new Ze(16777215),this.map=null,this.alphaMap=null,this.size=1,this.sizeAttenuation=!0,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.alphaMap=e.alphaMap,this.size=e.size,this.sizeAttenuation=e.sizeAttenuation,this.fog=e.fog,this}},Yf=new lt,rd=new rr,cc=new Ni,hc=new P,Qr=class extends En{constructor(e=new zt,t=new $r){super(),this.isPoints=!0,this.type="Points",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Points.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),cc.copy(n.boundingSphere),cc.applyMatrix4(i),cc.radius+=s,e.ray.intersectsSphere(cc)===!1)return;Yf.copy(i).invert(),rd.copy(e.ray).applyMatrix4(Yf);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),h=o*o,l=n.index,d=n.attributes.position;if(l!==null)for(let f=Math.max(0,a.start),v=Math.min(l.count,a.start+a.count);f<v;f++){let g=l.getX(f);hc.fromBufferAttribute(d,g),Zf(hc,g,h,i,e,t,this)}else for(let f=Math.max(0,a.start),v=Math.min(d.count,a.start+a.count);f<v;f++)hc.fromBufferAttribute(d,f),Zf(hc,f,h,i,e,t,this)}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function Zf(r,e,t,n,i,s,a){let o=rd.distanceSqToPoint(r);if(o<t){let h=new P;rd.closestPointToPoint(r,h),h.applyMatrix4(n);let l=i.ray.origin.distanceTo(h);if(l<i.near||l>i.far)return;s.push({distance:l,distanceToRay:Math.sqrt(o),point:h,index:e,face:null,faceIndex:null,barycoord:null,object:a})}}var zo=class extends Kn{constructor(e=[],t=301,n,i,s,a,o,h,l,d){super(e,t,n,i,s,a,o,h,l,d),this.isCubeTexture=!0,this.flipY=!1}get images(){return this.image}set images(e){this.image=e}},bi=class extends Kn{constructor(e,t,n,i,s,a,o,h,l){super(e,t,n,i,s,a,o,h,l),this.isCanvasTexture=!0,this.needsUpdate=!0}},sr=class extends Kn{constructor(e,t,n=1014,i,s,a,o=1003,h=1003,l,d=1026,f=1){if(d!==as&&d!==1027)throw new Error("DepthTexture format must be either THREE.DepthFormat or THREE.DepthStencilFormat");super({width:e,height:t,depth:f},i,s,a,o,h,d,n,l),this.isDepthTexture=!0,this.flipY=!1,this.generateMipmaps=!1,this.compareFunction=null}copy(e){return super.copy(e),this.source=new Ea(Object.assign({},e.image)),this.compareFunction=e.compareFunction,this}toJSON(e){let t=super.toJSON(e);return this.compareFunction!==null&&(t.compareFunction=this.compareFunction),t}},Pc=class extends sr{constructor(e,t=1014,n=301,i,s,a=1003,o=1003,h,l=1026){let d={width:e,height:e,depth:1},f=[d,d,d,d,d,d];super(e,e,t,n,i,s,a,o,h,l),this.image=f,this.isCubeDepthTexture=!0,this.isCubeTexture=!0}get images(){return this.image}set images(e){this.image=e}},ko=class extends Kn{constructor(e=null){super(),this.sourceTexture=e,this.isExternalTexture=!0}copy(e){return super.copy(e),this.sourceTexture=e.sourceTexture,this}},Vn=class r extends zt{constructor(e=1,t=1,n=1,i=1,s=1,a=1){super(),this.type="BoxGeometry",this.parameters={width:e,height:t,depth:n,widthSegments:i,heightSegments:s,depthSegments:a};let o=this;i=Math.floor(i),s=Math.floor(s),a=Math.floor(a);let h=[],l=[],d=[],f=[],v=0,g=0;function M(x,u,m,_,S,w,A,C,z,V,F){let J=w/z,ae=A/V,ie=w/2,Q=A/2,re=C/2,ce=z+1,ue=V+1,ee=0,ve=0,_e=new P;for(let ze=0;ze<ue;ze++){let Be=ze*ae-Q;for(let pe=0;pe<ce;pe++){let Ee=pe*J-ie;_e[x]=Ee*_,_e[u]=Be*S,_e[m]=re,l.push(_e.x,_e.y,_e.z),_e[x]=0,_e[u]=0,_e[m]=C>0?1:-1,d.push(_e.x,_e.y,_e.z),f.push(pe/z),f.push(1-ze/V),ee+=1}}for(let ze=0;ze<V;ze++)for(let Be=0;Be<z;Be++){let pe=v+Be+ce*ze,Ee=v+Be+ce*(ze+1),Pe=v+(Be+1)+ce*(ze+1),Fe=v+(Be+1)+ce*ze;h.push(pe,Ee,Fe),h.push(Ee,Pe,Fe),ve+=6}o.addGroup(g,ve,F),g+=ve,v+=ee}M("z","y","x",-1,-1,n,t,e,a,s,0),M("z","y","x",1,-1,n,t,-e,a,s,1),M("x","z","y",1,1,e,n,t,i,a,2),M("x","z","y",1,-1,e,n,-t,i,a,3),M("x","y","z",1,-1,e,t,n,i,s,4),M("x","y","z",-1,-1,e,t,-n,i,s,5),this.setIndex(h),this.setAttribute("position",new st(l,3)),this.setAttribute("normal",new st(d,3)),this.setAttribute("uv",new st(f,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.depth,e.widthSegments,e.heightSegments,e.depthSegments)}},Ic=class r extends zt{constructor(e=1,t=1,n=4,i=8,s=1){super(),this.type="CapsuleGeometry",this.parameters={radius:e,height:t,capSegments:n,radialSegments:i,heightSegments:s},t=Math.max(0,t),n=Math.max(1,Math.floor(n)),i=Math.max(3,Math.floor(i)),s=Math.max(1,Math.floor(s));let a=[],o=[],h=[],l=[],d=t/2,f=Math.PI/2*e,v=t,g=2*f+v,M=2*n+s,x=i+1,u=new P,m=new P;for(let _=0;_<=M;_++){let S=0,w=0,A=0,C=0;if(_<=n){let F=_/n,J=F*Math.PI/2;w=-d-e*Math.cos(J),A=e*Math.sin(J),C=-e*Math.cos(J),S=F*f}else if(_<=n+s){let F=(_-n)/s;w=F*t-d,A=e,C=0,S=f+F*v}else{let F=(_-n-s)/n,J=F*Math.PI/2;w=d+e*Math.sin(J),A=e*Math.cos(J),C=e*Math.sin(J),S=f+v+F*f}let z=Math.max(0,Math.min(1,S/g)),V=0;_===0?V=.5/i:_===M&&(V=-.5/i);for(let F=0;F<=i;F++){let J=F/i,ae=J*Math.PI*2,ie=Math.sin(ae),Q=Math.cos(ae);m.x=-A*Q,m.y=w,m.z=A*ie,o.push(m.x,m.y,m.z),u.set(-A*Q,C,A*ie),u.normalize(),h.push(u.x,u.y,u.z),l.push(J+V,z)}if(_>0){let F=(_-1)*x;for(let J=0;J<i;J++){let ae=F+J,ie=F+J+1,Q=_*x+J,re=_*x+J+1;a.push(ae,ie,Q),a.push(ie,re,Q)}}}this.setIndex(a),this.setAttribute("position",new st(o,3)),this.setAttribute("normal",new st(h,3)),this.setAttribute("uv",new st(l,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.height,e.capSegments,e.radialSegments,e.heightSegments)}},Lc=class r extends zt{constructor(e=1,t=32,n=0,i=2*Math.PI){super(),this.type="CircleGeometry",this.parameters={radius:e,segments:t,thetaStart:n,thetaLength:i},t=Math.max(3,t);let s=[],a=[],o=[],h=[],l=new P,d=new Ne;a.push(0,0,0),o.push(0,0,1),h.push(.5,.5);for(let f=0,v=3;f<=t;f++,v+=3){let g=n+f/t*i;l.x=e*Math.cos(g),l.y=e*Math.sin(g),a.push(l.x,l.y,l.z),o.push(0,0,1),d.x=(a[v]/e+1)/2,d.y=(a[v+1]/e+1)/2,h.push(d.x,d.y)}for(let f=1;f<=t;f++)s.push(f,f+1,0);this.setIndex(s),this.setAttribute("position",new st(a,3)),this.setAttribute("normal",new st(o,3)),this.setAttribute("uv",new st(h,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.segments,e.thetaStart,e.thetaLength)}},Ho=class r extends zt{constructor(e=1,t=1,n=1,i=32,s=1,a=!1,o=0,h=2*Math.PI){super(),this.type="CylinderGeometry",this.parameters={radiusTop:e,radiusBottom:t,height:n,radialSegments:i,heightSegments:s,openEnded:a,thetaStart:o,thetaLength:h};let l=this;i=Math.floor(i),s=Math.floor(s);let d=[],f=[],v=[],g=[],M=0,x=[],u=n/2,m=0;function _(S){let w=M,A=new Ne,C=new P,z=0,V=S===!0?e:t,F=S===!0?1:-1;for(let ae=1;ae<=i;ae++)f.push(0,u*F,0),v.push(0,F,0),g.push(.5,.5),M++;let J=M;for(let ae=0;ae<=i;ae++){let ie=ae/i*h+o,Q=Math.cos(ie),re=Math.sin(ie);C.x=V*re,C.y=u*F,C.z=V*Q,f.push(C.x,C.y,C.z),v.push(0,F,0),A.x=.5*Q+.5,A.y=.5*re*F+.5,g.push(A.x,A.y),M++}for(let ae=0;ae<i;ae++){let ie=w+ae,Q=J+ae;S===!0?d.push(Q,Q+1,ie):d.push(Q+1,Q,ie),z+=3}l.addGroup(m,z,S===!0?1:2),m+=z}(function(){let S=new P,w=new P,A=0,C=(t-e)/n;for(let z=0;z<=s;z++){let V=[],F=z/s,J=F*(t-e)+e;for(let ae=0;ae<=i;ae++){let ie=ae/i,Q=ie*h+o,re=Math.sin(Q),ce=Math.cos(Q);w.x=J*re,w.y=-F*n+u,w.z=J*ce,f.push(w.x,w.y,w.z),S.set(re,C,ce).normalize(),v.push(S.x,S.y,S.z),g.push(ie,1-F),V.push(M++)}x.push(V)}for(let z=0;z<i;z++)for(let V=0;V<s;V++){let F=x[V][z],J=x[V+1][z],ae=x[V+1][z+1],ie=x[V][z+1];(e>0||V!==0)&&(d.push(F,J,ie),A+=3),(t>0||V!==s-1)&&(d.push(J,ae,ie),A+=3)}l.addGroup(m,A,0),m+=A})(),a===!1&&(e>0&&_(!0),t>0&&_(!1)),this.setIndex(d),this.setAttribute("position",new st(f,3)),this.setAttribute("normal",new st(v,3)),this.setAttribute("uv",new st(g,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radiusTop,e.radiusBottom,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},Dc=class r extends Ho{constructor(e=1,t=1,n=32,i=1,s=!1,a=0,o=2*Math.PI){super(0,e,t,n,i,s,a,o),this.type="ConeGeometry",this.parameters={radius:e,height:t,radialSegments:n,heightSegments:i,openEnded:s,thetaStart:a,thetaLength:o}}static fromJSON(e){return new r(e.radius,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},es=class r extends zt{constructor(e=[],t=[],n=1,i=0){super(),this.type="PolyhedronGeometry",this.parameters={vertices:e,indices:t,radius:n,detail:i};let s=[],a=[];function o(g,M,x,u){let m=u+1,_=[];for(let S=0;S<=m;S++){_[S]=[];let w=g.clone().lerp(x,S/m),A=M.clone().lerp(x,S/m),C=m-S;for(let z=0;z<=C;z++)_[S][z]=z===0&&S===m?w:w.clone().lerp(A,z/C)}for(let S=0;S<m;S++)for(let w=0;w<2*(m-S)-1;w++){let A=Math.floor(w/2);w%2==0?(h(_[S][A+1]),h(_[S+1][A]),h(_[S][A])):(h(_[S][A+1]),h(_[S+1][A+1]),h(_[S+1][A]))}}function h(g){s.push(g.x,g.y,g.z)}function l(g,M){let x=3*g;M.x=e[x+0],M.y=e[x+1],M.z=e[x+2]}function d(g,M,x,u){u<0&&g.x===1&&(a[M]=g.x-1),x.x===0&&x.z===0&&(a[M]=u/2/Math.PI+.5)}function f(g){return Math.atan2(g.z,-g.x)}function v(g){return Math.atan2(-g.y,Math.sqrt(g.x*g.x+g.z*g.z))}(function(g){let M=new P,x=new P,u=new P;for(let m=0;m<t.length;m+=3)l(t[m+0],M),l(t[m+1],x),l(t[m+2],u),o(M,x,u,g)})(i),(function(g){let M=new P;for(let x=0;x<s.length;x+=3)M.x=s[x+0],M.y=s[x+1],M.z=s[x+2],M.normalize().multiplyScalar(g),s[x+0]=M.x,s[x+1]=M.y,s[x+2]=M.z})(n),(function(){let g=new P;for(let M=0;M<s.length;M+=3){g.x=s[M+0],g.y=s[M+1],g.z=s[M+2];let x=f(g)/2/Math.PI+.5,u=v(g)/Math.PI+.5;a.push(x,1-u)}(function(){let M=new P,x=new P,u=new P,m=new P,_=new Ne,S=new Ne,w=new Ne;for(let A=0,C=0;A<s.length;A+=9,C+=6){M.set(s[A+0],s[A+1],s[A+2]),x.set(s[A+3],s[A+4],s[A+5]),u.set(s[A+6],s[A+7],s[A+8]),_.set(a[C+0],a[C+1]),S.set(a[C+2],a[C+3]),w.set(a[C+4],a[C+5]),m.copy(M).add(x).add(u).divideScalar(3);let z=f(m);d(_,C+0,M,z),d(S,C+2,x,z),d(w,C+4,u,z)}})(),(function(){for(let M=0;M<a.length;M+=6){let x=a[M+0],u=a[M+2],m=a[M+4],_=Math.max(x,u,m),S=Math.min(x,u,m);_>.9&&S<.1&&(x<.2&&(a[M+0]+=1),u<.2&&(a[M+2]+=1),m<.2&&(a[M+4]+=1))}})()})(),this.setAttribute("position",new st(s,3)),this.setAttribute("normal",new st(s.slice(),3)),this.setAttribute("uv",new st(a,2)),i===0?this.computeVertexNormals():this.normalizeNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.vertices,e.indices,e.radius,e.detail)}},Uc=class r extends es{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2,i=1/n;super([-1,-1,-1,-1,-1,1,-1,1,-1,-1,1,1,1,-1,-1,1,-1,1,1,1,-1,1,1,1,0,-i,-n,0,-i,n,0,i,-n,0,i,n,-i,-n,0,-i,n,0,i,-n,0,i,n,0,-n,0,-i,n,0,-i,-n,0,i,n,0,i],[3,11,7,3,7,15,3,15,13,7,19,17,7,17,6,7,6,15,17,4,8,17,8,10,17,10,6,8,0,16,8,16,2,8,2,10,0,12,1,0,1,18,0,18,16,6,10,2,6,2,13,6,13,15,2,16,18,2,18,3,2,3,13,18,1,9,18,9,11,18,11,3,4,14,12,4,12,0,4,0,8,11,9,5,11,5,19,11,19,7,19,5,14,19,14,4,19,4,17,1,12,14,1,14,5,1,5,9],e,t),this.type="DodecahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},uc=new P,dc=new P,ju=new P,pc=new Rr,Nc=class extends zt{constructor(e=null,t=1){if(super(),this.type="EdgesGeometry",this.parameters={geometry:e,thresholdAngle:t},e!==null){let i=Math.pow(10,4),s=Math.cos(va*t),a=e.getIndex(),o=e.getAttribute("position"),h=a?a.count:o.count,l=[0,0,0],d=["a","b","c"],f=new Array(3),v={},g=[];for(let M=0;M<h;M+=3){a?(l[0]=a.getX(M),l[1]=a.getX(M+1),l[2]=a.getX(M+2)):(l[0]=M,l[1]=M+1,l[2]=M+2);let{a:x,b:u,c:m}=pc;if(x.fromBufferAttribute(o,l[0]),u.fromBufferAttribute(o,l[1]),m.fromBufferAttribute(o,l[2]),pc.getNormal(ju),f[0]=`${Math.round(x.x*i)},${Math.round(x.y*i)},${Math.round(x.z*i)}`,f[1]=`${Math.round(u.x*i)},${Math.round(u.y*i)},${Math.round(u.z*i)}`,f[2]=`${Math.round(m.x*i)},${Math.round(m.y*i)},${Math.round(m.z*i)}`,f[0]!==f[1]&&f[1]!==f[2]&&f[2]!==f[0])for(let _=0;_<3;_++){let S=(_+1)%3,w=f[_],A=f[S],C=pc[d[_]],z=pc[d[S]],V=`${w}_${A}`,F=`${A}_${w}`;F in v&&v[F]?(ju.dot(v[F].normal)<=s&&(g.push(C.x,C.y,C.z),g.push(z.x,z.y,z.z)),v[F]=null):V in v||(v[V]={index0:l[_],index1:l[S],normal:ju.clone()})}}for(let M in v)if(v[M]){let{index0:x,index1:u}=v[M];uc.fromBufferAttribute(o,x),dc.fromBufferAttribute(o,u),g.push(uc.x,uc.y,uc.z),g.push(dc.x,dc.y,dc.z)}this.setAttribute("position",new st(g,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}},Si=class{constructor(){this.type="Curve",this.arcLengthDivisions=200,this.needsUpdate=!1,this.cacheArcLengths=null}getPoint(){_t("Curve: .getPoint() not implemented.")}getPointAt(e,t){let n=this.getUtoTmapping(e);return this.getPoint(n,t)}getPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return t}getSpacedPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPointAt(n/e));return t}getLength(){let e=this.getLengths();return e[e.length-1]}getLengths(e=this.arcLengthDivisions){if(this.cacheArcLengths&&this.cacheArcLengths.length===e+1&&!this.needsUpdate)return this.cacheArcLengths;this.needsUpdate=!1;let t=[],n,i=this.getPoint(0),s=0;t.push(0);for(let a=1;a<=e;a++)n=this.getPoint(a/e),s+=n.distanceTo(i),t.push(s),i=n;return this.cacheArcLengths=t,t}updateArcLengths(){this.needsUpdate=!0,this.getLengths()}getUtoTmapping(e,t=null){let n=this.getLengths(),i=0,s=n.length,a;a=t||e*n[s-1];let o,h=0,l=s-1;for(;h<=l;)if(i=Math.floor(h+(l-h)/2),o=n[i]-a,o<0)h=i+1;else{if(!(o>0)){l=i;break}l=i-1}if(i=l,n[i]===a)return i/(s-1);let d=n[i];return(i+(a-d)/(n[i+1]-d))/(s-1)}getTangent(e,t){let i=e-1e-4,s=e+1e-4;i<0&&(i=0),s>1&&(s=1);let a=this.getPoint(i),o=this.getPoint(s),h=t||(a.isVector2?new Ne:new P);return h.copy(o).sub(a).normalize(),h}getTangentAt(e,t){let n=this.getUtoTmapping(e);return this.getTangent(n,t)}computeFrenetFrames(e,t=!1){let n=new P,i=[],s=[],a=[],o=new P,h=new lt;for(let g=0;g<=e;g++){let M=g/e;i[g]=this.getTangentAt(M,new P)}s[0]=new P,a[0]=new P;let l=Number.MAX_VALUE,d=Math.abs(i[0].x),f=Math.abs(i[0].y),v=Math.abs(i[0].z);d<=l&&(l=d,n.set(1,0,0)),f<=l&&(l=f,n.set(0,1,0)),v<=l&&n.set(0,0,1),o.crossVectors(i[0],n).normalize(),s[0].crossVectors(i[0],o),a[0].crossVectors(i[0],s[0]);for(let g=1;g<=e;g++){if(s[g]=s[g-1].clone(),a[g]=a[g-1].clone(),o.crossVectors(i[g-1],i[g]),o.length()>Number.EPSILON){o.normalize();let M=Math.acos(Ut(i[g-1].dot(i[g]),-1,1));s[g].applyMatrix4(h.makeRotationAxis(o,M))}a[g].crossVectors(i[g],s[g])}if(t===!0){let g=Math.acos(Ut(s[0].dot(s[e]),-1,1));g/=e,i[0].dot(o.crossVectors(s[0],s[e]))>0&&(g=-g);for(let M=1;M<=e;M++)s[M].applyMatrix4(h.makeRotationAxis(i[M],g*M)),a[M].crossVectors(i[M],s[M])}return{tangents:i,normals:s,binormals:a}}clone(){return new this.constructor().copy(this)}copy(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}toJSON(){let e={metadata:{version:4.7,type:"Curve",generator:"Curve.toJSON"}};return e.arcLengthDivisions=this.arcLengthDivisions,e.type=this.type,e}fromJSON(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}},Aa=class extends Si{constructor(e=0,t=0,n=1,i=1,s=0,a=2*Math.PI,o=!1,h=0){super(),this.isEllipseCurve=!0,this.type="EllipseCurve",this.aX=e,this.aY=t,this.xRadius=n,this.yRadius=i,this.aStartAngle=s,this.aEndAngle=a,this.aClockwise=o,this.aRotation=h}getPoint(e,t=new Ne){let n=t,i=2*Math.PI,s=this.aEndAngle-this.aStartAngle,a=Math.abs(s)<Number.EPSILON;for(;s<0;)s+=i;for(;s>i;)s-=i;s<Number.EPSILON&&(s=a?0:i),this.aClockwise!==!0||a||(s===i?s=-i:s-=i);let o=this.aStartAngle+e*s,h=this.aX+this.xRadius*Math.cos(o),l=this.aY+this.yRadius*Math.sin(o);if(this.aRotation!==0){let d=Math.cos(this.aRotation),f=Math.sin(this.aRotation),v=h-this.aX,g=l-this.aY;h=v*d-g*f+this.aX,l=v*f+g*d+this.aY}return n.set(h,l)}copy(e){return super.copy(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}toJSON(){let e=super.toJSON();return e.aX=this.aX,e.aY=this.aY,e.xRadius=this.xRadius,e.yRadius=this.yRadius,e.aStartAngle=this.aStartAngle,e.aEndAngle=this.aEndAngle,e.aClockwise=this.aClockwise,e.aRotation=this.aRotation,e}fromJSON(e){return super.fromJSON(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}},Fc=class extends Aa{constructor(e,t,n,i,s,a){super(e,t,n,n,i,s,a),this.isArcCurve=!0,this.type="ArcCurve"}};function fp(){let r=0,e=0,t=0,n=0;function i(s,a,o,h){r=s,e=o,t=-3*s+3*a-2*o-h,n=2*s-2*a+o+h}return{initCatmullRom:function(s,a,o,h,l){i(a,o,l*(o-s),l*(h-a))},initNonuniformCatmullRom:function(s,a,o,h,l,d,f){let v=(a-s)/l-(o-s)/(l+d)+(o-a)/d,g=(o-a)/d-(h-a)/(d+f)+(h-o)/f;v*=d,g*=d,i(a,o,v,g)},calc:function(s){let a=s*s;return r+e*s+t*a+n*(a*s)}}}var fc=new P,Xu=new fp,qu=new fp,Yu=new fp,Ss=class extends Si{constructor(e=[],t=!1,n="centripetal",i=.5){super(),this.isCatmullRomCurve3=!0,this.type="CatmullRomCurve3",this.points=e,this.closed=t,this.curveType=n,this.tension=i}getPoint(e,t=new P){let n=t,i=this.points,s=i.length,a=(s-(this.closed?0:1))*e,o,h,l=Math.floor(a),d=a-l;this.closed?l+=l>0?0:(Math.floor(Math.abs(l)/s)+1)*s:d===0&&l===s-1&&(l=s-2,d=1),this.closed||l>0?o=i[(l-1)%s]:(fc.subVectors(i[0],i[1]).add(i[0]),o=fc);let f=i[l%s],v=i[(l+1)%s];if(this.closed||l+2<s?h=i[(l+2)%s]:(fc.subVectors(i[s-1],i[s-2]).add(i[s-1]),h=fc),this.curveType==="centripetal"||this.curveType==="chordal"){let g=this.curveType==="chordal"?.5:.25,M=Math.pow(o.distanceToSquared(f),g),x=Math.pow(f.distanceToSquared(v),g),u=Math.pow(v.distanceToSquared(h),g);x<1e-4&&(x=1),M<1e-4&&(M=x),u<1e-4&&(u=x),Xu.initNonuniformCatmullRom(o.x,f.x,v.x,h.x,M,x,u),qu.initNonuniformCatmullRom(o.y,f.y,v.y,h.y,M,x,u),Yu.initNonuniformCatmullRom(o.z,f.z,v.z,h.z,M,x,u)}else this.curveType==="catmullrom"&&(Xu.initCatmullRom(o.x,f.x,v.x,h.x,this.tension),qu.initCatmullRom(o.y,f.y,v.y,h.y,this.tension),Yu.initCatmullRom(o.z,f.z,v.z,h.z,this.tension));return n.set(Xu.calc(d),qu.calc(d),Yu.calc(d)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e.closed=this.closed,e.curveType=this.curveType,e.tension=this.tension,e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new P().fromArray(i))}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}};function Jf(r,e,t,n,i){let s=.5*(n-e),a=.5*(i-t),o=r*r;return(2*t-2*n+s+a)*(r*o)+(-3*t+3*n-2*s-a)*o+s*r+t}function Ao(r,e,t,n){return(function(i,s){let a=1-i;return a*a*s})(r,e)+(function(i,s){return 2*(1-i)*i*s})(r,t)+(function(i,s){return i*i*s})(r,n)}function Co(r,e,t,n,i){return(function(s,a){let o=1-s;return o*o*o*a})(r,e)+(function(s,a){let o=1-s;return 3*o*o*s*a})(r,t)+(function(s,a){return 3*(1-s)*s*s*a})(r,n)+(function(s,a){return s*s*s*a})(r,i)}var Go=class extends Si{constructor(e=new Ne,t=new Ne,n=new Ne,i=new Ne){super(),this.isCubicBezierCurve=!0,this.type="CubicBezierCurve",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new Ne){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(Co(e,i.x,s.x,a.x,o.x),Co(e,i.y,s.y,a.y,o.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},Oc=class extends Si{constructor(e=new P,t=new P,n=new P,i=new P){super(),this.isCubicBezierCurve3=!0,this.type="CubicBezierCurve3",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new P){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(Co(e,i.x,s.x,a.x,o.x),Co(e,i.y,s.y,a.y,o.y),Co(e,i.z,s.z,a.z,o.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},Vo=class extends Si{constructor(e=new Ne,t=new Ne){super(),this.isLineCurve=!0,this.type="LineCurve",this.v1=e,this.v2=t}getPoint(e,t=new Ne){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new Ne){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Bc=class extends Si{constructor(e=new P,t=new P){super(),this.isLineCurve3=!0,this.type="LineCurve3",this.v1=e,this.v2=t}getPoint(e,t=new P){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new P){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Wo=class extends Si{constructor(e=new Ne,t=new Ne,n=new Ne){super(),this.isQuadraticBezierCurve=!0,this.type="QuadraticBezierCurve",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new Ne){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Ao(e,i.x,s.x,a.x),Ao(e,i.y,s.y,a.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Es=class extends Si{constructor(e=new P,t=new P,n=new P){super(),this.isQuadraticBezierCurve3=!0,this.type="QuadraticBezierCurve3",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new P){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Ao(e,i.x,s.x,a.x),Ao(e,i.y,s.y,a.y),Ao(e,i.z,s.z,a.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},jo=class extends Si{constructor(e=[]){super(),this.isSplineCurve=!0,this.type="SplineCurve",this.points=e}getPoint(e,t=new Ne){let n=t,i=this.points,s=(i.length-1)*e,a=Math.floor(s),o=s-a,h=i[a===0?a:a-1],l=i[a],d=i[a>i.length-2?i.length-1:a+1],f=i[a>i.length-3?i.length-1:a+2];return n.set(Jf(o,h.x,l.x,d.x,f.x),Jf(o,h.y,l.y,d.y,f.y)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new Ne().fromArray(i))}return this}},zc=Object.freeze({__proto__:null,ArcCurve:Fc,CatmullRomCurve3:Ss,CubicBezierCurve:Go,CubicBezierCurve3:Oc,EllipseCurve:Aa,LineCurve:Vo,LineCurve3:Bc,QuadraticBezierCurve:Wo,QuadraticBezierCurve3:Es,SplineCurve:jo}),kc=class extends Si{constructor(){super(),this.type="CurvePath",this.curves=[],this.autoClose=!1}add(e){this.curves.push(e)}closePath(){let e=this.curves[0].getPoint(0),t=this.curves[this.curves.length-1].getPoint(1);if(!e.equals(t)){let n=e.isVector2===!0?"LineCurve":"LineCurve3";this.curves.push(new zc[n](t,e))}return this}getPoint(e,t){let n=e*this.getLength(),i=this.getCurveLengths(),s=0;for(;s<i.length;){if(i[s]>=n){let a=i[s]-n,o=this.curves[s],h=o.getLength(),l=h===0?0:1-a/h;return o.getPointAt(l,t)}s++}return null}getLength(){let e=this.getCurveLengths();return e[e.length-1]}updateArcLengths(){this.needsUpdate=!0,this.cacheLengths=null,this.getCurveLengths()}getCurveLengths(){if(this.cacheLengths&&this.cacheLengths.length===this.curves.length)return this.cacheLengths;let e=[],t=0;for(let n=0,i=this.curves.length;n<i;n++)t+=this.curves[n].getLength(),e.push(t);return this.cacheLengths=e,e}getSpacedPoints(e=40){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return this.autoClose&&t.push(t[0]),t}getPoints(e=12){let t=[],n;for(let i=0,s=this.curves;i<s.length;i++){let a=s[i],o=a.isEllipseCurve?2*e:a.isLineCurve||a.isLineCurve3?1:a.isSplineCurve?e*a.points.length:e,h=a.getPoints(o);for(let l=0;l<h.length;l++){let d=h[l];n&&n.equals(d)||(t.push(d),n=d)}}return this.autoClose&&t.length>1&&!t[t.length-1].equals(t[0])&&t.push(t[0]),t}copy(e){super.copy(e),this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(i.clone())}return this.autoClose=e.autoClose,this}toJSON(){let e=super.toJSON();e.autoClose=this.autoClose,e.curves=[];for(let t=0,n=this.curves.length;t<n;t++){let i=this.curves[t];e.curves.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.autoClose=e.autoClose,this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(new zc[i.type]().fromJSON(i))}return this}},Xo=class extends kc{constructor(e){super(),this.type="Path",this.currentPoint=new Ne,e&&this.setFromPoints(e)}setFromPoints(e){this.moveTo(e[0].x,e[0].y);for(let t=1,n=e.length;t<n;t++)this.lineTo(e[t].x,e[t].y);return this}moveTo(e,t){return this.currentPoint.set(e,t),this}lineTo(e,t){let n=new Vo(this.currentPoint.clone(),new Ne(e,t));return this.curves.push(n),this.currentPoint.set(e,t),this}quadraticCurveTo(e,t,n,i){let s=new Wo(this.currentPoint.clone(),new Ne(e,t),new Ne(n,i));return this.curves.push(s),this.currentPoint.set(n,i),this}bezierCurveTo(e,t,n,i,s,a){let o=new Go(this.currentPoint.clone(),new Ne(e,t),new Ne(n,i),new Ne(s,a));return this.curves.push(o),this.currentPoint.set(s,a),this}splineThru(e){let t=[this.currentPoint.clone()].concat(e),n=new jo(t);return this.curves.push(n),this.currentPoint.copy(e[e.length-1]),this}arc(e,t,n,i,s,a){let o=this.currentPoint.x,h=this.currentPoint.y;return this.absarc(e+o,t+h,n,i,s,a),this}absarc(e,t,n,i,s,a){return this.absellipse(e,t,n,n,i,s,a),this}ellipse(e,t,n,i,s,a,o,h){let l=this.currentPoint.x,d=this.currentPoint.y;return this.absellipse(e+l,t+d,n,i,s,a,o,h),this}absellipse(e,t,n,i,s,a,o,h){let l=new Aa(e,t,n,i,s,a,o,h);if(this.curves.length>0){let f=l.getPoint(0);f.equals(this.currentPoint)||this.lineTo(f.x,f.y)}this.curves.push(l);let d=l.getPoint(1);return this.currentPoint.copy(d),this}copy(e){return super.copy(e),this.currentPoint.copy(e.currentPoint),this}toJSON(){let e=super.toJSON();return e.currentPoint=this.currentPoint.toArray(),e}fromJSON(e){return super.fromJSON(e),this.currentPoint.fromArray(e.currentPoint),this}},qo=class extends Xo{constructor(e){super(e),this.uuid=Us(),this.type="Shape",this.holes=[]}getPointsHoles(e){let t=[];for(let n=0,i=this.holes.length;n<i;n++)t[n]=this.holes[n].getPoints(e);return t}extractPoints(e){return{shape:this.getPoints(e),holes:this.getPointsHoles(e)}}copy(e){super.copy(e),this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.uuid=this.uuid,e.holes=[];for(let t=0,n=this.holes.length;t<n;t++){let i=this.holes[t];e.holes.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.uuid=e.uuid,this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(new Xo().fromJSON(i))}return this}};function Bg(r,e,t=2){let n=e&&e.length,i=n?e[0]*t:r.length,s=Kf(r,0,i,t,!0),a=[];if(!s||s.next===s.prev)return a;let o,h,l;if(n&&(s=(function(d,f,v,g){let M=[];for(let x=0,u=f.length;x<u;x++){let m=Kf(d,f[x]*g,x<u-1?f[x+1]*g:d.length,g,!1);m===m.next&&(m.steiner=!0),M.push(Xg(m))}M.sort(Vg);for(let x=0;x<M.length;x++)v=Wg(M[x],v);return v})(r,e,s,t)),r.length>80*t){o=r[0],h=r[1];let d=o,f=h;for(let v=t;v<i;v+=t){let g=r[v],M=r[v+1];g<o&&(o=g),M<h&&(h=M),g>d&&(d=g),M>f&&(f=M)}l=Math.max(d-o,f-h),l=l!==0?32767/l:0}return Yo(s,a,t,o,h,l,0),a}function Kf(r,e,t,n,i){let s;if(i===(function(a,o,h,l){let d=0;for(let f=o,v=h-l;f<h;f+=l)d+=(a[v]-a[f])*(a[f+1]+a[v+1]),v=f;return d})(r,e,t,n)>0)for(let a=e;a<t;a+=n)s=$f(a/n|0,r[a],r[a+1],s);else for(let a=t-n;a>=e;a-=n)s=$f(a/n|0,r[a],r[a+1],s);return s&&Ca(s,s.next)&&(Jo(s),s=s.next),s}function Ts(r,e){if(!r)return r;e||(e=r);let t,n=r;do if(t=!1,n.steiner||!Ca(n,n.next)&&vn(n.prev,n,n.next)!==0)n=n.next;else{if(Jo(n),n=e=n.prev,n===n.next)break;t=!0}while(t||n!==e);return e}function Yo(r,e,t,n,i,s,a){if(!r)return;!a&&s&&(function(h,l,d,f){let v=h;do v.z===0&&(v.z=sd(v.x,v.y,l,d,f)),v.prevZ=v.prev,v.nextZ=v.next,v=v.next;while(v!==h);v.prevZ.nextZ=null,v.prevZ=null,(function(g){let M,x=1;do{let u,m=g;g=null;let _=null;for(M=0;m;){M++;let S=m,w=0;for(let C=0;C<x&&(w++,S=S.nextZ,S);C++);let A=x;for(;w>0||A>0&&S;)w!==0&&(A===0||!S||m.z<=S.z)?(u=m,m=m.nextZ,w--):(u=S,S=S.nextZ,A--),_?_.nextZ=u:g=u,u.prevZ=_,_=u;m=S}_.nextZ=null,x*=2}while(M>1)})(v)})(r,n,i,s);let o=r;for(;r.prev!==r.next;){let h=r.prev,l=r.next;if(s?kg(r,n,i,s):zg(r))e.push(h.i,r.i,l.i),Jo(r),r=l.next,o=l.next;else if((r=l)===o){a?a===1?Yo(r=Hg(Ts(r),e),e,t,n,i,s,2):a===2&&Gg(r,e,t,n,i,s):Yo(Ts(r),e,t,n,i,s,1);break}}}function zg(r){let e=r.prev,t=r,n=r.next;if(vn(e,t,n)>=0)return!1;let i=e.x,s=t.x,a=n.x,o=e.y,h=t.y,l=n.y,d=Math.min(i,s,a),f=Math.min(o,h,l),v=Math.max(i,s,a),g=Math.max(o,h,l),M=n.next;for(;M!==e;){if(M.x>=d&&M.x<=v&&M.y>=f&&M.y<=g&&To(i,o,s,h,a,l,M.x,M.y)&&vn(M.prev,M,M.next)>=0)return!1;M=M.next}return!0}function kg(r,e,t,n){let i=r.prev,s=r,a=r.next;if(vn(i,s,a)>=0)return!1;let o=i.x,h=s.x,l=a.x,d=i.y,f=s.y,v=a.y,g=Math.min(o,h,l),M=Math.min(d,f,v),x=Math.max(o,h,l),u=Math.max(d,f,v),m=sd(g,M,e,t,n),_=sd(x,u,e,t,n),S=r.prevZ,w=r.nextZ;for(;S&&S.z>=m&&w&&w.z<=_;){if(S.x>=g&&S.x<=x&&S.y>=M&&S.y<=u&&S!==i&&S!==a&&To(o,d,h,f,l,v,S.x,S.y)&&vn(S.prev,S,S.next)>=0||(S=S.prevZ,w.x>=g&&w.x<=x&&w.y>=M&&w.y<=u&&w!==i&&w!==a&&To(o,d,h,f,l,v,w.x,w.y)&&vn(w.prev,w,w.next)>=0))return!1;w=w.nextZ}for(;S&&S.z>=m;){if(S.x>=g&&S.x<=x&&S.y>=M&&S.y<=u&&S!==i&&S!==a&&To(o,d,h,f,l,v,S.x,S.y)&&vn(S.prev,S,S.next)>=0)return!1;S=S.prevZ}for(;w&&w.z<=_;){if(w.x>=g&&w.x<=x&&w.y>=M&&w.y<=u&&w!==i&&w!==a&&To(o,d,h,f,l,v,w.x,w.y)&&vn(w.prev,w,w.next)>=0)return!1;w=w.nextZ}return!0}function Hg(r,e){let t=r;do{let n=t.prev,i=t.next.next;!Ca(n,i)&&$m(n,t,t.next,i)&&Zo(n,i)&&Zo(i,n)&&(e.push(n.i,t.i,i.i),Jo(t),Jo(t.next),t=r=i),t=t.next}while(t!==r);return Ts(t)}function Gg(r,e,t,n,i,s){let a=r;do{let o=a.next.next;for(;o!==a.prev;){if(a.i!==o.i&&qg(a,o)){let h=Qm(a,o);return a=Ts(a,a.next),h=Ts(h,h.next),Yo(a,e,t,n,i,s,0),void Yo(h,e,t,n,i,s,0)}o=o.next}a=a.next}while(a!==r)}function Vg(r,e){let t=r.x-e.x;return t===0&&(t=r.y-e.y,t===0)&&(t=(r.next.y-r.y)/(r.next.x-r.x)-(e.next.y-e.y)/(e.next.x-e.x)),t}function Wg(r,e){let t=(function(i,s){let a=s,o=i.x,h=i.y,l,d=-1/0;if(Ca(i,a))return a;do{if(Ca(i,a.next))return a.next;if(h<=a.y&&h>=a.next.y&&a.next.y!==a.y){let x=a.x+(h-a.y)*(a.next.x-a.x)/(a.next.y-a.y);if(x<=o&&x>d&&(d=x,l=a.x<a.next.x?a:a.next,x===o))return l}a=a.next}while(a!==s);if(!l)return null;let f=l,v=l.x,g=l.y,M=1/0;a=l;do{if(o>=a.x&&a.x>=v&&o!==a.x&&Km(h<g?o:d,h,v,g,h<g?d:o,h,a.x,a.y)){let x=Math.abs(h-a.y)/(o-a.x);Zo(a,i)&&(x<M||x===M&&(a.x>l.x||a.x===l.x&&jg(l,a)))&&(l=a,M=x)}a=a.next}while(a!==f);return l})(r,e);if(!t)return e;let n=Qm(t,r);return Ts(n,n.next),Ts(t,t.next)}function jg(r,e){return vn(r.prev,r,e.prev)<0&&vn(e.next,r,r.next)<0}function sd(r,e,t,n,i){return(r=1431655765&((r=858993459&((r=252645135&((r=16711935&((r=(r-t)*i|0)|r<<8))|r<<4))|r<<2))|r<<1))|(e=1431655765&((e=858993459&((e=252645135&((e=16711935&((e=(e-n)*i|0)|e<<8))|e<<4))|e<<2))|e<<1))<<1}function Xg(r){let e=r,t=r;do(e.x<t.x||e.x===t.x&&e.y<t.y)&&(t=e),e=e.next;while(e!==r);return t}function Km(r,e,t,n,i,s,a,o){return(i-a)*(e-o)>=(r-a)*(s-o)&&(r-a)*(n-o)>=(t-a)*(e-o)&&(t-a)*(s-o)>=(i-a)*(n-o)}function To(r,e,t,n,i,s,a,o){return!(r===a&&e===o)&&Km(r,e,t,n,i,s,a,o)}function qg(r,e){return r.next.i!==e.i&&r.prev.i!==e.i&&!(function(t,n){let i=t;do{if(i.i!==t.i&&i.next.i!==t.i&&i.i!==n.i&&i.next.i!==n.i&&$m(i,i.next,t,n))return!0;i=i.next}while(i!==t);return!1})(r,e)&&(Zo(r,e)&&Zo(e,r)&&(function(t,n){let i=t,s=!1,a=(t.x+n.x)/2,o=(t.y+n.y)/2;do i.y>o!=i.next.y>o&&i.next.y!==i.y&&a<(i.next.x-i.x)*(o-i.y)/(i.next.y-i.y)+i.x&&(s=!s),i=i.next;while(i!==t);return s})(r,e)&&(vn(r.prev,r,e.prev)||vn(r,e.prev,e))||Ca(r,e)&&vn(r.prev,r,r.next)>0&&vn(e.prev,e,e.next)>0)}function vn(r,e,t){return(e.y-r.y)*(t.x-e.x)-(e.x-r.x)*(t.y-e.y)}function Ca(r,e){return r.x===e.x&&r.y===e.y}function $m(r,e,t,n){let i=gc(vn(r,e,t)),s=gc(vn(r,e,n)),a=gc(vn(t,n,r)),o=gc(vn(t,n,e));return i!==s&&a!==o||!(i!==0||!mc(r,t,e))||!(s!==0||!mc(r,n,e))||!(a!==0||!mc(t,r,n))||!(o!==0||!mc(t,e,n))}function mc(r,e,t){return e.x<=Math.max(r.x,t.x)&&e.x>=Math.min(r.x,t.x)&&e.y<=Math.max(r.y,t.y)&&e.y>=Math.min(r.y,t.y)}function gc(r){return r>0?1:r<0?-1:0}function Zo(r,e){return vn(r.prev,r,r.next)<0?vn(r,e,r.next)>=0&&vn(r,r.prev,e)>=0:vn(r,e,r.prev)<0||vn(r,r.next,e)<0}function Qm(r,e){let t=ad(r.i,r.x,r.y),n=ad(e.i,e.x,e.y),i=r.next,s=e.prev;return r.next=e,e.prev=r,t.next=i,i.prev=t,n.next=t,t.prev=n,s.next=n,n.prev=s,n}function $f(r,e,t,n){let i=ad(r,e,t);return n?(i.next=n.next,i.prev=n,n.next.prev=i,n.next=i):(i.prev=i,i.next=i),i}function Jo(r){r.next.prev=r.prev,r.prev.next=r.next,r.prevZ&&(r.prevZ.nextZ=r.nextZ),r.nextZ&&(r.nextZ.prevZ=r.prevZ)}function ad(r,e,t){return{i:r,x:e,y:t,prev:null,next:null,z:0,prevZ:null,nextZ:null,steiner:!1}}var od=class{static triangulate(e,t,n=2){return Bg(e,t,n)}},nr=class r{static area(e){let t=e.length,n=0;for(let i=t-1,s=0;s<t;i=s++)n+=e[i].x*e[s].y-e[s].x*e[i].y;return .5*n}static isClockWise(e){return r.area(e)<0}static triangulateShape(e,t){let n=[],i=[],s=[];Qf(e),em(n,e);let a=e.length;t.forEach(Qf);for(let h=0;h<t.length;h++)i.push(a),a+=t[h].length,em(n,t[h]);let o=od.triangulate(n,i);for(let h=0;h<o.length;h+=3)s.push(o.slice(h,h+3));return s}};function Qf(r){let e=r.length;e>2&&r[e-1].equals(r[0])&&r.pop()}function em(r,e){for(let t=0;t<e.length;t++)r.push(e[t].x),r.push(e[t].y)}var Hc=class r extends zt{constructor(e=new qo([new Ne(.5,.5),new Ne(-.5,.5),new Ne(-.5,-.5),new Ne(.5,-.5)]),t={}){super(),this.type="ExtrudeGeometry",this.parameters={shapes:e,options:t},e=Array.isArray(e)?e:[e];let n=this,i=[],s=[];for(let o=0,h=e.length;o<h;o++)a(e[o]);function a(o){let h=[],l=t.curveSegments!==void 0?t.curveSegments:12,d=t.steps!==void 0?t.steps:1,f=t.depth!==void 0?t.depth:1,v=t.bevelEnabled===void 0||t.bevelEnabled,g=t.bevelThickness!==void 0?t.bevelThickness:.2,M=t.bevelSize!==void 0?t.bevelSize:g-.1,x=t.bevelOffset!==void 0?t.bevelOffset:0,u=t.bevelSegments!==void 0?t.bevelSegments:3,m=t.extrudePath,_=t.UVGenerator!==void 0?t.UVGenerator:Yg,S,w,A,C,z,V=!1;if(m){S=m.getSpacedPoints(d),V=!0,v=!1;let X=!!m.isCatmullRomCurve3&&m.closed;w=m.computeFrenetFrames(d,X),A=new P,C=new P,z=new P}v||(u=0,g=0,M=0,x=0);let F=o.extractPoints(l),J=F.shape,ae=F.holes;if(!nr.isClockWise(J)){J=J.reverse();for(let X=0,R=ae.length;X<R;X++){let O=ae[X];nr.isClockWise(O)&&(ae[X]=O.reverse())}}function ie(X){let R=10000000000000001e-36,O=X[0];for(let K=1;K<=X.length;K++){let $=K%X.length,Te=X[$],we=Te.x-O.x,ne=Te.y-O.y,ye=we*we+ne*ne,be=Math.max(Math.abs(Te.x),Math.abs(Te.y),Math.abs(O.x),Math.abs(O.y));ye<=R*be*be?(X.splice($,1),K--):O=Te}}ie(J),ae.forEach(ie);let Q=ae.length,re=J;for(let X=0;X<Q;X++){let R=ae[X];J=J.concat(R)}function ce(X,R,O){return R||bt("ExtrudeGeometry: vec does not exist"),X.clone().addScaledVector(R,O)}let ue=J.length;function ee(X,R,O){let K,$,Te,we=X.x-R.x,ne=X.y-R.y,ye=O.x-X.x,be=O.y-X.y,fe=we*we+ne*ne,Se=we*be-ne*ye;if(Math.abs(Se)>Number.EPSILON){let Le=Math.sqrt(fe),Ve=Math.sqrt(ye*ye+be*be),et=R.x-ne/Le,tt=R.y+we/Le,ht=((O.x-be/Ve-et)*be-(O.y+ye/Ve-tt)*ye)/(we*be-ne*ye);K=et+we*ht-X.x,$=tt+ne*ht-X.y;let je=K*K+$*$;if(je<=2)return new Ne(K,$);Te=Math.sqrt(je/2)}else{let Le=!1;we>Number.EPSILON?ye>Number.EPSILON&&(Le=!0):we<-Number.EPSILON?ye<-Number.EPSILON&&(Le=!0):Math.sign(ne)===Math.sign(be)&&(Le=!0),Le?(K=-ne,$=we,Te=Math.sqrt(fe)):(K=we,$=ne,Te=Math.sqrt(fe/2))}return new Ne(K/Te,$/Te)}let ve=[];for(let X=0,R=re.length,O=R-1,K=X+1;X<R;X++,O++,K++)O===R&&(O=0),K===R&&(K=0),ve[X]=ee(re[X],re[O],re[K]);let _e=[],ze,Be,pe=ve.concat();for(let X=0,R=Q;X<R;X++){let O=ae[X];ze=[];for(let K=0,$=O.length,Te=$-1,we=K+1;K<$;K++,Te++,we++)Te===$&&(Te=0),we===$&&(we=0),ze[K]=ee(O[K],O[Te],O[we]);_e.push(ze),pe=pe.concat(ze)}if(u===0)Be=nr.triangulateShape(re,ae);else{let X=[],R=[];for(let O=0;O<u;O++){let K=O/u,$=g*Math.cos(K*Math.PI/2),Te=M*Math.sin(K*Math.PI/2)+x;for(let we=0,ne=re.length;we<ne;we++){let ye=ce(re[we],ve[we],Te);Ke(ye.x,ye.y,-$),K===0&&X.push(ye)}for(let we=0,ne=Q;we<ne;we++){let ye=ae[we];ze=_e[we];let be=[];for(let fe=0,Se=ye.length;fe<Se;fe++){let Le=ce(ye[fe],ze[fe],Te);Ke(Le.x,Le.y,-$),K===0&&be.push(Le)}K===0&&R.push(be)}}Be=nr.triangulateShape(X,R)}let Ee=Be.length,Pe=M+x;for(let X=0;X<ue;X++){let R=v?ce(J[X],pe[X],Pe):J[X];V?(C.copy(w.normals[0]).multiplyScalar(R.x),A.copy(w.binormals[0]).multiplyScalar(R.y),z.copy(S[0]).add(C).add(A),Ke(z.x,z.y,z.z)):Ke(R.x,R.y,0)}for(let X=1;X<=d;X++)for(let R=0;R<ue;R++){let O=v?ce(J[R],pe[R],Pe):J[R];V?(C.copy(w.normals[X]).multiplyScalar(O.x),A.copy(w.binormals[X]).multiplyScalar(O.y),z.copy(S[X]).add(C).add(A),Ke(z.x,z.y,z.z)):Ke(O.x,O.y,f/d*X)}for(let X=u-1;X>=0;X--){let R=X/u,O=g*Math.cos(R*Math.PI/2),K=M*Math.sin(R*Math.PI/2)+x;for(let $=0,Te=re.length;$<Te;$++){let we=ce(re[$],ve[$],K);Ke(we.x,we.y,f+O)}for(let $=0,Te=ae.length;$<Te;$++){let we=ae[$];ze=_e[$];for(let ne=0,ye=we.length;ne<ye;ne++){let be=ce(we[ne],ze[ne],K);V?Ke(be.x,be.y+S[d-1].y,S[d-1].x+O):Ke(be.x,be.y,f+O)}}}function Fe(X,R){let O=X.length;for(;--O>=0;){let K=O,$=O-1;$<0&&($=X.length-1);for(let Te=0,we=d+2*u;Te<we;Te++){let ne=ue*Te,ye=ue*(Te+1);D(R+K+ne,R+$+ne,R+$+ye,R+K+ye)}}}function Ke(X,R,O){h.push(X),h.push(R),h.push(O)}function We(X,R,O){I(X),I(R),I(O);let K=i.length/3,$=_.generateTopUV(n,i,K-3,K-2,K-1);te($[0]),te($[1]),te($[2])}function D(X,R,O,K){I(X),I(R),I(K),I(R),I(O),I(K);let $=i.length/3,Te=_.generateSideWallUV(n,i,$-6,$-3,$-2,$-1);te(Te[0]),te(Te[1]),te(Te[3]),te(Te[1]),te(Te[2]),te(Te[3])}function I(X){i.push(h[3*X+0]),i.push(h[3*X+1]),i.push(h[3*X+2])}function te(X){s.push(X.x),s.push(X.y)}(function(){let X=i.length/3;if(v){let R=0,O=ue*R;for(let K=0;K<Ee;K++){let $=Be[K];We($[2]+O,$[1]+O,$[0]+O)}R=d+2*u,O=ue*R;for(let K=0;K<Ee;K++){let $=Be[K];We($[0]+O,$[1]+O,$[2]+O)}}else{for(let R=0;R<Ee;R++){let O=Be[R];We(O[2],O[1],O[0])}for(let R=0;R<Ee;R++){let O=Be[R];We(O[0]+ue*d,O[1]+ue*d,O[2]+ue*d)}}n.addGroup(X,i.length/3-X,0)})(),(function(){let X=i.length/3,R=0;Fe(re,R),R+=re.length;for(let O=0,K=ae.length;O<K;O++){let $=ae[O];Fe($,R),R+=$.length}n.addGroup(X,i.length/3-X,1)})()}this.setAttribute("position",new st(i,3)),this.setAttribute("uv",new st(s,2)),this.computeVertexNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return(function(t,n,i){if(i.shapes=[],Array.isArray(t))for(let s=0,a=t.length;s<a;s++){let o=t[s];i.shapes.push(o.uuid)}else i.shapes.push(t.uuid);return i.options=Object.assign({},n),n.extrudePath!==void 0&&(i.options.extrudePath=n.extrudePath.toJSON()),i})(this.parameters.shapes,this.parameters.options,e)}static fromJSON(e,t){let n=[];for(let s=0,a=e.shapes.length;s<a;s++){let o=t[e.shapes[s]];n.push(o)}let i=e.options.extrudePath;return i!==void 0&&(e.options.extrudePath=new zc[i.type]().fromJSON(i)),new r(n,e.options)}},Yg={generateTopUV:function(r,e,t,n,i){let s=e[3*t],a=e[3*t+1],o=e[3*n],h=e[3*n+1],l=e[3*i],d=e[3*i+1];return[new Ne(s,a),new Ne(o,h),new Ne(l,d)]},generateSideWallUV:function(r,e,t,n,i,s){let a=e[3*t],o=e[3*t+1],h=e[3*t+2],l=e[3*n],d=e[3*n+1],f=e[3*n+2],v=e[3*i],g=e[3*i+1],M=e[3*i+2],x=e[3*s],u=e[3*s+1],m=e[3*s+2];return Math.abs(o-d)<Math.abs(a-l)?[new Ne(a,1-h),new Ne(l,1-f),new Ne(v,1-M),new Ne(x,1-m)]:[new Ne(o,1-h),new Ne(d,1-f),new Ne(g,1-M),new Ne(u,1-m)]}},Gc=class r extends es{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2;super([-1,n,0,1,n,0,-1,-n,0,1,-n,0,0,-1,n,0,1,n,0,-1,-n,0,1,-n,n,0,-1,n,0,1,-n,0,-1,-n,0,1],[0,11,5,0,5,1,0,1,7,0,7,10,0,10,11,1,5,9,5,11,4,11,10,2,10,7,6,7,1,8,3,9,4,3,4,2,3,2,6,3,6,8,3,8,9,4,9,5,2,4,11,6,2,10,8,6,7,9,8,1],e,t),this.type="IcosahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Vc=class r extends zt{constructor(e=[new Ne(0,-.5),new Ne(.5,0),new Ne(0,.5)],t=12,n=0,i=2*Math.PI){super(),this.type="LatheGeometry",this.parameters={points:e,segments:t,phiStart:n,phiLength:i},t=Math.floor(t),i=Ut(i,0,2*Math.PI);let s=[],a=[],o=[],h=[],l=[],d=1/t,f=new P,v=new Ne,g=new P,M=new P,x=new P,u=0,m=0;for(let _=0;_<=e.length-1;_++)switch(_){case 0:u=e[_+1].x-e[_].x,m=e[_+1].y-e[_].y,g.x=1*m,g.y=-u,g.z=0*m,x.copy(g),g.normalize(),h.push(g.x,g.y,g.z);break;case e.length-1:h.push(x.x,x.y,x.z);break;default:u=e[_+1].x-e[_].x,m=e[_+1].y-e[_].y,g.x=1*m,g.y=-u,g.z=0*m,M.copy(g),g.x+=x.x,g.y+=x.y,g.z+=x.z,g.normalize(),h.push(g.x,g.y,g.z),x.copy(M)}for(let _=0;_<=t;_++){let S=n+_*d*i,w=Math.sin(S),A=Math.cos(S);for(let C=0;C<=e.length-1;C++){f.x=e[C].x*w,f.y=e[C].y,f.z=e[C].x*A,a.push(f.x,f.y,f.z),v.x=_/t,v.y=C/(e.length-1),o.push(v.x,v.y);let z=h[3*C+0]*w,V=h[3*C+1],F=h[3*C+0]*A;l.push(z,V,F)}}for(let _=0;_<t;_++)for(let S=0;S<e.length-1;S++){let w=S+_*e.length,A=w,C=w+e.length,z=w+e.length+1,V=w+1;s.push(A,C,V),s.push(z,V,C)}this.setIndex(s),this.setAttribute("position",new st(a,3)),this.setAttribute("uv",new st(o,2)),this.setAttribute("normal",new st(l,3))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.points,e.segments,e.phiStart,e.phiLength)}},Wc=class r extends es{constructor(e=1,t=0){super([1,0,0,-1,0,0,0,1,0,0,-1,0,0,0,1,0,0,-1],[0,2,4,0,4,3,0,3,5,0,5,2,1,2,5,1,5,3,1,3,4,1,4,2],e,t),this.type="OctahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},oi=class r extends zt{constructor(e=1,t=1,n=1,i=1){super(),this.type="PlaneGeometry",this.parameters={width:e,height:t,widthSegments:n,heightSegments:i};let s=e/2,a=t/2,o=Math.floor(n),h=Math.floor(i),l=o+1,d=h+1,f=e/o,v=t/h,g=[],M=[],x=[],u=[];for(let m=0;m<d;m++){let _=m*v-a;for(let S=0;S<l;S++){let w=S*f-s;M.push(w,-_,0),x.push(0,0,1),u.push(S/o),u.push(1-m/h)}}for(let m=0;m<h;m++)for(let _=0;_<o;_++){let S=_+l*m,w=_+l*(m+1),A=_+1+l*(m+1),C=_+1+l*m;g.push(S,w,C),g.push(w,A,C)}this.setIndex(g),this.setAttribute("position",new st(M,3)),this.setAttribute("normal",new st(x,3)),this.setAttribute("uv",new st(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.widthSegments,e.heightSegments)}},jc=class r extends zt{constructor(e=.5,t=1,n=32,i=1,s=0,a=2*Math.PI){super(),this.type="RingGeometry",this.parameters={innerRadius:e,outerRadius:t,thetaSegments:n,phiSegments:i,thetaStart:s,thetaLength:a},n=Math.max(3,n);let o=[],h=[],l=[],d=[],f=e,v=(t-e)/(i=Math.max(1,i)),g=new P,M=new Ne;for(let x=0;x<=i;x++){for(let u=0;u<=n;u++){let m=s+u/n*a;g.x=f*Math.cos(m),g.y=f*Math.sin(m),h.push(g.x,g.y,g.z),l.push(0,0,1),M.x=(g.x/t+1)/2,M.y=(g.y/t+1)/2,d.push(M.x,M.y)}f+=v}for(let x=0;x<i;x++){let u=x*(n+1);for(let m=0;m<n;m++){let _=m+u,S=_,w=_+n+1,A=_+n+2,C=_+1;o.push(S,w,C),o.push(w,A,C)}}this.setIndex(o),this.setAttribute("position",new st(h,3)),this.setAttribute("normal",new st(l,3)),this.setAttribute("uv",new st(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.innerRadius,e.outerRadius,e.thetaSegments,e.phiSegments,e.thetaStart,e.thetaLength)}},Xc=class r extends zt{constructor(e=new qo([new Ne(0,.5),new Ne(-.5,-.5),new Ne(.5,-.5)]),t=12){super(),this.type="ShapeGeometry",this.parameters={shapes:e,curveSegments:t};let n=[],i=[],s=[],a=[],o=0,h=0;if(Array.isArray(e)===!1)l(e);else for(let d=0;d<e.length;d++)l(e[d]),this.addGroup(o,h,d),o+=h,h=0;function l(d){let f=i.length/3,v=d.extractPoints(t),g=v.shape,M=v.holes;nr.isClockWise(g)===!1&&(g=g.reverse());for(let u=0,m=M.length;u<m;u++){let _=M[u];nr.isClockWise(_)===!0&&(M[u]=_.reverse())}let x=nr.triangulateShape(g,M);for(let u=0,m=M.length;u<m;u++){let _=M[u];g=g.concat(_)}for(let u=0,m=g.length;u<m;u++){let _=g[u];i.push(_.x,_.y,0),s.push(0,0,1),a.push(_.x,_.y)}for(let u=0,m=x.length;u<m;u++){let _=x[u],S=_[0]+f,w=_[1]+f,A=_[2]+f;n.push(S,w,A),h+=3}}this.setIndex(n),this.setAttribute("position",new st(i,3)),this.setAttribute("normal",new st(s,3)),this.setAttribute("uv",new st(a,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return(function(t,n){if(n.shapes=[],Array.isArray(t))for(let i=0,s=t.length;i<s;i++){let a=t[i];n.shapes.push(a.uuid)}else n.shapes.push(t.uuid);return n})(this.parameters.shapes,e)}static fromJSON(e,t){let n=[];for(let i=0,s=e.shapes.length;i<s;i++){let a=t[e.shapes[i]];n.push(a)}return new r(n,e.curveSegments)}},qc=class r extends zt{constructor(e=1,t=32,n=16,i=0,s=2*Math.PI,a=0,o=Math.PI){super(),this.type="SphereGeometry",this.parameters={radius:e,widthSegments:t,heightSegments:n,phiStart:i,phiLength:s,thetaStart:a,thetaLength:o},t=Math.max(3,Math.floor(t)),n=Math.max(2,Math.floor(n));let h=Math.min(a+o,Math.PI),l=0,d=[],f=new P,v=new P,g=[],M=[],x=[],u=[];for(let m=0;m<=n;m++){let _=[],S=m/n,w=0;m===0&&a===0?w=.5/t:m===n&&h===Math.PI&&(w=-.5/t);for(let A=0;A<=t;A++){let C=A/t;f.x=-e*Math.cos(i+C*s)*Math.sin(a+S*o),f.y=e*Math.cos(a+S*o),f.z=e*Math.sin(i+C*s)*Math.sin(a+S*o),M.push(f.x,f.y,f.z),v.copy(f).normalize(),x.push(v.x,v.y,v.z),u.push(C+w,1-S),_.push(l++)}d.push(_)}for(let m=0;m<n;m++)for(let _=0;_<t;_++){let S=d[m][_+1],w=d[m][_],A=d[m+1][_],C=d[m+1][_+1];(m!==0||a>0)&&g.push(S,w,C),(m!==n-1||h<Math.PI)&&g.push(w,A,C)}this.setIndex(g),this.setAttribute("position",new st(M,3)),this.setAttribute("normal",new st(x,3)),this.setAttribute("uv",new st(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.widthSegments,e.heightSegments,e.phiStart,e.phiLength,e.thetaStart,e.thetaLength)}},Yc=class r extends es{constructor(e=1,t=0){super([1,1,1,-1,-1,1,-1,1,-1,1,-1,-1],[2,1,0,0,3,2,1,3,0,2,3,1],e,t),this.type="TetrahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Zc=class r extends zt{constructor(e=1,t=.4,n=12,i=48,s=2*Math.PI,a=0,o=2*Math.PI){super(),this.type="TorusGeometry",this.parameters={radius:e,tube:t,radialSegments:n,tubularSegments:i,arc:s,thetaStart:a,thetaLength:o},n=Math.floor(n),i=Math.floor(i);let h=[],l=[],d=[],f=[],v=new P,g=new P,M=new P;for(let x=0;x<=n;x++){let u=a+x/n*o;for(let m=0;m<=i;m++){let _=m/i*s;g.x=(e+t*Math.cos(u))*Math.cos(_),g.y=(e+t*Math.cos(u))*Math.sin(_),g.z=t*Math.sin(u),l.push(g.x,g.y,g.z),v.x=e*Math.cos(_),v.y=e*Math.sin(_),M.subVectors(g,v).normalize(),d.push(M.x,M.y,M.z),f.push(m/i),f.push(x/n)}}for(let x=1;x<=n;x++)for(let u=1;u<=i;u++){let m=(i+1)*x+u-1,_=(i+1)*(x-1)+u-1,S=(i+1)*(x-1)+u,w=(i+1)*x+u;h.push(m,_,w),h.push(_,S,w)}this.setIndex(h),this.setAttribute("position",new st(l,3)),this.setAttribute("normal",new st(d,3)),this.setAttribute("uv",new st(f,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.radialSegments,e.tubularSegments,e.arc)}},Jc=class r extends zt{constructor(e=1,t=.4,n=64,i=8,s=2,a=3){super(),this.type="TorusKnotGeometry",this.parameters={radius:e,tube:t,tubularSegments:n,radialSegments:i,p:s,q:a},n=Math.floor(n),i=Math.floor(i);let o=[],h=[],l=[],d=[],f=new P,v=new P,g=new P,M=new P,x=new P,u=new P,m=new P;for(let S=0;S<=n;++S){let w=S/n*s*Math.PI*2;_(w,s,a,e,g),_(w+.01,s,a,e,M),u.subVectors(M,g),m.addVectors(M,g),x.crossVectors(u,m),m.crossVectors(x,u),x.normalize(),m.normalize();for(let A=0;A<=i;++A){let C=A/i*Math.PI*2,z=-t*Math.cos(C),V=t*Math.sin(C);f.x=g.x+(z*m.x+V*x.x),f.y=g.y+(z*m.y+V*x.y),f.z=g.z+(z*m.z+V*x.z),h.push(f.x,f.y,f.z),v.subVectors(f,g).normalize(),l.push(v.x,v.y,v.z),d.push(S/n),d.push(A/i)}}for(let S=1;S<=n;S++)for(let w=1;w<=i;w++){let A=(i+1)*(S-1)+(w-1),C=(i+1)*S+(w-1),z=(i+1)*S+w,V=(i+1)*(S-1)+w;o.push(A,C,V),o.push(C,z,V)}function _(S,w,A,C,z){let V=Math.cos(S),F=Math.sin(S),J=A/w*S,ae=Math.cos(J);z.x=C*(2+ae)*.5*V,z.y=C*(2+ae)*F*.5,z.z=C*Math.sin(J)*.5}this.setIndex(o),this.setAttribute("position",new st(h,3)),this.setAttribute("normal",new st(l,3)),this.setAttribute("uv",new st(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.tubularSegments,e.radialSegments,e.p,e.q)}},Kc=class r extends zt{constructor(e=new Es(new P(-1,-1,0),new P(-1,1,0),new P(1,1,0)),t=64,n=1,i=8,s=!1){super(),this.type="TubeGeometry",this.parameters={path:e,tubularSegments:t,radius:n,radialSegments:i,closed:s};let a=e.computeFrenetFrames(t,s);this.tangents=a.tangents,this.normals=a.normals,this.binormals=a.binormals;let o=new P,h=new P,l=new Ne,d=new P,f=[],v=[],g=[],M=[];function x(u){d=e.getPointAt(u/t,d);let m=a.normals[u],_=a.binormals[u];for(let S=0;S<=i;S++){let w=S/i*Math.PI*2,A=Math.sin(w),C=-Math.cos(w);h.x=C*m.x+A*_.x,h.y=C*m.y+A*_.y,h.z=C*m.z+A*_.z,h.normalize(),v.push(h.x,h.y,h.z),o.x=d.x+n*h.x,o.y=d.y+n*h.y,o.z=d.z+n*h.z,f.push(o.x,o.y,o.z)}}(function(){for(let u=0;u<t;u++)x(u);x(s===!1?t:0),(function(){for(let u=0;u<=t;u++)for(let m=0;m<=i;m++)l.x=u/t,l.y=m/i,g.push(l.x,l.y)})(),(function(){for(let u=1;u<=t;u++)for(let m=1;m<=i;m++){let _=(i+1)*(u-1)+(m-1),S=(i+1)*u+(m-1),w=(i+1)*u+m,A=(i+1)*(u-1)+m;M.push(_,S,A),M.push(S,w,A)}})()})(),this.setIndex(M),this.setAttribute("position",new st(f,3)),this.setAttribute("normal",new st(v,3)),this.setAttribute("uv",new st(g,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return e.path=this.parameters.path.toJSON(),e}static fromJSON(e){return new r(new zc[e.path.type]().fromJSON(e.path),e.tubularSegments,e.radius,e.radialSegments,e.closed)}},$c=class extends zt{constructor(e=null){if(super(),this.type="WireframeGeometry",this.parameters={geometry:e},e!==null){let t=[],n=new Set,i=new P,s=new P;if(e.index!==null){let a=e.attributes.position,o=e.index,h=e.groups;h.length===0&&(h=[{start:0,count:o.count,materialIndex:0}]);for(let l=0,d=h.length;l<d;++l){let f=h[l],v=f.start;for(let g=v,M=v+f.count;g<M;g+=3)for(let x=0;x<3;x++){let u=o.getX(g+x),m=o.getX(g+(x+1)%3);i.fromBufferAttribute(a,u),s.fromBufferAttribute(a,m),tm(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}}else{let a=e.attributes.position;for(let o=0,h=a.count/3;o<h;o++)for(let l=0;l<3;l++){let d=3*o+l,f=3*o+(l+1)%3;i.fromBufferAttribute(a,d),s.fromBufferAttribute(a,f),tm(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}this.setAttribute("position",new st(t,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}};function tm(r,e,t){let n=`${r.x},${r.y},${r.z}-${e.x},${e.y},${e.z}`,i=`${e.x},${e.y},${e.z}-${r.x},${r.y},${r.z}`;return t.has(n)!==!0&&t.has(i)!==!0&&(t.add(n),t.add(i),!0)}var B_=Object.freeze({__proto__:null,BoxGeometry:Vn,CapsuleGeometry:Ic,CircleGeometry:Lc,ConeGeometry:Dc,CylinderGeometry:Ho,DodecahedronGeometry:Uc,EdgesGeometry:Nc,ExtrudeGeometry:Hc,IcosahedronGeometry:Gc,LatheGeometry:Vc,OctahedronGeometry:Wc,PlaneGeometry:oi,PolyhedronGeometry:es,RingGeometry:jc,ShapeGeometry:Xc,SphereGeometry:qc,TetrahedronGeometry:Yc,TorusGeometry:Zc,TorusKnotGeometry:Jc,TubeGeometry:Kc,WireframeGeometry:$c});function Ns(r){let e={};for(let t in r){e[t]={};for(let n in r[t]){let i=r[t][n];i&&(i.isColor||i.isMatrix3||i.isMatrix4||i.isVector2||i.isVector3||i.isVector4||i.isTexture||i.isQuaternion)?i.isRenderTargetTexture?(_t("UniformsUtils: Textures of render targets cannot be cloned via cloneUniforms() or mergeUniforms()."),e[t][n]=null):e[t][n]=i.clone():Array.isArray(i)?e[t][n]=i.slice():e[t][n]=i}}return e}function Qn(r){let e={};for(let t=0;t<r.length;t++){let n=Ns(r[t]);for(let i in n)e[i]=n[i]}return e}function mp(r){let e=r.getRenderTarget();return e===null?r.outputColorSpace:e.isXRRenderTarget===!0?e.texture.colorSpace:Xt.workingColorSpace}var e0={clone:Ns,merge:Qn},li=class extends Wi{constructor(e){super(),this.isShaderMaterial=!0,this.type="ShaderMaterial",this.defines={},this.uniforms={},this.uniformsGroups=[],this.vertexShader=`void main() {
	gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
}`,this.fragmentShader=`void main() {
	gl_FragColor = vec4( 1.0, 0.0, 0.0, 1.0 );
}`,this.linewidth=1,this.wireframe=!1,this.wireframeLinewidth=1,this.fog=!1,this.lights=!1,this.clipping=!1,this.forceSinglePass=!0,this.extensions={clipCullDistance:!1,multiDraw:!1},this.defaultAttributeValues={color:[1,1,1],uv:[0,0],uv1:[0,0]},this.index0AttributeName=void 0,this.uniformsNeedUpdate=!1,this.glslVersion=null,e!==void 0&&this.setValues(e)}copy(e){return super.copy(e),this.fragmentShader=e.fragmentShader,this.vertexShader=e.vertexShader,this.uniforms=Ns(e.uniforms),this.uniformsGroups=(function(t){let n=[];for(let i=0;i<t.length;i++)n.push(t[i].clone());return n})(e.uniformsGroups),this.defines=Object.assign({},e.defines),this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.fog=e.fog,this.lights=e.lights,this.clipping=e.clipping,this.extensions=Object.assign({},e.extensions),this.glslVersion=e.glslVersion,this.defaultAttributeValues=Object.assign({},e.defaultAttributeValues),this.index0AttributeName=e.index0AttributeName,this.uniformsNeedUpdate=e.uniformsNeedUpdate,this}toJSON(e){let t=super.toJSON(e);t.glslVersion=this.glslVersion,t.uniforms={};for(let i in this.uniforms){let s=this.uniforms[i].value;s&&s.isTexture?t.uniforms[i]={type:"t",value:s.toJSON(e).uuid}:s&&s.isColor?t.uniforms[i]={type:"c",value:s.getHex()}:s&&s.isVector2?t.uniforms[i]={type:"v2",value:s.toArray()}:s&&s.isVector3?t.uniforms[i]={type:"v3",value:s.toArray()}:s&&s.isVector4?t.uniforms[i]={type:"v4",value:s.toArray()}:s&&s.isMatrix3?t.uniforms[i]={type:"m3",value:s.toArray()}:s&&s.isMatrix4?t.uniforms[i]={type:"m4",value:s.toArray()}:t.uniforms[i]={value:s}}Object.keys(this.defines).length>0&&(t.defines=this.defines),t.vertexShader=this.vertexShader,t.fragmentShader=this.fragmentShader,t.lights=this.lights,t.clipping=this.clipping;let n={};for(let i in this.extensions)this.extensions[i]===!0&&(n[i]=!0);return Object.keys(n).length>0&&(t.extensions=n),t}},Qc=class extends li{constructor(e){super(e),this.isRawShaderMaterial=!0,this.type="RawShaderMaterial"}},Wn=class extends Wi{constructor(e){super(),this.isMeshStandardMaterial=!0,this.type="MeshStandardMaterial",this.defines={STANDARD:""},this.color=new Ze(16777215),this.roughness=1,this.metalness=0,this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new Ze(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Ne(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.roughnessMap=null,this.metalnessMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new $n,this.envMapIntensity=1,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.defines={STANDARD:""},this.color.copy(e.color),this.roughness=e.roughness,this.metalness=e.metalness,this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.roughnessMap=e.roughnessMap,this.metalnessMap=e.metalnessMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.envMapIntensity=e.envMapIntensity,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}};var Ko=class extends Wi{constructor(e){super(),this.isMeshLambertMaterial=!0,this.type="MeshLambertMaterial",this.color=new Ze(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new Ze(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Ne(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new $n,this.combine=0,this.reflectivity=1,this.envMapIntensity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.envMapIntensity=e.envMapIntensity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}},eh=class extends Wi{constructor(e){super(),this.isMeshDepthMaterial=!0,this.type="MeshDepthMaterial",this.depthPacking=3200,this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.wireframe=!1,this.wireframeLinewidth=1,this.setValues(e)}copy(e){return super.copy(e),this.depthPacking=e.depthPacking,this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this}},th=class extends Wi{constructor(e){super(),this.isMeshDistanceMaterial=!0,this.type="MeshDistanceMaterial",this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.setValues(e)}copy(e){return super.copy(e),this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this}};function vc(r,e){return r&&r.constructor!==e?typeof e.BYTES_PER_ELEMENT=="number"?new e(r):Array.prototype.slice.call(r):r}var ts=class{constructor(e,t,n,i){this.parameterPositions=e,this._cachedIndex=0,this.resultBuffer=i!==void 0?i:new t.constructor(n),this.sampleValues=t,this.valueSize=n,this.settings=null,this.DefaultSettings_={}}evaluate(e){let t=this.parameterPositions,n=this._cachedIndex,i=t[n],s=t[n-1];n:{e:{let a;t:{i:if(!(e<i)){for(let o=n+2;;){if(i===void 0){if(e<s)break i;return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}if(n===o)break;if(s=i,i=t[++n],e<i)break e}a=t.length;break t}if(!(e>=s)){let o=t[1];e<o&&(n=2,s=o);for(let h=n-2;;){if(s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(n===h)break;if(i=s,s=t[--n-1],e>=s)break e}a=n,n=0;break t}break n}for(;n<a;){let o=n+a>>>1;e<t[o]?a=o:n=o+1}if(i=t[n],s=t[n-1],s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(i===void 0)return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}this._cachedIndex=n,this.intervalChanged_(n,s,i)}return this.interpolate_(n,s,e,i)}getSettings_(){return this.settings||this.DefaultSettings_}copySampleValue_(e){let t=this.resultBuffer,n=this.sampleValues,i=this.valueSize,s=e*i;for(let a=0;a!==i;++a)t[a]=n[s+a];return t}interpolate_(){throw new Error("call to abstract method")}intervalChanged_(){}},nh=class extends ts{constructor(e,t,n,i){super(e,t,n,i),this._weightPrev=-0,this._offsetPrev=-0,this._weightNext=-0,this._offsetNext=-0,this.DefaultSettings_={endingStart:$u,endingEnd:$u}}intervalChanged_(e,t,n){let i=this.parameterPositions,s=e-2,a=e+1,o=i[s],h=i[a];if(o===void 0)switch(this.getSettings_().endingStart){case Qu:s=e,o=2*t-n;break;case ed:s=i.length-2,o=t+i[s]-i[s+1];break;default:s=e,o=n}if(h===void 0)switch(this.getSettings_().endingEnd){case Qu:a=e,h=2*n-t;break;case ed:a=1,h=n+i[1]-i[0];break;default:a=e-1,h=t}let l=.5*(n-t),d=this.valueSize;this._weightPrev=l/(t-o),this._weightNext=l/(h-n),this._offsetPrev=s*d,this._offsetNext=a*d}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=this._offsetPrev,f=this._offsetNext,v=this._weightPrev,g=this._weightNext,M=(n-t)/(i-t),x=M*M,u=x*M,m=-v*u+2*v*x-v*M,_=(1+v)*u+(-1.5-2*v)*x+(-.5+v)*M+1,S=(-1-g)*u+(1.5+g)*x+.5*M,w=g*u-g*x;for(let A=0;A!==o;++A)s[A]=m*a[d+A]+_*a[l+A]+S*a[h+A]+w*a[f+A];return s}},ih=class extends ts{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=(n-t)/(i-t),f=1-d;for(let v=0;v!==o;++v)s[v]=a[l+v]*f+a[h+v]*d;return s}},rh=class extends ts{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e){return this.copySampleValue_(e-1)}},sh=class extends ts{interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=this.settings||this.DefaultSettings_,f=d.inTangents,v=d.outTangents;if(!f||!v){let x=(n-t)/(i-t),u=1-x;for(let m=0;m!==o;++m)s[m]=a[l+m]*u+a[h+m]*x;return s}let g=2*o,M=e-1;for(let x=0;x!==o;++x){let u=a[l+x],m=a[h+x],_=M*g+2*x,S=v[_],w=v[_+1],A=e*g+2*x,C=f[A],z=f[A+1],V,F,J,ae,ie,Q=(n-t)/(i-t);for(let re=0;re<8;re++){V=Q*Q,F=V*Q,J=1-Q,ae=J*J,ie=ae*J;let ce=ie*t+3*ae*Q*S+3*J*V*C+F*i-n;if(Math.abs(ce)<1e-10)break;let ue=3*ae*(S-t)+6*J*Q*(C-S)+3*V*(i-C);if(Math.abs(ue)<1e-10)break;Q-=ce/ue,Q=Math.max(0,Math.min(1,Q))}s[x]=ie*u+3*ae*Q*w+3*J*V*z+F*m}return s}},Mi=class{constructor(e,t,n,i){if(e===void 0)throw new Error("THREE.KeyframeTrack: track name is undefined");if(t===void 0||t.length===0)throw new Error("THREE.KeyframeTrack: no keyframes in track named "+e);this.name=e,this.times=vc(t,this.TimeBufferType),this.values=vc(n,this.ValueBufferType),this.setInterpolation(i||this.DefaultInterpolation)}static toJSON(e){let t=e.constructor,n;if(t.toJSON!==this.toJSON)n=t.toJSON(e);else{n={name:e.name,times:vc(e.times,Array),values:vc(e.values,Array)};let i=e.getInterpolation();i!==e.DefaultInterpolation&&(n.interpolation=i)}return n.type=e.ValueTypeName,n}InterpolantFactoryMethodDiscrete(e){return new rh(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodLinear(e){return new ih(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodSmooth(e){return new nh(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodBezier(e){let t=new sh(this.times,this.values,this.getValueSize(),e);return this.settings&&(t.settings=this.settings),t}setInterpolation(e){let t;switch(e){case Ro:t=this.InterpolantFactoryMethodDiscrete;break;case Sc:t=this.InterpolantFactoryMethodLinear;break;case yc:t=this.InterpolantFactoryMethodSmooth;break;case Ku:t=this.InterpolantFactoryMethodBezier}if(t===void 0){let n="unsupported interpolation for "+this.ValueTypeName+" keyframe track named "+this.name;if(this.createInterpolant===void 0){if(e===this.DefaultInterpolation)throw new Error(n);this.setInterpolation(this.DefaultInterpolation)}return _t("KeyframeTrack:",n),this}return this.createInterpolant=t,this}getInterpolation(){switch(this.createInterpolant){case this.InterpolantFactoryMethodDiscrete:return Ro;case this.InterpolantFactoryMethodLinear:return Sc;case this.InterpolantFactoryMethodSmooth:return yc;case this.InterpolantFactoryMethodBezier:return Ku}}getValueSize(){return this.values.length/this.times.length}shift(e){if(e!==0){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]+=e}return this}scale(e){if(e!==1){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]*=e}return this}trim(e,t){let n=this.times,i=n.length,s=0,a=i-1;for(;s!==i&&n[s]<e;)++s;for(;a!==-1&&n[a]>t;)--a;if(++a,s!==0||a!==i){s>=a&&(a=Math.max(a,1),s=a-1);let o=this.getValueSize();this.times=n.slice(s,a),this.values=this.values.slice(s*o,a*o)}return this}validate(){let e=!0,t=this.getValueSize();t-Math.floor(t)!==0&&(bt("KeyframeTrack: Invalid value size in track.",this),e=!1);let n=this.times,i=this.values,s=n.length;s===0&&(bt("KeyframeTrack: Track is empty.",this),e=!1);let a=null;for(let o=0;o!==s;o++){let h=n[o];if(typeof h=="number"&&isNaN(h)){bt("KeyframeTrack: Time is not a valid number.",this,o,h),e=!1;break}if(a!==null&&a>h){bt("KeyframeTrack: Out of order keys.",this,o,h,a),e=!1;break}a=h}if(i!==void 0&&_g(i))for(let o=0,h=i.length;o!==h;++o){let l=i[o];if(isNaN(l)){bt("KeyframeTrack: Value is not a valid number.",this,o,l),e=!1;break}}return e}optimize(){let e=this.times.slice(),t=this.values.slice(),n=this.getValueSize(),i=this.getInterpolation()===yc,s=e.length-1,a=1;for(let o=1;o<s;++o){let h=!1,l=e[o];if(l!==e[o+1]&&(o!==1||l!==e[0]))if(i)h=!0;else{let d=o*n,f=d-n,v=d+n;for(let g=0;g!==n;++g){let M=t[d+g];if(M!==t[f+g]||M!==t[v+g]){h=!0;break}}}if(h){if(o!==a){e[a]=e[o];let d=o*n,f=a*n;for(let v=0;v!==n;++v)t[f+v]=t[d+v]}++a}}if(s>0){e[a]=e[s];for(let o=s*n,h=a*n,l=0;l!==n;++l)t[h+l]=t[o+l];++a}return a!==e.length?(this.times=e.slice(0,a),this.values=t.slice(0,a*n)):(this.times=e,this.values=t),this}clone(){let e=this.times.slice(),t=this.values.slice(),n=new this.constructor(this.name,e,t);return n.createInterpolant=this.createInterpolant,n}};Mi.prototype.ValueTypeName="",Mi.prototype.TimeBufferType=Float32Array,Mi.prototype.ValueBufferType=Float32Array,Mi.prototype.DefaultInterpolation=Sc;var Yr=class extends Mi{constructor(e,t,n){super(e,t,n)}};Yr.prototype.ValueTypeName="bool",Yr.prototype.ValueBufferType=Array,Yr.prototype.DefaultInterpolation=Ro,Yr.prototype.InterpolantFactoryMethodLinear=void 0,Yr.prototype.InterpolantFactoryMethodSmooth=void 0;var ah=class extends Mi{constructor(e,t,n,i){super(e,t,n,i)}};ah.prototype.ValueTypeName="color";var oh=class extends Mi{constructor(e,t,n,i){super(e,t,n,i)}};oh.prototype.ValueTypeName="number";var lh=class extends ts{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=(n-t)/(i-t),l=e*o;for(let d=l+o;l!==d;l+=4)_n.slerpFlat(s,0,a,l-o,a,l,h);return s}},$o=class extends Mi{constructor(e,t,n,i){super(e,t,n,i)}InterpolantFactoryMethodLinear(e){return new lh(this.times,this.values,this.getValueSize(),e)}};$o.prototype.ValueTypeName="quaternion",$o.prototype.InterpolantFactoryMethodSmooth=void 0;var Zr=class extends Mi{constructor(e,t,n){super(e,t,n)}};Zr.prototype.ValueTypeName="string",Zr.prototype.ValueBufferType=Array,Zr.prototype.DefaultInterpolation=Ro,Zr.prototype.InterpolantFactoryMethodLinear=void 0,Zr.prototype.InterpolantFactoryMethodSmooth=void 0;var ch=class extends Mi{constructor(e,t,n,i){super(e,t,n,i)}};ch.prototype.ValueTypeName="vector";var Mc={enabled:!1,files:{},add:function(r,e){this.enabled!==!1&&(nm(r)||(this.files[r]=e))},get:function(r){if(this.enabled!==!1&&!nm(r))return this.files[r]},remove:function(r){delete this.files[r]},clear:function(){this.files={}}};function nm(r){try{let e=r.slice(r.indexOf(":")+1);return new URL(e).protocol==="blob:"}catch{return!1}}var hh=class{constructor(e,t,n){let i=this,s,a=!1,o=0,h=0,l=[];this.onStart=void 0,this.onLoad=e,this.onProgress=t,this.onError=n,this._abortController=null,this.itemStart=function(d){h++,a===!1&&i.onStart!==void 0&&i.onStart(d,o,h),a=!0},this.itemEnd=function(d){o++,i.onProgress!==void 0&&i.onProgress(d,o,h),o===h&&(a=!1,i.onLoad!==void 0&&i.onLoad())},this.itemError=function(d){i.onError!==void 0&&i.onError(d)},this.resolveURL=function(d){return s?s(d):d},this.setURLModifier=function(d){return s=d,this},this.addHandler=function(d,f){return l.push(d,f),this},this.removeHandler=function(d){let f=l.indexOf(d);return f!==-1&&l.splice(f,2),this},this.getHandler=function(d){for(let f=0,v=l.length;f<v;f+=2){let g=l[f],M=l[f+1];if(g.global&&(g.lastIndex=0),g.test(d))return M}return null},this.abort=function(){return this.abortController.abort(),this._abortController=null,this}}get abortController(){return this._abortController||(this._abortController=new AbortController),this._abortController}},t0=new hh,Ra=class{constructor(e){this.manager=e!==void 0?e:t0,this.crossOrigin="anonymous",this.withCredentials=!1,this.path="",this.resourcePath="",this.requestHeader={},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}load(){}loadAsync(e,t){let n=this;return new Promise(function(i,s){n.load(e,i,t,s)})}parse(){}setCrossOrigin(e){return this.crossOrigin=e,this}setWithCredentials(e){return this.withCredentials=e,this}setPath(e){return this.path=e,this}setResourcePath(e){return this.resourcePath=e,this}setRequestHeader(e){return this.requestHeader=e,this}abort(){return this}};Ra.DEFAULT_MATERIAL_NAME="__DEFAULT";var fa=new WeakMap,uh=class extends Ra{constructor(e){super(e)}load(e,t,n,i){this.path!==void 0&&(e=this.path+e),e=this.manager.resolveURL(e);let s=this,a=Mc.get(`image:${e}`);if(a!==void 0){if(a.complete===!0)s.manager.itemStart(e),setTimeout(function(){t&&t(a),s.manager.itemEnd(e)},0);else{let f=fa.get(a);f===void 0&&(f=[],fa.set(a,f)),f.push({onLoad:t,onError:i})}return a}let o=Ma("img");function h(){d(),t&&t(this);let f=fa.get(this)||[];for(let v=0;v<f.length;v++){let g=f[v];g.onLoad&&g.onLoad(this)}fa.delete(this),s.manager.itemEnd(e)}function l(f){d(),i&&i(f),Mc.remove(`image:${e}`);let v=fa.get(this)||[];for(let g=0;g<v.length;g++){let M=v[g];M.onError&&M.onError(f)}fa.delete(this),s.manager.itemError(e),s.manager.itemEnd(e)}function d(){o.removeEventListener("load",h,!1),o.removeEventListener("error",l,!1)}return o.addEventListener("load",h,!1),o.addEventListener("error",l,!1),e.slice(0,5)!=="data:"&&this.crossOrigin!==void 0&&(o.crossOrigin=this.crossOrigin),Mc.add(`image:${e}`,o),s.manager.itemStart(e),o.src=e,o}};var Qo=class extends Ra{constructor(e){super(e)}load(e,t,n,i){let s=new Kn,a=new uh(this.manager);return a.setCrossOrigin(this.crossOrigin),a.setPath(this.path),a.load(e,function(o){s.image=o,s.needsUpdate=!0,t!==void 0&&t(s)},n,i),s}},ws=class extends En{constructor(e,t=1){super(),this.isLight=!0,this.type="Light",this.color=new Ze(e),this.intensity=t}dispose(){this.dispatchEvent({type:"dispose"})}copy(e,t){return super.copy(e,t),this.color.copy(e.color),this.intensity=e.intensity,this}toJSON(e){let t=super.toJSON(e);return t.object.color=this.color.getHex(),t.object.intensity=this.intensity,t}},el=class extends ws{constructor(e,t,n){super(e,n),this.isHemisphereLight=!0,this.type="HemisphereLight",this.position.copy(En.DEFAULT_UP),this.updateMatrix(),this.groundColor=new Ze(t)}copy(e,t){return super.copy(e,t),this.groundColor.copy(e.groundColor),this}toJSON(e){let t=super.toJSON(e);return t.object.groundColor=this.groundColor.getHex(),t}},Zu=new lt,im=new P,rm=new P,dh=class{constructor(e){this.camera=e,this.intensity=1,this.bias=0,this.biasNode=null,this.normalBias=0,this.radius=1,this.blurSamples=8,this.mapSize=new Ne(512,512),this.mapType=Ei,this.map=null,this.mapPass=null,this.matrix=new lt,this.autoUpdate=!0,this.needsUpdate=!1,this._frustum=new Kr,this._frameExtents=new Ne(1,1),this._viewportCount=1,this._viewports=[new an(0,0,1,1)]}getViewportCount(){return this._viewportCount}getFrustum(){return this._frustum}updateMatrices(e){let t=this.camera,n=this.matrix;im.setFromMatrixPosition(e.matrixWorld),t.position.copy(im),rm.setFromMatrixPosition(e.target.matrixWorld),t.lookAt(rm),t.updateMatrixWorld(),Zu.multiplyMatrices(t.projectionMatrix,t.matrixWorldInverse),this._frustum.setFromProjectionMatrix(Zu,t.coordinateSystem,t.reversedDepth),t.coordinateSystem===ya||t.reversedDepth?n.set(.5,0,0,.5,0,.5,0,.5,0,0,1,0,0,0,0,1):n.set(.5,0,0,.5,0,.5,0,.5,0,0,.5,.5,0,0,0,1),n.multiply(Zu)}getViewport(e){return this._viewports[e]}getFrameExtents(){return this._frameExtents}dispose(){this.map&&this.map.dispose(),this.mapPass&&this.mapPass.dispose()}copy(e){return this.camera=e.camera.clone(),this.intensity=e.intensity,this.bias=e.bias,this.radius=e.radius,this.autoUpdate=e.autoUpdate,this.needsUpdate=e.needsUpdate,this.normalBias=e.normalBias,this.blurSamples=e.blurSamples,this.mapSize.copy(e.mapSize),this.biasNode=e.biasNode,this}clone(){return new this.constructor().copy(this)}toJSON(){let e={};return this.intensity!==1&&(e.intensity=this.intensity),this.bias!==0&&(e.bias=this.bias),this.normalBias!==0&&(e.normalBias=this.normalBias),this.radius!==1&&(e.radius=this.radius),this.mapSize.x===512&&this.mapSize.y===512||(e.mapSize=this.mapSize.toArray()),e.camera=this.camera.toJSON(!1).object,delete e.camera.matrix,e}},_c=new P,xc=new _n,tr=new P,ns=class extends En{constructor(){super(),this.isCamera=!0,this.type="Camera",this.matrixWorldInverse=new lt,this.projectionMatrix=new lt,this.projectionMatrixInverse=new lt,this.coordinateSystem=Ir,this._reversedDepth=!1}get reversedDepth(){return this._reversedDepth}copy(e,t){return super.copy(e,t),this.matrixWorldInverse.copy(e.matrixWorldInverse),this.projectionMatrix.copy(e.projectionMatrix),this.projectionMatrixInverse.copy(e.projectionMatrixInverse),this.coordinateSystem=e.coordinateSystem,this}getWorldDirection(e){return super.getWorldDirection(e).negate()}updateMatrixWorld(e){super.updateMatrixWorld(e),this.matrixWorld.decompose(_c,xc,tr),tr.x===1&&tr.y===1&&tr.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(_c,xc,tr.set(1,1,1)).invert()}updateWorldMatrix(e,t){super.updateWorldMatrix(e,t),this.matrixWorld.decompose(_c,xc,tr),tr.x===1&&tr.y===1&&tr.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(_c,xc,tr.set(1,1,1)).invert()}clone(){return new this.constructor().copy(this)}},qr=new P,sm=new Ne,am=new Ne,Rn=class extends ns{constructor(e=50,t=1,n=.1,i=2e3){super(),this.isPerspectiveCamera=!0,this.type="PerspectiveCamera",this.fov=e,this.zoom=1,this.near=n,this.far=i,this.focus=10,this.aspect=t,this.view=null,this.filmGauge=35,this.filmOffset=0,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.fov=e.fov,this.zoom=e.zoom,this.near=e.near,this.far=e.far,this.focus=e.focus,this.aspect=e.aspect,this.view=e.view===null?null:Object.assign({},e.view),this.filmGauge=e.filmGauge,this.filmOffset=e.filmOffset,this}setFocalLength(e){let t=.5*this.getFilmHeight()/e;this.fov=2*Sa*Math.atan(t),this.updateProjectionMatrix()}getFocalLength(){let e=Math.tan(.5*va*this.fov);return .5*this.getFilmHeight()/e}getEffectiveFOV(){return 2*Sa*Math.atan(Math.tan(.5*va*this.fov)/this.zoom)}getFilmWidth(){return this.filmGauge*Math.min(this.aspect,1)}getFilmHeight(){return this.filmGauge/Math.max(this.aspect,1)}getViewBounds(e,t,n){qr.set(-1,-1,.5).applyMatrix4(this.projectionMatrixInverse),t.set(qr.x,qr.y).multiplyScalar(-e/qr.z),qr.set(1,1,.5).applyMatrix4(this.projectionMatrixInverse),n.set(qr.x,qr.y).multiplyScalar(-e/qr.z)}getViewSize(e,t){return this.getViewBounds(e,sm,am),t.subVectors(am,sm)}setViewOffset(e,t,n,i,s,a){this.aspect=e/t,this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=this.near,t=e*Math.tan(.5*va*this.fov)/this.zoom,n=2*t,i=this.aspect*n,s=-.5*i,a=this.view;if(this.view!==null&&this.view.enabled){let h=a.fullWidth,l=a.fullHeight;s+=a.offsetX*i/h,t-=a.offsetY*n/l,i*=a.width/h,n*=a.height/l}let o=this.filmOffset;o!==0&&(s+=e*o/this.getFilmWidth()),this.projectionMatrix.makePerspective(s,s+i,t,t-n,e,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.fov=this.fov,t.object.zoom=this.zoom,t.object.near=this.near,t.object.far=this.far,t.object.focus=this.focus,t.object.aspect=this.aspect,this.view!==null&&(t.object.view=Object.assign({},this.view)),t.object.filmGauge=this.filmGauge,t.object.filmOffset=this.filmOffset,t}};var ld=class extends dh{constructor(){super(new Rn(90,1,.5,500)),this.isPointLightShadow=!0}},is=class extends ws{constructor(e,t,n=0,i=2){super(e,t),this.isPointLight=!0,this.type="PointLight",this.distance=n,this.decay=i,this.shadow=new ld}get power(){return 4*this.intensity*Math.PI}set power(e){this.intensity=e/(4*Math.PI)}dispose(){super.dispose(),this.shadow.dispose()}copy(e,t){return super.copy(e,t),this.distance=e.distance,this.decay=e.decay,this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.distance=this.distance,t.object.decay=this.decay,t.object.shadow=this.shadow.toJSON(),t}},Pa=class extends ns{constructor(e=-1,t=1,n=1,i=-1,s=.1,a=2e3){super(),this.isOrthographicCamera=!0,this.type="OrthographicCamera",this.zoom=1,this.view=null,this.left=e,this.right=t,this.top=n,this.bottom=i,this.near=s,this.far=a,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.left=e.left,this.right=e.right,this.top=e.top,this.bottom=e.bottom,this.near=e.near,this.far=e.far,this.zoom=e.zoom,this.view=e.view===null?null:Object.assign({},e.view),this}setViewOffset(e,t,n,i,s,a){this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=(this.right-this.left)/(2*this.zoom),t=(this.top-this.bottom)/(2*this.zoom),n=(this.right+this.left)/2,i=(this.top+this.bottom)/2,s=n-e,a=n+e,o=i+t,h=i-t;if(this.view!==null&&this.view.enabled){let l=(this.right-this.left)/this.view.fullWidth/this.zoom,d=(this.top-this.bottom)/this.view.fullHeight/this.zoom;s+=l*this.view.offsetX,a=s+l*this.view.width,o-=d*this.view.offsetY,h=o-d*this.view.height}this.projectionMatrix.makeOrthographic(s,a,o,h,this.near,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.zoom=this.zoom,t.object.left=this.left,t.object.right=this.right,t.object.top=this.top,t.object.bottom=this.bottom,t.object.near=this.near,t.object.far=this.far,this.view!==null&&(t.object.view=Object.assign({},this.view)),t}},cd=class extends dh{constructor(){super(new Pa(-5,5,5,-5,.5,500)),this.isDirectionalLightShadow=!0}},As=class extends ws{constructor(e,t){super(e,t),this.isDirectionalLight=!0,this.type="DirectionalLight",this.position.copy(En.DEFAULT_UP),this.updateMatrix(),this.target=new En,this.shadow=new cd}dispose(){super.dispose(),this.shadow.dispose()}copy(e){return super.copy(e),this.target=e.target.clone(),this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.shadow=this.shadow.toJSON(),t.object.target=this.target.uuid,t}},tl=class extends ws{constructor(e,t){super(e,t),this.isAmbientLight=!0,this.type="AmbientLight"}};var z_=new lt,k_=new lt,H_=new lt;var ma=-90,ph=class extends En{constructor(e,t,n){super(),this.type="CubeCamera",this.renderTarget=n,this.coordinateSystem=null,this.activeMipmapLevel=0;let i=new Rn(ma,1,e,t);i.layers=this.layers,this.add(i);let s=new Rn(ma,1,e,t);s.layers=this.layers,this.add(s);let a=new Rn(ma,1,e,t);a.layers=this.layers,this.add(a);let o=new Rn(ma,1,e,t);o.layers=this.layers,this.add(o);let h=new Rn(ma,1,e,t);h.layers=this.layers,this.add(h);let l=new Rn(ma,1,e,t);l.layers=this.layers,this.add(l)}updateCoordinateSystem(){let e=this.coordinateSystem,t=this.children.concat(),[n,i,s,a,o,h]=t;for(let l of t)this.remove(l);if(e===Ir)n.up.set(0,1,0),n.lookAt(1,0,0),i.up.set(0,1,0),i.lookAt(-1,0,0),s.up.set(0,0,-1),s.lookAt(0,1,0),a.up.set(0,0,1),a.lookAt(0,-1,0),o.up.set(0,1,0),o.lookAt(0,0,1),h.up.set(0,1,0),h.lookAt(0,0,-1);else{if(e!==ya)throw new Error("THREE.CubeCamera.updateCoordinateSystem(): Invalid coordinate system: "+e);n.up.set(0,-1,0),n.lookAt(-1,0,0),i.up.set(0,-1,0),i.lookAt(1,0,0),s.up.set(0,0,1),s.lookAt(0,1,0),a.up.set(0,0,-1),a.lookAt(0,-1,0),o.up.set(0,-1,0),o.lookAt(0,0,1),h.up.set(0,-1,0),h.lookAt(0,0,-1)}for(let l of t)this.add(l),l.updateMatrixWorld()}update(e,t){this.parent===null&&this.updateMatrixWorld();let{renderTarget:n,activeMipmapLevel:i}=this;this.coordinateSystem!==e.coordinateSystem&&(this.coordinateSystem=e.coordinateSystem,this.updateCoordinateSystem());let[s,a,o,h,l,d]=this.children,f=e.getRenderTarget(),v=e.getActiveCubeFace(),g=e.getActiveMipmapLevel(),M=e.xr.enabled;e.xr.enabled=!1;let x=n.texture.generateMipmaps;n.texture.generateMipmaps=!1;let u=!1;u=e.isWebGLRenderer===!0?e.state.buffers.depth.getReversed():e.reversedDepthBuffer,e.setRenderTarget(n,0,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,s),e.setRenderTarget(n,1,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,a),e.setRenderTarget(n,2,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,o),e.setRenderTarget(n,3,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,h),e.setRenderTarget(n,4,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,l),n.texture.generateMipmaps=x,e.setRenderTarget(n,5,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,d),e.setRenderTarget(f,v,g),e.xr.enabled=M,n.texture.needsPMREMUpdate=!0}},fh=class extends Rn{constructor(e=[]){super(),this.isArrayCamera=!0,this.isMultiViewCamera=!1,this.cameras=e}};var G_=new P,V_=new _n,W_=new P,j_=new P,X_=new P;var q_=new P,Y_=new _n,Z_=new P,J_=new P;var gp="\\[\\]\\.:\\/",Zg=new RegExp("["+gp+"]","g"),Ju="[^"+gp+"]",Jg="[^"+gp.replace("\\.","")+"]",Kg=new RegExp("^"+/((?:WC+[\/:])*)/.source.replace("WC",Ju)+/(WCOD+)?/.source.replace("WCOD",Jg)+/(?:\.(WC+)(?:\[(.+)\])?)?/.source.replace("WC",Ju)+/\.(WC+)(?:\[(.+)\])?/.source.replace("WC",Ju)+"$"),$g=["material","materials","bones","map"],dn=class r{constructor(e,t,n){this.path=t,this.parsedPath=n||r.parseTrackName(t),this.node=r.findNode(e,this.parsedPath.nodeName),this.rootNode=e,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}static create(e,t,n){return e&&e.isAnimationObjectGroup?new r.Composite(e,t,n):new r(e,t,n)}static sanitizeNodeName(e){return e.replace(/\s/g,"_").replace(Zg,"")}static parseTrackName(e){let t=Kg.exec(e);if(t===null)throw new Error("PropertyBinding: Cannot parse trackName: "+e);let n={nodeName:t[2],objectName:t[3],objectIndex:t[4],propertyName:t[5],propertyIndex:t[6]},i=n.nodeName&&n.nodeName.lastIndexOf(".");if(i!==void 0&&i!==-1){let s=n.nodeName.substring(i+1);$g.indexOf(s)!==-1&&(n.nodeName=n.nodeName.substring(0,i),n.objectName=s)}if(n.propertyName===null||n.propertyName.length===0)throw new Error("PropertyBinding: can not parse propertyName from trackName: "+e);return n}static findNode(e,t){if(t===void 0||t===""||t==="."||t===-1||t===e.name||t===e.uuid)return e;if(e.skeleton){let n=e.skeleton.getBoneByName(t);if(n!==void 0)return n}if(e.children){let n=function(s){for(let a=0;a<s.length;a++){let o=s[a];if(o.name===t||o.uuid===t)return o;let h=n(o.children);if(h)return h}return null},i=n(e.children);if(i)return i}return null}_getValue_unavailable(){}_setValue_unavailable(){}_getValue_direct(e,t){e[t]=this.targetObject[this.propertyName]}_getValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)e[t++]=n[i]}_getValue_arrayElement(e,t){e[t]=this.resolvedProperty[this.propertyIndex]}_getValue_toArray(e,t){this.resolvedProperty.toArray(e,t)}_setValue_direct(e,t){this.targetObject[this.propertyName]=e[t]}_setValue_direct_setNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.needsUpdate=!0}_setValue_direct_setMatrixWorldNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++]}_setValue_array_setNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.needsUpdate=!0}_setValue_array_setMatrixWorldNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_arrayElement(e,t){this.resolvedProperty[this.propertyIndex]=e[t]}_setValue_arrayElement_setNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.needsUpdate=!0}_setValue_arrayElement_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_fromArray(e,t){this.resolvedProperty.fromArray(e,t)}_setValue_fromArray_setNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.needsUpdate=!0}_setValue_fromArray_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.matrixWorldNeedsUpdate=!0}_getValue_unbound(e,t){this.bind(),this.getValue(e,t)}_setValue_unbound(e,t){this.bind(),this.setValue(e,t)}bind(){let e=this.node,t=this.parsedPath,n=t.objectName,i=t.propertyName,s=t.propertyIndex;if(e||(e=r.findNode(this.rootNode,t.nodeName),this.node=e),this.getValue=this._getValue_unavailable,this.setValue=this._setValue_unavailable,!e)return void _t("PropertyBinding: No target node found for track: "+this.path+".");if(n){let l=t.objectIndex;switch(n){case"materials":if(!e.material)return void bt("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.materials)return void bt("PropertyBinding: Can not bind to material.materials as node.material does not have a materials array.",this);e=e.material.materials;break;case"bones":if(!e.skeleton)return void bt("PropertyBinding: Can not bind to bones as node does not have a skeleton.",this);e=e.skeleton.bones;for(let d=0;d<e.length;d++)if(e[d].name===l){l=d;break}break;case"map":if("map"in e){e=e.map;break}if(!e.material)return void bt("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.map)return void bt("PropertyBinding: Can not bind to material.map as node.material does not have a map.",this);e=e.material.map;break;default:if(e[n]===void 0)return void bt("PropertyBinding: Can not bind to objectName of node undefined.",this);e=e[n]}if(l!==void 0){if(e[l]===void 0)return void bt("PropertyBinding: Trying to bind to objectIndex of objectName, but is undefined.",this,e);e=e[l]}}let a=e[i];if(a===void 0)return void bt("PropertyBinding: Trying to update property for track: "+t.nodeName+"."+i+" but it wasn't found.",e);let o=this.Versioning.None;this.targetObject=e,e.isMaterial===!0?o=this.Versioning.NeedsUpdate:e.isObject3D===!0&&(o=this.Versioning.MatrixWorldNeedsUpdate);let h=this.BindingType.Direct;if(s!==void 0){if(i==="morphTargetInfluences"){if(!e.geometry)return void bt("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.",this);if(!e.geometry.morphAttributes)return void bt("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.morphAttributes.",this);e.morphTargetDictionary[s]!==void 0&&(s=e.morphTargetDictionary[s])}h=this.BindingType.ArrayElement,this.resolvedProperty=a,this.propertyIndex=s}else a.fromArray!==void 0&&a.toArray!==void 0?(h=this.BindingType.HasFromToArray,this.resolvedProperty=a):Array.isArray(a)?(h=this.BindingType.EntireArray,this.resolvedProperty=a):this.propertyName=i;this.getValue=this.GetterByBindingType[h],this.setValue=this.SetterByBindingTypeAndVersioning[h][o]}unbind(){this.node=null,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}};dn.Composite=class{constructor(r,e,t){let n=t||dn.parseTrackName(e);this._targetGroup=r,this._bindings=r.subscribe_(e,n)}getValue(r,e){this.bind();let t=this._targetGroup.nCachedObjects_,n=this._bindings[t];n!==void 0&&n.getValue(r,e)}setValue(r,e){let t=this._bindings;for(let n=this._targetGroup.nCachedObjects_,i=t.length;n!==i;++n)t[n].setValue(r,e)}bind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].bind()}unbind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].unbind()}},dn.prototype.BindingType={Direct:0,EntireArray:1,ArrayElement:2,HasFromToArray:3},dn.prototype.Versioning={None:0,NeedsUpdate:1,MatrixWorldNeedsUpdate:2},dn.prototype.GetterByBindingType=[dn.prototype._getValue_direct,dn.prototype._getValue_array,dn.prototype._getValue_arrayElement,dn.prototype._getValue_toArray],dn.prototype.SetterByBindingTypeAndVersioning=[[dn.prototype._setValue_direct,dn.prototype._setValue_direct_setNeedsUpdate,dn.prototype._setValue_direct_setMatrixWorldNeedsUpdate],[dn.prototype._setValue_array,dn.prototype._setValue_array_setNeedsUpdate,dn.prototype._setValue_array_setMatrixWorldNeedsUpdate],[dn.prototype._setValue_arrayElement,dn.prototype._setValue_arrayElement_setNeedsUpdate,dn.prototype._setValue_arrayElement_setMatrixWorldNeedsUpdate],[dn.prototype._setValue_fromArray,dn.prototype._setValue_fromArray_setNeedsUpdate,dn.prototype._setValue_fromArray_setMatrixWorldNeedsUpdate]];var K_=new Float32Array(1);var om=new lt,Ia=class{constructor(e,t,n=0,i=1/0){this.ray=new rr(e,t),this.near=n,this.far=i,this.camera=null,this.layers=new Ta,this.params={Mesh:{},Line:{threshold:1},LOD:{},Points:{threshold:1},Sprite:{}}}set(e,t){this.ray.set(e,t)}setFromCamera(e,t){t.isPerspectiveCamera?(this.ray.origin.setFromMatrixPosition(t.matrixWorld),this.ray.direction.set(e.x,e.y,.5).unproject(t).sub(this.ray.origin).normalize(),this.camera=t):t.isOrthographicCamera?(this.ray.origin.set(e.x,e.y,(t.near+t.far)/(t.near-t.far)).unproject(t),this.ray.direction.set(0,0,-1).transformDirection(t.matrixWorld),this.camera=t):bt("Raycaster: Unsupported camera type: "+t.type)}setFromXRController(e){return om.identity().extractRotation(e.matrixWorld),this.ray.origin.setFromMatrixPosition(e.matrixWorld),this.ray.direction.set(0,0,-1).applyMatrix4(om),this}intersectObject(e,t=!0,n=[]){return hd(e,this,n,t),n.sort(lm),n}intersectObjects(e,t=!0,n=[]){for(let i=0,s=e.length;i<s;i++)hd(e[i],this,n,t);return n.sort(lm),n}};function lm(r,e){return r.distance-e.distance}function hd(r,e,t,n){let i=!0;if(r.layers.test(e.layers)&&r.raycast(e,t)===!1&&(i=!1),i===!0&&n===!0){let s=r.children;for(let a=0,o=s.length;a<o;a++)hd(s[a],e,t,!0)}}var La=class{constructor(e=1,t=0,n=0){this.radius=e,this.phi=t,this.theta=n}set(e,t,n){return this.radius=e,this.phi=t,this.theta=n,this}copy(e){return this.radius=e.radius,this.phi=e.phi,this.theta=e.theta,this}makeSafe(){return this.phi=Ut(this.phi,1e-6,Math.PI-1e-6),this}setFromVector3(e){return this.setFromCartesianCoords(e.x,e.y,e.z)}setFromCartesianCoords(e,t,n){return this.radius=Math.sqrt(e*e+t*t+n*n),this.radius===0?(this.theta=0,this.phi=0):(this.theta=Math.atan2(e,n),this.phi=Math.acos(Ut(t/this.radius,-1,1))),this}clone(){return new this.constructor().copy(this)}};var $_=new Ne;var Q_=new P,ex=new P,tx=new P,nx=new P,ix=new P,rx=new P,sx=new P;var ax=new P;var ox=new P,lx=new lt,cx=new lt;var hx=new P,ux=new Ze,dx=new Ze;var nl=class extends Bo{constructor(e=10,t=10,n=4473924,i=8947848){n=new Ze(n),i=new Ze(i);let s=t/2,a=e/t,o=e/2,h=[],l=[];for(let f=0,v=0,g=-o;f<=t;f++,g+=a){h.push(-o,0,g,o,0,g),h.push(g,0,-o,g,0,o);let M=f===s?n:i;M.toArray(l,v),v+=3,M.toArray(l,v),v+=3,M.toArray(l,v),v+=3,M.toArray(l,v),v+=3}let d=new zt;d.setAttribute("position",new st(h,3)),d.setAttribute("color",new st(l,3)),super(d,new Dr({vertexColors:!0,toneMapped:!1})),this.type="GridHelper"}dispose(){this.geometry.dispose(),this.material.dispose()}};var px=new P,fx=new P,mx=new P;var gx=new P,vx=new ns;var _x=new Pn;var il=class extends Bo{constructor(e,t=16776960){let n=new Uint16Array([0,1,1,2,2,3,3,0,4,5,5,6,6,7,7,4,0,4,1,5,2,6,3,7]),i=new zt;i.setIndex(new on(n,1)),i.setAttribute("position",new st([1,1,1,-1,1,1,-1,-1,1,1,-1,1,1,1,-1,-1,1,-1,-1,-1,-1,1,-1,-1],3)),super(i,new Dr({color:t,toneMapped:!1})),this.box=e,this.type="Box3Helper",this.geometry.computeBoundingSphere()}updateMatrixWorld(e){let t=this.box;t.isEmpty()||(t.getCenter(this.position),t.getSize(this.scale),this.scale.multiplyScalar(.5),super.updateMatrixWorld(e))}dispose(){this.geometry.dispose(),this.material.dispose()}};var xx=new P;var rl=class extends ir{constructor(e,t=null){super(),this.object=e,this.domElement=t,this.enabled=!0,this.state=-1,this.keys={},this.mouseButtons={LEFT:null,MIDDLE:null,RIGHT:null},this.touches={ONE:null,TWO:null}}connect(e){e!==void 0?(this.domElement!==null&&this.disconnect(),this.domElement=e):_t("Controls: connect() now requires an element.")}disconnect(){}dispose(){}update(){}};function vp(r,e,t,n){let i=(function(s){switch(s){case Ei:case Cd:return{byteLength:1,components:1};case Oa:case Rd:case Oi:return{byteLength:2,components:1};case yh:case Mh:return{byteLength:2,components:4};case Xi:case xh:case Fi:return{byteLength:4,components:1};case Pd:case Id:return{byteLength:4,components:3}}throw new Error(`Unknown texture type ${s}.`)})(n);switch(t){case 1021:return r*e;case bh:case Sh:return r*e/i.components*i.byteLength;case 1030:case 1031:return r*e*2/i.components*i.byteLength;case 1022:return r*e*3/i.components*i.byteLength;case qi:case 1033:return r*e*4/i.components*i.byteLength;case 33776:case 33777:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 33778:case 33779:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 35841:case 35843:return Math.max(r,16)*Math.max(e,8)/4;case 35840:case 35842:return Math.max(r,8)*Math.max(e,8)/2;case 36196:case 37492:case 37488:case 37489:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 37496:case 37490:case 37491:case 37808:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 37809:return Math.floor((r+4)/5)*Math.floor((e+3)/4)*16;case 37810:return Math.floor((r+4)/5)*Math.floor((e+4)/5)*16;case 37811:return Math.floor((r+5)/6)*Math.floor((e+4)/5)*16;case 37812:return Math.floor((r+5)/6)*Math.floor((e+5)/6)*16;case 37813:return Math.floor((r+7)/8)*Math.floor((e+4)/5)*16;case 37814:return Math.floor((r+7)/8)*Math.floor((e+5)/6)*16;case 37815:return Math.floor((r+7)/8)*Math.floor((e+7)/8)*16;case 37816:return Math.floor((r+9)/10)*Math.floor((e+4)/5)*16;case 37817:return Math.floor((r+9)/10)*Math.floor((e+5)/6)*16;case 37818:return Math.floor((r+9)/10)*Math.floor((e+7)/8)*16;case 37819:return Math.floor((r+9)/10)*Math.floor((e+9)/10)*16;case 37820:return Math.floor((r+11)/12)*Math.floor((e+9)/10)*16;case 37821:return Math.floor((r+11)/12)*Math.floor((e+11)/12)*16;case 36492:case 36494:case 36495:return Math.ceil(r/4)*Math.ceil(e/4)*16;case 36283:case 36284:return Math.ceil(r/4)*Math.ceil(e/4)*8;case 36285:case 36286:return Math.ceil(r/4)*Math.ceil(e/4)*16}throw new Error(`Unable to determine texture byte length for ${t} format.`)}typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("register",{detail:{revision:"183"}})),typeof window<"u"&&(window.__THREE__?_t("WARNING: Multiple instances of Three.js being imported."):window.__THREE__="183");function E0(){let r=null,e=!1,t=null,n=null;function i(s,a){t(s,a),n=r.requestAnimationFrame(i)}return{start:function(){e!==!0&&t!==null&&(n=r.requestAnimationFrame(i),e=!0)},stop:function(){r.cancelAnimationFrame(n),e=!1},setAnimationLoop:function(s){t=s},setContext:function(s){r=s}}}function e1(r){let e=new WeakMap;return{get:function(t){return t.isInterleavedBufferAttribute&&(t=t.data),e.get(t)},remove:function(t){t.isInterleavedBufferAttribute&&(t=t.data);let n=e.get(t);n&&(r.deleteBuffer(n.buffer),e.delete(t))},update:function(t,n){if(t.isInterleavedBufferAttribute&&(t=t.data),t.isGLBufferAttribute){let s=e.get(t);return void((!s||s.version<t.version)&&e.set(t,{buffer:t.buffer,type:t.type,bytesPerElement:t.elementSize,version:t.version}))}let i=e.get(t);if(i===void 0)e.set(t,(function(s,a){let o=s.array,h=s.usage,l=o.byteLength,d=r.createBuffer(),f;if(r.bindBuffer(a,d),r.bufferData(a,o,h),s.onUploadCallback(),o instanceof Float32Array)f=r.FLOAT;else if(typeof Float16Array<"u"&&o instanceof Float16Array)f=r.HALF_FLOAT;else if(o instanceof Uint16Array)f=s.isFloat16BufferAttribute?r.HALF_FLOAT:r.UNSIGNED_SHORT;else if(o instanceof Int16Array)f=r.SHORT;else if(o instanceof Uint32Array)f=r.UNSIGNED_INT;else if(o instanceof Int32Array)f=r.INT;else if(o instanceof Int8Array)f=r.BYTE;else if(o instanceof Uint8Array)f=r.UNSIGNED_BYTE;else{if(!(o instanceof Uint8ClampedArray))throw new Error("THREE.WebGLAttributes: Unsupported buffer data format: "+o);f=r.UNSIGNED_BYTE}return{buffer:d,type:f,bytesPerElement:o.BYTES_PER_ELEMENT,version:s.version,size:l}})(t,n));else if(i.version<t.version){if(i.size!==t.array.byteLength)throw new Error("THREE.WebGLAttributes: The size of the buffer attribute's array buffer does not match the original size. Resizing buffer attributes is not supported.");(function(s,a,o){let h=a.array,l=a.updateRanges;if(r.bindBuffer(o,s),l.length===0)r.bufferSubData(o,0,h);else{l.sort((f,v)=>f.start-v.start);let d=0;for(let f=1;f<l.length;f++){let v=l[d],g=l[f];g.start<=v.start+v.count+1?v.count=Math.max(v.count,g.start+g.count-v.start):(++d,l[d]=g)}l.length=d+1;for(let f=0,v=l.length;f<v;f++){let g=l[f];r.bufferSubData(o,g.start*h.BYTES_PER_ELEMENT,h,g.start,g.count)}a.clearUpdateRanges()}a.onUploadCallback()})(i.buffer,t,n),i.version=t.version}}}}var Bt={alphahash_fragment:`#ifdef USE_ALPHAHASH
	if ( diffuseColor.a < getAlphaHashThreshold( vPosition ) ) discard;
#endif`,alphahash_pars_fragment:`#ifdef USE_ALPHAHASH
	const float ALPHA_HASH_SCALE = 0.05;
	float hash2D( vec2 value ) {
		return fract( 1.0e4 * sin( 17.0 * value.x + 0.1 * value.y ) * ( 0.1 + abs( sin( 13.0 * value.y + value.x ) ) ) );
	}
	float hash3D( vec3 value ) {
		return hash2D( vec2( hash2D( value.xy ), value.z ) );
	}
	float getAlphaHashThreshold( vec3 position ) {
		float maxDeriv = max(
			length( dFdx( position.xyz ) ),
			length( dFdy( position.xyz ) )
		);
		float pixScale = 1.0 / ( ALPHA_HASH_SCALE * maxDeriv );
		vec2 pixScales = vec2(
			exp2( floor( log2( pixScale ) ) ),
			exp2( ceil( log2( pixScale ) ) )
		);
		vec2 alpha = vec2(
			hash3D( floor( pixScales.x * position.xyz ) ),
			hash3D( floor( pixScales.y * position.xyz ) )
		);
		float lerpFactor = fract( log2( pixScale ) );
		float x = ( 1.0 - lerpFactor ) * alpha.x + lerpFactor * alpha.y;
		float a = min( lerpFactor, 1.0 - lerpFactor );
		vec3 cases = vec3(
			x * x / ( 2.0 * a * ( 1.0 - a ) ),
			( x - 0.5 * a ) / ( 1.0 - a ),
			1.0 - ( ( 1.0 - x ) * ( 1.0 - x ) / ( 2.0 * a * ( 1.0 - a ) ) )
		);
		float threshold = ( x < ( 1.0 - a ) )
			? ( ( x < a ) ? cases.x : cases.y )
			: cases.z;
		return clamp( threshold , 1.0e-6, 1.0 );
	}
#endif`,alphamap_fragment:`#ifdef USE_ALPHAMAP
	diffuseColor.a *= texture2D( alphaMap, vAlphaMapUv ).g;
#endif`,alphamap_pars_fragment:`#ifdef USE_ALPHAMAP
	uniform sampler2D alphaMap;
#endif`,alphatest_fragment:`#ifdef USE_ALPHATEST
	#ifdef ALPHA_TO_COVERAGE
	diffuseColor.a = smoothstep( alphaTest, alphaTest + fwidth( diffuseColor.a ), diffuseColor.a );
	if ( diffuseColor.a == 0.0 ) discard;
	#else
	if ( diffuseColor.a < alphaTest ) discard;
	#endif
#endif`,alphatest_pars_fragment:`#ifdef USE_ALPHATEST
	uniform float alphaTest;
#endif`,aomap_fragment:`#ifdef USE_AOMAP
	float ambientOcclusion = ( texture2D( aoMap, vAoMapUv ).r - 1.0 ) * aoMapIntensity + 1.0;
	reflectedLight.indirectDiffuse *= ambientOcclusion;
	#if defined( USE_CLEARCOAT ) 
		clearcoatSpecularIndirect *= ambientOcclusion;
	#endif
	#if defined( USE_SHEEN ) 
		sheenSpecularIndirect *= ambientOcclusion;
	#endif
	#if defined( USE_ENVMAP ) && defined( STANDARD )
		float dotNV = saturate( dot( geometryNormal, geometryViewDir ) );
		reflectedLight.indirectSpecular *= computeSpecularOcclusion( dotNV, ambientOcclusion, material.roughness );
	#endif
#endif`,aomap_pars_fragment:`#ifdef USE_AOMAP
	uniform sampler2D aoMap;
	uniform float aoMapIntensity;
#endif`,batching_pars_vertex:`#ifdef USE_BATCHING
	#if ! defined( GL_ANGLE_multi_draw )
	#define gl_DrawID _gl_DrawID
	uniform int _gl_DrawID;
	#endif
	uniform highp sampler2D batchingTexture;
	uniform highp usampler2D batchingIdTexture;
	mat4 getBatchingMatrix( const in float i ) {
		int size = textureSize( batchingTexture, 0 ).x;
		int j = int( i ) * 4;
		int x = j % size;
		int y = j / size;
		vec4 v1 = texelFetch( batchingTexture, ivec2( x, y ), 0 );
		vec4 v2 = texelFetch( batchingTexture, ivec2( x + 1, y ), 0 );
		vec4 v3 = texelFetch( batchingTexture, ivec2( x + 2, y ), 0 );
		vec4 v4 = texelFetch( batchingTexture, ivec2( x + 3, y ), 0 );
		return mat4( v1, v2, v3, v4 );
	}
	float getIndirectIndex( const in int i ) {
		int size = textureSize( batchingIdTexture, 0 ).x;
		int x = i % size;
		int y = i / size;
		return float( texelFetch( batchingIdTexture, ivec2( x, y ), 0 ).r );
	}
#endif
#ifdef USE_BATCHING_COLOR
	uniform sampler2D batchingColorTexture;
	vec4 getBatchingColor( const in float i ) {
		int size = textureSize( batchingColorTexture, 0 ).x;
		int j = int( i );
		int x = j % size;
		int y = j / size;
		return texelFetch( batchingColorTexture, ivec2( x, y ), 0 );
	}
#endif`,batching_vertex:`#ifdef USE_BATCHING
	mat4 batchingMatrix = getBatchingMatrix( getIndirectIndex( gl_DrawID ) );
#endif`,begin_vertex:`vec3 transformed = vec3( position );
#ifdef USE_ALPHAHASH
	vPosition = vec3( position );
#endif`,beginnormal_vertex:`vec3 objectNormal = vec3( normal );
#ifdef USE_TANGENT
	vec3 objectTangent = vec3( tangent.xyz );
#endif`,bsdfs:`float G_BlinnPhong_Implicit( ) {
	return 0.25;
}
float D_BlinnPhong( const in float shininess, const in float dotNH ) {
	return RECIPROCAL_PI * ( shininess * 0.5 + 1.0 ) * pow( dotNH, shininess );
}
vec3 BRDF_BlinnPhong( const in vec3 lightDir, const in vec3 viewDir, const in vec3 normal, const in vec3 specularColor, const in float shininess ) {
	vec3 halfDir = normalize( lightDir + viewDir );
	float dotNH = saturate( dot( normal, halfDir ) );
	float dotVH = saturate( dot( viewDir, halfDir ) );
	vec3 F = F_Schlick( specularColor, 1.0, dotVH );
	float G = G_BlinnPhong_Implicit( );
	float D = D_BlinnPhong( shininess, dotNH );
	return F * ( G * D );
} // validated`,iridescence_fragment:`#ifdef USE_IRIDESCENCE
	const mat3 XYZ_TO_REC709 = mat3(
		 3.2404542, -0.9692660,  0.0556434,
		-1.5371385,  1.8760108, -0.2040259,
		-0.4985314,  0.0415560,  1.0572252
	);
	vec3 Fresnel0ToIor( vec3 fresnel0 ) {
		vec3 sqrtF0 = sqrt( fresnel0 );
		return ( vec3( 1.0 ) + sqrtF0 ) / ( vec3( 1.0 ) - sqrtF0 );
	}
	vec3 IorToFresnel0( vec3 transmittedIor, float incidentIor ) {
		return pow2( ( transmittedIor - vec3( incidentIor ) ) / ( transmittedIor + vec3( incidentIor ) ) );
	}
	float IorToFresnel0( float transmittedIor, float incidentIor ) {
		return pow2( ( transmittedIor - incidentIor ) / ( transmittedIor + incidentIor ));
	}
	vec3 evalSensitivity( float OPD, vec3 shift ) {
		float phase = 2.0 * PI * OPD * 1.0e-9;
		vec3 val = vec3( 5.4856e-13, 4.4201e-13, 5.2481e-13 );
		vec3 pos = vec3( 1.6810e+06, 1.7953e+06, 2.2084e+06 );
		vec3 var = vec3( 4.3278e+09, 9.3046e+09, 6.6121e+09 );
		vec3 xyz = val * sqrt( 2.0 * PI * var ) * cos( pos * phase + shift ) * exp( - pow2( phase ) * var );
		xyz.x += 9.7470e-14 * sqrt( 2.0 * PI * 4.5282e+09 ) * cos( 2.2399e+06 * phase + shift[ 0 ] ) * exp( - 4.5282e+09 * pow2( phase ) );
		xyz /= 1.0685e-7;
		vec3 rgb = XYZ_TO_REC709 * xyz;
		return rgb;
	}
	vec3 evalIridescence( float outsideIOR, float eta2, float cosTheta1, float thinFilmThickness, vec3 baseF0 ) {
		vec3 I;
		float iridescenceIOR = mix( outsideIOR, eta2, smoothstep( 0.0, 0.03, thinFilmThickness ) );
		float sinTheta2Sq = pow2( outsideIOR / iridescenceIOR ) * ( 1.0 - pow2( cosTheta1 ) );
		float cosTheta2Sq = 1.0 - sinTheta2Sq;
		if ( cosTheta2Sq < 0.0 ) {
			return vec3( 1.0 );
		}
		float cosTheta2 = sqrt( cosTheta2Sq );
		float R0 = IorToFresnel0( iridescenceIOR, outsideIOR );
		float R12 = F_Schlick( R0, 1.0, cosTheta1 );
		float T121 = 1.0 - R12;
		float phi12 = 0.0;
		if ( iridescenceIOR < outsideIOR ) phi12 = PI;
		float phi21 = PI - phi12;
		vec3 baseIOR = Fresnel0ToIor( clamp( baseF0, 0.0, 0.9999 ) );		vec3 R1 = IorToFresnel0( baseIOR, iridescenceIOR );
		vec3 R23 = F_Schlick( R1, 1.0, cosTheta2 );
		vec3 phi23 = vec3( 0.0 );
		if ( baseIOR[ 0 ] < iridescenceIOR ) phi23[ 0 ] = PI;
		if ( baseIOR[ 1 ] < iridescenceIOR ) phi23[ 1 ] = PI;
		if ( baseIOR[ 2 ] < iridescenceIOR ) phi23[ 2 ] = PI;
		float OPD = 2.0 * iridescenceIOR * thinFilmThickness * cosTheta2;
		vec3 phi = vec3( phi21 ) + phi23;
		vec3 R123 = clamp( R12 * R23, 1e-5, 0.9999 );
		vec3 r123 = sqrt( R123 );
		vec3 Rs = pow2( T121 ) * R23 / ( vec3( 1.0 ) - R123 );
		vec3 C0 = R12 + Rs;
		I = C0;
		vec3 Cm = Rs - T121;
		for ( int m = 1; m <= 2; ++ m ) {
			Cm *= r123;
			vec3 Sm = 2.0 * evalSensitivity( float( m ) * OPD, float( m ) * phi );
			I += Cm * Sm;
		}
		return max( I, vec3( 0.0 ) );
	}
#endif`,bumpmap_pars_fragment:`#ifdef USE_BUMPMAP
	uniform sampler2D bumpMap;
	uniform float bumpScale;
	vec2 dHdxy_fwd() {
		vec2 dSTdx = dFdx( vBumpMapUv );
		vec2 dSTdy = dFdy( vBumpMapUv );
		float Hll = bumpScale * texture2D( bumpMap, vBumpMapUv ).x;
		float dBx = bumpScale * texture2D( bumpMap, vBumpMapUv + dSTdx ).x - Hll;
		float dBy = bumpScale * texture2D( bumpMap, vBumpMapUv + dSTdy ).x - Hll;
		return vec2( dBx, dBy );
	}
	vec3 perturbNormalArb( vec3 surf_pos, vec3 surf_norm, vec2 dHdxy, float faceDirection ) {
		vec3 vSigmaX = normalize( dFdx( surf_pos.xyz ) );
		vec3 vSigmaY = normalize( dFdy( surf_pos.xyz ) );
		vec3 vN = surf_norm;
		vec3 R1 = cross( vSigmaY, vN );
		vec3 R2 = cross( vN, vSigmaX );
		float fDet = dot( vSigmaX, R1 ) * faceDirection;
		vec3 vGrad = sign( fDet ) * ( dHdxy.x * R1 + dHdxy.y * R2 );
		return normalize( abs( fDet ) * surf_norm - vGrad );
	}
#endif`,clipping_planes_fragment:`#if NUM_CLIPPING_PLANES > 0
	vec4 plane;
	#ifdef ALPHA_TO_COVERAGE
		float distanceToPlane, distanceGradient;
		float clipOpacity = 1.0;
		#pragma unroll_loop_start
		for ( int i = 0; i < UNION_CLIPPING_PLANES; i ++ ) {
			plane = clippingPlanes[ i ];
			distanceToPlane = - dot( vClipPosition, plane.xyz ) + plane.w;
			distanceGradient = fwidth( distanceToPlane ) / 2.0;
			clipOpacity *= smoothstep( - distanceGradient, distanceGradient, distanceToPlane );
			if ( clipOpacity == 0.0 ) discard;
		}
		#pragma unroll_loop_end
		#if UNION_CLIPPING_PLANES < NUM_CLIPPING_PLANES
			float unionClipOpacity = 1.0;
			#pragma unroll_loop_start
			for ( int i = UNION_CLIPPING_PLANES; i < NUM_CLIPPING_PLANES; i ++ ) {
				plane = clippingPlanes[ i ];
				distanceToPlane = - dot( vClipPosition, plane.xyz ) + plane.w;
				distanceGradient = fwidth( distanceToPlane ) / 2.0;
				unionClipOpacity *= 1.0 - smoothstep( - distanceGradient, distanceGradient, distanceToPlane );
			}
			#pragma unroll_loop_end
			clipOpacity *= 1.0 - unionClipOpacity;
		#endif
		diffuseColor.a *= clipOpacity;
		if ( diffuseColor.a == 0.0 ) discard;
	#else
		#pragma unroll_loop_start
		for ( int i = 0; i < UNION_CLIPPING_PLANES; i ++ ) {
			plane = clippingPlanes[ i ];
			if ( dot( vClipPosition, plane.xyz ) > plane.w ) discard;
		}
		#pragma unroll_loop_end
		#if UNION_CLIPPING_PLANES < NUM_CLIPPING_PLANES
			bool clipped = true;
			#pragma unroll_loop_start
			for ( int i = UNION_CLIPPING_PLANES; i < NUM_CLIPPING_PLANES; i ++ ) {
				plane = clippingPlanes[ i ];
				clipped = ( dot( vClipPosition, plane.xyz ) > plane.w ) && clipped;
			}
			#pragma unroll_loop_end
			if ( clipped ) discard;
		#endif
	#endif
#endif`,clipping_planes_pars_fragment:`#if NUM_CLIPPING_PLANES > 0
	varying vec3 vClipPosition;
	uniform vec4 clippingPlanes[ NUM_CLIPPING_PLANES ];
#endif`,clipping_planes_pars_vertex:`#if NUM_CLIPPING_PLANES > 0
	varying vec3 vClipPosition;
#endif`,clipping_planes_vertex:`#if NUM_CLIPPING_PLANES > 0
	vClipPosition = - mvPosition.xyz;
#endif`,color_fragment:`#if defined( USE_COLOR ) || defined( USE_COLOR_ALPHA )
	diffuseColor *= vColor;
#endif`,color_pars_fragment:`#if defined( USE_COLOR ) || defined( USE_COLOR_ALPHA )
	varying vec4 vColor;
#endif`,color_pars_vertex:`#if defined( USE_COLOR ) || defined( USE_COLOR_ALPHA ) || defined( USE_INSTANCING_COLOR ) || defined( USE_BATCHING_COLOR )
	varying vec4 vColor;
#endif`,color_vertex:`#if defined( USE_COLOR ) || defined( USE_COLOR_ALPHA ) || defined( USE_INSTANCING_COLOR ) || defined( USE_BATCHING_COLOR )
	vColor = vec4( 1.0 );
#endif
#ifdef USE_COLOR_ALPHA
	vColor *= color;
#elif defined( USE_COLOR )
	vColor.rgb *= color;
#endif
#ifdef USE_INSTANCING_COLOR
	vColor.rgb *= instanceColor.rgb;
#endif
#ifdef USE_BATCHING_COLOR
	vColor *= getBatchingColor( getIndirectIndex( gl_DrawID ) );
#endif`,common:`#define PI 3.141592653589793
#define PI2 6.283185307179586
#define PI_HALF 1.5707963267948966
#define RECIPROCAL_PI 0.3183098861837907
#define RECIPROCAL_PI2 0.15915494309189535
#define EPSILON 1e-6
#ifndef saturate
#define saturate( a ) clamp( a, 0.0, 1.0 )
#endif
#define whiteComplement( a ) ( 1.0 - saturate( a ) )
float pow2( const in float x ) { return x*x; }
vec3 pow2( const in vec3 x ) { return x*x; }
float pow3( const in float x ) { return x*x*x; }
float pow4( const in float x ) { float x2 = x*x; return x2*x2; }
float max3( const in vec3 v ) { return max( max( v.x, v.y ), v.z ); }
float average( const in vec3 v ) { return dot( v, vec3( 0.3333333 ) ); }
highp float rand( const in vec2 uv ) {
	const highp float a = 12.9898, b = 78.233, c = 43758.5453;
	highp float dt = dot( uv.xy, vec2( a,b ) ), sn = mod( dt, PI );
	return fract( sin( sn ) * c );
}
#ifdef HIGH_PRECISION
	float precisionSafeLength( vec3 v ) { return length( v ); }
#else
	float precisionSafeLength( vec3 v ) {
		float maxComponent = max3( abs( v ) );
		return length( v / maxComponent ) * maxComponent;
	}
#endif
struct IncidentLight {
	vec3 color;
	vec3 direction;
	bool visible;
};
struct ReflectedLight {
	vec3 directDiffuse;
	vec3 directSpecular;
	vec3 indirectDiffuse;
	vec3 indirectSpecular;
};
#ifdef USE_ALPHAHASH
	varying vec3 vPosition;
#endif
vec3 transformDirection( in vec3 dir, in mat4 matrix ) {
	return normalize( ( matrix * vec4( dir, 0.0 ) ).xyz );
}
vec3 inverseTransformDirection( in vec3 dir, in mat4 matrix ) {
	return normalize( ( vec4( dir, 0.0 ) * matrix ).xyz );
}
bool isPerspectiveMatrix( mat4 m ) {
	return m[ 2 ][ 3 ] == - 1.0;
}
vec2 equirectUv( in vec3 dir ) {
	float u = atan( dir.z, dir.x ) * RECIPROCAL_PI2 + 0.5;
	float v = asin( clamp( dir.y, - 1.0, 1.0 ) ) * RECIPROCAL_PI + 0.5;
	return vec2( u, v );
}
vec3 BRDF_Lambert( const in vec3 diffuseColor ) {
	return RECIPROCAL_PI * diffuseColor;
}
vec3 F_Schlick( const in vec3 f0, const in float f90, const in float dotVH ) {
	float fresnel = exp2( ( - 5.55473 * dotVH - 6.98316 ) * dotVH );
	return f0 * ( 1.0 - fresnel ) + ( f90 * fresnel );
}
float F_Schlick( const in float f0, const in float f90, const in float dotVH ) {
	float fresnel = exp2( ( - 5.55473 * dotVH - 6.98316 ) * dotVH );
	return f0 * ( 1.0 - fresnel ) + ( f90 * fresnel );
} // validated`,cube_uv_reflection_fragment:`#ifdef ENVMAP_TYPE_CUBE_UV
	#define cubeUV_minMipLevel 4.0
	#define cubeUV_minTileSize 16.0
	float getFace( vec3 direction ) {
		vec3 absDirection = abs( direction );
		float face = - 1.0;
		if ( absDirection.x > absDirection.z ) {
			if ( absDirection.x > absDirection.y )
				face = direction.x > 0.0 ? 0.0 : 3.0;
			else
				face = direction.y > 0.0 ? 1.0 : 4.0;
		} else {
			if ( absDirection.z > absDirection.y )
				face = direction.z > 0.0 ? 2.0 : 5.0;
			else
				face = direction.y > 0.0 ? 1.0 : 4.0;
		}
		return face;
	}
	vec2 getUV( vec3 direction, float face ) {
		vec2 uv;
		if ( face == 0.0 ) {
			uv = vec2( direction.z, direction.y ) / abs( direction.x );
		} else if ( face == 1.0 ) {
			uv = vec2( - direction.x, - direction.z ) / abs( direction.y );
		} else if ( face == 2.0 ) {
			uv = vec2( - direction.x, direction.y ) / abs( direction.z );
		} else if ( face == 3.0 ) {
			uv = vec2( - direction.z, direction.y ) / abs( direction.x );
		} else if ( face == 4.0 ) {
			uv = vec2( - direction.x, direction.z ) / abs( direction.y );
		} else {
			uv = vec2( direction.x, direction.y ) / abs( direction.z );
		}
		return 0.5 * ( uv + 1.0 );
	}
	vec3 bilinearCubeUV( sampler2D envMap, vec3 direction, float mipInt ) {
		float face = getFace( direction );
		float filterInt = max( cubeUV_minMipLevel - mipInt, 0.0 );
		mipInt = max( mipInt, cubeUV_minMipLevel );
		float faceSize = exp2( mipInt );
		highp vec2 uv = getUV( direction, face ) * ( faceSize - 2.0 ) + 1.0;
		if ( face > 2.0 ) {
			uv.y += faceSize;
			face -= 3.0;
		}
		uv.x += face * faceSize;
		uv.x += filterInt * 3.0 * cubeUV_minTileSize;
		uv.y += 4.0 * ( exp2( CUBEUV_MAX_MIP ) - faceSize );
		uv.x *= CUBEUV_TEXEL_WIDTH;
		uv.y *= CUBEUV_TEXEL_HEIGHT;
		#ifdef texture2DGradEXT
			return texture2DGradEXT( envMap, uv, vec2( 0.0 ), vec2( 0.0 ) ).rgb;
		#else
			return texture2D( envMap, uv ).rgb;
		#endif
	}
	#define cubeUV_r0 1.0
	#define cubeUV_m0 - 2.0
	#define cubeUV_r1 0.8
	#define cubeUV_m1 - 1.0
	#define cubeUV_r4 0.4
	#define cubeUV_m4 2.0
	#define cubeUV_r5 0.305
	#define cubeUV_m5 3.0
	#define cubeUV_r6 0.21
	#define cubeUV_m6 4.0
	float roughnessToMip( float roughness ) {
		float mip = 0.0;
		if ( roughness >= cubeUV_r1 ) {
			mip = ( cubeUV_r0 - roughness ) * ( cubeUV_m1 - cubeUV_m0 ) / ( cubeUV_r0 - cubeUV_r1 ) + cubeUV_m0;
		} else if ( roughness >= cubeUV_r4 ) {
			mip = ( cubeUV_r1 - roughness ) * ( cubeUV_m4 - cubeUV_m1 ) / ( cubeUV_r1 - cubeUV_r4 ) + cubeUV_m1;
		} else if ( roughness >= cubeUV_r5 ) {
			mip = ( cubeUV_r4 - roughness ) * ( cubeUV_m5 - cubeUV_m4 ) / ( cubeUV_r4 - cubeUV_r5 ) + cubeUV_m4;
		} else if ( roughness >= cubeUV_r6 ) {
			mip = ( cubeUV_r5 - roughness ) * ( cubeUV_m6 - cubeUV_m5 ) / ( cubeUV_r5 - cubeUV_r6 ) + cubeUV_m5;
		} else {
			mip = - 2.0 * log2( 1.16 * roughness );		}
		return mip;
	}
	vec4 textureCubeUV( sampler2D envMap, vec3 sampleDir, float roughness ) {
		float mip = clamp( roughnessToMip( roughness ), cubeUV_m0, CUBEUV_MAX_MIP );
		float mipF = fract( mip );
		float mipInt = floor( mip );
		vec3 color0 = bilinearCubeUV( envMap, sampleDir, mipInt );
		if ( mipF == 0.0 ) {
			return vec4( color0, 1.0 );
		} else {
			vec3 color1 = bilinearCubeUV( envMap, sampleDir, mipInt + 1.0 );
			return vec4( mix( color0, color1, mipF ), 1.0 );
		}
	}
#endif`,defaultnormal_vertex:`vec3 transformedNormal = objectNormal;
#ifdef USE_TANGENT
	vec3 transformedTangent = objectTangent;
#endif
#ifdef USE_BATCHING
	mat3 bm = mat3( batchingMatrix );
	transformedNormal /= vec3( dot( bm[ 0 ], bm[ 0 ] ), dot( bm[ 1 ], bm[ 1 ] ), dot( bm[ 2 ], bm[ 2 ] ) );
	transformedNormal = bm * transformedNormal;
	#ifdef USE_TANGENT
		transformedTangent = bm * transformedTangent;
	#endif
#endif
#ifdef USE_INSTANCING
	mat3 im = mat3( instanceMatrix );
	transformedNormal /= vec3( dot( im[ 0 ], im[ 0 ] ), dot( im[ 1 ], im[ 1 ] ), dot( im[ 2 ], im[ 2 ] ) );
	transformedNormal = im * transformedNormal;
	#ifdef USE_TANGENT
		transformedTangent = im * transformedTangent;
	#endif
#endif
transformedNormal = normalMatrix * transformedNormal;
#ifdef FLIP_SIDED
	transformedNormal = - transformedNormal;
#endif
#ifdef USE_TANGENT
	transformedTangent = ( modelViewMatrix * vec4( transformedTangent, 0.0 ) ).xyz;
	#ifdef FLIP_SIDED
		transformedTangent = - transformedTangent;
	#endif
#endif`,displacementmap_pars_vertex:`#ifdef USE_DISPLACEMENTMAP
	uniform sampler2D displacementMap;
	uniform float displacementScale;
	uniform float displacementBias;
#endif`,displacementmap_vertex:`#ifdef USE_DISPLACEMENTMAP
	transformed += normalize( objectNormal ) * ( texture2D( displacementMap, vDisplacementMapUv ).x * displacementScale + displacementBias );
#endif`,emissivemap_fragment:`#ifdef USE_EMISSIVEMAP
	vec4 emissiveColor = texture2D( emissiveMap, vEmissiveMapUv );
	#ifdef DECODE_VIDEO_TEXTURE_EMISSIVE
		emissiveColor = sRGBTransferEOTF( emissiveColor );
	#endif
	totalEmissiveRadiance *= emissiveColor.rgb;
#endif`,emissivemap_pars_fragment:`#ifdef USE_EMISSIVEMAP
	uniform sampler2D emissiveMap;
#endif`,colorspace_fragment:"gl_FragColor = linearToOutputTexel( gl_FragColor );",colorspace_pars_fragment:`vec4 LinearTransferOETF( in vec4 value ) {
	return value;
}
vec4 sRGBTransferEOTF( in vec4 value ) {
	return vec4( mix( pow( value.rgb * 0.9478672986 + vec3( 0.0521327014 ), vec3( 2.4 ) ), value.rgb * 0.0773993808, vec3( lessThanEqual( value.rgb, vec3( 0.04045 ) ) ) ), value.a );
}
vec4 sRGBTransferOETF( in vec4 value ) {
	return vec4( mix( pow( value.rgb, vec3( 0.41666 ) ) * 1.055 - vec3( 0.055 ), value.rgb * 12.92, vec3( lessThanEqual( value.rgb, vec3( 0.0031308 ) ) ) ), value.a );
}`,envmap_fragment:`#ifdef USE_ENVMAP
	#ifdef ENV_WORLDPOS
		vec3 cameraToFrag;
		if ( isOrthographic ) {
			cameraToFrag = normalize( vec3( - viewMatrix[ 0 ][ 2 ], - viewMatrix[ 1 ][ 2 ], - viewMatrix[ 2 ][ 2 ] ) );
		} else {
			cameraToFrag = normalize( vWorldPosition - cameraPosition );
		}
		vec3 worldNormal = inverseTransformDirection( normal, viewMatrix );
		#ifdef ENVMAP_MODE_REFLECTION
			vec3 reflectVec = reflect( cameraToFrag, worldNormal );
		#else
			vec3 reflectVec = refract( cameraToFrag, worldNormal, refractionRatio );
		#endif
	#else
		vec3 reflectVec = vReflect;
	#endif
	#ifdef ENVMAP_TYPE_CUBE
		vec4 envColor = textureCube( envMap, envMapRotation * vec3( flipEnvMap * reflectVec.x, reflectVec.yz ) );
		#ifdef ENVMAP_BLENDING_MULTIPLY
			outgoingLight = mix( outgoingLight, outgoingLight * envColor.xyz, specularStrength * reflectivity );
		#elif defined( ENVMAP_BLENDING_MIX )
			outgoingLight = mix( outgoingLight, envColor.xyz, specularStrength * reflectivity );
		#elif defined( ENVMAP_BLENDING_ADD )
			outgoingLight += envColor.xyz * specularStrength * reflectivity;
		#endif
	#endif
#endif`,envmap_common_pars_fragment:`#ifdef USE_ENVMAP
	uniform float envMapIntensity;
	uniform float flipEnvMap;
	uniform mat3 envMapRotation;
	#ifdef ENVMAP_TYPE_CUBE
		uniform samplerCube envMap;
	#else
		uniform sampler2D envMap;
	#endif
#endif`,envmap_pars_fragment:`#ifdef USE_ENVMAP
	uniform float reflectivity;
	#if defined( USE_BUMPMAP ) || defined( USE_NORMALMAP ) || defined( PHONG ) || defined( LAMBERT )
		#define ENV_WORLDPOS
	#endif
	#ifdef ENV_WORLDPOS
		varying vec3 vWorldPosition;
		uniform float refractionRatio;
	#else
		varying vec3 vReflect;
	#endif
#endif`,envmap_pars_vertex:`#ifdef USE_ENVMAP
	#if defined( USE_BUMPMAP ) || defined( USE_NORMALMAP ) || defined( PHONG ) || defined( LAMBERT )
		#define ENV_WORLDPOS
	#endif
	#ifdef ENV_WORLDPOS
		
		varying vec3 vWorldPosition;
	#else
		varying vec3 vReflect;
		uniform float refractionRatio;
	#endif
#endif`,envmap_physical_pars_fragment:`#ifdef USE_ENVMAP
	vec3 getIBLIrradiance( const in vec3 normal ) {
		#ifdef ENVMAP_TYPE_CUBE_UV
			vec3 worldNormal = inverseTransformDirection( normal, viewMatrix );
			vec4 envMapColor = textureCubeUV( envMap, envMapRotation * worldNormal, 1.0 );
			return PI * envMapColor.rgb * envMapIntensity;
		#else
			return vec3( 0.0 );
		#endif
	}
	vec3 getIBLRadiance( const in vec3 viewDir, const in vec3 normal, const in float roughness ) {
		#ifdef ENVMAP_TYPE_CUBE_UV
			vec3 reflectVec = reflect( - viewDir, normal );
			reflectVec = normalize( mix( reflectVec, normal, pow4( roughness ) ) );
			reflectVec = inverseTransformDirection( reflectVec, viewMatrix );
			vec4 envMapColor = textureCubeUV( envMap, envMapRotation * reflectVec, roughness );
			return envMapColor.rgb * envMapIntensity;
		#else
			return vec3( 0.0 );
		#endif
	}
	#ifdef USE_ANISOTROPY
		vec3 getIBLAnisotropyRadiance( const in vec3 viewDir, const in vec3 normal, const in float roughness, const in vec3 bitangent, const in float anisotropy ) {
			#ifdef ENVMAP_TYPE_CUBE_UV
				vec3 bentNormal = cross( bitangent, viewDir );
				bentNormal = normalize( cross( bentNormal, bitangent ) );
				bentNormal = normalize( mix( bentNormal, normal, pow2( pow2( 1.0 - anisotropy * ( 1.0 - roughness ) ) ) ) );
				return getIBLRadiance( viewDir, bentNormal, roughness );
			#else
				return vec3( 0.0 );
			#endif
		}
	#endif
#endif`,envmap_vertex:`#ifdef USE_ENVMAP
	#ifdef ENV_WORLDPOS
		vWorldPosition = worldPosition.xyz;
	#else
		vec3 cameraToVertex;
		if ( isOrthographic ) {
			cameraToVertex = normalize( vec3( - viewMatrix[ 0 ][ 2 ], - viewMatrix[ 1 ][ 2 ], - viewMatrix[ 2 ][ 2 ] ) );
		} else {
			cameraToVertex = normalize( worldPosition.xyz - cameraPosition );
		}
		vec3 worldNormal = inverseTransformDirection( transformedNormal, viewMatrix );
		#ifdef ENVMAP_MODE_REFLECTION
			vReflect = reflect( cameraToVertex, worldNormal );
		#else
			vReflect = refract( cameraToVertex, worldNormal, refractionRatio );
		#endif
	#endif
#endif`,fog_vertex:`#ifdef USE_FOG
	vFogDepth = - mvPosition.z;
#endif`,fog_pars_vertex:`#ifdef USE_FOG
	varying float vFogDepth;
#endif`,fog_fragment:`#ifdef USE_FOG
	#ifdef FOG_EXP2
		float fogFactor = 1.0 - exp( - fogDensity * fogDensity * vFogDepth * vFogDepth );
	#else
		float fogFactor = smoothstep( fogNear, fogFar, vFogDepth );
	#endif
	gl_FragColor.rgb = mix( gl_FragColor.rgb, fogColor, fogFactor );
#endif`,fog_pars_fragment:`#ifdef USE_FOG
	uniform vec3 fogColor;
	varying float vFogDepth;
	#ifdef FOG_EXP2
		uniform float fogDensity;
	#else
		uniform float fogNear;
		uniform float fogFar;
	#endif
#endif`,gradientmap_pars_fragment:`#ifdef USE_GRADIENTMAP
	uniform sampler2D gradientMap;
#endif
vec3 getGradientIrradiance( vec3 normal, vec3 lightDirection ) {
	float dotNL = dot( normal, lightDirection );
	vec2 coord = vec2( dotNL * 0.5 + 0.5, 0.0 );
	#ifdef USE_GRADIENTMAP
		return vec3( texture2D( gradientMap, coord ).r );
	#else
		vec2 fw = fwidth( coord ) * 0.5;
		return mix( vec3( 0.7 ), vec3( 1.0 ), smoothstep( 0.7 - fw.x, 0.7 + fw.x, coord.x ) );
	#endif
}`,lightmap_pars_fragment:`#ifdef USE_LIGHTMAP
	uniform sampler2D lightMap;
	uniform float lightMapIntensity;
#endif`,lights_lambert_fragment:`LambertMaterial material;
material.diffuseColor = diffuseColor.rgb;
material.specularStrength = specularStrength;`,lights_lambert_pars_fragment:`varying vec3 vViewPosition;
struct LambertMaterial {
	vec3 diffuseColor;
	float specularStrength;
};
void RE_Direct_Lambert( const in IncidentLight directLight, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in LambertMaterial material, inout ReflectedLight reflectedLight ) {
	float dotNL = saturate( dot( geometryNormal, directLight.direction ) );
	vec3 irradiance = dotNL * directLight.color;
	reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseColor );
}
void RE_IndirectDiffuse_Lambert( const in vec3 irradiance, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in LambertMaterial material, inout ReflectedLight reflectedLight ) {
	reflectedLight.indirectDiffuse += irradiance * BRDF_Lambert( material.diffuseColor );
}
#define RE_Direct				RE_Direct_Lambert
#define RE_IndirectDiffuse		RE_IndirectDiffuse_Lambert`,lights_pars_begin:`uniform bool receiveShadow;
uniform vec3 ambientLightColor;
#if defined( USE_LIGHT_PROBES )
	uniform vec3 lightProbe[ 9 ];
#endif
vec3 shGetIrradianceAt( in vec3 normal, in vec3 shCoefficients[ 9 ] ) {
	float x = normal.x, y = normal.y, z = normal.z;
	vec3 result = shCoefficients[ 0 ] * 0.886227;
	result += shCoefficients[ 1 ] * 2.0 * 0.511664 * y;
	result += shCoefficients[ 2 ] * 2.0 * 0.511664 * z;
	result += shCoefficients[ 3 ] * 2.0 * 0.511664 * x;
	result += shCoefficients[ 4 ] * 2.0 * 0.429043 * x * y;
	result += shCoefficients[ 5 ] * 2.0 * 0.429043 * y * z;
	result += shCoefficients[ 6 ] * ( 0.743125 * z * z - 0.247708 );
	result += shCoefficients[ 7 ] * 2.0 * 0.429043 * x * z;
	result += shCoefficients[ 8 ] * 0.429043 * ( x * x - y * y );
	return result;
}
vec3 getLightProbeIrradiance( const in vec3 lightProbe[ 9 ], const in vec3 normal ) {
	vec3 worldNormal = inverseTransformDirection( normal, viewMatrix );
	vec3 irradiance = shGetIrradianceAt( worldNormal, lightProbe );
	return irradiance;
}
vec3 getAmbientLightIrradiance( const in vec3 ambientLightColor ) {
	vec3 irradiance = ambientLightColor;
	return irradiance;
}
float getDistanceAttenuation( const in float lightDistance, const in float cutoffDistance, const in float decayExponent ) {
	float distanceFalloff = 1.0 / max( pow( lightDistance, decayExponent ), 0.01 );
	if ( cutoffDistance > 0.0 ) {
		distanceFalloff *= pow2( saturate( 1.0 - pow4( lightDistance / cutoffDistance ) ) );
	}
	return distanceFalloff;
}
float getSpotAttenuation( const in float coneCosine, const in float penumbraCosine, const in float angleCosine ) {
	return smoothstep( coneCosine, penumbraCosine, angleCosine );
}
#if NUM_DIR_LIGHTS > 0
	struct DirectionalLight {
		vec3 direction;
		vec3 color;
	};
	uniform DirectionalLight directionalLights[ NUM_DIR_LIGHTS ];
	void getDirectionalLightInfo( const in DirectionalLight directionalLight, out IncidentLight light ) {
		light.color = directionalLight.color;
		light.direction = directionalLight.direction;
		light.visible = true;
	}
#endif
#if NUM_POINT_LIGHTS > 0
	struct PointLight {
		vec3 position;
		vec3 color;
		float distance;
		float decay;
	};
	uniform PointLight pointLights[ NUM_POINT_LIGHTS ];
	void getPointLightInfo( const in PointLight pointLight, const in vec3 geometryPosition, out IncidentLight light ) {
		vec3 lVector = pointLight.position - geometryPosition;
		light.direction = normalize( lVector );
		float lightDistance = length( lVector );
		light.color = pointLight.color;
		light.color *= getDistanceAttenuation( lightDistance, pointLight.distance, pointLight.decay );
		light.visible = ( light.color != vec3( 0.0 ) );
	}
#endif
#if NUM_SPOT_LIGHTS > 0
	struct SpotLight {
		vec3 position;
		vec3 direction;
		vec3 color;
		float distance;
		float decay;
		float coneCos;
		float penumbraCos;
	};
	uniform SpotLight spotLights[ NUM_SPOT_LIGHTS ];
	void getSpotLightInfo( const in SpotLight spotLight, const in vec3 geometryPosition, out IncidentLight light ) {
		vec3 lVector = spotLight.position - geometryPosition;
		light.direction = normalize( lVector );
		float angleCos = dot( light.direction, spotLight.direction );
		float spotAttenuation = getSpotAttenuation( spotLight.coneCos, spotLight.penumbraCos, angleCos );
		if ( spotAttenuation > 0.0 ) {
			float lightDistance = length( lVector );
			light.color = spotLight.color * spotAttenuation;
			light.color *= getDistanceAttenuation( lightDistance, spotLight.distance, spotLight.decay );
			light.visible = ( light.color != vec3( 0.0 ) );
		} else {
			light.color = vec3( 0.0 );
			light.visible = false;
		}
	}
#endif
#if NUM_RECT_AREA_LIGHTS > 0
	struct RectAreaLight {
		vec3 color;
		vec3 position;
		vec3 halfWidth;
		vec3 halfHeight;
	};
	uniform sampler2D ltc_1;	uniform sampler2D ltc_2;
	uniform RectAreaLight rectAreaLights[ NUM_RECT_AREA_LIGHTS ];
#endif
#if NUM_HEMI_LIGHTS > 0
	struct HemisphereLight {
		vec3 direction;
		vec3 skyColor;
		vec3 groundColor;
	};
	uniform HemisphereLight hemisphereLights[ NUM_HEMI_LIGHTS ];
	vec3 getHemisphereLightIrradiance( const in HemisphereLight hemiLight, const in vec3 normal ) {
		float dotNL = dot( normal, hemiLight.direction );
		float hemiDiffuseWeight = 0.5 * dotNL + 0.5;
		vec3 irradiance = mix( hemiLight.groundColor, hemiLight.skyColor, hemiDiffuseWeight );
		return irradiance;
	}
#endif`,lights_toon_fragment:`ToonMaterial material;
material.diffuseColor = diffuseColor.rgb;`,lights_toon_pars_fragment:`varying vec3 vViewPosition;
struct ToonMaterial {
	vec3 diffuseColor;
};
void RE_Direct_Toon( const in IncidentLight directLight, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in ToonMaterial material, inout ReflectedLight reflectedLight ) {
	vec3 irradiance = getGradientIrradiance( geometryNormal, directLight.direction ) * directLight.color;
	reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseColor );
}
void RE_IndirectDiffuse_Toon( const in vec3 irradiance, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in ToonMaterial material, inout ReflectedLight reflectedLight ) {
	reflectedLight.indirectDiffuse += irradiance * BRDF_Lambert( material.diffuseColor );
}
#define RE_Direct				RE_Direct_Toon
#define RE_IndirectDiffuse		RE_IndirectDiffuse_Toon`,lights_phong_fragment:`BlinnPhongMaterial material;
material.diffuseColor = diffuseColor.rgb;
material.specularColor = specular;
material.specularShininess = shininess;
material.specularStrength = specularStrength;`,lights_phong_pars_fragment:`varying vec3 vViewPosition;
struct BlinnPhongMaterial {
	vec3 diffuseColor;
	vec3 specularColor;
	float specularShininess;
	float specularStrength;
};
void RE_Direct_BlinnPhong( const in IncidentLight directLight, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in BlinnPhongMaterial material, inout ReflectedLight reflectedLight ) {
	float dotNL = saturate( dot( geometryNormal, directLight.direction ) );
	vec3 irradiance = dotNL * directLight.color;
	reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseColor );
	reflectedLight.directSpecular += irradiance * BRDF_BlinnPhong( directLight.direction, geometryViewDir, geometryNormal, material.specularColor, material.specularShininess ) * material.specularStrength;
}
void RE_IndirectDiffuse_BlinnPhong( const in vec3 irradiance, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in BlinnPhongMaterial material, inout ReflectedLight reflectedLight ) {
	reflectedLight.indirectDiffuse += irradiance * BRDF_Lambert( material.diffuseColor );
}
#define RE_Direct				RE_Direct_BlinnPhong
#define RE_IndirectDiffuse		RE_IndirectDiffuse_BlinnPhong`,lights_physical_fragment:`PhysicalMaterial material;
material.diffuseColor = diffuseColor.rgb;
material.diffuseContribution = diffuseColor.rgb * ( 1.0 - metalnessFactor );
material.metalness = metalnessFactor;
vec3 dxy = max( abs( dFdx( nonPerturbedNormal ) ), abs( dFdy( nonPerturbedNormal ) ) );
float geometryRoughness = max( max( dxy.x, dxy.y ), dxy.z );
material.roughness = max( roughnessFactor, 0.0525 );material.roughness += geometryRoughness;
material.roughness = min( material.roughness, 1.0 );
#ifdef IOR
	material.ior = ior;
	#ifdef USE_SPECULAR
		float specularIntensityFactor = specularIntensity;
		vec3 specularColorFactor = specularColor;
		#ifdef USE_SPECULAR_COLORMAP
			specularColorFactor *= texture2D( specularColorMap, vSpecularColorMapUv ).rgb;
		#endif
		#ifdef USE_SPECULAR_INTENSITYMAP
			specularIntensityFactor *= texture2D( specularIntensityMap, vSpecularIntensityMapUv ).a;
		#endif
		material.specularF90 = mix( specularIntensityFactor, 1.0, metalnessFactor );
	#else
		float specularIntensityFactor = 1.0;
		vec3 specularColorFactor = vec3( 1.0 );
		material.specularF90 = 1.0;
	#endif
	material.specularColor = min( pow2( ( material.ior - 1.0 ) / ( material.ior + 1.0 ) ) * specularColorFactor, vec3( 1.0 ) ) * specularIntensityFactor;
	material.specularColorBlended = mix( material.specularColor, diffuseColor.rgb, metalnessFactor );
#else
	material.specularColor = vec3( 0.04 );
	material.specularColorBlended = mix( material.specularColor, diffuseColor.rgb, metalnessFactor );
	material.specularF90 = 1.0;
#endif
#ifdef USE_CLEARCOAT
	material.clearcoat = clearcoat;
	material.clearcoatRoughness = clearcoatRoughness;
	material.clearcoatF0 = vec3( 0.04 );
	material.clearcoatF90 = 1.0;
	#ifdef USE_CLEARCOATMAP
		material.clearcoat *= texture2D( clearcoatMap, vClearcoatMapUv ).x;
	#endif
	#ifdef USE_CLEARCOAT_ROUGHNESSMAP
		material.clearcoatRoughness *= texture2D( clearcoatRoughnessMap, vClearcoatRoughnessMapUv ).y;
	#endif
	material.clearcoat = saturate( material.clearcoat );	material.clearcoatRoughness = max( material.clearcoatRoughness, 0.0525 );
	material.clearcoatRoughness += geometryRoughness;
	material.clearcoatRoughness = min( material.clearcoatRoughness, 1.0 );
#endif
#ifdef USE_DISPERSION
	material.dispersion = dispersion;
#endif
#ifdef USE_IRIDESCENCE
	material.iridescence = iridescence;
	material.iridescenceIOR = iridescenceIOR;
	#ifdef USE_IRIDESCENCEMAP
		material.iridescence *= texture2D( iridescenceMap, vIridescenceMapUv ).r;
	#endif
	#ifdef USE_IRIDESCENCE_THICKNESSMAP
		material.iridescenceThickness = (iridescenceThicknessMaximum - iridescenceThicknessMinimum) * texture2D( iridescenceThicknessMap, vIridescenceThicknessMapUv ).g + iridescenceThicknessMinimum;
	#else
		material.iridescenceThickness = iridescenceThicknessMaximum;
	#endif
#endif
#ifdef USE_SHEEN
	material.sheenColor = sheenColor;
	#ifdef USE_SHEEN_COLORMAP
		material.sheenColor *= texture2D( sheenColorMap, vSheenColorMapUv ).rgb;
	#endif
	material.sheenRoughness = clamp( sheenRoughness, 0.0001, 1.0 );
	#ifdef USE_SHEEN_ROUGHNESSMAP
		material.sheenRoughness *= texture2D( sheenRoughnessMap, vSheenRoughnessMapUv ).a;
	#endif
#endif
#ifdef USE_ANISOTROPY
	#ifdef USE_ANISOTROPYMAP
		mat2 anisotropyMat = mat2( anisotropyVector.x, anisotropyVector.y, - anisotropyVector.y, anisotropyVector.x );
		vec3 anisotropyPolar = texture2D( anisotropyMap, vAnisotropyMapUv ).rgb;
		vec2 anisotropyV = anisotropyMat * normalize( 2.0 * anisotropyPolar.rg - vec2( 1.0 ) ) * anisotropyPolar.b;
	#else
		vec2 anisotropyV = anisotropyVector;
	#endif
	material.anisotropy = length( anisotropyV );
	if( material.anisotropy == 0.0 ) {
		anisotropyV = vec2( 1.0, 0.0 );
	} else {
		anisotropyV /= material.anisotropy;
		material.anisotropy = saturate( material.anisotropy );
	}
	material.alphaT = mix( pow2( material.roughness ), 1.0, pow2( material.anisotropy ) );
	material.anisotropyT = tbn[ 0 ] * anisotropyV.x + tbn[ 1 ] * anisotropyV.y;
	material.anisotropyB = tbn[ 1 ] * anisotropyV.x - tbn[ 0 ] * anisotropyV.y;
#endif`,lights_physical_pars_fragment:`uniform sampler2D dfgLUT;
struct PhysicalMaterial {
	vec3 diffuseColor;
	vec3 diffuseContribution;
	vec3 specularColor;
	vec3 specularColorBlended;
	float roughness;
	float metalness;
	float specularF90;
	float dispersion;
	#ifdef USE_CLEARCOAT
		float clearcoat;
		float clearcoatRoughness;
		vec3 clearcoatF0;
		float clearcoatF90;
	#endif
	#ifdef USE_IRIDESCENCE
		float iridescence;
		float iridescenceIOR;
		float iridescenceThickness;
		vec3 iridescenceFresnel;
		vec3 iridescenceF0;
		vec3 iridescenceFresnelDielectric;
		vec3 iridescenceFresnelMetallic;
	#endif
	#ifdef USE_SHEEN
		vec3 sheenColor;
		float sheenRoughness;
	#endif
	#ifdef IOR
		float ior;
	#endif
	#ifdef USE_TRANSMISSION
		float transmission;
		float transmissionAlpha;
		float thickness;
		float attenuationDistance;
		vec3 attenuationColor;
	#endif
	#ifdef USE_ANISOTROPY
		float anisotropy;
		float alphaT;
		vec3 anisotropyT;
		vec3 anisotropyB;
	#endif
};
vec3 clearcoatSpecularDirect = vec3( 0.0 );
vec3 clearcoatSpecularIndirect = vec3( 0.0 );
vec3 sheenSpecularDirect = vec3( 0.0 );
vec3 sheenSpecularIndirect = vec3(0.0 );
vec3 Schlick_to_F0( const in vec3 f, const in float f90, const in float dotVH ) {
    float x = clamp( 1.0 - dotVH, 0.0, 1.0 );
    float x2 = x * x;
    float x5 = clamp( x * x2 * x2, 0.0, 0.9999 );
    return ( f - vec3( f90 ) * x5 ) / ( 1.0 - x5 );
}
float V_GGX_SmithCorrelated( const in float alpha, const in float dotNL, const in float dotNV ) {
	float a2 = pow2( alpha );
	float gv = dotNL * sqrt( a2 + ( 1.0 - a2 ) * pow2( dotNV ) );
	float gl = dotNV * sqrt( a2 + ( 1.0 - a2 ) * pow2( dotNL ) );
	return 0.5 / max( gv + gl, EPSILON );
}
float D_GGX( const in float alpha, const in float dotNH ) {
	float a2 = pow2( alpha );
	float denom = pow2( dotNH ) * ( a2 - 1.0 ) + 1.0;
	return RECIPROCAL_PI * a2 / pow2( denom );
}
#ifdef USE_ANISOTROPY
	float V_GGX_SmithCorrelated_Anisotropic( const in float alphaT, const in float alphaB, const in float dotTV, const in float dotBV, const in float dotTL, const in float dotBL, const in float dotNV, const in float dotNL ) {
		float gv = dotNL * length( vec3( alphaT * dotTV, alphaB * dotBV, dotNV ) );
		float gl = dotNV * length( vec3( alphaT * dotTL, alphaB * dotBL, dotNL ) );
		float v = 0.5 / ( gv + gl );
		return v;
	}
	float D_GGX_Anisotropic( const in float alphaT, const in float alphaB, const in float dotNH, const in float dotTH, const in float dotBH ) {
		float a2 = alphaT * alphaB;
		highp vec3 v = vec3( alphaB * dotTH, alphaT * dotBH, a2 * dotNH );
		highp float v2 = dot( v, v );
		float w2 = a2 / v2;
		return RECIPROCAL_PI * a2 * pow2 ( w2 );
	}
#endif
#ifdef USE_CLEARCOAT
	vec3 BRDF_GGX_Clearcoat( const in vec3 lightDir, const in vec3 viewDir, const in vec3 normal, const in PhysicalMaterial material) {
		vec3 f0 = material.clearcoatF0;
		float f90 = material.clearcoatF90;
		float roughness = material.clearcoatRoughness;
		float alpha = pow2( roughness );
		vec3 halfDir = normalize( lightDir + viewDir );
		float dotNL = saturate( dot( normal, lightDir ) );
		float dotNV = saturate( dot( normal, viewDir ) );
		float dotNH = saturate( dot( normal, halfDir ) );
		float dotVH = saturate( dot( viewDir, halfDir ) );
		vec3 F = F_Schlick( f0, f90, dotVH );
		float V = V_GGX_SmithCorrelated( alpha, dotNL, dotNV );
		float D = D_GGX( alpha, dotNH );
		return F * ( V * D );
	}
#endif
vec3 BRDF_GGX( const in vec3 lightDir, const in vec3 viewDir, const in vec3 normal, const in PhysicalMaterial material ) {
	vec3 f0 = material.specularColorBlended;
	float f90 = material.specularF90;
	float roughness = material.roughness;
	float alpha = pow2( roughness );
	vec3 halfDir = normalize( lightDir + viewDir );
	float dotNL = saturate( dot( normal, lightDir ) );
	float dotNV = saturate( dot( normal, viewDir ) );
	float dotNH = saturate( dot( normal, halfDir ) );
	float dotVH = saturate( dot( viewDir, halfDir ) );
	vec3 F = F_Schlick( f0, f90, dotVH );
	#ifdef USE_IRIDESCENCE
		F = mix( F, material.iridescenceFresnel, material.iridescence );
	#endif
	#ifdef USE_ANISOTROPY
		float dotTL = dot( material.anisotropyT, lightDir );
		float dotTV = dot( material.anisotropyT, viewDir );
		float dotTH = dot( material.anisotropyT, halfDir );
		float dotBL = dot( material.anisotropyB, lightDir );
		float dotBV = dot( material.anisotropyB, viewDir );
		float dotBH = dot( material.anisotropyB, halfDir );
		float V = V_GGX_SmithCorrelated_Anisotropic( material.alphaT, alpha, dotTV, dotBV, dotTL, dotBL, dotNV, dotNL );
		float D = D_GGX_Anisotropic( material.alphaT, alpha, dotNH, dotTH, dotBH );
	#else
		float V = V_GGX_SmithCorrelated( alpha, dotNL, dotNV );
		float D = D_GGX( alpha, dotNH );
	#endif
	return F * ( V * D );
}
vec2 LTC_Uv( const in vec3 N, const in vec3 V, const in float roughness ) {
	const float LUT_SIZE = 64.0;
	const float LUT_SCALE = ( LUT_SIZE - 1.0 ) / LUT_SIZE;
	const float LUT_BIAS = 0.5 / LUT_SIZE;
	float dotNV = saturate( dot( N, V ) );
	vec2 uv = vec2( roughness, sqrt( 1.0 - dotNV ) );
	uv = uv * LUT_SCALE + LUT_BIAS;
	return uv;
}
float LTC_ClippedSphereFormFactor( const in vec3 f ) {
	float l = length( f );
	return max( ( l * l + f.z ) / ( l + 1.0 ), 0.0 );
}
vec3 LTC_EdgeVectorFormFactor( const in vec3 v1, const in vec3 v2 ) {
	float x = dot( v1, v2 );
	float y = abs( x );
	float a = 0.8543985 + ( 0.4965155 + 0.0145206 * y ) * y;
	float b = 3.4175940 + ( 4.1616724 + y ) * y;
	float v = a / b;
	float theta_sintheta = ( x > 0.0 ) ? v : 0.5 * inversesqrt( max( 1.0 - x * x, 1e-7 ) ) - v;
	return cross( v1, v2 ) * theta_sintheta;
}
vec3 LTC_Evaluate( const in vec3 N, const in vec3 V, const in vec3 P, const in mat3 mInv, const in vec3 rectCoords[ 4 ] ) {
	vec3 v1 = rectCoords[ 1 ] - rectCoords[ 0 ];
	vec3 v2 = rectCoords[ 3 ] - rectCoords[ 0 ];
	vec3 lightNormal = cross( v1, v2 );
	if( dot( lightNormal, P - rectCoords[ 0 ] ) < 0.0 ) return vec3( 0.0 );
	vec3 T1, T2;
	T1 = normalize( V - N * dot( V, N ) );
	T2 = - cross( N, T1 );
	mat3 mat = mInv * transpose( mat3( T1, T2, N ) );
	vec3 coords[ 4 ];
	coords[ 0 ] = mat * ( rectCoords[ 0 ] - P );
	coords[ 1 ] = mat * ( rectCoords[ 1 ] - P );
	coords[ 2 ] = mat * ( rectCoords[ 2 ] - P );
	coords[ 3 ] = mat * ( rectCoords[ 3 ] - P );
	coords[ 0 ] = normalize( coords[ 0 ] );
	coords[ 1 ] = normalize( coords[ 1 ] );
	coords[ 2 ] = normalize( coords[ 2 ] );
	coords[ 3 ] = normalize( coords[ 3 ] );
	vec3 vectorFormFactor = vec3( 0.0 );
	vectorFormFactor += LTC_EdgeVectorFormFactor( coords[ 0 ], coords[ 1 ] );
	vectorFormFactor += LTC_EdgeVectorFormFactor( coords[ 1 ], coords[ 2 ] );
	vectorFormFactor += LTC_EdgeVectorFormFactor( coords[ 2 ], coords[ 3 ] );
	vectorFormFactor += LTC_EdgeVectorFormFactor( coords[ 3 ], coords[ 0 ] );
	float result = LTC_ClippedSphereFormFactor( vectorFormFactor );
	return vec3( result );
}
#if defined( USE_SHEEN )
float D_Charlie( float roughness, float dotNH ) {
	float alpha = pow2( roughness );
	float invAlpha = 1.0 / alpha;
	float cos2h = dotNH * dotNH;
	float sin2h = max( 1.0 - cos2h, 0.0078125 );
	return ( 2.0 + invAlpha ) * pow( sin2h, invAlpha * 0.5 ) / ( 2.0 * PI );
}
float V_Neubelt( float dotNV, float dotNL ) {
	return saturate( 1.0 / ( 4.0 * ( dotNL + dotNV - dotNL * dotNV ) ) );
}
vec3 BRDF_Sheen( const in vec3 lightDir, const in vec3 viewDir, const in vec3 normal, vec3 sheenColor, const in float sheenRoughness ) {
	vec3 halfDir = normalize( lightDir + viewDir );
	float dotNL = saturate( dot( normal, lightDir ) );
	float dotNV = saturate( dot( normal, viewDir ) );
	float dotNH = saturate( dot( normal, halfDir ) );
	float D = D_Charlie( sheenRoughness, dotNH );
	float V = V_Neubelt( dotNV, dotNL );
	return sheenColor * ( D * V );
}
#endif
float IBLSheenBRDF( const in vec3 normal, const in vec3 viewDir, const in float roughness ) {
	float dotNV = saturate( dot( normal, viewDir ) );
	float r2 = roughness * roughness;
	float rInv = 1.0 / ( roughness + 0.1 );
	float a = -1.9362 + 1.0678 * roughness + 0.4573 * r2 - 0.8469 * rInv;
	float b = -0.6014 + 0.5538 * roughness - 0.4670 * r2 - 0.1255 * rInv;
	float DG = exp( a * dotNV + b );
	return saturate( DG );
}
vec3 EnvironmentBRDF( const in vec3 normal, const in vec3 viewDir, const in vec3 specularColor, const in float specularF90, const in float roughness ) {
	float dotNV = saturate( dot( normal, viewDir ) );
	vec2 fab = texture2D( dfgLUT, vec2( roughness, dotNV ) ).rg;
	return specularColor * fab.x + specularF90 * fab.y;
}
#ifdef USE_IRIDESCENCE
void computeMultiscatteringIridescence( const in vec3 normal, const in vec3 viewDir, const in vec3 specularColor, const in float specularF90, const in float iridescence, const in vec3 iridescenceF0, const in float roughness, inout vec3 singleScatter, inout vec3 multiScatter ) {
#else
void computeMultiscattering( const in vec3 normal, const in vec3 viewDir, const in vec3 specularColor, const in float specularF90, const in float roughness, inout vec3 singleScatter, inout vec3 multiScatter ) {
#endif
	float dotNV = saturate( dot( normal, viewDir ) );
	vec2 fab = texture2D( dfgLUT, vec2( roughness, dotNV ) ).rg;
	#ifdef USE_IRIDESCENCE
		vec3 Fr = mix( specularColor, iridescenceF0, iridescence );
	#else
		vec3 Fr = specularColor;
	#endif
	vec3 FssEss = Fr * fab.x + specularF90 * fab.y;
	float Ess = fab.x + fab.y;
	float Ems = 1.0 - Ess;
	vec3 Favg = Fr + ( 1.0 - Fr ) * 0.047619;	vec3 Fms = FssEss * Favg / ( 1.0 - Ems * Favg );
	singleScatter += FssEss;
	multiScatter += Fms * Ems;
}
vec3 BRDF_GGX_Multiscatter( const in vec3 lightDir, const in vec3 viewDir, const in vec3 normal, const in PhysicalMaterial material ) {
	vec3 singleScatter = BRDF_GGX( lightDir, viewDir, normal, material );
	float dotNL = saturate( dot( normal, lightDir ) );
	float dotNV = saturate( dot( normal, viewDir ) );
	vec2 dfgV = texture2D( dfgLUT, vec2( material.roughness, dotNV ) ).rg;
	vec2 dfgL = texture2D( dfgLUT, vec2( material.roughness, dotNL ) ).rg;
	vec3 FssEss_V = material.specularColorBlended * dfgV.x + material.specularF90 * dfgV.y;
	vec3 FssEss_L = material.specularColorBlended * dfgL.x + material.specularF90 * dfgL.y;
	float Ess_V = dfgV.x + dfgV.y;
	float Ess_L = dfgL.x + dfgL.y;
	float Ems_V = 1.0 - Ess_V;
	float Ems_L = 1.0 - Ess_L;
	vec3 Favg = material.specularColorBlended + ( 1.0 - material.specularColorBlended ) * 0.047619;
	vec3 Fms = FssEss_V * FssEss_L * Favg / ( 1.0 - Ems_V * Ems_L * Favg + EPSILON );
	float compensationFactor = Ems_V * Ems_L;
	vec3 multiScatter = Fms * compensationFactor;
	return singleScatter + multiScatter;
}
#if NUM_RECT_AREA_LIGHTS > 0
	void RE_Direct_RectArea_Physical( const in RectAreaLight rectAreaLight, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in PhysicalMaterial material, inout ReflectedLight reflectedLight ) {
		vec3 normal = geometryNormal;
		vec3 viewDir = geometryViewDir;
		vec3 position = geometryPosition;
		vec3 lightPos = rectAreaLight.position;
		vec3 halfWidth = rectAreaLight.halfWidth;
		vec3 halfHeight = rectAreaLight.halfHeight;
		vec3 lightColor = rectAreaLight.color;
		float roughness = material.roughness;
		vec3 rectCoords[ 4 ];
		rectCoords[ 0 ] = lightPos + halfWidth - halfHeight;		rectCoords[ 1 ] = lightPos - halfWidth - halfHeight;
		rectCoords[ 2 ] = lightPos - halfWidth + halfHeight;
		rectCoords[ 3 ] = lightPos + halfWidth + halfHeight;
		vec2 uv = LTC_Uv( normal, viewDir, roughness );
		vec4 t1 = texture2D( ltc_1, uv );
		vec4 t2 = texture2D( ltc_2, uv );
		mat3 mInv = mat3(
			vec3( t1.x, 0, t1.y ),
			vec3(    0, 1,    0 ),
			vec3( t1.z, 0, t1.w )
		);
		vec3 fresnel = ( material.specularColorBlended * t2.x + ( material.specularF90 - material.specularColorBlended ) * t2.y );
		reflectedLight.directSpecular += lightColor * fresnel * LTC_Evaluate( normal, viewDir, position, mInv, rectCoords );
		reflectedLight.directDiffuse += lightColor * material.diffuseContribution * LTC_Evaluate( normal, viewDir, position, mat3( 1.0 ), rectCoords );
		#ifdef USE_CLEARCOAT
			vec3 Ncc = geometryClearcoatNormal;
			vec2 uvClearcoat = LTC_Uv( Ncc, viewDir, material.clearcoatRoughness );
			vec4 t1Clearcoat = texture2D( ltc_1, uvClearcoat );
			vec4 t2Clearcoat = texture2D( ltc_2, uvClearcoat );
			mat3 mInvClearcoat = mat3(
				vec3( t1Clearcoat.x, 0, t1Clearcoat.y ),
				vec3(             0, 1,             0 ),
				vec3( t1Clearcoat.z, 0, t1Clearcoat.w )
			);
			vec3 fresnelClearcoat = material.clearcoatF0 * t2Clearcoat.x + ( material.clearcoatF90 - material.clearcoatF0 ) * t2Clearcoat.y;
			clearcoatSpecularDirect += lightColor * fresnelClearcoat * LTC_Evaluate( Ncc, viewDir, position, mInvClearcoat, rectCoords );
		#endif
	}
#endif
void RE_Direct_Physical( const in IncidentLight directLight, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in PhysicalMaterial material, inout ReflectedLight reflectedLight ) {
	float dotNL = saturate( dot( geometryNormal, directLight.direction ) );
	vec3 irradiance = dotNL * directLight.color;
	#ifdef USE_CLEARCOAT
		float dotNLcc = saturate( dot( geometryClearcoatNormal, directLight.direction ) );
		vec3 ccIrradiance = dotNLcc * directLight.color;
		clearcoatSpecularDirect += ccIrradiance * BRDF_GGX_Clearcoat( directLight.direction, geometryViewDir, geometryClearcoatNormal, material );
	#endif
	#ifdef USE_SHEEN
 
 		sheenSpecularDirect += irradiance * BRDF_Sheen( directLight.direction, geometryViewDir, geometryNormal, material.sheenColor, material.sheenRoughness );
 
 		float sheenAlbedoV = IBLSheenBRDF( geometryNormal, geometryViewDir, material.sheenRoughness );
 		float sheenAlbedoL = IBLSheenBRDF( geometryNormal, directLight.direction, material.sheenRoughness );
 
 		float sheenEnergyComp = 1.0 - max3( material.sheenColor ) * max( sheenAlbedoV, sheenAlbedoL );
 
 		irradiance *= sheenEnergyComp;
 
 	#endif
	reflectedLight.directSpecular += irradiance * BRDF_GGX_Multiscatter( directLight.direction, geometryViewDir, geometryNormal, material );
	reflectedLight.directDiffuse += irradiance * BRDF_Lambert( material.diffuseContribution );
}
void RE_IndirectDiffuse_Physical( const in vec3 irradiance, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in PhysicalMaterial material, inout ReflectedLight reflectedLight ) {
	vec3 diffuse = irradiance * BRDF_Lambert( material.diffuseContribution );
	#ifdef USE_SHEEN
		float sheenAlbedo = IBLSheenBRDF( geometryNormal, geometryViewDir, material.sheenRoughness );
		float sheenEnergyComp = 1.0 - max3( material.sheenColor ) * sheenAlbedo;
		diffuse *= sheenEnergyComp;
	#endif
	reflectedLight.indirectDiffuse += diffuse;
}
void RE_IndirectSpecular_Physical( const in vec3 radiance, const in vec3 irradiance, const in vec3 clearcoatRadiance, const in vec3 geometryPosition, const in vec3 geometryNormal, const in vec3 geometryViewDir, const in vec3 geometryClearcoatNormal, const in PhysicalMaterial material, inout ReflectedLight reflectedLight) {
	#ifdef USE_CLEARCOAT
		clearcoatSpecularIndirect += clearcoatRadiance * EnvironmentBRDF( geometryClearcoatNormal, geometryViewDir, material.clearcoatF0, material.clearcoatF90, material.clearcoatRoughness );
	#endif
	#ifdef USE_SHEEN
		sheenSpecularIndirect += irradiance * material.sheenColor * IBLSheenBRDF( geometryNormal, geometryViewDir, material.sheenRoughness ) * RECIPROCAL_PI;
 	#endif
	vec3 singleScatteringDielectric = vec3( 0.0 );
	vec3 multiScatteringDielectric = vec3( 0.0 );
	vec3 singleScatteringMetallic = vec3( 0.0 );
	vec3 multiScatteringMetallic = vec3( 0.0 );
	#ifdef USE_IRIDESCENCE
		computeMultiscatteringIridescence( geometryNormal, geometryViewDir, material.specularColor, material.specularF90, material.iridescence, material.iridescenceFresnelDielectric, material.roughness, singleScatteringDielectric, multiScatteringDielectric );
		computeMultiscatteringIridescence( geometryNormal, geometryViewDir, material.diffuseColor, material.specularF90, material.iridescence, material.iridescenceFresnelMetallic, material.roughness, singleScatteringMetallic, multiScatteringMetallic );
	#else
		computeMultiscattering( geometryNormal, geometryViewDir, material.specularColor, material.specularF90, material.roughness, singleScatteringDielectric, multiScatteringDielectric );
		computeMultiscattering( geometryNormal, geometryViewDir, material.diffuseColor, material.specularF90, material.roughness, singleScatteringMetallic, multiScatteringMetallic );
	#endif
	vec3 singleScattering = mix( singleScatteringDielectric, singleScatteringMetallic, material.metalness );
	vec3 multiScattering = mix( multiScatteringDielectric, multiScatteringMetallic, material.metalness );
	vec3 totalScatteringDielectric = singleScatteringDielectric + multiScatteringDielectric;
	vec3 diffuse = material.diffuseContribution * ( 1.0 - totalScatteringDielectric );
	vec3 cosineWeightedIrradiance = irradiance * RECIPROCAL_PI;
	vec3 indirectSpecular = radiance * singleScattering;
	indirectSpecular += multiScattering * cosineWeightedIrradiance;
	vec3 indirectDiffuse = diffuse * cosineWeightedIrradiance;
	#ifdef USE_SHEEN
		float sheenAlbedo = IBLSheenBRDF( geometryNormal, geometryViewDir, material.sheenRoughness );
		float sheenEnergyComp = 1.0 - max3( material.sheenColor ) * sheenAlbedo;
		indirectSpecular *= sheenEnergyComp;
		indirectDiffuse *= sheenEnergyComp;
	#endif
	reflectedLight.indirectSpecular += indirectSpecular;
	reflectedLight.indirectDiffuse += indirectDiffuse;
}
#define RE_Direct				RE_Direct_Physical
#define RE_Direct_RectArea		RE_Direct_RectArea_Physical
#define RE_IndirectDiffuse		RE_IndirectDiffuse_Physical
#define RE_IndirectSpecular		RE_IndirectSpecular_Physical
float computeSpecularOcclusion( const in float dotNV, const in float ambientOcclusion, const in float roughness ) {
	return saturate( pow( dotNV + ambientOcclusion, exp2( - 16.0 * roughness - 1.0 ) ) - 1.0 + ambientOcclusion );
}`,lights_fragment_begin:`
vec3 geometryPosition = - vViewPosition;
vec3 geometryNormal = normal;
vec3 geometryViewDir = ( isOrthographic ) ? vec3( 0, 0, 1 ) : normalize( vViewPosition );
vec3 geometryClearcoatNormal = vec3( 0.0 );
#ifdef USE_CLEARCOAT
	geometryClearcoatNormal = clearcoatNormal;
#endif
#ifdef USE_IRIDESCENCE
	float dotNVi = saturate( dot( normal, geometryViewDir ) );
	if ( material.iridescenceThickness == 0.0 ) {
		material.iridescence = 0.0;
	} else {
		material.iridescence = saturate( material.iridescence );
	}
	if ( material.iridescence > 0.0 ) {
		material.iridescenceFresnelDielectric = evalIridescence( 1.0, material.iridescenceIOR, dotNVi, material.iridescenceThickness, material.specularColor );
		material.iridescenceFresnelMetallic = evalIridescence( 1.0, material.iridescenceIOR, dotNVi, material.iridescenceThickness, material.diffuseColor );
		material.iridescenceFresnel = mix( material.iridescenceFresnelDielectric, material.iridescenceFresnelMetallic, material.metalness );
		material.iridescenceF0 = Schlick_to_F0( material.iridescenceFresnel, 1.0, dotNVi );
	}
#endif
IncidentLight directLight;
#if ( NUM_POINT_LIGHTS > 0 ) && defined( RE_Direct )
	PointLight pointLight;
	#if defined( USE_SHADOWMAP ) && NUM_POINT_LIGHT_SHADOWS > 0
	PointLightShadow pointLightShadow;
	#endif
	#pragma unroll_loop_start
	for ( int i = 0; i < NUM_POINT_LIGHTS; i ++ ) {
		pointLight = pointLights[ i ];
		getPointLightInfo( pointLight, geometryPosition, directLight );
		#if defined( USE_SHADOWMAP ) && ( UNROLLED_LOOP_INDEX < NUM_POINT_LIGHT_SHADOWS ) && ( defined( SHADOWMAP_TYPE_PCF ) || defined( SHADOWMAP_TYPE_BASIC ) )
		pointLightShadow = pointLightShadows[ i ];
		directLight.color *= ( directLight.visible && receiveShadow ) ? getPointShadow( pointShadowMap[ i ], pointLightShadow.shadowMapSize, pointLightShadow.shadowIntensity, pointLightShadow.shadowBias, pointLightShadow.shadowRadius, vPointShadowCoord[ i ], pointLightShadow.shadowCameraNear, pointLightShadow.shadowCameraFar ) : 1.0;
		#endif
		RE_Direct( directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );
	}
	#pragma unroll_loop_end
#endif
#if ( NUM_SPOT_LIGHTS > 0 ) && defined( RE_Direct )
	SpotLight spotLight;
	vec4 spotColor;
	vec3 spotLightCoord;
	bool inSpotLightMap;
	#if defined( USE_SHADOWMAP ) && NUM_SPOT_LIGHT_SHADOWS > 0
	SpotLightShadow spotLightShadow;
	#endif
	#pragma unroll_loop_start
	for ( int i = 0; i < NUM_SPOT_LIGHTS; i ++ ) {
		spotLight = spotLights[ i ];
		getSpotLightInfo( spotLight, geometryPosition, directLight );
		#if ( UNROLLED_LOOP_INDEX < NUM_SPOT_LIGHT_SHADOWS_WITH_MAPS )
		#define SPOT_LIGHT_MAP_INDEX UNROLLED_LOOP_INDEX
		#elif ( UNROLLED_LOOP_INDEX < NUM_SPOT_LIGHT_SHADOWS )
		#define SPOT_LIGHT_MAP_INDEX NUM_SPOT_LIGHT_MAPS
		#else
		#define SPOT_LIGHT_MAP_INDEX ( UNROLLED_LOOP_INDEX - NUM_SPOT_LIGHT_SHADOWS + NUM_SPOT_LIGHT_SHADOWS_WITH_MAPS )
		#endif
		#if ( SPOT_LIGHT_MAP_INDEX < NUM_SPOT_LIGHT_MAPS )
			spotLightCoord = vSpotLightCoord[ i ].xyz / vSpotLightCoord[ i ].w;
			inSpotLightMap = all( lessThan( abs( spotLightCoord * 2. - 1. ), vec3( 1.0 ) ) );
			spotColor = texture2D( spotLightMap[ SPOT_LIGHT_MAP_INDEX ], spotLightCoord.xy );
			directLight.color = inSpotLightMap ? directLight.color * spotColor.rgb : directLight.color;
		#endif
		#undef SPOT_LIGHT_MAP_INDEX
		#if defined( USE_SHADOWMAP ) && ( UNROLLED_LOOP_INDEX < NUM_SPOT_LIGHT_SHADOWS )
		spotLightShadow = spotLightShadows[ i ];
		directLight.color *= ( directLight.visible && receiveShadow ) ? getShadow( spotShadowMap[ i ], spotLightShadow.shadowMapSize, spotLightShadow.shadowIntensity, spotLightShadow.shadowBias, spotLightShadow.shadowRadius, vSpotLightCoord[ i ] ) : 1.0;
		#endif
		RE_Direct( directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );
	}
	#pragma unroll_loop_end
#endif
#if ( NUM_DIR_LIGHTS > 0 ) && defined( RE_Direct )
	DirectionalLight directionalLight;
	#if defined( USE_SHADOWMAP ) && NUM_DIR_LIGHT_SHADOWS > 0
	DirectionalLightShadow directionalLightShadow;
	#endif
	#pragma unroll_loop_start
	for ( int i = 0; i < NUM_DIR_LIGHTS; i ++ ) {
		directionalLight = directionalLights[ i ];
		getDirectionalLightInfo( directionalLight, directLight );
		#if defined( USE_SHADOWMAP ) && ( UNROLLED_LOOP_INDEX < NUM_DIR_LIGHT_SHADOWS )
		directionalLightShadow = directionalLightShadows[ i ];
		directLight.color *= ( directLight.visible && receiveShadow ) ? getShadow( directionalShadowMap[ i ], directionalLightShadow.shadowMapSize, directionalLightShadow.shadowIntensity, directionalLightShadow.shadowBias, directionalLightShadow.shadowRadius, vDirectionalShadowCoord[ i ] ) : 1.0;
		#endif
		RE_Direct( directLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );
	}
	#pragma unroll_loop_end
#endif
#if ( NUM_RECT_AREA_LIGHTS > 0 ) && defined( RE_Direct_RectArea )
	RectAreaLight rectAreaLight;
	#pragma unroll_loop_start
	for ( int i = 0; i < NUM_RECT_AREA_LIGHTS; i ++ ) {
		rectAreaLight = rectAreaLights[ i ];
		RE_Direct_RectArea( rectAreaLight, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );
	}
	#pragma unroll_loop_end
#endif
#if defined( RE_IndirectDiffuse )
	vec3 iblIrradiance = vec3( 0.0 );
	vec3 irradiance = getAmbientLightIrradiance( ambientLightColor );
	#if defined( USE_LIGHT_PROBES )
		irradiance += getLightProbeIrradiance( lightProbe, geometryNormal );
	#endif
	#if ( NUM_HEMI_LIGHTS > 0 )
		#pragma unroll_loop_start
		for ( int i = 0; i < NUM_HEMI_LIGHTS; i ++ ) {
			irradiance += getHemisphereLightIrradiance( hemisphereLights[ i ], geometryNormal );
		}
		#pragma unroll_loop_end
	#endif
#endif
#if defined( RE_IndirectSpecular )
	vec3 radiance = vec3( 0.0 );
	vec3 clearcoatRadiance = vec3( 0.0 );
#endif`,lights_fragment_maps:`#if defined( RE_IndirectDiffuse )
	#ifdef USE_LIGHTMAP
		vec4 lightMapTexel = texture2D( lightMap, vLightMapUv );
		vec3 lightMapIrradiance = lightMapTexel.rgb * lightMapIntensity;
		irradiance += lightMapIrradiance;
	#endif
	#if defined( USE_ENVMAP ) && defined( ENVMAP_TYPE_CUBE_UV )
		#if defined( STANDARD ) || defined( LAMBERT ) || defined( PHONG )
			iblIrradiance += getIBLIrradiance( geometryNormal );
		#endif
	#endif
#endif
#if defined( USE_ENVMAP ) && defined( RE_IndirectSpecular )
	#ifdef USE_ANISOTROPY
		radiance += getIBLAnisotropyRadiance( geometryViewDir, geometryNormal, material.roughness, material.anisotropyB, material.anisotropy );
	#else
		radiance += getIBLRadiance( geometryViewDir, geometryNormal, material.roughness );
	#endif
	#ifdef USE_CLEARCOAT
		clearcoatRadiance += getIBLRadiance( geometryViewDir, geometryClearcoatNormal, material.clearcoatRoughness );
	#endif
#endif`,lights_fragment_end:`#if defined( RE_IndirectDiffuse )
	#if defined( LAMBERT ) || defined( PHONG )
		irradiance += iblIrradiance;
	#endif
	RE_IndirectDiffuse( irradiance, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );
#endif
#if defined( RE_IndirectSpecular )
	RE_IndirectSpecular( radiance, iblIrradiance, clearcoatRadiance, geometryPosition, geometryNormal, geometryViewDir, geometryClearcoatNormal, material, reflectedLight );
#endif`,logdepthbuf_fragment:`#if defined( USE_LOGARITHMIC_DEPTH_BUFFER )
	gl_FragDepth = vIsPerspective == 0.0 ? gl_FragCoord.z : log2( vFragDepth ) * logDepthBufFC * 0.5;
#endif`,logdepthbuf_pars_fragment:`#if defined( USE_LOGARITHMIC_DEPTH_BUFFER )
	uniform float logDepthBufFC;
	varying float vFragDepth;
	varying float vIsPerspective;
#endif`,logdepthbuf_pars_vertex:`#ifdef USE_LOGARITHMIC_DEPTH_BUFFER
	varying float vFragDepth;
	varying float vIsPerspective;
#endif`,logdepthbuf_vertex:`#ifdef USE_LOGARITHMIC_DEPTH_BUFFER
	vFragDepth = 1.0 + gl_Position.w;
	vIsPerspective = float( isPerspectiveMatrix( projectionMatrix ) );
#endif`,map_fragment:`#ifdef USE_MAP
	vec4 sampledDiffuseColor = texture2D( map, vMapUv );
	#ifdef DECODE_VIDEO_TEXTURE
		sampledDiffuseColor = sRGBTransferEOTF( sampledDiffuseColor );
	#endif
	diffuseColor *= sampledDiffuseColor;
#endif`,map_pars_fragment:`#ifdef USE_MAP
	uniform sampler2D map;
#endif`,map_particle_fragment:`#if defined( USE_MAP ) || defined( USE_ALPHAMAP )
	#if defined( USE_POINTS_UV )
		vec2 uv = vUv;
	#else
		vec2 uv = ( uvTransform * vec3( gl_PointCoord.x, 1.0 - gl_PointCoord.y, 1 ) ).xy;
	#endif
#endif
#ifdef USE_MAP
	diffuseColor *= texture2D( map, uv );
#endif
#ifdef USE_ALPHAMAP
	diffuseColor.a *= texture2D( alphaMap, uv ).g;
#endif`,map_particle_pars_fragment:`#if defined( USE_POINTS_UV )
	varying vec2 vUv;
#else
	#if defined( USE_MAP ) || defined( USE_ALPHAMAP )
		uniform mat3 uvTransform;
	#endif
#endif
#ifdef USE_MAP
	uniform sampler2D map;
#endif
#ifdef USE_ALPHAMAP
	uniform sampler2D alphaMap;
#endif`,metalnessmap_fragment:`float metalnessFactor = metalness;
#ifdef USE_METALNESSMAP
	vec4 texelMetalness = texture2D( metalnessMap, vMetalnessMapUv );
	metalnessFactor *= texelMetalness.b;
#endif`,metalnessmap_pars_fragment:`#ifdef USE_METALNESSMAP
	uniform sampler2D metalnessMap;
#endif`,morphinstance_vertex:`#ifdef USE_INSTANCING_MORPH
	float morphTargetInfluences[ MORPHTARGETS_COUNT ];
	float morphTargetBaseInfluence = texelFetch( morphTexture, ivec2( 0, gl_InstanceID ), 0 ).r;
	for ( int i = 0; i < MORPHTARGETS_COUNT; i ++ ) {
		morphTargetInfluences[i] =  texelFetch( morphTexture, ivec2( i + 1, gl_InstanceID ), 0 ).r;
	}
#endif`,morphcolor_vertex:`#if defined( USE_MORPHCOLORS )
	vColor *= morphTargetBaseInfluence;
	for ( int i = 0; i < MORPHTARGETS_COUNT; i ++ ) {
		#if defined( USE_COLOR_ALPHA )
			if ( morphTargetInfluences[ i ] != 0.0 ) vColor += getMorph( gl_VertexID, i, 2 ) * morphTargetInfluences[ i ];
		#elif defined( USE_COLOR )
			if ( morphTargetInfluences[ i ] != 0.0 ) vColor += getMorph( gl_VertexID, i, 2 ).rgb * morphTargetInfluences[ i ];
		#endif
	}
#endif`,morphnormal_vertex:`#ifdef USE_MORPHNORMALS
	objectNormal *= morphTargetBaseInfluence;
	for ( int i = 0; i < MORPHTARGETS_COUNT; i ++ ) {
		if ( morphTargetInfluences[ i ] != 0.0 ) objectNormal += getMorph( gl_VertexID, i, 1 ).xyz * morphTargetInfluences[ i ];
	}
#endif`,morphtarget_pars_vertex:`#ifdef USE_MORPHTARGETS
	#ifndef USE_INSTANCING_MORPH
		uniform float morphTargetBaseInfluence;
		uniform float morphTargetInfluences[ MORPHTARGETS_COUNT ];
	#endif
	uniform sampler2DArray morphTargetsTexture;
	uniform ivec2 morphTargetsTextureSize;
	vec4 getMorph( const in int vertexIndex, const in int morphTargetIndex, const in int offset ) {
		int texelIndex = vertexIndex * MORPHTARGETS_TEXTURE_STRIDE + offset;
		int y = texelIndex / morphTargetsTextureSize.x;
		int x = texelIndex - y * morphTargetsTextureSize.x;
		ivec3 morphUV = ivec3( x, y, morphTargetIndex );
		return texelFetch( morphTargetsTexture, morphUV, 0 );
	}
#endif`,morphtarget_vertex:`#ifdef USE_MORPHTARGETS
	transformed *= morphTargetBaseInfluence;
	for ( int i = 0; i < MORPHTARGETS_COUNT; i ++ ) {
		if ( morphTargetInfluences[ i ] != 0.0 ) transformed += getMorph( gl_VertexID, i, 0 ).xyz * morphTargetInfluences[ i ];
	}
#endif`,normal_fragment_begin:`float faceDirection = gl_FrontFacing ? 1.0 : - 1.0;
#ifdef FLAT_SHADED
	vec3 fdx = dFdx( vViewPosition );
	vec3 fdy = dFdy( vViewPosition );
	vec3 normal = normalize( cross( fdx, fdy ) );
#else
	vec3 normal = normalize( vNormal );
	#ifdef DOUBLE_SIDED
		normal *= faceDirection;
	#endif
#endif
#if defined( USE_NORMALMAP_TANGENTSPACE ) || defined( USE_CLEARCOAT_NORMALMAP ) || defined( USE_ANISOTROPY )
	#ifdef USE_TANGENT
		mat3 tbn = mat3( normalize( vTangent ), normalize( vBitangent ), normal );
	#else
		mat3 tbn = getTangentFrame( - vViewPosition, normal,
		#if defined( USE_NORMALMAP )
			vNormalMapUv
		#elif defined( USE_CLEARCOAT_NORMALMAP )
			vClearcoatNormalMapUv
		#else
			vUv
		#endif
		);
	#endif
	#if defined( DOUBLE_SIDED ) && ! defined( FLAT_SHADED )
		tbn[0] *= faceDirection;
		tbn[1] *= faceDirection;
	#endif
#endif
#ifdef USE_CLEARCOAT_NORMALMAP
	#ifdef USE_TANGENT
		mat3 tbn2 = mat3( normalize( vTangent ), normalize( vBitangent ), normal );
	#else
		mat3 tbn2 = getTangentFrame( - vViewPosition, normal, vClearcoatNormalMapUv );
	#endif
	#if defined( DOUBLE_SIDED ) && ! defined( FLAT_SHADED )
		tbn2[0] *= faceDirection;
		tbn2[1] *= faceDirection;
	#endif
#endif
vec3 nonPerturbedNormal = normal;`,normal_fragment_maps:`#ifdef USE_NORMALMAP_OBJECTSPACE
	normal = texture2D( normalMap, vNormalMapUv ).xyz * 2.0 - 1.0;
	#ifdef FLIP_SIDED
		normal = - normal;
	#endif
	#ifdef DOUBLE_SIDED
		normal = normal * faceDirection;
	#endif
	normal = normalize( normalMatrix * normal );
#elif defined( USE_NORMALMAP_TANGENTSPACE )
	vec3 mapN = texture2D( normalMap, vNormalMapUv ).xyz * 2.0 - 1.0;
	mapN.xy *= normalScale;
	normal = normalize( tbn * mapN );
#elif defined( USE_BUMPMAP )
	normal = perturbNormalArb( - vViewPosition, normal, dHdxy_fwd(), faceDirection );
#endif`,normal_pars_fragment:`#ifndef FLAT_SHADED
	varying vec3 vNormal;
	#ifdef USE_TANGENT
		varying vec3 vTangent;
		varying vec3 vBitangent;
	#endif
#endif`,normal_pars_vertex:`#ifndef FLAT_SHADED
	varying vec3 vNormal;
	#ifdef USE_TANGENT
		varying vec3 vTangent;
		varying vec3 vBitangent;
	#endif
#endif`,normal_vertex:`#ifndef FLAT_SHADED
	vNormal = normalize( transformedNormal );
	#ifdef USE_TANGENT
		vTangent = normalize( transformedTangent );
		vBitangent = normalize( cross( vNormal, vTangent ) * tangent.w );
	#endif
#endif`,normalmap_pars_fragment:`#ifdef USE_NORMALMAP
	uniform sampler2D normalMap;
	uniform vec2 normalScale;
#endif
#ifdef USE_NORMALMAP_OBJECTSPACE
	uniform mat3 normalMatrix;
#endif
#if ! defined ( USE_TANGENT ) && ( defined ( USE_NORMALMAP_TANGENTSPACE ) || defined ( USE_CLEARCOAT_NORMALMAP ) || defined( USE_ANISOTROPY ) )
	mat3 getTangentFrame( vec3 eye_pos, vec3 surf_norm, vec2 uv ) {
		vec3 q0 = dFdx( eye_pos.xyz );
		vec3 q1 = dFdy( eye_pos.xyz );
		vec2 st0 = dFdx( uv.st );
		vec2 st1 = dFdy( uv.st );
		vec3 N = surf_norm;
		vec3 q1perp = cross( q1, N );
		vec3 q0perp = cross( N, q0 );
		vec3 T = q1perp * st0.x + q0perp * st1.x;
		vec3 B = q1perp * st0.y + q0perp * st1.y;
		float det = max( dot( T, T ), dot( B, B ) );
		float scale = ( det == 0.0 ) ? 0.0 : inversesqrt( det );
		return mat3( T * scale, B * scale, N );
	}
#endif`,clearcoat_normal_fragment_begin:`#ifdef USE_CLEARCOAT
	vec3 clearcoatNormal = nonPerturbedNormal;
#endif`,clearcoat_normal_fragment_maps:`#ifdef USE_CLEARCOAT_NORMALMAP
	vec3 clearcoatMapN = texture2D( clearcoatNormalMap, vClearcoatNormalMapUv ).xyz * 2.0 - 1.0;
	clearcoatMapN.xy *= clearcoatNormalScale;
	clearcoatNormal = normalize( tbn2 * clearcoatMapN );
#endif`,clearcoat_pars_fragment:`#ifdef USE_CLEARCOATMAP
	uniform sampler2D clearcoatMap;
#endif
#ifdef USE_CLEARCOAT_NORMALMAP
	uniform sampler2D clearcoatNormalMap;
	uniform vec2 clearcoatNormalScale;
#endif
#ifdef USE_CLEARCOAT_ROUGHNESSMAP
	uniform sampler2D clearcoatRoughnessMap;
#endif`,iridescence_pars_fragment:`#ifdef USE_IRIDESCENCEMAP
	uniform sampler2D iridescenceMap;
#endif
#ifdef USE_IRIDESCENCE_THICKNESSMAP
	uniform sampler2D iridescenceThicknessMap;
#endif`,opaque_fragment:`#ifdef OPAQUE
diffuseColor.a = 1.0;
#endif
#ifdef USE_TRANSMISSION
diffuseColor.a *= material.transmissionAlpha;
#endif
gl_FragColor = vec4( outgoingLight, diffuseColor.a );`,packing:`vec3 packNormalToRGB( const in vec3 normal ) {
	return normalize( normal ) * 0.5 + 0.5;
}
vec3 unpackRGBToNormal( const in vec3 rgb ) {
	return 2.0 * rgb.xyz - 1.0;
}
const float PackUpscale = 256. / 255.;const float UnpackDownscale = 255. / 256.;const float ShiftRight8 = 1. / 256.;
const float Inv255 = 1. / 255.;
const vec4 PackFactors = vec4( 1.0, 256.0, 256.0 * 256.0, 256.0 * 256.0 * 256.0 );
const vec2 UnpackFactors2 = vec2( UnpackDownscale, 1.0 / PackFactors.g );
const vec3 UnpackFactors3 = vec3( UnpackDownscale / PackFactors.rg, 1.0 / PackFactors.b );
const vec4 UnpackFactors4 = vec4( UnpackDownscale / PackFactors.rgb, 1.0 / PackFactors.a );
vec4 packDepthToRGBA( const in float v ) {
	if( v <= 0.0 )
		return vec4( 0., 0., 0., 0. );
	if( v >= 1.0 )
		return vec4( 1., 1., 1., 1. );
	float vuf;
	float af = modf( v * PackFactors.a, vuf );
	float bf = modf( vuf * ShiftRight8, vuf );
	float gf = modf( vuf * ShiftRight8, vuf );
	return vec4( vuf * Inv255, gf * PackUpscale, bf * PackUpscale, af );
}
vec3 packDepthToRGB( const in float v ) {
	if( v <= 0.0 )
		return vec3( 0., 0., 0. );
	if( v >= 1.0 )
		return vec3( 1., 1., 1. );
	float vuf;
	float bf = modf( v * PackFactors.b, vuf );
	float gf = modf( vuf * ShiftRight8, vuf );
	return vec3( vuf * Inv255, gf * PackUpscale, bf );
}
vec2 packDepthToRG( const in float v ) {
	if( v <= 0.0 )
		return vec2( 0., 0. );
	if( v >= 1.0 )
		return vec2( 1., 1. );
	float vuf;
	float gf = modf( v * 256., vuf );
	return vec2( vuf * Inv255, gf );
}
float unpackRGBAToDepth( const in vec4 v ) {
	return dot( v, UnpackFactors4 );
}
float unpackRGBToDepth( const in vec3 v ) {
	return dot( v, UnpackFactors3 );
}
float unpackRGToDepth( const in vec2 v ) {
	return v.r * UnpackFactors2.r + v.g * UnpackFactors2.g;
}
vec4 pack2HalfToRGBA( const in vec2 v ) {
	vec4 r = vec4( v.x, fract( v.x * 255.0 ), v.y, fract( v.y * 255.0 ) );
	return vec4( r.x - r.y / 255.0, r.y, r.z - r.w / 255.0, r.w );
}
vec2 unpackRGBATo2Half( const in vec4 v ) {
	return vec2( v.x + ( v.y / 255.0 ), v.z + ( v.w / 255.0 ) );
}
float viewZToOrthographicDepth( const in float viewZ, const in float near, const in float far ) {
	return ( viewZ + near ) / ( near - far );
}
float orthographicDepthToViewZ( const in float depth, const in float near, const in float far ) {
	#ifdef USE_REVERSED_DEPTH_BUFFER
	
		return depth * ( far - near ) - far;
	#else
		return depth * ( near - far ) - near;
	#endif
}
float viewZToPerspectiveDepth( const in float viewZ, const in float near, const in float far ) {
	return ( ( near + viewZ ) * far ) / ( ( far - near ) * viewZ );
}
float perspectiveDepthToViewZ( const in float depth, const in float near, const in float far ) {
	
	#ifdef USE_REVERSED_DEPTH_BUFFER
		return ( near * far ) / ( ( near - far ) * depth - near );
	#else
		return ( near * far ) / ( ( far - near ) * depth - far );
	#endif
}`,premultiplied_alpha_fragment:`#ifdef PREMULTIPLIED_ALPHA
	gl_FragColor.rgb *= gl_FragColor.a;
#endif`,project_vertex:`vec4 mvPosition = vec4( transformed, 1.0 );
#ifdef USE_BATCHING
	mvPosition = batchingMatrix * mvPosition;
#endif
#ifdef USE_INSTANCING
	mvPosition = instanceMatrix * mvPosition;
#endif
mvPosition = modelViewMatrix * mvPosition;
gl_Position = projectionMatrix * mvPosition;`,dithering_fragment:`#ifdef DITHERING
	gl_FragColor.rgb = dithering( gl_FragColor.rgb );
#endif`,dithering_pars_fragment:`#ifdef DITHERING
	vec3 dithering( vec3 color ) {
		float grid_position = rand( gl_FragCoord.xy );
		vec3 dither_shift_RGB = vec3( 0.25 / 255.0, -0.25 / 255.0, 0.25 / 255.0 );
		dither_shift_RGB = mix( 2.0 * dither_shift_RGB, -2.0 * dither_shift_RGB, grid_position );
		return color + dither_shift_RGB;
	}
#endif`,roughnessmap_fragment:`float roughnessFactor = roughness;
#ifdef USE_ROUGHNESSMAP
	vec4 texelRoughness = texture2D( roughnessMap, vRoughnessMapUv );
	roughnessFactor *= texelRoughness.g;
#endif`,roughnessmap_pars_fragment:`#ifdef USE_ROUGHNESSMAP
	uniform sampler2D roughnessMap;
#endif`,shadowmap_pars_fragment:`#if NUM_SPOT_LIGHT_COORDS > 0
	varying vec4 vSpotLightCoord[ NUM_SPOT_LIGHT_COORDS ];
#endif
#if NUM_SPOT_LIGHT_MAPS > 0
	uniform sampler2D spotLightMap[ NUM_SPOT_LIGHT_MAPS ];
#endif
#ifdef USE_SHADOWMAP
	#if NUM_DIR_LIGHT_SHADOWS > 0
		#if defined( SHADOWMAP_TYPE_PCF )
			uniform sampler2DShadow directionalShadowMap[ NUM_DIR_LIGHT_SHADOWS ];
		#else
			uniform sampler2D directionalShadowMap[ NUM_DIR_LIGHT_SHADOWS ];
		#endif
		varying vec4 vDirectionalShadowCoord[ NUM_DIR_LIGHT_SHADOWS ];
		struct DirectionalLightShadow {
			float shadowIntensity;
			float shadowBias;
			float shadowNormalBias;
			float shadowRadius;
			vec2 shadowMapSize;
		};
		uniform DirectionalLightShadow directionalLightShadows[ NUM_DIR_LIGHT_SHADOWS ];
	#endif
	#if NUM_SPOT_LIGHT_SHADOWS > 0
		#if defined( SHADOWMAP_TYPE_PCF )
			uniform sampler2DShadow spotShadowMap[ NUM_SPOT_LIGHT_SHADOWS ];
		#else
			uniform sampler2D spotShadowMap[ NUM_SPOT_LIGHT_SHADOWS ];
		#endif
		struct SpotLightShadow {
			float shadowIntensity;
			float shadowBias;
			float shadowNormalBias;
			float shadowRadius;
			vec2 shadowMapSize;
		};
		uniform SpotLightShadow spotLightShadows[ NUM_SPOT_LIGHT_SHADOWS ];
	#endif
	#if NUM_POINT_LIGHT_SHADOWS > 0
		#if defined( SHADOWMAP_TYPE_PCF )
			uniform samplerCubeShadow pointShadowMap[ NUM_POINT_LIGHT_SHADOWS ];
		#elif defined( SHADOWMAP_TYPE_BASIC )
			uniform samplerCube pointShadowMap[ NUM_POINT_LIGHT_SHADOWS ];
		#endif
		varying vec4 vPointShadowCoord[ NUM_POINT_LIGHT_SHADOWS ];
		struct PointLightShadow {
			float shadowIntensity;
			float shadowBias;
			float shadowNormalBias;
			float shadowRadius;
			vec2 shadowMapSize;
			float shadowCameraNear;
			float shadowCameraFar;
		};
		uniform PointLightShadow pointLightShadows[ NUM_POINT_LIGHT_SHADOWS ];
	#endif
	#if defined( SHADOWMAP_TYPE_PCF )
		float interleavedGradientNoise( vec2 position ) {
			return fract( 52.9829189 * fract( dot( position, vec2( 0.06711056, 0.00583715 ) ) ) );
		}
		vec2 vogelDiskSample( int sampleIndex, int samplesCount, float phi ) {
			const float goldenAngle = 2.399963229728653;
			float r = sqrt( ( float( sampleIndex ) + 0.5 ) / float( samplesCount ) );
			float theta = float( sampleIndex ) * goldenAngle + phi;
			return vec2( cos( theta ), sin( theta ) ) * r;
		}
	#endif
	#if defined( SHADOWMAP_TYPE_PCF )
		float getShadow( sampler2DShadow shadowMap, vec2 shadowMapSize, float shadowIntensity, float shadowBias, float shadowRadius, vec4 shadowCoord ) {
			float shadow = 1.0;
			shadowCoord.xyz /= shadowCoord.w;
			shadowCoord.z += shadowBias;
			bool inFrustum = shadowCoord.x >= 0.0 && shadowCoord.x <= 1.0 && shadowCoord.y >= 0.0 && shadowCoord.y <= 1.0;
			bool frustumTest = inFrustum && shadowCoord.z <= 1.0;
			if ( frustumTest ) {
				vec2 texelSize = vec2( 1.0 ) / shadowMapSize;
				float radius = shadowRadius * texelSize.x;
				float phi = interleavedGradientNoise( gl_FragCoord.xy ) * PI2;
				shadow = (
					texture( shadowMap, vec3( shadowCoord.xy + vogelDiskSample( 0, 5, phi ) * radius, shadowCoord.z ) ) +
					texture( shadowMap, vec3( shadowCoord.xy + vogelDiskSample( 1, 5, phi ) * radius, shadowCoord.z ) ) +
					texture( shadowMap, vec3( shadowCoord.xy + vogelDiskSample( 2, 5, phi ) * radius, shadowCoord.z ) ) +
					texture( shadowMap, vec3( shadowCoord.xy + vogelDiskSample( 3, 5, phi ) * radius, shadowCoord.z ) ) +
					texture( shadowMap, vec3( shadowCoord.xy + vogelDiskSample( 4, 5, phi ) * radius, shadowCoord.z ) )
				) * 0.2;
			}
			return mix( 1.0, shadow, shadowIntensity );
		}
	#elif defined( SHADOWMAP_TYPE_VSM )
		float getShadow( sampler2D shadowMap, vec2 shadowMapSize, float shadowIntensity, float shadowBias, float shadowRadius, vec4 shadowCoord ) {
			float shadow = 1.0;
			shadowCoord.xyz /= shadowCoord.w;
			#ifdef USE_REVERSED_DEPTH_BUFFER
				shadowCoord.z -= shadowBias;
			#else
				shadowCoord.z += shadowBias;
			#endif
			bool inFrustum = shadowCoord.x >= 0.0 && shadowCoord.x <= 1.0 && shadowCoord.y >= 0.0 && shadowCoord.y <= 1.0;
			bool frustumTest = inFrustum && shadowCoord.z <= 1.0;
			if ( frustumTest ) {
				vec2 distribution = texture2D( shadowMap, shadowCoord.xy ).rg;
				float mean = distribution.x;
				float variance = distribution.y * distribution.y;
				#ifdef USE_REVERSED_DEPTH_BUFFER
					float hard_shadow = step( mean, shadowCoord.z );
				#else
					float hard_shadow = step( shadowCoord.z, mean );
				#endif
				
				if ( hard_shadow == 1.0 ) {
					shadow = 1.0;
				} else {
					variance = max( variance, 0.0000001 );
					float d = shadowCoord.z - mean;
					float p_max = variance / ( variance + d * d );
					p_max = clamp( ( p_max - 0.3 ) / 0.65, 0.0, 1.0 );
					shadow = max( hard_shadow, p_max );
				}
			}
			return mix( 1.0, shadow, shadowIntensity );
		}
	#else
		float getShadow( sampler2D shadowMap, vec2 shadowMapSize, float shadowIntensity, float shadowBias, float shadowRadius, vec4 shadowCoord ) {
			float shadow = 1.0;
			shadowCoord.xyz /= shadowCoord.w;
			#ifdef USE_REVERSED_DEPTH_BUFFER
				shadowCoord.z -= shadowBias;
			#else
				shadowCoord.z += shadowBias;
			#endif
			bool inFrustum = shadowCoord.x >= 0.0 && shadowCoord.x <= 1.0 && shadowCoord.y >= 0.0 && shadowCoord.y <= 1.0;
			bool frustumTest = inFrustum && shadowCoord.z <= 1.0;
			if ( frustumTest ) {
				float depth = texture2D( shadowMap, shadowCoord.xy ).r;
				#ifdef USE_REVERSED_DEPTH_BUFFER
					shadow = step( depth, shadowCoord.z );
				#else
					shadow = step( shadowCoord.z, depth );
				#endif
			}
			return mix( 1.0, shadow, shadowIntensity );
		}
	#endif
	#if NUM_POINT_LIGHT_SHADOWS > 0
	#if defined( SHADOWMAP_TYPE_PCF )
	float getPointShadow( samplerCubeShadow shadowMap, vec2 shadowMapSize, float shadowIntensity, float shadowBias, float shadowRadius, vec4 shadowCoord, float shadowCameraNear, float shadowCameraFar ) {
		float shadow = 1.0;
		vec3 lightToPosition = shadowCoord.xyz;
		vec3 bd3D = normalize( lightToPosition );
		vec3 absVec = abs( lightToPosition );
		float viewSpaceZ = max( max( absVec.x, absVec.y ), absVec.z );
		if ( viewSpaceZ - shadowCameraFar <= 0.0 && viewSpaceZ - shadowCameraNear >= 0.0 ) {
			#ifdef USE_REVERSED_DEPTH_BUFFER
				float dp = ( shadowCameraNear * ( shadowCameraFar - viewSpaceZ ) ) / ( viewSpaceZ * ( shadowCameraFar - shadowCameraNear ) );
				dp -= shadowBias;
			#else
				float dp = ( shadowCameraFar * ( viewSpaceZ - shadowCameraNear ) ) / ( viewSpaceZ * ( shadowCameraFar - shadowCameraNear ) );
				dp += shadowBias;
			#endif
			float texelSize = shadowRadius / shadowMapSize.x;
			vec3 absDir = abs( bd3D );
			vec3 tangent = absDir.x > absDir.z ? vec3( 0.0, 1.0, 0.0 ) : vec3( 1.0, 0.0, 0.0 );
			tangent = normalize( cross( bd3D, tangent ) );
			vec3 bitangent = cross( bd3D, tangent );
			float phi = interleavedGradientNoise( gl_FragCoord.xy ) * PI2;
			vec2 sample0 = vogelDiskSample( 0, 5, phi );
			vec2 sample1 = vogelDiskSample( 1, 5, phi );
			vec2 sample2 = vogelDiskSample( 2, 5, phi );
			vec2 sample3 = vogelDiskSample( 3, 5, phi );
			vec2 sample4 = vogelDiskSample( 4, 5, phi );
			shadow = (
				texture( shadowMap, vec4( bd3D + ( tangent * sample0.x + bitangent * sample0.y ) * texelSize, dp ) ) +
				texture( shadowMap, vec4( bd3D + ( tangent * sample1.x + bitangent * sample1.y ) * texelSize, dp ) ) +
				texture( shadowMap, vec4( bd3D + ( tangent * sample2.x + bitangent * sample2.y ) * texelSize, dp ) ) +
				texture( shadowMap, vec4( bd3D + ( tangent * sample3.x + bitangent * sample3.y ) * texelSize, dp ) ) +
				texture( shadowMap, vec4( bd3D + ( tangent * sample4.x + bitangent * sample4.y ) * texelSize, dp ) )
			) * 0.2;
		}
		return mix( 1.0, shadow, shadowIntensity );
	}
	#elif defined( SHADOWMAP_TYPE_BASIC )
	float getPointShadow( samplerCube shadowMap, vec2 shadowMapSize, float shadowIntensity, float shadowBias, float shadowRadius, vec4 shadowCoord, float shadowCameraNear, float shadowCameraFar ) {
		float shadow = 1.0;
		vec3 lightToPosition = shadowCoord.xyz;
		vec3 absVec = abs( lightToPosition );
		float viewSpaceZ = max( max( absVec.x, absVec.y ), absVec.z );
		if ( viewSpaceZ - shadowCameraFar <= 0.0 && viewSpaceZ - shadowCameraNear >= 0.0 ) {
			float dp = ( shadowCameraFar * ( viewSpaceZ - shadowCameraNear ) ) / ( viewSpaceZ * ( shadowCameraFar - shadowCameraNear ) );
			dp += shadowBias;
			vec3 bd3D = normalize( lightToPosition );
			float depth = textureCube( shadowMap, bd3D ).r;
			#ifdef USE_REVERSED_DEPTH_BUFFER
				depth = 1.0 - depth;
			#endif
			shadow = step( dp, depth );
		}
		return mix( 1.0, shadow, shadowIntensity );
	}
	#endif
	#endif
#endif`,shadowmap_pars_vertex:`#if NUM_SPOT_LIGHT_COORDS > 0
	uniform mat4 spotLightMatrix[ NUM_SPOT_LIGHT_COORDS ];
	varying vec4 vSpotLightCoord[ NUM_SPOT_LIGHT_COORDS ];
#endif
#ifdef USE_SHADOWMAP
	#if NUM_DIR_LIGHT_SHADOWS > 0
		uniform mat4 directionalShadowMatrix[ NUM_DIR_LIGHT_SHADOWS ];
		varying vec4 vDirectionalShadowCoord[ NUM_DIR_LIGHT_SHADOWS ];
		struct DirectionalLightShadow {
			float shadowIntensity;
			float shadowBias;
			float shadowNormalBias;
			float shadowRadius;
			vec2 shadowMapSize;
		};
		uniform DirectionalLightShadow directionalLightShadows[ NUM_DIR_LIGHT_SHADOWS ];
	#endif
	#if NUM_SPOT_LIGHT_SHADOWS > 0
		struct SpotLightShadow {
			float shadowIntensity;
			float shadowBias;
			float shadowNormalBias;
			float shadowRadius;
			vec2 shadowMapSize;
		};
		uniform SpotLightShadow spotLightShadows[ NUM_SPOT_LIGHT_SHADOWS ];
	#endif
	#if NUM_POINT_LIGHT_SHADOWS > 0
		uniform mat4 pointShadowMatrix[ NUM_POINT_LIGHT_SHADOWS ];
		varying vec4 vPointShadowCoord[ NUM_POINT_LIGHT_SHADOWS ];
		struct PointLightShadow {
			float shadowIntensity;
			float shadowBias;
			float shadowNormalBias;
			float shadowRadius;
			vec2 shadowMapSize;
			float shadowCameraNear;
			float shadowCameraFar;
		};
		uniform PointLightShadow pointLightShadows[ NUM_POINT_LIGHT_SHADOWS ];
	#endif
#endif`,shadowmap_vertex:`#if ( defined( USE_SHADOWMAP ) && ( NUM_DIR_LIGHT_SHADOWS > 0 || NUM_POINT_LIGHT_SHADOWS > 0 ) ) || ( NUM_SPOT_LIGHT_COORDS > 0 )
	vec3 shadowWorldNormal = inverseTransformDirection( transformedNormal, viewMatrix );
	vec4 shadowWorldPosition;
#endif
#if defined( USE_SHADOWMAP )
	#if NUM_DIR_LIGHT_SHADOWS > 0
		#pragma unroll_loop_start
		for ( int i = 0; i < NUM_DIR_LIGHT_SHADOWS; i ++ ) {
			shadowWorldPosition = worldPosition + vec4( shadowWorldNormal * directionalLightShadows[ i ].shadowNormalBias, 0 );
			vDirectionalShadowCoord[ i ] = directionalShadowMatrix[ i ] * shadowWorldPosition;
		}
		#pragma unroll_loop_end
	#endif
	#if NUM_POINT_LIGHT_SHADOWS > 0
		#pragma unroll_loop_start
		for ( int i = 0; i < NUM_POINT_LIGHT_SHADOWS; i ++ ) {
			shadowWorldPosition = worldPosition + vec4( shadowWorldNormal * pointLightShadows[ i ].shadowNormalBias, 0 );
			vPointShadowCoord[ i ] = pointShadowMatrix[ i ] * shadowWorldPosition;
		}
		#pragma unroll_loop_end
	#endif
#endif
#if NUM_SPOT_LIGHT_COORDS > 0
	#pragma unroll_loop_start
	for ( int i = 0; i < NUM_SPOT_LIGHT_COORDS; i ++ ) {
		shadowWorldPosition = worldPosition;
		#if ( defined( USE_SHADOWMAP ) && UNROLLED_LOOP_INDEX < NUM_SPOT_LIGHT_SHADOWS )
			shadowWorldPosition.xyz += shadowWorldNormal * spotLightShadows[ i ].shadowNormalBias;
		#endif
		vSpotLightCoord[ i ] = spotLightMatrix[ i ] * shadowWorldPosition;
	}
	#pragma unroll_loop_end
#endif`,shadowmask_pars_fragment:`float getShadowMask() {
	float shadow = 1.0;
	#ifdef USE_SHADOWMAP
	#if NUM_DIR_LIGHT_SHADOWS > 0
	DirectionalLightShadow directionalLight;
	#pragma unroll_loop_start
	for ( int i = 0; i < NUM_DIR_LIGHT_SHADOWS; i ++ ) {
		directionalLight = directionalLightShadows[ i ];
		shadow *= receiveShadow ? getShadow( directionalShadowMap[ i ], directionalLight.shadowMapSize, directionalLight.shadowIntensity, directionalLight.shadowBias, directionalLight.shadowRadius, vDirectionalShadowCoord[ i ] ) : 1.0;
	}
	#pragma unroll_loop_end
	#endif
	#if NUM_SPOT_LIGHT_SHADOWS > 0
	SpotLightShadow spotLight;
	#pragma unroll_loop_start
	for ( int i = 0; i < NUM_SPOT_LIGHT_SHADOWS; i ++ ) {
		spotLight = spotLightShadows[ i ];
		shadow *= receiveShadow ? getShadow( spotShadowMap[ i ], spotLight.shadowMapSize, spotLight.shadowIntensity, spotLight.shadowBias, spotLight.shadowRadius, vSpotLightCoord[ i ] ) : 1.0;
	}
	#pragma unroll_loop_end
	#endif
	#if NUM_POINT_LIGHT_SHADOWS > 0 && ( defined( SHADOWMAP_TYPE_PCF ) || defined( SHADOWMAP_TYPE_BASIC ) )
	PointLightShadow pointLight;
	#pragma unroll_loop_start
	for ( int i = 0; i < NUM_POINT_LIGHT_SHADOWS; i ++ ) {
		pointLight = pointLightShadows[ i ];
		shadow *= receiveShadow ? getPointShadow( pointShadowMap[ i ], pointLight.shadowMapSize, pointLight.shadowIntensity, pointLight.shadowBias, pointLight.shadowRadius, vPointShadowCoord[ i ], pointLight.shadowCameraNear, pointLight.shadowCameraFar ) : 1.0;
	}
	#pragma unroll_loop_end
	#endif
	#endif
	return shadow;
}`,skinbase_vertex:`#ifdef USE_SKINNING
	mat4 boneMatX = getBoneMatrix( skinIndex.x );
	mat4 boneMatY = getBoneMatrix( skinIndex.y );
	mat4 boneMatZ = getBoneMatrix( skinIndex.z );
	mat4 boneMatW = getBoneMatrix( skinIndex.w );
#endif`,skinning_pars_vertex:`#ifdef USE_SKINNING
	uniform mat4 bindMatrix;
	uniform mat4 bindMatrixInverse;
	uniform highp sampler2D boneTexture;
	mat4 getBoneMatrix( const in float i ) {
		int size = textureSize( boneTexture, 0 ).x;
		int j = int( i ) * 4;
		int x = j % size;
		int y = j / size;
		vec4 v1 = texelFetch( boneTexture, ivec2( x, y ), 0 );
		vec4 v2 = texelFetch( boneTexture, ivec2( x + 1, y ), 0 );
		vec4 v3 = texelFetch( boneTexture, ivec2( x + 2, y ), 0 );
		vec4 v4 = texelFetch( boneTexture, ivec2( x + 3, y ), 0 );
		return mat4( v1, v2, v3, v4 );
	}
#endif`,skinning_vertex:`#ifdef USE_SKINNING
	vec4 skinVertex = bindMatrix * vec4( transformed, 1.0 );
	vec4 skinned = vec4( 0.0 );
	skinned += boneMatX * skinVertex * skinWeight.x;
	skinned += boneMatY * skinVertex * skinWeight.y;
	skinned += boneMatZ * skinVertex * skinWeight.z;
	skinned += boneMatW * skinVertex * skinWeight.w;
	transformed = ( bindMatrixInverse * skinned ).xyz;
#endif`,skinnormal_vertex:`#ifdef USE_SKINNING
	mat4 skinMatrix = mat4( 0.0 );
	skinMatrix += skinWeight.x * boneMatX;
	skinMatrix += skinWeight.y * boneMatY;
	skinMatrix += skinWeight.z * boneMatZ;
	skinMatrix += skinWeight.w * boneMatW;
	skinMatrix = bindMatrixInverse * skinMatrix * bindMatrix;
	objectNormal = vec4( skinMatrix * vec4( objectNormal, 0.0 ) ).xyz;
	#ifdef USE_TANGENT
		objectTangent = vec4( skinMatrix * vec4( objectTangent, 0.0 ) ).xyz;
	#endif
#endif`,specularmap_fragment:`float specularStrength;
#ifdef USE_SPECULARMAP
	vec4 texelSpecular = texture2D( specularMap, vSpecularMapUv );
	specularStrength = texelSpecular.r;
#else
	specularStrength = 1.0;
#endif`,specularmap_pars_fragment:`#ifdef USE_SPECULARMAP
	uniform sampler2D specularMap;
#endif`,tonemapping_fragment:`#if defined( TONE_MAPPING )
	gl_FragColor.rgb = toneMapping( gl_FragColor.rgb );
#endif`,tonemapping_pars_fragment:`#ifndef saturate
#define saturate( a ) clamp( a, 0.0, 1.0 )
#endif
uniform float toneMappingExposure;
vec3 LinearToneMapping( vec3 color ) {
	return saturate( toneMappingExposure * color );
}
vec3 ReinhardToneMapping( vec3 color ) {
	color *= toneMappingExposure;
	return saturate( color / ( vec3( 1.0 ) + color ) );
}
vec3 CineonToneMapping( vec3 color ) {
	color *= toneMappingExposure;
	color = max( vec3( 0.0 ), color - 0.004 );
	return pow( ( color * ( 6.2 * color + 0.5 ) ) / ( color * ( 6.2 * color + 1.7 ) + 0.06 ), vec3( 2.2 ) );
}
vec3 RRTAndODTFit( vec3 v ) {
	vec3 a = v * ( v + 0.0245786 ) - 0.000090537;
	vec3 b = v * ( 0.983729 * v + 0.4329510 ) + 0.238081;
	return a / b;
}
vec3 ACESFilmicToneMapping( vec3 color ) {
	const mat3 ACESInputMat = mat3(
		vec3( 0.59719, 0.07600, 0.02840 ),		vec3( 0.35458, 0.90834, 0.13383 ),
		vec3( 0.04823, 0.01566, 0.83777 )
	);
	const mat3 ACESOutputMat = mat3(
		vec3(  1.60475, -0.10208, -0.00327 ),		vec3( -0.53108,  1.10813, -0.07276 ),
		vec3( -0.07367, -0.00605,  1.07602 )
	);
	color *= toneMappingExposure / 0.6;
	color = ACESInputMat * color;
	color = RRTAndODTFit( color );
	color = ACESOutputMat * color;
	return saturate( color );
}
const mat3 LINEAR_REC2020_TO_LINEAR_SRGB = mat3(
	vec3( 1.6605, - 0.1246, - 0.0182 ),
	vec3( - 0.5876, 1.1329, - 0.1006 ),
	vec3( - 0.0728, - 0.0083, 1.1187 )
);
const mat3 LINEAR_SRGB_TO_LINEAR_REC2020 = mat3(
	vec3( 0.6274, 0.0691, 0.0164 ),
	vec3( 0.3293, 0.9195, 0.0880 ),
	vec3( 0.0433, 0.0113, 0.8956 )
);
vec3 agxDefaultContrastApprox( vec3 x ) {
	vec3 x2 = x * x;
	vec3 x4 = x2 * x2;
	return + 15.5 * x4 * x2
		- 40.14 * x4 * x
		+ 31.96 * x4
		- 6.868 * x2 * x
		+ 0.4298 * x2
		+ 0.1191 * x
		- 0.00232;
}
vec3 AgXToneMapping( vec3 color ) {
	const mat3 AgXInsetMatrix = mat3(
		vec3( 0.856627153315983, 0.137318972929847, 0.11189821299995 ),
		vec3( 0.0951212405381588, 0.761241990602591, 0.0767994186031903 ),
		vec3( 0.0482516061458583, 0.101439036467562, 0.811302368396859 )
	);
	const mat3 AgXOutsetMatrix = mat3(
		vec3( 1.1271005818144368, - 0.1413297634984383, - 0.14132976349843826 ),
		vec3( - 0.11060664309660323, 1.157823702216272, - 0.11060664309660294 ),
		vec3( - 0.016493938717834573, - 0.016493938717834257, 1.2519364065950405 )
	);
	const float AgxMinEv = - 12.47393;	const float AgxMaxEv = 4.026069;
	color *= toneMappingExposure;
	color = LINEAR_SRGB_TO_LINEAR_REC2020 * color;
	color = AgXInsetMatrix * color;
	color = max( color, 1e-10 );	color = log2( color );
	color = ( color - AgxMinEv ) / ( AgxMaxEv - AgxMinEv );
	color = clamp( color, 0.0, 1.0 );
	color = agxDefaultContrastApprox( color );
	color = AgXOutsetMatrix * color;
	color = pow( max( vec3( 0.0 ), color ), vec3( 2.2 ) );
	color = LINEAR_REC2020_TO_LINEAR_SRGB * color;
	color = clamp( color, 0.0, 1.0 );
	return color;
}
vec3 NeutralToneMapping( vec3 color ) {
	const float StartCompression = 0.8 - 0.04;
	const float Desaturation = 0.15;
	color *= toneMappingExposure;
	float x = min( color.r, min( color.g, color.b ) );
	float offset = x < 0.08 ? x - 6.25 * x * x : 0.04;
	color -= offset;
	float peak = max( color.r, max( color.g, color.b ) );
	if ( peak < StartCompression ) return color;
	float d = 1. - StartCompression;
	float newPeak = 1. - d * d / ( peak + d - StartCompression );
	color *= newPeak / peak;
	float g = 1. - 1. / ( Desaturation * ( peak - newPeak ) + 1. );
	return mix( color, vec3( newPeak ), g );
}
vec3 CustomToneMapping( vec3 color ) { return color; }`,transmission_fragment:`#ifdef USE_TRANSMISSION
	material.transmission = transmission;
	material.transmissionAlpha = 1.0;
	material.thickness = thickness;
	material.attenuationDistance = attenuationDistance;
	material.attenuationColor = attenuationColor;
	#ifdef USE_TRANSMISSIONMAP
		material.transmission *= texture2D( transmissionMap, vTransmissionMapUv ).r;
	#endif
	#ifdef USE_THICKNESSMAP
		material.thickness *= texture2D( thicknessMap, vThicknessMapUv ).g;
	#endif
	vec3 pos = vWorldPosition;
	vec3 v = normalize( cameraPosition - pos );
	vec3 n = inverseTransformDirection( normal, viewMatrix );
	vec4 transmitted = getIBLVolumeRefraction(
		n, v, material.roughness, material.diffuseContribution, material.specularColorBlended, material.specularF90,
		pos, modelMatrix, viewMatrix, projectionMatrix, material.dispersion, material.ior, material.thickness,
		material.attenuationColor, material.attenuationDistance );
	material.transmissionAlpha = mix( material.transmissionAlpha, transmitted.a, material.transmission );
	totalDiffuse = mix( totalDiffuse, transmitted.rgb, material.transmission );
#endif`,transmission_pars_fragment:`#ifdef USE_TRANSMISSION
	uniform float transmission;
	uniform float thickness;
	uniform float attenuationDistance;
	uniform vec3 attenuationColor;
	#ifdef USE_TRANSMISSIONMAP
		uniform sampler2D transmissionMap;
	#endif
	#ifdef USE_THICKNESSMAP
		uniform sampler2D thicknessMap;
	#endif
	uniform vec2 transmissionSamplerSize;
	uniform sampler2D transmissionSamplerMap;
	uniform mat4 modelMatrix;
	uniform mat4 projectionMatrix;
	varying vec3 vWorldPosition;
	float w0( float a ) {
		return ( 1.0 / 6.0 ) * ( a * ( a * ( - a + 3.0 ) - 3.0 ) + 1.0 );
	}
	float w1( float a ) {
		return ( 1.0 / 6.0 ) * ( a *  a * ( 3.0 * a - 6.0 ) + 4.0 );
	}
	float w2( float a ){
		return ( 1.0 / 6.0 ) * ( a * ( a * ( - 3.0 * a + 3.0 ) + 3.0 ) + 1.0 );
	}
	float w3( float a ) {
		return ( 1.0 / 6.0 ) * ( a * a * a );
	}
	float g0( float a ) {
		return w0( a ) + w1( a );
	}
	float g1( float a ) {
		return w2( a ) + w3( a );
	}
	float h0( float a ) {
		return - 1.0 + w1( a ) / ( w0( a ) + w1( a ) );
	}
	float h1( float a ) {
		return 1.0 + w3( a ) / ( w2( a ) + w3( a ) );
	}
	vec4 bicubic( sampler2D tex, vec2 uv, vec4 texelSize, float lod ) {
		uv = uv * texelSize.zw + 0.5;
		vec2 iuv = floor( uv );
		vec2 fuv = fract( uv );
		float g0x = g0( fuv.x );
		float g1x = g1( fuv.x );
		float h0x = h0( fuv.x );
		float h1x = h1( fuv.x );
		float h0y = h0( fuv.y );
		float h1y = h1( fuv.y );
		vec2 p0 = ( vec2( iuv.x + h0x, iuv.y + h0y ) - 0.5 ) * texelSize.xy;
		vec2 p1 = ( vec2( iuv.x + h1x, iuv.y + h0y ) - 0.5 ) * texelSize.xy;
		vec2 p2 = ( vec2( iuv.x + h0x, iuv.y + h1y ) - 0.5 ) * texelSize.xy;
		vec2 p3 = ( vec2( iuv.x + h1x, iuv.y + h1y ) - 0.5 ) * texelSize.xy;
		return g0( fuv.y ) * ( g0x * textureLod( tex, p0, lod ) + g1x * textureLod( tex, p1, lod ) ) +
			g1( fuv.y ) * ( g0x * textureLod( tex, p2, lod ) + g1x * textureLod( tex, p3, lod ) );
	}
	vec4 textureBicubic( sampler2D sampler, vec2 uv, float lod ) {
		vec2 fLodSize = vec2( textureSize( sampler, int( lod ) ) );
		vec2 cLodSize = vec2( textureSize( sampler, int( lod + 1.0 ) ) );
		vec2 fLodSizeInv = 1.0 / fLodSize;
		vec2 cLodSizeInv = 1.0 / cLodSize;
		vec4 fSample = bicubic( sampler, uv, vec4( fLodSizeInv, fLodSize ), floor( lod ) );
		vec4 cSample = bicubic( sampler, uv, vec4( cLodSizeInv, cLodSize ), ceil( lod ) );
		return mix( fSample, cSample, fract( lod ) );
	}
	vec3 getVolumeTransmissionRay( const in vec3 n, const in vec3 v, const in float thickness, const in float ior, const in mat4 modelMatrix ) {
		vec3 refractionVector = refract( - v, normalize( n ), 1.0 / ior );
		vec3 modelScale;
		modelScale.x = length( vec3( modelMatrix[ 0 ].xyz ) );
		modelScale.y = length( vec3( modelMatrix[ 1 ].xyz ) );
		modelScale.z = length( vec3( modelMatrix[ 2 ].xyz ) );
		return normalize( refractionVector ) * thickness * modelScale;
	}
	float applyIorToRoughness( const in float roughness, const in float ior ) {
		return roughness * clamp( ior * 2.0 - 2.0, 0.0, 1.0 );
	}
	vec4 getTransmissionSample( const in vec2 fragCoord, const in float roughness, const in float ior ) {
		float lod = log2( transmissionSamplerSize.x ) * applyIorToRoughness( roughness, ior );
		return textureBicubic( transmissionSamplerMap, fragCoord.xy, lod );
	}
	vec3 volumeAttenuation( const in float transmissionDistance, const in vec3 attenuationColor, const in float attenuationDistance ) {
		if ( isinf( attenuationDistance ) ) {
			return vec3( 1.0 );
		} else {
			vec3 attenuationCoefficient = -log( attenuationColor ) / attenuationDistance;
			vec3 transmittance = exp( - attenuationCoefficient * transmissionDistance );			return transmittance;
		}
	}
	vec4 getIBLVolumeRefraction( const in vec3 n, const in vec3 v, const in float roughness, const in vec3 diffuseColor,
		const in vec3 specularColor, const in float specularF90, const in vec3 position, const in mat4 modelMatrix,
		const in mat4 viewMatrix, const in mat4 projMatrix, const in float dispersion, const in float ior, const in float thickness,
		const in vec3 attenuationColor, const in float attenuationDistance ) {
		vec4 transmittedLight;
		vec3 transmittance;
		#ifdef USE_DISPERSION
			float halfSpread = ( ior - 1.0 ) * 0.025 * dispersion;
			vec3 iors = vec3( ior - halfSpread, ior, ior + halfSpread );
			for ( int i = 0; i < 3; i ++ ) {
				vec3 transmissionRay = getVolumeTransmissionRay( n, v, thickness, iors[ i ], modelMatrix );
				vec3 refractedRayExit = position + transmissionRay;
				vec4 ndcPos = projMatrix * viewMatrix * vec4( refractedRayExit, 1.0 );
				vec2 refractionCoords = ndcPos.xy / ndcPos.w;
				refractionCoords += 1.0;
				refractionCoords /= 2.0;
				vec4 transmissionSample = getTransmissionSample( refractionCoords, roughness, iors[ i ] );
				transmittedLight[ i ] = transmissionSample[ i ];
				transmittedLight.a += transmissionSample.a;
				transmittance[ i ] = diffuseColor[ i ] * volumeAttenuation( length( transmissionRay ), attenuationColor, attenuationDistance )[ i ];
			}
			transmittedLight.a /= 3.0;
		#else
			vec3 transmissionRay = getVolumeTransmissionRay( n, v, thickness, ior, modelMatrix );
			vec3 refractedRayExit = position + transmissionRay;
			vec4 ndcPos = projMatrix * viewMatrix * vec4( refractedRayExit, 1.0 );
			vec2 refractionCoords = ndcPos.xy / ndcPos.w;
			refractionCoords += 1.0;
			refractionCoords /= 2.0;
			transmittedLight = getTransmissionSample( refractionCoords, roughness, ior );
			transmittance = diffuseColor * volumeAttenuation( length( transmissionRay ), attenuationColor, attenuationDistance );
		#endif
		vec3 attenuatedColor = transmittance * transmittedLight.rgb;
		vec3 F = EnvironmentBRDF( n, v, specularColor, specularF90, roughness );
		float transmittanceFactor = ( transmittance.r + transmittance.g + transmittance.b ) / 3.0;
		return vec4( ( 1.0 - F ) * attenuatedColor, 1.0 - ( 1.0 - transmittedLight.a ) * transmittanceFactor );
	}
#endif`,uv_pars_fragment:`#if defined( USE_UV ) || defined( USE_ANISOTROPY )
	varying vec2 vUv;
#endif
#ifdef USE_MAP
	varying vec2 vMapUv;
#endif
#ifdef USE_ALPHAMAP
	varying vec2 vAlphaMapUv;
#endif
#ifdef USE_LIGHTMAP
	varying vec2 vLightMapUv;
#endif
#ifdef USE_AOMAP
	varying vec2 vAoMapUv;
#endif
#ifdef USE_BUMPMAP
	varying vec2 vBumpMapUv;
#endif
#ifdef USE_NORMALMAP
	varying vec2 vNormalMapUv;
#endif
#ifdef USE_EMISSIVEMAP
	varying vec2 vEmissiveMapUv;
#endif
#ifdef USE_METALNESSMAP
	varying vec2 vMetalnessMapUv;
#endif
#ifdef USE_ROUGHNESSMAP
	varying vec2 vRoughnessMapUv;
#endif
#ifdef USE_ANISOTROPYMAP
	varying vec2 vAnisotropyMapUv;
#endif
#ifdef USE_CLEARCOATMAP
	varying vec2 vClearcoatMapUv;
#endif
#ifdef USE_CLEARCOAT_NORMALMAP
	varying vec2 vClearcoatNormalMapUv;
#endif
#ifdef USE_CLEARCOAT_ROUGHNESSMAP
	varying vec2 vClearcoatRoughnessMapUv;
#endif
#ifdef USE_IRIDESCENCEMAP
	varying vec2 vIridescenceMapUv;
#endif
#ifdef USE_IRIDESCENCE_THICKNESSMAP
	varying vec2 vIridescenceThicknessMapUv;
#endif
#ifdef USE_SHEEN_COLORMAP
	varying vec2 vSheenColorMapUv;
#endif
#ifdef USE_SHEEN_ROUGHNESSMAP
	varying vec2 vSheenRoughnessMapUv;
#endif
#ifdef USE_SPECULARMAP
	varying vec2 vSpecularMapUv;
#endif
#ifdef USE_SPECULAR_COLORMAP
	varying vec2 vSpecularColorMapUv;
#endif
#ifdef USE_SPECULAR_INTENSITYMAP
	varying vec2 vSpecularIntensityMapUv;
#endif
#ifdef USE_TRANSMISSIONMAP
	uniform mat3 transmissionMapTransform;
	varying vec2 vTransmissionMapUv;
#endif
#ifdef USE_THICKNESSMAP
	uniform mat3 thicknessMapTransform;
	varying vec2 vThicknessMapUv;
#endif`,uv_pars_vertex:`#if defined( USE_UV ) || defined( USE_ANISOTROPY )
	varying vec2 vUv;
#endif
#ifdef USE_MAP
	uniform mat3 mapTransform;
	varying vec2 vMapUv;
#endif
#ifdef USE_ALPHAMAP
	uniform mat3 alphaMapTransform;
	varying vec2 vAlphaMapUv;
#endif
#ifdef USE_LIGHTMAP
	uniform mat3 lightMapTransform;
	varying vec2 vLightMapUv;
#endif
#ifdef USE_AOMAP
	uniform mat3 aoMapTransform;
	varying vec2 vAoMapUv;
#endif
#ifdef USE_BUMPMAP
	uniform mat3 bumpMapTransform;
	varying vec2 vBumpMapUv;
#endif
#ifdef USE_NORMALMAP
	uniform mat3 normalMapTransform;
	varying vec2 vNormalMapUv;
#endif
#ifdef USE_DISPLACEMENTMAP
	uniform mat3 displacementMapTransform;
	varying vec2 vDisplacementMapUv;
#endif
#ifdef USE_EMISSIVEMAP
	uniform mat3 emissiveMapTransform;
	varying vec2 vEmissiveMapUv;
#endif
#ifdef USE_METALNESSMAP
	uniform mat3 metalnessMapTransform;
	varying vec2 vMetalnessMapUv;
#endif
#ifdef USE_ROUGHNESSMAP
	uniform mat3 roughnessMapTransform;
	varying vec2 vRoughnessMapUv;
#endif
#ifdef USE_ANISOTROPYMAP
	uniform mat3 anisotropyMapTransform;
	varying vec2 vAnisotropyMapUv;
#endif
#ifdef USE_CLEARCOATMAP
	uniform mat3 clearcoatMapTransform;
	varying vec2 vClearcoatMapUv;
#endif
#ifdef USE_CLEARCOAT_NORMALMAP
	uniform mat3 clearcoatNormalMapTransform;
	varying vec2 vClearcoatNormalMapUv;
#endif
#ifdef USE_CLEARCOAT_ROUGHNESSMAP
	uniform mat3 clearcoatRoughnessMapTransform;
	varying vec2 vClearcoatRoughnessMapUv;
#endif
#ifdef USE_SHEEN_COLORMAP
	uniform mat3 sheenColorMapTransform;
	varying vec2 vSheenColorMapUv;
#endif
#ifdef USE_SHEEN_ROUGHNESSMAP
	uniform mat3 sheenRoughnessMapTransform;
	varying vec2 vSheenRoughnessMapUv;
#endif
#ifdef USE_IRIDESCENCEMAP
	uniform mat3 iridescenceMapTransform;
	varying vec2 vIridescenceMapUv;
#endif
#ifdef USE_IRIDESCENCE_THICKNESSMAP
	uniform mat3 iridescenceThicknessMapTransform;
	varying vec2 vIridescenceThicknessMapUv;
#endif
#ifdef USE_SPECULARMAP
	uniform mat3 specularMapTransform;
	varying vec2 vSpecularMapUv;
#endif
#ifdef USE_SPECULAR_COLORMAP
	uniform mat3 specularColorMapTransform;
	varying vec2 vSpecularColorMapUv;
#endif
#ifdef USE_SPECULAR_INTENSITYMAP
	uniform mat3 specularIntensityMapTransform;
	varying vec2 vSpecularIntensityMapUv;
#endif
#ifdef USE_TRANSMISSIONMAP
	uniform mat3 transmissionMapTransform;
	varying vec2 vTransmissionMapUv;
#endif
#ifdef USE_THICKNESSMAP
	uniform mat3 thicknessMapTransform;
	varying vec2 vThicknessMapUv;
#endif`,uv_vertex:`#if defined( USE_UV ) || defined( USE_ANISOTROPY )
	vUv = vec3( uv, 1 ).xy;
#endif
#ifdef USE_MAP
	vMapUv = ( mapTransform * vec3( MAP_UV, 1 ) ).xy;
#endif
#ifdef USE_ALPHAMAP
	vAlphaMapUv = ( alphaMapTransform * vec3( ALPHAMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_LIGHTMAP
	vLightMapUv = ( lightMapTransform * vec3( LIGHTMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_AOMAP
	vAoMapUv = ( aoMapTransform * vec3( AOMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_BUMPMAP
	vBumpMapUv = ( bumpMapTransform * vec3( BUMPMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_NORMALMAP
	vNormalMapUv = ( normalMapTransform * vec3( NORMALMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_DISPLACEMENTMAP
	vDisplacementMapUv = ( displacementMapTransform * vec3( DISPLACEMENTMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_EMISSIVEMAP
	vEmissiveMapUv = ( emissiveMapTransform * vec3( EMISSIVEMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_METALNESSMAP
	vMetalnessMapUv = ( metalnessMapTransform * vec3( METALNESSMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_ROUGHNESSMAP
	vRoughnessMapUv = ( roughnessMapTransform * vec3( ROUGHNESSMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_ANISOTROPYMAP
	vAnisotropyMapUv = ( anisotropyMapTransform * vec3( ANISOTROPYMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_CLEARCOATMAP
	vClearcoatMapUv = ( clearcoatMapTransform * vec3( CLEARCOATMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_CLEARCOAT_NORMALMAP
	vClearcoatNormalMapUv = ( clearcoatNormalMapTransform * vec3( CLEARCOAT_NORMALMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_CLEARCOAT_ROUGHNESSMAP
	vClearcoatRoughnessMapUv = ( clearcoatRoughnessMapTransform * vec3( CLEARCOAT_ROUGHNESSMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_IRIDESCENCEMAP
	vIridescenceMapUv = ( iridescenceMapTransform * vec3( IRIDESCENCEMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_IRIDESCENCE_THICKNESSMAP
	vIridescenceThicknessMapUv = ( iridescenceThicknessMapTransform * vec3( IRIDESCENCE_THICKNESSMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_SHEEN_COLORMAP
	vSheenColorMapUv = ( sheenColorMapTransform * vec3( SHEEN_COLORMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_SHEEN_ROUGHNESSMAP
	vSheenRoughnessMapUv = ( sheenRoughnessMapTransform * vec3( SHEEN_ROUGHNESSMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_SPECULARMAP
	vSpecularMapUv = ( specularMapTransform * vec3( SPECULARMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_SPECULAR_COLORMAP
	vSpecularColorMapUv = ( specularColorMapTransform * vec3( SPECULAR_COLORMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_SPECULAR_INTENSITYMAP
	vSpecularIntensityMapUv = ( specularIntensityMapTransform * vec3( SPECULAR_INTENSITYMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_TRANSMISSIONMAP
	vTransmissionMapUv = ( transmissionMapTransform * vec3( TRANSMISSIONMAP_UV, 1 ) ).xy;
#endif
#ifdef USE_THICKNESSMAP
	vThicknessMapUv = ( thicknessMapTransform * vec3( THICKNESSMAP_UV, 1 ) ).xy;
#endif`,worldpos_vertex:`#if defined( USE_ENVMAP ) || defined( DISTANCE ) || defined ( USE_SHADOWMAP ) || defined ( USE_TRANSMISSION ) || NUM_SPOT_LIGHT_COORDS > 0
	vec4 worldPosition = vec4( transformed, 1.0 );
	#ifdef USE_BATCHING
		worldPosition = batchingMatrix * worldPosition;
	#endif
	#ifdef USE_INSTANCING
		worldPosition = instanceMatrix * worldPosition;
	#endif
	worldPosition = modelMatrix * worldPosition;
#endif`,background_vert:`varying vec2 vUv;
uniform mat3 uvTransform;
void main() {
	vUv = ( uvTransform * vec3( uv, 1 ) ).xy;
	gl_Position = vec4( position.xy, 1.0, 1.0 );
}`,background_frag:`uniform sampler2D t2D;
uniform float backgroundIntensity;
varying vec2 vUv;
void main() {
	vec4 texColor = texture2D( t2D, vUv );
	#ifdef DECODE_VIDEO_TEXTURE
		texColor = vec4( mix( pow( texColor.rgb * 0.9478672986 + vec3( 0.0521327014 ), vec3( 2.4 ) ), texColor.rgb * 0.0773993808, vec3( lessThanEqual( texColor.rgb, vec3( 0.04045 ) ) ) ), texColor.w );
	#endif
	texColor.rgb *= backgroundIntensity;
	gl_FragColor = texColor;
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
}`,backgroundCube_vert:`varying vec3 vWorldDirection;
#include <common>
void main() {
	vWorldDirection = transformDirection( position, modelMatrix );
	#include <begin_vertex>
	#include <project_vertex>
	gl_Position.z = gl_Position.w;
}`,backgroundCube_frag:`#ifdef ENVMAP_TYPE_CUBE
	uniform samplerCube envMap;
#elif defined( ENVMAP_TYPE_CUBE_UV )
	uniform sampler2D envMap;
#endif
uniform float flipEnvMap;
uniform float backgroundBlurriness;
uniform float backgroundIntensity;
uniform mat3 backgroundRotation;
varying vec3 vWorldDirection;
#include <cube_uv_reflection_fragment>
void main() {
	#ifdef ENVMAP_TYPE_CUBE
		vec4 texColor = textureCube( envMap, backgroundRotation * vec3( flipEnvMap * vWorldDirection.x, vWorldDirection.yz ) );
	#elif defined( ENVMAP_TYPE_CUBE_UV )
		vec4 texColor = textureCubeUV( envMap, backgroundRotation * vWorldDirection, backgroundBlurriness );
	#else
		vec4 texColor = vec4( 0.0, 0.0, 0.0, 1.0 );
	#endif
	texColor.rgb *= backgroundIntensity;
	gl_FragColor = texColor;
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
}`,cube_vert:`varying vec3 vWorldDirection;
#include <common>
void main() {
	vWorldDirection = transformDirection( position, modelMatrix );
	#include <begin_vertex>
	#include <project_vertex>
	gl_Position.z = gl_Position.w;
}`,cube_frag:`uniform samplerCube tCube;
uniform float tFlip;
uniform float opacity;
varying vec3 vWorldDirection;
void main() {
	vec4 texColor = textureCube( tCube, vec3( tFlip * vWorldDirection.x, vWorldDirection.yz ) );
	gl_FragColor = texColor;
	gl_FragColor.a *= opacity;
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
}`,depth_vert:`#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <displacementmap_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
varying vec2 vHighPrecisionZW;
void main() {
	#include <uv_vertex>
	#include <batching_vertex>
	#include <skinbase_vertex>
	#include <morphinstance_vertex>
	#ifdef USE_DISPLACEMENTMAP
		#include <beginnormal_vertex>
		#include <morphnormal_vertex>
		#include <skinnormal_vertex>
	#endif
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <displacementmap_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	vHighPrecisionZW = gl_Position.zw;
}`,depth_frag:`#if DEPTH_PACKING == 3200
	uniform float opacity;
#endif
#include <common>
#include <packing>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
varying vec2 vHighPrecisionZW;
void main() {
	vec4 diffuseColor = vec4( 1.0 );
	#include <clipping_planes_fragment>
	#if DEPTH_PACKING == 3200
		diffuseColor.a = opacity;
	#endif
	#include <map_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	#include <logdepthbuf_fragment>
	#ifdef USE_REVERSED_DEPTH_BUFFER
		float fragCoordZ = vHighPrecisionZW[ 0 ] / vHighPrecisionZW[ 1 ];
	#else
		float fragCoordZ = 0.5 * vHighPrecisionZW[ 0 ] / vHighPrecisionZW[ 1 ] + 0.5;
	#endif
	#if DEPTH_PACKING == 3200
		gl_FragColor = vec4( vec3( 1.0 - fragCoordZ ), opacity );
	#elif DEPTH_PACKING == 3201
		gl_FragColor = packDepthToRGBA( fragCoordZ );
	#elif DEPTH_PACKING == 3202
		gl_FragColor = vec4( packDepthToRGB( fragCoordZ ), 1.0 );
	#elif DEPTH_PACKING == 3203
		gl_FragColor = vec4( packDepthToRG( fragCoordZ ), 0.0, 1.0 );
	#endif
}`,distance_vert:`#define DISTANCE
varying vec3 vWorldPosition;
#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <displacementmap_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	#include <batching_vertex>
	#include <skinbase_vertex>
	#include <morphinstance_vertex>
	#ifdef USE_DISPLACEMENTMAP
		#include <beginnormal_vertex>
		#include <morphnormal_vertex>
		#include <skinnormal_vertex>
	#endif
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <displacementmap_vertex>
	#include <project_vertex>
	#include <worldpos_vertex>
	#include <clipping_planes_vertex>
	vWorldPosition = worldPosition.xyz;
}`,distance_frag:`#define DISTANCE
uniform vec3 referencePosition;
uniform float nearDistance;
uniform float farDistance;
varying vec3 vWorldPosition;
#include <common>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <clipping_planes_pars_fragment>
void main () {
	vec4 diffuseColor = vec4( 1.0 );
	#include <clipping_planes_fragment>
	#include <map_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	float dist = length( vWorldPosition - referencePosition );
	dist = ( dist - nearDistance ) / ( farDistance - nearDistance );
	dist = saturate( dist );
	gl_FragColor = vec4( dist, 0.0, 0.0, 1.0 );
}`,equirect_vert:`varying vec3 vWorldDirection;
#include <common>
void main() {
	vWorldDirection = transformDirection( position, modelMatrix );
	#include <begin_vertex>
	#include <project_vertex>
}`,equirect_frag:`uniform sampler2D tEquirect;
varying vec3 vWorldDirection;
#include <common>
void main() {
	vec3 direction = normalize( vWorldDirection );
	vec2 sampleUV = equirectUv( direction );
	gl_FragColor = texture2D( tEquirect, sampleUV );
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
}`,linedashed_vert:`uniform float scale;
attribute float lineDistance;
varying float vLineDistance;
#include <common>
#include <uv_pars_vertex>
#include <color_pars_vertex>
#include <fog_pars_vertex>
#include <morphtarget_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	vLineDistance = scale * lineDistance;
	#include <uv_vertex>
	#include <color_vertex>
	#include <morphinstance_vertex>
	#include <morphcolor_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	#include <fog_vertex>
}`,linedashed_frag:`uniform vec3 diffuse;
uniform float opacity;
uniform float dashSize;
uniform float totalSize;
varying float vLineDistance;
#include <common>
#include <color_pars_fragment>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <fog_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	if ( mod( vLineDistance, totalSize ) > dashSize ) {
		discard;
	}
	vec3 outgoingLight = vec3( 0.0 );
	#include <logdepthbuf_fragment>
	#include <map_fragment>
	#include <color_fragment>
	outgoingLight = diffuseColor.rgb;
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
}`,meshbasic_vert:`#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <envmap_pars_vertex>
#include <color_pars_vertex>
#include <fog_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	#include <color_vertex>
	#include <morphinstance_vertex>
	#include <morphcolor_vertex>
	#include <batching_vertex>
	#if defined ( USE_ENVMAP ) || defined ( USE_SKINNING )
		#include <beginnormal_vertex>
		#include <morphnormal_vertex>
		#include <skinbase_vertex>
		#include <skinnormal_vertex>
		#include <defaultnormal_vertex>
	#endif
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	#include <worldpos_vertex>
	#include <envmap_vertex>
	#include <fog_vertex>
}`,meshbasic_frag:`uniform vec3 diffuse;
uniform float opacity;
#ifndef FLAT_SHADED
	varying vec3 vNormal;
#endif
#include <common>
#include <dithering_pars_fragment>
#include <color_pars_fragment>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <aomap_pars_fragment>
#include <lightmap_pars_fragment>
#include <envmap_common_pars_fragment>
#include <envmap_pars_fragment>
#include <fog_pars_fragment>
#include <specularmap_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	#include <logdepthbuf_fragment>
	#include <map_fragment>
	#include <color_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	#include <specularmap_fragment>
	ReflectedLight reflectedLight = ReflectedLight( vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ) );
	#ifdef USE_LIGHTMAP
		vec4 lightMapTexel = texture2D( lightMap, vLightMapUv );
		reflectedLight.indirectDiffuse += lightMapTexel.rgb * lightMapIntensity * RECIPROCAL_PI;
	#else
		reflectedLight.indirectDiffuse += vec3( 1.0 );
	#endif
	#include <aomap_fragment>
	reflectedLight.indirectDiffuse *= diffuseColor.rgb;
	vec3 outgoingLight = reflectedLight.indirectDiffuse;
	#include <envmap_fragment>
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
	#include <dithering_fragment>
}`,meshlambert_vert:`#define LAMBERT
varying vec3 vViewPosition;
#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <displacementmap_pars_vertex>
#include <envmap_pars_vertex>
#include <color_pars_vertex>
#include <fog_pars_vertex>
#include <normal_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <shadowmap_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	#include <color_vertex>
	#include <morphinstance_vertex>
	#include <morphcolor_vertex>
	#include <batching_vertex>
	#include <beginnormal_vertex>
	#include <morphnormal_vertex>
	#include <skinbase_vertex>
	#include <skinnormal_vertex>
	#include <defaultnormal_vertex>
	#include <normal_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <displacementmap_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	vViewPosition = - mvPosition.xyz;
	#include <worldpos_vertex>
	#include <envmap_vertex>
	#include <shadowmap_vertex>
	#include <fog_vertex>
}`,meshlambert_frag:`#define LAMBERT
uniform vec3 diffuse;
uniform vec3 emissive;
uniform float opacity;
#include <common>
#include <dithering_pars_fragment>
#include <color_pars_fragment>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <aomap_pars_fragment>
#include <lightmap_pars_fragment>
#include <emissivemap_pars_fragment>
#include <cube_uv_reflection_fragment>
#include <envmap_common_pars_fragment>
#include <envmap_pars_fragment>
#include <envmap_physical_pars_fragment>
#include <fog_pars_fragment>
#include <bsdfs>
#include <lights_pars_begin>
#include <normal_pars_fragment>
#include <lights_lambert_pars_fragment>
#include <shadowmap_pars_fragment>
#include <bumpmap_pars_fragment>
#include <normalmap_pars_fragment>
#include <specularmap_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	ReflectedLight reflectedLight = ReflectedLight( vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ) );
	vec3 totalEmissiveRadiance = emissive;
	#include <logdepthbuf_fragment>
	#include <map_fragment>
	#include <color_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	#include <specularmap_fragment>
	#include <normal_fragment_begin>
	#include <normal_fragment_maps>
	#include <emissivemap_fragment>
	#include <lights_lambert_fragment>
	#include <lights_fragment_begin>
	#include <lights_fragment_maps>
	#include <lights_fragment_end>
	#include <aomap_fragment>
	vec3 outgoingLight = reflectedLight.directDiffuse + reflectedLight.indirectDiffuse + totalEmissiveRadiance;
	#include <envmap_fragment>
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
	#include <dithering_fragment>
}`,meshmatcap_vert:`#define MATCAP
varying vec3 vViewPosition;
#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <color_pars_vertex>
#include <displacementmap_pars_vertex>
#include <fog_pars_vertex>
#include <normal_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	#include <color_vertex>
	#include <morphinstance_vertex>
	#include <morphcolor_vertex>
	#include <batching_vertex>
	#include <beginnormal_vertex>
	#include <morphnormal_vertex>
	#include <skinbase_vertex>
	#include <skinnormal_vertex>
	#include <defaultnormal_vertex>
	#include <normal_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <displacementmap_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	#include <fog_vertex>
	vViewPosition = - mvPosition.xyz;
}`,meshmatcap_frag:`#define MATCAP
uniform vec3 diffuse;
uniform float opacity;
uniform sampler2D matcap;
varying vec3 vViewPosition;
#include <common>
#include <dithering_pars_fragment>
#include <color_pars_fragment>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <fog_pars_fragment>
#include <normal_pars_fragment>
#include <bumpmap_pars_fragment>
#include <normalmap_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	#include <logdepthbuf_fragment>
	#include <map_fragment>
	#include <color_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	#include <normal_fragment_begin>
	#include <normal_fragment_maps>
	vec3 viewDir = normalize( vViewPosition );
	vec3 x = normalize( vec3( viewDir.z, 0.0, - viewDir.x ) );
	vec3 y = cross( viewDir, x );
	vec2 uv = vec2( dot( x, normal ), dot( y, normal ) ) * 0.495 + 0.5;
	#ifdef USE_MATCAP
		vec4 matcapColor = texture2D( matcap, uv );
	#else
		vec4 matcapColor = vec4( vec3( mix( 0.2, 0.8, uv.y ) ), 1.0 );
	#endif
	vec3 outgoingLight = diffuseColor.rgb * matcapColor.rgb;
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
	#include <dithering_fragment>
}`,meshnormal_vert:`#define NORMAL
#if defined( FLAT_SHADED ) || defined( USE_BUMPMAP ) || defined( USE_NORMALMAP_TANGENTSPACE )
	varying vec3 vViewPosition;
#endif
#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <displacementmap_pars_vertex>
#include <normal_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	#include <batching_vertex>
	#include <beginnormal_vertex>
	#include <morphinstance_vertex>
	#include <morphnormal_vertex>
	#include <skinbase_vertex>
	#include <skinnormal_vertex>
	#include <defaultnormal_vertex>
	#include <normal_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <displacementmap_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
#if defined( FLAT_SHADED ) || defined( USE_BUMPMAP ) || defined( USE_NORMALMAP_TANGENTSPACE )
	vViewPosition = - mvPosition.xyz;
#endif
}`,meshnormal_frag:`#define NORMAL
uniform float opacity;
#if defined( FLAT_SHADED ) || defined( USE_BUMPMAP ) || defined( USE_NORMALMAP_TANGENTSPACE )
	varying vec3 vViewPosition;
#endif
#include <uv_pars_fragment>
#include <normal_pars_fragment>
#include <bumpmap_pars_fragment>
#include <normalmap_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( 0.0, 0.0, 0.0, opacity );
	#include <clipping_planes_fragment>
	#include <logdepthbuf_fragment>
	#include <normal_fragment_begin>
	#include <normal_fragment_maps>
	gl_FragColor = vec4( normalize( normal ) * 0.5 + 0.5, diffuseColor.a );
	#ifdef OPAQUE
		gl_FragColor.a = 1.0;
	#endif
}`,meshphong_vert:`#define PHONG
varying vec3 vViewPosition;
#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <displacementmap_pars_vertex>
#include <envmap_pars_vertex>
#include <color_pars_vertex>
#include <fog_pars_vertex>
#include <normal_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <shadowmap_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	#include <color_vertex>
	#include <morphcolor_vertex>
	#include <batching_vertex>
	#include <beginnormal_vertex>
	#include <morphinstance_vertex>
	#include <morphnormal_vertex>
	#include <skinbase_vertex>
	#include <skinnormal_vertex>
	#include <defaultnormal_vertex>
	#include <normal_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <displacementmap_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	vViewPosition = - mvPosition.xyz;
	#include <worldpos_vertex>
	#include <envmap_vertex>
	#include <shadowmap_vertex>
	#include <fog_vertex>
}`,meshphong_frag:`#define PHONG
uniform vec3 diffuse;
uniform vec3 emissive;
uniform vec3 specular;
uniform float shininess;
uniform float opacity;
#include <common>
#include <dithering_pars_fragment>
#include <color_pars_fragment>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <aomap_pars_fragment>
#include <lightmap_pars_fragment>
#include <emissivemap_pars_fragment>
#include <cube_uv_reflection_fragment>
#include <envmap_common_pars_fragment>
#include <envmap_pars_fragment>
#include <envmap_physical_pars_fragment>
#include <fog_pars_fragment>
#include <bsdfs>
#include <lights_pars_begin>
#include <normal_pars_fragment>
#include <lights_phong_pars_fragment>
#include <shadowmap_pars_fragment>
#include <bumpmap_pars_fragment>
#include <normalmap_pars_fragment>
#include <specularmap_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	ReflectedLight reflectedLight = ReflectedLight( vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ) );
	vec3 totalEmissiveRadiance = emissive;
	#include <logdepthbuf_fragment>
	#include <map_fragment>
	#include <color_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	#include <specularmap_fragment>
	#include <normal_fragment_begin>
	#include <normal_fragment_maps>
	#include <emissivemap_fragment>
	#include <lights_phong_fragment>
	#include <lights_fragment_begin>
	#include <lights_fragment_maps>
	#include <lights_fragment_end>
	#include <aomap_fragment>
	vec3 outgoingLight = reflectedLight.directDiffuse + reflectedLight.indirectDiffuse + reflectedLight.directSpecular + reflectedLight.indirectSpecular + totalEmissiveRadiance;
	#include <envmap_fragment>
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
	#include <dithering_fragment>
}`,meshphysical_vert:`#define STANDARD
varying vec3 vViewPosition;
#ifdef USE_TRANSMISSION
	varying vec3 vWorldPosition;
#endif
#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <displacementmap_pars_vertex>
#include <color_pars_vertex>
#include <fog_pars_vertex>
#include <normal_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <shadowmap_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	#include <color_vertex>
	#include <morphinstance_vertex>
	#include <morphcolor_vertex>
	#include <batching_vertex>
	#include <beginnormal_vertex>
	#include <morphnormal_vertex>
	#include <skinbase_vertex>
	#include <skinnormal_vertex>
	#include <defaultnormal_vertex>
	#include <normal_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <displacementmap_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	vViewPosition = - mvPosition.xyz;
	#include <worldpos_vertex>
	#include <shadowmap_vertex>
	#include <fog_vertex>
#ifdef USE_TRANSMISSION
	vWorldPosition = worldPosition.xyz;
#endif
}`,meshphysical_frag:`#define STANDARD
#ifdef PHYSICAL
	#define IOR
	#define USE_SPECULAR
#endif
uniform vec3 diffuse;
uniform vec3 emissive;
uniform float roughness;
uniform float metalness;
uniform float opacity;
#ifdef IOR
	uniform float ior;
#endif
#ifdef USE_SPECULAR
	uniform float specularIntensity;
	uniform vec3 specularColor;
	#ifdef USE_SPECULAR_COLORMAP
		uniform sampler2D specularColorMap;
	#endif
	#ifdef USE_SPECULAR_INTENSITYMAP
		uniform sampler2D specularIntensityMap;
	#endif
#endif
#ifdef USE_CLEARCOAT
	uniform float clearcoat;
	uniform float clearcoatRoughness;
#endif
#ifdef USE_DISPERSION
	uniform float dispersion;
#endif
#ifdef USE_IRIDESCENCE
	uniform float iridescence;
	uniform float iridescenceIOR;
	uniform float iridescenceThicknessMinimum;
	uniform float iridescenceThicknessMaximum;
#endif
#ifdef USE_SHEEN
	uniform vec3 sheenColor;
	uniform float sheenRoughness;
	#ifdef USE_SHEEN_COLORMAP
		uniform sampler2D sheenColorMap;
	#endif
	#ifdef USE_SHEEN_ROUGHNESSMAP
		uniform sampler2D sheenRoughnessMap;
	#endif
#endif
#ifdef USE_ANISOTROPY
	uniform vec2 anisotropyVector;
	#ifdef USE_ANISOTROPYMAP
		uniform sampler2D anisotropyMap;
	#endif
#endif
varying vec3 vViewPosition;
#include <common>
#include <dithering_pars_fragment>
#include <color_pars_fragment>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <aomap_pars_fragment>
#include <lightmap_pars_fragment>
#include <emissivemap_pars_fragment>
#include <iridescence_fragment>
#include <cube_uv_reflection_fragment>
#include <envmap_common_pars_fragment>
#include <envmap_physical_pars_fragment>
#include <fog_pars_fragment>
#include <lights_pars_begin>
#include <normal_pars_fragment>
#include <lights_physical_pars_fragment>
#include <transmission_pars_fragment>
#include <shadowmap_pars_fragment>
#include <bumpmap_pars_fragment>
#include <normalmap_pars_fragment>
#include <clearcoat_pars_fragment>
#include <iridescence_pars_fragment>
#include <roughnessmap_pars_fragment>
#include <metalnessmap_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	ReflectedLight reflectedLight = ReflectedLight( vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ) );
	vec3 totalEmissiveRadiance = emissive;
	#include <logdepthbuf_fragment>
	#include <map_fragment>
	#include <color_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	#include <roughnessmap_fragment>
	#include <metalnessmap_fragment>
	#include <normal_fragment_begin>
	#include <normal_fragment_maps>
	#include <clearcoat_normal_fragment_begin>
	#include <clearcoat_normal_fragment_maps>
	#include <emissivemap_fragment>
	#include <lights_physical_fragment>
	#include <lights_fragment_begin>
	#include <lights_fragment_maps>
	#include <lights_fragment_end>
	#include <aomap_fragment>
	vec3 totalDiffuse = reflectedLight.directDiffuse + reflectedLight.indirectDiffuse;
	vec3 totalSpecular = reflectedLight.directSpecular + reflectedLight.indirectSpecular;
	#include <transmission_fragment>
	vec3 outgoingLight = totalDiffuse + totalSpecular + totalEmissiveRadiance;
	#ifdef USE_SHEEN
 
		outgoingLight = outgoingLight + sheenSpecularDirect + sheenSpecularIndirect;
 
 	#endif
	#ifdef USE_CLEARCOAT
		float dotNVcc = saturate( dot( geometryClearcoatNormal, geometryViewDir ) );
		vec3 Fcc = F_Schlick( material.clearcoatF0, material.clearcoatF90, dotNVcc );
		outgoingLight = outgoingLight * ( 1.0 - material.clearcoat * Fcc ) + ( clearcoatSpecularDirect + clearcoatSpecularIndirect ) * material.clearcoat;
	#endif
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
	#include <dithering_fragment>
}`,meshtoon_vert:`#define TOON
varying vec3 vViewPosition;
#include <common>
#include <batching_pars_vertex>
#include <uv_pars_vertex>
#include <displacementmap_pars_vertex>
#include <color_pars_vertex>
#include <fog_pars_vertex>
#include <normal_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <shadowmap_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	#include <color_vertex>
	#include <morphinstance_vertex>
	#include <morphcolor_vertex>
	#include <batching_vertex>
	#include <beginnormal_vertex>
	#include <morphnormal_vertex>
	#include <skinbase_vertex>
	#include <skinnormal_vertex>
	#include <defaultnormal_vertex>
	#include <normal_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <displacementmap_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	vViewPosition = - mvPosition.xyz;
	#include <worldpos_vertex>
	#include <shadowmap_vertex>
	#include <fog_vertex>
}`,meshtoon_frag:`#define TOON
uniform vec3 diffuse;
uniform vec3 emissive;
uniform float opacity;
#include <common>
#include <dithering_pars_fragment>
#include <color_pars_fragment>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <aomap_pars_fragment>
#include <lightmap_pars_fragment>
#include <emissivemap_pars_fragment>
#include <gradientmap_pars_fragment>
#include <fog_pars_fragment>
#include <bsdfs>
#include <lights_pars_begin>
#include <normal_pars_fragment>
#include <lights_toon_pars_fragment>
#include <shadowmap_pars_fragment>
#include <bumpmap_pars_fragment>
#include <normalmap_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	ReflectedLight reflectedLight = ReflectedLight( vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ), vec3( 0.0 ) );
	vec3 totalEmissiveRadiance = emissive;
	#include <logdepthbuf_fragment>
	#include <map_fragment>
	#include <color_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	#include <normal_fragment_begin>
	#include <normal_fragment_maps>
	#include <emissivemap_fragment>
	#include <lights_toon_fragment>
	#include <lights_fragment_begin>
	#include <lights_fragment_maps>
	#include <lights_fragment_end>
	#include <aomap_fragment>
	vec3 outgoingLight = reflectedLight.directDiffuse + reflectedLight.indirectDiffuse + totalEmissiveRadiance;
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
	#include <dithering_fragment>
}`,points_vert:`uniform float size;
uniform float scale;
#include <common>
#include <color_pars_vertex>
#include <fog_pars_vertex>
#include <morphtarget_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
#ifdef USE_POINTS_UV
	varying vec2 vUv;
	uniform mat3 uvTransform;
#endif
void main() {
	#ifdef USE_POINTS_UV
		vUv = ( uvTransform * vec3( uv, 1 ) ).xy;
	#endif
	#include <color_vertex>
	#include <morphinstance_vertex>
	#include <morphcolor_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <project_vertex>
	gl_PointSize = size;
	#ifdef USE_SIZEATTENUATION
		bool isPerspective = isPerspectiveMatrix( projectionMatrix );
		if ( isPerspective ) gl_PointSize *= ( scale / - mvPosition.z );
	#endif
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	#include <worldpos_vertex>
	#include <fog_vertex>
}`,points_frag:`uniform vec3 diffuse;
uniform float opacity;
#include <common>
#include <color_pars_fragment>
#include <map_particle_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <fog_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	vec3 outgoingLight = vec3( 0.0 );
	#include <logdepthbuf_fragment>
	#include <map_particle_fragment>
	#include <color_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	outgoingLight = diffuseColor.rgb;
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
}`,shadow_vert:`#include <common>
#include <batching_pars_vertex>
#include <fog_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <shadowmap_pars_vertex>
void main() {
	#include <batching_vertex>
	#include <beginnormal_vertex>
	#include <morphinstance_vertex>
	#include <morphnormal_vertex>
	#include <skinbase_vertex>
	#include <skinnormal_vertex>
	#include <defaultnormal_vertex>
	#include <begin_vertex>
	#include <morphtarget_vertex>
	#include <skinning_vertex>
	#include <project_vertex>
	#include <logdepthbuf_vertex>
	#include <worldpos_vertex>
	#include <shadowmap_vertex>
	#include <fog_vertex>
}`,shadow_frag:`uniform vec3 color;
uniform float opacity;
#include <common>
#include <fog_pars_fragment>
#include <bsdfs>
#include <lights_pars_begin>
#include <logdepthbuf_pars_fragment>
#include <shadowmap_pars_fragment>
#include <shadowmask_pars_fragment>
void main() {
	#include <logdepthbuf_fragment>
	gl_FragColor = vec4( color, opacity * ( 1.0 - getShadowMask() ) );
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
	#include <premultiplied_alpha_fragment>
}`,sprite_vert:`uniform float rotation;
uniform vec2 center;
#include <common>
#include <uv_pars_vertex>
#include <fog_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
void main() {
	#include <uv_vertex>
	vec4 mvPosition = modelViewMatrix[ 3 ];
	vec2 scale = vec2( length( modelMatrix[ 0 ].xyz ), length( modelMatrix[ 1 ].xyz ) );
	#ifndef USE_SIZEATTENUATION
		bool isPerspective = isPerspectiveMatrix( projectionMatrix );
		if ( isPerspective ) scale *= - mvPosition.z;
	#endif
	vec2 alignedPosition = ( position.xy - ( center - vec2( 0.5 ) ) ) * scale;
	vec2 rotatedPosition;
	rotatedPosition.x = cos( rotation ) * alignedPosition.x - sin( rotation ) * alignedPosition.y;
	rotatedPosition.y = sin( rotation ) * alignedPosition.x + cos( rotation ) * alignedPosition.y;
	mvPosition.xy += rotatedPosition;
	gl_Position = projectionMatrix * mvPosition;
	#include <logdepthbuf_vertex>
	#include <clipping_planes_vertex>
	#include <fog_vertex>
}`,sprite_frag:`uniform vec3 diffuse;
uniform float opacity;
#include <common>
#include <uv_pars_fragment>
#include <map_pars_fragment>
#include <alphamap_pars_fragment>
#include <alphatest_pars_fragment>
#include <alphahash_pars_fragment>
#include <fog_pars_fragment>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
void main() {
	vec4 diffuseColor = vec4( diffuse, opacity );
	#include <clipping_planes_fragment>
	vec3 outgoingLight = vec3( 0.0 );
	#include <logdepthbuf_fragment>
	#include <map_fragment>
	#include <alphamap_fragment>
	#include <alphatest_fragment>
	#include <alphahash_fragment>
	outgoingLight = diffuseColor.rgb;
	#include <opaque_fragment>
	#include <tonemapping_fragment>
	#include <colorspace_fragment>
	#include <fog_fragment>
}`},Ye={common:{diffuse:{value:new Ze(16777215)},opacity:{value:1},map:{value:null},mapTransform:{value:new Dt},alphaMap:{value:null},alphaMapTransform:{value:new Dt},alphaTest:{value:0}},specularmap:{specularMap:{value:null},specularMapTransform:{value:new Dt}},envmap:{envMap:{value:null},envMapRotation:{value:new Dt},flipEnvMap:{value:-1},reflectivity:{value:1},ior:{value:1.5},refractionRatio:{value:.98},dfgLUT:{value:null}},aomap:{aoMap:{value:null},aoMapIntensity:{value:1},aoMapTransform:{value:new Dt}},lightmap:{lightMap:{value:null},lightMapIntensity:{value:1},lightMapTransform:{value:new Dt}},bumpmap:{bumpMap:{value:null},bumpMapTransform:{value:new Dt},bumpScale:{value:1}},normalmap:{normalMap:{value:null},normalMapTransform:{value:new Dt},normalScale:{value:new Ne(1,1)}},displacementmap:{displacementMap:{value:null},displacementMapTransform:{value:new Dt},displacementScale:{value:1},displacementBias:{value:0}},emissivemap:{emissiveMap:{value:null},emissiveMapTransform:{value:new Dt}},metalnessmap:{metalnessMap:{value:null},metalnessMapTransform:{value:new Dt}},roughnessmap:{roughnessMap:{value:null},roughnessMapTransform:{value:new Dt}},gradientmap:{gradientMap:{value:null}},fog:{fogDensity:{value:25e-5},fogNear:{value:1},fogFar:{value:2e3},fogColor:{value:new Ze(16777215)}},lights:{ambientLightColor:{value:[]},lightProbe:{value:[]},directionalLights:{value:[],properties:{direction:{},color:{}}},directionalLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},directionalShadowMatrix:{value:[]},spotLights:{value:[],properties:{color:{},position:{},direction:{},distance:{},coneCos:{},penumbraCos:{},decay:{}}},spotLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},spotLightMap:{value:[]},spotLightMatrix:{value:[]},pointLights:{value:[],properties:{color:{},position:{},decay:{},distance:{}}},pointLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{},shadowCameraNear:{},shadowCameraFar:{}}},pointShadowMatrix:{value:[]},hemisphereLights:{value:[],properties:{direction:{},skyColor:{},groundColor:{}}},rectAreaLights:{value:[],properties:{color:{},position:{},width:{},height:{}}},ltc_1:{value:null},ltc_2:{value:null}},points:{diffuse:{value:new Ze(16777215)},opacity:{value:1},size:{value:1},scale:{value:1},map:{value:null},alphaMap:{value:null},alphaMapTransform:{value:new Dt},alphaTest:{value:0},uvTransform:{value:new Dt}},sprite:{diffuse:{value:new Ze(16777215)},opacity:{value:1},center:{value:new Ne(.5,.5)},rotation:{value:0},map:{value:null},mapTransform:{value:new Dt},alphaMap:{value:null},alphaMapTransform:{value:new Dt},alphaTest:{value:0}}},lr={basic:{uniforms:Qn([Ye.common,Ye.specularmap,Ye.envmap,Ye.aomap,Ye.lightmap,Ye.fog]),vertexShader:Bt.meshbasic_vert,fragmentShader:Bt.meshbasic_frag},lambert:{uniforms:Qn([Ye.common,Ye.specularmap,Ye.envmap,Ye.aomap,Ye.lightmap,Ye.emissivemap,Ye.bumpmap,Ye.normalmap,Ye.displacementmap,Ye.fog,Ye.lights,{emissive:{value:new Ze(0)},envMapIntensity:{value:1}}]),vertexShader:Bt.meshlambert_vert,fragmentShader:Bt.meshlambert_frag},phong:{uniforms:Qn([Ye.common,Ye.specularmap,Ye.envmap,Ye.aomap,Ye.lightmap,Ye.emissivemap,Ye.bumpmap,Ye.normalmap,Ye.displacementmap,Ye.fog,Ye.lights,{emissive:{value:new Ze(0)},specular:{value:new Ze(1118481)},shininess:{value:30},envMapIntensity:{value:1}}]),vertexShader:Bt.meshphong_vert,fragmentShader:Bt.meshphong_frag},standard:{uniforms:Qn([Ye.common,Ye.envmap,Ye.aomap,Ye.lightmap,Ye.emissivemap,Ye.bumpmap,Ye.normalmap,Ye.displacementmap,Ye.roughnessmap,Ye.metalnessmap,Ye.fog,Ye.lights,{emissive:{value:new Ze(0)},roughness:{value:1},metalness:{value:0},envMapIntensity:{value:1}}]),vertexShader:Bt.meshphysical_vert,fragmentShader:Bt.meshphysical_frag},toon:{uniforms:Qn([Ye.common,Ye.aomap,Ye.lightmap,Ye.emissivemap,Ye.bumpmap,Ye.normalmap,Ye.displacementmap,Ye.gradientmap,Ye.fog,Ye.lights,{emissive:{value:new Ze(0)}}]),vertexShader:Bt.meshtoon_vert,fragmentShader:Bt.meshtoon_frag},matcap:{uniforms:Qn([Ye.common,Ye.bumpmap,Ye.normalmap,Ye.displacementmap,Ye.fog,{matcap:{value:null}}]),vertexShader:Bt.meshmatcap_vert,fragmentShader:Bt.meshmatcap_frag},points:{uniforms:Qn([Ye.points,Ye.fog]),vertexShader:Bt.points_vert,fragmentShader:Bt.points_frag},dashed:{uniforms:Qn([Ye.common,Ye.fog,{scale:{value:1},dashSize:{value:1},totalSize:{value:2}}]),vertexShader:Bt.linedashed_vert,fragmentShader:Bt.linedashed_frag},depth:{uniforms:Qn([Ye.common,Ye.displacementmap]),vertexShader:Bt.depth_vert,fragmentShader:Bt.depth_frag},normal:{uniforms:Qn([Ye.common,Ye.bumpmap,Ye.normalmap,Ye.displacementmap,{opacity:{value:1}}]),vertexShader:Bt.meshnormal_vert,fragmentShader:Bt.meshnormal_frag},sprite:{uniforms:Qn([Ye.sprite,Ye.fog]),vertexShader:Bt.sprite_vert,fragmentShader:Bt.sprite_frag},background:{uniforms:{uvTransform:{value:new Dt},t2D:{value:null},backgroundIntensity:{value:1}},vertexShader:Bt.background_vert,fragmentShader:Bt.background_frag},backgroundCube:{uniforms:{envMap:{value:null},flipEnvMap:{value:-1},backgroundBlurriness:{value:0},backgroundIntensity:{value:1},backgroundRotation:{value:new Dt}},vertexShader:Bt.backgroundCube_vert,fragmentShader:Bt.backgroundCube_frag},cube:{uniforms:{tCube:{value:null},tFlip:{value:-1},opacity:{value:1}},vertexShader:Bt.cube_vert,fragmentShader:Bt.cube_frag},equirect:{uniforms:{tEquirect:{value:null}},vertexShader:Bt.equirect_vert,fragmentShader:Bt.equirect_frag},distance:{uniforms:Qn([Ye.common,Ye.displacementmap,{referencePosition:{value:new P},nearDistance:{value:1},farDistance:{value:1e3}}]),vertexShader:Bt.distance_vert,fragmentShader:Bt.distance_frag},shadow:{uniforms:Qn([Ye.lights,Ye.fog,{color:{value:new Ze(0)},opacity:{value:1}}]),vertexShader:Bt.shadow_vert,fragmentShader:Bt.shadow_frag}};lr.physical={uniforms:Qn([lr.standard.uniforms,{clearcoat:{value:0},clearcoatMap:{value:null},clearcoatMapTransform:{value:new Dt},clearcoatNormalMap:{value:null},clearcoatNormalMapTransform:{value:new Dt},clearcoatNormalScale:{value:new Ne(1,1)},clearcoatRoughness:{value:0},clearcoatRoughnessMap:{value:null},clearcoatRoughnessMapTransform:{value:new Dt},dispersion:{value:0},iridescence:{value:0},iridescenceMap:{value:null},iridescenceMapTransform:{value:new Dt},iridescenceIOR:{value:1.3},iridescenceThicknessMinimum:{value:100},iridescenceThicknessMaximum:{value:400},iridescenceThicknessMap:{value:null},iridescenceThicknessMapTransform:{value:new Dt},sheen:{value:0},sheenColor:{value:new Ze(0)},sheenColorMap:{value:null},sheenColorMapTransform:{value:new Dt},sheenRoughness:{value:1},sheenRoughnessMap:{value:null},sheenRoughnessMapTransform:{value:new Dt},transmission:{value:0},transmissionMap:{value:null},transmissionMapTransform:{value:new Dt},transmissionSamplerSize:{value:new Ne},transmissionSamplerMap:{value:null},thickness:{value:0},thicknessMap:{value:null},thicknessMapTransform:{value:new Dt},attenuationDistance:{value:0},attenuationColor:{value:new Ze(0)},specularColor:{value:new Ze(1,1,1)},specularColorMap:{value:null},specularColorMapTransform:{value:new Dt},specularIntensity:{value:1},specularIntensityMap:{value:null},specularIntensityMapTransform:{value:new Dt},anisotropyVector:{value:new Ne},anisotropyMap:{value:null},anisotropyMapTransform:{value:new Dt}}]),vertexShader:Bt.meshphysical_vert,fragmentShader:Bt.meshphysical_frag};var Ih={r:0,b:0,g:0},Fs=new $n,t1=new lt;function n1(r,e,t,n,i,s){let a=new Ze(0),o,h,l=i===!0?0:1,d=null,f=0,v=null;function g(x){let u=x.isScene===!0?x.background:null;if(u&&u.isTexture){let m=x.backgroundBlurriness>0;u=e.get(u,m)}return u}function M(x,u){x.getRGB(Ih,mp(r)),t.buffers.color.setClear(Ih.r,Ih.g,Ih.b,u,s)}return{getClearColor:function(){return a},setClearColor:function(x,u=1){a.set(x),l=u,M(a,l)},getClearAlpha:function(){return l},setClearAlpha:function(x){l=x,M(a,l)},render:function(x){let u=!1,m=g(x);m===null?M(a,l):m&&m.isColor&&(M(m,1),u=!0);let _=r.xr.getEnvironmentBlendMode();_==="additive"?t.buffers.color.setClear(0,0,0,1,s):_==="alpha-blend"&&t.buffers.color.setClear(0,0,0,0,s),(r.autoClear||u)&&(t.buffers.depth.setTest(!0),t.buffers.depth.setMask(!0),t.buffers.color.setMask(!0),r.clear(r.autoClearColor,r.autoClearDepth,r.autoClearStencil))},addToRenderList:function(x,u){let m=g(u);m&&(m.isCubeTexture||m.mapping===ol)?(h===void 0&&(h=new Gt(new Vn(1,1,1),new li({name:"BackgroundCubeMaterial",uniforms:Ns(lr.backgroundCube.uniforms),vertexShader:lr.backgroundCube.vertexShader,fragmentShader:lr.backgroundCube.fragmentShader,side:di,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),h.geometry.deleteAttribute("normal"),h.geometry.deleteAttribute("uv"),h.onBeforeRender=function(_,S,w){this.matrixWorld.copyPosition(w.matrixWorld)},Object.defineProperty(h.material,"envMap",{get:function(){return this.uniforms.envMap.value}}),n.update(h)),Fs.copy(u.backgroundRotation),Fs.x*=-1,Fs.y*=-1,Fs.z*=-1,m.isCubeTexture&&m.isRenderTargetTexture===!1&&(Fs.y*=-1,Fs.z*=-1),h.material.uniforms.envMap.value=m,h.material.uniforms.flipEnvMap.value=m.isCubeTexture&&m.isRenderTargetTexture===!1?-1:1,h.material.uniforms.backgroundBlurriness.value=u.backgroundBlurriness,h.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,h.material.uniforms.backgroundRotation.value.setFromMatrix4(t1.makeRotationFromEuler(Fs)),h.material.toneMapped=Xt.getTransfer(m.colorSpace)!==tn,d===m&&f===m.version&&v===r.toneMapping||(h.material.needsUpdate=!0,d=m,f=m.version,v=r.toneMapping),h.layers.enableAll(),x.unshift(h,h.geometry,h.material,0,0,null)):m&&m.isTexture&&(o===void 0&&(o=new Gt(new oi(2,2),new li({name:"BackgroundMaterial",uniforms:Ns(lr.background.uniforms),vertexShader:lr.background.vertexShader,fragmentShader:lr.background.fragmentShader,side:Ua,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),o.geometry.deleteAttribute("normal"),Object.defineProperty(o.material,"map",{get:function(){return this.uniforms.t2D.value}}),n.update(o)),o.material.uniforms.t2D.value=m,o.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,o.material.toneMapped=Xt.getTransfer(m.colorSpace)!==tn,m.matrixAutoUpdate===!0&&m.updateMatrix(),o.material.uniforms.uvTransform.value.copy(m.matrix),d===m&&f===m.version&&v===r.toneMapping||(o.material.needsUpdate=!0,d=m,f=m.version,v=r.toneMapping),o.layers.enableAll(),x.unshift(o,o.geometry,o.material,0,0,null))},dispose:function(){h!==void 0&&(h.geometry.dispose(),h.material.dispose(),h=void 0),o!==void 0&&(o.geometry.dispose(),o.material.dispose(),o=void 0)}}}function i1(r,e){let t=r.getParameter(r.MAX_VERTEX_ATTRIBS),n={},i=l(null),s=i,a=!1;function o(m){return r.bindVertexArray(m)}function h(m){return r.deleteVertexArray(m)}function l(m){let _=[],S=[],w=[];for(let A=0;A<t;A++)_[A]=0,S[A]=0,w[A]=0;return{geometry:null,program:null,wireframe:!1,newAttributes:_,enabledAttributes:S,attributeDivisors:w,object:m,attributes:{},index:null}}function d(){let m=s.newAttributes;for(let _=0,S=m.length;_<S;_++)m[_]=0}function f(m){v(m,0)}function v(m,_){let S=s.newAttributes,w=s.enabledAttributes,A=s.attributeDivisors;S[m]=1,w[m]===0&&(r.enableVertexAttribArray(m),w[m]=1),A[m]!==_&&(r.vertexAttribDivisor(m,_),A[m]=_)}function g(){let m=s.newAttributes,_=s.enabledAttributes;for(let S=0,w=_.length;S<w;S++)_[S]!==m[S]&&(r.disableVertexAttribArray(S),_[S]=0)}function M(m,_,S,w,A,C,z){z===!0?r.vertexAttribIPointer(m,_,S,A,C):r.vertexAttribPointer(m,_,S,w,A,C)}function x(){u(),a=!0,s!==i&&(s=i,o(s.object))}function u(){i.geometry=null,i.program=null,i.wireframe=!1}return{setup:function(m,_,S,w,A){let C=!1,z=(function(V,F,J,ae){let ie=ae.wireframe===!0,Q=n[F.id];Q===void 0&&(Q={},n[F.id]=Q);let re=V.isInstancedMesh===!0?V.id:0,ce=Q[re];ce===void 0&&(ce={},Q[re]=ce);let ue=ce[J.id];ue===void 0&&(ue={},ce[J.id]=ue);let ee=ue[ie];return ee===void 0&&(ee=l(r.createVertexArray()),ue[ie]=ee),ee})(m,w,S,_);s!==z&&(s=z,o(s.object)),C=(function(V,F,J,ae){let ie=s.attributes,Q=F.attributes,re=0,ce=J.getAttributes();for(let ue in ce)if(ce[ue].location>=0){let ee=ie[ue],ve=Q[ue];if(ve===void 0&&(ue==="instanceMatrix"&&V.instanceMatrix&&(ve=V.instanceMatrix),ue==="instanceColor"&&V.instanceColor&&(ve=V.instanceColor)),ee===void 0||ee.attribute!==ve||ve&&ee.data!==ve.data)return!0;re++}return s.attributesNum!==re||s.index!==ae})(m,w,S,A),C&&(function(V,F,J,ae){let ie={},Q=F.attributes,re=0,ce=J.getAttributes();for(let ue in ce)if(ce[ue].location>=0){let ee=Q[ue];ee===void 0&&(ue==="instanceMatrix"&&V.instanceMatrix&&(ee=V.instanceMatrix),ue==="instanceColor"&&V.instanceColor&&(ee=V.instanceColor));let ve={};ve.attribute=ee,ee&&ee.data&&(ve.data=ee.data),ie[ue]=ve,re++}s.attributes=ie,s.attributesNum=re,s.index=ae})(m,w,S,A),A!==null&&e.update(A,r.ELEMENT_ARRAY_BUFFER),(C||a)&&(a=!1,(function(V,F,J,ae){d();let ie=ae.attributes,Q=J.getAttributes(),re=F.defaultAttributeValues;for(let ce in Q){let ue=Q[ce];if(ue.location>=0){let ee=ie[ce];if(ee===void 0&&(ce==="instanceMatrix"&&V.instanceMatrix&&(ee=V.instanceMatrix),ce==="instanceColor"&&V.instanceColor&&(ee=V.instanceColor)),ee!==void 0){let ve=ee.normalized,_e=ee.itemSize,ze=e.get(ee);if(ze===void 0)continue;let Be=ze.buffer,pe=ze.type,Ee=ze.bytesPerElement,Pe=pe===r.INT||pe===r.UNSIGNED_INT||ee.gpuType===xh;if(ee.isInterleavedBufferAttribute){let Fe=ee.data,Ke=Fe.stride,We=ee.offset;if(Fe.isInstancedInterleavedBuffer){for(let D=0;D<ue.locationSize;D++)v(ue.location+D,Fe.meshPerAttribute);V.isInstancedMesh!==!0&&ae._maxInstanceCount===void 0&&(ae._maxInstanceCount=Fe.meshPerAttribute*Fe.count)}else for(let D=0;D<ue.locationSize;D++)f(ue.location+D);r.bindBuffer(r.ARRAY_BUFFER,Be);for(let D=0;D<ue.locationSize;D++)M(ue.location+D,_e/ue.locationSize,pe,ve,Ke*Ee,(We+_e/ue.locationSize*D)*Ee,Pe)}else{if(ee.isInstancedBufferAttribute){for(let Fe=0;Fe<ue.locationSize;Fe++)v(ue.location+Fe,ee.meshPerAttribute);V.isInstancedMesh!==!0&&ae._maxInstanceCount===void 0&&(ae._maxInstanceCount=ee.meshPerAttribute*ee.count)}else for(let Fe=0;Fe<ue.locationSize;Fe++)f(ue.location+Fe);r.bindBuffer(r.ARRAY_BUFFER,Be);for(let Fe=0;Fe<ue.locationSize;Fe++)M(ue.location+Fe,_e/ue.locationSize,pe,ve,_e*Ee,_e/ue.locationSize*Fe*Ee,Pe)}}else if(re!==void 0){let ve=re[ce];if(ve!==void 0)switch(ve.length){case 2:r.vertexAttrib2fv(ue.location,ve);break;case 3:r.vertexAttrib3fv(ue.location,ve);break;case 4:r.vertexAttrib4fv(ue.location,ve);break;default:r.vertexAttrib1fv(ue.location,ve)}}}}g()})(m,_,S,w),A!==null&&r.bindBuffer(r.ELEMENT_ARRAY_BUFFER,e.get(A).buffer))},reset:x,resetDefaultState:u,dispose:function(){x();for(let m in n){let _=n[m];for(let S in _){let w=_[S];for(let A in w){let C=w[A];for(let z in C)h(C[z].object),delete C[z];delete w[A]}}delete n[m]}},releaseStatesOfGeometry:function(m){if(n[m.id]===void 0)return;let _=n[m.id];for(let S in _){let w=_[S];for(let A in w){let C=w[A];for(let z in C)h(C[z].object),delete C[z];delete w[A]}}delete n[m.id]},releaseStatesOfObject:function(m){for(let _ in n){let S=n[_],w=m.isInstancedMesh===!0?m.id:0,A=S[w];if(A!==void 0){for(let C in A){let z=A[C];for(let V in z)h(z[V].object),delete z[V];delete A[C]}delete S[w],Object.keys(S).length===0&&delete n[_]}}},releaseStatesOfProgram:function(m){for(let _ in n){let S=n[_];for(let w in S){let A=S[w];if(A[m.id]===void 0)continue;let C=A[m.id];for(let z in C)h(C[z].object),delete C[z];delete A[m.id]}}},initAttributes:d,enableAttribute:f,disableUnusedAttributes:g}}function r1(r,e,t){let n;function i(s,a,o){o!==0&&(r.drawArraysInstanced(n,s,a,o),t.update(a,n,o))}this.setMode=function(s){n=s},this.render=function(s,a){r.drawArrays(n,s,a),t.update(a,n,1)},this.renderInstances=i,this.renderMultiDraw=function(s,a,o){if(o===0)return;e.get("WEBGL_multi_draw").multiDrawArraysWEBGL(n,s,0,a,0,o);let h=0;for(let l=0;l<o;l++)h+=a[l];t.update(h,n,1)},this.renderMultiDrawInstances=function(s,a,o,h){if(o===0)return;let l=e.get("WEBGL_multi_draw");if(l===null)for(let d=0;d<s.length;d++)i(s[d],a[d],h[d]);else{l.multiDrawArraysInstancedWEBGL(n,s,0,a,0,h,0,o);let d=0;for(let f=0;f<o;f++)d+=a[f]*h[f];t.update(d,n,1)}}}function s1(r,e,t,n){let i;function s(h){if(h==="highp"){if(r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.HIGH_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.HIGH_FLOAT).precision>0)return"highp";h="mediump"}return h==="mediump"&&r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.MEDIUM_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.MEDIUM_FLOAT).precision>0?"mediump":"lowp"}let a=t.precision!==void 0?t.precision:"highp",o=s(a);return o!==a&&(_t("WebGLRenderer:",a,"not supported, using",o,"instead."),a=o),{isWebGL2:!0,getMaxAnisotropy:function(){if(i!==void 0)return i;if(e.has("EXT_texture_filter_anisotropic")===!0){let h=e.get("EXT_texture_filter_anisotropic");i=r.getParameter(h.MAX_TEXTURE_MAX_ANISOTROPY_EXT)}else i=0;return i},getMaxPrecision:s,textureFormatReadable:function(h){return h===qi||n.convert(h)===r.getParameter(r.IMPLEMENTATION_COLOR_READ_FORMAT)},textureTypeReadable:function(h){let l=h===Oi&&(e.has("EXT_color_buffer_half_float")||e.has("EXT_color_buffer_float"));return!(h!==Ei&&n.convert(h)!==r.getParameter(r.IMPLEMENTATION_COLOR_READ_TYPE)&&h!==Fi&&!l)},precision:a,logarithmicDepthBuffer:t.logarithmicDepthBuffer===!0,reversedDepthBuffer:t.reversedDepthBuffer===!0&&e.has("EXT_clip_control"),maxTextures:r.getParameter(r.MAX_TEXTURE_IMAGE_UNITS),maxVertexTextures:r.getParameter(r.MAX_VERTEX_TEXTURE_IMAGE_UNITS),maxTextureSize:r.getParameter(r.MAX_TEXTURE_SIZE),maxCubemapSize:r.getParameter(r.MAX_CUBE_MAP_TEXTURE_SIZE),maxAttributes:r.getParameter(r.MAX_VERTEX_ATTRIBS),maxVertexUniforms:r.getParameter(r.MAX_VERTEX_UNIFORM_VECTORS),maxVaryings:r.getParameter(r.MAX_VARYING_VECTORS),maxFragmentUniforms:r.getParameter(r.MAX_FRAGMENT_UNIFORM_VECTORS),maxSamples:r.getParameter(r.MAX_SAMPLES),samples:r.getParameter(r.SAMPLES)}}function a1(r){let e=this,t=null,n=0,i=!1,s=!1,a=new Hn,o=new Dt,h={value:null,needsUpdate:!1};function l(d,f,v,g){let M=d!==null?d.length:0,x=null;if(M!==0){if(x=h.value,g!==!0||x===null){let u=v+4*M,m=f.matrixWorldInverse;o.getNormalMatrix(m),(x===null||x.length<u)&&(x=new Float32Array(u));for(let _=0,S=v;_!==M;++_,S+=4)a.copy(d[_]).applyMatrix4(m,o),a.normal.toArray(x,S),x[S+3]=a.constant}h.value=x,h.needsUpdate=!0}return e.numPlanes=M,e.numIntersection=0,x}this.uniform=h,this.numPlanes=0,this.numIntersection=0,this.init=function(d,f){let v=d.length!==0||f||n!==0||i;return i=f,n=d.length,v},this.beginShadows=function(){s=!0,l(null)},this.endShadows=function(){s=!1},this.setGlobalState=function(d,f){t=l(d,f,0)},this.setState=function(d,f,v){let g=d.clippingPlanes,M=d.clipIntersection,x=d.clipShadows,u=r.get(d);if(!i||g===null||g.length===0||s&&!x)s?l(null):(function(){h.value!==t&&(h.value=t,h.needsUpdate=n>0),e.numPlanes=n,e.numIntersection=0})();else{let m=s?0:n,_=4*m,S=u.clippingState||null;h.value=S,S=l(g,f,_,v);for(let w=0;w!==_;++w)S[w]=t[w];u.clippingState=S,this.numIntersection=M?this.numPlanes:0,this.numPlanes+=m}}}var n0=[.125,.215,.35,.446,.526,.582],cl=20,hl=new Pa,i0=new Ze,_p=null,xp=0,yp=0,Mp=!1,o1=new P,Dh=class{constructor(e){this._renderer=e,this._pingPongRenderTarget=null,this._lodMax=0,this._cubeSize=0,this._sizeLods=[],this._sigmas=[],this._lodMeshes=[],this._backgroundBox=null,this._cubemapMaterial=null,this._equirectMaterial=null,this._blurMaterial=null,this._ggxMaterial=null}fromScene(e,t=0,n=.1,i=100,s={}){let{size:a=256,position:o=o1}=s;_p=this._renderer.getRenderTarget(),xp=this._renderer.getActiveCubeFace(),yp=this._renderer.getActiveMipmapLevel(),Mp=this._renderer.xr.enabled,this._renderer.xr.enabled=!1,this._setSize(a);let h=this._allocateTargets();return h.depthBuffer=!0,this._sceneToCubeUV(e,n,i,h,o),t>0&&this._blur(h,0,0,t),this._applyPMREM(h),this._cleanup(h),h}fromEquirectangular(e,t=null){return this._fromTexture(e,t)}fromCubemap(e,t=null){return this._fromTexture(e,t)}compileCubemapShader(){this._cubemapMaterial===null&&(this._cubemapMaterial=a0(),this._compileMaterial(this._cubemapMaterial))}compileEquirectangularShader(){this._equirectMaterial===null&&(this._equirectMaterial=s0(),this._compileMaterial(this._equirectMaterial))}dispose(){this._dispose(),this._cubemapMaterial!==null&&this._cubemapMaterial.dispose(),this._equirectMaterial!==null&&this._equirectMaterial.dispose(),this._backgroundBox!==null&&(this._backgroundBox.geometry.dispose(),this._backgroundBox.material.dispose())}_setSize(e){this._lodMax=Math.floor(Math.log2(e)),this._cubeSize=Math.pow(2,this._lodMax)}_dispose(){this._blurMaterial!==null&&this._blurMaterial.dispose(),this._ggxMaterial!==null&&this._ggxMaterial.dispose(),this._pingPongRenderTarget!==null&&this._pingPongRenderTarget.dispose();for(let e=0;e<this._lodMeshes.length;e++)this._lodMeshes[e].geometry.dispose()}_cleanup(e){this._renderer.setRenderTarget(_p,xp,yp),this._renderer.xr.enabled=Mp,e.scissorTest=!1,ka(e,0,0,e.width,e.height)}_fromTexture(e,t){e.mapping===Fa||e.mapping===Ps?this._setSize(e.image.length===0?16:e.image[0].width||e.image[0].image.width):this._setSize(e.image.width/4),_p=this._renderer.getRenderTarget(),xp=this._renderer.getActiveCubeFace(),yp=this._renderer.getActiveMipmapLevel(),Mp=this._renderer.xr.enabled,this._renderer.xr.enabled=!1;let n=t||this._allocateTargets();return this._textureToCubeUV(e,n),this._applyPMREM(n),this._cleanup(n),n}_allocateTargets(){let e=3*Math.max(this._cubeSize,112),t=4*this._cubeSize,n={magFilter:Bn,minFilter:Bn,generateMipmaps:!1,type:Oi,format:qi,colorSpace:Ms,depthBuffer:!1},i=r0(e,t,n);if(this._pingPongRenderTarget===null||this._pingPongRenderTarget.width!==e||this._pingPongRenderTarget.height!==t){this._pingPongRenderTarget!==null&&this._dispose(),this._pingPongRenderTarget=r0(e,t,n);let{_lodMax:s}=this;({lodMeshes:this._lodMeshes,sizeLods:this._sizeLods,sigmas:this._sigmas}=(function(a){let o=[],h=[],l=[],d=a,f=a-4+1+n0.length;for(let v=0;v<f;v++){let g=Math.pow(2,d);o.push(g);let M=1/g;v>a-4?M=n0[v-a+4-1]:v===0&&(M=0),h.push(M);let x=1/(g-2),u=-x,m=1+x,_=[u,u,m,u,m,m,u,u,m,m,u,m],S=6,w=6,A=3,C=2,z=1,V=new Float32Array(A*w*S),F=new Float32Array(C*w*S),J=new Float32Array(z*w*S);for(let ie=0;ie<S;ie++){let Q=ie%3*2/3-1,re=ie>2?0:-1,ce=[Q,re,0,Q+2/3,re,0,Q+2/3,re+1,0,Q,re,0,Q+2/3,re+1,0,Q,re+1,0];V.set(ce,A*w*ie),F.set(_,C*w*ie);let ue=[ie,ie,ie,ie,ie,ie];J.set(ue,z*w*ie)}let ae=new zt;ae.setAttribute("position",new on(V,A)),ae.setAttribute("uv",new on(F,C)),ae.setAttribute("faceIndex",new on(J,z)),l.push(new Gt(ae,null)),d>4&&d--}return{lodMeshes:l,sizeLods:o,sigmas:h}})(s)),this._blurMaterial=(function(a,o,h){let l=new Float32Array(cl),d=new P(0,1,0);return new li({name:"SphericalGaussianBlur",defines:{n:cl,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/h,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},samples:{value:1},weights:{value:l},latitudinal:{value:!1},dTheta:{value:0},mipInt:{value:0},poleAxis:{value:d}},vertexShader:Uh(),fragmentShader:`

			precision mediump float;
			precision mediump int;

			varying vec3 vOutputDirection;

			uniform sampler2D envMap;
			uniform int samples;
			uniform float weights[ n ];
			uniform bool latitudinal;
			uniform float dTheta;
			uniform float mipInt;
			uniform vec3 poleAxis;

			#define ENVMAP_TYPE_CUBE_UV
			#include <cube_uv_reflection_fragment>

			vec3 getSample( float theta, vec3 axis ) {

				float cosTheta = cos( theta );
				// Rodrigues' axis-angle rotation
				vec3 sampleDirection = vOutputDirection * cosTheta
					+ cross( axis, vOutputDirection ) * sin( theta )
					+ axis * dot( axis, vOutputDirection ) * ( 1.0 - cosTheta );

				return bilinearCubeUV( envMap, sampleDirection, mipInt );

			}

			void main() {

				vec3 axis = latitudinal ? poleAxis : cross( poleAxis, vOutputDirection );

				if ( all( equal( axis, vec3( 0.0 ) ) ) ) {

					axis = vec3( vOutputDirection.z, 0.0, - vOutputDirection.x );

				}

				axis = normalize( axis );

				gl_FragColor = vec4( 0.0, 0.0, 0.0, 1.0 );
				gl_FragColor.rgb += weights[ 0 ] * getSample( 0.0, axis );

				for ( int i = 1; i < n; i++ ) {

					if ( i >= samples ) {

						break;

					}

					float theta = dTheta * float( i );
					gl_FragColor.rgb += weights[ i ] * getSample( -1.0 * theta, axis );
					gl_FragColor.rgb += weights[ i ] * getSample( theta, axis );

				}

			}
		`,blending:ar,depthTest:!1,depthWrite:!1})})(s,e,t),this._ggxMaterial=(function(a,o,h){return new li({name:"PMREMGGXConvolution",defines:{GGX_SAMPLES:256,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/h,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},roughness:{value:0},mipInt:{value:0}},vertexShader:Uh(),fragmentShader:`

			precision highp float;
			precision highp int;

			varying vec3 vOutputDirection;

			uniform sampler2D envMap;
			uniform float roughness;
			uniform float mipInt;

			#define ENVMAP_TYPE_CUBE_UV
			#include <cube_uv_reflection_fragment>

			#define PI 3.14159265359

			// Van der Corput radical inverse
			float radicalInverse_VdC(uint bits) {
				bits = (bits << 16u) | (bits >> 16u);
				bits = ((bits & 0x55555555u) << 1u) | ((bits & 0xAAAAAAAAu) >> 1u);
				bits = ((bits & 0x33333333u) << 2u) | ((bits & 0xCCCCCCCCu) >> 2u);
				bits = ((bits & 0x0F0F0F0Fu) << 4u) | ((bits & 0xF0F0F0F0u) >> 4u);
				bits = ((bits & 0x00FF00FFu) << 8u) | ((bits & 0xFF00FF00u) >> 8u);
				return float(bits) * 2.3283064365386963e-10; // / 0x100000000
			}

			// Hammersley sequence
			vec2 hammersley(uint i, uint N) {
				return vec2(float(i) / float(N), radicalInverse_VdC(i));
			}

			// GGX VNDF importance sampling (Eric Heitz 2018)
			// "Sampling the GGX Distribution of Visible Normals"
			// https://jcgt.org/published/0007/04/01/
			vec3 importanceSampleGGX_VNDF(vec2 Xi, vec3 V, float roughness) {
				float alpha = roughness * roughness;

				// Section 4.1: Orthonormal basis
				vec3 T1 = vec3(1.0, 0.0, 0.0);
				vec3 T2 = cross(V, T1);

				// Section 4.2: Parameterization of projected area
				float r = sqrt(Xi.x);
				float phi = 2.0 * PI * Xi.y;
				float t1 = r * cos(phi);
				float t2 = r * sin(phi);
				float s = 0.5 * (1.0 + V.z);
				t2 = (1.0 - s) * sqrt(1.0 - t1 * t1) + s * t2;

				// Section 4.3: Reprojection onto hemisphere
				vec3 Nh = t1 * T1 + t2 * T2 + sqrt(max(0.0, 1.0 - t1 * t1 - t2 * t2)) * V;

				// Section 3.4: Transform back to ellipsoid configuration
				return normalize(vec3(alpha * Nh.x, alpha * Nh.y, max(0.0, Nh.z)));
			}

			void main() {
				vec3 N = normalize(vOutputDirection);
				vec3 V = N; // Assume view direction equals normal for pre-filtering

				vec3 prefilteredColor = vec3(0.0);
				float totalWeight = 0.0;

				// For very low roughness, just sample the environment directly
				if (roughness < 0.001) {
					gl_FragColor = vec4(bilinearCubeUV(envMap, N, mipInt), 1.0);
					return;
				}

				// Tangent space basis for VNDF sampling
				vec3 up = abs(N.z) < 0.999 ? vec3(0.0, 0.0, 1.0) : vec3(1.0, 0.0, 0.0);
				vec3 tangent = normalize(cross(up, N));
				vec3 bitangent = cross(N, tangent);

				for(uint i = 0u; i < uint(GGX_SAMPLES); i++) {
					vec2 Xi = hammersley(i, uint(GGX_SAMPLES));

					// For PMREM, V = N, so in tangent space V is always (0, 0, 1)
					vec3 H_tangent = importanceSampleGGX_VNDF(Xi, vec3(0.0, 0.0, 1.0), roughness);

					// Transform H back to world space
					vec3 H = normalize(tangent * H_tangent.x + bitangent * H_tangent.y + N * H_tangent.z);
					vec3 L = normalize(2.0 * dot(V, H) * H - V);

					float NdotL = max(dot(N, L), 0.0);

					if(NdotL > 0.0) {
						// Sample environment at fixed mip level
						// VNDF importance sampling handles the distribution filtering
						vec3 sampleColor = bilinearCubeUV(envMap, L, mipInt);

						// Weight by NdotL for the split-sum approximation
						// VNDF PDF naturally accounts for the visible microfacet distribution
						prefilteredColor += sampleColor * NdotL;
						totalWeight += NdotL;
					}
				}

				if (totalWeight > 0.0) {
					prefilteredColor = prefilteredColor / totalWeight;
				}

				gl_FragColor = vec4(prefilteredColor, 1.0);
			}
		`,blending:ar,depthTest:!1,depthWrite:!1})})(s,e,t)}return i}_compileMaterial(e){let t=new Gt(new zt,e);this._renderer.compile(t,hl)}_sceneToCubeUV(e,t,n,i,s){let a=new Rn(90,1,t,n),o=[1,-1,1,1,1,1],h=[1,1,1,-1,-1,-1],l=this._renderer,d=l.autoClear,f=l.toneMapping;l.getClearColor(i0),l.toneMapping=ji,l.autoClear=!1,l.state.buffers.depth.getReversed()&&(l.setRenderTarget(i),l.clearDepth(),l.setRenderTarget(null)),this._backgroundBox===null&&(this._backgroundBox=new Gt(new Vn,new Tn({name:"PMREM.Background",side:di,depthWrite:!1,depthTest:!1})));let v=this._backgroundBox,g=v.material,M=!1,x=e.background;x?x.isColor&&(g.color.copy(x),e.background=null,M=!0):(g.color.copy(i0),M=!0);for(let u=0;u<6;u++){let m=u%3;m===0?(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x+h[u],s.y,s.z)):m===1?(a.up.set(0,0,o[u]),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y+h[u],s.z)):(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y,s.z+h[u]));let _=this._cubeSize;ka(i,m*_,u>2?_:0,_,_),l.setRenderTarget(i),M&&l.render(v,a),l.render(e,a)}l.toneMapping=f,l.autoClear=d,e.background=x}_textureToCubeUV(e,t){let n=this._renderer,i=e.mapping===Fa||e.mapping===Ps;i?(this._cubemapMaterial===null&&(this._cubemapMaterial=a0()),this._cubemapMaterial.uniforms.flipEnvMap.value=e.isRenderTargetTexture===!1?-1:1):this._equirectMaterial===null&&(this._equirectMaterial=s0());let s=i?this._cubemapMaterial:this._equirectMaterial,a=this._lodMeshes[0];a.material=s,s.uniforms.envMap.value=e;let o=this._cubeSize;ka(t,0,0,3*o,2*o),n.setRenderTarget(t),n.render(a,hl)}_applyPMREM(e){let t=this._renderer,n=t.autoClear;t.autoClear=!1;let i=this._lodMeshes.length;for(let s=1;s<i;s++)this._applyGGXFilter(e,s-1,s);t.autoClear=n}_applyGGXFilter(e,t,n){let i=this._renderer,s=this._pingPongRenderTarget,a=this._ggxMaterial,o=this._lodMeshes[n];o.material=a;let h=a.uniforms,l=n/(this._lodMeshes.length-1),d=t/(this._lodMeshes.length-1),f=Math.sqrt(l*l-d*d)*(0+1.25*l),{_lodMax:v}=this,g=this._sizeLods[n],M=3*g*(n>v-4?n-v+4:0),x=4*(this._cubeSize-g);h.envMap.value=e.texture,h.roughness.value=f,h.mipInt.value=v-t,ka(s,M,x,3*g,2*g),i.setRenderTarget(s),i.render(o,hl),h.envMap.value=s.texture,h.roughness.value=0,h.mipInt.value=v-n,ka(e,M,x,3*g,2*g),i.setRenderTarget(e),i.render(o,hl)}_blur(e,t,n,i,s){let a=this._pingPongRenderTarget;this._halfBlur(e,a,t,n,i,"latitudinal",s),this._halfBlur(a,e,n,n,i,"longitudinal",s)}_halfBlur(e,t,n,i,s,a,o){let h=this._renderer,l=this._blurMaterial;a!=="latitudinal"&&a!=="longitudinal"&&bt("blur direction must be either latitudinal or longitudinal!");let d=this._lodMeshes[i];d.material=l;let f=l.uniforms,v=this._sizeLods[n]-1,g=isFinite(s)?Math.PI/(2*v):2*Math.PI/39,M=s/g,x=isFinite(s)?1+Math.floor(3*M):cl;x>cl&&_t(`sigmaRadians, ${s}, is too large and will clip, as it requested ${x} samples when the maximum is set to 20`);let u=[],m=0;for(let w=0;w<cl;++w){let A=w/M,C=Math.exp(-A*A/2);u.push(C),w===0?m+=C:w<x&&(m+=2*C)}for(let w=0;w<u.length;w++)u[w]=u[w]/m;f.envMap.value=e.texture,f.samples.value=x,f.weights.value=u,f.latitudinal.value=a==="latitudinal",o&&(f.poleAxis.value=o);let{_lodMax:_}=this;f.dTheta.value=g,f.mipInt.value=_-n;let S=this._sizeLods[i];ka(t,3*S*(i>_-4?i-_+4:0),4*(this._cubeSize-S),3*S,2*S),h.setRenderTarget(t),h.render(d,hl)}};function r0(r,e,t){let n=new Gn(r,e,t);return n.texture.mapping=ol,n.texture.name="PMREM.cubeUv",n.scissorTest=!0,n}function ka(r,e,t,n,i){r.viewport.set(e,t,n,i),r.scissor.set(e,t,n,i)}function s0(){return new li({name:"EquirectangularToCubeUV",uniforms:{envMap:{value:null}},vertexShader:Uh(),fragmentShader:`

			precision mediump float;
			precision mediump int;

			varying vec3 vOutputDirection;

			uniform sampler2D envMap;

			#include <common>

			void main() {

				vec3 outputDirection = normalize( vOutputDirection );
				vec2 uv = equirectUv( outputDirection );

				gl_FragColor = vec4( texture2D ( envMap, uv ).rgb, 1.0 );

			}
		`,blending:ar,depthTest:!1,depthWrite:!1})}function a0(){return new li({name:"CubemapToCubeUV",uniforms:{envMap:{value:null},flipEnvMap:{value:-1}},vertexShader:Uh(),fragmentShader:`

			precision mediump float;
			precision mediump int;

			uniform float flipEnvMap;

			varying vec3 vOutputDirection;

			uniform samplerCube envMap;

			void main() {

				gl_FragColor = textureCube( envMap, vec3( flipEnvMap * vOutputDirection.x, vOutputDirection.yz ) );

			}
		`,blending:ar,depthTest:!1,depthWrite:!1})}function Uh(){return`

		precision mediump float;
		precision mediump int;

		attribute float faceIndex;

		varying vec3 vOutputDirection;

		// RH coordinate system; PMREM face-indexing convention
		vec3 getDirection( vec2 uv, float face ) {

			uv = 2.0 * uv - 1.0;

			vec3 direction = vec3( uv, 1.0 );

			if ( face == 0.0 ) {

				direction = direction.zyx; // ( 1, v, u ) pos x

			} else if ( face == 1.0 ) {

				direction = direction.xzy;
				direction.xz *= -1.0; // ( -u, 1, -v ) pos y

			} else if ( face == 2.0 ) {

				direction.x *= -1.0; // ( -u, v, 1 ) pos z

			} else if ( face == 3.0 ) {

				direction = direction.zyx;
				direction.xz *= -1.0; // ( -1, v, -u ) neg x

			} else if ( face == 4.0 ) {

				direction = direction.xzy;
				direction.xy *= -1.0; // ( -u, -1, v ) neg y

			} else if ( face == 5.0 ) {

				direction.z *= -1.0; // ( u, v, -1 ) neg z

			}

			return direction;

		}

		void main() {

			vOutputDirection = getDirection( uv, faceIndex );
			gl_Position = vec4( position, 1.0 );

		}
	`}var Nh=class extends Gn{constructor(e=1,t={}){super(e,e,t),this.isWebGLCubeRenderTarget=!0;let n={width:e,height:e,depth:1},i=[n,n,n,n,n,n];this.texture=new zo(i),this._setTextureOptions(t),this.texture.isRenderTargetTexture=!0}fromEquirectangularTexture(e,t){this.texture.type=t.type,this.texture.colorSpace=t.colorSpace,this.texture.generateMipmaps=t.generateMipmaps,this.texture.minFilter=t.minFilter,this.texture.magFilter=t.magFilter;let n={uniforms:{tEquirect:{value:null}},vertexShader:`

				varying vec3 vWorldDirection;

				vec3 transformDirection( in vec3 dir, in mat4 matrix ) {

					return normalize( ( matrix * vec4( dir, 0.0 ) ).xyz );

				}

				void main() {

					vWorldDirection = transformDirection( position, modelMatrix );

					#include <begin_vertex>
					#include <project_vertex>

				}
			`,fragmentShader:`

				uniform sampler2D tEquirect;

				varying vec3 vWorldDirection;

				#include <common>

				void main() {

					vec3 direction = normalize( vWorldDirection );

					vec2 sampleUV = equirectUv( direction );

					gl_FragColor = texture2D( tEquirect, sampleUV );

				}
			`},i=new Vn(5,5,5),s=new li({name:"CubemapFromEquirect",uniforms:Ns(n.uniforms),vertexShader:n.vertexShader,fragmentShader:n.fragmentShader,side:di,blending:ar});s.uniforms.tEquirect.value=t;let a=new Gt(i,s),o=t.minFilter;return t.minFilter===Is&&(t.minFilter=Bn),new ph(1,10,this).update(e,a),t.minFilter=o,a.geometry.dispose(),a.material.dispose(),this}clear(e,t=!0,n=!0,i=!0){let s=e.getRenderTarget();for(let a=0;a<6;a++)e.setRenderTarget(this,a),e.clear(t,n,i);e.setRenderTarget(s)}};function l1(r){let e=new WeakMap,t=new WeakMap,n=null;function i(o,h){return h===gh?o.mapping=Fa:h===vh&&(o.mapping=Ps),o}function s(o){let h=o.target;h.removeEventListener("dispose",s);let l=e.get(h);l!==void 0&&(e.delete(h),l.dispose())}function a(o){let h=o.target;h.removeEventListener("dispose",a);let l=t.get(h);l!==void 0&&(t.delete(h),l.dispose())}return{get:function(o,h=!1){return o==null?null:h?(function(l){if(l&&l.isTexture){let d=l.mapping,f=d===gh||d===vh,v=d===Fa||d===Ps;if(f||v){let g=t.get(l),M=g!==void 0?g.texture.pmremVersion:0;if(l.isRenderTargetTexture&&l.pmremVersion!==M)return n===null&&(n=new Dh(r)),g=f?n.fromEquirectangular(l,g):n.fromCubemap(l,g),g.texture.pmremVersion=l.pmremVersion,t.set(l,g),g.texture;if(g!==void 0)return g.texture;{let x=l.image;return f&&x&&x.height>0||v&&x&&(function(u){let m=0,_=6;for(let S=0;S<_;S++)u[S]!==void 0&&m++;return m===_})(x)?(n===null&&(n=new Dh(r)),g=f?n.fromEquirectangular(l):n.fromCubemap(l),g.texture.pmremVersion=l.pmremVersion,t.set(l,g),l.addEventListener("dispose",a),g.texture):null}}}return l})(o):(function(l){if(l&&l.isTexture){let d=l.mapping;if(d===gh||d===vh){if(e.has(l))return i(e.get(l).texture,l.mapping);{let f=l.image;if(f&&f.height>0){let v=new Nh(f.height);return v.fromEquirectangularTexture(r,l),e.set(l,v),l.addEventListener("dispose",s),i(v.texture,l.mapping)}return null}}}return l})(o)},dispose:function(){e=new WeakMap,t=new WeakMap,n!==null&&(n.dispose(),n=null)}}}function c1(r){let e={};function t(n){if(e[n]!==void 0)return e[n];let i=r.getExtension(n);return e[n]=i,i}return{has:function(n){return t(n)!==null},init:function(){t("EXT_color_buffer_float"),t("WEBGL_clip_cull_distance"),t("OES_texture_float_linear"),t("EXT_color_buffer_half_float"),t("WEBGL_multisampled_render_to_texture"),t("WEBGL_render_shared_exponent")},get:function(n){let i=t(n);return i===null&&Io("WebGLRenderer: "+n+" extension not supported."),i}}}function h1(r,e,t,n){let i={},s=new WeakMap;function a(h){let l=h.target;l.index!==null&&e.remove(l.index);for(let f in l.attributes)e.remove(l.attributes[f]);l.removeEventListener("dispose",a),delete i[l.id];let d=s.get(l);d&&(e.remove(d),s.delete(l)),n.releaseStatesOfGeometry(l),l.isInstancedBufferGeometry===!0&&delete l._maxInstanceCount,t.memory.geometries--}function o(h){let l=[],d=h.index,f=h.attributes.position,v=0;if(f===void 0)return;if(d!==null){let x=d.array;v=d.version;for(let u=0,m=x.length;u<m;u+=3){let _=x[u+0],S=x[u+1],w=x[u+2];l.push(_,S,S,w,w,_)}}else{let x=f.array;v=f.version;for(let u=0,m=x.length/3-1;u<m;u+=3){let _=u+0,S=u+1,w=u+2;l.push(_,S,S,w,w,_)}}let g=new(f.count>=65535?No:Uo)(l,1);g.version=v;let M=s.get(h);M&&e.remove(M),s.set(h,g)}return{get:function(h,l){return i[l.id]===!0||(l.addEventListener("dispose",a),i[l.id]=!0,t.memory.geometries++),l},update:function(h){let l=h.attributes;for(let d in l)e.update(l[d],r.ARRAY_BUFFER)},getWireframeAttribute:function(h){let l=s.get(h);if(l){let d=h.index;d!==null&&l.version<d.version&&o(h)}else o(h);return s.get(h)}}}function u1(r,e,t){let n,i,s;function a(o,h,l){l!==0&&(r.drawElementsInstanced(n,h,i,o*s,l),t.update(h,n,l))}this.setMode=function(o){n=o},this.setIndex=function(o){i=o.type,s=o.bytesPerElement},this.render=function(o,h){r.drawElements(n,h,i,o*s),t.update(h,n,1)},this.renderInstances=a,this.renderMultiDraw=function(o,h,l){if(l===0)return;e.get("WEBGL_multi_draw").multiDrawElementsWEBGL(n,h,0,i,o,0,l);let d=0;for(let f=0;f<l;f++)d+=h[f];t.update(d,n,1)},this.renderMultiDrawInstances=function(o,h,l,d){if(l===0)return;let f=e.get("WEBGL_multi_draw");if(f===null)for(let v=0;v<o.length;v++)a(o[v]/s,h[v],d[v]);else{f.multiDrawElementsInstancedWEBGL(n,h,0,i,o,0,d,0,l);let v=0;for(let g=0;g<l;g++)v+=h[g]*d[g];t.update(v,n,1)}}}function d1(r){let e={frame:0,calls:0,triangles:0,points:0,lines:0};return{memory:{geometries:0,textures:0},render:e,programs:null,autoReset:!0,reset:function(){e.calls=0,e.triangles=0,e.points=0,e.lines=0},update:function(t,n,i){switch(e.calls++,n){case r.TRIANGLES:e.triangles+=i*(t/3);break;case r.LINES:e.lines+=i*(t/2);break;case r.LINE_STRIP:e.lines+=i*(t-1);break;case r.LINE_LOOP:e.lines+=i*t;break;case r.POINTS:e.points+=i*t;break;default:bt("WebGLInfo: Unknown draw mode:",n)}}}}function p1(r,e,t){let n=new WeakMap,i=new an;return{update:function(s,a,o){let h=s.morphTargetInfluences,l=a.morphAttributes.position||a.morphAttributes.normal||a.morphAttributes.color,d=l!==void 0?l.length:0,f=n.get(a);if(f===void 0||f.count!==d){let V=function(){C.dispose(),n.delete(a),a.removeEventListener("dispose",V)};f!==void 0&&f.texture.dispose();let v=a.morphAttributes.position!==void 0,g=a.morphAttributes.normal!==void 0,M=a.morphAttributes.color!==void 0,x=a.morphAttributes.position||[],u=a.morphAttributes.normal||[],m=a.morphAttributes.color||[],_=0;v===!0&&(_=1),g===!0&&(_=2),M===!0&&(_=3);let S=a.attributes.position.count*_,w=1;S>e.maxTextureSize&&(w=Math.ceil(S/e.maxTextureSize),S=e.maxTextureSize);let A=new Float32Array(S*w*4*d),C=new Lo(A,S,w,d);C.type=Fi,C.needsUpdate=!0;let z=4*_;for(let F=0;F<d;F++){let J=x[F],ae=u[F],ie=m[F],Q=S*w*4*F;for(let re=0;re<J.count;re++){let ce=re*z;v===!0&&(i.fromBufferAttribute(J,re),A[Q+ce+0]=i.x,A[Q+ce+1]=i.y,A[Q+ce+2]=i.z,A[Q+ce+3]=0),g===!0&&(i.fromBufferAttribute(ae,re),A[Q+ce+4]=i.x,A[Q+ce+5]=i.y,A[Q+ce+6]=i.z,A[Q+ce+7]=0),M===!0&&(i.fromBufferAttribute(ie,re),A[Q+ce+8]=i.x,A[Q+ce+9]=i.y,A[Q+ce+10]=i.z,A[Q+ce+11]=ie.itemSize===4?i.w:1)}}f={count:d,texture:C,size:new Ne(S,w)},n.set(a,f),a.addEventListener("dispose",V)}if(s.isInstancedMesh===!0&&s.morphTexture!==null)o.getUniforms().setValue(r,"morphTexture",s.morphTexture,t);else{let v=0;for(let M=0;M<h.length;M++)v+=h[M];let g=a.morphTargetsRelative?1:1-v;o.getUniforms().setValue(r,"morphTargetBaseInfluence",g),o.getUniforms().setValue(r,"morphTargetInfluences",h)}o.getUniforms().setValue(r,"morphTargetsTexture",f.texture,t),o.getUniforms().setValue(r,"morphTargetsTextureSize",f.size)}}}function f1(r,e,t,n,i){let s=new WeakMap;function a(o){let h=o.target;h.removeEventListener("dispose",a),n.releaseStatesOfObject(h),t.remove(h.instanceMatrix),h.instanceColor!==null&&t.remove(h.instanceColor)}return{update:function(o){let h=i.render.frame,l=o.geometry,d=e.get(o,l);if(s.get(d)!==h&&(e.update(d),s.set(d,h)),o.isInstancedMesh&&(o.hasEventListener("dispose",a)===!1&&o.addEventListener("dispose",a),s.get(o)!==h&&(t.update(o.instanceMatrix,r.ARRAY_BUFFER),o.instanceColor!==null&&t.update(o.instanceColor,r.ARRAY_BUFFER),s.set(o,h))),o.isSkinnedMesh){let f=o.skeleton;s.get(f)!==h&&(f.update(),s.set(f,h))}return d},dispose:function(){s=new WeakMap}}}var m1={[Md]:"LINEAR_TONE_MAPPING",[bd]:"REINHARD_TONE_MAPPING",[Sd]:"CINEON_TONE_MAPPING",[al]:"ACES_FILMIC_TONE_MAPPING",[Td]:"AGX_TONE_MAPPING",[wd]:"NEUTRAL_TONE_MAPPING",[Ed]:"CUSTOM_TONE_MAPPING"};function g1(r,e,t,n,i){let s=new Gn(e,t,{type:r,depthBuffer:n,stencilBuffer:i}),a=new Gn(e,t,{type:Oi,depthBuffer:!1,stencilBuffer:!1}),o=new zt;o.setAttribute("position",new st([-1,3,0,-1,-1,0,3,-1,0],3)),o.setAttribute("uv",new st([0,2,0,0,2,0],2));let h=new Qc({uniforms:{tDiffuse:{value:null}},vertexShader:`
			precision highp float;

			uniform mat4 modelViewMatrix;
			uniform mat4 projectionMatrix;

			attribute vec3 position;
			attribute vec2 uv;

			varying vec2 vUv;

			void main() {
				vUv = uv;
				gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
			}`,fragmentShader:`
			precision highp float;

			uniform sampler2D tDiffuse;

			varying vec2 vUv;

			#include <tonemapping_pars_fragment>
			#include <colorspace_pars_fragment>

			void main() {
				gl_FragColor = texture2D( tDiffuse, vUv );

				#ifdef LINEAR_TONE_MAPPING
					gl_FragColor.rgb = LinearToneMapping( gl_FragColor.rgb );
				#elif defined( REINHARD_TONE_MAPPING )
					gl_FragColor.rgb = ReinhardToneMapping( gl_FragColor.rgb );
				#elif defined( CINEON_TONE_MAPPING )
					gl_FragColor.rgb = CineonToneMapping( gl_FragColor.rgb );
				#elif defined( ACES_FILMIC_TONE_MAPPING )
					gl_FragColor.rgb = ACESFilmicToneMapping( gl_FragColor.rgb );
				#elif defined( AGX_TONE_MAPPING )
					gl_FragColor.rgb = AgXToneMapping( gl_FragColor.rgb );
				#elif defined( NEUTRAL_TONE_MAPPING )
					gl_FragColor.rgb = NeutralToneMapping( gl_FragColor.rgb );
				#elif defined( CUSTOM_TONE_MAPPING )
					gl_FragColor.rgb = CustomToneMapping( gl_FragColor.rgb );
				#endif

				#ifdef SRGB_TRANSFER
					gl_FragColor = sRGBTransferOETF( gl_FragColor );
				#endif
			}`,depthTest:!1,depthWrite:!1}),l=new Gt(o,h),d=new Pa(-1,1,1,-1,0,1),f,v=null,g=null,M=!1,x=null,u=[],m=!1;this.setSize=function(_,S){s.setSize(_,S),a.setSize(_,S);for(let w=0;w<u.length;w++){let A=u[w];A.setSize&&A.setSize(_,S)}},this.setEffects=function(_){u=_,m=u.length>0&&u[0].isRenderPass===!0;let S=s.width,w=s.height;for(let A=0;A<u.length;A++){let C=u[A];C.setSize&&C.setSize(S,w)}},this.begin=function(_,S){if(M||_.toneMapping===ji&&u.length===0)return!1;if(x=S,S!==null){let w=S.width,A=S.height;s.width===w&&s.height===A||this.setSize(w,A)}return m===!1&&_.setRenderTarget(s),f=_.toneMapping,_.toneMapping=ji,!0},this.hasRenderPass=function(){return m},this.end=function(_,S){_.toneMapping=f,M=!0;let w=s,A=a;for(let C=0;C<u.length;C++){let z=u[C];if(z.enabled!==!1&&(z.render(_,A,w,S),z.needsSwap!==!1)){let V=w;w=A,A=V}}if(v!==_.outputColorSpace||g!==_.toneMapping){v=_.outputColorSpace,g=_.toneMapping,h.defines={},Xt.getTransfer(v)===tn&&(h.defines.SRGB_TRANSFER="");let C=m1[g];C&&(h.defines[C]=""),h.needsUpdate=!0}h.uniforms.tDiffuse.value=w.texture,_.setRenderTarget(x),_.render(l,d),x=null,M=!1},this.isCompositing=function(){return M},this.dispose=function(){s.dispose(),a.dispose(),o.dispose(),h.dispose()}}var T0=new Kn,Ep=new sr(1,1),w0=new Lo,A0=new wc,C0=new zo,o0=[],l0=[],c0=new Float32Array(16),h0=new Float32Array(9),u0=new Float32Array(4);function Ga(r,e,t){let n=r[0];if(n<=0||n>0)return r;let i=e*t,s=o0[i];if(s===void 0&&(s=new Float32Array(i),o0[i]=s),e!==0){n.toArray(s,0);for(let a=1,o=0;a!==e;++a)o+=t,r[a].toArray(s,o)}return s}function Ln(r,e){if(r.length!==e.length)return!1;for(let t=0,n=r.length;t<n;t++)if(r[t]!==e[t])return!1;return!0}function Dn(r,e){for(let t=0,n=e.length;t<n;t++)r[t]=e[t]}function Oh(r,e){let t=l0[e];t===void 0&&(t=new Int32Array(e),l0[e]=t);for(let n=0;n!==e;++n)t[n]=r.allocateTextureUnit();return t}function v1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1f(this.addr,e),t[0]=e)}function _1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2f(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2fv(this.addr,e),Dn(t,e)}}function x1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3f(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else if(e.r!==void 0)t[0]===e.r&&t[1]===e.g&&t[2]===e.b||(r.uniform3f(this.addr,e.r,e.g,e.b),t[0]=e.r,t[1]=e.g,t[2]=e.b);else{if(Ln(t,e))return;r.uniform3fv(this.addr,e),Dn(t,e)}}function y1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4f(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4fv(this.addr,e),Dn(t,e)}}function M1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix2fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;u0.set(n),r.uniformMatrix2fv(this.addr,!1,u0),Dn(t,n)}}function b1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix3fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;h0.set(n),r.uniformMatrix3fv(this.addr,!1,h0),Dn(t,n)}}function S1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix4fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;c0.set(n),r.uniformMatrix4fv(this.addr,!1,c0),Dn(t,n)}}function E1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1i(this.addr,e),t[0]=e)}function T1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2i(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2iv(this.addr,e),Dn(t,e)}}function w1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3i(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(Ln(t,e))return;r.uniform3iv(this.addr,e),Dn(t,e)}}function A1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4i(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4iv(this.addr,e),Dn(t,e)}}function C1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1ui(this.addr,e),t[0]=e)}function R1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2ui(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2uiv(this.addr,e),Dn(t,e)}}function P1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3ui(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(Ln(t,e))return;r.uniform3uiv(this.addr,e),Dn(t,e)}}function I1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4ui(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4uiv(this.addr,e),Dn(t,e)}}function L1(r,e,t){let n=this.cache,i=t.allocateTextureUnit(),s;n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),this.type===r.SAMPLER_2D_SHADOW?(Ep.compareFunction=t.isReversedDepthBuffer()?Rh:Ch,s=Ep):s=T0,t.setTexture2D(e||s,i)}function D1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture3D(e||A0,i)}function U1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTextureCube(e||C0,i)}function N1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture2DArray(e||w0,i)}function F1(r,e){r.uniform1fv(this.addr,e)}function O1(r,e){let t=Ga(e,this.size,2);r.uniform2fv(this.addr,t)}function B1(r,e){let t=Ga(e,this.size,3);r.uniform3fv(this.addr,t)}function z1(r,e){let t=Ga(e,this.size,4);r.uniform4fv(this.addr,t)}function k1(r,e){let t=Ga(e,this.size,4);r.uniformMatrix2fv(this.addr,!1,t)}function H1(r,e){let t=Ga(e,this.size,9);r.uniformMatrix3fv(this.addr,!1,t)}function G1(r,e){let t=Ga(e,this.size,16);r.uniformMatrix4fv(this.addr,!1,t)}function V1(r,e){r.uniform1iv(this.addr,e)}function W1(r,e){r.uniform2iv(this.addr,e)}function j1(r,e){r.uniform3iv(this.addr,e)}function X1(r,e){r.uniform4iv(this.addr,e)}function q1(r,e){r.uniform1uiv(this.addr,e)}function Y1(r,e){r.uniform2uiv(this.addr,e)}function Z1(r,e){r.uniform3uiv(this.addr,e)}function J1(r,e){r.uniform4uiv(this.addr,e)}function K1(r,e,t){let n=this.cache,i=e.length,s=Oh(t,i),a;Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s)),a=this.type===r.SAMPLER_2D_SHADOW?Ep:T0;for(let o=0;o!==i;++o)t.setTexture2D(e[o]||a,s[o])}function $1(r,e,t){let n=this.cache,i=e.length,s=Oh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTexture3D(e[a]||A0,s[a])}function Q1(r,e,t){let n=this.cache,i=e.length,s=Oh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTextureCube(e[a]||C0,s[a])}function ev(r,e,t){let n=this.cache,i=e.length,s=Oh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTexture2DArray(e[a]||w0,s[a])}var Tp=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.setValue=(function(i){switch(i){case 5126:return v1;case 35664:return _1;case 35665:return x1;case 35666:return y1;case 35674:return M1;case 35675:return b1;case 35676:return S1;case 5124:case 35670:return E1;case 35667:case 35671:return T1;case 35668:case 35672:return w1;case 35669:case 35673:return A1;case 5125:return C1;case 36294:return R1;case 36295:return P1;case 36296:return I1;case 35678:case 36198:case 36298:case 36306:case 35682:return L1;case 35679:case 36299:case 36307:return D1;case 35680:case 36300:case 36308:case 36293:return U1;case 36289:case 36303:case 36311:case 36292:return N1}})(t.type)}},wp=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.size=t.size,this.setValue=(function(i){switch(i){case 5126:return F1;case 35664:return O1;case 35665:return B1;case 35666:return z1;case 35674:return k1;case 35675:return H1;case 35676:return G1;case 5124:case 35670:return V1;case 35667:case 35671:return W1;case 35668:case 35672:return j1;case 35669:case 35673:return X1;case 5125:return q1;case 36294:return Y1;case 36295:return Z1;case 36296:return J1;case 35678:case 36198:case 36298:case 36306:case 35682:return K1;case 35679:case 36299:case 36307:return $1;case 35680:case 36300:case 36308:case 36293:return Q1;case 36289:case 36303:case 36311:case 36292:return ev}})(t.type)}},Ap=class{constructor(e){this.id=e,this.seq=[],this.map={}}setValue(e,t,n){let i=this.seq;for(let s=0,a=i.length;s!==a;++s){let o=i[s];o.setValue(e,t[o.id],n)}}},bp=/(\w+)(\])?(\[|\.)?/g;function d0(r,e){r.seq.push(e),r.map[e.id]=e}function tv(r,e,t){let n=r.name,i=n.length;for(bp.lastIndex=0;;){let s=bp.exec(n),a=bp.lastIndex,o=s[1],h=s[2]==="]",l=s[3];if(h&&(o|=0),l===void 0||l==="["&&a+2===i){d0(t,l===void 0?new Tp(o,r,e):new wp(o,r,e));break}{let d=t.map[o];d===void 0&&(d=new Ap(o),d0(t,d)),t=d}}}var Ha=class{constructor(e,t){this.seq=[],this.map={};let n=e.getProgramParameter(t,e.ACTIVE_UNIFORMS);for(let a=0;a<n;++a){let o=e.getActiveUniform(t,a);tv(o,e.getUniformLocation(t,o.name),this)}let i=[],s=[];for(let a of this.seq)a.type===e.SAMPLER_2D_SHADOW||a.type===e.SAMPLER_CUBE_SHADOW||a.type===e.SAMPLER_2D_ARRAY_SHADOW?i.push(a):s.push(a);i.length>0&&(this.seq=i.concat(s))}setValue(e,t,n,i){let s=this.map[t];s!==void 0&&s.setValue(e,n,i)}setOptional(e,t,n){let i=t[n];i!==void 0&&this.setValue(e,n,i)}static upload(e,t,n,i){for(let s=0,a=t.length;s!==a;++s){let o=t[s],h=n[o.id];h.needsUpdate!==!1&&o.setValue(e,h.value,i)}}static seqWithValue(e,t){let n=[];for(let i=0,s=e.length;i!==s;++i){let a=e[i];a.id in t&&n.push(a)}return n}};function p0(r,e,t){let n=r.createShader(e);return r.shaderSource(n,t),r.compileShader(n),n}var nv=0,f0=new Dt;function m0(r,e,t){let n=r.getShaderParameter(e,r.COMPILE_STATUS),i=(r.getShaderInfoLog(e)||"").trim();if(n&&i==="")return"";let s=/ERROR: 0:(\d+)/.exec(i);if(s){let a=parseInt(s[1]);return t.toUpperCase()+`

`+i+`

`+(function(o,h){let l=o.split(`
`),d=[],f=Math.max(h-6,0),v=Math.min(h+6,l.length);for(let g=f;g<v;g++){let M=g+1;d.push(`${M===h?">":" "} ${M}: ${l[g]}`)}return d.join(`
`)})(r.getShaderSource(e),a)}return i}function iv(r,e){let t=(function(n){Xt._getMatrix(f0,Xt.workingColorSpace,n);let i=`mat3( ${f0.elements.map(s=>s.toFixed(4))} )`;switch(Xt.getTransfer(n)){case Po:return[i,"LinearTransferOETF"];case tn:return[i,"sRGBTransferOETF"];default:return _t("WebGLProgram: Unsupported color space: ",n),[i,"LinearTransferOETF"]}})(e);return[`vec4 ${r}( vec4 value ) {`,`	return ${t[1]}( vec4( value.rgb * ${t[0]}, value.a ) );`,"}"].join(`
`)}var rv={[Md]:"Linear",[bd]:"Reinhard",[Sd]:"Cineon",[al]:"ACESFilmic",[Td]:"AgX",[wd]:"Neutral",[Ed]:"Custom"};function sv(r,e){let t=rv[e];return t===void 0?(_t("WebGLProgram: Unsupported toneMapping:",e),"vec3 "+r+"( vec3 color ) { return LinearToneMapping( color ); }"):"vec3 "+r+"( vec3 color ) { return "+t+"ToneMapping( color ); }"}var Lh=new P;function av(){return Xt.getLuminanceCoefficients(Lh),["float luminance( const in vec3 rgb ) {",`	const vec3 weights = vec3( ${Lh.x.toFixed(4)}, ${Lh.y.toFixed(4)}, ${Lh.z.toFixed(4)} );`,"	return dot( weights, rgb );","}"].join(`
`)}function ul(r){return r!==""}function g0(r,e){let t=e.numSpotLightShadows+e.numSpotLightMaps-e.numSpotLightShadowsWithMaps;return r.replace(/NUM_DIR_LIGHTS/g,e.numDirLights).replace(/NUM_SPOT_LIGHTS/g,e.numSpotLights).replace(/NUM_SPOT_LIGHT_MAPS/g,e.numSpotLightMaps).replace(/NUM_SPOT_LIGHT_COORDS/g,t).replace(/NUM_RECT_AREA_LIGHTS/g,e.numRectAreaLights).replace(/NUM_POINT_LIGHTS/g,e.numPointLights).replace(/NUM_HEMI_LIGHTS/g,e.numHemiLights).replace(/NUM_DIR_LIGHT_SHADOWS/g,e.numDirLightShadows).replace(/NUM_SPOT_LIGHT_SHADOWS_WITH_MAPS/g,e.numSpotLightShadowsWithMaps).replace(/NUM_SPOT_LIGHT_SHADOWS/g,e.numSpotLightShadows).replace(/NUM_POINT_LIGHT_SHADOWS/g,e.numPointLightShadows)}function v0(r,e){return r.replace(/NUM_CLIPPING_PLANES/g,e.numClippingPlanes).replace(/UNION_CLIPPING_PLANES/g,e.numClippingPlanes-e.numClipIntersection)}var ov=/^[ \t]*#include +<([\w\d./]+)>/gm;function Cp(r){return r.replace(ov,cv)}var lv=new Map;function cv(r,e){let t=Bt[e];if(t===void 0){let n=lv.get(e);if(n===void 0)throw new Error("Can not resolve #include <"+e+">");t=Bt[n],_t('WebGLRenderer: Shader chunk "%s" has been deprecated. Use "%s" instead.',e,n)}return Cp(t)}var hv=/#pragma unroll_loop_start\s+for\s*\(\s*int\s+i\s*=\s*(\d+)\s*;\s*i\s*<\s*(\d+)\s*;\s*i\s*\+\+\s*\)\s*{([\s\S]+?)}\s+#pragma unroll_loop_end/g;function _0(r){return r.replace(hv,uv)}function uv(r,e,t,n){let i="";for(let s=parseInt(e);s<parseInt(t);s++)i+=n.replace(/\[\s*i\s*\]/g,"[ "+s+" ]").replace(/UNROLLED_LOOP_INDEX/g,s);return i}function x0(r){let e=`precision ${r.precision} float;
	precision ${r.precision} int;
	precision ${r.precision} sampler2D;
	precision ${r.precision} samplerCube;
	precision ${r.precision} sampler3D;
	precision ${r.precision} sampler2DArray;
	precision ${r.precision} sampler2DShadow;
	precision ${r.precision} samplerCubeShadow;
	precision ${r.precision} sampler2DArrayShadow;
	precision ${r.precision} isampler2D;
	precision ${r.precision} isampler3D;
	precision ${r.precision} isamplerCube;
	precision ${r.precision} isampler2DArray;
	precision ${r.precision} usampler2D;
	precision ${r.precision} usampler3D;
	precision ${r.precision} usamplerCube;
	precision ${r.precision} usampler2DArray;
	`;return r.precision==="highp"?e+=`
#define HIGH_PRECISION`:r.precision==="mediump"?e+=`
#define MEDIUM_PRECISION`:r.precision==="lowp"&&(e+=`
#define LOW_PRECISION`),e}var dv={[Cs]:"SHADOWMAP_TYPE_PCF",[Da]:"SHADOWMAP_TYPE_VSM"},pv={[Fa]:"ENVMAP_TYPE_CUBE",[Ps]:"ENVMAP_TYPE_CUBE",[ol]:"ENVMAP_TYPE_CUBE_UV"},fv={[Ps]:"ENVMAP_MODE_REFRACTION"},mv={[Lm]:"ENVMAP_BLENDING_MULTIPLY",[Dm]:"ENVMAP_BLENDING_MIX",[Um]:"ENVMAP_BLENDING_ADD"};function gv(r,e,t,n){let i=r.getContext(),s=t.defines,a=t.vertexShader,o=t.fragmentShader,h=(function(ae){return dv[ae.shadowMapType]||"SHADOWMAP_TYPE_BASIC"})(t),l=(function(ae){return ae.envMap===!1?"ENVMAP_TYPE_CUBE":pv[ae.envMapMode]||"ENVMAP_TYPE_CUBE"})(t),d=(function(ae){return ae.envMap===!1?"ENVMAP_MODE_REFLECTION":fv[ae.envMapMode]||"ENVMAP_MODE_REFLECTION"})(t),f=(function(ae){return ae.envMap===!1?"ENVMAP_BLENDING_NONE":mv[ae.combine]||"ENVMAP_BLENDING_NONE"})(t),v=(function(ae){let ie=ae.envMapCubeUVHeight;if(ie===null)return null;let Q=Math.log2(ie)-2,re=1/ie;return{texelWidth:1/(3*Math.max(Math.pow(2,Q),112)),texelHeight:re,maxMip:Q}})(t),g=(function(ae){return[ae.extensionClipCullDistance?"#extension GL_ANGLE_clip_cull_distance : require":"",ae.extensionMultiDraw?"#extension GL_ANGLE_multi_draw : require":""].filter(ul).join(`
`)})(t),M=(function(ae){let ie=[];for(let Q in ae){let re=ae[Q];re!==!1&&ie.push("#define "+Q+" "+re)}return ie.join(`
`)})(s),x=i.createProgram(),u,m,_=t.glslVersion?"#version "+t.glslVersion+`
`:"";t.isRawShaderMaterial?(u=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M].filter(ul).join(`
`),u.length>0&&(u+=`
`),m=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M].filter(ul).join(`
`),m.length>0&&(m+=`
`)):(u=[x0(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M,t.extensionClipCullDistance?"#define USE_CLIP_DISTANCE":"",t.batching?"#define USE_BATCHING":"",t.batchingColor?"#define USE_BATCHING_COLOR":"",t.instancing?"#define USE_INSTANCING":"",t.instancingColor?"#define USE_INSTANCING_COLOR":"",t.instancingMorph?"#define USE_INSTANCING_MORPH":"",t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.map?"#define USE_MAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+d:"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.displacementMap?"#define USE_DISPLACEMENTMAP":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.mapUv?"#define MAP_UV "+t.mapUv:"",t.alphaMapUv?"#define ALPHAMAP_UV "+t.alphaMapUv:"",t.lightMapUv?"#define LIGHTMAP_UV "+t.lightMapUv:"",t.aoMapUv?"#define AOMAP_UV "+t.aoMapUv:"",t.emissiveMapUv?"#define EMISSIVEMAP_UV "+t.emissiveMapUv:"",t.bumpMapUv?"#define BUMPMAP_UV "+t.bumpMapUv:"",t.normalMapUv?"#define NORMALMAP_UV "+t.normalMapUv:"",t.displacementMapUv?"#define DISPLACEMENTMAP_UV "+t.displacementMapUv:"",t.metalnessMapUv?"#define METALNESSMAP_UV "+t.metalnessMapUv:"",t.roughnessMapUv?"#define ROUGHNESSMAP_UV "+t.roughnessMapUv:"",t.anisotropyMapUv?"#define ANISOTROPYMAP_UV "+t.anisotropyMapUv:"",t.clearcoatMapUv?"#define CLEARCOATMAP_UV "+t.clearcoatMapUv:"",t.clearcoatNormalMapUv?"#define CLEARCOAT_NORMALMAP_UV "+t.clearcoatNormalMapUv:"",t.clearcoatRoughnessMapUv?"#define CLEARCOAT_ROUGHNESSMAP_UV "+t.clearcoatRoughnessMapUv:"",t.iridescenceMapUv?"#define IRIDESCENCEMAP_UV "+t.iridescenceMapUv:"",t.iridescenceThicknessMapUv?"#define IRIDESCENCE_THICKNESSMAP_UV "+t.iridescenceThicknessMapUv:"",t.sheenColorMapUv?"#define SHEEN_COLORMAP_UV "+t.sheenColorMapUv:"",t.sheenRoughnessMapUv?"#define SHEEN_ROUGHNESSMAP_UV "+t.sheenRoughnessMapUv:"",t.specularMapUv?"#define SPECULARMAP_UV "+t.specularMapUv:"",t.specularColorMapUv?"#define SPECULAR_COLORMAP_UV "+t.specularColorMapUv:"",t.specularIntensityMapUv?"#define SPECULAR_INTENSITYMAP_UV "+t.specularIntensityMapUv:"",t.transmissionMapUv?"#define TRANSMISSIONMAP_UV "+t.transmissionMapUv:"",t.thicknessMapUv?"#define THICKNESSMAP_UV "+t.thicknessMapUv:"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors?"#define USE_COLOR":"",t.vertexAlphas?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.flatShading?"#define FLAT_SHADED":"",t.skinning?"#define USE_SKINNING":"",t.morphTargets?"#define USE_MORPHTARGETS":"",t.morphNormals&&t.flatShading===!1?"#define USE_MORPHNORMALS":"",t.morphColors?"#define USE_MORPHCOLORS":"",t.morphTargetsCount>0?"#define MORPHTARGETS_TEXTURE_STRIDE "+t.morphTextureStride:"",t.morphTargetsCount>0?"#define MORPHTARGETS_COUNT "+t.morphTargetsCount:"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+h:"",t.sizeAttenuation?"#define USE_SIZEATTENUATION":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 modelMatrix;","uniform mat4 modelViewMatrix;","uniform mat4 projectionMatrix;","uniform mat4 viewMatrix;","uniform mat3 normalMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;","#ifdef USE_INSTANCING","	attribute mat4 instanceMatrix;","#endif","#ifdef USE_INSTANCING_COLOR","	attribute vec3 instanceColor;","#endif","#ifdef USE_INSTANCING_MORPH","	uniform sampler2D morphTexture;","#endif","attribute vec3 position;","attribute vec3 normal;","attribute vec2 uv;","#ifdef USE_UV1","	attribute vec2 uv1;","#endif","#ifdef USE_UV2","	attribute vec2 uv2;","#endif","#ifdef USE_UV3","	attribute vec2 uv3;","#endif","#ifdef USE_TANGENT","	attribute vec4 tangent;","#endif","#if defined( USE_COLOR_ALPHA )","	attribute vec4 color;","#elif defined( USE_COLOR )","	attribute vec3 color;","#endif","#ifdef USE_SKINNING","	attribute vec4 skinIndex;","	attribute vec4 skinWeight;","#endif",`
`].filter(ul).join(`
`),m=[x0(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M,t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.alphaToCoverage?"#define ALPHA_TO_COVERAGE":"",t.map?"#define USE_MAP":"",t.matcap?"#define USE_MATCAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+l:"",t.envMap?"#define "+d:"",t.envMap?"#define "+f:"",v?"#define CUBEUV_TEXEL_WIDTH "+v.texelWidth:"",v?"#define CUBEUV_TEXEL_HEIGHT "+v.texelHeight:"",v?"#define CUBEUV_MAX_MIP "+v.maxMip+".0":"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoat?"#define USE_CLEARCOAT":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.dispersion?"#define USE_DISPERSION":"",t.iridescence?"#define USE_IRIDESCENCE":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaTest?"#define USE_ALPHATEST":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.sheen?"#define USE_SHEEN":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors||t.instancingColor?"#define USE_COLOR":"",t.vertexAlphas||t.batchingColor?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.gradientMap?"#define USE_GRADIENTMAP":"",t.flatShading?"#define FLAT_SHADED":"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+h:"",t.premultipliedAlpha?"#define PREMULTIPLIED_ALPHA":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.decodeVideoTexture?"#define DECODE_VIDEO_TEXTURE":"",t.decodeVideoTextureEmissive?"#define DECODE_VIDEO_TEXTURE_EMISSIVE":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 viewMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;",t.toneMapping!==ji?"#define TONE_MAPPING":"",t.toneMapping!==ji?Bt.tonemapping_pars_fragment:"",t.toneMapping!==ji?sv("toneMapping",t.toneMapping):"",t.dithering?"#define DITHERING":"",t.opaque?"#define OPAQUE":"",Bt.colorspace_pars_fragment,iv("linearToOutputTexel",t.outputColorSpace),av(),t.useDepthPacking?"#define DEPTH_PACKING "+t.depthPacking:"",`
`].filter(ul).join(`
`)),a=Cp(a),a=g0(a,t),a=v0(a,t),o=Cp(o),o=g0(o,t),o=v0(o,t),a=_0(a),o=_0(o),t.isRawShaderMaterial!==!0&&(_=`#version 300 es
`,u=[g,"#define attribute in","#define varying out","#define texture2D texture"].join(`
`)+`
`+u,m=["#define varying in",t.glslVersion===dp?"":"layout(location = 0) out highp vec4 pc_fragColor;",t.glslVersion===dp?"":"#define gl_FragColor pc_fragColor","#define gl_FragDepthEXT gl_FragDepth","#define texture2D texture","#define textureCube texture","#define texture2DProj textureProj","#define texture2DLodEXT textureLod","#define texture2DProjLodEXT textureProjLod","#define textureCubeLodEXT textureLod","#define texture2DGradEXT textureGrad","#define texture2DProjGradEXT textureProjGrad","#define textureCubeGradEXT textureGrad"].join(`
`)+`
`+m);let S=_+u+a,w=_+m+o,A=p0(i,i.VERTEX_SHADER,S),C=p0(i,i.FRAGMENT_SHADER,w);function z(ae){if(r.debug.checkShaderErrors){let ie=i.getProgramInfoLog(x)||"",Q=i.getShaderInfoLog(A)||"",re=i.getShaderInfoLog(C)||"",ce=ie.trim(),ue=Q.trim(),ee=re.trim(),ve=!0,_e=!0;if(i.getProgramParameter(x,i.LINK_STATUS)===!1)if(ve=!1,typeof r.debug.onShaderError=="function")r.debug.onShaderError(i,x,A,C);else{let ze=m0(i,A,"vertex"),Be=m0(i,C,"fragment");bt("THREE.WebGLProgram: Shader Error "+i.getError()+" - VALIDATE_STATUS "+i.getProgramParameter(x,i.VALIDATE_STATUS)+`

Material Name: `+ae.name+`
Material Type: `+ae.type+`

Program Info Log: `+ce+`
`+ze+`
`+Be)}else ce!==""?_t("WebGLProgram: Program Info Log:",ce):ue!==""&&ee!==""||(_e=!1);_e&&(ae.diagnostics={runnable:ve,programLog:ce,vertexShader:{log:ue,prefix:u},fragmentShader:{log:ee,prefix:m}})}i.deleteShader(A),i.deleteShader(C),V=new Ha(i,x),F=(function(ie,Q){let re={},ce=ie.getProgramParameter(Q,ie.ACTIVE_ATTRIBUTES);for(let ue=0;ue<ce;ue++){let ee=ie.getActiveAttrib(Q,ue),ve=ee.name,_e=1;ee.type===ie.FLOAT_MAT2&&(_e=2),ee.type===ie.FLOAT_MAT3&&(_e=3),ee.type===ie.FLOAT_MAT4&&(_e=4),re[ve]={type:ee.type,location:ie.getAttribLocation(Q,ve),locationSize:_e}}return re})(i,x)}let V,F;i.attachShader(x,A),i.attachShader(x,C),t.index0AttributeName!==void 0?i.bindAttribLocation(x,0,t.index0AttributeName):t.morphTargets===!0&&i.bindAttribLocation(x,0,"position"),i.linkProgram(x),this.getUniforms=function(){return V===void 0&&z(this),V},this.getAttributes=function(){return F===void 0&&z(this),F};let J=t.rendererExtensionParallelShaderCompile===!1;return this.isReady=function(){return J===!1&&(J=i.getProgramParameter(x,37297)),J},this.destroy=function(){n.releaseStatesOfProgram(this),i.deleteProgram(x),this.program=void 0},this.type=t.shaderType,this.name=t.shaderName,this.id=nv++,this.cacheKey=e,this.usedTimes=1,this.program=x,this.vertexShader=A,this.fragmentShader=C,this}var vv=0,Rp=class{constructor(){this.shaderCache=new Map,this.materialCache=new Map}update(e){let t=e.vertexShader,n=e.fragmentShader,i=this._getShaderStage(t),s=this._getShaderStage(n),a=this._getShaderCacheForMaterial(e);return a.has(i)===!1&&(a.add(i),i.usedTimes++),a.has(s)===!1&&(a.add(s),s.usedTimes++),this}remove(e){let t=this.materialCache.get(e);for(let n of t)n.usedTimes--,n.usedTimes===0&&this.shaderCache.delete(n.code);return this.materialCache.delete(e),this}getVertexShaderID(e){return this._getShaderStage(e.vertexShader).id}getFragmentShaderID(e){return this._getShaderStage(e.fragmentShader).id}dispose(){this.shaderCache.clear(),this.materialCache.clear()}_getShaderCacheForMaterial(e){let t=this.materialCache,n=t.get(e);return n===void 0&&(n=new Set,t.set(e,n)),n}_getShaderStage(e){let t=this.shaderCache,n=t.get(e);return n===void 0&&(n=new Pp(e),t.set(e,n)),n}},Pp=class{constructor(e){this.id=vv++,this.code=e,this.usedTimes=0}};function _v(r,e,t,n,i,s){let a=new Ta,o=new Rp,h=new Set,l=[],d=new Map,f=n.logarithmicDepthBuffer,v=n.precision,g={MeshDepthMaterial:"depth",MeshDistanceMaterial:"distance",MeshNormalMaterial:"normal",MeshBasicMaterial:"basic",MeshLambertMaterial:"lambert",MeshPhongMaterial:"phong",MeshToonMaterial:"toon",MeshStandardMaterial:"physical",MeshPhysicalMaterial:"physical",MeshMatcapMaterial:"matcap",LineBasicMaterial:"basic",LineDashedMaterial:"dashed",PointsMaterial:"points",ShadowMaterial:"shadow",SpriteMaterial:"sprite"};function M(x){return h.add(x),x===0?"uv":`uv${x}`}return{getParameters:function(x,u,m,_,S){let w=_.fog,A=S.geometry,C=x.isMeshStandardMaterial||x.isMeshLambertMaterial||x.isMeshPhongMaterial?_.environment:null,z=x.isMeshStandardMaterial||x.isMeshLambertMaterial&&!x.envMap||x.isMeshPhongMaterial&&!x.envMap,V=e.get(x.envMap||C,z),F=V&&V.mapping===ol?V.image.height:null,J=g[x.type];x.precision!==null&&(v=n.getMaxPrecision(x.precision),v!==x.precision&&_t("WebGLProgram.getParameters:",x.precision,"not supported, using",v,"instead."));let ae=A.morphAttributes.position||A.morphAttributes.normal||A.morphAttributes.color,ie=ae!==void 0?ae.length:0,Q,re,ce,ue,ee=0;if(A.morphAttributes.position!==void 0&&(ee=1),A.morphAttributes.normal!==void 0&&(ee=2),A.morphAttributes.color!==void 0&&(ee=3),J){let Me=lr[J];Q=Me.vertexShader,re=Me.fragmentShader}else Q=x.vertexShader,re=x.fragmentShader,o.update(x),ce=o.getVertexShaderID(x),ue=o.getFragmentShaderID(x);let ve=r.getRenderTarget(),_e=r.state.buffers.depth.getReversed(),ze=S.isInstancedMesh===!0,Be=S.isBatchedMesh===!0,pe=!!x.map,Ee=!!x.matcap,Pe=!!V,Fe=!!x.aoMap,Ke=!!x.lightMap,We=!!x.bumpMap,D=!!x.normalMap,I=!!x.displacementMap,te=!!x.emissiveMap,X=!!x.metalnessMap,R=!!x.roughnessMap,O=x.anisotropy>0,K=x.clearcoat>0,$=x.dispersion>0,Te=x.iridescence>0,we=x.sheen>0,ne=x.transmission>0,ye=O&&!!x.anisotropyMap,be=K&&!!x.clearcoatMap,fe=K&&!!x.clearcoatNormalMap,Se=K&&!!x.clearcoatRoughnessMap,Le=Te&&!!x.iridescenceMap,Ve=Te&&!!x.iridescenceThicknessMap,et=we&&!!x.sheenColorMap,tt=we&&!!x.sheenRoughnessMap,ht=!!x.specularMap,je=!!x.specularColorMap,L=!!x.specularIntensityMap,me=ne&&!!x.transmissionMap,j=ne&&!!x.thicknessMap,G=!!x.gradientMap,q=!!x.alphaMap,Y=x.alphaTest>0,oe=!!x.alphaHash,Z=!!x.extensions,Ue=ji;x.toneMapped&&(ve!==null&&ve.isXRRenderTarget!==!0||(Ue=r.toneMapping));let De={shaderID:J,shaderType:x.type,shaderName:x.name,vertexShader:Q,fragmentShader:re,defines:x.defines,customVertexShaderID:ce,customFragmentShaderID:ue,isRawShaderMaterial:x.isRawShaderMaterial===!0,glslVersion:x.glslVersion,precision:v,batching:Be,batchingColor:Be&&S._colorsTexture!==null,instancing:ze,instancingColor:ze&&S.instanceColor!==null,instancingMorph:ze&&S.morphTexture!==null,outputColorSpace:ve===null?r.outputColorSpace:ve.isXRRenderTarget===!0?ve.texture.colorSpace:Ms,alphaToCoverage:!!x.alphaToCoverage,map:pe,matcap:Ee,envMap:Pe,envMapMode:Pe&&V.mapping,envMapCubeUVHeight:F,aoMap:Fe,lightMap:Ke,bumpMap:We,normalMap:D,displacementMap:I,emissiveMap:te,normalMapObjectSpace:D&&x.normalMapType===zm,normalMapTangentSpace:D&&x.normalMapType===Bm,metalnessMap:X,roughnessMap:R,anisotropy:O,anisotropyMap:ye,clearcoat:K,clearcoatMap:be,clearcoatNormalMap:fe,clearcoatRoughnessMap:Se,dispersion:$,iridescence:Te,iridescenceMap:Le,iridescenceThicknessMap:Ve,sheen:we,sheenColorMap:et,sheenRoughnessMap:tt,specularMap:ht,specularColorMap:je,specularIntensityMap:L,transmission:ne,transmissionMap:me,thicknessMap:j,gradientMap:G,opaque:x.transparent===!1&&x.blending===sl&&x.alphaToCoverage===!1,alphaMap:q,alphaTest:Y,alphaHash:oe,combine:x.combine,mapUv:pe&&M(x.map.channel),aoMapUv:Fe&&M(x.aoMap.channel),lightMapUv:Ke&&M(x.lightMap.channel),bumpMapUv:We&&M(x.bumpMap.channel),normalMapUv:D&&M(x.normalMap.channel),displacementMapUv:I&&M(x.displacementMap.channel),emissiveMapUv:te&&M(x.emissiveMap.channel),metalnessMapUv:X&&M(x.metalnessMap.channel),roughnessMapUv:R&&M(x.roughnessMap.channel),anisotropyMapUv:ye&&M(x.anisotropyMap.channel),clearcoatMapUv:be&&M(x.clearcoatMap.channel),clearcoatNormalMapUv:fe&&M(x.clearcoatNormalMap.channel),clearcoatRoughnessMapUv:Se&&M(x.clearcoatRoughnessMap.channel),iridescenceMapUv:Le&&M(x.iridescenceMap.channel),iridescenceThicknessMapUv:Ve&&M(x.iridescenceThicknessMap.channel),sheenColorMapUv:et&&M(x.sheenColorMap.channel),sheenRoughnessMapUv:tt&&M(x.sheenRoughnessMap.channel),specularMapUv:ht&&M(x.specularMap.channel),specularColorMapUv:je&&M(x.specularColorMap.channel),specularIntensityMapUv:L&&M(x.specularIntensityMap.channel),transmissionMapUv:me&&M(x.transmissionMap.channel),thicknessMapUv:j&&M(x.thicknessMap.channel),alphaMapUv:q&&M(x.alphaMap.channel),vertexTangents:!!A.attributes.tangent&&(D||O),vertexColors:x.vertexColors,vertexAlphas:x.vertexColors===!0&&!!A.attributes.color&&A.attributes.color.itemSize===4,pointsUvs:S.isPoints===!0&&!!A.attributes.uv&&(pe||q),fog:!!w,useFog:x.fog===!0,fogExp2:!!w&&w.isFogExp2,flatShading:x.wireframe===!1&&(x.flatShading===!0||A.attributes.normal===void 0&&D===!1&&(x.isMeshLambertMaterial||x.isMeshPhongMaterial||x.isMeshStandardMaterial||x.isMeshPhysicalMaterial)),sizeAttenuation:x.sizeAttenuation===!0,logarithmicDepthBuffer:f,reversedDepthBuffer:_e,skinning:S.isSkinnedMesh===!0,morphTargets:A.morphAttributes.position!==void 0,morphNormals:A.morphAttributes.normal!==void 0,morphColors:A.morphAttributes.color!==void 0,morphTargetsCount:ie,morphTextureStride:ee,numDirLights:u.directional.length,numPointLights:u.point.length,numSpotLights:u.spot.length,numSpotLightMaps:u.spotLightMap.length,numRectAreaLights:u.rectArea.length,numHemiLights:u.hemi.length,numDirLightShadows:u.directionalShadowMap.length,numPointLightShadows:u.pointShadowMap.length,numSpotLightShadows:u.spotShadowMap.length,numSpotLightShadowsWithMaps:u.numSpotLightShadowsWithMaps,numLightProbes:u.numLightProbes,numClippingPlanes:s.numPlanes,numClipIntersection:s.numIntersection,dithering:x.dithering,shadowMapEnabled:r.shadowMap.enabled&&m.length>0,shadowMapType:r.shadowMap.type,toneMapping:Ue,decodeVideoTexture:pe&&x.map.isVideoTexture===!0&&Xt.getTransfer(x.map.colorSpace)===tn,decodeVideoTextureEmissive:te&&x.emissiveMap.isVideoTexture===!0&&Xt.getTransfer(x.emissiveMap.colorSpace)===tn,premultipliedAlpha:x.premultipliedAlpha,doubleSided:x.side===ci,flipSided:x.side===di,useDepthPacking:x.depthPacking>=0,depthPacking:x.depthPacking||0,index0AttributeName:x.index0AttributeName,extensionClipCullDistance:Z&&x.extensions.clipCullDistance===!0&&t.has("WEBGL_clip_cull_distance"),extensionMultiDraw:(Z&&x.extensions.multiDraw===!0||Be)&&t.has("WEBGL_multi_draw"),rendererExtensionParallelShaderCompile:t.has("KHR_parallel_shader_compile"),customProgramCacheKey:x.customProgramCacheKey()};return De.vertexUv1s=h.has(1),De.vertexUv2s=h.has(2),De.vertexUv3s=h.has(3),h.clear(),De},getProgramCacheKey:function(x){let u=[];if(x.shaderID?u.push(x.shaderID):(u.push(x.customVertexShaderID),u.push(x.customFragmentShaderID)),x.defines!==void 0)for(let m in x.defines)u.push(m),u.push(x.defines[m]);return x.isRawShaderMaterial===!1&&((function(m,_){m.push(_.precision),m.push(_.outputColorSpace),m.push(_.envMapMode),m.push(_.envMapCubeUVHeight),m.push(_.mapUv),m.push(_.alphaMapUv),m.push(_.lightMapUv),m.push(_.aoMapUv),m.push(_.bumpMapUv),m.push(_.normalMapUv),m.push(_.displacementMapUv),m.push(_.emissiveMapUv),m.push(_.metalnessMapUv),m.push(_.roughnessMapUv),m.push(_.anisotropyMapUv),m.push(_.clearcoatMapUv),m.push(_.clearcoatNormalMapUv),m.push(_.clearcoatRoughnessMapUv),m.push(_.iridescenceMapUv),m.push(_.iridescenceThicknessMapUv),m.push(_.sheenColorMapUv),m.push(_.sheenRoughnessMapUv),m.push(_.specularMapUv),m.push(_.specularColorMapUv),m.push(_.specularIntensityMapUv),m.push(_.transmissionMapUv),m.push(_.thicknessMapUv),m.push(_.combine),m.push(_.fogExp2),m.push(_.sizeAttenuation),m.push(_.morphTargetsCount),m.push(_.morphAttributeCount),m.push(_.numDirLights),m.push(_.numPointLights),m.push(_.numSpotLights),m.push(_.numSpotLightMaps),m.push(_.numHemiLights),m.push(_.numRectAreaLights),m.push(_.numDirLightShadows),m.push(_.numPointLightShadows),m.push(_.numSpotLightShadows),m.push(_.numSpotLightShadowsWithMaps),m.push(_.numLightProbes),m.push(_.shadowMapType),m.push(_.toneMapping),m.push(_.numClippingPlanes),m.push(_.numClipIntersection),m.push(_.depthPacking)})(u,x),(function(m,_){a.disableAll(),_.instancing&&a.enable(0),_.instancingColor&&a.enable(1),_.instancingMorph&&a.enable(2),_.matcap&&a.enable(3),_.envMap&&a.enable(4),_.normalMapObjectSpace&&a.enable(5),_.normalMapTangentSpace&&a.enable(6),_.clearcoat&&a.enable(7),_.iridescence&&a.enable(8),_.alphaTest&&a.enable(9),_.vertexColors&&a.enable(10),_.vertexAlphas&&a.enable(11),_.vertexUv1s&&a.enable(12),_.vertexUv2s&&a.enable(13),_.vertexUv3s&&a.enable(14),_.vertexTangents&&a.enable(15),_.anisotropy&&a.enable(16),_.alphaHash&&a.enable(17),_.batching&&a.enable(18),_.dispersion&&a.enable(19),_.batchingColor&&a.enable(20),_.gradientMap&&a.enable(21),m.push(a.mask),a.disableAll(),_.fog&&a.enable(0),_.useFog&&a.enable(1),_.flatShading&&a.enable(2),_.logarithmicDepthBuffer&&a.enable(3),_.reversedDepthBuffer&&a.enable(4),_.skinning&&a.enable(5),_.morphTargets&&a.enable(6),_.morphNormals&&a.enable(7),_.morphColors&&a.enable(8),_.premultipliedAlpha&&a.enable(9),_.shadowMapEnabled&&a.enable(10),_.doubleSided&&a.enable(11),_.flipSided&&a.enable(12),_.useDepthPacking&&a.enable(13),_.dithering&&a.enable(14),_.transmission&&a.enable(15),_.sheen&&a.enable(16),_.opaque&&a.enable(17),_.pointsUvs&&a.enable(18),_.decodeVideoTexture&&a.enable(19),_.decodeVideoTextureEmissive&&a.enable(20),_.alphaToCoverage&&a.enable(21),m.push(a.mask)})(u,x),u.push(r.outputColorSpace)),u.push(x.customProgramCacheKey),u.join()},getUniforms:function(x){let u=g[x.type],m;if(u){let _=lr[u];m=e0.clone(_.uniforms)}else m=x.uniforms;return m},acquireProgram:function(x,u){let m=d.get(u);return m!==void 0?++m.usedTimes:(m=new gv(r,u,x,i),l.push(m),d.set(u,m)),m},releaseProgram:function(x){if(--x.usedTimes===0){let u=l.indexOf(x);l[u]=l[l.length-1],l.pop(),d.delete(x.cacheKey),x.destroy()}},releaseShaderCache:function(x){o.remove(x)},programs:l,dispose:function(){o.dispose()}}}function xv(){let r=new WeakMap;return{has:function(e){return r.has(e)},get:function(e){let t=r.get(e);return t===void 0&&(t={},r.set(e,t)),t},remove:function(e){r.delete(e)},update:function(e,t,n){r.get(e)[t]=n},dispose:function(){r=new WeakMap}}}function yv(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.material.id!==e.material.id?r.material.id-e.material.id:r.materialVariant!==e.materialVariant?r.materialVariant-e.materialVariant:r.z!==e.z?r.z-e.z:r.id-e.id}function y0(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.z!==e.z?e.z-r.z:r.id-e.id}function M0(){let r=[],e=0,t=[],n=[],i=[];function s(o){let h=0;return o.isInstancedMesh&&(h+=2),o.isSkinnedMesh&&(h+=1),h}function a(o,h,l,d,f,v){let g=r[e];return g===void 0?(g={id:o.id,object:o,geometry:h,material:l,materialVariant:s(o),groupOrder:d,renderOrder:o.renderOrder,z:f,group:v},r[e]=g):(g.id=o.id,g.object=o,g.geometry=h,g.material=l,g.materialVariant=s(o),g.groupOrder=d,g.renderOrder=o.renderOrder,g.z=f,g.group=v),e++,g}return{opaque:t,transmissive:n,transparent:i,init:function(){e=0,t.length=0,n.length=0,i.length=0},push:function(o,h,l,d,f,v){let g=a(o,h,l,d,f,v);l.transmission>0?n.push(g):l.transparent===!0?i.push(g):t.push(g)},unshift:function(o,h,l,d,f,v){let g=a(o,h,l,d,f,v);l.transmission>0?n.unshift(g):l.transparent===!0?i.unshift(g):t.unshift(g)},finish:function(){for(let o=e,h=r.length;o<h;o++){let l=r[o];if(l.id===null)break;l.id=null,l.object=null,l.geometry=null,l.material=null,l.group=null}},sort:function(o,h){t.length>1&&t.sort(o||yv),n.length>1&&n.sort(h||y0),i.length>1&&i.sort(h||y0)}}}function Mv(){let r=new WeakMap;return{get:function(e,t){let n=r.get(e),i;return n===void 0?(i=new M0,r.set(e,[i])):t>=n.length?(i=new M0,n.push(i)):i=n[t],i},dispose:function(){r=new WeakMap}}}function bv(){let r={};return{get:function(e){if(r[e.id]!==void 0)return r[e.id];let t;switch(e.type){case"DirectionalLight":t={direction:new P,color:new Ze};break;case"SpotLight":t={position:new P,direction:new P,color:new Ze,distance:0,coneCos:0,penumbraCos:0,decay:0};break;case"PointLight":t={position:new P,color:new Ze,distance:0,decay:0};break;case"HemisphereLight":t={direction:new P,skyColor:new Ze,groundColor:new Ze};break;case"RectAreaLight":t={color:new Ze,position:new P,halfWidth:new P,halfHeight:new P}}return r[e.id]=t,t}}}var Sv=0;function Ev(r,e){return(e.castShadow?2:0)-(r.castShadow?2:0)+(e.map?1:0)-(r.map?1:0)}function Tv(r){let e=new bv,t=(function(){let o={};return{get:function(h){if(o[h.id]!==void 0)return o[h.id];let l;switch(h.type){case"DirectionalLight":case"SpotLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Ne};break;case"PointLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Ne,shadowCameraNear:1,shadowCameraFar:1e3}}return o[h.id]=l,l}}})(),n={version:0,hash:{directionalLength:-1,pointLength:-1,spotLength:-1,rectAreaLength:-1,hemiLength:-1,numDirectionalShadows:-1,numPointShadows:-1,numSpotShadows:-1,numSpotMaps:-1,numLightProbes:-1},ambient:[0,0,0],probe:[],directional:[],directionalShadow:[],directionalShadowMap:[],directionalShadowMatrix:[],spot:[],spotLightMap:[],spotShadow:[],spotShadowMap:[],spotLightMatrix:[],rectArea:[],rectAreaLTC1:null,rectAreaLTC2:null,point:[],pointShadow:[],pointShadowMap:[],pointShadowMatrix:[],hemi:[],numSpotLightShadowsWithMaps:0,numLightProbes:0};for(let o=0;o<9;o++)n.probe.push(new P);let i=new P,s=new lt,a=new lt;return{setup:function(o){let h=0,l=0,d=0;for(let z=0;z<9;z++)n.probe[z].set(0,0,0);let f=0,v=0,g=0,M=0,x=0,u=0,m=0,_=0,S=0,w=0,A=0;o.sort(Ev);for(let z=0,V=o.length;z<V;z++){let F=o[z],J=F.color,ae=F.intensity,ie=F.distance,Q=null;if(F.shadow&&F.shadow.map&&(Q=F.shadow.map.texture.format===za?F.shadow.map.texture:F.shadow.map.depthTexture||F.shadow.map.texture),F.isAmbientLight)h+=J.r*ae,l+=J.g*ae,d+=J.b*ae;else if(F.isLightProbe){for(let re=0;re<9;re++)n.probe[re].addScaledVector(F.sh.coefficients[re],ae);A++}else if(F.isDirectionalLight){let re=e.get(F);if(re.color.copy(F.color).multiplyScalar(F.intensity),F.castShadow){let ce=F.shadow,ue=t.get(F);ue.shadowIntensity=ce.intensity,ue.shadowBias=ce.bias,ue.shadowNormalBias=ce.normalBias,ue.shadowRadius=ce.radius,ue.shadowMapSize=ce.mapSize,n.directionalShadow[f]=ue,n.directionalShadowMap[f]=Q,n.directionalShadowMatrix[f]=F.shadow.matrix,u++}n.directional[f]=re,f++}else if(F.isSpotLight){let re=e.get(F);re.position.setFromMatrixPosition(F.matrixWorld),re.color.copy(J).multiplyScalar(ae),re.distance=ie,re.coneCos=Math.cos(F.angle),re.penumbraCos=Math.cos(F.angle*(1-F.penumbra)),re.decay=F.decay,n.spot[g]=re;let ce=F.shadow;if(F.map&&(n.spotLightMap[S]=F.map,S++,ce.updateMatrices(F),F.castShadow&&w++),n.spotLightMatrix[g]=ce.matrix,F.castShadow){let ue=t.get(F);ue.shadowIntensity=ce.intensity,ue.shadowBias=ce.bias,ue.shadowNormalBias=ce.normalBias,ue.shadowRadius=ce.radius,ue.shadowMapSize=ce.mapSize,n.spotShadow[g]=ue,n.spotShadowMap[g]=Q,_++}g++}else if(F.isRectAreaLight){let re=e.get(F);re.color.copy(J).multiplyScalar(ae),re.halfWidth.set(.5*F.width,0,0),re.halfHeight.set(0,.5*F.height,0),n.rectArea[M]=re,M++}else if(F.isPointLight){let re=e.get(F);if(re.color.copy(F.color).multiplyScalar(F.intensity),re.distance=F.distance,re.decay=F.decay,F.castShadow){let ce=F.shadow,ue=t.get(F);ue.shadowIntensity=ce.intensity,ue.shadowBias=ce.bias,ue.shadowNormalBias=ce.normalBias,ue.shadowRadius=ce.radius,ue.shadowMapSize=ce.mapSize,ue.shadowCameraNear=ce.camera.near,ue.shadowCameraFar=ce.camera.far,n.pointShadow[v]=ue,n.pointShadowMap[v]=Q,n.pointShadowMatrix[v]=F.shadow.matrix,m++}n.point[v]=re,v++}else if(F.isHemisphereLight){let re=e.get(F);re.skyColor.copy(F.color).multiplyScalar(ae),re.groundColor.copy(F.groundColor).multiplyScalar(ae),n.hemi[x]=re,x++}}M>0&&(r.has("OES_texture_float_linear")===!0?(n.rectAreaLTC1=Ye.LTC_FLOAT_1,n.rectAreaLTC2=Ye.LTC_FLOAT_2):(n.rectAreaLTC1=Ye.LTC_HALF_1,n.rectAreaLTC2=Ye.LTC_HALF_2)),n.ambient[0]=h,n.ambient[1]=l,n.ambient[2]=d;let C=n.hash;C.directionalLength===f&&C.pointLength===v&&C.spotLength===g&&C.rectAreaLength===M&&C.hemiLength===x&&C.numDirectionalShadows===u&&C.numPointShadows===m&&C.numSpotShadows===_&&C.numSpotMaps===S&&C.numLightProbes===A||(n.directional.length=f,n.spot.length=g,n.rectArea.length=M,n.point.length=v,n.hemi.length=x,n.directionalShadow.length=u,n.directionalShadowMap.length=u,n.pointShadow.length=m,n.pointShadowMap.length=m,n.spotShadow.length=_,n.spotShadowMap.length=_,n.directionalShadowMatrix.length=u,n.pointShadowMatrix.length=m,n.spotLightMatrix.length=_+S-w,n.spotLightMap.length=S,n.numSpotLightShadowsWithMaps=w,n.numLightProbes=A,C.directionalLength=f,C.pointLength=v,C.spotLength=g,C.rectAreaLength=M,C.hemiLength=x,C.numDirectionalShadows=u,C.numPointShadows=m,C.numSpotShadows=_,C.numSpotMaps=S,C.numLightProbes=A,n.version=Sv++)},setupView:function(o,h){let l=0,d=0,f=0,v=0,g=0,M=h.matrixWorldInverse;for(let x=0,u=o.length;x<u;x++){let m=o[x];if(m.isDirectionalLight){let _=n.directional[l];_.direction.setFromMatrixPosition(m.matrixWorld),i.setFromMatrixPosition(m.target.matrixWorld),_.direction.sub(i),_.direction.transformDirection(M),l++}else if(m.isSpotLight){let _=n.spot[f];_.position.setFromMatrixPosition(m.matrixWorld),_.position.applyMatrix4(M),_.direction.setFromMatrixPosition(m.matrixWorld),i.setFromMatrixPosition(m.target.matrixWorld),_.direction.sub(i),_.direction.transformDirection(M),f++}else if(m.isRectAreaLight){let _=n.rectArea[v];_.position.setFromMatrixPosition(m.matrixWorld),_.position.applyMatrix4(M),a.identity(),s.copy(m.matrixWorld),s.premultiply(M),a.extractRotation(s),_.halfWidth.set(.5*m.width,0,0),_.halfHeight.set(0,.5*m.height,0),_.halfWidth.applyMatrix4(a),_.halfHeight.applyMatrix4(a),v++}else if(m.isPointLight){let _=n.point[d];_.position.setFromMatrixPosition(m.matrixWorld),_.position.applyMatrix4(M),d++}else if(m.isHemisphereLight){let _=n.hemi[g];_.direction.setFromMatrixPosition(m.matrixWorld),_.direction.transformDirection(M),g++}}},state:n}}function b0(r){let e=new Tv(r),t=[],n=[],i={lightsArray:t,shadowsArray:n,camera:null,lights:e,transmissionRenderTarget:{}};return{init:function(s){i.camera=s,t.length=0,n.length=0},state:i,setupLights:function(){e.setup(t)},setupLightsView:function(s){e.setupView(t,s)},pushLight:function(s){t.push(s)},pushShadow:function(s){n.push(s)}}}function wv(r){let e=new WeakMap;return{get:function(t,n=0){let i=e.get(t),s;return i===void 0?(s=new b0(r),e.set(t,[s])):n>=i.length?(s=new b0(r),i.push(s)):s=i[n],s},dispose:function(){e=new WeakMap}}}var Av=[new P(1,0,0),new P(-1,0,0),new P(0,1,0),new P(0,-1,0),new P(0,0,1),new P(0,0,-1)],Cv=[new P(0,-1,0),new P(0,-1,0),new P(0,0,1),new P(0,0,-1),new P(0,-1,0),new P(0,-1,0)],S0=new lt,dl=new P,Sp=new P;function Rv(r,e,t){let n=new Kr,i=new Ne,s=new Ne,a=new an,o=new eh,h=new th,l={},d=t.maxTextureSize,f={[Ua]:di,[di]:Ua,[ci]:ci},v=new li({defines:{VSM_SAMPLES:8},uniforms:{shadow_pass:{value:null},resolution:{value:new Ne},radius:{value:4}},vertexShader:`void main() {
	gl_Position = vec4( position, 1.0 );
}`,fragmentShader:`uniform sampler2D shadow_pass;
uniform vec2 resolution;
uniform float radius;
void main() {
	const float samples = float( VSM_SAMPLES );
	float mean = 0.0;
	float squared_mean = 0.0;
	float uvStride = samples <= 1.0 ? 0.0 : 2.0 / ( samples - 1.0 );
	float uvStart = samples <= 1.0 ? 0.0 : - 1.0;
	for ( float i = 0.0; i < samples; i ++ ) {
		float uvOffset = uvStart + i * uvStride;
		#ifdef HORIZONTAL_PASS
			vec2 distribution = texture2D( shadow_pass, ( gl_FragCoord.xy + vec2( uvOffset, 0.0 ) * radius ) / resolution ).rg;
			mean += distribution.x;
			squared_mean += distribution.y * distribution.y + distribution.x * distribution.x;
		#else
			float depth = texture2D( shadow_pass, ( gl_FragCoord.xy + vec2( 0.0, uvOffset ) * radius ) / resolution ).r;
			mean += depth;
			squared_mean += depth * depth;
		#endif
	}
	mean = mean / samples;
	squared_mean = squared_mean / samples;
	float std_dev = sqrt( max( 0.0, squared_mean - mean * mean ) );
	gl_FragColor = vec4( mean, std_dev, 0.0, 1.0 );
}`}),g=v.clone();g.defines.HORIZONTAL_PASS=1;let M=new zt;M.setAttribute("position",new on(new Float32Array([-1,-1,.5,3,-1,.5,-1,3,.5]),3));let x=new Gt(M,v),u=this;this.enabled=!1,this.autoUpdate=!0,this.needsUpdate=!1,this.type=Cs;let m=this.type;function _(C,z){let V=e.update(x);v.defines.VSM_SAMPLES!==C.blurSamples&&(v.defines.VSM_SAMPLES=C.blurSamples,g.defines.VSM_SAMPLES=C.blurSamples,v.needsUpdate=!0,g.needsUpdate=!0),C.mapPass===null&&(C.mapPass=new Gn(i.x,i.y,{format:za,type:Oi})),v.uniforms.shadow_pass.value=C.map.depthTexture,v.uniforms.resolution.value=C.mapSize,v.uniforms.radius.value=C.radius,r.setRenderTarget(C.mapPass),r.clear(),r.renderBufferDirect(z,null,V,v,x,null),g.uniforms.shadow_pass.value=C.mapPass.texture,g.uniforms.resolution.value=C.mapSize,g.uniforms.radius.value=C.radius,r.setRenderTarget(C.map),r.clear(),r.renderBufferDirect(z,null,V,g,x,null)}function S(C,z,V,F){let J=null,ae=V.isPointLight===!0?C.customDistanceMaterial:C.customDepthMaterial;if(ae!==void 0)J=ae;else if(J=V.isPointLight===!0?h:o,r.localClippingEnabled&&z.clipShadows===!0&&Array.isArray(z.clippingPlanes)&&z.clippingPlanes.length!==0||z.displacementMap&&z.displacementScale!==0||z.alphaMap&&z.alphaTest>0||z.map&&z.alphaTest>0||z.alphaToCoverage===!0){let ie=J.uuid,Q=z.uuid,re=l[ie];re===void 0&&(re={},l[ie]=re);let ce=re[Q];ce===void 0&&(ce=J.clone(),re[Q]=ce,z.addEventListener("dispose",A)),J=ce}return J.visible=z.visible,J.wireframe=z.wireframe,J.side=F===Da?z.shadowSide!==null?z.shadowSide:z.side:z.shadowSide!==null?z.shadowSide:f[z.side],J.alphaMap=z.alphaMap,J.alphaTest=z.alphaToCoverage===!0?.5:z.alphaTest,J.map=z.map,J.clipShadows=z.clipShadows,J.clippingPlanes=z.clippingPlanes,J.clipIntersection=z.clipIntersection,J.displacementMap=z.displacementMap,J.displacementScale=z.displacementScale,J.displacementBias=z.displacementBias,J.wireframeLinewidth=z.wireframeLinewidth,J.linewidth=z.linewidth,V.isPointLight===!0&&J.isMeshDistanceMaterial===!0&&(r.properties.get(J).light=V),J}function w(C,z,V,F,J){if(C.visible===!1)return;if(C.layers.test(z.layers)&&(C.isMesh||C.isLine||C.isPoints)&&(C.castShadow||C.receiveShadow&&J===Da)&&(!C.frustumCulled||n.intersectsObject(C))){C.modelViewMatrix.multiplyMatrices(V.matrixWorldInverse,C.matrixWorld);let ie=e.update(C),Q=C.material;if(Array.isArray(Q)){let re=ie.groups;for(let ce=0,ue=re.length;ce<ue;ce++){let ee=re[ce],ve=Q[ee.materialIndex];if(ve&&ve.visible){let _e=S(C,ve,F,J);C.onBeforeShadow(r,C,z,V,ie,_e,ee),r.renderBufferDirect(V,null,ie,_e,C,ee),C.onAfterShadow(r,C,z,V,ie,_e,ee)}}}else if(Q.visible){let re=S(C,Q,F,J);C.onBeforeShadow(r,C,z,V,ie,re,null),r.renderBufferDirect(V,null,ie,re,C,null),C.onAfterShadow(r,C,z,V,ie,re,null)}}let ae=C.children;for(let ie=0,Q=ae.length;ie<Q;ie++)w(ae[ie],z,V,F,J)}function A(C){C.target.removeEventListener("dispose",A);for(let z in l){let V=l[z],F=C.target.uuid;F in V&&(V[F].dispose(),delete V[F])}}this.render=function(C,z,V){if(u.enabled===!1||u.autoUpdate===!1&&u.needsUpdate===!1||C.length===0)return;this.type===um&&(_t("WebGLShadowMap: PCFSoftShadowMap has been deprecated. Using PCFShadowMap instead."),this.type=Cs);let F=r.getRenderTarget(),J=r.getActiveCubeFace(),ae=r.getActiveMipmapLevel(),ie=r.state;ie.setBlending(ar),ie.buffers.depth.getReversed()===!0?ie.buffers.color.setClear(0,0,0,0):ie.buffers.color.setClear(1,1,1,1),ie.buffers.depth.setTest(!0),ie.setScissorTest(!1);let Q=m!==this.type;Q&&z.traverse(function(re){re.material&&(Array.isArray(re.material)?re.material.forEach(ce=>ce.needsUpdate=!0):re.material.needsUpdate=!0)});for(let re=0,ce=C.length;re<ce;re++){let ue=C[re],ee=ue.shadow;if(ee===void 0){_t("WebGLShadowMap:",ue,"has no shadow.");continue}if(ee.autoUpdate===!1&&ee.needsUpdate===!1)continue;i.copy(ee.mapSize);let ve=ee.getFrameExtents();i.multiply(ve),s.copy(ee.mapSize),(i.x>d||i.y>d)&&(i.x>d&&(s.x=Math.floor(d/ve.x),i.x=s.x*ve.x,ee.mapSize.x=s.x),i.y>d&&(s.y=Math.floor(d/ve.y),i.y=s.y*ve.y,ee.mapSize.y=s.y));let _e=r.state.buffers.depth.getReversed();if(ee.camera._reversedDepth=_e,ee.map===null||Q===!0){if(ee.map!==null&&(ee.map.depthTexture!==null&&(ee.map.depthTexture.dispose(),ee.map.depthTexture=null),ee.map.dispose()),this.type===Da){if(ue.isPointLight){_t("WebGLShadowMap: VSM shadow maps are not supported for PointLights. Use PCF or BasicShadowMap instead.");continue}ee.map=new Gn(i.x,i.y,{format:za,type:Oi,minFilter:Bn,magFilter:Bn,generateMipmaps:!1}),ee.map.texture.name=ue.name+".shadowMap",ee.map.depthTexture=new sr(i.x,i.y,Fi),ee.map.depthTexture.name=ue.name+".shadowMapDepth",ee.map.depthTexture.format=as,ee.map.depthTexture.compareFunction=null,ee.map.depthTexture.minFilter=Ui,ee.map.depthTexture.magFilter=Ui}else ue.isPointLight?(ee.map=new Nh(i.x),ee.map.depthTexture=new Pc(i.x,Xi)):(ee.map=new Gn(i.x,i.y),ee.map.depthTexture=new sr(i.x,i.y,Xi)),ee.map.depthTexture.name=ue.name+".shadowMap",ee.map.depthTexture.format=as,this.type===Cs?(ee.map.depthTexture.compareFunction=_e?Rh:Ch,ee.map.depthTexture.minFilter=Bn,ee.map.depthTexture.magFilter=Bn):(ee.map.depthTexture.compareFunction=null,ee.map.depthTexture.minFilter=Ui,ee.map.depthTexture.magFilter=Ui);ee.camera.updateProjectionMatrix()}let ze=ee.map.isWebGLCubeRenderTarget?6:1;for(let Be=0;Be<ze;Be++){if(ee.map.isWebGLCubeRenderTarget)r.setRenderTarget(ee.map,Be),r.clear();else{Be===0&&(r.setRenderTarget(ee.map),r.clear());let pe=ee.getViewport(Be);a.set(s.x*pe.x,s.y*pe.y,s.x*pe.z,s.y*pe.w),ie.viewport(a)}if(ue.isPointLight){let pe=ee.camera,Ee=ee.matrix,Pe=ue.distance||pe.far;Pe!==pe.far&&(pe.far=Pe,pe.updateProjectionMatrix()),dl.setFromMatrixPosition(ue.matrixWorld),pe.position.copy(dl),Sp.copy(pe.position),Sp.add(Av[Be]),pe.up.copy(Cv[Be]),pe.lookAt(Sp),pe.updateMatrixWorld(),Ee.makeTranslation(-dl.x,-dl.y,-dl.z),S0.multiplyMatrices(pe.projectionMatrix,pe.matrixWorldInverse),ee._frustum.setFromProjectionMatrix(S0,pe.coordinateSystem,pe.reversedDepth)}else ee.updateMatrices(ue);n=ee.getFrustum(),w(z,V,ee.camera,ue,this.type)}ee.isPointLightShadow!==!0&&this.type===Da&&_(ee,V),ee.needsUpdate=!1}m=this.type,u.needsUpdate=!1,r.setRenderTarget(F,J,ae)}}function Pv(r,e){let t=new function(){let R=!1,O=new an,K=null,$=new an(0,0,0,0);return{setMask:function(Te){K===Te||R||(r.colorMask(Te,Te,Te,Te),K=Te)},setLocked:function(Te){R=Te},setClear:function(Te,we,ne,ye,be){be===!0&&(Te*=ye,we*=ye,ne*=ye),O.set(Te,we,ne,ye),$.equals(O)===!1&&(r.clearColor(Te,we,ne,ye),$.copy(O))},reset:function(){R=!1,K=null,$.set(-1,0,0,0)}}},n=new function(){let R=!1,O=!1,K=null,$=null,Te=null;return{setReversed:function(we){if(O!==we){let ne=e.get("EXT_clip_control");we?ne.clipControlEXT(ne.LOWER_LEFT_EXT,ne.ZERO_TO_ONE_EXT):ne.clipControlEXT(ne.LOWER_LEFT_EXT,ne.NEGATIVE_ONE_TO_ONE_EXT),O=we;let ye=Te;Te=null,this.setClear(ye)}},getReversed:function(){return O},setTest:function(we){we?Pe(r.DEPTH_TEST):Fe(r.DEPTH_TEST)},setMask:function(we){K===we||R||(r.depthMask(we),K=we)},setFunc:function(we){if(O&&(we=Zm[we]),$!==we){switch(we){case fd:r.depthFunc(r.NEVER);break;case md:r.depthFunc(r.ALWAYS);break;case gd:r.depthFunc(r.LESS);break;case mh:r.depthFunc(r.LEQUAL);break;case vd:r.depthFunc(r.EQUAL);break;case _d:r.depthFunc(r.GEQUAL);break;case xd:r.depthFunc(r.GREATER);break;case yd:r.depthFunc(r.NOTEQUAL);break;default:r.depthFunc(r.LEQUAL)}$=we}},setLocked:function(we){R=we},setClear:function(we){Te!==we&&(Te=we,O&&(we=1-we),r.clearDepth(we))},reset:function(){R=!1,K=null,$=null,Te=null,O=!1}}},i=new function(){let R=!1,O=null,K=null,$=null,Te=null,we=null,ne=null,ye=null,be=null;return{setTest:function(fe){R||(fe?Pe(r.STENCIL_TEST):Fe(r.STENCIL_TEST))},setMask:function(fe){O===fe||R||(r.stencilMask(fe),O=fe)},setFunc:function(fe,Se,Le){K===fe&&$===Se&&Te===Le||(r.stencilFunc(fe,Se,Le),K=fe,$=Se,Te=Le)},setOp:function(fe,Se,Le){we===fe&&ne===Se&&ye===Le||(r.stencilOp(fe,Se,Le),we=fe,ne=Se,ye=Le)},setLocked:function(fe){R=fe},setClear:function(fe){be!==fe&&(r.clearStencil(fe),be=fe)},reset:function(){R=!1,O=null,K=null,$=null,Te=null,we=null,ne=null,ye=null,be=null}}},s=new WeakMap,a=new WeakMap,o={},h={},l=new WeakMap,d=[],f=null,v=!1,g=null,M=null,x=null,u=null,m=null,_=null,S=null,w=new Ze(0,0,0),A=0,C=!1,z=null,V=null,F=null,J=null,ae=null,ie=r.getParameter(r.MAX_COMBINED_TEXTURE_IMAGE_UNITS),Q=!1,re=0,ce=r.getParameter(r.VERSION);ce.indexOf("WebGL")!==-1?(re=parseFloat(/^WebGL (\d)/.exec(ce)[1]),Q=re>=1):ce.indexOf("OpenGL ES")!==-1&&(re=parseFloat(/^OpenGL ES (\d)/.exec(ce)[1]),Q=re>=2);let ue=null,ee={},ve=r.getParameter(r.SCISSOR_BOX),_e=r.getParameter(r.VIEWPORT),ze=new an().fromArray(ve),Be=new an().fromArray(_e);function pe(R,O,K,$){let Te=new Uint8Array(4),we=r.createTexture();r.bindTexture(R,we),r.texParameteri(R,r.TEXTURE_MIN_FILTER,r.NEAREST),r.texParameteri(R,r.TEXTURE_MAG_FILTER,r.NEAREST);for(let ne=0;ne<K;ne++)R===r.TEXTURE_3D||R===r.TEXTURE_2D_ARRAY?r.texImage3D(O,0,r.RGBA,1,1,$,0,r.RGBA,r.UNSIGNED_BYTE,Te):r.texImage2D(O+ne,0,r.RGBA,1,1,0,r.RGBA,r.UNSIGNED_BYTE,Te);return we}let Ee={};function Pe(R){o[R]!==!0&&(r.enable(R),o[R]=!0)}function Fe(R){o[R]!==!1&&(r.disable(R),o[R]=!1)}Ee[r.TEXTURE_2D]=pe(r.TEXTURE_2D,r.TEXTURE_2D,1),Ee[r.TEXTURE_CUBE_MAP]=pe(r.TEXTURE_CUBE_MAP,r.TEXTURE_CUBE_MAP_POSITIVE_X,6),Ee[r.TEXTURE_2D_ARRAY]=pe(r.TEXTURE_2D_ARRAY,r.TEXTURE_2D_ARRAY,1,1),Ee[r.TEXTURE_3D]=pe(r.TEXTURE_3D,r.TEXTURE_3D,1,1),t.setClear(0,0,0,1),n.setClear(1),i.setClear(0),Pe(r.DEPTH_TEST),n.setFunc(mh),I(!1),te(ud),Pe(r.CULL_FACE),D(ar);let Ke={[Na]:r.FUNC_ADD,[pm]:r.FUNC_SUBTRACT,[fm]:r.FUNC_REVERSE_SUBTRACT};Ke[mm]=r.MIN,Ke[gm]=r.MAX;let We={[vm]:r.ZERO,[_m]:r.ONE,[xm]:r.SRC_COLOR,[Mm]:r.SRC_ALPHA,[Am]:r.SRC_ALPHA_SATURATE,[Tm]:r.DST_COLOR,[Sm]:r.DST_ALPHA,[ym]:r.ONE_MINUS_SRC_COLOR,[bm]:r.ONE_MINUS_SRC_ALPHA,[wm]:r.ONE_MINUS_DST_COLOR,[Em]:r.ONE_MINUS_DST_ALPHA,[Cm]:r.CONSTANT_COLOR,[Rm]:r.ONE_MINUS_CONSTANT_COLOR,[Pm]:r.CONSTANT_ALPHA,[Im]:r.ONE_MINUS_CONSTANT_ALPHA};function D(R,O,K,$,Te,we,ne,ye,be,fe){if(R!==ar){if(v===!1&&(Pe(r.BLEND),v=!0),R===dm)Te=Te||O,we=we||K,ne=ne||$,O===M&&Te===m||(r.blendEquationSeparate(Ke[O],Ke[Te]),M=O,m=Te),K===x&&$===u&&we===_&&ne===S||(r.blendFuncSeparate(We[K],We[$],We[we],We[ne]),x=K,u=$,_=we,S=ne),ye.equals(w)!==!1&&be===A||(r.blendColor(ye.r,ye.g,ye.b,be),w.copy(ye),A=be),g=R,C=!1;else if(R!==g||fe!==C){if(M===Na&&m===Na||(r.blendEquation(r.FUNC_ADD),M=Na,m=Na),fe)switch(R){case sl:r.blendFuncSeparate(r.ONE,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case Rs:r.blendFunc(r.ONE,r.ONE);break;case dd:r.blendFuncSeparate(r.ZERO,r.ONE_MINUS_SRC_COLOR,r.ZERO,r.ONE);break;case pd:r.blendFuncSeparate(r.DST_COLOR,r.ONE_MINUS_SRC_ALPHA,r.ZERO,r.ONE);break;default:bt("WebGLState: Invalid blending: ",R)}else switch(R){case sl:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case Rs:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE,r.ONE,r.ONE);break;case dd:bt("WebGLState: SubtractiveBlending requires material.premultipliedAlpha = true");break;case pd:bt("WebGLState: MultiplyBlending requires material.premultipliedAlpha = true");break;default:bt("WebGLState: Invalid blending: ",R)}x=null,u=null,_=null,S=null,w.set(0,0,0),A=0,g=R,C=fe}}else v===!0&&(Fe(r.BLEND),v=!1)}function I(R){z!==R&&(R?r.frontFace(r.CW):r.frontFace(r.CCW),z=R)}function te(R){R!==cm?(Pe(r.CULL_FACE),R!==V&&(R===ud?r.cullFace(r.BACK):R===hm?r.cullFace(r.FRONT):r.cullFace(r.FRONT_AND_BACK))):Fe(r.CULL_FACE),V=R}function X(R,O,K){R?(Pe(r.POLYGON_OFFSET_FILL),J===O&&ae===K||(J=O,ae=K,n.getReversed()&&(O=-O),r.polygonOffset(O,K))):Fe(r.POLYGON_OFFSET_FILL)}return{buffers:{color:t,depth:n,stencil:i},enable:Pe,disable:Fe,bindFramebuffer:function(R,O){return h[R]!==O&&(r.bindFramebuffer(R,O),h[R]=O,R===r.DRAW_FRAMEBUFFER&&(h[r.FRAMEBUFFER]=O),R===r.FRAMEBUFFER&&(h[r.DRAW_FRAMEBUFFER]=O),!0)},drawBuffers:function(R,O){let K=d,$=!1;if(R){K=l.get(O),K===void 0&&(K=[],l.set(O,K));let Te=R.textures;if(K.length!==Te.length||K[0]!==r.COLOR_ATTACHMENT0){for(let we=0,ne=Te.length;we<ne;we++)K[we]=r.COLOR_ATTACHMENT0+we;K.length=Te.length,$=!0}}else K[0]!==r.BACK&&(K[0]=r.BACK,$=!0);$&&r.drawBuffers(K)},useProgram:function(R){return f!==R&&(r.useProgram(R),f=R,!0)},setBlending:D,setMaterial:function(R,O){R.side===ci?Fe(r.CULL_FACE):Pe(r.CULL_FACE);let K=R.side===di;O&&(K=!K),I(K),R.blending===sl&&R.transparent===!1?D(ar):D(R.blending,R.blendEquation,R.blendSrc,R.blendDst,R.blendEquationAlpha,R.blendSrcAlpha,R.blendDstAlpha,R.blendColor,R.blendAlpha,R.premultipliedAlpha),n.setFunc(R.depthFunc),n.setTest(R.depthTest),n.setMask(R.depthWrite),t.setMask(R.colorWrite);let $=R.stencilWrite;i.setTest($),$&&(i.setMask(R.stencilWriteMask),i.setFunc(R.stencilFunc,R.stencilRef,R.stencilFuncMask),i.setOp(R.stencilFail,R.stencilZFail,R.stencilZPass)),X(R.polygonOffset,R.polygonOffsetFactor,R.polygonOffsetUnits),R.alphaToCoverage===!0?Pe(r.SAMPLE_ALPHA_TO_COVERAGE):Fe(r.SAMPLE_ALPHA_TO_COVERAGE)},setFlipSided:I,setCullFace:te,setLineWidth:function(R){R!==F&&(Q&&r.lineWidth(R),F=R)},setPolygonOffset:X,setScissorTest:function(R){R?Pe(r.SCISSOR_TEST):Fe(r.SCISSOR_TEST)},activeTexture:function(R){R===void 0&&(R=r.TEXTURE0+ie-1),ue!==R&&(r.activeTexture(R),ue=R)},bindTexture:function(R,O,K){K===void 0&&(K=ue===null?r.TEXTURE0+ie-1:ue);let $=ee[K];$===void 0&&($={type:void 0,texture:void 0},ee[K]=$),$.type===R&&$.texture===O||(ue!==K&&(r.activeTexture(K),ue=K),r.bindTexture(R,O||Ee[R]),$.type=R,$.texture=O)},unbindTexture:function(){let R=ee[ue];R!==void 0&&R.type!==void 0&&(r.bindTexture(R.type,null),R.type=void 0,R.texture=void 0)},compressedTexImage2D:function(){try{r.compressedTexImage2D(...arguments)}catch(R){bt("WebGLState:",R)}},compressedTexImage3D:function(){try{r.compressedTexImage3D(...arguments)}catch(R){bt("WebGLState:",R)}},texImage2D:function(){try{r.texImage2D(...arguments)}catch(R){bt("WebGLState:",R)}},texImage3D:function(){try{r.texImage3D(...arguments)}catch(R){bt("WebGLState:",R)}},updateUBOMapping:function(R,O){let K=a.get(O);K===void 0&&(K=new WeakMap,a.set(O,K));let $=K.get(R);$===void 0&&($=r.getUniformBlockIndex(O,R.name),K.set(R,$))},uniformBlockBinding:function(R,O){let K=a.get(O).get(R);s.get(O)!==K&&(r.uniformBlockBinding(O,K,R.__bindingPointIndex),s.set(O,K))},texStorage2D:function(){try{r.texStorage2D(...arguments)}catch(R){bt("WebGLState:",R)}},texStorage3D:function(){try{r.texStorage3D(...arguments)}catch(R){bt("WebGLState:",R)}},texSubImage2D:function(){try{r.texSubImage2D(...arguments)}catch(R){bt("WebGLState:",R)}},texSubImage3D:function(){try{r.texSubImage3D(...arguments)}catch(R){bt("WebGLState:",R)}},compressedTexSubImage2D:function(){try{r.compressedTexSubImage2D(...arguments)}catch(R){bt("WebGLState:",R)}},compressedTexSubImage3D:function(){try{r.compressedTexSubImage3D(...arguments)}catch(R){bt("WebGLState:",R)}},scissor:function(R){ze.equals(R)===!1&&(r.scissor(R.x,R.y,R.z,R.w),ze.copy(R))},viewport:function(R){Be.equals(R)===!1&&(r.viewport(R.x,R.y,R.z,R.w),Be.copy(R))},reset:function(){r.disable(r.BLEND),r.disable(r.CULL_FACE),r.disable(r.DEPTH_TEST),r.disable(r.POLYGON_OFFSET_FILL),r.disable(r.SCISSOR_TEST),r.disable(r.STENCIL_TEST),r.disable(r.SAMPLE_ALPHA_TO_COVERAGE),r.blendEquation(r.FUNC_ADD),r.blendFunc(r.ONE,r.ZERO),r.blendFuncSeparate(r.ONE,r.ZERO,r.ONE,r.ZERO),r.blendColor(0,0,0,0),r.colorMask(!0,!0,!0,!0),r.clearColor(0,0,0,0),r.depthMask(!0),r.depthFunc(r.LESS),n.setReversed(!1),r.clearDepth(1),r.stencilMask(4294967295),r.stencilFunc(r.ALWAYS,0,4294967295),r.stencilOp(r.KEEP,r.KEEP,r.KEEP),r.clearStencil(0),r.cullFace(r.BACK),r.frontFace(r.CCW),r.polygonOffset(0,0),r.activeTexture(r.TEXTURE0),r.bindFramebuffer(r.FRAMEBUFFER,null),r.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),r.bindFramebuffer(r.READ_FRAMEBUFFER,null),r.useProgram(null),r.lineWidth(1),r.scissor(0,0,r.canvas.width,r.canvas.height),r.viewport(0,0,r.canvas.width,r.canvas.height),o={},ue=null,ee={},h={},l=new WeakMap,d=[],f=null,v=!1,g=null,M=null,x=null,u=null,m=null,_=null,S=null,w=new Ze(0,0,0),A=0,C=!1,z=null,V=null,F=null,J=null,ae=null,ze.set(0,0,r.canvas.width,r.canvas.height),Be.set(0,0,r.canvas.width,r.canvas.height),t.reset(),n.reset(),i.reset()}}}function Iv(r,e,t,n,i,s,a){let o=e.has("WEBGL_multisampled_render_to_texture")?e.get("WEBGL_multisampled_render_to_texture"):null,h=typeof navigator<"u"&&/OculusBrowser/g.test(navigator.userAgent),l=new Ne,d=new WeakMap,f,v=new WeakMap,g=!1;try{g=typeof OffscreenCanvas<"u"&&new OffscreenCanvas(1,1).getContext("2d")!==null}catch{}function M(D,I){return g?new OffscreenCanvas(D,I):Ma("canvas")}function x(D,I,te){let X=1,R=We(D);if((R.width>te||R.height>te)&&(X=te/Math.max(R.width,R.height)),X<1){if(typeof HTMLImageElement<"u"&&D instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&D instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&D instanceof ImageBitmap||typeof VideoFrame<"u"&&D instanceof VideoFrame){let O=Math.floor(X*R.width),K=Math.floor(X*R.height);f===void 0&&(f=M(O,K));let $=I?M(O,K):f;return $.width=O,$.height=K,$.getContext("2d").drawImage(D,0,0,O,K),_t("WebGLRenderer: Texture has been resized from ("+R.width+"x"+R.height+") to ("+O+"x"+K+")."),$}return"data"in D&&_t("WebGLRenderer: Image in DataTexture is too big ("+R.width+"x"+R.height+")."),D}return D}function u(D){return D.generateMipmaps}function m(D){r.generateMipmap(D)}function _(D){return D.isWebGLCubeRenderTarget?r.TEXTURE_CUBE_MAP:D.isWebGL3DRenderTarget?r.TEXTURE_3D:D.isWebGLArrayRenderTarget||D.isCompressedArrayTexture?r.TEXTURE_2D_ARRAY:r.TEXTURE_2D}function S(D,I,te,X,R=!1){if(D!==null){if(r[D]!==void 0)return r[D];_t("WebGLRenderer: Attempt to use non-existing WebGL internal format '"+D+"'")}let O=I;if(I===r.RED&&(te===r.FLOAT&&(O=r.R32F),te===r.HALF_FLOAT&&(O=r.R16F),te===r.UNSIGNED_BYTE&&(O=r.R8)),I===r.RED_INTEGER&&(te===r.UNSIGNED_BYTE&&(O=r.R8UI),te===r.UNSIGNED_SHORT&&(O=r.R16UI),te===r.UNSIGNED_INT&&(O=r.R32UI),te===r.BYTE&&(O=r.R8I),te===r.SHORT&&(O=r.R16I),te===r.INT&&(O=r.R32I)),I===r.RG&&(te===r.FLOAT&&(O=r.RG32F),te===r.HALF_FLOAT&&(O=r.RG16F),te===r.UNSIGNED_BYTE&&(O=r.RG8)),I===r.RG_INTEGER&&(te===r.UNSIGNED_BYTE&&(O=r.RG8UI),te===r.UNSIGNED_SHORT&&(O=r.RG16UI),te===r.UNSIGNED_INT&&(O=r.RG32UI),te===r.BYTE&&(O=r.RG8I),te===r.SHORT&&(O=r.RG16I),te===r.INT&&(O=r.RG32I)),I===r.RGB_INTEGER&&(te===r.UNSIGNED_BYTE&&(O=r.RGB8UI),te===r.UNSIGNED_SHORT&&(O=r.RGB16UI),te===r.UNSIGNED_INT&&(O=r.RGB32UI),te===r.BYTE&&(O=r.RGB8I),te===r.SHORT&&(O=r.RGB16I),te===r.INT&&(O=r.RGB32I)),I===r.RGBA_INTEGER&&(te===r.UNSIGNED_BYTE&&(O=r.RGBA8UI),te===r.UNSIGNED_SHORT&&(O=r.RGBA16UI),te===r.UNSIGNED_INT&&(O=r.RGBA32UI),te===r.BYTE&&(O=r.RGBA8I),te===r.SHORT&&(O=r.RGBA16I),te===r.INT&&(O=r.RGBA32I)),I===r.RGB&&(te===r.UNSIGNED_INT_5_9_9_9_REV&&(O=r.RGB9_E5),te===r.UNSIGNED_INT_10F_11F_11F_REV&&(O=r.R11F_G11F_B10F)),I===r.RGBA){let K=R?Po:Xt.getTransfer(X);te===r.FLOAT&&(O=r.RGBA32F),te===r.HALF_FLOAT&&(O=r.RGBA16F),te===r.UNSIGNED_BYTE&&(O=K===tn?r.SRGB8_ALPHA8:r.RGBA8),te===r.UNSIGNED_SHORT_4_4_4_4&&(O=r.RGBA4),te===r.UNSIGNED_SHORT_5_5_5_1&&(O=r.RGB5_A1)}return O!==r.R16F&&O!==r.R32F&&O!==r.RG16F&&O!==r.RG32F&&O!==r.RGBA16F&&O!==r.RGBA32F||e.get("EXT_color_buffer_float"),O}function w(D,I){let te;return D?I===null||I===Xi||I===Ba?te=r.DEPTH24_STENCIL8:I===Fi?te=r.DEPTH32F_STENCIL8:I===Oa&&(te=r.DEPTH24_STENCIL8,_t("DepthTexture: 16 bit depth attachment is not supported with stencil. Using 24-bit attachment.")):I===null||I===Xi||I===Ba?te=r.DEPTH_COMPONENT24:I===Fi?te=r.DEPTH_COMPONENT32F:I===Oa&&(te=r.DEPTH_COMPONENT16),te}function A(D,I){return u(D)===!0||D.isFramebufferTexture&&D.minFilter!==Ui&&D.minFilter!==Bn?Math.log2(Math.max(I.width,I.height))+1:D.mipmaps!==void 0&&D.mipmaps.length>0?D.mipmaps.length:D.isCompressedTexture&&Array.isArray(D.image)?I.mipmaps.length:1}function C(D){let I=D.target;I.removeEventListener("dispose",C),(function(te){let X=n.get(te);if(X.__webglInit===void 0)return;let R=te.source,O=v.get(R);if(O){let K=O[X.__cacheKey];K.usedTimes--,K.usedTimes===0&&V(te),Object.keys(O).length===0&&v.delete(R)}n.remove(te)})(I),I.isVideoTexture&&d.delete(I)}function z(D){let I=D.target;I.removeEventListener("dispose",z),(function(te){let X=n.get(te);if(te.depthTexture&&(te.depthTexture.dispose(),n.remove(te.depthTexture)),te.isWebGLCubeRenderTarget)for(let O=0;O<6;O++){if(Array.isArray(X.__webglFramebuffer[O]))for(let K=0;K<X.__webglFramebuffer[O].length;K++)r.deleteFramebuffer(X.__webglFramebuffer[O][K]);else r.deleteFramebuffer(X.__webglFramebuffer[O]);X.__webglDepthbuffer&&r.deleteRenderbuffer(X.__webglDepthbuffer[O])}else{if(Array.isArray(X.__webglFramebuffer))for(let O=0;O<X.__webglFramebuffer.length;O++)r.deleteFramebuffer(X.__webglFramebuffer[O]);else r.deleteFramebuffer(X.__webglFramebuffer);if(X.__webglDepthbuffer&&r.deleteRenderbuffer(X.__webglDepthbuffer),X.__webglMultisampledFramebuffer&&r.deleteFramebuffer(X.__webglMultisampledFramebuffer),X.__webglColorRenderbuffer)for(let O=0;O<X.__webglColorRenderbuffer.length;O++)X.__webglColorRenderbuffer[O]&&r.deleteRenderbuffer(X.__webglColorRenderbuffer[O]);X.__webglDepthRenderbuffer&&r.deleteRenderbuffer(X.__webglDepthRenderbuffer)}let R=te.textures;for(let O=0,K=R.length;O<K;O++){let $=n.get(R[O]);$.__webglTexture&&(r.deleteTexture($.__webglTexture),a.memory.textures--),n.remove(R[O])}n.remove(te)})(I)}function V(D){let I=n.get(D);r.deleteTexture(I.__webglTexture);let te=D.source;delete v.get(te)[I.__cacheKey],a.memory.textures--}let F=0;function J(D,I){let te=n.get(D);if(D.isVideoTexture&&(function(X){let R=a.render.frame;d.get(X)!==R&&(d.set(X,R),X.update())})(D),D.isRenderTargetTexture===!1&&D.isExternalTexture!==!0&&D.version>0&&te.__version!==D.version){let X=D.image;if(X===null)_t("WebGLRenderer: Texture marked for update but no image data found.");else{if(X.complete!==!1)return void ee(te,D,I);_t("WebGLRenderer: Texture marked for update but image is incomplete")}}else D.isExternalTexture&&(te.__webglTexture=D.sourceTexture?D.sourceTexture:null);t.bindTexture(r.TEXTURE_2D,te.__webglTexture,r.TEXTURE0+I)}let ae={[xa]:r.REPEAT,[Jr]:r.CLAMP_TO_EDGE,[bc]:r.MIRRORED_REPEAT},ie={[Ui]:r.NEAREST,[Nm]:r.NEAREST_MIPMAP_NEAREST,[ll]:r.NEAREST_MIPMAP_LINEAR,[Bn]:r.LINEAR,[_h]:r.LINEAR_MIPMAP_NEAREST,[Is]:r.LINEAR_MIPMAP_LINEAR},Q={[km]:r.NEVER,[jm]:r.ALWAYS,[Hm]:r.LESS,[Ch]:r.LEQUAL,[Gm]:r.EQUAL,[Rh]:r.GEQUAL,[Vm]:r.GREATER,[Wm]:r.NOTEQUAL};function re(D,I){if(I.type!==Fi||e.has("OES_texture_float_linear")!==!1||I.magFilter!==Bn&&I.magFilter!==_h&&I.magFilter!==ll&&I.magFilter!==Is&&I.minFilter!==Bn&&I.minFilter!==_h&&I.minFilter!==ll&&I.minFilter!==Is||_t("WebGLRenderer: Unable to use linear filtering with floating point textures. OES_texture_float_linear not supported on this device."),r.texParameteri(D,r.TEXTURE_WRAP_S,ae[I.wrapS]),r.texParameteri(D,r.TEXTURE_WRAP_T,ae[I.wrapT]),D!==r.TEXTURE_3D&&D!==r.TEXTURE_2D_ARRAY||r.texParameteri(D,r.TEXTURE_WRAP_R,ae[I.wrapR]),r.texParameteri(D,r.TEXTURE_MAG_FILTER,ie[I.magFilter]),r.texParameteri(D,r.TEXTURE_MIN_FILTER,ie[I.minFilter]),I.compareFunction&&(r.texParameteri(D,r.TEXTURE_COMPARE_MODE,r.COMPARE_REF_TO_TEXTURE),r.texParameteri(D,r.TEXTURE_COMPARE_FUNC,Q[I.compareFunction])),e.has("EXT_texture_filter_anisotropic")===!0){if(I.magFilter===Ui||I.minFilter!==ll&&I.minFilter!==Is||I.type===Fi&&e.has("OES_texture_float_linear")===!1)return;if(I.anisotropy>1||n.get(I).__currentAnisotropy){let te=e.get("EXT_texture_filter_anisotropic");r.texParameterf(D,te.TEXTURE_MAX_ANISOTROPY_EXT,Math.min(I.anisotropy,i.getMaxAnisotropy())),n.get(I).__currentAnisotropy=I.anisotropy}}}function ce(D,I){let te=!1;D.__webglInit===void 0&&(D.__webglInit=!0,I.addEventListener("dispose",C));let X=I.source,R=v.get(X);R===void 0&&(R={},v.set(X,R));let O=(function(K){let $=[];return $.push(K.wrapS),$.push(K.wrapT),$.push(K.wrapR||0),$.push(K.magFilter),$.push(K.minFilter),$.push(K.anisotropy),$.push(K.internalFormat),$.push(K.format),$.push(K.type),$.push(K.generateMipmaps),$.push(K.premultiplyAlpha),$.push(K.flipY),$.push(K.unpackAlignment),$.push(K.colorSpace),$.join()})(I);if(O!==D.__cacheKey){R[O]===void 0&&(R[O]={texture:r.createTexture(),usedTimes:0},a.memory.textures++,te=!0),R[O].usedTimes++;let K=R[D.__cacheKey];K!==void 0&&(R[D.__cacheKey].usedTimes--,K.usedTimes===0&&V(I)),D.__cacheKey=O,D.__webglTexture=R[O].texture}return te}function ue(D,I,te){return Math.floor(Math.floor(D/te)/I)}function ee(D,I,te){let X=r.TEXTURE_2D;(I.isDataArrayTexture||I.isCompressedArrayTexture)&&(X=r.TEXTURE_2D_ARRAY),I.isData3DTexture&&(X=r.TEXTURE_3D);let R=ce(D,I),O=I.source;t.bindTexture(X,D.__webglTexture,r.TEXTURE0+te);let K=n.get(O);if(O.version!==K.__version||R===!0){t.activeTexture(r.TEXTURE0+te);let $=Xt.getPrimaries(Xt.workingColorSpace),Te=I.colorSpace===Ds?null:Xt.getPrimaries(I.colorSpace),we=I.colorSpace===Ds||$===Te?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,I.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,I.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,I.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,we);let ne=x(I.image,!1,i.maxTextureSize);ne=Ke(I,ne);let ye=s.convert(I.format,I.colorSpace),be=s.convert(I.type),fe,Se=S(I.internalFormat,ye,be,I.colorSpace,I.isVideoTexture);re(X,I);let Le=I.mipmaps,Ve=I.isVideoTexture!==!0,et=K.__version===void 0||R===!0,tt=O.dataReady,ht=A(I,ne);if(I.isDepthTexture)Se=w(I.format===Ls,I.type),et&&(Ve?t.texStorage2D(r.TEXTURE_2D,1,Se,ne.width,ne.height):t.texImage2D(r.TEXTURE_2D,0,Se,ne.width,ne.height,0,ye,be,null));else if(I.isDataTexture)if(Le.length>0){Ve&&et&&t.texStorage2D(r.TEXTURE_2D,ht,Se,Le[0].width,Le[0].height);for(let je=0,L=Le.length;je<L;je++)fe=Le[je],Ve?tt&&t.texSubImage2D(r.TEXTURE_2D,je,0,0,fe.width,fe.height,ye,be,fe.data):t.texImage2D(r.TEXTURE_2D,je,Se,fe.width,fe.height,0,ye,be,fe.data);I.generateMipmaps=!1}else Ve?(et&&t.texStorage2D(r.TEXTURE_2D,ht,Se,ne.width,ne.height),tt&&(function(je,L,me,j){let G=je.updateRanges;if(G.length===0)t.texSubImage2D(r.TEXTURE_2D,0,0,0,L.width,L.height,me,j,L.data);else{G.sort((Ue,De)=>Ue.start-De.start);let q=0;for(let Ue=1;Ue<G.length;Ue++){let De=G[q],Me=G[Ue],ge=De.start+De.count,W=ue(Me.start,L.width,4),ut=ue(De.start,L.width,4);Me.start<=ge+1&&W===ut&&ue(Me.start+Me.count-1,L.width,4)===W?De.count=Math.max(De.count,Me.start+Me.count-De.start):(++q,G[q]=Me)}G.length=q+1;let Y=r.getParameter(r.UNPACK_ROW_LENGTH),oe=r.getParameter(r.UNPACK_SKIP_PIXELS),Z=r.getParameter(r.UNPACK_SKIP_ROWS);r.pixelStorei(r.UNPACK_ROW_LENGTH,L.width);for(let Ue=0,De=G.length;Ue<De;Ue++){let Me=G[Ue],ge=Math.floor(Me.start/4),W=Math.ceil(Me.count/4),ut=ge%L.width,Nt=Math.floor(ge/L.width),It=W;r.pixelStorei(r.UNPACK_SKIP_PIXELS,ut),r.pixelStorei(r.UNPACK_SKIP_ROWS,Nt),t.texSubImage2D(r.TEXTURE_2D,0,ut,Nt,It,1,me,j,L.data)}je.clearUpdateRanges(),r.pixelStorei(r.UNPACK_ROW_LENGTH,Y),r.pixelStorei(r.UNPACK_SKIP_PIXELS,oe),r.pixelStorei(r.UNPACK_SKIP_ROWS,Z)}})(I,ne,ye,be)):t.texImage2D(r.TEXTURE_2D,0,Se,ne.width,ne.height,0,ye,be,ne.data);else if(I.isCompressedTexture)if(I.isCompressedArrayTexture){Ve&&et&&t.texStorage3D(r.TEXTURE_2D_ARRAY,ht,Se,Le[0].width,Le[0].height,ne.depth);for(let je=0,L=Le.length;je<L;je++)if(fe=Le[je],I.format!==qi)if(ye!==null)if(Ve){if(tt)if(I.layerUpdates.size>0){let me=vp(fe.width,fe.height,I.format,I.type);for(let j of I.layerUpdates){let G=fe.data.subarray(j*me/fe.data.BYTES_PER_ELEMENT,(j+1)*me/fe.data.BYTES_PER_ELEMENT);t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,je,0,0,j,fe.width,fe.height,1,ye,G)}I.clearLayerUpdates()}else t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,je,0,0,0,fe.width,fe.height,ne.depth,ye,fe.data)}else t.compressedTexImage3D(r.TEXTURE_2D_ARRAY,je,Se,fe.width,fe.height,ne.depth,0,fe.data,0,0);else _t("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()");else Ve?tt&&t.texSubImage3D(r.TEXTURE_2D_ARRAY,je,0,0,0,fe.width,fe.height,ne.depth,ye,be,fe.data):t.texImage3D(r.TEXTURE_2D_ARRAY,je,Se,fe.width,fe.height,ne.depth,0,ye,be,fe.data)}else{Ve&&et&&t.texStorage2D(r.TEXTURE_2D,ht,Se,Le[0].width,Le[0].height);for(let je=0,L=Le.length;je<L;je++)fe=Le[je],I.format!==qi?ye!==null?Ve?tt&&t.compressedTexSubImage2D(r.TEXTURE_2D,je,0,0,fe.width,fe.height,ye,fe.data):t.compressedTexImage2D(r.TEXTURE_2D,je,Se,fe.width,fe.height,0,fe.data):_t("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()"):Ve?tt&&t.texSubImage2D(r.TEXTURE_2D,je,0,0,fe.width,fe.height,ye,be,fe.data):t.texImage2D(r.TEXTURE_2D,je,Se,fe.width,fe.height,0,ye,be,fe.data)}else if(I.isDataArrayTexture)if(Ve){if(et&&t.texStorage3D(r.TEXTURE_2D_ARRAY,ht,Se,ne.width,ne.height,ne.depth),tt)if(I.layerUpdates.size>0){let je=vp(ne.width,ne.height,I.format,I.type);for(let L of I.layerUpdates){let me=ne.data.subarray(L*je/ne.data.BYTES_PER_ELEMENT,(L+1)*je/ne.data.BYTES_PER_ELEMENT);t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,L,ne.width,ne.height,1,ye,be,me)}I.clearLayerUpdates()}else t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,0,ne.width,ne.height,ne.depth,ye,be,ne.data)}else t.texImage3D(r.TEXTURE_2D_ARRAY,0,Se,ne.width,ne.height,ne.depth,0,ye,be,ne.data);else if(I.isData3DTexture)Ve?(et&&t.texStorage3D(r.TEXTURE_3D,ht,Se,ne.width,ne.height,ne.depth),tt&&t.texSubImage3D(r.TEXTURE_3D,0,0,0,0,ne.width,ne.height,ne.depth,ye,be,ne.data)):t.texImage3D(r.TEXTURE_3D,0,Se,ne.width,ne.height,ne.depth,0,ye,be,ne.data);else if(I.isFramebufferTexture){if(et)if(Ve)t.texStorage2D(r.TEXTURE_2D,ht,Se,ne.width,ne.height);else{let je=ne.width,L=ne.height;for(let me=0;me<ht;me++)t.texImage2D(r.TEXTURE_2D,me,Se,je,L,0,ye,be,null),je>>=1,L>>=1}}else if(Le.length>0){if(Ve&&et){let je=We(Le[0]);t.texStorage2D(r.TEXTURE_2D,ht,Se,je.width,je.height)}for(let je=0,L=Le.length;je<L;je++)fe=Le[je],Ve?tt&&t.texSubImage2D(r.TEXTURE_2D,je,0,0,ye,be,fe):t.texImage2D(r.TEXTURE_2D,je,Se,ye,be,fe);I.generateMipmaps=!1}else if(Ve){if(et){let je=We(ne);t.texStorage2D(r.TEXTURE_2D,ht,Se,je.width,je.height)}tt&&t.texSubImage2D(r.TEXTURE_2D,0,0,0,ye,be,ne)}else t.texImage2D(r.TEXTURE_2D,0,Se,ye,be,ne);u(I)&&m(X),K.__version=O.version,I.onUpdate&&I.onUpdate(I)}D.__version=I.version}function ve(D,I,te,X,R,O){let K=s.convert(te.format,te.colorSpace),$=s.convert(te.type),Te=S(te.internalFormat,K,$,te.colorSpace),we=n.get(I),ne=n.get(te);if(ne.__renderTarget=I,!we.__hasExternalTextures){let ye=Math.max(1,I.width>>O),be=Math.max(1,I.height>>O);R===r.TEXTURE_3D||R===r.TEXTURE_2D_ARRAY?t.texImage3D(R,O,Te,ye,be,I.depth,0,K,$,null):t.texImage2D(R,O,Te,ye,be,0,K,$,null)}t.bindFramebuffer(r.FRAMEBUFFER,D),Fe(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,X,R,ne.__webglTexture,0,Pe(I)):(R===r.TEXTURE_2D||R>=r.TEXTURE_CUBE_MAP_POSITIVE_X&&R<=r.TEXTURE_CUBE_MAP_NEGATIVE_Z)&&r.framebufferTexture2D(r.FRAMEBUFFER,X,R,ne.__webglTexture,O),t.bindFramebuffer(r.FRAMEBUFFER,null)}function _e(D,I,te){if(r.bindRenderbuffer(r.RENDERBUFFER,D),I.depthBuffer){let X=I.depthTexture,R=X&&X.isDepthTexture?X.type:null,O=w(I.stencilBuffer,R),K=I.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;Fe(I)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Pe(I),O,I.width,I.height):te?r.renderbufferStorageMultisample(r.RENDERBUFFER,Pe(I),O,I.width,I.height):r.renderbufferStorage(r.RENDERBUFFER,O,I.width,I.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,K,r.RENDERBUFFER,D)}else{let X=I.textures;for(let R=0;R<X.length;R++){let O=X[R],K=s.convert(O.format,O.colorSpace),$=s.convert(O.type),Te=S(O.internalFormat,K,$,O.colorSpace);Fe(I)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Pe(I),Te,I.width,I.height):te?r.renderbufferStorageMultisample(r.RENDERBUFFER,Pe(I),Te,I.width,I.height):r.renderbufferStorage(r.RENDERBUFFER,Te,I.width,I.height)}}r.bindRenderbuffer(r.RENDERBUFFER,null)}function ze(D,I,te){let X=I.isWebGLCubeRenderTarget===!0;if(t.bindFramebuffer(r.FRAMEBUFFER,D),!I.depthTexture||!I.depthTexture.isDepthTexture)throw new Error("renderTarget.depthTexture must be an instance of THREE.DepthTexture");let R=n.get(I.depthTexture);if(R.__renderTarget=I,R.__webglTexture&&I.depthTexture.image.width===I.width&&I.depthTexture.image.height===I.height||(I.depthTexture.image.width=I.width,I.depthTexture.image.height=I.height,I.depthTexture.needsUpdate=!0),X){if(R.__webglInit===void 0&&(R.__webglInit=!0,I.depthTexture.addEventListener("dispose",C)),R.__webglTexture===void 0){R.__webglTexture=r.createTexture(),t.bindTexture(r.TEXTURE_CUBE_MAP,R.__webglTexture),re(r.TEXTURE_CUBE_MAP,I.depthTexture);let we=s.convert(I.depthTexture.format),ne=s.convert(I.depthTexture.type),ye;I.depthTexture.format===as?ye=r.DEPTH_COMPONENT24:I.depthTexture.format===Ls&&(ye=r.DEPTH24_STENCIL8);for(let be=0;be<6;be++)r.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+be,0,ye,I.width,I.height,0,we,ne,null)}}else J(I.depthTexture,0);let O=R.__webglTexture,K=Pe(I),$=X?r.TEXTURE_CUBE_MAP_POSITIVE_X+te:r.TEXTURE_2D,Te=I.depthTexture.format===Ls?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;if(I.depthTexture.format===as)Fe(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,Te,$,O,0,K):r.framebufferTexture2D(r.FRAMEBUFFER,Te,$,O,0);else{if(I.depthTexture.format!==Ls)throw new Error("Unknown depthTexture format");Fe(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,Te,$,O,0,K):r.framebufferTexture2D(r.FRAMEBUFFER,Te,$,O,0)}}function Be(D){let I=n.get(D),te=D.isWebGLCubeRenderTarget===!0;if(I.__boundDepthTexture!==D.depthTexture){let X=D.depthTexture;if(I.__depthDisposeCallback&&I.__depthDisposeCallback(),X){let R=()=>{delete I.__boundDepthTexture,delete I.__depthDisposeCallback,X.removeEventListener("dispose",R)};X.addEventListener("dispose",R),I.__depthDisposeCallback=R}I.__boundDepthTexture=X}if(D.depthTexture&&!I.__autoAllocateDepthBuffer)if(te)for(let X=0;X<6;X++)ze(I.__webglFramebuffer[X],D,X);else{let X=D.texture.mipmaps;X&&X.length>0?ze(I.__webglFramebuffer[0],D,0):ze(I.__webglFramebuffer,D,0)}else if(te){I.__webglDepthbuffer=[];for(let X=0;X<6;X++)if(t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer[X]),I.__webglDepthbuffer[X]===void 0)I.__webglDepthbuffer[X]=r.createRenderbuffer(),_e(I.__webglDepthbuffer[X],D,!1);else{let R=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,O=I.__webglDepthbuffer[X];r.bindRenderbuffer(r.RENDERBUFFER,O),r.framebufferRenderbuffer(r.FRAMEBUFFER,R,r.RENDERBUFFER,O)}}else{let X=D.texture.mipmaps;if(X&&X.length>0?t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer[0]):t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer),I.__webglDepthbuffer===void 0)I.__webglDepthbuffer=r.createRenderbuffer(),_e(I.__webglDepthbuffer,D,!1);else{let R=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,O=I.__webglDepthbuffer;r.bindRenderbuffer(r.RENDERBUFFER,O),r.framebufferRenderbuffer(r.FRAMEBUFFER,R,r.RENDERBUFFER,O)}}t.bindFramebuffer(r.FRAMEBUFFER,null)}let pe=[],Ee=[];function Pe(D){return Math.min(i.maxSamples,D.samples)}function Fe(D){let I=n.get(D);return D.samples>0&&e.has("WEBGL_multisampled_render_to_texture")===!0&&I.__useRenderToTexture!==!1}function Ke(D,I){let te=D.colorSpace,X=D.format,R=D.type;return D.isCompressedTexture===!0||D.isVideoTexture===!0||te!==Ms&&te!==Ds&&(Xt.getTransfer(te)===tn?X===qi&&R===Ei||_t("WebGLTextures: sRGB encoded textures have to use RGBAFormat and UnsignedByteType."):bt("WebGLTextures: Unsupported texture color space:",te)),I}function We(D){return typeof HTMLImageElement<"u"&&D instanceof HTMLImageElement?(l.width=D.naturalWidth||D.width,l.height=D.naturalHeight||D.height):typeof VideoFrame<"u"&&D instanceof VideoFrame?(l.width=D.displayWidth,l.height=D.displayHeight):(l.width=D.width,l.height=D.height),l}this.allocateTextureUnit=function(){let D=F;return D>=i.maxTextures&&_t("WebGLTextures: Trying to use "+D+" texture units while this GPU supports only "+i.maxTextures),F+=1,D},this.resetTextureUnits=function(){F=0},this.setTexture2D=J,this.setTexture2DArray=function(D,I){let te=n.get(D);D.isRenderTargetTexture===!1&&D.version>0&&te.__version!==D.version?ee(te,D,I):(D.isExternalTexture&&(te.__webglTexture=D.sourceTexture?D.sourceTexture:null),t.bindTexture(r.TEXTURE_2D_ARRAY,te.__webglTexture,r.TEXTURE0+I))},this.setTexture3D=function(D,I){let te=n.get(D);D.isRenderTargetTexture===!1&&D.version>0&&te.__version!==D.version?ee(te,D,I):t.bindTexture(r.TEXTURE_3D,te.__webglTexture,r.TEXTURE0+I)},this.setTextureCube=function(D,I){let te=n.get(D);D.isCubeDepthTexture!==!0&&D.version>0&&te.__version!==D.version?(function(X,R,O){if(R.image.length!==6)return;let K=ce(X,R),$=R.source;t.bindTexture(r.TEXTURE_CUBE_MAP,X.__webglTexture,r.TEXTURE0+O);let Te=n.get($);if($.version!==Te.__version||K===!0){t.activeTexture(r.TEXTURE0+O);let we=Xt.getPrimaries(Xt.workingColorSpace),ne=R.colorSpace===Ds?null:Xt.getPrimaries(R.colorSpace),ye=R.colorSpace===Ds||we===ne?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,R.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,R.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,R.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,ye);let be=R.isCompressedTexture||R.image[0].isCompressedTexture,fe=R.image[0]&&R.image[0].isDataTexture,Se=[];for(let G=0;G<6;G++)Se[G]=be||fe?fe?R.image[G].image:R.image[G]:x(R.image[G],!0,i.maxCubemapSize),Se[G]=Ke(R,Se[G]);let Le=Se[0],Ve=s.convert(R.format,R.colorSpace),et=s.convert(R.type),tt=S(R.internalFormat,Ve,et,R.colorSpace),ht=R.isVideoTexture!==!0,je=Te.__version===void 0||K===!0,L=$.dataReady,me,j=A(R,Le);if(re(r.TEXTURE_CUBE_MAP,R),be){ht&&je&&t.texStorage2D(r.TEXTURE_CUBE_MAP,j,tt,Le.width,Le.height);for(let G=0;G<6;G++){me=Se[G].mipmaps;for(let q=0;q<me.length;q++){let Y=me[q];R.format!==qi?Ve!==null?ht?L&&t.compressedTexSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,q,0,0,Y.width,Y.height,Ve,Y.data):t.compressedTexImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,q,tt,Y.width,Y.height,0,Y.data):_t("WebGLRenderer: Attempt to load unsupported compressed texture format in .setTextureCube()"):ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,q,0,0,Y.width,Y.height,Ve,et,Y.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,q,tt,Y.width,Y.height,0,Ve,et,Y.data)}}}else{if(me=R.mipmaps,ht&&je){me.length>0&&j++;let G=We(Se[0]);t.texStorage2D(r.TEXTURE_CUBE_MAP,j,tt,G.width,G.height)}for(let G=0;G<6;G++)if(fe){ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,0,0,0,Se[G].width,Se[G].height,Ve,et,Se[G].data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,0,tt,Se[G].width,Se[G].height,0,Ve,et,Se[G].data);for(let q=0;q<me.length;q++){let Y=me[q].image[G].image;ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,q+1,0,0,Y.width,Y.height,Ve,et,Y.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,q+1,tt,Y.width,Y.height,0,Ve,et,Y.data)}}else{ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,0,0,0,Ve,et,Se[G]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,0,tt,Ve,et,Se[G]);for(let q=0;q<me.length;q++){let Y=me[q];ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,q+1,0,0,Ve,et,Y.image[G]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+G,q+1,tt,Ve,et,Y.image[G])}}}u(R)&&m(r.TEXTURE_CUBE_MAP),Te.__version=$.version,R.onUpdate&&R.onUpdate(R)}X.__version=R.version})(te,D,I):t.bindTexture(r.TEXTURE_CUBE_MAP,te.__webglTexture,r.TEXTURE0+I)},this.rebindTextures=function(D,I,te){let X=n.get(D);I!==void 0&&ve(X.__webglFramebuffer,D,D.texture,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,0),te!==void 0&&Be(D)},this.setupRenderTarget=function(D){let I=D.texture,te=n.get(D),X=n.get(I);D.addEventListener("dispose",z);let R=D.textures,O=D.isWebGLCubeRenderTarget===!0,K=R.length>1;if(K||(X.__webglTexture===void 0&&(X.__webglTexture=r.createTexture()),X.__version=I.version,a.memory.textures++),O){te.__webglFramebuffer=[];for(let $=0;$<6;$++)if(I.mipmaps&&I.mipmaps.length>0){te.__webglFramebuffer[$]=[];for(let Te=0;Te<I.mipmaps.length;Te++)te.__webglFramebuffer[$][Te]=r.createFramebuffer()}else te.__webglFramebuffer[$]=r.createFramebuffer()}else{if(I.mipmaps&&I.mipmaps.length>0){te.__webglFramebuffer=[];for(let $=0;$<I.mipmaps.length;$++)te.__webglFramebuffer[$]=r.createFramebuffer()}else te.__webglFramebuffer=r.createFramebuffer();if(K)for(let $=0,Te=R.length;$<Te;$++){let we=n.get(R[$]);we.__webglTexture===void 0&&(we.__webglTexture=r.createTexture(),a.memory.textures++)}if(D.samples>0&&Fe(D)===!1){te.__webglMultisampledFramebuffer=r.createFramebuffer(),te.__webglColorRenderbuffer=[],t.bindFramebuffer(r.FRAMEBUFFER,te.__webglMultisampledFramebuffer);for(let $=0;$<R.length;$++){let Te=R[$];te.__webglColorRenderbuffer[$]=r.createRenderbuffer(),r.bindRenderbuffer(r.RENDERBUFFER,te.__webglColorRenderbuffer[$]);let we=s.convert(Te.format,Te.colorSpace),ne=s.convert(Te.type),ye=S(Te.internalFormat,we,ne,Te.colorSpace,D.isXRRenderTarget===!0),be=Pe(D);r.renderbufferStorageMultisample(r.RENDERBUFFER,be,ye,D.width,D.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+$,r.RENDERBUFFER,te.__webglColorRenderbuffer[$])}r.bindRenderbuffer(r.RENDERBUFFER,null),D.depthBuffer&&(te.__webglDepthRenderbuffer=r.createRenderbuffer(),_e(te.__webglDepthRenderbuffer,D,!0)),t.bindFramebuffer(r.FRAMEBUFFER,null)}}if(O){t.bindTexture(r.TEXTURE_CUBE_MAP,X.__webglTexture),re(r.TEXTURE_CUBE_MAP,I);for(let $=0;$<6;$++)if(I.mipmaps&&I.mipmaps.length>0)for(let Te=0;Te<I.mipmaps.length;Te++)ve(te.__webglFramebuffer[$][Te],D,I,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Te);else ve(te.__webglFramebuffer[$],D,I,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+$,0);u(I)&&m(r.TEXTURE_CUBE_MAP),t.unbindTexture()}else if(K){for(let $=0,Te=R.length;$<Te;$++){let we=R[$],ne=n.get(we),ye=r.TEXTURE_2D;(D.isWebGL3DRenderTarget||D.isWebGLArrayRenderTarget)&&(ye=D.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(ye,ne.__webglTexture),re(ye,we),ve(te.__webglFramebuffer,D,we,r.COLOR_ATTACHMENT0+$,ye,0),u(we)&&m(ye)}t.unbindTexture()}else{let $=r.TEXTURE_2D;if((D.isWebGL3DRenderTarget||D.isWebGLArrayRenderTarget)&&($=D.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture($,X.__webglTexture),re($,I),I.mipmaps&&I.mipmaps.length>0)for(let Te=0;Te<I.mipmaps.length;Te++)ve(te.__webglFramebuffer[Te],D,I,r.COLOR_ATTACHMENT0,$,Te);else ve(te.__webglFramebuffer,D,I,r.COLOR_ATTACHMENT0,$,0);u(I)&&m($),t.unbindTexture()}D.depthBuffer&&Be(D)},this.updateRenderTargetMipmap=function(D){let I=D.textures;for(let te=0,X=I.length;te<X;te++){let R=I[te];if(u(R)){let O=_(D),K=n.get(R).__webglTexture;t.bindTexture(O,K),m(O),t.unbindTexture()}}},this.updateMultisampleRenderTarget=function(D){if(D.samples>0){if(Fe(D)===!1){let I=D.textures,te=D.width,X=D.height,R=r.COLOR_BUFFER_BIT,O=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,K=n.get(D),$=I.length>1;if($)for(let we=0;we<I.length;we++)t.bindFramebuffer(r.FRAMEBUFFER,K.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+we,r.RENDERBUFFER,null),t.bindFramebuffer(r.FRAMEBUFFER,K.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+we,r.TEXTURE_2D,null,0);t.bindFramebuffer(r.READ_FRAMEBUFFER,K.__webglMultisampledFramebuffer);let Te=D.texture.mipmaps;Te&&Te.length>0?t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglFramebuffer[0]):t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglFramebuffer);for(let we=0;we<I.length;we++){if(D.resolveDepthBuffer&&(D.depthBuffer&&(R|=r.DEPTH_BUFFER_BIT),D.stencilBuffer&&D.resolveStencilBuffer&&(R|=r.STENCIL_BUFFER_BIT)),$){r.framebufferRenderbuffer(r.READ_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.RENDERBUFFER,K.__webglColorRenderbuffer[we]);let ne=n.get(I[we]).__webglTexture;r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,ne,0)}r.blitFramebuffer(0,0,te,X,0,0,te,X,R,r.NEAREST),h===!0&&(pe.length=0,Ee.length=0,pe.push(r.COLOR_ATTACHMENT0+we),D.depthBuffer&&D.resolveDepthBuffer===!1&&(pe.push(O),Ee.push(O),r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,Ee)),r.invalidateFramebuffer(r.READ_FRAMEBUFFER,pe))}if(t.bindFramebuffer(r.READ_FRAMEBUFFER,null),t.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),$)for(let we=0;we<I.length;we++){t.bindFramebuffer(r.FRAMEBUFFER,K.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+we,r.RENDERBUFFER,K.__webglColorRenderbuffer[we]);let ne=n.get(I[we]).__webglTexture;t.bindFramebuffer(r.FRAMEBUFFER,K.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+we,r.TEXTURE_2D,ne,0)}t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglMultisampledFramebuffer)}else if(D.depthBuffer&&D.resolveDepthBuffer===!1&&h){let I=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,[I])}}},this.setupDepthRenderbuffer=Be,this.setupFrameBufferTexture=ve,this.useMultisampledRTT=Fe,this.isReversedDepthBuffer=function(){return t.buffers.depth.getReversed()}}function Lv(r,e){return{convert:function(t,n=Ds){let i,s=Xt.getTransfer(n);if(t===Ei)return r.UNSIGNED_BYTE;if(t===yh)return r.UNSIGNED_SHORT_4_4_4_4;if(t===Mh)return r.UNSIGNED_SHORT_5_5_5_1;if(t===Pd)return r.UNSIGNED_INT_5_9_9_9_REV;if(t===Id)return r.UNSIGNED_INT_10F_11F_11F_REV;if(t===Cd)return r.BYTE;if(t===Rd)return r.SHORT;if(t===Oa)return r.UNSIGNED_SHORT;if(t===xh)return r.INT;if(t===Xi)return r.UNSIGNED_INT;if(t===Fi)return r.FLOAT;if(t===Oi)return r.HALF_FLOAT;if(t===Fm)return r.ALPHA;if(t===Om)return r.RGB;if(t===qi)return r.RGBA;if(t===as)return r.DEPTH_COMPONENT;if(t===Ls)return r.DEPTH_STENCIL;if(t===bh)return r.RED;if(t===Sh)return r.RED_INTEGER;if(t===za)return r.RG;if(t===Ld)return r.RG_INTEGER;if(t===Dd)return r.RGBA_INTEGER;if(t===Eh||t===Th||t===wh||t===Ah)if(s===tn){if(i=e.get("WEBGL_compressed_texture_s3tc_srgb"),i===null)return null;if(t===Eh)return i.COMPRESSED_SRGB_S3TC_DXT1_EXT;if(t===Th)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT;if(t===wh)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT;if(t===Ah)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT}else{if(i=e.get("WEBGL_compressed_texture_s3tc"),i===null)return null;if(t===Eh)return i.COMPRESSED_RGB_S3TC_DXT1_EXT;if(t===Th)return i.COMPRESSED_RGBA_S3TC_DXT1_EXT;if(t===wh)return i.COMPRESSED_RGBA_S3TC_DXT3_EXT;if(t===Ah)return i.COMPRESSED_RGBA_S3TC_DXT5_EXT}if(t===Ud||t===Nd||t===Fd||t===Od){if(i=e.get("WEBGL_compressed_texture_pvrtc"),i===null)return null;if(t===Ud)return i.COMPRESSED_RGB_PVRTC_4BPPV1_IMG;if(t===Nd)return i.COMPRESSED_RGB_PVRTC_2BPPV1_IMG;if(t===Fd)return i.COMPRESSED_RGBA_PVRTC_4BPPV1_IMG;if(t===Od)return i.COMPRESSED_RGBA_PVRTC_2BPPV1_IMG}if(t===Bd||t===zd||t===kd||t===Hd||t===Gd||t===Vd||t===Wd){if(i=e.get("WEBGL_compressed_texture_etc"),i===null)return null;if(t===Bd||t===zd)return s===tn?i.COMPRESSED_SRGB8_ETC2:i.COMPRESSED_RGB8_ETC2;if(t===kd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ETC2_EAC:i.COMPRESSED_RGBA8_ETC2_EAC;if(t===Hd)return i.COMPRESSED_R11_EAC;if(t===Gd)return i.COMPRESSED_SIGNED_R11_EAC;if(t===Vd)return i.COMPRESSED_RG11_EAC;if(t===Wd)return i.COMPRESSED_SIGNED_RG11_EAC}if(t===jd||t===Xd||t===qd||t===Yd||t===Zd||t===Jd||t===Kd||t===$d||t===Qd||t===ep||t===tp||t===np||t===ip||t===rp){if(i=e.get("WEBGL_compressed_texture_astc"),i===null)return null;if(t===jd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_4x4_KHR:i.COMPRESSED_RGBA_ASTC_4x4_KHR;if(t===Xd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x4_KHR:i.COMPRESSED_RGBA_ASTC_5x4_KHR;if(t===qd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x5_KHR:i.COMPRESSED_RGBA_ASTC_5x5_KHR;if(t===Yd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x5_KHR:i.COMPRESSED_RGBA_ASTC_6x5_KHR;if(t===Zd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x6_KHR:i.COMPRESSED_RGBA_ASTC_6x6_KHR;if(t===Jd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x5_KHR:i.COMPRESSED_RGBA_ASTC_8x5_KHR;if(t===Kd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x6_KHR:i.COMPRESSED_RGBA_ASTC_8x6_KHR;if(t===$d)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x8_KHR:i.COMPRESSED_RGBA_ASTC_8x8_KHR;if(t===Qd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x5_KHR:i.COMPRESSED_RGBA_ASTC_10x5_KHR;if(t===ep)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x6_KHR:i.COMPRESSED_RGBA_ASTC_10x6_KHR;if(t===tp)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x8_KHR:i.COMPRESSED_RGBA_ASTC_10x8_KHR;if(t===np)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x10_KHR:i.COMPRESSED_RGBA_ASTC_10x10_KHR;if(t===ip)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x10_KHR:i.COMPRESSED_RGBA_ASTC_12x10_KHR;if(t===rp)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x12_KHR:i.COMPRESSED_RGBA_ASTC_12x12_KHR}if(t===sp||t===ap||t===op){if(i=e.get("EXT_texture_compression_bptc"),i===null)return null;if(t===sp)return s===tn?i.COMPRESSED_SRGB_ALPHA_BPTC_UNORM_EXT:i.COMPRESSED_RGBA_BPTC_UNORM_EXT;if(t===ap)return i.COMPRESSED_RGB_BPTC_SIGNED_FLOAT_EXT;if(t===op)return i.COMPRESSED_RGB_BPTC_UNSIGNED_FLOAT_EXT}if(t===lp||t===cp||t===hp||t===up){if(i=e.get("EXT_texture_compression_rgtc"),i===null)return null;if(t===lp)return i.COMPRESSED_RED_RGTC1_EXT;if(t===cp)return i.COMPRESSED_SIGNED_RED_RGTC1_EXT;if(t===hp)return i.COMPRESSED_RED_GREEN_RGTC2_EXT;if(t===up)return i.COMPRESSED_SIGNED_RED_GREEN_RGTC2_EXT}return t===Ba?r.UNSIGNED_INT_24_8:r[t]!==void 0?r[t]:null}}}var Ip=class{constructor(){this.texture=null,this.mesh=null,this.depthNear=0,this.depthFar=0}init(e,t){if(this.texture===null){let n=new ko(e.texture);e.depthNear===t.depthNear&&e.depthFar===t.depthFar||(this.depthNear=e.depthNear,this.depthFar=e.depthFar),this.texture=n}}getMesh(e){if(this.texture!==null&&this.mesh===null){let t=e.cameras[0].viewport,n=new li({vertexShader:`
void main() {

	gl_Position = vec4( position, 1.0 );

}`,fragmentShader:`
uniform sampler2DArray depthColor;
uniform float depthWidth;
uniform float depthHeight;

void main() {

	vec2 coord = vec2( gl_FragCoord.x / depthWidth, gl_FragCoord.y / depthHeight );

	if ( coord.x >= 1.0 ) {

		gl_FragDepth = texture( depthColor, vec3( coord.x - 1.0, coord.y, 1 ) ).r;

	} else {

		gl_FragDepth = texture( depthColor, vec3( coord.x, coord.y, 0 ) ).r;

	}

}`,uniforms:{depthColor:{value:this.texture},depthWidth:{value:t.z},depthHeight:{value:t.w}}});this.mesh=new Gt(new oi(20,20),n)}return this.mesh}reset(){this.texture=null,this.mesh=null}getDepthTexture(){return this.texture}},Lp=class extends ir{constructor(e,t){super();let n=this,i=null,s=1,a=null,o="local-floor",h=1,l=null,d=null,f=null,v=null,g=null,M=null,x=typeof XRWebGLBinding<"u",u=new Ip,m={},_=t.getContextAttributes(),S=null,w=null,A=[],C=[],z=new Ne,V=null,F=new Rn;F.viewport=new an;let J=new Rn;J.viewport=new an;let ae=[F,J],ie=new fh,Q=null,re=null;function ce(Ee){let Pe=C.indexOf(Ee.inputSource);if(Pe===-1)return;let Fe=A[Pe];Fe!==void 0&&(Fe.update(Ee.inputSource,Ee.frame,l||a),Fe.dispatchEvent({type:Ee.type,data:Ee.inputSource}))}function ue(){i.removeEventListener("select",ce),i.removeEventListener("selectstart",ce),i.removeEventListener("selectend",ce),i.removeEventListener("squeeze",ce),i.removeEventListener("squeezestart",ce),i.removeEventListener("squeezeend",ce),i.removeEventListener("end",ue),i.removeEventListener("inputsourceschange",ee);for(let Ee=0;Ee<A.length;Ee++){let Pe=C[Ee];Pe!==null&&(C[Ee]=null,A[Ee].disconnect(Pe))}Q=null,re=null,u.reset();for(let Ee in m)delete m[Ee];e.setRenderTarget(S),g=null,v=null,f=null,i=null,w=null,pe.stop(),n.isPresenting=!1,e.setPixelRatio(V),e.setSize(z.width,z.height,!1),n.dispatchEvent({type:"sessionend"})}function ee(Ee){for(let Pe=0;Pe<Ee.removed.length;Pe++){let Fe=Ee.removed[Pe],Ke=C.indexOf(Fe);Ke>=0&&(C[Ke]=null,A[Ke].disconnect(Fe))}for(let Pe=0;Pe<Ee.added.length;Pe++){let Fe=Ee.added[Pe],Ke=C.indexOf(Fe);if(Ke===-1){for(let D=0;D<A.length;D++){if(D>=C.length){C.push(Fe),Ke=D;break}if(C[D]===null){C[D]=Fe,Ke=D;break}}if(Ke===-1)break}let We=A[Ke];We&&We.connect(Fe)}}this.cameraAutoUpdate=!0,this.enabled=!1,this.isPresenting=!1,this.getController=function(Ee){let Pe=A[Ee];return Pe===void 0&&(Pe=new wa,A[Ee]=Pe),Pe.getTargetRaySpace()},this.getControllerGrip=function(Ee){let Pe=A[Ee];return Pe===void 0&&(Pe=new wa,A[Ee]=Pe),Pe.getGripSpace()},this.getHand=function(Ee){let Pe=A[Ee];return Pe===void 0&&(Pe=new wa,A[Ee]=Pe),Pe.getHandSpace()},this.setFramebufferScaleFactor=function(Ee){s=Ee,n.isPresenting===!0&&_t("WebXRManager: Cannot change framebuffer scale while presenting.")},this.setReferenceSpaceType=function(Ee){o=Ee,n.isPresenting===!0&&_t("WebXRManager: Cannot change reference space type while presenting.")},this.getReferenceSpace=function(){return l||a},this.setReferenceSpace=function(Ee){l=Ee},this.getBaseLayer=function(){return v!==null?v:g},this.getBinding=function(){return f===null&&x&&(f=new XRWebGLBinding(i,t)),f},this.getFrame=function(){return M},this.getSession=function(){return i},this.setSession=async function(Ee){if(i=Ee,i!==null){if(S=e.getRenderTarget(),i.addEventListener("select",ce),i.addEventListener("selectstart",ce),i.addEventListener("selectend",ce),i.addEventListener("squeeze",ce),i.addEventListener("squeezestart",ce),i.addEventListener("squeezeend",ce),i.addEventListener("end",ue),i.addEventListener("inputsourceschange",ee),_.xrCompatible!==!0&&await t.makeXRCompatible(),V=e.getPixelRatio(),e.getSize(z),x&&"createProjectionLayer"in XRWebGLBinding.prototype){let Pe=null,Fe=null,Ke=null;_.depth&&(Ke=_.stencil?t.DEPTH24_STENCIL8:t.DEPTH_COMPONENT24,Pe=_.stencil?Ls:as,Fe=_.stencil?Ba:Xi);let We={colorFormat:t.RGBA8,depthFormat:Ke,scaleFactor:s};f=this.getBinding(),v=f.createProjectionLayer(We),i.updateRenderState({layers:[v]}),e.setPixelRatio(1),e.setSize(v.textureWidth,v.textureHeight,!1),w=new Gn(v.textureWidth,v.textureHeight,{format:qi,type:Ei,depthTexture:new sr(v.textureWidth,v.textureHeight,Fe,void 0,void 0,void 0,void 0,void 0,void 0,Pe),stencilBuffer:_.stencil,colorSpace:e.outputColorSpace,samples:_.antialias?4:0,resolveDepthBuffer:v.ignoreDepthValues===!1,resolveStencilBuffer:v.ignoreDepthValues===!1})}else{let Pe={antialias:_.antialias,alpha:!0,depth:_.depth,stencil:_.stencil,framebufferScaleFactor:s};g=new XRWebGLLayer(i,t,Pe),i.updateRenderState({baseLayer:g}),e.setPixelRatio(1),e.setSize(g.framebufferWidth,g.framebufferHeight,!1),w=new Gn(g.framebufferWidth,g.framebufferHeight,{format:qi,type:Ei,colorSpace:e.outputColorSpace,stencilBuffer:_.stencil,resolveDepthBuffer:g.ignoreDepthValues===!1,resolveStencilBuffer:g.ignoreDepthValues===!1})}w.isXRRenderTarget=!0,this.setFoveation(h),l=null,a=await i.requestReferenceSpace(o),pe.setContext(i),pe.start(),n.isPresenting=!0,n.dispatchEvent({type:"sessionstart"})}},this.getEnvironmentBlendMode=function(){if(i!==null)return i.environmentBlendMode},this.getDepthTexture=function(){return u.getDepthTexture()};let ve=new P,_e=new P;function ze(Ee,Pe){Pe===null?Ee.matrixWorld.copy(Ee.matrix):Ee.matrixWorld.multiplyMatrices(Pe.matrixWorld,Ee.matrix),Ee.matrixWorldInverse.copy(Ee.matrixWorld).invert()}this.updateCamera=function(Ee){if(i===null)return;let Pe=Ee.near,Fe=Ee.far;u.texture!==null&&(u.depthNear>0&&(Pe=u.depthNear),u.depthFar>0&&(Fe=u.depthFar)),ie.near=J.near=F.near=Pe,ie.far=J.far=F.far=Fe,Q===ie.near&&re===ie.far||(i.updateRenderState({depthNear:ie.near,depthFar:ie.far}),Q=ie.near,re=ie.far),ie.layers.mask=6|Ee.layers.mask,F.layers.mask=-5&ie.layers.mask,J.layers.mask=-3&ie.layers.mask;let Ke=Ee.parent,We=ie.cameras;ze(ie,Ke);for(let D=0;D<We.length;D++)ze(We[D],Ke);We.length===2?(function(D,I,te){ve.setFromMatrixPosition(I.matrixWorld),_e.setFromMatrixPosition(te.matrixWorld);let X=ve.distanceTo(_e),R=I.projectionMatrix.elements,O=te.projectionMatrix.elements,K=R[14]/(R[10]-1),$=R[14]/(R[10]+1),Te=(R[9]+1)/R[5],we=(R[9]-1)/R[5],ne=(R[8]-1)/R[0],ye=(O[8]+1)/O[0],be=K*ne,fe=K*ye,Se=X/(-ne+ye),Le=Se*-ne;if(I.matrixWorld.decompose(D.position,D.quaternion,D.scale),D.translateX(Le),D.translateZ(Se),D.matrixWorld.compose(D.position,D.quaternion,D.scale),D.matrixWorldInverse.copy(D.matrixWorld).invert(),R[10]===-1)D.projectionMatrix.copy(I.projectionMatrix),D.projectionMatrixInverse.copy(I.projectionMatrixInverse);else{let Ve=K+Se,et=$+Se,tt=be-Le,ht=fe+(X-Le),je=Te*$/et*Ve,L=we*$/et*Ve;D.projectionMatrix.makePerspective(tt,ht,je,L,Ve,et),D.projectionMatrixInverse.copy(D.projectionMatrix).invert()}})(ie,F,J):ie.projectionMatrix.copy(F.projectionMatrix),(function(D,I,te){te===null?D.matrix.copy(I.matrixWorld):(D.matrix.copy(te.matrixWorld),D.matrix.invert(),D.matrix.multiply(I.matrixWorld)),D.matrix.decompose(D.position,D.quaternion,D.scale),D.updateMatrixWorld(!0),D.projectionMatrix.copy(I.projectionMatrix),D.projectionMatrixInverse.copy(I.projectionMatrixInverse),D.isPerspectiveCamera&&(D.fov=2*Sa*Math.atan(1/D.projectionMatrix.elements[5]),D.zoom=1)})(Ee,ie,Ke)},this.getCamera=function(){return ie},this.getFoveation=function(){if(v!==null||g!==null)return h},this.setFoveation=function(Ee){h=Ee,v!==null&&(v.fixedFoveation=Ee),g!==null&&g.fixedFoveation!==void 0&&(g.fixedFoveation=Ee)},this.hasDepthSensing=function(){return u.texture!==null},this.getDepthSensingMesh=function(){return u.getMesh(ie)},this.getCameraTexture=function(Ee){return m[Ee]};let Be=null,pe=new E0;pe.setAnimationLoop(function(Ee,Pe){if(d=Pe.getViewerPose(l||a),M=Pe,d!==null){let Fe=d.views;g!==null&&(e.setRenderTargetFramebuffer(w,g.framebuffer),e.setRenderTarget(w));let Ke=!1;Fe.length!==ie.cameras.length&&(ie.cameras.length=0,Ke=!0);for(let D=0;D<Fe.length;D++){let I=Fe[D],te=null;if(g!==null)te=g.getViewport(I);else{let R=f.getViewSubImage(v,I);te=R.viewport,D===0&&(e.setRenderTargetTextures(w,R.colorTexture,R.depthStencilTexture),e.setRenderTarget(w))}let X=ae[D];X===void 0&&(X=new Rn,X.layers.enable(D),X.viewport=new an,ae[D]=X),X.matrix.fromArray(I.transform.matrix),X.matrix.decompose(X.position,X.quaternion,X.scale),X.projectionMatrix.fromArray(I.projectionMatrix),X.projectionMatrixInverse.copy(X.projectionMatrix).invert(),X.viewport.set(te.x,te.y,te.width,te.height),D===0&&(ie.matrix.copy(X.matrix),ie.matrix.decompose(ie.position,ie.quaternion,ie.scale)),Ke===!0&&ie.cameras.push(X)}let We=i.enabledFeatures;if(We&&We.includes("depth-sensing")&&i.depthUsage=="gpu-optimized"&&x){f=n.getBinding();let D=f.getDepthInformation(Fe[0]);D&&D.isValid&&D.texture&&u.init(D,i.renderState)}if(We&&We.includes("camera-access")&&x){e.state.unbindTexture(),f=n.getBinding();for(let D=0;D<Fe.length;D++){let I=Fe[D].camera;if(I){let te=m[I];te||(te=new ko,m[I]=te);let X=f.getCameraImage(I);te.sourceTexture=X}}}}for(let Fe=0;Fe<A.length;Fe++){let Ke=C[Fe],We=A[Fe];Ke!==null&&We!==void 0&&We.update(Ke,Pe,l||a)}Be&&Be(Ee,Pe),Pe.detectedPlanes&&n.dispatchEvent({type:"planesdetected",data:Pe}),M=null}),this.setAnimationLoop=function(Ee){Be=Ee},this.dispose=function(){}}},Os=new $n,Dv=new lt;function Uv(r,e){function t(i,s){i.matrixAutoUpdate===!0&&i.updateMatrix(),s.value.copy(i.matrix)}function n(i,s){i.opacity.value=s.opacity,s.color&&i.diffuse.value.copy(s.color),s.emissive&&i.emissive.value.copy(s.emissive).multiplyScalar(s.emissiveIntensity),s.map&&(i.map.value=s.map,t(s.map,i.mapTransform)),s.alphaMap&&(i.alphaMap.value=s.alphaMap,t(s.alphaMap,i.alphaMapTransform)),s.bumpMap&&(i.bumpMap.value=s.bumpMap,t(s.bumpMap,i.bumpMapTransform),i.bumpScale.value=s.bumpScale,s.side===di&&(i.bumpScale.value*=-1)),s.normalMap&&(i.normalMap.value=s.normalMap,t(s.normalMap,i.normalMapTransform),i.normalScale.value.copy(s.normalScale),s.side===di&&i.normalScale.value.negate()),s.displacementMap&&(i.displacementMap.value=s.displacementMap,t(s.displacementMap,i.displacementMapTransform),i.displacementScale.value=s.displacementScale,i.displacementBias.value=s.displacementBias),s.emissiveMap&&(i.emissiveMap.value=s.emissiveMap,t(s.emissiveMap,i.emissiveMapTransform)),s.specularMap&&(i.specularMap.value=s.specularMap,t(s.specularMap,i.specularMapTransform)),s.alphaTest>0&&(i.alphaTest.value=s.alphaTest);let a=e.get(s),o=a.envMap,h=a.envMapRotation;o&&(i.envMap.value=o,Os.copy(h),Os.x*=-1,Os.y*=-1,Os.z*=-1,o.isCubeTexture&&o.isRenderTargetTexture===!1&&(Os.y*=-1,Os.z*=-1),i.envMapRotation.value.setFromMatrix4(Dv.makeRotationFromEuler(Os)),i.flipEnvMap.value=o.isCubeTexture&&o.isRenderTargetTexture===!1?-1:1,i.reflectivity.value=s.reflectivity,i.ior.value=s.ior,i.refractionRatio.value=s.refractionRatio),s.lightMap&&(i.lightMap.value=s.lightMap,i.lightMapIntensity.value=s.lightMapIntensity,t(s.lightMap,i.lightMapTransform)),s.aoMap&&(i.aoMap.value=s.aoMap,i.aoMapIntensity.value=s.aoMapIntensity,t(s.aoMap,i.aoMapTransform))}return{refreshFogUniforms:function(i,s){s.color.getRGB(i.fogColor.value,mp(r)),s.isFog?(i.fogNear.value=s.near,i.fogFar.value=s.far):s.isFogExp2&&(i.fogDensity.value=s.density)},refreshMaterialUniforms:function(i,s,a,o,h){s.isMeshBasicMaterial?n(i,s):s.isMeshLambertMaterial?(n(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshToonMaterial?(n(i,s),(function(l,d){d.gradientMap&&(l.gradientMap.value=d.gradientMap)})(i,s)):s.isMeshPhongMaterial?(n(i,s),(function(l,d){l.specular.value.copy(d.specular),l.shininess.value=Math.max(d.shininess,1e-4)})(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshStandardMaterial?(n(i,s),(function(l,d){l.metalness.value=d.metalness,d.metalnessMap&&(l.metalnessMap.value=d.metalnessMap,t(d.metalnessMap,l.metalnessMapTransform)),l.roughness.value=d.roughness,d.roughnessMap&&(l.roughnessMap.value=d.roughnessMap,t(d.roughnessMap,l.roughnessMapTransform)),d.envMap&&(l.envMapIntensity.value=d.envMapIntensity)})(i,s),s.isMeshPhysicalMaterial&&(function(l,d,f){l.ior.value=d.ior,d.sheen>0&&(l.sheenColor.value.copy(d.sheenColor).multiplyScalar(d.sheen),l.sheenRoughness.value=d.sheenRoughness,d.sheenColorMap&&(l.sheenColorMap.value=d.sheenColorMap,t(d.sheenColorMap,l.sheenColorMapTransform)),d.sheenRoughnessMap&&(l.sheenRoughnessMap.value=d.sheenRoughnessMap,t(d.sheenRoughnessMap,l.sheenRoughnessMapTransform))),d.clearcoat>0&&(l.clearcoat.value=d.clearcoat,l.clearcoatRoughness.value=d.clearcoatRoughness,d.clearcoatMap&&(l.clearcoatMap.value=d.clearcoatMap,t(d.clearcoatMap,l.clearcoatMapTransform)),d.clearcoatRoughnessMap&&(l.clearcoatRoughnessMap.value=d.clearcoatRoughnessMap,t(d.clearcoatRoughnessMap,l.clearcoatRoughnessMapTransform)),d.clearcoatNormalMap&&(l.clearcoatNormalMap.value=d.clearcoatNormalMap,t(d.clearcoatNormalMap,l.clearcoatNormalMapTransform),l.clearcoatNormalScale.value.copy(d.clearcoatNormalScale),d.side===di&&l.clearcoatNormalScale.value.negate())),d.dispersion>0&&(l.dispersion.value=d.dispersion),d.iridescence>0&&(l.iridescence.value=d.iridescence,l.iridescenceIOR.value=d.iridescenceIOR,l.iridescenceThicknessMinimum.value=d.iridescenceThicknessRange[0],l.iridescenceThicknessMaximum.value=d.iridescenceThicknessRange[1],d.iridescenceMap&&(l.iridescenceMap.value=d.iridescenceMap,t(d.iridescenceMap,l.iridescenceMapTransform)),d.iridescenceThicknessMap&&(l.iridescenceThicknessMap.value=d.iridescenceThicknessMap,t(d.iridescenceThicknessMap,l.iridescenceThicknessMapTransform))),d.transmission>0&&(l.transmission.value=d.transmission,l.transmissionSamplerMap.value=f.texture,l.transmissionSamplerSize.value.set(f.width,f.height),d.transmissionMap&&(l.transmissionMap.value=d.transmissionMap,t(d.transmissionMap,l.transmissionMapTransform)),l.thickness.value=d.thickness,d.thicknessMap&&(l.thicknessMap.value=d.thicknessMap,t(d.thicknessMap,l.thicknessMapTransform)),l.attenuationDistance.value=d.attenuationDistance,l.attenuationColor.value.copy(d.attenuationColor)),d.anisotropy>0&&(l.anisotropyVector.value.set(d.anisotropy*Math.cos(d.anisotropyRotation),d.anisotropy*Math.sin(d.anisotropyRotation)),d.anisotropyMap&&(l.anisotropyMap.value=d.anisotropyMap,t(d.anisotropyMap,l.anisotropyMapTransform))),l.specularIntensity.value=d.specularIntensity,l.specularColor.value.copy(d.specularColor),d.specularColorMap&&(l.specularColorMap.value=d.specularColorMap,t(d.specularColorMap,l.specularColorMapTransform)),d.specularIntensityMap&&(l.specularIntensityMap.value=d.specularIntensityMap,t(d.specularIntensityMap,l.specularIntensityMapTransform))})(i,s,h)):s.isMeshMatcapMaterial?(n(i,s),(function(l,d){d.matcap&&(l.matcap.value=d.matcap)})(i,s)):s.isMeshDepthMaterial?n(i,s):s.isMeshDistanceMaterial?(n(i,s),(function(l,d){let f=e.get(d).light;l.referencePosition.value.setFromMatrixPosition(f.matrixWorld),l.nearDistance.value=f.shadow.camera.near,l.farDistance.value=f.shadow.camera.far})(i,s)):s.isMeshNormalMaterial?n(i,s):s.isLineBasicMaterial?((function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform))})(i,s),s.isLineDashedMaterial&&(function(l,d){l.dashSize.value=d.dashSize,l.totalSize.value=d.dashSize+d.gapSize,l.scale.value=d.scale})(i,s)):s.isPointsMaterial?(function(l,d,f,v){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.size.value=d.size*f,l.scale.value=.5*v,d.map&&(l.map.value=d.map,t(d.map,l.uvTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)})(i,s,a,o):s.isSpriteMaterial?(function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.rotation.value=d.rotation,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)})(i,s):s.isShadowMaterial?(i.color.value.copy(s.color),i.opacity.value=s.opacity):s.isShaderMaterial&&(s.uniformsNeedUpdate=!1)}}}function Nv(r,e,t,n){let i={},s={},a=[],o=r.getParameter(r.MAX_UNIFORM_BUFFER_BINDINGS);function h(f,v,g,M){let x=f.value,u=v+"_"+g;if(M[u]===void 0)return M[u]=typeof x=="number"||typeof x=="boolean"?x:x.clone(),!0;{let m=M[u];if(typeof x=="number"||typeof x=="boolean"){if(m!==x)return M[u]=x,!0}else if(m.equals(x)===!1)return m.copy(x),!0}return!1}function l(f){let v={boundary:0,storage:0};return typeof f=="number"||typeof f=="boolean"?(v.boundary=4,v.storage=4):f.isVector2?(v.boundary=8,v.storage=8):f.isVector3||f.isColor?(v.boundary=16,v.storage=12):f.isVector4?(v.boundary=16,v.storage=16):f.isMatrix3?(v.boundary=48,v.storage=48):f.isMatrix4?(v.boundary=64,v.storage=64):f.isTexture?_t("WebGLRenderer: Texture samplers can not be part of an uniforms group."):_t("WebGLRenderer: Unsupported uniform value type.",f),v}function d(f){let v=f.target;v.removeEventListener("dispose",d);let g=a.indexOf(v.__bindingPointIndex);a.splice(g,1),r.deleteBuffer(i[v.id]),delete i[v.id],delete s[v.id]}return{bind:function(f,v){let g=v.program;n.uniformBlockBinding(f,g)},update:function(f,v){let g=i[f.id];g===void 0&&((function(u){let m=u.uniforms,_=0,S=16;for(let A=0,C=m.length;A<C;A++){let z=Array.isArray(m[A])?m[A]:[m[A]];for(let V=0,F=z.length;V<F;V++){let J=z[V],ae=Array.isArray(J.value)?J.value:[J.value];for(let ie=0,Q=ae.length;ie<Q;ie++){let re=l(ae[ie]),ce=_%S,ue=ce%re.boundary,ee=ce+ue;_+=ue,ee!==0&&S-ee<re.storage&&(_+=S-ee),J.__data=new Float32Array(re.storage/Float32Array.BYTES_PER_ELEMENT),J.__offset=_,_+=re.storage}}}let w=_%S;w>0&&(_+=S-w),u.__size=_,u.__cache={}})(f),g=(function(u){let m=(function(){for(let A=0;A<o;A++)if(a.indexOf(A)===-1)return a.push(A),A;return bt("WebGLRenderer: Maximum number of simultaneously usable uniforms groups reached."),0})();u.__bindingPointIndex=m;let _=r.createBuffer(),S=u.__size,w=u.usage;return r.bindBuffer(r.UNIFORM_BUFFER,_),r.bufferData(r.UNIFORM_BUFFER,S,w),r.bindBuffer(r.UNIFORM_BUFFER,null),r.bindBufferBase(r.UNIFORM_BUFFER,m,_),_})(f),i[f.id]=g,f.addEventListener("dispose",d));let M=v.program;n.updateUBOMapping(f,M);let x=e.render.frame;s[f.id]!==x&&((function(u){let m=i[u.id],_=u.uniforms,S=u.__cache;r.bindBuffer(r.UNIFORM_BUFFER,m);for(let w=0,A=_.length;w<A;w++){let C=Array.isArray(_[w])?_[w]:[_[w]];for(let z=0,V=C.length;z<V;z++){let F=C[z];if(h(F,w,z,S)===!0){let J=F.__offset,ae=Array.isArray(F.value)?F.value:[F.value],ie=0;for(let Q=0;Q<ae.length;Q++){let re=ae[Q],ce=l(re);typeof re=="number"||typeof re=="boolean"?(F.__data[0]=re,r.bufferSubData(r.UNIFORM_BUFFER,J+ie,F.__data)):re.isMatrix3?(F.__data[0]=re.elements[0],F.__data[1]=re.elements[1],F.__data[2]=re.elements[2],F.__data[3]=0,F.__data[4]=re.elements[3],F.__data[5]=re.elements[4],F.__data[6]=re.elements[5],F.__data[7]=0,F.__data[8]=re.elements[6],F.__data[9]=re.elements[7],F.__data[10]=re.elements[8],F.__data[11]=0):(re.toArray(F.__data,ie),ie+=ce.storage/Float32Array.BYTES_PER_ELEMENT)}r.bufferSubData(r.UNIFORM_BUFFER,J,F.__data)}}}r.bindBuffer(r.UNIFORM_BUFFER,null)})(f),s[f.id]=x)},dispose:function(){for(let f in i)r.deleteBuffer(i[f]);a=[],i={},s={}}}}var Fv=new Uint16Array([12469,15057,12620,14925,13266,14620,13807,14376,14323,13990,14545,13625,14713,13328,14840,12882,14931,12528,14996,12233,15039,11829,15066,11525,15080,11295,15085,10976,15082,10705,15073,10495,13880,14564,13898,14542,13977,14430,14158,14124,14393,13732,14556,13410,14702,12996,14814,12596,14891,12291,14937,11834,14957,11489,14958,11194,14943,10803,14921,10506,14893,10278,14858,9960,14484,14039,14487,14025,14499,13941,14524,13740,14574,13468,14654,13106,14743,12678,14818,12344,14867,11893,14889,11509,14893,11180,14881,10751,14852,10428,14812,10128,14765,9754,14712,9466,14764,13480,14764,13475,14766,13440,14766,13347,14769,13070,14786,12713,14816,12387,14844,11957,14860,11549,14868,11215,14855,10751,14825,10403,14782,10044,14729,9651,14666,9352,14599,9029,14967,12835,14966,12831,14963,12804,14954,12723,14936,12564,14917,12347,14900,11958,14886,11569,14878,11247,14859,10765,14828,10401,14784,10011,14727,9600,14660,9289,14586,8893,14508,8533,15111,12234,15110,12234,15104,12216,15092,12156,15067,12010,15028,11776,14981,11500,14942,11205,14902,10752,14861,10393,14812,9991,14752,9570,14682,9252,14603,8808,14519,8445,14431,8145,15209,11449,15208,11451,15202,11451,15190,11438,15163,11384,15117,11274,15055,10979,14994,10648,14932,10343,14871,9936,14803,9532,14729,9218,14645,8742,14556,8381,14461,8020,14365,7603,15273,10603,15272,10607,15267,10619,15256,10631,15231,10614,15182,10535,15118,10389,15042,10167,14963,9787,14883,9447,14800,9115,14710,8665,14615,8318,14514,7911,14411,7507,14279,7198,15314,9675,15313,9683,15309,9712,15298,9759,15277,9797,15229,9773,15166,9668,15084,9487,14995,9274,14898,8910,14800,8539,14697,8234,14590,7790,14479,7409,14367,7067,14178,6621,15337,8619,15337,8631,15333,8677,15325,8769,15305,8871,15264,8940,15202,8909,15119,8775,15022,8565,14916,8328,14804,8009,14688,7614,14569,7287,14448,6888,14321,6483,14088,6171,15350,7402,15350,7419,15347,7480,15340,7613,15322,7804,15287,7973,15229,8057,15148,8012,15046,7846,14933,7611,14810,7357,14682,7069,14552,6656,14421,6316,14251,5948,14007,5528,15356,5942,15356,5977,15353,6119,15348,6294,15332,6551,15302,6824,15249,7044,15171,7122,15070,7050,14949,6861,14818,6611,14679,6349,14538,6067,14398,5651,14189,5311,13935,4958,15359,4123,15359,4153,15356,4296,15353,4646,15338,5160,15311,5508,15263,5829,15188,6042,15088,6094,14966,6001,14826,5796,14678,5543,14527,5287,14377,4985,14133,4586,13869,4257,15360,1563,15360,1642,15358,2076,15354,2636,15341,3350,15317,4019,15273,4429,15203,4732,15105,4911,14981,4932,14836,4818,14679,4621,14517,4386,14359,4156,14083,3795,13808,3437,15360,122,15360,137,15358,285,15355,636,15344,1274,15322,2177,15281,2765,15215,3223,15120,3451,14995,3569,14846,3567,14681,3466,14511,3305,14344,3121,14037,2800,13753,2467,15360,0,15360,1,15359,21,15355,89,15346,253,15325,479,15287,796,15225,1148,15133,1492,15008,1749,14856,1882,14685,1886,14506,1783,14324,1608,13996,1398,13702,1183]),or=null,Fh=class{constructor(e={}){let{canvas:t=Xm(),context:n=null,depth:i=!0,stencil:s=!1,alpha:a=!1,antialias:o=!1,premultipliedAlpha:h=!0,preserveDrawingBuffer:l=!1,powerPreference:d="default",failIfMajorPerformanceCaveat:f=!1,reversedDepthBuffer:v=!1,outputBufferType:g=Ei}=e,M;if(this.isWebGLRenderer=!0,n!==null){if(typeof WebGLRenderingContext<"u"&&n instanceof WebGLRenderingContext)throw new Error("THREE.WebGLRenderer: WebGL 1 is not supported since r163.");M=n.getContextAttributes().alpha}else M=a;let x=g,u=new Set([Dd,Ld,Sh]),m=new Set([Ei,Xi,Oa,Ba,yh,Mh]),_=new Uint32Array(4),S=new Int32Array(4),w=null,A=null,C=[],z=[],V=null;this.domElement=t,this.debug={checkShaderErrors:!0,onShaderError:null},this.autoClear=!0,this.autoClearColor=!0,this.autoClearDepth=!0,this.autoClearStencil=!0,this.sortObjects=!0,this.clippingPlanes=[],this.localClippingEnabled=!1,this.toneMapping=ji,this.toneMappingExposure=1,this.transmissionResolutionScale=1;let F=this,J=!1;this._outputColorSpace=An;let ae=0,ie=0,Q=null,re=-1,ce=null,ue=new an,ee=new an,ve=null,_e=new Ze(0),ze=0,Be=t.width,pe=t.height,Ee=1,Pe=null,Fe=null,Ke=new an(0,0,Be,pe),We=new an(0,0,Be,pe),D=!1,I=new Kr,te=!1,X=!1,R=new lt,O=new P,K=new an,$={background:null,fog:null,environment:null,overrideMaterial:null,isScene:!0},Te=!1;function we(){return Q===null?Ee:1}let ne,ye,be,fe,Se,Le,Ve,et,tt,ht,je,L,me,j,G,q,Y,oe,Z,Ue,De,Me,ge,W=n;function ut(N,he){return t.getContext(N,he)}try{let N={alpha:!0,depth:i,stencil:s,antialias:o,premultipliedAlpha:h,preserveDrawingBuffer:l,powerPreference:d,failIfMajorPerformanceCaveat:f};if("setAttribute"in t&&t.setAttribute("data-engine",`three.js r${"183"}`),t.addEventListener("webglcontextlost",ln,!1),t.addEventListener("webglcontextrestored",pn,!1),t.addEventListener("webglcontextcreationerror",Xe,!1),W===null){let he="webgl2";if(W=ut(he,N),W===null)throw ut(he)?new Error("Error creating WebGL context with your selected attributes."):new Error("Error creating WebGL context.")}}catch(N){throw bt("WebGLRenderer: "+N.message),N}function Nt(){ne=new c1(W),ne.init(),De=new Lv(W,ne),ye=new s1(W,ne,e,De),be=new Pv(W,ne),ye.reversedDepthBuffer&&v&&be.buffers.depth.setReversed(!0),fe=new d1(W),Se=new xv,Le=new Iv(W,ne,be,Se,ye,De,fe),Ve=new l1(F),et=new e1(W),Me=new i1(W,et),tt=new h1(W,et,fe,Me),ht=new f1(W,tt,et,Me,fe),oe=new p1(W,ye,Le),G=new a1(Se),je=new _v(F,Ve,ne,ye,Me,G),L=new Uv(F,Se),me=new Mv,j=new wv(ne),Y=new n1(F,Ve,be,ht,M,h),q=new Rv(F,ht,ye),ge=new Nv(W,fe,ye,be),Z=new r1(W,ne,fe),Ue=new u1(W,ne,fe),fe.programs=je.programs,F.capabilities=ye,F.extensions=ne,F.properties=Se,F.renderLists=me,F.shadowMap=q,F.state=be,F.info=fe}Nt(),x!==Ei&&(V=new g1(x,t.width,t.height,i,s));let It=new Lp(F,W);function ln(N){N.preventDefault(),pp("WebGLRenderer: Context Lost."),J=!0}function pn(){pp("WebGLRenderer: Context Restored."),J=!1;let N=fe.autoReset,he=q.enabled,Ae=q.autoUpdate,Re=q.needsUpdate,Ce=q.type;Nt(),fe.autoReset=N,q.enabled=he,q.autoUpdate=Ae,q.needsUpdate=Re,q.type=Ce}function Xe(N){bt("WebGLRenderer: A WebGL context could not be created. Reason: ",N.statusMessage)}function $e(N){let he=N.target;he.removeEventListener("dispose",$e),(function(Ae){(function(Re){let Ce=Se.get(Re).programs;Ce!==void 0&&(Ce.forEach(function(ke){je.releaseProgram(ke)}),Re.isShaderMaterial&&je.releaseShaderCache(Re))})(Ae),Se.remove(Ae)})(he)}function de(N,he,Ae){N.transparent===!0&&N.side===ci&&N.forceSinglePass===!1?(N.side=di,N.needsUpdate=!0,Kt(N,he,Ae),N.side=Ua,N.needsUpdate=!0,Kt(N,he,Ae),N.side=ci):Kt(N,he,Ae)}this.xr=It,this.getContext=function(){return W},this.getContextAttributes=function(){return W.getContextAttributes()},this.forceContextLoss=function(){let N=ne.get("WEBGL_lose_context");N&&N.loseContext()},this.forceContextRestore=function(){let N=ne.get("WEBGL_lose_context");N&&N.restoreContext()},this.getPixelRatio=function(){return Ee},this.setPixelRatio=function(N){N!==void 0&&(Ee=N,this.setSize(Be,pe,!1))},this.getSize=function(N){return N.set(Be,pe)},this.setSize=function(N,he,Ae=!0){It.isPresenting?_t("WebGLRenderer: Can't change size while VR device is presenting."):(Be=N,pe=he,t.width=Math.floor(N*Ee),t.height=Math.floor(he*Ee),Ae===!0&&(t.style.width=N+"px",t.style.height=he+"px"),V!==null&&V.setSize(t.width,t.height),this.setViewport(0,0,N,he))},this.getDrawingBufferSize=function(N){return N.set(Be*Ee,pe*Ee).floor()},this.setDrawingBufferSize=function(N,he,Ae){Be=N,pe=he,Ee=Ae,t.width=Math.floor(N*Ae),t.height=Math.floor(he*Ae),this.setViewport(0,0,N,he)},this.setEffects=function(N){if(x!==Ei){if(N){for(let he=0;he<N.length;he++)if(N[he].isOutputPass===!0){console.warn("THREE.WebGLRenderer: OutputPass is not needed in setEffects(). Tone mapping and color space conversion are applied automatically.");break}}V.setEffects(N||[])}else console.error("THREE.WebGLRenderer: setEffects() requires outputBufferType set to HalfFloatType or FloatType.")},this.getCurrentViewport=function(N){return N.copy(ue)},this.getViewport=function(N){return N.copy(Ke)},this.setViewport=function(N,he,Ae,Re){N.isVector4?Ke.set(N.x,N.y,N.z,N.w):Ke.set(N,he,Ae,Re),be.viewport(ue.copy(Ke).multiplyScalar(Ee).round())},this.getScissor=function(N){return N.copy(We)},this.setScissor=function(N,he,Ae,Re){N.isVector4?We.set(N.x,N.y,N.z,N.w):We.set(N,he,Ae,Re),be.scissor(ee.copy(We).multiplyScalar(Ee).round())},this.getScissorTest=function(){return D},this.setScissorTest=function(N){be.setScissorTest(D=N)},this.setOpaqueSort=function(N){Pe=N},this.setTransparentSort=function(N){Fe=N},this.getClearColor=function(N){return N.copy(Y.getClearColor())},this.setClearColor=function(){Y.setClearColor(...arguments)},this.getClearAlpha=function(){return Y.getClearAlpha()},this.setClearAlpha=function(){Y.setClearAlpha(...arguments)},this.clear=function(N=!0,he=!0,Ae=!0){let Re=0;if(N){let Ce=!1;if(Q!==null){let ke=Q.texture.format;Ce=u.has(ke)}if(Ce){let ke=Q.texture.type,Je=m.has(ke),nt=Y.getClearColor(),it=Y.getClearAlpha(),ft=nt.r,At=nt.g,Lt=nt.b;Je?(_[0]=ft,_[1]=At,_[2]=Lt,_[3]=it,W.clearBufferuiv(W.COLOR,0,_)):(S[0]=ft,S[1]=At,S[2]=Lt,S[3]=it,W.clearBufferiv(W.COLOR,0,S))}else Re|=W.COLOR_BUFFER_BIT}he&&(Re|=W.DEPTH_BUFFER_BIT),Ae&&(Re|=W.STENCIL_BUFFER_BIT,this.state.buffers.stencil.setMask(4294967295)),Re!==0&&W.clear(Re)},this.clearColor=function(){this.clear(!0,!1,!1)},this.clearDepth=function(){this.clear(!1,!0,!1)},this.clearStencil=function(){this.clear(!1,!1,!0)},this.dispose=function(){t.removeEventListener("webglcontextlost",ln,!1),t.removeEventListener("webglcontextrestored",pn,!1),t.removeEventListener("webglcontextcreationerror",Xe,!1),Y.dispose(),me.dispose(),j.dispose(),Se.dispose(),Ve.dispose(),ht.dispose(),Me.dispose(),ge.dispose(),je.dispose(),It.dispose(),It.removeEventListener("sessionstart",at),It.removeEventListener("sessionend",xt),Ie.stop()},this.renderBufferDirect=function(N,he,Ae,Re,Ce,ke){he===null&&(he=$);let Je=Ce.isMesh&&Ce.matrixWorld.determinant()<0,nt=(function(Ot,nn,cn,mt,St){nn.isScene!==!0&&(nn=$),Le.resetTextureUnits();let Qt=nn.fog,Zt=mt.isMeshStandardMaterial||mt.isMeshLambertMaterial||mt.isMeshPhongMaterial?nn.environment:null,Bi=Q===null?F.outputColorSpace:Q.isXRRenderTarget===!0?Q.texture.colorSpace:Ms,ls=mt.isMeshStandardMaterial||mt.isMeshLambertMaterial&&!mt.envMap||mt.isMeshPhongMaterial&&!mt.envMap,fn=Ve.get(mt.envMap||Zt,ls),Yi=mt.vertexColors===!0&&!!cn.attributes.color&&cn.attributes.color.itemSize===4,wi=!!cn.attributes.tangent&&(!!mt.normalMap||mt.anisotropy>0),zs=!!cn.morphAttributes.position,gn=!!cn.morphAttributes.normal,Wa=!!cn.morphAttributes.color,ks=ji;mt.toneMapped&&(Q!==null&&Q.isXRRenderTarget!==!0||(ks=F.toneMapping));let cr=cn.morphAttributes.position||cn.morphAttributes.normal||cn.morphAttributes.color,Nr=cr!==void 0?cr.length:0,yt=Se.get(mt),hi=A.state.lights;if(te===!0&&(X===!0||Ot!==ce)){let ei=Ot===ce&&mt.id===re;G.setState(mt,Ot,ei)}let jn=!1;mt.version===yt.__version?yt.needsLights&&yt.lightsStateVersion!==hi.state.version||yt.outputColorSpace!==Bi||St.isBatchedMesh&&yt.batching===!1?jn=!0:St.isBatchedMesh||yt.batching!==!0?St.isBatchedMesh&&yt.batchingColor===!0&&St.colorTexture===null||St.isBatchedMesh&&yt.batchingColor===!1&&St.colorTexture!==null||St.isInstancedMesh&&yt.instancing===!1?jn=!0:St.isInstancedMesh||yt.instancing!==!0?St.isSkinnedMesh&&yt.skinning===!1?jn=!0:St.isSkinnedMesh||yt.skinning!==!0?St.isInstancedMesh&&yt.instancingColor===!0&&St.instanceColor===null||St.isInstancedMesh&&yt.instancingColor===!1&&St.instanceColor!==null||St.isInstancedMesh&&yt.instancingMorph===!0&&St.morphTexture===null||St.isInstancedMesh&&yt.instancingMorph===!1&&St.morphTexture!==null||yt.envMap!==fn||mt.fog===!0&&yt.fog!==Qt?jn=!0:yt.numClippingPlanes===void 0||yt.numClippingPlanes===G.numPlanes&&yt.numIntersection===G.numIntersection?(yt.vertexAlphas!==Yi||yt.vertexTangents!==wi||yt.morphTargets!==zs||yt.morphNormals!==gn||yt.morphColors!==Wa||yt.toneMapping!==ks||yt.morphTargetsCount!==Nr)&&(jn=!0):jn=!0:jn=!0:jn=!0:jn=!0:(jn=!0,yt.__version=mt.version);let ui=yt.currentProgram;jn===!0&&(ui=Kt(mt,nn,St));let ja=!1,zi=!1,Hs=!1,hn=ui.getUniforms(),un=yt.uniforms;if(be.useProgram(ui.program)&&(ja=!0,zi=!0,Hs=!0),mt.id!==re&&(re=mt.id,zi=!0),ja||ce!==Ot){be.buffers.depth.getReversed()&&Ot.reversedDepth!==!0&&(Ot._reversedDepth=!0,Ot.updateProjectionMatrix()),hn.setValue(W,"projectionMatrix",Ot.projectionMatrix),hn.setValue(W,"viewMatrix",Ot.matrixWorldInverse);let ei=hn.map.cameraPosition;ei!==void 0&&ei.setValue(W,O.setFromMatrixPosition(Ot.matrixWorld)),ye.logarithmicDepthBuffer&&hn.setValue(W,"logDepthBufFC",2/(Math.log(Ot.far+1)/Math.LN2)),(mt.isMeshPhongMaterial||mt.isMeshToonMaterial||mt.isMeshLambertMaterial||mt.isMeshBasicMaterial||mt.isMeshStandardMaterial||mt.isShaderMaterial)&&hn.setValue(W,"isOrthographic",Ot.isOrthographicCamera===!0),ce!==Ot&&(ce=Ot,zi=!0,Hs=!0)}if(yt.needsLights&&(hi.state.directionalShadowMap.length>0&&hn.setValue(W,"directionalShadowMap",hi.state.directionalShadowMap,Le),hi.state.spotShadowMap.length>0&&hn.setValue(W,"spotShadowMap",hi.state.spotShadowMap,Le),hi.state.pointShadowMap.length>0&&hn.setValue(W,"pointShadowMap",hi.state.pointShadowMap,Le)),St.isSkinnedMesh){hn.setOptional(W,St,"bindMatrix"),hn.setOptional(W,St,"bindMatrixInverse");let ei=St.skeleton;ei&&(ei.boneTexture===null&&ei.computeBoneTexture(),hn.setValue(W,"boneTexture",ei.boneTexture,Le))}St.isBatchedMesh&&(hn.setOptional(W,St,"batchingTexture"),hn.setValue(W,"batchingTexture",St._matricesTexture,Le),hn.setOptional(W,St,"batchingIdTexture"),hn.setValue(W,"batchingIdTexture",St._indirectTexture,Le),hn.setOptional(W,St,"batchingColorTexture"),St._colorsTexture!==null&&hn.setValue(W,"batchingColorTexture",St._colorsTexture,Le));let Ai=cn.morphAttributes;Ai.position===void 0&&Ai.normal===void 0&&Ai.color===void 0||oe.update(St,cn,ui),(zi||yt.receiveShadow!==St.receiveShadow)&&(yt.receiveShadow=St.receiveShadow,hn.setValue(W,"receiveShadow",St.receiveShadow)),(mt.isMeshStandardMaterial||mt.isMeshLambertMaterial||mt.isMeshPhongMaterial)&&mt.envMap===null&&nn.environment!==null&&(un.envMapIntensity.value=nn.environmentIntensity),un.dfgLUT!==void 0&&(un.dfgLUT.value=(or===null&&(or=new Fo(Fv,16,16,za,Oi),or.name="DFG_LUT",or.minFilter=Bn,or.magFilter=Bn,or.wrapS=Jr,or.wrapT=Jr,or.generateMipmaps=!1,or.needsUpdate=!0),or)),zi&&(hn.setValue(W,"toneMappingExposure",F.toneMappingExposure),yt.needsLights&&(fi=Hs,(Xn=un).ambientLightColor.needsUpdate=fi,Xn.lightProbe.needsUpdate=fi,Xn.directionalLights.needsUpdate=fi,Xn.directionalLightShadows.needsUpdate=fi,Xn.pointLights.needsUpdate=fi,Xn.pointLightShadows.needsUpdate=fi,Xn.spotLights.needsUpdate=fi,Xn.spotLightShadows.needsUpdate=fi,Xn.rectAreaLights.needsUpdate=fi,Xn.hemisphereLights.needsUpdate=fi),Qt&&mt.fog===!0&&L.refreshFogUniforms(un,Qt),L.refreshMaterialUniforms(un,mt,Ee,pe,A.state.transmissionRenderTarget[Ot.id]),Ha.upload(W,T(yt),un,Le));var Xn,fi;if(mt.isShaderMaterial&&mt.uniformsNeedUpdate===!0&&(Ha.upload(W,T(yt),un,Le),mt.uniformsNeedUpdate=!1),mt.isSpriteMaterial&&hn.setValue(W,"center",St.center),hn.setValue(W,"modelViewMatrix",St.modelViewMatrix),hn.setValue(W,"normalMatrix",St.normalMatrix),hn.setValue(W,"modelMatrix",St.matrixWorld),mt.isShaderMaterial||mt.isRawShaderMaterial){let ei=mt.uniformsGroups;for(let cs=0,Nn=ei.length;cs<Nn;cs++){let Xa=ei[cs];ge.update(Xa,ui),ge.bind(Xa,ui)}}return ui})(N,he,Ae,Re,Ce);be.setMaterial(Re,Je);let it=Ae.index,ft=1;if(Re.wireframe===!0){if(it=tt.getWireframeAttribute(Ae),it===void 0)return;ft=2}let At=Ae.drawRange,Lt=Ae.attributes.position,pt=At.start*ft,Ht=(At.start+At.count)*ft;ke!==null&&(pt=Math.max(pt,ke.start*ft),Ht=Math.min(Ht,(ke.start+ke.count)*ft)),it!==null?(pt=Math.max(pt,0),Ht=Math.min(Ht,it.count)):Lt!=null&&(pt=Math.max(pt,0),Ht=Math.min(Ht,Lt.count));let mn=Ht-pt;if(mn<0||mn===1/0)return;let Ft;Me.setup(Ce,Re,nt,Ae,it);let Rt=Z;if(it!==null&&(Ft=et.get(it),Rt=Ue,Rt.setIndex(Ft)),Ce.isMesh)Re.wireframe===!0?(be.setLineWidth(Re.wireframeLinewidth*we()),Rt.setMode(W.LINES)):Rt.setMode(W.TRIANGLES);else if(Ce.isLine){let Ot=Re.linewidth;Ot===void 0&&(Ot=1),be.setLineWidth(Ot*we()),Ce.isLineSegments?Rt.setMode(W.LINES):Ce.isLineLoop?Rt.setMode(W.LINE_LOOP):Rt.setMode(W.LINE_STRIP)}else Ce.isPoints?Rt.setMode(W.POINTS):Ce.isSprite&&Rt.setMode(W.TRIANGLES);if(Ce.isBatchedMesh)if(Ce._multiDrawInstances!==null)Io("WebGLRenderer: renderMultiDrawInstances has been deprecated and will be removed in r184. Append to renderMultiDraw arguments and use indirection."),Rt.renderMultiDrawInstances(Ce._multiDrawStarts,Ce._multiDrawCounts,Ce._multiDrawCount,Ce._multiDrawInstances);else if(ne.get("WEBGL_multi_draw"))Rt.renderMultiDraw(Ce._multiDrawStarts,Ce._multiDrawCounts,Ce._multiDrawCount);else{let Ot=Ce._multiDrawStarts,nn=Ce._multiDrawCounts,cn=Ce._multiDrawCount,mt=it?et.get(it).bytesPerElement:1,St=Se.get(Re).currentProgram.getUniforms();for(let Qt=0;Qt<cn;Qt++)St.setValue(W,"_gl_DrawID",Qt),Rt.render(Ot[Qt]/mt,nn[Qt])}else if(Ce.isInstancedMesh)Rt.renderInstances(pt,mn,Ce.count);else if(Ae.isInstancedBufferGeometry){let Ot=Ae._maxInstanceCount!==void 0?Ae._maxInstanceCount:1/0,nn=Math.min(Ae.instanceCount,Ot);Rt.renderInstances(pt,mn,nn)}else Rt.render(pt,mn)},this.compile=function(N,he,Ae=null){Ae===null&&(Ae=N),A=j.get(Ae),A.init(he),z.push(A),Ae.traverseVisible(function(Ce){Ce.isLight&&Ce.layers.test(he.layers)&&(A.pushLight(Ce),Ce.castShadow&&A.pushShadow(Ce))}),N!==Ae&&N.traverseVisible(function(Ce){Ce.isLight&&Ce.layers.test(he.layers)&&(A.pushLight(Ce),Ce.castShadow&&A.pushShadow(Ce))}),A.setupLights();let Re=new Set;return N.traverse(function(Ce){if(!(Ce.isMesh||Ce.isPoints||Ce.isLine||Ce.isSprite))return;let ke=Ce.material;if(ke)if(Array.isArray(ke))for(let Je=0;Je<ke.length;Je++){let nt=ke[Je];de(nt,Ae,Ce),Re.add(nt)}else de(ke,Ae,Ce),Re.add(ke)}),A=z.pop(),Re},this.compileAsync=function(N,he,Ae=null){let Re=this.compile(N,he,Ae);return new Promise(Ce=>{function ke(){Re.forEach(function(Je){Se.get(Je).currentProgram.isReady()&&Re.delete(Je)}),Re.size!==0?setTimeout(ke,10):Ce(N)}ne.get("KHR_parallel_shader_compile")!==null?ke():setTimeout(ke,10)})};let He=null;function at(){Ie.stop()}function xt(){Ie.start()}let Ie=new E0;function Qe(N,he,Ae,Re){if(N.visible===!1)return;if(N.layers.test(he.layers)){if(N.isGroup)Ae=N.renderOrder;else if(N.isLOD)N.autoUpdate===!0&&N.update(he);else if(N.isLight)A.pushLight(N),N.castShadow&&A.pushShadow(N);else if(N.isSprite){if(!N.frustumCulled||I.intersectsSprite(N)){Re&&K.setFromMatrixPosition(N.matrixWorld).applyMatrix4(R);let ke=ht.update(N),Je=N.material;Je.visible&&w.push(N,ke,Je,Ae,K.z,null)}}else if((N.isMesh||N.isLine||N.isPoints)&&(!N.frustumCulled||I.intersectsObject(N))){let ke=ht.update(N),Je=N.material;if(Re&&(N.boundingSphere!==void 0?(N.boundingSphere===null&&N.computeBoundingSphere(),K.copy(N.boundingSphere.center)):(ke.boundingSphere===null&&ke.computeBoundingSphere(),K.copy(ke.boundingSphere.center)),K.applyMatrix4(N.matrixWorld).applyMatrix4(R)),Array.isArray(Je)){let nt=ke.groups;for(let it=0,ft=nt.length;it<ft;it++){let At=nt[it],Lt=Je[At.materialIndex];Lt&&Lt.visible&&w.push(N,ke,Lt,Ae,K.z,At)}}else Je.visible&&w.push(N,ke,Je,Ae,K.z,null)}}let Ce=N.children;for(let ke=0,Je=Ce.length;ke<Je;ke++)Qe(Ce[ke],he,Ae,Re)}function ot(N,he,Ae,Re){let{opaque:Ce,transmissive:ke,transparent:Je}=N;A.setupLightsView(Ae),te===!0&&G.setGlobalState(F.clippingPlanes,Ae),Re&&be.viewport(ue.copy(Re)),Ce.length>0&&Ct(Ce,he,Ae),ke.length>0&&Ct(ke,he,Ae),Je.length>0&&Ct(Je,he,Ae),be.buffers.depth.setTest(!0),be.buffers.depth.setMask(!0),be.buffers.color.setMask(!0),be.setPolygonOffset(!1)}function qt(N,he,Ae,Re){if((Ae.isScene===!0?Ae.overrideMaterial:null)!==null)return;if(A.state.transmissionRenderTarget[Re.id]===void 0){let Lt=ne.has("EXT_color_buffer_half_float")||ne.has("EXT_color_buffer_float");A.state.transmissionRenderTarget[Re.id]=new Gn(1,1,{generateMipmaps:!0,type:Lt?Oi:Ei,minFilter:Is,samples:ye.samples,stencilBuffer:s,resolveDepthBuffer:!1,resolveStencilBuffer:!1,colorSpace:Xt.workingColorSpace})}let Ce=A.state.transmissionRenderTarget[Re.id],ke=Re.viewport||ue;Ce.setSize(ke.z*F.transmissionResolutionScale,ke.w*F.transmissionResolutionScale);let Je=F.getRenderTarget(),nt=F.getActiveCubeFace(),it=F.getActiveMipmapLevel();F.setRenderTarget(Ce),F.getClearColor(_e),ze=F.getClearAlpha(),ze<1&&F.setClearColor(16777215,.5),F.clear(),Te&&Y.render(Ae);let ft=F.toneMapping;F.toneMapping=ji;let At=Re.viewport;if(Re.viewport!==void 0&&(Re.viewport=void 0),A.setupLightsView(Re),te===!0&&G.setGlobalState(F.clippingPlanes,Re),Ct(N,Ae,Re),Le.updateMultisampleRenderTarget(Ce),Le.updateRenderTargetMipmap(Ce),ne.has("WEBGL_multisampled_render_to_texture")===!1){let Lt=!1;for(let pt=0,Ht=he.length;pt<Ht;pt++){let mn=he[pt],{object:Ft,geometry:Rt,material:Ot,group:nn}=mn;if(Ot.side===ci&&Ft.layers.test(Re.layers)){let cn=Ot.side;Ot.side=di,Ot.needsUpdate=!0,Pt(Ft,Ae,Re,Rt,Ot,nn),Ot.side=cn,Ot.needsUpdate=!0,Lt=!0}}Lt===!0&&(Le.updateMultisampleRenderTarget(Ce),Le.updateRenderTargetMipmap(Ce))}F.setRenderTarget(Je,nt,it),F.setClearColor(_e,ze),At!==void 0&&(Re.viewport=At),F.toneMapping=ft}function Ct(N,he,Ae){let Re=he.isScene===!0?he.overrideMaterial:null;for(let Ce=0,ke=N.length;Ce<ke;Ce++){let Je=N[Ce],{object:nt,geometry:it,group:ft}=Je,At=Je.material;At.allowOverride===!0&&Re!==null&&(At=Re),nt.layers.test(Ae.layers)&&Pt(nt,he,Ae,it,At,ft)}}function Pt(N,he,Ae,Re,Ce,ke){N.onBeforeRender(F,he,Ae,Re,Ce,ke),N.modelViewMatrix.multiplyMatrices(Ae.matrixWorldInverse,N.matrixWorld),N.normalMatrix.getNormalMatrix(N.modelViewMatrix),Ce.onBeforeRender(F,he,Ae,Re,N,ke),Ce.transparent===!0&&Ce.side===ci&&Ce.forceSinglePass===!1?(Ce.side=di,Ce.needsUpdate=!0,F.renderBufferDirect(Ae,he,Re,Ce,N,ke),Ce.side=Ua,Ce.needsUpdate=!0,F.renderBufferDirect(Ae,he,Re,Ce,N,ke),Ce.side=ci):F.renderBufferDirect(Ae,he,Re,Ce,N,ke),N.onAfterRender(F,he,Ae,Re,Ce,ke)}function Kt(N,he,Ae){he.isScene!==!0&&(he=$);let Re=Se.get(N),Ce=A.state.lights,ke=A.state.shadowsArray,Je=Ce.state.version,nt=je.getParameters(N,Ce.state,ke,he,Ae),it=je.getProgramCacheKey(nt),ft=Re.programs;Re.environment=N.isMeshStandardMaterial||N.isMeshLambertMaterial||N.isMeshPhongMaterial?he.environment:null,Re.fog=he.fog;let At=N.isMeshStandardMaterial||N.isMeshLambertMaterial&&!N.envMap||N.isMeshPhongMaterial&&!N.envMap;Re.envMap=Ve.get(N.envMap||Re.environment,At),Re.envMapRotation=Re.environment!==null&&N.envMap===null?he.environmentRotation:N.envMapRotation,ft===void 0&&(N.addEventListener("dispose",$e),ft=new Map,Re.programs=ft);let Lt=ft.get(it);if(Lt!==void 0){if(Re.currentProgram===Lt&&Re.lightsStateVersion===Je)return dt(N,nt),Lt}else nt.uniforms=je.getUniforms(N),N.onBeforeCompile(nt,F),Lt=je.acquireProgram(nt,it),ft.set(it,Lt),Re.uniforms=nt.uniforms;let pt=Re.uniforms;return(N.isShaderMaterial||N.isRawShaderMaterial)&&N.clipping!==!0||(pt.clippingPlanes=G.uniform),dt(N,nt),Re.needsLights=(function(Ht){return Ht.isMeshLambertMaterial||Ht.isMeshToonMaterial||Ht.isMeshPhongMaterial||Ht.isMeshStandardMaterial||Ht.isShadowMaterial||Ht.isShaderMaterial&&Ht.lights===!0})(N),Re.lightsStateVersion=Je,Re.needsLights&&(pt.ambientLightColor.value=Ce.state.ambient,pt.lightProbe.value=Ce.state.probe,pt.directionalLights.value=Ce.state.directional,pt.directionalLightShadows.value=Ce.state.directionalShadow,pt.spotLights.value=Ce.state.spot,pt.spotLightShadows.value=Ce.state.spotShadow,pt.rectAreaLights.value=Ce.state.rectArea,pt.ltc_1.value=Ce.state.rectAreaLTC1,pt.ltc_2.value=Ce.state.rectAreaLTC2,pt.pointLights.value=Ce.state.point,pt.pointLightShadows.value=Ce.state.pointShadow,pt.hemisphereLights.value=Ce.state.hemi,pt.directionalShadowMatrix.value=Ce.state.directionalShadowMatrix,pt.spotLightMatrix.value=Ce.state.spotLightMatrix,pt.spotLightMap.value=Ce.state.spotLightMap,pt.pointShadowMatrix.value=Ce.state.pointShadowMatrix),Re.currentProgram=Lt,Re.uniformsList=null,Lt}function T(N){if(N.uniformsList===null){let he=N.currentProgram.getUniforms();N.uniformsList=Ha.seqWithValue(he.seq,N.uniforms)}return N.uniformsList}function dt(N,he){let Ae=Se.get(N);Ae.outputColorSpace=he.outputColorSpace,Ae.batching=he.batching,Ae.batchingColor=he.batchingColor,Ae.instancing=he.instancing,Ae.instancingColor=he.instancingColor,Ae.instancingMorph=he.instancingMorph,Ae.skinning=he.skinning,Ae.morphTargets=he.morphTargets,Ae.morphNormals=he.morphNormals,Ae.morphColors=he.morphColors,Ae.morphTargetsCount=he.morphTargetsCount,Ae.numClippingPlanes=he.numClippingPlanes,Ae.numIntersection=he.numClipIntersection,Ae.vertexAlphas=he.vertexAlphas,Ae.vertexTangents=he.vertexTangents,Ae.toneMapping=he.toneMapping}Ie.setAnimationLoop(function(N){He&&He(N)}),typeof self<"u"&&Ie.setContext(self),this.setAnimationLoop=function(N){He=N,It.setAnimationLoop(N),N===null?Ie.stop():Ie.start()},It.addEventListener("sessionstart",at),It.addEventListener("sessionend",xt),this.render=function(N,he){if(he!==void 0&&he.isCamera!==!0)return void bt("WebGLRenderer.render: camera is not an instance of THREE.Camera.");if(J===!0)return;let Ae=It.enabled===!0&&It.isPresenting===!0,Re=V!==null&&(Q===null||Ae)&&V.begin(F,Q);if(N.matrixWorldAutoUpdate===!0&&N.updateMatrixWorld(),he.parent===null&&he.matrixWorldAutoUpdate===!0&&he.updateMatrixWorld(),It.enabled!==!0||It.isPresenting!==!0||V!==null&&V.isCompositing()!==!1||(It.cameraAutoUpdate===!0&&It.updateCamera(he),he=It.getCamera()),N.isScene===!0&&N.onBeforeRender(F,N,he,Q),A=j.get(N,z.length),A.init(he),z.push(A),R.multiplyMatrices(he.projectionMatrix,he.matrixWorldInverse),I.setFromProjectionMatrix(R,Ir,he.reversedDepth),X=this.localClippingEnabled,te=G.init(this.clippingPlanes,X),w=me.get(N,C.length),w.init(),C.push(w),It.enabled===!0&&It.isPresenting===!0){let ke=F.xr.getDepthSensingMesh();ke!==null&&Qe(ke,he,-1/0,F.sortObjects)}Qe(N,he,0,F.sortObjects),w.finish(),F.sortObjects===!0&&w.sort(Pe,Fe),Te=It.enabled===!1||It.isPresenting===!1||It.hasDepthSensing()===!1,Te&&Y.addToRenderList(w,N),this.info.render.frame++,te===!0&&G.beginShadows();let Ce=A.state.shadowsArray;if(q.render(Ce,N,he),te===!0&&G.endShadows(),this.info.autoReset===!0&&this.info.reset(),(Re&&V.hasRenderPass())===!1){let ke=w.opaque,Je=w.transmissive;if(A.setupLights(),he.isArrayCamera){let nt=he.cameras;if(Je.length>0)for(let it=0,ft=nt.length;it<ft;it++)qt(ke,Je,N,nt[it]);Te&&Y.render(N);for(let it=0,ft=nt.length;it<ft;it++){let At=nt[it];ot(w,N,At,At.viewport)}}else Je.length>0&&qt(ke,Je,N,he),Te&&Y.render(N),ot(w,N,he)}Q!==null&&ie===0&&(Le.updateMultisampleRenderTarget(Q),Le.updateRenderTargetMipmap(Q)),Re&&V.end(F),N.isScene===!0&&N.onAfterRender(F,N,he),Me.resetDefaultState(),re=-1,ce=null,z.pop(),z.length>0?(A=z[z.length-1],te===!0&&G.setGlobalState(F.clippingPlanes,A.state.camera)):A=null,C.pop(),w=C.length>0?C[C.length-1]:null},this.getActiveCubeFace=function(){return ae},this.getActiveMipmapLevel=function(){return ie},this.getRenderTarget=function(){return Q},this.setRenderTargetTextures=function(N,he,Ae){let Re=Se.get(N);Re.__autoAllocateDepthBuffer=N.resolveDepthBuffer===!1,Re.__autoAllocateDepthBuffer===!1&&(Re.__useRenderToTexture=!1),Se.get(N.texture).__webglTexture=he,Se.get(N.depthTexture).__webglTexture=Re.__autoAllocateDepthBuffer?void 0:Ae,Re.__hasExternalTextures=!0},this.setRenderTargetFramebuffer=function(N,he){let Ae=Se.get(N);Ae.__webglFramebuffer=he,Ae.__useDefaultFramebuffer=he===void 0};let Et=W.createFramebuffer();this.setRenderTarget=function(N,he=0,Ae=0){Q=N,ae=he,ie=Ae;let Re=null,Ce=!1,ke=!1;if(N){let Je=Se.get(N);if(Je.__useDefaultFramebuffer!==void 0)return be.bindFramebuffer(W.FRAMEBUFFER,Je.__webglFramebuffer),ue.copy(N.viewport),ee.copy(N.scissor),ve=N.scissorTest,be.viewport(ue),be.scissor(ee),be.setScissorTest(ve),void(re=-1);if(Je.__webglFramebuffer===void 0)Le.setupRenderTarget(N);else if(Je.__hasExternalTextures)Le.rebindTextures(N,Se.get(N.texture).__webglTexture,Se.get(N.depthTexture).__webglTexture);else if(N.depthBuffer){let ft=N.depthTexture;if(Je.__boundDepthTexture!==ft){if(ft!==null&&Se.has(ft)&&(N.width!==ft.image.width||N.height!==ft.image.height))throw new Error("WebGLRenderTarget: Attached DepthTexture is initialized to the incorrect size.");Le.setupDepthRenderbuffer(N)}}let nt=N.texture;(nt.isData3DTexture||nt.isDataArrayTexture||nt.isCompressedArrayTexture)&&(ke=!0);let it=Se.get(N).__webglFramebuffer;N.isWebGLCubeRenderTarget?(Re=Array.isArray(it[he])?it[he][Ae]:it[he],Ce=!0):Re=N.samples>0&&Le.useMultisampledRTT(N)===!1?Se.get(N).__webglMultisampledFramebuffer:Array.isArray(it)?it[Ae]:it,ue.copy(N.viewport),ee.copy(N.scissor),ve=N.scissorTest}else ue.copy(Ke).multiplyScalar(Ee).floor(),ee.copy(We).multiplyScalar(Ee).floor(),ve=D;if(Ae!==0&&(Re=Et),be.bindFramebuffer(W.FRAMEBUFFER,Re)&&be.drawBuffers(N,Re),be.viewport(ue),be.scissor(ee),be.setScissorTest(ve),Ce){let Je=Se.get(N.texture);W.framebufferTexture2D(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_CUBE_MAP_POSITIVE_X+he,Je.__webglTexture,Ae)}else if(ke){let Je=he;for(let nt=0;nt<N.textures.length;nt++){let it=Se.get(N.textures[nt]);W.framebufferTextureLayer(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0+nt,it.__webglTexture,Ae,Je)}}else if(N!==null&&Ae!==0){let Je=Se.get(N.texture);W.framebufferTexture2D(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,Je.__webglTexture,Ae)}re=-1},this.readRenderTargetPixels=function(N,he,Ae,Re,Ce,ke,Je,nt=0){if(!N||!N.isWebGLRenderTarget)return void bt("WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let it=Se.get(N).__webglFramebuffer;if(N.isWebGLCubeRenderTarget&&Je!==void 0&&(it=it[Je]),it){be.bindFramebuffer(W.FRAMEBUFFER,it);try{let ft=N.textures[nt],At=ft.format,Lt=ft.type;if(N.textures.length>1&&W.readBuffer(W.COLOR_ATTACHMENT0+nt),!ye.textureFormatReadable(At))return void bt("WebGLRenderer.readRenderTargetPixels: renderTarget is not in RGBA or implementation defined format.");if(!ye.textureTypeReadable(Lt))return void bt("WebGLRenderer.readRenderTargetPixels: renderTarget is not in UnsignedByteType or implementation defined type.");he>=0&&he<=N.width-Re&&Ae>=0&&Ae<=N.height-Ce&&W.readPixels(he,Ae,Re,Ce,De.convert(At),De.convert(Lt),ke)}finally{let ft=Q!==null?Se.get(Q).__webglFramebuffer:null;be.bindFramebuffer(W.FRAMEBUFFER,ft)}}},this.readRenderTargetPixelsAsync=async function(N,he,Ae,Re,Ce,ke,Je,nt=0){if(!N||!N.isWebGLRenderTarget)throw new Error("THREE.WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let it=Se.get(N).__webglFramebuffer;if(N.isWebGLCubeRenderTarget&&Je!==void 0&&(it=it[Je]),it){if(he>=0&&he<=N.width-Re&&Ae>=0&&Ae<=N.height-Ce){be.bindFramebuffer(W.FRAMEBUFFER,it);let ft=N.textures[nt],At=ft.format,Lt=ft.type;if(N.textures.length>1&&W.readBuffer(W.COLOR_ATTACHMENT0+nt),!ye.textureFormatReadable(At))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in RGBA or implementation defined format.");if(!ye.textureTypeReadable(Lt))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in UnsignedByteType or implementation defined type.");let pt=W.createBuffer();W.bindBuffer(W.PIXEL_PACK_BUFFER,pt),W.bufferData(W.PIXEL_PACK_BUFFER,ke.byteLength,W.STREAM_READ),W.readPixels(he,Ae,Re,Ce,De.convert(At),De.convert(Lt),0);let Ht=Q!==null?Se.get(Q).__webglFramebuffer:null;be.bindFramebuffer(W.FRAMEBUFFER,Ht);let mn=W.fenceSync(W.SYNC_GPU_COMMANDS_COMPLETE,0);return W.flush(),await Ym(W,mn,4),W.bindBuffer(W.PIXEL_PACK_BUFFER,pt),W.getBufferSubData(W.PIXEL_PACK_BUFFER,0,ke),W.deleteBuffer(pt),W.deleteSync(mn),ke}throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: requested read bounds are out of range.")}},this.copyFramebufferToTexture=function(N,he=null,Ae=0){let Re=Math.pow(2,-Ae),Ce=Math.floor(N.image.width*Re),ke=Math.floor(N.image.height*Re),Je=he!==null?he.x:0,nt=he!==null?he.y:0;Le.setTexture2D(N,0),W.copyTexSubImage2D(W.TEXTURE_2D,Ae,0,0,Je,nt,Ce,ke),be.unbindTexture()};let yn=W.createFramebuffer(),Ti=W.createFramebuffer();this.copyTextureToTexture=function(N,he,Ae=null,Re=null,Ce=0,ke=0){let Je,nt,it,ft,At,Lt,pt,Ht,mn,Ft=N.isCompressedTexture?N.mipmaps[ke]:N.image;if(Ae!==null)Je=Ae.max.x-Ae.min.x,nt=Ae.max.y-Ae.min.y,it=Ae.isBox3?Ae.max.z-Ae.min.z:1,ft=Ae.min.x,At=Ae.min.y,Lt=Ae.isBox3?Ae.min.z:0;else{let fn=Math.pow(2,-Ce);Je=Math.floor(Ft.width*fn),nt=Math.floor(Ft.height*fn),it=N.isDataArrayTexture?Ft.depth:N.isData3DTexture?Math.floor(Ft.depth*fn):1,ft=0,At=0,Lt=0}Re!==null?(pt=Re.x,Ht=Re.y,mn=Re.z):(pt=0,Ht=0,mn=0);let Rt=De.convert(he.format),Ot=De.convert(he.type),nn;he.isData3DTexture?(Le.setTexture3D(he,0),nn=W.TEXTURE_3D):he.isDataArrayTexture||he.isCompressedArrayTexture?(Le.setTexture2DArray(he,0),nn=W.TEXTURE_2D_ARRAY):(Le.setTexture2D(he,0),nn=W.TEXTURE_2D),W.pixelStorei(W.UNPACK_FLIP_Y_WEBGL,he.flipY),W.pixelStorei(W.UNPACK_PREMULTIPLY_ALPHA_WEBGL,he.premultiplyAlpha),W.pixelStorei(W.UNPACK_ALIGNMENT,he.unpackAlignment);let cn=W.getParameter(W.UNPACK_ROW_LENGTH),mt=W.getParameter(W.UNPACK_IMAGE_HEIGHT),St=W.getParameter(W.UNPACK_SKIP_PIXELS),Qt=W.getParameter(W.UNPACK_SKIP_ROWS),Zt=W.getParameter(W.UNPACK_SKIP_IMAGES);W.pixelStorei(W.UNPACK_ROW_LENGTH,Ft.width),W.pixelStorei(W.UNPACK_IMAGE_HEIGHT,Ft.height),W.pixelStorei(W.UNPACK_SKIP_PIXELS,ft),W.pixelStorei(W.UNPACK_SKIP_ROWS,At),W.pixelStorei(W.UNPACK_SKIP_IMAGES,Lt);let Bi=N.isDataArrayTexture||N.isData3DTexture,ls=he.isDataArrayTexture||he.isData3DTexture;if(N.isDepthTexture){let fn=Se.get(N),Yi=Se.get(he),wi=Se.get(fn.__renderTarget),zs=Se.get(Yi.__renderTarget);be.bindFramebuffer(W.READ_FRAMEBUFFER,wi.__webglFramebuffer),be.bindFramebuffer(W.DRAW_FRAMEBUFFER,zs.__webglFramebuffer);for(let gn=0;gn<it;gn++)Bi&&(W.framebufferTextureLayer(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,Se.get(N).__webglTexture,Ce,Lt+gn),W.framebufferTextureLayer(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,Se.get(he).__webglTexture,ke,mn+gn)),W.blitFramebuffer(ft,At,Je,nt,pt,Ht,Je,nt,W.DEPTH_BUFFER_BIT,W.NEAREST);be.bindFramebuffer(W.READ_FRAMEBUFFER,null),be.bindFramebuffer(W.DRAW_FRAMEBUFFER,null)}else if(Ce!==0||N.isRenderTargetTexture||Se.has(N)){let fn=Se.get(N),Yi=Se.get(he);be.bindFramebuffer(W.READ_FRAMEBUFFER,yn),be.bindFramebuffer(W.DRAW_FRAMEBUFFER,Ti);for(let wi=0;wi<it;wi++)Bi?W.framebufferTextureLayer(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,fn.__webglTexture,Ce,Lt+wi):W.framebufferTexture2D(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,fn.__webglTexture,Ce),ls?W.framebufferTextureLayer(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,Yi.__webglTexture,ke,mn+wi):W.framebufferTexture2D(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,Yi.__webglTexture,ke),Ce!==0?W.blitFramebuffer(ft,At,Je,nt,pt,Ht,Je,nt,W.COLOR_BUFFER_BIT,W.NEAREST):ls?W.copyTexSubImage3D(nn,ke,pt,Ht,mn+wi,ft,At,Je,nt):W.copyTexSubImage2D(nn,ke,pt,Ht,ft,At,Je,nt);be.bindFramebuffer(W.READ_FRAMEBUFFER,null),be.bindFramebuffer(W.DRAW_FRAMEBUFFER,null)}else ls?N.isDataTexture||N.isData3DTexture?W.texSubImage3D(nn,ke,pt,Ht,mn,Je,nt,it,Rt,Ot,Ft.data):he.isCompressedArrayTexture?W.compressedTexSubImage3D(nn,ke,pt,Ht,mn,Je,nt,it,Rt,Ft.data):W.texSubImage3D(nn,ke,pt,Ht,mn,Je,nt,it,Rt,Ot,Ft):N.isDataTexture?W.texSubImage2D(W.TEXTURE_2D,ke,pt,Ht,Je,nt,Rt,Ot,Ft.data):N.isCompressedTexture?W.compressedTexSubImage2D(W.TEXTURE_2D,ke,pt,Ht,Ft.width,Ft.height,Rt,Ft.data):W.texSubImage2D(W.TEXTURE_2D,ke,pt,Ht,Je,nt,Rt,Ot,Ft);W.pixelStorei(W.UNPACK_ROW_LENGTH,cn),W.pixelStorei(W.UNPACK_IMAGE_HEIGHT,mt),W.pixelStorei(W.UNPACK_SKIP_PIXELS,St),W.pixelStorei(W.UNPACK_SKIP_ROWS,Qt),W.pixelStorei(W.UNPACK_SKIP_IMAGES,Zt),ke===0&&he.generateMipmaps&&W.generateMipmap(nn),be.unbindTexture()},this.initRenderTarget=function(N){Se.get(N).__webglFramebuffer===void 0&&Le.setupRenderTarget(N)},this.initTexture=function(N){N.isCubeTexture?Le.setTextureCube(N,0):N.isData3DTexture?Le.setTexture3D(N,0):N.isDataArrayTexture||N.isCompressedArrayTexture?Le.setTexture2DArray(N,0):Le.setTexture2D(N,0),be.unbindTexture()},this.resetState=function(){ae=0,ie=0,Q=null,be.reset(),Me.reset()},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}get coordinateSystem(){return Ir}get outputColorSpace(){return this._outputColorSpace}set outputColorSpace(e){this._outputColorSpace=e;let t=this.getContext();t.drawingBufferColorSpace=Xt._getDrawingBufferColorSpace(e),t.unpackColorSpace=Xt._getUnpackColorSpace()}};var R0={type:"change"},Up={type:"start"},I0={type:"end"},Bh=new rr,P0=new Hn,Ov=Math.cos(70*ct.DEG2RAD),Un=new P,pi=2*Math.PI,rn={NONE:-1,ROTATE:0,DOLLY:1,PAN:2,TOUCH_ROTATE:3,TOUCH_PAN:4,TOUCH_DOLLY_PAN:5,TOUCH_DOLLY_ROTATE:6},Dp=1e-6,zh=class extends rl{constructor(e,t=null){super(e,t),this.state=rn.NONE,this.target=new P,this.cursor=new P,this.minDistance=0,this.maxDistance=1/0,this.minZoom=0,this.maxZoom=1/0,this.minTargetRadius=0,this.maxTargetRadius=1/0,this.minPolarAngle=0,this.maxPolarAngle=Math.PI,this.minAzimuthAngle=-1/0,this.maxAzimuthAngle=1/0,this.enableDamping=!1,this.dampingFactor=.05,this.enableZoom=!0,this.zoomSpeed=1,this.enableRotate=!0,this.rotateSpeed=1,this.keyRotateSpeed=1,this.enablePan=!0,this.panSpeed=1,this.screenSpacePanning=!0,this.keyPanSpeed=7,this.zoomToCursor=!1,this.autoRotate=!1,this.autoRotateSpeed=2,this.keys={LEFT:"ArrowLeft",UP:"ArrowUp",RIGHT:"ArrowRight",BOTTOM:"ArrowDown"},this.mouseButtons={LEFT:rs.ROTATE,MIDDLE:rs.DOLLY,RIGHT:rs.PAN},this.touches={ONE:ss.ROTATE,TWO:ss.DOLLY_PAN},this.target0=this.target.clone(),this.position0=this.object.position.clone(),this.zoom0=this.object.zoom,this._cursorStyle="auto",this._domElementKeyEvents=null,this._lastPosition=new P,this._lastQuaternion=new _n,this._lastTargetPosition=new P,this._quat=new _n().setFromUnitVectors(e.up,new P(0,1,0)),this._quatInverse=this._quat.clone().invert(),this._spherical=new La,this._sphericalDelta=new La,this._scale=1,this._panOffset=new P,this._rotateStart=new Ne,this._rotateEnd=new Ne,this._rotateDelta=new Ne,this._panStart=new Ne,this._panEnd=new Ne,this._panDelta=new Ne,this._dollyStart=new Ne,this._dollyEnd=new Ne,this._dollyDelta=new Ne,this._dollyDirection=new P,this._mouse=new Ne,this._performCursorZoom=!1,this._pointers=[],this._pointerPositions={},this._controlActive=!1,this._onPointerMove=zv.bind(this),this._onPointerDown=Bv.bind(this),this._onPointerUp=kv.bind(this),this._onContextMenu=qv.bind(this),this._onMouseWheel=Vv.bind(this),this._onKeyDown=Wv.bind(this),this._onTouchStart=jv.bind(this),this._onTouchMove=Xv.bind(this),this._onMouseDown=Hv.bind(this),this._onMouseMove=Gv.bind(this),this._interceptControlDown=Yv.bind(this),this._interceptControlUp=Zv.bind(this),this.domElement!==null&&this.connect(this.domElement),this.update()}set cursorStyle(e){this._cursorStyle=e,e==="grab"?this.domElement.style.cursor="grab":this.domElement.style.cursor="auto"}get cursorStyle(){return this._cursorStyle}connect(e){super.connect(e),this.domElement.addEventListener("pointerdown",this._onPointerDown),this.domElement.addEventListener("pointercancel",this._onPointerUp),this.domElement.addEventListener("contextmenu",this._onContextMenu),this.domElement.addEventListener("wheel",this._onMouseWheel,{passive:!1}),this.domElement.getRootNode().addEventListener("keydown",this._interceptControlDown,{passive:!0,capture:!0}),this.domElement.style.touchAction="none"}disconnect(){this.domElement.removeEventListener("pointerdown",this._onPointerDown),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.domElement.removeEventListener("pointercancel",this._onPointerUp),this.domElement.removeEventListener("wheel",this._onMouseWheel),this.domElement.removeEventListener("contextmenu",this._onContextMenu),this.stopListenToKeyEvents(),this.domElement.getRootNode().removeEventListener("keydown",this._interceptControlDown,{capture:!0}),this.domElement.style.touchAction="auto"}dispose(){this.disconnect()}getPolarAngle(){return this._spherical.phi}getAzimuthalAngle(){return this._spherical.theta}getDistance(){return this.object.position.distanceTo(this.target)}listenToKeyEvents(e){e.addEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=e}stopListenToKeyEvents(){this._domElementKeyEvents!==null&&(this._domElementKeyEvents.removeEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=null)}saveState(){this.target0.copy(this.target),this.position0.copy(this.object.position),this.zoom0=this.object.zoom}reset(){this.target.copy(this.target0),this.object.position.copy(this.position0),this.object.zoom=this.zoom0,this.object.updateProjectionMatrix(),this.dispatchEvent(R0),this.update(),this.state=rn.NONE}pan(e,t){this._pan(e,t),this.update()}dollyIn(e){this._dollyIn(e),this.update()}dollyOut(e){this._dollyOut(e),this.update()}rotateLeft(e){this._rotateLeft(e),this.update()}rotateUp(e){this._rotateUp(e),this.update()}update(e=null){let t=this.object.position;Un.copy(t).sub(this.target),Un.applyQuaternion(this._quat),this._spherical.setFromVector3(Un),this.autoRotate&&this.state===rn.NONE&&this._rotateLeft(this._getAutoRotationAngle(e)),this.enableDamping?(this._spherical.theta+=this._sphericalDelta.theta*this.dampingFactor,this._spherical.phi+=this._sphericalDelta.phi*this.dampingFactor):(this._spherical.theta+=this._sphericalDelta.theta,this._spherical.phi+=this._sphericalDelta.phi);let n=this.minAzimuthAngle,i=this.maxAzimuthAngle;isFinite(n)&&isFinite(i)&&(n<-Math.PI?n+=pi:n>Math.PI&&(n-=pi),i<-Math.PI?i+=pi:i>Math.PI&&(i-=pi),n<=i?this._spherical.theta=Math.max(n,Math.min(i,this._spherical.theta)):this._spherical.theta=this._spherical.theta>(n+i)/2?Math.max(n,this._spherical.theta):Math.min(i,this._spherical.theta)),this._spherical.phi=Math.max(this.minPolarAngle,Math.min(this.maxPolarAngle,this._spherical.phi)),this._spherical.makeSafe(),this.enableDamping===!0?this.target.addScaledVector(this._panOffset,this.dampingFactor):this.target.add(this._panOffset),this.target.sub(this.cursor),this.target.clampLength(this.minTargetRadius,this.maxTargetRadius),this.target.add(this.cursor);let s=!1;if(this.zoomToCursor&&this._performCursorZoom||this.object.isOrthographicCamera)this._spherical.radius=this._clampDistance(this._spherical.radius);else{let a=this._spherical.radius;this._spherical.radius=this._clampDistance(this._spherical.radius*this._scale),s=a!=this._spherical.radius}if(Un.setFromSpherical(this._spherical),Un.applyQuaternion(this._quatInverse),t.copy(this.target).add(Un),this.object.lookAt(this.target),this.enableDamping===!0?(this._sphericalDelta.theta*=1-this.dampingFactor,this._sphericalDelta.phi*=1-this.dampingFactor,this._panOffset.multiplyScalar(1-this.dampingFactor)):(this._sphericalDelta.set(0,0,0),this._panOffset.set(0,0,0)),this.zoomToCursor&&this._performCursorZoom){let a=null;if(this.object.isPerspectiveCamera){let o=Un.length();a=this._clampDistance(o*this._scale);let h=o-a;this.object.position.addScaledVector(this._dollyDirection,h),this.object.updateMatrixWorld(),s=!!h}else if(this.object.isOrthographicCamera){let o=new P(this._mouse.x,this._mouse.y,0);o.unproject(this.object);let h=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),this.object.updateProjectionMatrix(),s=h!==this.object.zoom;let l=new P(this._mouse.x,this._mouse.y,0);l.unproject(this.object),this.object.position.sub(l).add(o),this.object.updateMatrixWorld(),a=Un.length()}else console.warn("WARNING: OrbitControls.js encountered an unknown camera type - zoom to cursor disabled."),this.zoomToCursor=!1;a!==null&&(this.screenSpacePanning?this.target.set(0,0,-1).transformDirection(this.object.matrix).multiplyScalar(a).add(this.object.position):(Bh.origin.copy(this.object.position),Bh.direction.set(0,0,-1).transformDirection(this.object.matrix),Math.abs(this.object.up.dot(Bh.direction))<Ov?this.object.lookAt(this.target):(P0.setFromNormalAndCoplanarPoint(this.object.up,this.target),Bh.intersectPlane(P0,this.target))))}else if(this.object.isOrthographicCamera){let a=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),a!==this.object.zoom&&(this.object.updateProjectionMatrix(),s=!0)}return this._scale=1,this._performCursorZoom=!1,s||this._lastPosition.distanceToSquared(this.object.position)>Dp||8*(1-this._lastQuaternion.dot(this.object.quaternion))>Dp||this._lastTargetPosition.distanceToSquared(this.target)>Dp?(this.dispatchEvent(R0),this._lastPosition.copy(this.object.position),this._lastQuaternion.copy(this.object.quaternion),this._lastTargetPosition.copy(this.target),!0):!1}_getAutoRotationAngle(e){return e!==null?pi/60*this.autoRotateSpeed*e:pi/60/60*this.autoRotateSpeed}_getZoomScale(e){let t=Math.abs(e*.01);return Math.pow(.95,this.zoomSpeed*t)}_rotateLeft(e){this._sphericalDelta.theta-=e}_rotateUp(e){this._sphericalDelta.phi-=e}_panLeft(e,t){Un.setFromMatrixColumn(t,0),Un.multiplyScalar(-e),this._panOffset.add(Un)}_panUp(e,t){this.screenSpacePanning===!0?Un.setFromMatrixColumn(t,1):(Un.setFromMatrixColumn(t,0),Un.crossVectors(this.object.up,Un)),Un.multiplyScalar(e),this._panOffset.add(Un)}_pan(e,t){let n=this.domElement;if(this.object.isPerspectiveCamera){let i=this.object.position;Un.copy(i).sub(this.target);let s=Un.length();s*=Math.tan(this.object.fov/2*Math.PI/180),this._panLeft(2*e*s/n.clientHeight,this.object.matrix),this._panUp(2*t*s/n.clientHeight,this.object.matrix)}else this.object.isOrthographicCamera?(this._panLeft(e*(this.object.right-this.object.left)/this.object.zoom/n.clientWidth,this.object.matrix),this._panUp(t*(this.object.top-this.object.bottom)/this.object.zoom/n.clientHeight,this.object.matrix)):(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - pan disabled."),this.enablePan=!1)}_dollyOut(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale/=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_dollyIn(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale*=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_updateZoomParameters(e,t){if(!this.zoomToCursor)return;this._performCursorZoom=!0;let n=this.domElement.getBoundingClientRect(),i=e-n.left,s=t-n.top,a=n.width,o=n.height;this._mouse.x=i/a*2-1,this._mouse.y=-(s/o)*2+1,this._dollyDirection.set(this._mouse.x,this._mouse.y,1).unproject(this.object).sub(this.object.position).normalize()}_clampDistance(e){return Math.max(this.minDistance,Math.min(this.maxDistance,e))}_handleMouseDownRotate(e){this._rotateStart.set(e.clientX,e.clientY)}_handleMouseDownDolly(e){this._updateZoomParameters(e.clientX,e.clientX),this._dollyStart.set(e.clientX,e.clientY)}_handleMouseDownPan(e){this._panStart.set(e.clientX,e.clientY)}_handleMouseMoveRotate(e){this._rotateEnd.set(e.clientX,e.clientY),this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(pi*this._rotateDelta.x/t.clientHeight),this._rotateUp(pi*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd),this.update()}_handleMouseMoveDolly(e){this._dollyEnd.set(e.clientX,e.clientY),this._dollyDelta.subVectors(this._dollyEnd,this._dollyStart),this._dollyDelta.y>0?this._dollyOut(this._getZoomScale(this._dollyDelta.y)):this._dollyDelta.y<0&&this._dollyIn(this._getZoomScale(this._dollyDelta.y)),this._dollyStart.copy(this._dollyEnd),this.update()}_handleMouseMovePan(e){this._panEnd.set(e.clientX,e.clientY),this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd),this.update()}_handleMouseWheel(e){this._updateZoomParameters(e.clientX,e.clientY),e.deltaY<0?this._dollyIn(this._getZoomScale(e.deltaY)):e.deltaY>0&&this._dollyOut(this._getZoomScale(e.deltaY)),this.update()}_handleKeyDown(e){let t=!1;switch(e.code){case this.keys.UP:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(pi*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,this.keyPanSpeed),t=!0;break;case this.keys.BOTTOM:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(-pi*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,-this.keyPanSpeed),t=!0;break;case this.keys.LEFT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(pi*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(this.keyPanSpeed,0),t=!0;break;case this.keys.RIGHT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(-pi*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(-this.keyPanSpeed,0),t=!0;break}t&&(e.preventDefault(),this.update())}_handleTouchStartRotate(e){if(this._pointers.length===1)this._rotateStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._rotateStart.set(n,i)}}_handleTouchStartPan(e){if(this._pointers.length===1)this._panStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panStart.set(n,i)}}_handleTouchStartDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyStart.set(0,s)}_handleTouchStartDollyPan(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enablePan&&this._handleTouchStartPan(e)}_handleTouchStartDollyRotate(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enableRotate&&this._handleTouchStartRotate(e)}_handleTouchMoveRotate(e){if(this._pointers.length==1)this._rotateEnd.set(e.pageX,e.pageY);else{let n=this._getSecondPointerPosition(e),i=.5*(e.pageX+n.x),s=.5*(e.pageY+n.y);this._rotateEnd.set(i,s)}this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(pi*this._rotateDelta.x/t.clientHeight),this._rotateUp(pi*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd)}_handleTouchMovePan(e){if(this._pointers.length===1)this._panEnd.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panEnd.set(n,i)}this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd)}_handleTouchMoveDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyEnd.set(0,s),this._dollyDelta.set(0,Math.pow(this._dollyEnd.y/this._dollyStart.y,this.zoomSpeed)),this._dollyOut(this._dollyDelta.y),this._dollyStart.copy(this._dollyEnd);let a=(e.pageX+t.x)*.5,o=(e.pageY+t.y)*.5;this._updateZoomParameters(a,o)}_handleTouchMoveDollyPan(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enablePan&&this._handleTouchMovePan(e)}_handleTouchMoveDollyRotate(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enableRotate&&this._handleTouchMoveRotate(e)}_addPointer(e){this._pointers.push(e.pointerId)}_removePointer(e){delete this._pointerPositions[e.pointerId];for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId){this._pointers.splice(t,1);return}}_isTrackingPointer(e){for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId)return!0;return!1}_trackPointer(e){let t=this._pointerPositions[e.pointerId];t===void 0&&(t=new Ne,this._pointerPositions[e.pointerId]=t),t.set(e.pageX,e.pageY)}_getSecondPointerPosition(e){let t=e.pointerId===this._pointers[0]?this._pointers[1]:this._pointers[0];return this._pointerPositions[t]}_customWheelEvent(e){let t=e.deltaMode,n={clientX:e.clientX,clientY:e.clientY,deltaY:e.deltaY};switch(t){case 1:n.deltaY*=16;break;case 2:n.deltaY*=100;break}return e.ctrlKey&&!this._controlActive&&(n.deltaY*=10),n}};function Bv(r){this.enabled!==!1&&(this._pointers.length===0&&(this.domElement.setPointerCapture(r.pointerId),this.domElement.ownerDocument.addEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.addEventListener("pointerup",this._onPointerUp)),!this._isTrackingPointer(r)&&(this._addPointer(r),r.pointerType==="touch"?this._onTouchStart(r):this._onMouseDown(r),this._cursorStyle==="grab"&&(this.domElement.style.cursor="grabbing")))}function zv(r){this.enabled!==!1&&(r.pointerType==="touch"?this._onTouchMove(r):this._onMouseMove(r))}function kv(r){switch(this._removePointer(r),this._pointers.length){case 0:this.domElement.releasePointerCapture(r.pointerId),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.dispatchEvent(I0),this.state=rn.NONE,this._cursorStyle==="grab"&&(this.domElement.style.cursor="grab");break;case 1:let e=this._pointers[0],t=this._pointerPositions[e];this._onTouchStart({pointerId:e,pageX:t.x,pageY:t.y});break}}function Hv(r){let e;switch(r.button){case 0:e=this.mouseButtons.LEFT;break;case 1:e=this.mouseButtons.MIDDLE;break;case 2:e=this.mouseButtons.RIGHT;break;default:e=-1}switch(e){case rs.DOLLY:if(this.enableZoom===!1)return;this._handleMouseDownDolly(r),this.state=rn.DOLLY;break;case rs.ROTATE:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=rn.PAN}else{if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=rn.ROTATE}break;case rs.PAN:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=rn.ROTATE}else{if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=rn.PAN}break;default:this.state=rn.NONE}this.state!==rn.NONE&&this.dispatchEvent(Up)}function Gv(r){switch(this.state){case rn.ROTATE:if(this.enableRotate===!1)return;this._handleMouseMoveRotate(r);break;case rn.DOLLY:if(this.enableZoom===!1)return;this._handleMouseMoveDolly(r);break;case rn.PAN:if(this.enablePan===!1)return;this._handleMouseMovePan(r);break}}function Vv(r){this.enabled===!1||this.enableZoom===!1||this.state!==rn.NONE||(r.preventDefault(),this.dispatchEvent(Up),this._handleMouseWheel(this._customWheelEvent(r)),this.dispatchEvent(I0))}function Wv(r){this.enabled!==!1&&this._handleKeyDown(r)}function jv(r){switch(this._trackPointer(r),this._pointers.length){case 1:switch(this.touches.ONE){case ss.ROTATE:if(this.enableRotate===!1)return;this._handleTouchStartRotate(r),this.state=rn.TOUCH_ROTATE;break;case ss.PAN:if(this.enablePan===!1)return;this._handleTouchStartPan(r),this.state=rn.TOUCH_PAN;break;default:this.state=rn.NONE}break;case 2:switch(this.touches.TWO){case ss.DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchStartDollyPan(r),this.state=rn.TOUCH_DOLLY_PAN;break;case ss.DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchStartDollyRotate(r),this.state=rn.TOUCH_DOLLY_ROTATE;break;default:this.state=rn.NONE}break;default:this.state=rn.NONE}this.state!==rn.NONE&&this.dispatchEvent(Up)}function Xv(r){switch(this._trackPointer(r),this.state){case rn.TOUCH_ROTATE:if(this.enableRotate===!1)return;this._handleTouchMoveRotate(r),this.update();break;case rn.TOUCH_PAN:if(this.enablePan===!1)return;this._handleTouchMovePan(r),this.update();break;case rn.TOUCH_DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchMoveDollyPan(r),this.update();break;case rn.TOUCH_DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchMoveDollyRotate(r),this.update();break;default:this.state=rn.NONE}}function qv(r){this.enabled!==!1&&r.preventDefault()}function Yv(r){r.key==="Control"&&(this._controlActive=!0,this.domElement.getRootNode().addEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}function Zv(r){r.key==="Control"&&(this._controlActive=!1,this.domElement.getRootNode().removeEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}var os=ct.clamp,kh=(r,e,t)=>ct.smoothstep(t,r,e),L0=(r,e,t=.35,n=.6)=>kh(0,t,r)*(1-kh(e-n,e,r));function D0(r,e){let t=new Vn(1,1,1),n=[],i=[],s=(ne,ye,be)=>new Ze(ne).lerp(new Ze(ye),be),a=ne=>{let ye=new Wn({color:ne,roughness:.86});return n.push(ye),ye},o=a(e.skin),h=a(s(e.skin,"#d97778",.28)),l=a(e.hair),d=a(s(e.hair,"#e6c49a",.17)),f=a(e.top),v=a(s(e.top,"#263941",.2)),g=a(e.bottom),M=a(s(e.bottom,"#e9dfcf",.14)),x=a("#30323b"),u=a("#302a30"),m=a("#fff9e9");function _(ne,ye,be,fe){let Se=new Gt(t,fe);return Se.position.set(...ye),Se.scale.set(...be),Se.castShadow=!0,Se.receiveShadow=!0,Se.userData.station="resident",ne.add(Se),i.push(Se),Se}function S(ne,ye,be){let fe=new Sn;return fe.name=ye,fe.position.set(...be),ne.add(fe),fe}let w=S(r,"hips",[0,.76,0]);_(w,[0,.065,0],[.4,.19,.28],g);let A=S(w,"chest",[0,.12,0]);_(A,[0,.22,0],[.44,.43,.3],f),_(A,[0,.4,-.005],[.39,.1,.28],f),_(A,[0,.025,.002],[.46,.07,.32],v),_(A,[0,.45,.018],[.19,.08,.21],m),_(A,[0,.49,0],[.15,.1,.17],o),_(A,[.115,.255,.157],[.11,.1,.018],v),_(A,[.115,.3,.171],[.12,.022,.025],m);let C=S(A,"head",[0,.58,0]);_(C,[0,.11,0],[.55,.5,.46],o),_(C,[0,.105,.015],[.61,.36,.46],o),_(C,[0,-.15,.015],[.43,.075,.4],o),_(C,[0,.375,-.025],[.62,.1,.51],l),_(C,[-.025,.443,-.04],[.46,.06,.4],l),_(C,[0,.16,-.234],[.59,.4,.1],l);let z=[],V=[],F=[],J=[],ae=[],ie=(ne,ye,be,fe=l)=>{let Se=S(C,"hair-lock",ne);return Se.userData.lean=be,z.push(Se),_(Se,[0,-ye[1]/2,0],ye,fe),Se};ie([-.215,.345,.227],[.18,.18,.09],-.14),ie([-.06,.38,.244],[.15,.12,.075],-.19,d),ie([.075,.365,.24],[.12,.105,.07],-.12),ie([.225,.34,.18],[.12,.23,.17],.12);for(let ne of[-1,1]){_(C,[ne*.32,.05,-.002],[.09,.12,.12],o),_(C,[ne*.344,.05,.047],[.025,.06,.03],h),ie([ne*.286,.3,-.032],[.095,.29,.35],ne*.035);let ye=S(C,"eye",[ne*.124,.105,.253]);V.push(ye),_(ye,[0,0,0],[.11,.12,.018],m);let be=S(ye,"pupil",[0,0,.014]);F.push(be),_(be,[0,-.003,0],[.063,.088,.02],u),_(be,[-.014,.025,.013],[.022,.026,.01],m),_(ye,[0,.065,.004],[.115,.018,.02],l);let fe=S(C,"brow",[ne*.125,.227,.256]);J.push(fe),_(fe,[0,0,0],[.106,.025,.021],l),_(C,[ne*.212,-.032,.253],[.077,.035,.014],h);let Se=_(C,[ne*.045,-.092,.251],[.018,.018,.017],u);ae.push(Se)}if(_(C,[0,.013,.263],[.046,.048,.04],o),_(C,[0,-.105,.25],[.078,.018,.018],u),e.hair_style!=="short"){let ne=e.hair_style==="long";for(let ye of[-1,1])ie([ye*.285,.12,-.1],[.14,ne?.7:.35,.28],ye*-.025),ie([ye*.19,.07,-.262],[.23,ne?.73:.31,.13],ye*.04)}if(e.accessory==="glasses"){for(let ne of[-1,1]){for(let ye of[.02,.195])_(C,[ne*.133,ye,.289],[.226,.022,.025],x);for(let ye of[.031,.235])_(C,[ne*ye,.108,.289],[.022,.178,.025],x);_(C,[ne*.285,.158,.115],[.025,.025,.34],x)}_(C,[0,.13,.289],[.065,.022,.025],x)}let Q=[],re=[],ce=[],ue=[],ee=[],ve=[];for(let ne of[-1,1]){let ye=S(A,"shoulder",[ne*.29,.38,0]);Q.push(ye),_(ye,[0,-.105,0],[.17,.25,.23],f);let be=S(ye,"elbow",[0,-.23,0]);re.push(be),_(be,[0,-.095,0],[.145,.21,.18],f),_(be,[0,-.19,0],[.15,.06,.185],v);let fe=S(be,"hand",[0,-.245,.006]);ce.push(fe),_(fe,[0,0,0],[.13,.13,.155],o),_(fe,[-ne*.064,.015,.029],[.045,.075,.08],o);let Se=S(w,"hip",[ne*.125,0,0]);ue.push(Se),_(Se,[0,-.17,0],[.175,.35,.235],g);let Le=S(Se,"knee",[0,-.37,0]);ee.push(Le),_(Le,[0,-.135,0],[.155,.29,.215],g),_(Le,[0,-.27,0],[.165,.04,.225],M);let Ve=S(Le,"ankle",[0,-.33,0]);ve.push(Ve),_(Ve,[0,.005,.05],[.2,.11,.31],x),_(Ve,[0,-.045,.056],[.21,.032,.32],m),_(Ve,[0,.064,.11],[.12,.015,.07],m)}let _e=0,ze=0,Be=0,pe=2.1,Ee=-10,Pe=1.3,Fe=0,Ke=0,We=0,D=0,I=0,te=6.5,X=-20,R=0,O=37,K=!1,$=()=>(O=Math.imul(O,1664525)+1013904223>>>0,O/4294967296);function Te(ne,ye,be,fe,Se){let et=fe-be,tt=os(Math.hypot(et,ye),.08,.37+.33-.001),ht=Math.acos(os((tt*tt-.37*.37-.33*.33)/(2*.37*.33),-1,1)),je=Math.atan2(-ye,et)-Math.atan2(.33*Math.sin(ht),.37+.33*Math.cos(ht));ue[ne].rotation.x=ct.lerp(je,-Math.PI/2,Se),ee[ne].rotation.x=ct.lerp(ht,Math.PI/2,Se),ve[ne].rotation.x=-(ue[ne].rotation.x+ee[ne].rotation.x)}function we(ne,{distance:ye=0,speed:be=0,sitting:fe=0,attention:Se=0,gazeYaw:Le=0,gazePitch:Ve=0,turnRate:et=0,reduced:tt=!1}={}){tt||(_e+=ne),ze+=ye/(e.height||1)*Math.PI*2;let ht=(ut,Nt,It)=>tt?Nt:ct.damp(ut,Nt,It,ne);Be=tt?0:ht(Be,os(be/.85,0,1),9),!tt&&_e>=pe&&(Ee=_e,pe=_e+2.6+$()*3.6),!tt&&_e>=Pe&&(Fe=($()-.5)*.85,Ke=($()-.5)*.16,Pe=_e+2.4+$()*3.8),!tt&&_e>=te&&(X=_e,R=(R+1)%3,te=_e+7+$()*5);let je=_e-X,L=tt?0:L0(je,3.6,.8,1)*(1-Be),me=3.2-Se,j=tt||Se<=0?0:L0(me,3.2,.3,.75),G=j*kh(.12,.48,me),q=tt?0:Math.sin(_e*2.15)*.006,Y=tt?0:Math.sin(_e*.68)*.018*(1-Be)*(1-fe),oe=fe*(1-j),Z=oe*L*+(R===1),Ue=oe*L*+(R===2),De=(1-fe)*L*+(R===0)*(1-j),Me=tt?0:j;I=ht(I,os(Le*.45,-.72,.72)*Me+Math.sin(ze)*.045*Be,5);let ge=tt?0:ct.lerp(Fe*(1-Be*.65),os(Le-I,-1.15,1.15),Me);We=ht(We,ge,5),D=ht(D,tt?.12*fe:(.16+Ke)*oe-Z*.13+Ve*Me+Ke*(1-fe)*(1-Me),5),w.position.set(Y,.76-.048*Be*(1-fe)+Math.cos(ze*2)*.01*Be*(1-fe),.09*fe),A.position.y=.12+q,A.rotation.set(.075*Be+.14*oe-.08*De,I,-Y*1.3+Math.sin(ze)*.025*Be-os(et,-2,2)*.025*Be),A.scale.y=1+q*.65,C.rotation.set(D,We,(tt?0:Math.sin(_e*.71)*.025)+.095*j-.075*Z),V.forEach((ut,Nt)=>{let It=_e-Ee-Nt*.012,ln=tt||It<0||It>.19?0:Math.sin(It/.19*Math.PI);ut.scale.y=Math.max(.07,1-ln*.97-j*.12),F[Nt].position.x=tt?0:os(ge-We,-.6,.6)*.034+We*.014,F[Nt].position.y=tt?0:-D*.04,J[Nt].rotation.z=(Nt?-1:1)*(.035+j*.13+Z*.1),J[Nt].position.y=.227+j*.018,ae[Nt].position.y=-.09+j*.013});for(let ut=0;ut<2;ut++){let Nt=ut?1:-1,It=((ze/(Math.PI*2)+ut*.5)%1+1)%1,ln=It<.6,pn=(It-.6)/.4,Xe=ln?.3-It/.6*.6:-.3+kh(0,1,pn)*.6,$e=ln?0:Math.sin(pn*Math.PI)*.145;Te(ut,Xe*Be+Nt*.017*(1-Be),.061+$e*Be,w.position.y,fe),ue[ut].rotation.z=Y*1.3*(1-fe);let de=Math.sin(ze+ut*Math.PI+.25)*Be,He=-1.37+((e.height||1)-1)*.9;Q[ut].rotation.set(de*.48*(1-fe)+He*oe-De*1.15,-Nt*.07*oe,Nt*(.07+.06*Be+.45*De)),re[ut].rotation.set(-.12-Math.max(0,-de)*.35-.55*oe-De*.55,0,0),ce[ut].rotation.set(-.08*oe,0,0)}Q[0].rotation.x+=Z*.12,re[0].rotation.x-=Z*.72,Q[1].rotation.y-=Ue*.3,ce[1].rotation.z+=Ue*.12,Q[1].rotation.x=ct.lerp(Q[1].rotation.x,-.35,G),Q[1].rotation.z=ct.lerp(Q[1].rotation.z,1.05,G),re[1].rotation.z=G*(1.35+Math.sin(me*13)*.2),re[1].rotation.x=ct.lerp(re[1].rotation.x,-.3,G),ce[1].rotation.z+=G*Math.sin(me*13-.45)*.2,z.forEach((ut,Nt)=>{ut.rotation.z=ut.userData.lean+(tt?0:Math.sin(_e*2.15-Nt*.7)*.012+Math.sin(ze-.6)*Be*.035),ut.rotation.x=tt?0:-D*.1+Math.sin(ze-.8)*Be*.035+os(et,-2,2)*(Nt%2?.025:-.025)});let W=!tt||!K;return K=tt,W}return{meshes:i,pose:we,dispose(){r.clear(),t.dispose(),n.forEach(ne=>ne.dispose())}}}function U0(r,e){let t=new Sn;r.add(t);let n=new oi(2.4,2.4),i=new Tn({transparent:!0,alphaTest:.12,depthWrite:!0,side:ci,toneMapped:!1}),s=new Gt(n,i);t.add(s),s.position.y=(e.foot_y-128)*2.4/256,s.userData.station="resident";let a=!1,o=!1,h=!1,l=null,d=0,f="idle",v=-1,g=1,M=new Qo().load(e.atlas,u=>{if(a){u.dispose();return}let m=document.createElement("canvas");m.width=u.image.width,m.height=u.image.height;let _=m.getContext("2d",{willReadFrequently:!0});_.drawImage(u.image,0,0),l=_.getImageData(0,0,m.width,m.height),o=!0,i.map=u,i.needsUpdate=!0,v=-1},void 0,()=>{h=!0});M.colorSpace=An,M.generateMipmaps=!1,M.minFilter=M.magFilter=Bn,M.repeat.set(1/e.columns,1/e.rows),s.visible=!1;let x=s.raycast.bind(s);return s.raycast=(u,m)=>{if(!o||v<0)return;let _=[];x(u,_);for(let S of _){let w=v*256+Math.min(255,Math.floor(S.uv.x*256)),A=e.actions[f].row*256+Math.min(255,Math.floor((1-S.uv.y)*256));l.data[(A*l.width+w)*4+3]>32&&m.push(S)}},{meshes:[s],get ready(){return o},get failed(){return h},canGreet(u=!1){return!!e.actions?.[u?"wave_seated":"wave"]},pose(u,m){let _=m.sitting>.5?m.attention>.4?"wave_seated":m.reading?"read":"sit":m.attention>.4?"wave":m.speed>.04?"walk":"idle",S=e.actions[_]?_:e.actions.idle?"idle":f;S!==f&&(f=S,d=0),m.reduced||(d+=u);let w=e.actions[f],A=m.reduced?0:Math.floor(d*w.fps)%w.frames,C=t.rotation.y,z=g;t.rotation.y=m.gazeYaw||0,f==="walk"&&Math.abs(Math.sin(t.rotation.y))>.3&&(g=Math.sin(t.rotation.y)>0?-1:1),f!=="walk"&&(g=1),s.scale.x=g;let V=o&&(v!==A||M.offset.y!==1-(w.row+1)/e.rows);return V&&(v=A,M.offset.set(v/e.columns,1-(w.row+1)/e.rows),s.visible=!0),V||C!==t.rotation.y||z!==g},dispose(){a=!0,t.removeFromParent(),n.dispose(),i.dispose(),M.dispose(),l=null}}}function Ur(r,e,t=.25,n=[]){let{minX:i,maxX:s,minZ:a,maxZ:o}=e.bounds;return r.x-t<i||r.x+t>s||r.z-t<a||r.z+t>o?!1:!e.obstacles.some(h=>{if(n.includes(h.id))return!1;let l=r.x-h.x,d=r.z-h.z,f=Math.cos(h.angle)*l-Math.sin(h.angle)*d,v=Math.sin(h.angle)*l+Math.cos(h.angle)*d,g=Math.max(0,Math.abs(f)-h.halfX),M=Math.max(0,Math.abs(v)-h.halfZ);return g*g+M*M<=t*t})}function Va(r,e,t,n=.25,i=[]){let s=Math.max(1,Math.ceil(Math.hypot(e.x-r.x,e.z-r.z)/.08));for(let a=0;a<=s;a++){let o=a/s;if(!Ur({x:r.x+(e.x-r.x)*o,z:r.z+(e.z-r.z)*o},t,n,i))return!1}return!0}function pl(r,e,t=.25){let n=null,i=1/0;for(let s=e.bounds.minX+t;s<=e.bounds.maxX-t;s+=.28)for(let a=e.bounds.minZ+t;a<=e.bounds.maxZ-t;a+=.28){let o=(s-r.x)**2+(a-r.z)**2;o<i&&Ur({x:s,z:a},e,t)&&(n={x:s,z:a},i=o)}return n}function Np(r,e,t,n=.25){if(!Ur(r,t,n)||!Ur(e,t,n))return[];if(Va(r,e,t,n))return[{...e}];let i=.28,s=t.bounds.minX+n,a=t.bounds.minZ+n,o=Math.floor((t.bounds.maxX-n-s)/i)+1,h=Math.floor((t.bounds.maxZ-n-a)/i)+1,l=S=>({x:s+S%o*i,z:a+Math.floor(S/o)*i}),d=Array.from({length:o*h},(S,w)=>Ur(l(w),t,n));function f(S){return d.map((A,C)=>({ok:A,key:C,distance:Math.hypot(l(C).x-S.x,l(C).z-S.z)})).filter(A=>A.ok).sort((A,C)=>A.distance-C.distance).find(A=>Va(S,l(A.key),t,n))?.key}let v=f(r),g=f(e);if(v===void 0||g===void 0)return[];let M=[v],x=new Map([[v,null]]);for(let S=0;S<M.length&&!x.has(g);S++){let w=M[S],A=w%o,C=Math.floor(w/o),z=[A>0?w-1:-1,A+1<o?w+1:-1,C>0?w-o:-1,C+1<h?w+o:-1];for(let V of z)V>=0&&d[V]&&!x.has(V)&&Va(l(w),l(V),t,n)&&(x.set(V,w),M.push(V))}if(!x.has(g))return[];let u=[e];for(let S=g;S!==null;S=x.get(S))u.unshift(l(S));let m=[],_=r;for(let S=0;S<u.length;){let w=S;for(;w+1<u.length&&Va(_,u[w+1],t,n);)w++;m.push(u[w]),_=u[w],S=w+1}return m}function N0(r,e,t){let n=new Sn;r.add(n),n.visible=!1;let i=null,s="",a="",o=null,h="",l={x:.8,z:2},d=[],f="idle",v="idle",g=4,M=0,x=1,u=.25,m=0,_=!1,S=0,w=null,A=0,C=0,z=0,V=null,F="",J=!1,ae=0,ie=0,Q=0;function re(pe){let Ee=x;i?.dispose(),x=pe.height||1,u=.25*x,n.scale.setScalar(x),i=o?.presentation?.mode==="paper"?U0(n,o.presentation.module):D0(n,pe),x!==Ee&&(h="")}function ce(){return{phase:v,goal:f,blocked:_,facing:n.rotation.y,position:{...l},target:d.at(-1)||null,visible:n.visible,label:o?_?w?.desk?"在空处等一会儿，书桌前暂时过不去":"书桌收起了，先在小屋里歇一会儿":J?"被轻轻抱起了":v==="seated"?`在书桌旁翻看${o.work?"「"+o.work.title+"」":"手账"}`:v==="walking"?f==="desk"?"走向书桌":"在屋里走走":"在小屋里歇一会儿":"正在读取角色",ref:o?.work?.ref||null,appearance:s?JSON.parse(s):null,presentation:o?.presentation?.mode||"voxel",paperReady:i?.ready??null,paperFailed:i?.failed??!1}}function ue(){let pe=ce(),Ee=JSON.stringify([pe.phase,pe.goal,pe.blocked,pe.label,pe.visible]);Ee!==F&&(F=Ee,t?.(pe))}function ee(){if(!(!o||!w)){if(_=!1,d=[],!Ur(l,w,u)&&(v==="seated"&&w.desk&&h||(l=pl(l,w,u)),!l)){l={x:.8,z:2},n.visible=!1,_=!0;return}if(f==="desk"&&w.desk){let pe=w.desk.approach,Ee=w.desk.seat;if(Va(pe,Ee,w,u,["desk"])&&(d=Np(l,pe,w,u),d.length)){d.push({x:Ee.x,z:Ee.z,dock:!0}),v="walking";return}_=!0}else f==="desk"&&(_=!0);v="idle",g=12,M=0}}function ve(){let pe=e(),Ee=JSON.stringify(pe);if(Ee===h)return;let Pe=v==="seated";w=pe,h=Ee,Pe&&(v="idle",l=pl(l,w,u)||l),ee()}function _e(pe){let Ee=o,Pe=pe?JSON.stringify(pe.appearance):"";if(o=pe,!pe){J=!1,ae=0,ie=0,Q=0,n.rotation.z=0,n.visible=!1,d=[],v="idle",f="idle",h="",C=0,z=0,V=null,M=0,ue();return}let Fe=pe.presentation?.mode==="paper"?pe.presentation.id:"voxel";(Pe!==s||Fe!==a)&&(s=Pe,a=Fe,re(pe.appearance)),f=pe.work?"desk":"idle";let Ke=f!==(Ee?.work?"desk":"idle")||JSON.stringify(Ee?.work?.ref)!==JSON.stringify(pe.work?.ref);ve(),Ke&&(v==="seated"&&(l=w.desk?.approach||pl(l,w,u)||l,v="idle"),ee()),n.visible=!0,ue()}function ze(pe,{paused:Ee=!1,reduced:Pe=!1,viewer:Fe=null}={}){if(!o)return!1;let Ke=n.visible;if(n.visible=!Ee,Ee)return Ke;let We=Math.min(1,Math.max(0,pe));A-=We,Fe&&(V=Fe),C=Pe?0:Math.max(0,C-We),Pe&&(Q=0);let D=0;if(A<=0&&(ve(),A=.5),_&&!Ur(l,w,u)&&(n.visible=!1),!n.visible)return ue(),Ke;if(!J&&!Pe&&Q>0&&(Q=Math.max(0,Q-We),Q===0&&Be(v==="seated")&&(C=3.2)),v==="idle"&&f!=="desk"&&!Pe&&!J&&(g-=We,g<=0)){let be=[{x:.8,z:2.5},{x:1.8,z:-.5},{x:-.6,z:.3},{x:2.6,z:3.6}],fe=be[S++%be.length];d=Np(l,fe,w,u),d.length?v="walking":g=8}if(v==="walking"&&!J){if(Pe)l={...d.at(-1)},d=[];else{let be=0,fe=l;for(let Ve of d)be+=Math.hypot(Ve.x-fe.x,Ve.z-fe.z),fe=Ve;let Se=C>.4?0:.85*Math.min(1,.22+be/.65),Le=Se*We+(z-Se)*(1-Math.exp(-6*We))/6;for(z=ct.damp(z,Se,6,We);d.length&&Le>0;){let Ve=d[0],et=Math.hypot(Ve.x-l.x,Ve.z-l.z);m=Math.atan2(Ve.x-l.x,Ve.z-l.z),et<=Le?(l={x:Ve.x,z:Ve.z},d.shift(),Le-=et,D+=et):(l.x+=(Ve.x-l.x)/et*Le,l.z+=(Ve.z-l.z)/et*Le,D+=Le,Le=0)}}d.length||(v=f==="desk"&&w.desk?"seated":"idle",g=14)}let I=v==="seated",te=M;(v!=="walking"||Pe)&&(z=0),M=Pe?Number(I):ct.damp(M,Number(I),6,We),I&&(m=w.desk.angle);let X=V?Math.atan2(V.x-l.x,V.z-l.z):m,R=C>.4&&!I?X:m,K=Math.atan2(Math.sin(R-n.rotation.y),Math.cos(R-n.rotation.y))*(Pe?1:1-Math.exp(-5*We));n.rotation.y+=K;let $=w.desk?(w.desk.seat.y-.76*x)*M:0;Pe?(ae=J?.82*x:0,ie=0,n.rotation.z=J?-.11:0):(ae=ct.damp(ae,J?.82*x:0,J?10:11,We),ie=Math.max(0,ie-We),n.rotation.z=ct.damp(n.rotation.z,J?-.11:0,J?8:10,We));let Te=ie>0?Math.sin((.46-ie)/.46*Math.PI*3)*Math.sin((.46-ie)/.46*Math.PI)*.045:0;n.scale.set(x*(1-Te),x*(1+Te),x*(1-Te)),n.position.set(l.x,$+ae+Math.max(0,Te),l.z);let we=Math.atan2(Math.sin(X-n.rotation.y),Math.cos(X-n.rotation.y)),ne=V?-Math.atan2(V.y-(n.position.y+1.55*x),Math.hypot(V.x-l.x,V.z-l.z)):0,ye=i.pose(We,{distance:D,speed:We>0?D/We:z,sitting:M,attention:C,gazeYaw:we,gazePitch:ct.clamp(ne,-.3,.3),turnRate:We>0?K/We:0,reduced:Pe,reading:!!o.work});return ue(),Ke!==n.visible||D>0||ye||te!==M}function Be(pe=!1){return o?o.presentation?.mode!=="paper"||!!o.presentation.module.actions?.[pe?"wave_seated":"wave"]:!1}return{setContext:_e,tick:ze,getState:ce,get meshes(){return i?.meshes||[]},canPickUp(){return!!(o&&n.visible&&!_&&!J)},pickUp(){return!o||!n.visible||_||J?!1:(J=!0,Q=0,C=0,z=0,d=[],v="held",ue(),!0)},moveHeld(pe){if(!J||!pe||!Number.isFinite(pe.x)||!Number.isFinite(pe.z))return!1;let Ee={x:ct.clamp(pe.x,-5.25,5.25),z:ct.clamp(pe.z,-3.85,5.05)};return l=Ur(Ee,w,u)?Ee:pl(Ee,w,u)||l,ue(),!0},putDown(pe){return J?(J=!1,ae=Math.max(ae,.36*x),ie=.46,v="idle",g=14,Q=Be(!1)?.62:0,pe&&(V={x:pe.x,y:pe.y,z:pe.z}),f==="desk"&&ee(),ue(),!0):!1},greet(pe){pe&&(V={x:pe.x,y:pe.y,z:pe.z}),Be(v==="seated")&&(C=3.2)},dispose(){n.removeFromParent(),i?.dispose()}}}function F0(r,e,t){let n="#354053",i="#b97548",s="#65728a";r.box(0,(-10.5+-.39)/2,.6,16.22,-.39- -10.5,14.18,"#584751"),r.box(0,-.39-.15,.6,16.6,.3,14.54,n);for(let m=0;m<26;m++){let _=(m-12.5)*.63;r.box(_,-.39+.034,.6,.615,.069,14.25,m%3?"#626074":"#716876");for(let S=0;S<4;S++){let w=-1.52-S*1.48;r.box(_,w,7.705,.53,1.04,.06,n);let A=e(m,S,6)>.48?m%4?"#c37748":"#749bb9":"#303d62";r.glowBox(_,w,7.75,.41,.76,.048,A,m%3?"#567e9d":"#7198ab")}}for(let m=0;m<19;m++){let _=(m-9)*.731+.6;for(let S=0;S<4;S++){let w=-1.52-S*1.48;r.box(8.132,w,_,.06,1.04,.618,n);let A=e(m,S,6)<.47?"#323c61":m%3?"#b47449":"#7598b2";r.glowBox(8.169,w,_,.03,.78,.49,A,"#5b799b")}}for(let m of[-.7,-2.21,-3.69,-5.17])r.box(0,m,7.8,16.38,.112,.29,s),r.box(8.16,m,.6,.27,.112,14.51,s);for(let m of[-1,1]){r.box(0,-.204,.6+m*7.08,16.4,.32,.26,"#8c5344",0,!0),r.box(m*8.06,-.204,.6,.26,.32,14.18,"#8c5344",0,!0);for(let _ of[.036,.36])r.box(0,_,.6+m*7.08,16.38,.074,.101,n),r.box(m*8.06,_,.6,.101,.074,14.2,n)}function o(m,_){r.box(m,.12,_,.083,.83,.083,n),r.box(m,.542,_,.107,.068,.107,i)}for(let m=-10;m<=10;m++)for(let _ of[-1,1])o(m*.806,.6+_*7.08),Math.abs(m)<10&&o(_*8.06,.6+m*.708);let h=[[-8.06,7.68],[0,7.68],[8.06,7.68],[8.06,.6],[8.06,-6.48]];for(let[m,_]of h)r.box(m,.5,_,.113,1.56,.113,n),r.box(m,1.29,_,.174,.095,.174,i);for(let m=1;m<h.length;m++){let[_,S]=h[m-1],[w,A]=h[m];for(let C=0;C<48;C++){let z=(C+.5)/48,V=_+(w-_)*z,F=S+(A-S)*z,J=1.21-1.37*z*(1-z);r.box(V,J,F,_===w?.035:.17,.034,S===A?.035:.15,"#202234"),C%8===4&&(r.box(V,J-.045,F,.069,.115,.069,i),r.glowBox(V,J-.175,F,.128,.152,.128,"#ffd382"),r.lanterns.push([V,J-.175,F]))}}for(let[m,_]of[[-7.2,.6],[-7.2,4.3],[7.04,4.7],[7.04,-2.68],[-5.72,6.74],[-3.36,6.74],[.7,6.74],[3.04,6.74],[5.4,6.74]]){r.box(m,-.052,_,1.98,.54,.75,"#8b4731");for(let S of[-.21,.2])r.box(m,S,_,2.08,.094,.81,S>0?i:n,0,!0);for(let S=-2;S<=2;S++){let w=m+.4*S,A=.53+e(m,S)*.33;if(r.shrub(w,_,A,S+5,.26,["#18343d","#296053","#388775","#90a956"]),S%2===0&&r.flowerCluster(w,_,.76,S+8,["#ffc454","#ff6a50","#eca39c"],.24+A*.28),!(_<6||S%2)){r.box(w,.27,7.39,.26,.15,.86,"#326e56");for(let C=0;C<3+e(S,m)*6;C++)r.box(w+C%2*.092,.25-C*.148,7.884,.205,.205,.185,C%3?"#44956a":"#8eb951")}}}r.windowBox(-3.6,-4.78,n,s,"#597b58","#74926c","#e49d6a","#eed29d");let l=[],d=[];function f(m,_,S,w,A,C){let z=["#51597a","#3e526d","#756378","#4f677f","#635c79"],V=z[A%z.length],F=A%2?"#2c374f":"#44506e",J=A%3===1,ae=S*.86,ie=Math.floor((w- -10.5-.28)/.99);r.box(m,(w+-10.5)/2,_,S,w- -10.5,ae,V),r.box(m,w,_,S+.12,.18,ae+.12,F,0,!0),r.box(m,w+.115,_,S-.21,.085,ae-.21,"#697690",0,!0);for(let Q of[!0,!1]){let re=Q?S:ae,ce=Math.floor(re/(J?.61:.76)),ue=!Q&&m>0?-1:1,ee=(ve,_e,ze,Be,pe,Ee,Pe,...Fe)=>{Q?ve(m+_e,ze,_+ue*(ae/2+Be),pe,Ee,Pe,...Fe):ve(m+ue*(S/2+Be),ze,_+_e,Pe,Ee,pe,...Fe)};for(let ve=0;ve<ie;ve++){let _e=w-.59-ve*.99;ee(r.box,0,_e,.018,re-.2,J?.73:.54,.055,F),C&&!J&&ve%2===0&&ee(r.box,-.07,_e-.319,.115,re*.84,.096,.34,"#8b8291");for(let ze=0;ze<ce;ze++){let Be=e(ze+A*19,ve,Q?3:8);if(!C&&Be<.4)continue;let pe=((ze+.5)/ce-.5)*(re-.22),Ee=(re-.22)/ce*(J?.86:.68),Pe=Be>.65?"#91bed5":Be>.3?"#638baa":"#475d82",Fe=Be>.9?"#ffe5a3":"#ffab64",Ke=Be>.9?"#afeaf7":"#61a2cf",We=Be>(J?.68:.51),D=J||(A+ze+ve)%5===0?Ke:Fe;ee(r.glowBox,pe,_e,.058,Ee,J?.55:.405,.038,We?D:"#343962",Pe)}}if(C&&J)for(let ve of[-1,1])ee(r.glowBox,ve*(re/2-.1),w-2.35,.09,.04,4.62,.03,"#4fe6ff",s)}if(A%7===0||A===5){for(let Q=0;Q<3;Q++){let re=S*(.83-.195*Q);r.box(m,w+.45+Q*.58,_,re,.61,re*.81,F,0,!0),r.glowBox(m,w+.583+Q*.58,_,re+.04,.088,re*.81+.04,"#73defd","#a2c8db")}r.box(m,w+2.49,_,.091,1.32,.091,s),r.glowBox(m,w+3.2,_,.172,.17,.172,"#ff475a")}else if(r.box(m-.45,w+.51,_-.13,S*.44,.74,ae*.48,"#626c85",0,!0),A%3===0&&(r.glowBox(m,w-.13,_,S+.06,.085,ae+.065,"#ff6389",s),C&&d.push([m,w-.13,_+ae/2])),C)for(let Q of[-.58,.35])r.box(m+.77,w+.41,_+Q,.63,.5,.63,"#9395a0"),r.box(m+.77,w+.674,_+Q,.46,.042,.46,n)}for(let m of[-9.43,9.43]){r.box(m,-10.5+.02,0,2.4,.04,42,"#262b43");for(let _=-14;_<=14;_++){r.box(m,-10.5+.05,_*1.4,.055,.02,.7,"#f7b264");let S=_%2?1:-1;r.glowBox(m+S*.64,-10.5+.24,_*1.4,.143,.116,.44,S>0?"#ff4757":"#ffde92")}}let v=0;for(let m of[12.72,17.68,23.5]){let _=m<13;for(let S=-2;S<=2;S++){let w=S*4.9,A=_?[-1.7,-3.1,.76,-2.36,-1.6][S+2]:e(S,m,7)*8.4-2.8;f(-m,w,3.8,A,v++,_),f(_&&S===-2?-8.72:w,-m+1.55,3.51,_?[-2.7,-.5,1.29,-2.7,1.24][S+2]:A+1.5,v++,_)}}for(let m=-2;m<=2;m++)f(14,m*4.7,3.84,-3+e(m,8)*2.85,v++,!0);let g=6.98,M=-7.94;r.box(g,-5.17,M,2.46,10.66,2.06,"#435470"),r.box(g,.19,M,2.74,.27,2.39,s,0,!0);for(let m=0;m<16;m++){let _=.81-.035*m,S=.43+m*.206,w=Math.floor(m/4)%2?"#ebd1bb":"#da5e49";for(let A of[-_,_])for(let C of[-_,_])r.glowBox(g+A,S,M+C,.135,.212,.135,"#d14735",w);m%4===2&&r.box(g,S,M,2*_+.21,.093,2*_+.21,s);for(let A=0;A<4;A++){let C=_*(1-(m%4*4+A)/8),z=S-.077+A*.052;for(let V of[-1,1])r.glowBox(g+C*V,z,M+_,.115,.067,.069,"#ad4933",w),r.glowBox(g+_,z,M+C*V,.069,.067,.115,"#ad4933",w)}}r.box(g,3.94,M,1.37,.65,1.37,n);for(let m of[3.67,4.21])r.glowBox(g,m,M,1.55,.115,1.55,"#ff8768","#de5e3d");r.glowBox(g,3.94,M,1.405,.224,1.405,"#ffdf8e","#658fa2");for(let m=0;m<7;m++){let _=.5-m*.062;r.glowBox(g,4.39+m*.271,M,_,.274,_,m%2?"#ffe3c0":"#ff6145",m%2?"#ecd2c0":"#ce3637")}l.push([g,6.02,M]);let x=-12.72,u=.07;for(let m of[-.64,.64])for(let _ of[-.64,.64])r.box(x+m,1.46,u+_,.143,1.34,.143,n);r.box(x,2.17,u,2.24,.175,2.24,n);for(let m=-2;m<=2;m++){let _=Math.abs(m)===2?1.06:Math.abs(m)===1?1.82:2.02;r.box(x+m*.396,3.18,u,.396,1.89,_,m%2?"#ac6a44":"#c28756");for(let S of[2.49,3.2,3.92])r.box(x+m*.396,S,u,.428,.092,_+.053,n)}for(let m=0;m<4;m++)r.box(x,4.22+m*.15,u,2.2-m*.53,.16,2.2-m*.53,s,0,!0);r.glowBox(x,4.88,u,.15,.15,.15,"#ff6c43"),l.push([x,4.88,u]),t?.(r.group,l,3.6,"#ff4460"),t?.(r.group,d,5.3,"#ff4783")}var Hh=[-12.7,.1],Op=[[11.5,-11.8,1.4],[-14.2,-3.5,1.1],[15.5,9.8,1.2],[-10.5,10.5,1]];function Bp(r,e){return(Math.hypot((r-.22)/8.67,(e-.27)/7.32)-1)*7.7+.19*Math.sin(1.46*r+.31*e)+.21*Math.cos(e*1.8)}function Jv(r,e){let t=Math.min(Bp(r,e),Math.hypot(r-Hh[0],e-Hh[1])-1.78);for(let[n,i,s]of Op)t=Math.min(t,Math.hypot(r-n,e-i)-s);return t}var Fp=[[-24,-10],[-9,-8.6],[2,-8.1],[7.4,-6.6],[9.88,-3.04],[9.22,1.35],[9.68,4.82],[7.34,8.33],[3.2,9.28],[.5,8.34],[-2.46,8.95],[-5.55,8.16],[-8.8,9.26],[-12.71,8.8],[-17.3,12.49],[-24,12.9]];function fl(r,e){let t=1/0;for(let n=1;n<Fp.length;n++){let[i,s]=Fp[n-1],[a,o]=Fp[n],h=a-i,l=o-s,d=ct.clamp(((r-i)*h+(e-s)*l)/(h*h+l*l),0,1),f=r-i-h*d,v=e-s-l*d;t=Math.min(t,f*f+v*v)}return 1.24+.14*Math.sin(r*1.27+e)-Math.sqrt(t)}function zp(r,e){let t=2.26-Math.hypot((r+3.1)*.39,e-8.75),n=1.5-Math.hypot((r-1.84)*.34,e-8.64),i=2.64-Math.hypot((r-7.37)*.87,(e-7.37)*.8);return Math.max(t,n,i)+Math.sin(r*1.32-e*.71)*.15}function Kv(r,e,t,n){let i=[],s=[],a=[],o=Math.ceil(t/e),h=o*2+1,l=f=>n&&Math.abs(f)===o?Math.sign(f)*105:f*e;for(let f=-o;f<=o;f++)for(let v=-o;v<=o;v++){let g=l(v),M=l(f),x=r(g,M);if(i.push(g,0,M),s.push(x),v===-o||f===-o)continue;let u=s.length-1,m=u-h-1;!n&&x+s[m]+s[u-1]+s[m+1]<0||a.push(m,u-1,u,m,u,m+1)}let d=new zt;return d.setAttribute("position",new st(i,3)),d.setAttribute("shore",new st(s,1)),d.setIndex(a),d.computeVertexNormals(),d}var $v=`
  varying vec3 vWater;
  varying vec4 vMirror;
  uniform sampler2D reflection;
  uniform float tide, chop, daylight, sunset, waterKind, rain, reflectionStrength;
  uniform vec3 lamps[4];
  uniform vec4 koi[3];
  uniform vec3 deepWater, shallowWater;

  float hashWater(vec2 p) {
    vec3 p3 = fract(p.xyx * vec3(.1031, .1030, .0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }
  float waveNoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f *= f * (3. - 2. * f);
    return mix(mix(hashWater(i), hashWater(i + vec2(1., 0.)), f.x),
               mix(hashWater(i + vec2(0., 1.)), hashWater(i + 1.), f.x), f.y);
  }

  // A sequence of stepped patches under the ripples, seen through the water.
  void drawKoi(inout vec3 color, vec2 p, vec4 pose, float phase) {
    vec2 delta = p - pose.xy;
    vec2 local = vec2(dot(delta, pose.zw), dot(delta, vec2(-pose.w, pose.z)));
    float u = local.x;
    float v = abs(local.y + max(0., -u) * .32 * sin(tide * 10. + phase));
    if (u < -.56 || u > .45) return;
    float halfWidth = u < -.35 ? .137 : u < -.19 ? .068 : u > .34 ? .085 : .127;
    if (v > halfWidth && (v > .204 || abs(u - .06) > .061)) return;
    float spot = sin(u * 14. + phase * 2. + local.y * 7.);
    vec3 tint = spot > .16 || v > .138 ? vec3(1.,.76,.47) : vec3(1.,.13,.03);
    if (u > .23 && u < .34 && v > .06) tint = vec3(.05,.03,.02);
    color = mix(color, tint * (.31 + daylight * .78), .93);
  }

  vec3 surface(vec3 lit, vec3 viewDir, vec2 p, float depth, float crest, float swell) {
    vec2 uv = vMirror.xy / vMirror.w * vec2(-.5, .5) + .5;
    vec2 ripple = vec2(swell - .5, crest - .5) * chop;
    vec3 mirrored = texture2D(reflection, uv + ripple * vec2(.019, .034)).rgb;
    float grazing = 1. - max(0., viewDir.y);
    float reflectivity = (.165 + .48 * grazing * grazing) * reflectionStrength;
    if (waterKind > 1.5) {
      for (int i = 0; i < 3; i++) drawKoi(lit, p + ripple * .09, koi[i], float(i));
    }
    vec3 col = mix(lit, mirrored * mix(vec3(.18,.25,.54), vec3(.77,.84,.89), daylight), reflectivity);
    float sea = 1. - step(.5, waterKind);
    float lightLevel = .19 + .81 * daylight;
    float moonlight = 1. - smoothstep(0., .42, daylight);
    col += vec3(.006, .046, .082) * moonlight * (.49 + .6 * swell + .23 * crest);
    float d = depth + .34 * (swell - .54) + .12 * (crest - .5);
    float edge = 1. - smoothstep(.08, .43, d);
    float surf = smoothstep(.58, .99, cos(d * 6.3 + tide * 1.46)) * smoothstep(.35, .73, crest);
    float foam = (edge * (.37 + .63 * crest) + surf * (1. - smoothstep(.6, 1.45, d))) * sea;
    col = mix(col, vec3(.67,.94,1.) * lightLevel, min(.94, foam));

    // Short glints in the direction of the sun and broken pools of lantern light.
    float spark = smoothstep(.72, .95, crest + (swell - .45) * .2);
    vec2 eye = viewDir.xz / max(length(viewDir.xz), .001);
    float path = smoothstep(.97, .998, dot(eye, vec2(.72,.694)));
    vec3 glimmer = mix(vec3(.54,.92,1.), vec3(1.65,.61,.21), sunset);
    col += glimmer * spark * lightLevel * (.14 + sea * (.27 + path * 1.24));
    if (daylight < .93) for (int i = 0; i < 4; i++) {
      vec2 source = lamps[i].xz - p;
      vec2 ray = source + viewDir.xz * lamps[i].y / max(.22, viewDir.y);
      vec2 spread = ray * vec2(1.8, .95) + ripple * .93;
      float falloff = 1. / (1. + 4. * dot(spread, spread));
      col += vec3(1.,.36,.065) * (1. - daylight) * falloff * (.22 + 2.6 * spark + .46 * smoothstep(.55,.82,crest));
    }
    if (rain > 0.) {
      vec2 cell = p * 1.15;
      float seed = hashWater(floor(cell));
      float phase = fract(tide * 1.6 + seed * 14.);
      vec2 center = vec2(seed, hashWater(floor(cell) + 37.)) - .5;
      float radius = length(fract(cell) - .5 + center * .29);
      float ring = 1. - smoothstep(.013, .059, abs(radius - phase * .36));
      col += vec3(.13,.27,.36) * (1. - phase) * ring * rain * (.29 + .71 * daylight) * smoothstep(.15,.48,seed);
    }
    return col;
  }
`;function Qv(r){let e=new Ko;return e.onBeforeCompile=t=>{Object.assign(t.uniforms,r),t.vertexShader=`attribute float shore; varying vec3 vWater; varying vec4 vMirror;
`+t.vertexShader.replace("#include <project_vertex>",`
        #include <project_vertex>
        vWater = vec3(position.xz, shore);
        vMirror = gl_Position;
      `),t.fragmentShader=t.fragmentShader.replace("#include <common>",`#include <common>
`+$v).replace("#include <color_fragment>",`
        vec2 p = floor(vWater.xy * 17.) / 17.;
        float depth = max(0., vWater.z);
        float stream = 1. - step(.5, abs(waterKind - 1.));
        float sea = 1. - step(.5, waterKind);
        // Arc length around the house keeps current speed stable at the bends.
        vec2 q = p - tide * vec2(.105,.17);
        if (stream > .5) q = vec2(atan(p.y, p.x) * 9.2 - tide, length(p));
        float swell = waveNoise(q * vec2(.81,1.14));
        vec2 wind = mix(vec2(1.6 * q.x - .87 * q.y, 6.24 * q.y + 3.51 * q.x), q * vec2(1.95,6.9), stream);
        float crest = waveNoise(wind + swell * 1.47 + tide * .29);
        float cap = waveNoise(wind * vec2(1.78,1.25) - tide * .37);
        crest = crest * .56 + cap * .44;
        float body = smoothstep(.04, mix(1.43, 3.55, sea), depth + .68 * (swell - .38));
        vec3 base = mix(shallowWater, deepWater, body);
        float caustic = abs(sin(p.x * 4. + swell * 6. + tide) + sin(p.y * 5. - swell * 2.1 - tide * .65));
        base += (1. - smoothstep(.03, .28, caustic)) * vec3(.046,.149,.106) * (1. - body);
        diffuseColor.rgb = base * (.46 + swell * .46 + crest * .24) * (.48 + daylight * .52);
      `).replace("#include <opaque_fragment>",`
        vec3 viewDir = inverseTransformDirection(vViewPosition, viewMatrix);
        outgoingLight = surface(outgoingLight + diffuseColor.rgb * .14, viewDir, p, depth, crest, swell);
        #include <opaque_fragment>
      `)},e}var O0={coastal:{depth:Jv,step:.48,extent:23,deep:"#034a87",shallow:"#20c9b4",kind:0,speed:.81,chop:1.2},cabin:{depth:fl,step:.32,extent:24,deep:"#114658",shallow:"#45a897",kind:1,speed:.91,chop:.83},washitsu:{depth:zp,step:.26,extent:12,deep:"#0c4346",shallow:"#398973",kind:2,speed:.48,chop:.52}};function B0(r,e){let t=new Gn(400,256),n={tide:{value:0},chop:{value:0},waterKind:{value:0},daylight:{value:1},sunset:{value:0},reflection:{value:t.texture},reflectionStrength:{value:1},deepWater:{value:new Ze},shallowWater:{value:new Ze},lamps:{value:Array.from({length:4},()=>new P)},koi:{value:Array.from({length:3},()=>new an)},rain:{value:0}},i=Qv(n),s=new Rn,a=new lt().makeScale(1,-1,1).setPosition(0,2*e,0),o=new P(-1,1,1),h=new lt,l=new lt,d=new Ze,f=new Ze,v=new tl("#ffffff",2.6);s.matrixAutoUpdate=!1,s.layers.set(1),v.layers.set(1),r.add(v);let g=!0,M=null,x=new Map;function u(_,S,w,A,C,z){let V=Math.sin(z),F=Math.cos(z),J=Math.hypot(A*V,C*F);n.koi.value[_].set(S+A*F,w+C*V,-A*V/J,C*F/J)}function m(_){return M?(n.tide.value=_*M.speed,M===O0.washitsu&&(u(0,-3.43,8.88,2.91,.87,_*.37+2.52),u(1,-3.05,8.41,2.7,-.72,_*.3+.13),u(2,7.19,7.33,1.43,1.74,_*.35+3.26)),!0):!1}return{setWorld(_,S,w,A,C){if(M=O0[_],!M)return;if(!x.has(_)){let F=Kv(M.depth,M.step,M.extent,_==="coastal"),J=new Gt(F,i);J.position.y=e,J.receiveShadow=!0,S.mesh.layers.enable(1),S.glowMesh?.layers.enable(1),S.snowCaps.layers.enable(1),S.group.add(J),x.set(_,J)}let z=A==="rain"||A==="storm",V={night:0,dusk:.64,day:1,dawn:.78}[w];n.waterKind.value=M.kind,m(C),n.rain.value=A==="storm"?1:z?.65:0,n.lamps.value.forEach((F,J)=>{let ae=S.lanterns[J];ae?F.set(ae[0],ae[1]-e,ae[2]):F.set(0,0,-200)}),n.deepWater.value.set(M.deep),n.shallowWater.value.set(M.shallow),n.daylight.value=V*(z?.57:1),n.sunset.value=w==="dusk"||w==="dawn"?1:0,n.chop.value=M.chop*(z?1.72:1),f.set({day:"#518dc5",dusk:"#c17585",dawn:"#fcaa95",night:"#293b63"}[w]),z&&f.multiplyScalar(.51),g=!0},tick:m,capture(_,S,w=1,A=!1){if(!M||(n.reflectionStrength.value=A?0:w,!n.reflectionStrength.value)||(S.updateMatrixWorld(),!g&&h.equals(S.matrixWorld)&&l.equals(S.projectionMatrix)))return;s.matrix.copy(a).multiply(S.matrixWorld).scale(o),s.projectionMatrix.copy(S.projectionMatrix),s.matrixWorldNeedsUpdate=!0;let C=_.getRenderTarget(),z=_.getClearAlpha(),V=_.shadowMap.needsUpdate;_.getClearColor(d);try{_.shadowMap.needsUpdate=!1,_.setRenderTarget(t),_.setClearColor(f,1),_.render(r,s),h.copy(S.matrixWorld),l.copy(S.projectionMatrix),g=!1}finally{_.setRenderTarget(C),_.setClearColor(d,z),_.shadowMap.needsUpdate=V}},dispose(){t.dispose(),i.dispose();for(let _ of x.values())_.geometry.dispose()}}}function k0(r,e){let t=new Sn;t.name="preview-courtyard",r.add(t);let n=new Vn(1,1,1),i=-.735,s=B0(t,i+.048),a=(L,me,j=0)=>{let G=Math.sin(L*127.1+me*311.7+j*73.9)*43758.5453;return G-Math.floor(G)},o=(L,me,j=0)=>L>-6.12-j&&L<6.12+j&&me>-4.72-j&&me<5.92+j,h=[[7.25,1.25],[8.6,1.25],[9.15,3.6],[8.6,6.4],[9.8,9.2],[13.2,12.6],[18.5,15.2]];function l(L,me){let j=1/0;for(let G=1;G<h.length;G++){let[q,Y]=h[G-1],[oe,Z]=h[G],Ue=oe-q,De=Z-Y,Me=Math.max(0,Math.min(1,((L-q)*Ue+(me-Y)*De)/(Ue*Ue+De*De)));j=Math.min(j,Math.hypot(L-q-Ue*Me,me-Y-De*Me))}return j}let d=new Uint8Array(new Uint32Array([287454020]).buffer)[0]===68;function f(L,me,j){return d?(4278190080|j<<16|me<<8|L)>>>0:(L<<24|me<<16|j<<8|255)>>>0}function v(L,me){let j=new Ze(L),G=new Ze(me),q=new Ze,Y=new Uint32Array(256);for(let oe=0;oe<256;oe++){let Z=q.copy(j).lerp(G,oe/255).getHex();Y[oe]=f(Z>>16&255,Z>>8&255,Z&255)}return Y}function g(L,me,j,G,q,Y,oe){for(let Z=0;Z<Y;Z++){let Ue=(G+Z)*me+j;for(let De=0;De<q;De++)L[Ue+De]=oe}}function M(L,me,j=3){let G=document.createElement("canvas");G.width=G.height=L;let q=G.getContext("2d"),Y=q.createImageData(L,L);me(new Uint32Array(Y.data.buffer),L),q.putImageData(Y,0,0);let oe=new bi(G);return oe.colorSpace=An,oe.wrapS=oe.wrapT=xa,oe.repeat.set(j,j),oe}let x={},u={meadow:()=>M(512,(L,me)=>{let j=v("#285d4d","#83a854");for(let G=0;G<me;G+=4)for(let q=0;q<me;q+=4){let Y=G/me*54,oe=q/me*54,Z=.43+Math.sin(Y*.47+oe*.16)*.18+Math.cos(oe*.37-Y*.29)*.13+a(Y,oe)*.14,Ue=Z<=0?0:Z>=1?255:Z*255+.5|0;g(L,me,G,q,4,4,j[Ue])}},6),forest:()=>M(512,(L,me)=>{let j=v("#3b5239","#677d50");for(let G=0;G<me;G+=4)for(let q=0;q<me;q+=4){let Y=G/me*64,oe=q/me*64,Z=.42+Math.sin(Y*.31+oe*.25)*.22+Math.cos(Y*.18-oe*.27)*.16+a(Y,oe,2)*.14,Ue=Z<=0?0:Z>=1?255:Z*255+.5|0;g(L,me,G,q,4,4,j[Ue])}},3),alpine:()=>M(512,(L,me)=>{let j=v("#b4c4d0","#e8eff4");for(let G=0;G<me;G+=4)for(let q=0;q<me;q+=4){let Y=G/me*30,oe=q/me*30,Ue=.5+Math.sin(Y*.28+oe*.19)*.28+Math.cos(oe*.31-Y*.14)*.18+a(Y,oe,7)*.08,De=Ue<=0?0:Ue>=1?255:Ue*255+.5|0;g(L,me,G,q,4,4,j[De])}},2),city:()=>M(256,(L,me)=>{let j=v("#3b414a","#525a66");for(let G=0;G<me;G+=4)for(let q=0;q<me;q+=4){let Y=G%32===0||q%32===0?.18:0,oe=.35+a(G,q,5)*.35+Y,Z=oe<=0?0:oe>=1?255:oe*255+.5|0;g(L,me,G,q,4,4,j[Z])}},6),zen:()=>M(512,(L,me)=>{let j=v("#cfc9b7","#e3decb");for(let G=0;G<me;G+=2)for(let q=0;q<me;q+=4){let oe=(Math.sin(q/me*Math.PI*36+Math.sin(G/me*Math.PI*4)*1.4)*.5+.5)*.72+a(G,q,9)*.22,Z=oe<=0?0:oe>=1?255:oe*255+.5|0;g(L,me,G,q,2,4,j[Z])}},4),snow:()=>M(256,(L,me)=>{let j=v("#d8e3e8","#f6f9f7");for(let G=0;G<me;G+=4)for(let q=0;q<me;q+=4){let Y=.4+a(G,q)*.6,oe=Y<=0?0:Y>=1?255:Y*255+.5|0;g(L,me,G,q,4,4,j[oe])}},3)},m=new oi(210,210),_=new Wn({roughness:.96}),S=new Gt(m,_);S.rotation.x=-Math.PI/2,S.position.y=i,S.receiveShadow=!0,t.add(S);let w=[n,m],A=[_],C=[],z={};function V(L){let me=new Sn;me.name=`world-${L}`,me.visible=!1,t.add(me);let j=[],G=[],q=[],Y=[],oe=(Xe,$e,de,He,at,xt,Ie,Qe=0,ot=!1)=>j.push({x:Xe,y:$e,z:de,w:He,h:at,d:xt,tint:Ie,angle:Qe,snowCap:ot}),Z=(Xe,$e,de,He,at,xt,Ie="#ffe0a1",Qe)=>q.push({x:Xe,y:$e,z:de,w:He,h:at,d:xt,tint:Ie,daylight:Qe});function Ue(Xe,$e){for(let de=-6.3;de<=6.35;de+=.5)for(let He of[-4.88,6.06])oe(de,i+.028,He,.48,.095,.44,a(de,He)>.5?Xe:$e);for(let de=-4.4;de<=5.8;de+=.5)for(let He of[-6.32,6.32])He>0&&de>-.3&&de<2.75||oe(He,i+.028,de,.44,.095,.48,Xe);oe(7.32,-.632,1.25,.64,.19,2.6,$e,0,!0)}function De(Xe,$e,de="#8f7252",He="#6f563d",at="#779267",xt="#8aa376",Ie="#ddb2b0",Qe="#e7c7a0"){oe(Xe,1.42,$e,2.46,.21,.36,de,0,!0),oe(Xe,1.54,$e,2.38,.04,.29,He,0,!0);for(let ot of[-.88,.88])oe(Xe+ot,1.2,$e+.02,.11,.44,.11,He,0,!0);for(let ot=0;ot<9;ot++){let qt=Xe-1.04+ot*.26,Ct=$e+(a(ot,71)-.5)*.18,Pt=.22+a(ot,72)*.24;oe(qt,1.58+Pt/2,Ct,.055,Pt,.055,ot%2?at:xt,0,!0),oe(qt,1.62+Pt,Ct,.16,.13,.16,ot%3?Ie:Qe,0,!0),oe(qt-.07,1.56+Pt*.45,Ct+.02,.1,.075,.085,ot%2?xt:at,0,!0)}oe(Xe+.56,1.56,$e+.21,.24,.04,.22,He,0,!0),oe(Xe+.56,1.65,$e+.28,.13,.15,.13,He,0,!0),Z(Xe+.56,1.76,$e+.28,.1,.13,.1,"#ffdfa0"),oe(Xe+.56,1.84,$e+.28,.19,.048,.19,He,0,!0)}function Me(Xe,$e,de=1,He="#9d9a84",at="#5f4a35",xt="#ffe0a1"){let Ie=i;oe(Xe,Ie+.1*de,$e,.49*de,.2*de,.49*de,He,0,!0),oe(Xe,Ie+.4*de,$e,.22*de,.5*de,.22*de,at);for(let Qe of[.62,1.08])oe(Xe,Ie+Qe*de,$e,.5*de,.09*de,.5*de,at,0,!0);for(let Qe of[-.18,.18])for(let ot of[-.18,.18])oe(Xe+Qe*de,Ie+.85*de,$e+ot*de,.055*de,.42*de,.055*de,at);Z(Xe,Ie+.85*de,$e,.33*de,.39*de,.33*de,xt),G.push([Xe,Ie+.85*de,$e]),oe(Xe,Ie+1.17*de,$e,.36*de,.115*de,.36*de,He,0,!0),oe(Xe,Ie+1.27*de,$e,.14*de,.11*de,.14*de,at,0,!0)}let ge=["#214f41","#326946","#4a8654","#79a448","#a5bc5d"];function W(Xe,$e,de,He,at,xt){let Ie=xt.length-1;for(let Qe=0;Qe<3;Qe++){let ot=[.73,.92,.63][Qe]*He,qt=Xe+(a(at,Qe)-.5)*He*.34,Ct=de+(a(Qe,at)-.5)*He*.26,Pt=$e+Qe*.39*He,Kt=xt[Math.min(Ie,Qe+(at%3===0?1:0))];oe(qt,Pt,Ct,ot*2,He*.49,ot*1.27,Kt,0,!0),oe(qt,Pt+.014,Ct,ot*1.32,He*.47,ot*2,Kt,0,!0);for(let T=0;T<6;T++){let dt=T*Math.PI/3+at+Qe,Et=qt+Math.cos(dt)*ot,yn=Ct+Math.sin(dt)*ot,Ti=(.29+a(at+T,Qe)*.33)*He,N=Math.min(Ie,Qe+Math.floor(a(at,T,Qe)*2.8));oe(Et,Pt+He*(a(T,Qe,at)-.35)*.3,yn,Ti,Ti*.85,Ti,xt[N],0,!0)}}oe(Xe,$e+He*1.05,de,.86*He,.24*He,.92*He,xt[Ie-1],0,!0)}function ut(Xe,$e,de,He,at=ge,xt="#714733"){oe(Xe,i+1.47*de,$e,.39*de,2.94*de,.39*de,xt),oe(Xe,i+.37*de,$e,.53*de,.74*de,.53*de,xt);for(let Ie=0;Ie<4;Ie++){let Qe=Ie*Math.PI/2+He,ot=Math.cos(Qe)*de,qt=Math.sin(Qe)*de,Ct=i+(1.23+Ie*.26)*de;for(let Pt=0;Pt<3;Pt++)oe(Xe+ot*(.15+Pt*.28),Ct+Pt*.29*de,$e+qt*(.15+Pt*.28),.39*de,.42*de,.39*de,xt);W(Xe+ot*.92,Ct+de*.87,$e+qt*.92,de*(.68+a(He,Ie)*.42),He+Ie,at)}W(Xe,i+3.02*de,$e,1.14*de,He+7,at)}function Nt(Xe,$e,de,He,at=["#2d4e3e","#386049","#477255","#244033","#568160"],xt="#5d4736"){oe(Xe,i+1.5*de,$e,.26*de,3*de,.26*de,xt);for(let Ie=0;Ie<7;Ie++){let Qe=(1.88-Ie*.244)*de,ot=i+(1.22+Ie*.64)*de,qt=at[Ie%3];oe(Xe,ot,$e,1.8*Qe,.82*de,1.18*Qe,qt,0,!0),oe(Xe,ot+.048,$e,1.2*Qe,.78*de,1.85*Qe,qt,0,!0);for(let Ct=0;Ct<10;Ct++){let Pt=Ct*Math.PI/5+He+Ie,Kt=Xe+Math.cos(Pt)*Qe*.81,T=$e+Math.sin(Pt)*Qe*.81,dt=Qe*(.32+.3*a(Ct,He,Ie));oe(Kt,ot-a(He,Ie,Ct)*.24,T,dt,.49*de,dt,at[(Ct+Ie)%at.length],0,!0)}}oe(Xe,i+5.65*de,$e,.32*de,.65*de,.32*de,at[2],0,!0)}function It(Xe,$e,de=1,He=0,at=["#fff1c7","#ff9c84","#ffc342"],xt=i){for(let Ie=0;Ie<3;Ie++){let Qe=Xe+(a(Ie,He,2)-.5)*.58*de,ot=$e+(a(Ie,3,He)-.5)*.48*de,qt=(.25+a(Ie,He,4)*.27)*de,Ct=xt+qt;oe(Qe,xt+qt/2,ot,.043*de,qt,.043*de,"#578446"),oe(Qe-.058*de,xt+qt*.44,ot,.17*de,.08*de,.103*de,"#90b349",He+Ie);let Pt=at[(Ie+Math.floor(He))%at.length];oe(Qe,Ct,ot,.23*de,.1*de,.1*de,Pt,0,!0),oe(Qe,Ct+.009,ot,.1*de,.104*de,.23*de,Pt,0,!0),oe(Qe,Ct+.068*de,ot,.09*de,.058*de,.09*de,"#f8ad2e")}}function ln(Xe,$e,de,He,at=i,xt=ge){let Ie=at+.11*de;oe(Xe,Ie,$e,de,.32*de,.85*de,xt[0],0,!0);for(let Qe=0;Qe<7;Qe++){let ot=Qe*2.4+He,qt=Qe*de*.082,Ct=(.28+a(He,Qe)*.28)*de,Pt=(1.18-Qe*.105)*Ct;oe(Xe+Math.sin(ot)*qt,Ie+Pt*.55,$e+Math.cos(ot)*qt,Ct,Pt,.89*Ct,xt[1+Math.floor(a(Qe,He)*(xt.length-1))],0,!0)}}function pn(Xe){G.length&&e?.(me,G,L==="loft"?4.25:5.6);let $e=new Wn({roughness:Xe.roughness??.96,metalness:Xe.metalness??.02});A.push($e);let de=new In(n,$e,Math.max(1,j.length)),He=new lt,at=new P,xt=new _n,Ie=new P,Qe=new Ze;j.forEach((Et,yn)=>{at.set(Et.x,Et.y,Et.z),Ie.set(Et.w,Et.h,Et.d),xt.setFromAxisAngle(En.DEFAULT_UP,Et.angle),de.setMatrixAt(yn,He.compose(at,xt,Ie)),de.setColorAt(yn,Qe.set(Et.tint))}),de.count=j.length,de.castShadow=!0,de.receiveShadow=!0,de.computeBoundingSphere(),me.add(de),C.push(de);let ot=null,qt=null,Ct=null;if(q.length&&(qt=new Tn({color:"#ffffff",toneMapped:!1}),A.push(qt),ot=new In(n,qt,q.length),q.forEach((Et,yn)=>{at.set(Et.x,Et.y,Et.z),Ie.set(Et.w,Et.h,Et.d),xt.identity(),ot.setMatrixAt(yn,He.compose(at,xt,Ie)),ot.setColorAt(yn,Qe.set(Et.tint))}),ot.computeBoundingSphere(),me.add(ot),C.push(ot),L==="loft")){let Et=ot.instanceColor,yn=Et.array.slice();q.forEach((he,Ae)=>{he.daylight&&ot.setColorAt(Ae,Qe.set(he.daylight))});let Ti=Et.array.slice(),N;Ct=he=>{if(N===he)return;N=he;let Ae={day:0,dawn:.28,dusk:.73,night:1}[he];for(let Re=0;Re<Ti.length;Re++)Et.array[Re]=ct.lerp(Ti[Re],yn[Re],Ae);Et.needsUpdate=!0}}let Pt=new Map;j.filter(Et=>Et.snowCap).forEach(Et=>{let yn=`${Et.x.toFixed(1)}:${Et.z.toFixed(1)}`;(!Pt.has(yn)||Pt.get(yn).y<Et.y)&&Pt.set(yn,Et)});let Kt=new Wn({color:"#ffffff",roughness:.96});A.push(Kt);let T=new Ze("#edf4f6"),dt=new In(n,Kt,Math.max(1,Pt.size));Pt.size===0&&dt.setColorAt(0,T),[...Pt.values()].forEach((Et,yn)=>{at.set(Et.x,Et.y+Et.h/2+.026,Et.z),Ie.set(Et.w*1.01,.064,Et.d*1.01),xt.identity(),dt.setMatrixAt(yn,He.compose(at,xt,Ie)),dt.setColorAt(yn,T)}),dt.count=Pt.size,dt.receiveShadow=!0,dt.computeBoundingSphere(),dt.visible=!1,me.add(dt),C.push(dt),z[L]={group:me,mesh:de,material:$e,glowMesh:ot,glowMat:qt,setWindows:Ct,lanterns:G,snowCaps:dt,animated:Y,textureKey:Xe.textureKey,roughness:Xe.roughness??.96,lawnTint:Xe.lawnTint||"#ffffff",ambientParticleColor:Xe.ambientParticleColor||"#ffe4a2",ambientAlwaysOn:!!Xe.ambientAlwaysOn}}return{group:me,box:oe,glowBox:Z,lanterns:G,animated:Y,foundationBorder:Ue,windowBox:De,stoneLantern:Me,broadleafTree:ut,pineTree:Nt,flowerCluster:It,shrub:ln,finalize:pn}}function F(){let L=V("classic");L.foundationBorder("#a09579","#8a836d");let me=["#d3b998","#e5cda8","#b3aaa0","#d9c8ac"];for(let Z=7.2;Z<19.5;Z+=.54)for(let Ue=-.2;Ue<17;Ue+=.49){let De=l(Z,Ue);if(De>1.24||o(Z,Ue,.1))continue;let ge=De>.96?.15+a(Z,Ue)*.21:.48+a(Z,Ue)*.05,W=me[Math.floor(a(Z,Ue,1)*me.length)];L.box(Z,i+.028,Ue,ge,.076,ge*.91,W,(a(Z,Ue,23)-.5)*.18,!0)}for(let Z of[-1.25,1.25])L.box(9.2+Z,i+1.35,3.3,.18,2.7,.18,"#7e5e40",0,!0),L.box(9.2+Z,i+1.35,4.4,.18,2.7,.18,"#7e5e40",0,!0),L.box(9.2+Z,i+2.72,3.85,.18,.18,1.5,"#8f6c49",0,!0);for(let Z=0;Z<5;Z++)L.box(9.2,i+2.86,3.15+Z*.35,3.1,.12,.14,"#9d7954",0,!0);for(let Z=0;Z<27;Z++){let Ue=7.84+Z%9*.34,De=3.24+Math.floor(Z/9)*.54,Me=.33+a(Z,78)*.29;if(L.box(Ue,i+2.94,De,Me,.21+Me*.23,Me,Z%3?"#598342":"#87ae4b",0,!0),Z%3!==0&&L.box(Ue,i+3.16,De,.21,.16,.21,Z%2?"#db6883":"#ffa19e",0,!0),!(Z<17))for(let ge=0;ge<2+a(Z,2)*4;ge++)L.box(Ue+Math.sin(ge)*.056,i+2.92-ge*.17,De+.22,.17,.21,.16,ge%3?"#538044":"#d77796")}L.box(9.2,i+2.54,3.85,.05,.32,.05,"#4b3b2d"),L.glowBox(9.2,i+2.34,3.85,.21,.27,.21,"#ffe2a2"),L.lanterns.push([9.2,i+2.34,3.85]),L.box(9.2,i+2.46,3.85,.24,.05,.24,"#5d4834");let j=["#914852","#c55e77","#e78389","#f7aba1","#ffd1b2"],G=["#765a2f","#b5722b","#e9a735","#ffca49","#ffda72"],q=["#174144","#235852","#286957","#438567","#60965e"];for(let Z=0;Z<16;Z++){let Ue=-20+Z%8*4.75,De=-15-a(Z,91)*6;L.broadleafTree(Z<8?Ue:De,Z<8?De:Ue,1.35+a(Z,73)*.82,Z+14,q)}for(let[Z,Ue,De,Me,ge]of[[-9.7,-4.8,1.22,1],[-5.7,-10.8,1.32,2],[-9.1,-9.2,1.55,11,q],[.3,-10.4,1.26,8],[5.7,-10.5,1.36,3,q],[8.9,-5.5,1.56,4],[-10.7,1.5,1.62,6,j],[-13.1,6.2,1.24,5],[13.1,-.4,1.58,9],[-8.8,4.6,.91,10],[7.8,-6.4,1.05,41,G],[-8.6,-1.1,1.06,42]])L.broadleafTree(Z,Ue,De,Me,ge);for(let Z=0;Z<72;Z++){let Ue=-10+Z%24*.91,De=7.72+a(Z,44)*3.5,Me=Z<24?Ue:Z<48?-De:De,ge=Z<24?-De:Ue;l(Me,ge)<1.5||Me<-6&&ge>5||L.shrub(Me,ge,1.1+a(Z,61)*1.75,Z,i,Z%3?void 0:q)}for(let Z=0;Z<55;Z++){let Ue=Z<28,De=Ue?-6.38+Z*.47:Z<42?-6.72:6.73,Me=Ue?6.59:-4.71+(Z<42?Z-28:Z-42)*.8;if(!Ue&&De>0&&Me>-.9&&Me<3.23)continue;let ge=.54+a(Z,37)*.79,W=De+(a(Z,6)-.5)*.36,ut=Me+(a(Z,2)-.5)*.29;L.shrub(W,ut,ge,Z),L.flowerCluster(W,ut,.84+a(Z,53)*.35,Z,Z%4?void 0:["#8f79d9","#e3c8ff","#b38bde"],i+.28*ge),Ue&&Z%3===0&&L.shrub(De,Me+.6,.54+a(Z,52)*.6,Z+30,i,q)}for(let[Z,Ue,De]of[[-4.2,9.4,1.38],[.4,11.1,1.25],[5.3,8.68,.8],[11.56,6.4,1.48]])for(let Me=0;Me<12;Me++){let ge=Z+(a(Me,73)-.5)*3.7,W=Ue+(a(Me,74)-.5)*2.3;L.shrub(ge,W,De*(.6+a(Me,47)),Me,i,Me%2?q:void 0),L.flowerCluster(ge,W,1.15,Me,void 0,i+De*.33)}for(let Z=0;Z<320;Z++){let Ue=a(Z,1)*26-12,De=a(Z,2)*22-9;if(!(o(Ue,De,.62)||l(Ue,De)<1.25)){Z%4===0&&L.flowerCluster(Ue,De,.61,Z);for(let Me=0;Me<3;Me++){let ge=.08+a(Ue,De,Me)*.15;L.box(Ue+Me*.1,i+ge/2,De+Me%2*.09,.075,ge,.088,Me%2?"#92ad58":"#577f48")}}}let Y=-7.63,oe=6.94;L.box(Y,i+.025,oe,2.45,.055,1.42,"#aaa58f",0,!0);for(let Z=0;Z<3;Z++)L.box(Y,i+.5,oe+(Z-1)*.31,2.11,.095,.29,Z%2?"#ad7550":"#cb9463",0,!0);for(let Z of[-.91,.91])L.box(Y+Z,i+.65,oe-.41,.13,1.3,.13,"#674132"),L.box(Y+Z,i+.39,oe+.38,.13,.74,.13,"#674132"),L.box(Y+Z,i+.79,oe,.18,.09,.98,"#bd8453",0,!0);for(let Z=0;Z<3;Z++)L.box(Y,i+.86+Z*.18,oe-.42,2.12,.136,.11,"#c58b5b",0,!0);L.box(Y+.45,i+.63,oe,.58,.16,.61,"#cc6c4a",0,!0),L.stoneLantern(-5.64,7.24,1.24),L.stoneLantern(.05,7.16,1.04),L.stoneLantern(5.68,6.55,1.08),L.stoneLantern(7.24,-1.1,1.2),L.stoneLantern(-7.1,3.6,1.3),L.stoneLantern(-10.55,4.05,1),L.stoneLantern(8.55,2.1,.92),L.stoneLantern(11.95,11.45,.88),L.stoneLantern(-4.55,-5.35,.82),L.windowBox(-3.6,-4.78);for(let Z of[-1,1]){let Ue=Z<0?-5.1:-2.05;for(let De=0;De<8;De++){let Me=1.75+De*.3,ge=-4.65+(a(De,Z+80)-.5)*.05;L.box(Ue+Z*.03,Me,ge,.15,.11,.07,De%2?"#6f8b60":"#7e9a69",0,!0),De%3===1&&L.box(Ue+Z*.02,Me+.06,ge+.02,.11,.08,.06,"#d9b47e",0,!0)}}for(let Z=0;Z<13;Z++){let Ue=-10.5+Z*1.48;if(L.box(Ue,i+.54,-7.1,.11,1.08,.11,"#c2bfa6"),Z<12)for(let De of[.36,.77])L.box(Ue+.74,i+De,-7.1,1.47,.095,.085,"#d2ceb5",0,De>.5)}L.finalize({textureKey:"meadow",roughness:.96,ambientParticleColor:"#ffe4a2"})}function J(){let L=V("cabin");L.foundationBorder("#73795e","#5b624b");for(let j=-40;j<=40;j++)for(let G=-35;G<=35;G++){let q=j*.41,Y=G*.41,oe=fl(q,Y);if(oe<-.36||oe>.21||q>6&&Math.abs(Y-1.25)<1.2)continue;let Z=a(j,G,12);if(Z<.18)continue;let Ue=.12+Z*.32,De=Z>.75?"#747d6c":"#515f55";L.box(q,i+Ue/2,Y,.435,Ue,.435,De,0,!0),oe<=0&&Z>.57&&(L.box(q,i+Ue,Y,.407,.085,.414,"#779a41",0,!0),Z>.78&&L.shrub(q,Y,.46,j,i+Ue))}for(let[j,G]of[[-5.68,8.33],[-3.91,9.54],[-1.9,8.26],[.45,9],[9.15,4.47],[9.22,-.75]])for(let q=0;q<3;q++){let Y=.51-q*.109;L.box(j+q*.28,i+.07,G-q*.18,Y,Y*.63,Y,q?"#586460":"#8d968b",0,!0),L.box(j+q*.28,i+.054,G-q*.18+Y*.49,Y*1.1,.024,.065,"#c8f5e6")}for(let j=0;j<15;j++){let G=7.09+j*.337,q=i+.18+Math.sin(j/14*Math.PI)*.41;L.box(G,q,1.25,.324,.15,1.93,j%3?"#aa6a3e":"#bb8551",0,!0);for(let Y of[.35,2.15])j%2===0&&(L.box(G,q+.236,Y,.111,.829,.116,"#633c2a"),L.box(G,q+.67,Y,.163,.088,.171,"#cc8944",0,!0)),L.box(G,q+.52,Y,.349,.114,.128,"#864a2c",0,!0)}for(let[j,G,q,Y]of[[-9.5,-5.2,1.35,1],[-6.2,-9.6,1.5,2],[-3.2,-10.8,1.3,3],[.8,-9.8,1.45,4],[5.2,-9.2,1.55,5],[9.8,-8.5,1.4,6],[-12.5,-1.8,1.45,7],[-11.2,3.8,1.25,8],[-14.8,8.2,1.35,9],[14.8,-3.5,1.45,10],[16.2,2.8,1.55,11],[14.5,8.5,1.35,12],[-16.5,-11.5,2,13],[-8.5,-16.5,2.1,14],[2.5,-17.5,2.2,15],[13.5,-14.5,2,16],[-19.5,1.5,1.85,17],[19.8,-7.2,1.9,18]])L.pineTree(j,G,q,Y);L.broadleafTree(-7.6,-7.8,1.05,21,["#658852","#88a45c","#c8a45a","#527345","#a99953"],"#d7d0be"),L.broadleafTree(7.8,-6.2,.95,22,["#587d4b","#779759","#bd9852","#47693f"],"#d7d0be");let me=["#203d35","#2e5b40","#4a743f","#6d8e45","#8ba44d"];for(let j=0;j<38;j++){let G=-7.5+j*.41,q=6.25+a(j,7)*.68;L.shrub(G,q,.6+a(j,93)*.49,j,i,me),j%3===0&&L.flowerCluster(G,q,.76,j,["#ecc16b","#d7ddac","#ffa57b"],i+.25)}for(let j=0;j<32;j++){let G=j%2?-7.8:7.83,q=j*.46-8;G>0&&q>-.6&&q<2.97||fl(G,q)>-.33||L.shrub(G,q,(G>0?.67:1.24)+a(j,117)*.72,j,i,me)}for(let[j,G]of[[-7.2,3.2],[-6.8,3.6],[-4.4,6.61],[2.4,6.97],[7.4,4.4],[-7.4,-3.2]])for(let q=0;q<3;q++){let Y=j+q*.31,oe=G+q%2*.29,Z=.47+a(q,G)*.43;L.box(Y,i+Z/2,oe,.112,Z,.12,"#e6dec8"),L.box(Y,i+Z,oe,.38,.16,.38,"#d33e28",0,!0),L.box(Y,i+Z+.116,oe,.256,.112,.256,"#ef6941",0,!0),L.box(Y+.054,i+Z+.18,oe+.048,.082,.045,.071,"#fff3d8")}for(let j=0;j<3;j++)for(let G=0;G<5-j;G++){let q=-7.69+(G+j*.5)*.32,Y=i+.17+j*.32;L.box(q,Y,5.1,.315,.31,1.41,"#774332",0,!0),L.box(q,Y,5.817,.25,.25,.035,"#c19961"),L.box(q,Y,5.849,.108,.12,.033,"#965933")}L.stoneLantern(-3.1,6.81,1.23,"#64513a","#322824","#ffb147"),L.stoneLantern(4.7,6.89,1.3,"#64513a","#322824","#ffb147"),L.stoneLantern(-7.4,6.2,.95,"#7d8274","#4f4030","#ffd98a"),L.stoneLantern(7.7,-.4,.9,"#7d8274","#4f4030","#ffd98a"),L.stoneLantern(12.6,2.7,.9,"#7d8274","#4f4030","#ffd98a"),L.stoneLantern(-4.4,-5.6,.85,"#7d8274","#4f4030","#ffd98a"),L.windowBox(-3.6,-4.78,"#6f5036","#4c3624","#4c7548","#6f925b","#e8c488","#d78b72");for(let j=0;j<160;j++){let G=a(j,41)*30-15,q=a(j,42)*28-13;if(o(G,q,.7)||fl(G,q)>-.18)continue;let Y=.2+a(j,43)*.28;L.box(G,i+Y/2,q,.22,Y,.22,j%3?"#4b6f47":"#648653",a(j,44),!0),j%9===0&&L.flowerCluster(G,q,.65,j,["#f0dca8","#e5c19c","#d8e5b8"])}L.finalize({textureKey:"forest",roughness:.98,ambientParticleColor:"#c8f09c",ambientAlwaysOn:!0})}function ae(){let L=V("coastal");for(let Y=-19;Y<=19;Y++)for(let oe=-16;oe<=16;oe++){let Z=Y*.49,Ue=oe*.49,De=Bp(Z,Ue),Me=o(Z,Ue,.32)||Z<-5&&Z>-8.16&&Ue>4.18&&Ue<6.77;if(De>.18&&!Me)continue;let ge=Me||De<-.95?.42:De<-.24?.235:.133,W=De<-.24?"#ebd19e":"#d3ac79";L.box(Z,i+ge/2,Ue,.49,ge,.49,ge<.4?W:a(Z,Ue)>.5?"#e6e3d3":"#d6d4c3",0,!0)}L.foundationBorder("#dcdad0","#c9cfc7");for(let Y=0;Y<14;Y++){let oe=7.1+Y*.62;if(L.box(oe,i+.44,1.25,.52,.1,2.35,Y%2?"#cbb28c":"#bfa37a",0,!0),Y%3===0)for(let Z of[-1.05,1.05])L.box(oe,i+.46,1.25+Z,.16,1.12,.16,"#856a4c",0,!0),L.box(oe,i+1.04,1.25+Z,.2,.08,.2,"#f4f2e8",0,!0)}for(let Y of[-1.05,1.05])L.box(11.1,i+.86,1.25+Y,8.2,.05,.05,"#dfd3b8");for(let Y=-4.35;Y<=4.4;Y+=1.45)L.box(Y,i+.78,-6.2,.24,.76,.24,"#f4f3ea",0,!0),Y<4.2&&L.box(Y+.72,i+1.12,-6.2,1.46,.12,.22,"#4e869c",0,!0);let[me,j]=Hh;for(let Y=-2;Y<=2;Y++)for(let oe=-2;oe<=2;oe++){let Z=Math.hypot(Y,oe);if(Z>2.35)continue;let Ue=.3+(2.5-Z)*.34;L.box(me+Y*.73,i+Ue/2,j+oe*.73,.747,Ue,.747,(Y+oe)%2?"#7f8689":"#6c757a",0,!0)}for(let Y=0;Y<7;Y++){let oe=1.3-Y*.074;L.box(me,i+1.04+Y*.526,j,oe,.53,oe,Y%2?"#ca3935":"#fff2d5"),(Y===2||Y===4)&&L.box(me,i+1.04+Y*.526,j+oe/2,.22,.3,.04,"#344e5c")}L.box(me,i+4.49,j,1.46,.143,1.46,"#34536a",0,!0),L.glowBox(me,i+4.89,j,.75,.64,.75,"#ffe898"),L.lanterns.push([me,i+4.89,j]);for(let Y of[-1,1])for(let oe of[-.39,.39])L.box(me+Y*.39,i+4.89,j+oe,.068,.68,.068,"#22455a");L.box(me,i+5.31,j,1.21,.23,1.21,"#bd3b35",0,!0),L.box(me,i+5.53,j,.74,.26,.74,"#d94d3b",0,!0),L.box(me,i+5.81,j,.19,.36,.19,"#34536a",0,!0);for(let[Y,oe,Z]of Op)L.box(Y,i+.65*Z,oe,2.2*Z,1.3*Z,1.8*Z,"#818a8e",.3,!0),L.box(Y+.4*Z,i+1.2*Z,oe-.3*Z,1.2*Z,.9*Z,1.2*Z,"#949ca0",.2,!0);for(let[Y,oe,Z,Ue]of[[-6.76,-3.62,.95,31],[-7.5,4.8,.9,32],[6.6,-4.24,1,33]])L.broadleafTree(Y,oe,Z,Ue,["#58856d","#6e9a81","#85ab92","#476e5c"],"#9c8d74");let G=["#21535c","#328478","#54a17d","#76b092"];for(let Y=0;Y<23;Y++){let oe=Y*.49-5.27,Z=6.57-.018*oe*oe;L.box(oe,i+.192,Z,.49,.384,.61,"#dab988",0,!0),L.shrub(oe,Z,.56+.32*a(Y,74),Y,i+.426,G),L.flowerCluster(oe,Z,.86,Y+70,["#ee4973","#fff0dd","#ee778e"],i+.58)}for(let Y of[-3.67,3.92,6.8]){let oe=Y>5?-1.42:6.37-.018*Y*Y;L.stoneLantern(Y,oe,1.34,"#f3ebda","#28566a","#ffe5a2")}L.box(-7.1,i+.55,6.2,1.9,.12,.9,"#f3eee2",-.22,!0),L.box(-7.8,i+.78,6.05,.5,.42,.88,"#568fa4",-.22,!0),L.box(-6.6,i+1.45,6.36,.1,2.3,.1,"#c7ab82");for(let Y=-3;Y<=3;Y++)for(let oe=-3;oe<=3;oe++){if(Math.hypot(Y,oe)>3.3)continue;let Z=Math.hypot(Y,oe)*.08;L.box(-6.6+Y*.34,i+2.65-Z,6.36+oe*.34,.34,.1,.34,(Math.abs(Y)+Math.abs(oe))%2?"#f6f2e8":"#4b8ea4",0,!0)}L.stoneLantern(7.8,-.35,.9,"#ebe8dc","#4a7f94","#ffe7a8"),L.stoneLantern(14.5,2.4,.85,"#ebe8dc","#4a7f94","#ffe7a8"),L.windowBox(-3.6,-4.78,"#5e8d9b","#3d6f84","#5c8c72","#7aa68d","#e37c8b","#f6f2e8");function q(Y,oe,Z,Ue,De="#e7e2d5",Me="#ffffff"){let ge=new Sn;ge.position.set(Y,i+.12,oe);let W=new Wn({roughness:.7});A.push(W);let ut=[[0,.12,0,1.76,.35,.71,De],[0,.28,0,1.99,.2,.74,"#a44332"],[0,.42,0,1.63,.1,.68,"#efd3a0"],[.035,1.5,0,.074,2.25,.074,"#8b6d4c"],[.24,2.54,0,.39,.139,.08,"#e6502c"]];for(let de=0;de<8;de++){let He=.89-de*.107;ut.push([.119+He/2,.643+de*.239,0,He,.24,.088,Me]),de<6&&ut.push([-.06-He*.44,.642+de*.239,0,He*.88,.24,.088,de===1?"#297d98":"#f3cc87"])}let Nt=new In(n,W,ut.length),It=new lt,ln=new P,pn=new _n,Xe=new P,$e=new Ze;ut.forEach((de,He)=>{ln.set(de[0]*Z,de[1]*Z,de[2]*Z),Xe.set(de[3]*Z,de[4]*Z,de[5]*Z),Nt.setMatrixAt(He,It.compose(ln,pn,Xe)),Nt.setColorAt(He,$e.set(de[6]))}),Nt.castShadow=!0,ge.add(Nt),L.group.add(ge),C.push(Nt),L.animated.push({update(de){ge.position.y=i+.034+Math.sin(de*1.4+Ue)*.043,ge.rotation.z=Math.sin(de*1.1+Ue)*.06,ge.rotation.y=Math.sin(de*.25+Ue)*.15+.27}})}q(-18.7,-9.35,.97,.4),q(5.46,-15.71,1.18,2.2,"#c86c5a","#faf5ea"),q(9.5,13.8,.92,4.1),L.finalize({roughness:.72,ambientParticleColor:"#e8fbff",ambientAlwaysOn:!0})}function ie(){let L=V("french");for(let Me=-8.2;Me<=9.2;Me+=.92)for(let ge=-7;ge<=8.2;ge+=.92){let W=Math.hypot((Me-.4)/8.8,(ge-.5)/7.8)+(a(Me,ge,25)-.5)*.14;if(W>1.03)continue;let ut=W>.84?.28:.48,Nt=W>.88?"#8e96a1":a(Me,ge)>.5?"#d8d1c2":"#cbc4b4";L.box(Me,i+ut/2,ge,.94,ut,.94,Nt,0,!0)}L.foundationBorder("#d9d2c3","#c8c0b0");let me=["#243858","#2e515b","#447075","#6c9895"];for(let Me of[-4.8,-3.51,-.35,.94,2.23,3.52,4.81]){let ge=6.57-Me*Me*.017;L.box(Me,i+.67,ge,.18,.77,.23,"#ded4ba",0,!0),L.box(Me,i+1.086,ge,.289,.107,.31,"#b19568",0,!0),L.shrub(Me+.164,ge+.171,.82,Me,i+.33,me),L.flowerCluster(Me,ge+.174,.867,Me+8,["#ffeaec","#cf80a3","#9898ff"],i+.56),!(Me===-3.51||Me===4.81)&&L.box(Me+.645,i+.963,ge-.022*Me,1.31,.112,.169,"#eae0c8",.034*Me,!0)}for(let Me of[-2.72,3.43])L.stoneLantern(Me,6.94,1.52,"#e6dfd0","#7f684d","#ffe390");for(let Me=-7.2;Me<=7.4;Me+=1.2)L.box(Me,i+.82,-5.9,.22,.84,.22,"#eee7d8",0,!0),Me<7&&L.box(Me+.6,i+1.24,-5.9,1.22,.12,.26,"#f4ede0",0,!0);for(let Me=-5.4;Me<=6.2;Me+=1.25)L.box(-7.2,i+.82,Me,.22,.84,.22,"#eee7d8",0,!0),Me<5.6&&L.box(-7.2,i+1.24,Me+.62,.26,.12,1.26,"#f4ede0",0,!0);for(let Me=0;Me<6;Me++)L.box(7.2+Me*.55,i+.46,1.25,.5,.14,2.5,Me%2?"#ded7c7":"#d0c8b8",0,!0);L.box(9.6,i+.92,.45,.12,.95,.12,"#5c4b3c"),L.box(9.6,i+1.46,.45,.18,.18,.95,"#cfa75f",-.45),L.box(9.6,i+1.48,.9,.24,.24,.2,"#a98142",-.45);function j(Me,ge,W,ut,Nt){let ln=Math.floor(ut/1.15);for(let pn=0;pn<ln;pn++){let Xe=1-pn/ln,$e=W*Xe,de=i+.55+pn*1.12,He=pn>ln*.58;for(let at=-$e;at<=$e;at+=1.65)for(let xt=-$e;xt<=$e;xt+=1.65){if(Math.hypot(at,xt)>$e*(.85+a(at+Nt,xt,pn)*.28))continue;let Qe=He?a(at,xt,pn)>.35?"#edf3f7":"#dbe6ee":pn>ln*.32?a(at,xt,pn)>.5?"#7b8796":"#6a7788":a(at,xt,pn)>.5?"#5b7167":"#4d635b";L.box(Me+at,de,ge+xt,1.65*1.04,1.18,1.65*1.04,Qe,0,He)}}}j(-16.5,-18.5,8.2,7.5,1),j(-3.2,-23.5,9.8,10.4,2),j(12.8,-19.5,8.8,12.5,3),j(-19.6,-3.25,7.2,7.32,4),j(15.7,-7.2,7.6,9.47,5);for(let[Me,ge,W,ut]of[[-7.2,-4.8,1.05,51],[-7.5,4.6,.95,52],[7.2,-5.2,1.1,53],[-5.2,-8.2,.85,54]])L.pineTree(Me,ge,W,ut,["#3a5a52","#4c6d63","#608174","#2f4a44"],"#675748");L.stoneLantern(-6.8,6.2,.95,"#e6dfd0","#9c876a","#ffe6b0"),L.stoneLantern(8.6,2.4,.9,"#e6dfd0","#9c876a","#ffe6b0"),L.stoneLantern(-4.2,-5.6,.85,"#e6dfd0","#9c876a","#ffe6b0"),L.windowBox(-3.6,-4.78,"#d9c7a9","#b59b77","#678572","#84a08b","#f3e8d8","#d7a6ab");let G=new Wn({color:"#f5f8fb",roughness:1,transparent:!0,opacity:.78,depthWrite:!1});A.push(G);let q=[];for(let Me=0;Me<42;Me++){let ge=Me/42*Math.PI*2,W=10.8+a(Me,101)*14;q.push({x:Math.cos(ge)*W,y:i+.08+(a(Me,102)-.37)*(Math.sin(ge)>0?.94:2.2),z:Math.sin(ge)*W,sx:3.4+a(Me,103)*3.8,sy:.7+a(Me,104)*.8,sz:2.2+a(Me,105)*2.6,speed:.2+a(Me,106)*.35,phase:a(Me,107)*6.28})}let Y=new In(n,G,q.length);L.group.add(Y),C.push(Y);let oe=new lt,Z=new P,Ue=new _n,De=new P;L.animated.push({update(Me,ge){G.color.set(ge==="night"?"#5a7290":ge==="dusk"?"#f4c8b6":ge==="dawn"?"#f5e3d6":"#f5f8fb"),q.forEach((W,ut)=>{Z.set(W.x+Math.sin(Me*W.speed+W.phase)*1.4,W.y+Math.cos(Me*.3+W.phase)*.18,W.z),De.set(W.sx,W.sy,W.sz),Y.setMatrixAt(ut,oe.compose(Z,Ue,De))}),Y.instanceMatrix.needsUpdate=!0}}),L.finalize({textureKey:"alpine",roughness:.92,ambientParticleColor:"#fff2d2",ambientAlwaysOn:!0})}function Q(){let L=V("loft");F0(L,a,e),L.finalize({textureKey:"city",roughness:.88,metalness:.06,ambientParticleColor:"#ffd892",ambientAlwaysOn:!0})}function re(){let L=V("washitsu");L.foundationBorder("#9c9884","#8c8875");for(let j=0;j<11;j++){let G=7.4+j*.72,q=1.25+Math.sin(j*.55)*.9;L.box(G,i+.04,q,.58,.09,.48,j%2?"#8b8d83":"#7c7f76",j*.2,!0)}for(let j=-22;j<=26;j++)for(let G=10;G<=27;G++){let q=j*.405,Y=G*.405,oe=zp(q,Y);if(oe<-.42||oe>.142||o(q,Y,.3)||q>.79&&q<2.89)continue;let Z=a(j,G,31),Ue=.12+Z*.29;L.box(q,i+Ue/2,Y,.401,Ue,.399,Z<.48?"#757e76":"#565e59",0,!0),oe<-.13&&Z>.56&&L.shrub(q,Y,.67,j,i+Ue)}for(let[j,G,q]of[[-6.36,8.4,.97],[-5.79,8.07,.65],[-2.98,7.61,1.06],[-2.36,7.37,.62],[-1.05,9.25,.92],[3.8,8.4,.84],[7.85,6.96,1.24],[8.51,6.51,.85],[6.67,8.72,1]]){for(let Y=-1;Y<=1;Y++){let oe=(Y?.37:.57)*q;L.box(j,i+.063,G+Y*.175*q,oe,.024,.182*q,"#619747")}if(!(q<.9)){for(let Y of[-1,1])L.box(j+Y*.087,i+.135,G,.129,.11,.13,"#f57d91"),L.box(j,i+.152,G+Y*.09,.129,.122,.109,"#ffc0bb");L.box(j,i+.19,G,.1,.082,.096,"#ffcf5c")}}for(let j=0;j<=16;j++){let G=j/16,q=6.31+G*4.76,Y=i+.237+2.03*G*(1-G);(j===0||j===16)&&L.box(1.82,i+.098,q,1.84,.196,.61,"#767569",0,!0),L.box(1.82,Y,q,1.61,.159,.287,j%3?"#ac3723":"#c64628",0,!0);for(let oe of[1.06,2.58])j%4===0&&(L.box(oe,Y+.255,q,.113,.817,.118,"#982f25"),L.box(oe,Y+.688,q,.164,.126,.164,"#332e30",0,!0),L.box(oe,Y+.776,q,.078,.077,.078,"#e7b451")),L.box(oe,Y+.475,q,.127,.142,.324,"#d8502a",0,!0)}for(let j=0;j<30;j++){let G=-10.2+j%15*1.35,q=j<15?-7.21:-10.5;L.shrub(G,q,2.37,j)}for(let j=0;j<17;j++){let G=j*.701-6.9;(G<.5||G>3.14)&&L.shrub(G,6.14,.56+.44*a(j,29),j)}function me(j,G,q,Y){let oe=Math.floor(q/.65);for(let Z=0;Z<oe;Z++)if(L.box(j,i+.32+Z*.65,G,.14,.61,.14,Z%2?"#698a52":"#77995e"),L.box(j,i+.62+Z*.65,G,.17,.05,.17,"#93ad76"),Z>oe-5)for(let Ue=0;Ue<4;Ue++){let De=Y+Ue*Math.PI/2+Z;for(let Me of[.24,.52,.81])L.box(j+Math.cos(De)*Me,i+.52+Z*.65-Me*.32,G+Math.sin(De)*Me,.437,.137,Me<.8?.315:.197,Ue%2?"#588044":"#96ae50",-De,!0)}}for(let j=0;j<42;j++){let G=j%3,q,Y;G===0?(q=-10.5+a(j,61)*20,Y=-7.2-a(j,62)*5.2):G===1?(q=-8.2-a(j,63)*4.6,Y=-6+a(j,64)*13.5):(q=8.4+a(j,65)*4.5,Y=-6.5+a(j,66)*5.2),me(q,Y,3.8+a(j,67)*3.4,j)}L.broadleafTree(-10.7,1.23,1.34,77,["#b84f3f","#cc664b","#d98256","#9a3f34","#e3a26b"],"#5c4738"),L.broadleafTree(8.2,-5.56,1.38,78,["#b84f3f","#cc664b","#d98256","#9a3f34"],"#5c4738");for(let[j,G,q]of[[-3.34,6.25,.64],[-7.1,7.02,.9],[-8.2,7.2,1.15]])L.box(j,i+.36*q,G,1.1*q,.72*q,.85*q,"#777b74",.3,!0),L.box(j,i+.74*q,G,.8*q,.1*q,.62*q,"#658454",.3,!0);L.stoneLantern(-4.19,6.35,1.17,"#969688","#55564d","#ffdaa0"),L.stoneLantern(3.35,6.71,1.3,"#969688","#55564d","#ffdaa0"),L.stoneLantern(8.5,4.6,.95,"#a8a596","#7a796e","#ffdfa2"),L.stoneLantern(-7.4,5.4,1,"#a8a596","#7a796e","#ffdfa2"),L.stoneLantern(-4.5,-5.6,.88,"#a8a596","#7a796e","#ffdfa2"),L.windowBox(-3.6,-4.78,"#997b4c","#635b3e","#5d7d4b","#789862","#d96b52","#f0e2c6"),L.finalize({textureKey:"zen",roughness:.97,ambientParticleColor:"#ffdca0"})}let ce=document.createElement("canvas");ce.width=ce.height=32;let ue=ce.getContext("2d"),ee=ue.createRadialGradient(16,16,1,16,16,15);ee.addColorStop(0,"rgba(255,255,230,1)"),ee.addColorStop(.35,"rgba(255,232,165,0.85)"),ee.addColorStop(1,"rgba(255,210,120,0)"),ue.fillStyle=ee,ue.fillRect(0,0,32,32);let ve=new bi(ce),_e=42,ze=[],Be=[],pe=new Float32Array(_e*3);for(let L=0;L<_e;L++){let me,j,G=0;do L<18?(me=-7+a(L,61)*16,j=6.8+a(L,62)*6.5):L<30?(me=-14+a(L,63)*8,j=-5+a(L,64)*14):(me=6.8+a(L,65)*8,j=-4+a(L,66)*14);while(o(me,j,.5)&&++G<12);let q=i+.55+a(L,67)*2.1;ze.push(me,q,j),Be.push(a(L,68)*Math.PI*2),pe[L*3]=me,pe[L*3+1]=q,pe[L*3+2]=j}let Ee=new zt;Ee.setAttribute("position",new on(pe,3).setUsage(Ph));let Pe=new $r({map:ve,color:"#ffe4a2",size:4.8,sizeAttenuation:!1,transparent:!0,opacity:.85,depthWrite:!1,blending:Rs}),Fe=new Qr(Ee,Pe);Fe.frustumCulled=!1,Fe.visible=!1,t.add(Fe),w.push(Ee),A.push(Pe);function Ke(L){let me=Ee.attributes.position;for(let j=0;j<_e;j++){let G=Be[j];me.array[j*3]=ze[j*3]+Math.sin(L*.45+G)*.42,me.array[j*3+1]=ze[j*3+1]+Math.sin(L*.62+G*1.7)*.24,me.array[j*3+2]=ze[j*3+2]+Math.cos(L*.38+G*2.1)*.36}me.needsUpdate=!0,Pe.opacity=.55+.3*Math.sin(L*.9)}let We=new Wn({color:"#9fbcc3",roughness:.18,metalness:.12,transparent:!0,opacity:.58});A.push(We);let D=[[8.7,6.5,.8],[10.9,10.6,1.1],[7.7,3.2,.7],[-8.2,6.9,1.2],[3.8,8.8,.7],[-4.5,9.8,.9],[11.8,-.7,1.1],[-8.7,-.9,.8],[13,7.6,.9],[5.2,-6.2,.8]],I=new In(n,We,D.length*3),te=new lt,X=new P,R=new _n,O=new P;D.forEach(([L,me,j],G)=>{for(let q=0;q<3;q++)X.set(L+(q-1)*.23*j,i+(l(L,me)<1.1?.064:.015),me+q%2*.17),O.set((q===1?1.25:.75)*j,.01,.42*j),I.setMatrixAt(G*3+q,te.compose(X,R,O))}),I.computeBoundingSphere(),t.add(I),C.push(I);let K=new Wn({color:"#edf3ef",roughness:1,transparent:!0,opacity:.66,depthWrite:!1});A.push(K);let $=new In(n,K,15);[[-19,9.5,-27],[-3,12.5,-32],[19,11.2,-25]].forEach(([L,me,j],G)=>{for(let q=0;q<5;q++)X.set(L+(q-2)*1.7,me+q%2*.55,j+q%3*.35),O.set(3,.58+a(G,q)*.55,1.6),$.setMatrixAt(G*5+q,te.compose(X,R,O))}),$.computeBoundingSphere(),t.add($),C.push($);let Te=new Tn({color:"#d6e7f1",transparent:!0,opacity:.6,depthWrite:!1});A.push(Te);let we=new In(n,Te,640);we.instanceMatrix.setUsage(Ph),we.frustumCulled=!1,t.add(we),C.push(we);let ne=new P(0,0,1),ye=Array.from({length:640},(L,me)=>{let j,G,q=0;do j=a(me,11,q)*40-19,G=a(me,12,q++)*40-17;while(o(j,G,.8));return{x:j,z:G,phase:a(me,13),size:.72+a(me,14)*.55}}),be={classic:F,cabin:J,coastal:ae,french:ie,loft:Q,washitsu:re},fe="clear",Se="day",Le="",Ve=0,et=0;function tt(L){let me=fe==="snow",j=me?.072:fe==="storm"?.94:.66;for(let G=0;G<et;G++){let q=ye[G],Y=(q.phase+L*j)%1;X.set(q.x+(me?Math.sin(L*.8+G)*.18:0),i+.06+(1-Y)*10.5,q.z),me?(O.setScalar(.066*q.size),R.setFromAxisAngle(En.DEFAULT_UP,L*.22+G)):(O.set(.017,(fe==="storm"?.52:.35)*q.size,.017),R.setFromAxisAngle(ne,-.12)),we.setMatrixAt(G,te.compose(X,R,O))}we.instanceMatrix.needsUpdate=!0}function ht(){let L=z[Le]||z.classic;for(let[Me,ge]of Object.entries(z))ge.group.visible=Me===Le;let me=fe==="snow",j=["rain","storm"].includes(fe),G=Se==="night",q=["cloudy","rain","storm","snow","mist"].includes(fe),Y=Le==="coastal",oe=Le==="loft";S.position.y=oe?-10.5:i,s.setWorld(Le,L,Se,fe,Ve),S.visible=!Y;let Z=me?"snow":L.textureKey;S.visible&&u[Z]&&(x[Z]??(x[Z]=u[Z]()),_.map||(_.needsUpdate=!0),_.map=x[Z]);let Ue=me?"#ffffff":j?"#a2b9bc":fe==="mist"?"#d7e2db":G&&Le==="french"?"#6c7f99":G&&oe?"#4e5663":L.lawnTint;_.color.set(Ue),_.roughness=j?.62:.96,L.material.color.set(j?"#b5c5ca":"#ffffff"),L.material.roughness=j?Math.max(.55,L.roughness-.25):L.roughness,L.snowCaps.visible=me,L.glowMesh&&(L.glowMesh.visible=!0,L.glowMat.color.set(G||oe?"#ffffff":Se==="dusk"?"#fff2d8":"#d8d0be"),L.setWindows?.(Se)),I.visible=j&&!Y,I.position.y=oe?-10.5-i:0,$.visible=q||Le==="french",K.color.set(G?"#748799":fe==="storm"?"#8c9da7":fe==="rain"?"#becdd2":Se==="dusk"?"#f2cfc0":"#e9f0f0"),K.opacity=fe==="mist"?.35:.68,et=me?240:fe==="storm"?640:j?430:0,we.visible=et>0,we.count=et,Te.color.set(me?"#ffffff":G?"#b1c5df":"#d6e7f1"),Te.opacity=me?.9:fe==="storm"?.63:.5,Pe.color.set(L.ambientParticleColor);let De=!["rain","storm","snow"].includes(fe);Fe.visible=De&&(Se==="night"||Se==="dusk"||L.ambientAlwaysOn),L.animated.forEach(Me=>Me.update(Ve,Se)),tt(Ve)}function je(L,me,j){let G=Object.hasOwn(be,L)?L:"classic";Le===G&&fe===me&&Se===j||(z[G]||be[G](),Le=G,fe=me,Se=j,ht())}return{setEnvironment:je,captureWater:s.capture,tick(L){let me=z[Le]||z.classic,j=me.animated.length>0,G=s.tick(L);return!et&&!Fe.visible&&!j&&!G?!1:(Ve=L,et&&tt(L),Fe.visible&&Ke(L),j&&me.animated.forEach(q=>q.update(L,Se)),!0)},getState(){let L=z[Le]||z.classic;return{worldStyle:Le,condition:fe,light:Se,particles:et,elapsed:Ve,snowCover:L.snowCaps.visible,wetGround:I.visible,clouds:$.visible,fireflies:Fe.visible}},dispose(){t.removeFromParent(),s.dispose(),C.forEach(L=>L.dispose()),w.forEach(L=>L.dispose()),A.forEach(L=>L.dispose()),Object.values(x).forEach(L=>L.dispose()),ve.dispose()}}}function H0(r,e){let t=r.getContext();if(!r.extensions.has("EXT_color_buffer_float"))return null;let n=g=>t.getInternalformatParameter(t.RENDERBUFFER,g,t.SAMPLES)?.includes(4);if(!n(t.RGBA16F)||!n(t.DEPTH_COMPONENT24))return null;let i=new Gn(1,1,{type:Oi,samples:4,depthTexture:new sr(1,1,Xi)}),s=new zt;s.setAttribute("position",new st([-1,-1,0,3,-1,0,-1,3,0],3));let a=new Ne,o=new li({depthWrite:!1,depthTest:!1,uniforms:{frameColor:{value:i.texture},frameDepth:{value:i.depthTexture},pixels:{value:a},viewToWorld:{value:e.matrixWorld},invProjection:{value:e.projectionMatrixInverse},focus:{value:1},aperture:{value:1}},vertexShader:`
      varying vec2 vUv;
      void main() {
        vUv = position.xy * .5 + .5;
        gl_Position = vec4(position, 1.);
      }
    `,fragmentShader:`
      uniform sampler2D frameColor, frameDepth;
      uniform vec2 pixels;
      uniform mat4 invProjection, viewToWorld;
      uniform float focus, aperture;
      varying vec2 vUv;

      vec3 viewAt(vec2 uv) {
        float z = textureLod(frameDepth, uv, 0.0).r;
        vec4 pos = invProjection * vec4(vec3(uv, z) * 2. - 1., 1.);
        return pos.xyz / pos.w;
      }
      // Compare neighbouring surfaces against the local plane. Discard large
      // depth discontinuities so edges do not cast shadows on distant scenery.
      float contact(vec3 p, vec3 normal) {
        vec2 axis = vec2(.944, .33);
        float sum = 0.;
        float radius = clamp(.22 * pixels.y / (-p.z * invProjection[1][1]), 3., 32.);
        for (int i = 0; i < 12; ++i) {
          float stepSize = 1. + radius * (float(i) + .5) / 12.;
          vec2 uv = vUv + floor(axis * stepSize + .5) / pixels;
          vec3 ray = viewAt(uv) - p;
          float distanceSq = dot(ray, ray);
          float amount = max(0., dot(normal, ray) - .007) * inversesqrt(distanceSq + .001);
          sum += amount * max(0., 1. - distanceSq * 4.3);
          axis = mat2(-.7374, .6755, -.6755, -.7374) * axis;
        }
        return min(.52, sum * .119);
      }
      vec3 softFocus(vec3 center, float blur) {
        if (blur < .12) return center;
        vec2 stepUV = vec2(blur * pixels.y * .005, 0.);
        vec3 total = center * 2.;
        for (int i = 0; i < 12; ++i) {
          vec2 offset = stepUV * sqrt((float(i) + .5) / 12.) / pixels;
          total += textureLod(frameColor, vUv + offset, 0.0).rgb;
          stepUV = mat2(-.7374, .6755, -.6755, -.7374) * stepUV;
        }
        return total / 14.;
      }
      void main() {
        vec3 p = viewAt(vUv);
        vec3 normal = cross(dFdx(p), dFdy(p));
        normal *= inversesqrt(max(dot(normal, normal), 1e-15));
        vec3 world = (viewToWorld * vec4(p, 1.)).xyz;
        vec2 outside = abs(world.xz - vec2(0., .6)) - vec2(6.35, 5.65);
        float garden = smoothstep(.0, 5.4, max(outside.x, outside.y));
        float macro = (1. - smoothstep(5., 18., focus)) * smoothstep(1.9, 6.5, abs(-p.z - focus));
        vec3 color = textureLod(frameColor, vUv, 0.0).rgb;
        color = softFocus(color, max(garden, macro) * aperture);
        if (garden < 1.) color *= 1. - contact(p, normal) * (1. - garden);
        float brightness = dot(color, vec3(.2126, .7152, .0722));
        color = mix(color, vec3(brightness), garden * .13);
        float edge = dot(vUv - .5, vUv - .5);
        color *= 1. - .44 * smoothstep(.05, .60, edge);
        gl_FragColor = vec4(color, 1.);
        #include <tonemapping_fragment>
        #include <colorspace_fragment>
      }
    `}),h=new Gt(s,o);h.frustumCulled=!1;let l=new Lr;l.add(h);let d=new Lr,f=new ns;function v(g,M,x){r.getDrawingBufferSize(a),a.x>0&&a.y>0&&i.setSize(a.x,a.y),o.uniforms.focus.value=g;let u=["loft","coastal","cabin","washitsu"].includes(x);o.uniforms.aperture.value=M?0:u?.59:1}return{async compileAsync(g){r.getDrawingBufferSize(a),a.x>0&&a.y>0&&i.setSize(a.x,a.y);let M=r.getRenderTarget(),x=r.shadowMap.needsUpdate;r.shadowMap.needsUpdate=!1,r.setRenderTarget(i);try{r.render(d,e)}finally{r.shadowMap.needsUpdate=x,r.setRenderTarget(M)}let u=Promise.resolve();if(g){r.setRenderTarget(i);try{typeof r.compileAsync=="function"?u=r.compileAsync(g,e):r.compile(g,e)}finally{r.setRenderTarget(M)}}let m=Promise.resolve();typeof r.compileAsync=="function"?m=r.compileAsync(l,f):r.compile(l,f),await Promise.all([u,m])},prebake(g,M,x,u){v(M,x,u),r.setRenderTarget(i);try{r.render(g,e)}finally{r.setRenderTarget(null)}},render(g,M,x,u){v(M,x,u),r.setRenderTarget(i);try{r.render(g,e)}finally{r.setRenderTarget(null)}r.render(l,f)},dispose(){i.dispose(),s.dispose(),o.dispose()}}}window.PrivateCompanionHomeRoom3D=(()=>{let r=new WeakMap,e={calendar:{label:"生活日历",target:[-5.2,2.4,-2.85],position:[3.1,5.4,5.1],fov:38},desk:{label:"日记与便签",target:[-3.7,1.35,-3.25],position:[2.3,6.4,4.5],fov:36},shelf:{label:"故事书架",target:[-4.8,1.9,-.3],position:[5.2,4.8,5.8],fov:37},wardrobe:{label:"衣柜 · 房间陈设",target:[-.25,1.9,-3.2],position:[5.9,4.6,6.3],fov:35},bed:{label:"睡眠与梦境",target:[3.8,.9,-2.1],position:[9.4,6.1,6.3],fov:36},radio:{label:"见闻电台",target:[-4.8,1,3],position:[3.5,3.7,9.1],fov:36},garden:{label:"慢慢成长",target:[4.35,.9,2.95],position:[9.9,4.3,10.5],fov:34},game:{label:"游戏伴侣"},image:{label:"生图工作室"},together:{label:"在一起"},art:{label:"相框与照片"}},t={desk:"窗边书桌",shelf:"故事书架",wardrobe:"衣柜",bed:"床与床头柜",radio:"电台边柜",garden:"阶梯花架",lounge:"阅读扶手椅",readingLamp:"落地灯",stool:"茶几",rug:"编织地毯",game:"游戏伴侣摆件",image:"生图摆件",together:"在一起电话",calendar:"生活挂历",art:"植物装饰画"},n={floor:"地面","back-wall":"后墙","left-wall":"左墙"},i=["back-wall","left-wall"],s={game:{chess:{label:"双人棋桌",surfaces:["floor"]},arcade:{label:"复古街机",surfaces:["floor"]},console:{label:"游戏挂屏",surfaces:i}},image:{camera:{label:"三脚架相机",surfaces:["floor"]},instant:{label:"拍立得展台",surfaces:["floor"]},gallery:{label:"照片挂架",surfaces:i}},together:{telephone:{label:"转盘电话柜",surfaces:["floor"]},wallPhone:{label:"壁挂电话",surfaces:i}},calendar:{calendar:{label:"便签挂历",surfaces:i}},art:{botanical:{label:"植物装饰画",surfaces:i}}},a={minX:-5.62,maxX:5.7,minZ:-4.2,maxZ:5.46,wallTop:4.65,lowWallTop:1.38,lowWallStart:1.62},o={oak:"原木日常",cream:"奶油轻居",ink:"墨蓝复古",rattan:"日式藤编",walnut:"胡桃中古",loft:"工业拼搭",blossom:"樱色软装",nordic:"北欧几何"},h=["rattan","walnut","loft","blossom","nordic"],l={oak:{note:"温润木色，保留熟悉的生活细节。",models:["窗边书桌","开放书格","竖纹双门柜","木栅床头","格栅边柜","阶梯花架","木扶手阅读椅","层叠布罩灯","编织矮茶几","椭圆织毯"]},cream:{note:"浅色饰面和饱满轮廓，让角落更轻柔。",models:["浅木围板桌","错层书格","素面分格柜","三片软包床","浅色包边柜","方柱花架","宽背软椅","方筒布罩灯","奶油方茶几","奶油条纹毯"]},ink:{note:"墨蓝与暖金搭配，点缀复古细节。",models:["金属脚书桌","宽檐书架","金线双门柜","高低栅格床","金边收音柜","细脚花架","高背阅读椅","锥形层叠灯","金脚矮茶几","墨蓝织纹毯"]},rattan:{note:"藤编格纹、细木框与竹节，带一点庭院气息。",models:["藤编抽屉桌","竹格书架","藤芯双门柜","藤编屏风床","藤编唱片柜","竹梯花架","藤背休闲椅","竹编宫灯","藤篮茶几","流苏草编毯"]},walnut:{note:"深胡桃木、收分轮廓与黄铜细节。",models:["中古抽屉桌","胡桃分区书柜","雕线胡桃柜","翼形木床头","中古唱片柜","胡桃陈列架","翼背扶手椅","琥珀蘑菇灯","椭圆双层茶几","复古菱格毯"]},loft:{note:"深色钢架、铆钉和交叉撑杆，结构清晰利落。",models:["钢架工作台","桁架书架","铆钉储物柜","钢管框架床","铆钉器材柜","钢架植物台","悬臂框架椅","折臂工作灯","框架工作茶几","拼色方格毯"]},blossom:{note:"樱粉软包和花瓣轮廓，配细腻的浅色木脚。",models:["樱色梳写桌","花瓣顶书架","花窗双门柜","花瓣软包床","樱色小边柜","花瓣托盘架","花瓣靠背椅","花苞落地灯","花瓣矮茶几","花朵簇绒毯"]},nordic:{note:"白蜡木、鼠尾草绿与几何留白，轻巧通透。",models:["A 字支架桌","几何分格架","拼色平板柜","三角拼板床","拼色几何柜","A 字花架","曲折木框椅","三脚折纸灯","三脚圆茶几","山形几何毯"]}},d={rattan:{wood:"#c6a16a",edge:"#876740",accent:"#91a17a",dark:"#596d4d",light:"#d6c59c",fabric:"#cebd92",rose:"#bb8765"},walnut:{wood:"#76503a",edge:"#48392f",accent:"#986d46",dark:"#543f34",light:"#bc996e",fabric:"#ad845f",rose:"#ba754f"},loft:{wood:"#b49a79",edge:"#38474b",accent:"#72888a",dark:"#3d4e53",light:"#b9c4bf",fabric:"#879b98",rose:"#c68a50"},blossom:{wood:"#e1c6ad",edge:"#a48a7c",accent:"#d99fac",dark:"#9c6c80",light:"#f0c6ca",fabric:"#e2b1bc",rose:"#b66f89"},nordic:{wood:"#d0b589",edge:"#786e58",accent:"#91a899",dark:"#506b63",light:"#e4eadb",fabric:"#adc2b5",rose:"#c29569"}},f={classic:{label:"庭院木屋",materials:"暖木花庭 · 绿墙裙 · 拱架花园",note:"熟悉且温润的原木小屋，窗外是花架、石径与漫步的阳光。"},cabin:{label:"森林木屋",materials:"深林松杉 · 溪流木桥 · 外露木梁",note:"隐于深林松涛与林间溪畔的横木小屋，窗外萤光点点。"},coastal:{label:"海畔白屋",materials:"碧海灯塔 · 蓝白花砖 · 百叶窗",note:"坐落海角崖边的白灰小屋，木栈道伸向波光粼粼的海面。"},french:{label:"山巅云屋",materials:"雪峰云海 · 法式线板 · 拱形观景窗",note:"云海与雪峰环绕的山巅石台，晨昏时分云雾在窗沿流动。"},loft:{label:"城市天台",materials:"天际霓虹 · 红砖原木 · 钢格窗",note:"从花栏边望向街区，水塔和信号塔之间，写字楼的灯随着暮色亮起。"},washitsu:{label:"竹林和室",materials:"竹影红枫 · 枯山水 · 榻榻米纸窗",note:"细木格与柔光纸窗，窗外是竹林、锦鲤池与静谧枯山水。"}},v={washitsu:{wall:"#e4dfc9",lower:"#d2c9aa",wood:"#a88855",edge:"#635b3e",accent:"#788369",floor:["#b7b185","#c9c39a","#c1bb90"]},loft:{wall:"#ad5f47",lower:"#994d3a",wood:"#99694b",edge:"#313c4c",accent:"#ba8152",floor:["#b18a68","#be936d","#a87955"]},french:{wall:"#f2e9da",lower:"#e4d8c2",wood:"#d9c7a9",edge:"#b59b77",accent:"#b8b89e",floor:["#bf9870","#d1b18b","#c8a67f"]},coastal:{wall:"#f0f0df",lower:"#e3e9dd",wood:"#5e8d9b",edge:"#3d6f84",accent:"#74a0ad",floor:["#e5dfc7","#f0e9d6","#dcd5bd"]},cabin:{wall:"#b28b60",lower:"#ac8056",wood:"#7e5c3f",edge:"#543f30",accent:"#799079",floor:["#b88d5f","#c6a173","#ac8257"]}},g={classic:{sky:{day:"#c7d6d8",dawn:"#e0dacc",dusk:"#dcc8bb",night:"#253a49"},fog:[27,66],hemiSky:{day:"#e9f2ef",dawn:"#e9e2d9",dusk:"#f0d8cf",night:"#b6cce6"},hemiGround:{day:"#6d5c46",dawn:"#6b5a4a",dusk:"#6d5347",night:"#4d4a55"},sunColor:{day:"#ffe0b0",dawn:"#ffd9a3",dusk:"#ffb27a",night:"#a8c9ef"},sunScale:1,hemiScale:1,fillTint:"#cfe3e7",rimTint:"#c9e0e2",lampBoost:1,exposure:1.05},cabin:{sky:{day:"#9cb5a4",dawn:"#c8d0be",dusk:"#9e9888",night:"#172926"},fog:[18,50],hemiSky:{day:"#c5ded0",dawn:"#dbe2ce",dusk:"#d7c9b3",night:"#82ada2"},hemiGround:{day:"#44543c",dawn:"#4c5640",dusk:"#4d4234",night:"#29352b"},sunColor:{day:"#f3e7b8",dawn:"#ffe0a8",dusk:"#f4a86e",night:"#8ec4be"},sunScale:.78,hemiScale:.94,fillTint:"#9ec2b0",rimTint:"#a8cfba",lampBoost:1.42,exposure:1.02},coastal:{sky:{day:"#a6d4e6",dawn:"#ebd9cd",dusk:"#e6b39c",night:"#1c334b"},fog:[30,82],hemiSky:{day:"#dff4ff",dawn:"#f7e5d9",dusk:"#f7cbb6",night:"#9ec4ea"},hemiGround:{day:"#528a99",dawn:"#6d7b85",dusk:"#78696c",night:"#2c4c63"},sunColor:{day:"#fff0cb",dawn:"#ffdbad",dusk:"#ff9b6b",night:"#b4d6ff"},sunScale:1.12,hemiScale:1.08,fillTint:"#a6dce8",rimTint:"#b8e6f2",lampBoost:.95,exposure:1.08},french:{sky:{day:"#bed4e8",dawn:"#e9d7d3",dusk:"#d8b4bc",night:"#1d2942"},fog:[24,72],hemiSky:{day:"#e8f2fc",dawn:"#f7e4df",dusk:"#efd0d5",night:"#a8bee6"},hemiGround:{day:"#8e99a6",dawn:"#8f848c",dusk:"#827380",night:"#434c63"},sunColor:{day:"#fff4dc",dawn:"#ffd8c2",dusk:"#ffab8f",night:"#bfd4ff"},sunScale:1.08,hemiScale:1.04,fillTint:"#d4e3f5",rimTint:"#e2eeff",lampBoost:1.08,exposure:1.07},loft:{sky:{day:"#88b7e4",dawn:"#f2b2aa",dusk:"#875fa5",night:"#463877"},fog:[21,53],hemiSky:{day:"#d4dde6",dawn:"#e8d6d8",dusk:"#b6a9cf",night:"#7b91c4"},hemiGround:{day:"#585a64",dawn:"#625861",dusk:"#5a4d5c",night:"#33364a"},sunColor:{day:"#ffe2be",dawn:"#ffcaa6",dusk:"#ff8c66",night:"#8cb3e8"},sunScale:.95,hemiScale:1.04,fillTint:"#adc1ef",rimTint:"#f694ad",lampBoost:1.28,exposure:1.08},washitsu:{sky:{day:"#c7d4ca",dawn:"#e3dcd0",dusk:"#d5bfb2",night:"#1e2e30"},fog:[20,56],hemiSky:{day:"#e5eee6",dawn:"#eee6d8",dusk:"#ebd4c4",night:"#9ab8be"},hemiGround:{day:"#6b6e56",dawn:"#6c6554",dusk:"#67574c",night:"#3b4340"},sunColor:{day:"#ffebc4",dawn:"#ffe0b2",dusk:"#f5aa7a",night:"#a6c5cc"},sunScale:.88,hemiScale:1,fillTint:"#c8ddd2",rimTint:"#d5e4d8",lampBoost:1.25,exposure:1.03}},M={classic:"classic",courtyard:"classic",forest:"cabin",cabin:"cabin",ocean:"coastal",sea:"coastal",coastal:"coastal",mountain:"french",peak:"french",french:"french",city:"loft",urban:"loft",loft:"loft",zen:"washitsu",bamboo:"washitsu",washitsu:"washitsu"},x=[{label:"01 / 越过屋檐 · 俯冲入室",points:[[0,18,2],[8,12,10],[6,5,9],[3,2.3,6]],target:[0,1,0],fovs:[46,50,58,64],bank:-.075,seconds:8},{label:"02 / 桌沿掠影 · 推拉变焦",anchor:"desk",points:[[2.5,2.1,4.1],[1.2,1.8,2.8],[-.4,2.7,2.9],[-1,4.6,4.8]],target:[0,1.4,.1],fovs:[50,67,54,36],bank:.045,seconds:8},{label:"03 / 书脊长廊 · 横移掠过",anchor:"shelf",points:[[-2,2.5,4.3],[0,1.85,3.6],[2.3,2.7,4]],target:[0,1.8,.1],fovs:[55,62,49],bank:-.035,seconds:7},{label:"04 / 床边低语 · 半环绕升起",anchor:"bed",points:[[-.7,1.8,4.5],[-1.8,2.4,4.1],[-2.8,3.5,2.8],[-1.6,6,1.4]],target:[0,.9,0],fovs:[59,57,50,43],bank:.075,seconds:8},{label:"05 / 叶间光线 · 低位环绕",anchor:"garden",points:[[2.4,1.7,3],[0,2.1,3.1],[-2.1,1.7,2.2],[-2.4,3.8,.6]],target:[0,1,0],fovs:[55,63,58,46],bank:-.06,seconds:7},{label:"06 / 一间生活 · 螺旋拉远",points:[[0,8,7],[-1,16,9],[12.9,12.2,15.1]],target:[0,1.15,0],fovs:[48,44,38],bank:.06,seconds:7}],u={wood:"#ad6a40",edge:"#684032",oak:"#cea06b",cream:"#f6e7ca",paper:"#fff4d8",teal:"#397c79",tealLight:"#8ab6a1",tealDark:"#234c4c",rose:"#d15b42",mustard:"#eca638",navy:"#384969",green:"#458052",leaf:"#a6bf5d",dark:"#2b3036",brass:"#efb754"},m=(S,w,A)=>{let C=parseInt(S.slice(1),16),z=parseInt(w.slice(1),16),V=F=>Math.round((C>>F&255)*(1-A)+(z>>F&255)*A);return"#"+(V(16)<<16|V(8)<<8|V(0)).toString(16).padStart(6,"0")};function _(S,w={}){let A=structuredClone(e),C={...t},z=structuredClone(s),V=new Map,F=new Map,J=new Map,ae={},ie=new Set,Q=new Set,re=0,ce=0,ue=null,ee=new Lr,ve=new Rn(38,1,.1,110),_e=new Fh({antialias:!0,powerPreference:"high-performance"});_e.debug.checkShaderErrors=!!w.debug;let ze=_e.getContext();_e.setPixelRatio(Math.min(window.devicePixelRatio||1,1.65)),_e.shadowMap.enabled=!0,_e.shadowMap.type=Cs,_e.shadowMap.autoUpdate=!1,_e.shadowMap.needsUpdate=!0,_e.outputColorSpace=An,_e.toneMapping=al,_e.toneMappingExposure=1.05;let Be=H0(_e,ve);S.replaceChildren(_e.domElement),_e.domElement.setAttribute("aria-label","体素小屋。可拖动旋转、滚轮缩放，也可使用下方家具按钮浏览内容。");let pe=new zh(ve,_e.domElement);pe.enableDamping=!0,pe.dampingFactor=.085,pe.enablePan=!1,pe.minDistance=1.5,pe.maxDistance=36,pe.minPolarAngle=.06,pe.maxPolarAngle=Math.PI*.49,pe.minAzimuthAngle=-.17,pe.maxAzimuthAngle=Math.PI*.59;let Ee=new Vn(1,1,1),Pe=new Wn({roughness:.79,metalness:.015,fog:!1}),Fe=new Wn({roughness:1,emissive:"#ffad45",fog:!1}),Ke=new Tn({color:"#fff2be",toneMapped:!1,fog:!1}),We=document.createElement("canvas");We.width=We.height=64;let D=We.getContext("2d"),I=D.createRadialGradient(32,32,0,32,32,32);for(let[c,p]of[[0,1],[.12,.7],[.32,.28],[.65,.06],[1,0]])I.addColorStop(c,`rgba(255,255,255,${p})`);D.fillStyle=I,D.fillRect(0,0,64,64);let te=new bi(We),X=[],R=[],O=null;function K(){let c=new $r({map:te,color:"#ffffff",vertexColors:!0,size:1,transparent:!0,opacity:0,blending:Rs,depthWrite:!1,toneMapped:!1,fog:!1});return c.customProgramCacheKey=()=>"room-halo-vc-v1",c.onBeforeCompile=p=>{p.vertexShader=`attribute float aSize;
attribute float aHaloOffset;
`+p.vertexShader.replace("#include <project_vertex>",`
            vec4 mvPosition = modelViewMatrix * vec4(transformed, 1.0);
            mvPosition.xyz -= normalize(mvPosition.xyz) * aHaloOffset;
            gl_Position = projectionMatrix * mvPosition;
          `).replace("gl_PointSize = size;","gl_PointSize = aSize;")},c}function $(c,p,b,y="#ff9d40"){let E=new Ze(y);for(let k of p)R.push({parent:c,local:new P(k[0],k[1],k[2]),diameter:b,r:E.r,g:E.g,b:E.b})}function Te(c,p,b,y="#ff9d40"){let E=p.length,k=new zt,B=new Float32Array(E*3),U=new Float32Array(E),se=new Float32Array(E),xe=new Float32Array(E*3),H=new Ze(y);for(let Ge=0;Ge<E;Ge++)B[Ge*3]=p[Ge][0],B[Ge*3+1]=p[Ge][1],B[Ge*3+2]=p[Ge][2],U[Ge]=b,se[Ge]=b*.07,xe[Ge*3]=H.r,xe[Ge*3+1]=H.g,xe[Ge*3+2]=H.b;k.setAttribute("position",new on(B,3)),k.setAttribute("aSize",new on(U,1)),k.setAttribute("aHaloOffset",new on(se,1)),k.setAttribute("color",new on(xe,3));let le=new Qr(k,K());le.renderOrder=4,c.add(le),X.push(le)}function we(c){for(let p=c;p;p=p.parent)if(!p.visible)return!1;return!0}function ne(){if(!R.length)return;let c=R.length,p=new zt,b=new Float32Array(c*3),y=new Float32Array(c),E=new Float32Array(c),k=new Float32Array(c*3);for(let B=0;B<c;B++){let U=R[B];y[B]=U.diameter,E[B]=U.diameter*.07,k[B*3]=U.r,k[B*3+1]=U.g,k[B*3+2]=U.b}p.setAttribute("position",new on(b,3)),p.setAttribute("aSize",new on(y,1)),p.setAttribute("aHaloOffset",new on(E,1)),p.setAttribute("color",new on(k,3)),O=new Qr(p,K()),O.renderOrder=4,O.frustumCulled=!1,ee.add(O),X.push(O)}let ye=new P;function be(){if(!O)return;let c=O.geometry.attributes.position,p=O.geometry.attributes.aSize;for(let b=0;b<R.length;b++){let y=R[b];we(y.parent)?(ye.copy(y.local).applyMatrix4(y.parent.matrixWorld),c.array[b*3]=ye.x,c.array[b*3+1]=ye.y,c.array[b*3+2]=ye.z,p.array[b]=y.diameter):p.array[b]=0}c.needsUpdate=!0,p.needsUpdate=!0}let fe=document.createElement("canvas");fe.width=fe.height=128;let Se=fe.getContext("2d"),Le=Se.createRadialGradient(64,64,5,64,64,64);Le.addColorStop(0,"rgba(0,0,0,.97)"),Le.addColorStop(.48,"rgba(0,0,0,.81)"),Le.addColorStop(.75,"rgba(0,0,0,.32)"),Le.addColorStop(1,"rgba(0,0,0,0)"),Se.fillStyle=Le,Se.fillRect(0,0,128,128);let Ve=new bi(fe),et=new Tn({map:Ve,color:"#2c2118",transparent:!0,depthWrite:!1,toneMapped:!1,fog:!1}),tt=new oi(1,1),ht=new In(tt,et,64);ht.count=0,ht.renderOrder=2,ht.frustumCulled=!1,ee.add(ht);let je=new Map,L=new _n().setFromAxisAngle(new P(1,0,0),-Math.PI/2),me=new lt,j=new lt,G=new Hn(new P(0,-1,0),1e6),q=[..._e.clippingPlanes,G];_e.clippingPlanes=q;let Y=1,oe=!1,Z=!1,Ue=!1,De=new Map,Me=[],ge={},W=[],ut={},Nt={},It={},ln={},pn=[],Xe=new lt,$e=new _n,de=new P,He=new P,at=new Ze,xt=0;function Ie(c,p=0,b=0,y=0,E=0,k=ee){let B=new Sn;return B.position.set(p,b,y),B.rotation.y=E,B.userData.station=c,k.add(B),B}function Qe(c){let p=c.userData.station,b=Ie(p,0,0,0,0,c);return(Nt[p]||(Nt[p]=[])).push(b),b}let ot=Ie(""),qt=Ie(""),Ct=Ie(""),Pt=Ie(""),Kt=Ie("");function T(c,p,b,y,E,k,B,U=u.oak,se=0,xe=0){De.has(c)||De.set(c,[]),De.get(c).push({x:p,y:b,z:y,w:E,h:k,d:B,tint:U,ry:se,rz:xe}),xt++}function dt(c,p,b,y,E,k){T(c,p,b,y,E,E,E,k)}function Et(c,p,b,y,E=1,k=u.rose,B=null){for(let U=0;U<4;U++){let se=(.36+U*.055)*E;T(c,p,b+(.08+U*.13)*E,y,se,.13*E,se,U===3?u.cream:k)}T(c,p,b+.54*E,y,.43*E,.024*E,.43*E,u.edge);for(let U=0;U<7;U++){let se=U*2.4,xe=.72+U%3*.22,H=Math.cos(se)*.34,le=Math.sin(se)*.34;for(let rt=0;rt<5;rt++){let gt=rt/4;T(c,p+H*gt*E,b+(.57+xe*gt*.51)*E,y+le*gt*E,.086*E,.18*E,.088*E,u.tealDark)}let Ge=b+(.48+xe*.64)*E;for(let rt=0;rt<3;rt++){let gt=p+H*E,Tt=y+(le+.025)*E;if(T(c,gt,Ge+rt*.085*E,Tt,.205*E,.13*E,.18*E,rt===2?u.leaf:u.green),rt===1)for(let wt of[-1,1])dt(c,p+(H+wt*.1)*E,Ge+.085*E,Tt,.13*E,u.green)}!B||U%3===0||(T(c,p+H*E,Ge+.18*E,y+(le+.025)*E,.26*E,.088*E,.177*E,B),T(c,p+H*E,Ge+.206*E,y+(le+.025)*E,.1*E,.058*E,.1*E,u.mustard))}}function yn(c,p,b,y,E,k=.64,B=.16){T(c,p,b+k/2,y,B,k,.43,E),T(c,p,b+k/2,y+.221,B*.62,.024,.012,u.brass),T(c,p,b+k-.09,y+.221,B*.72,.022,.012,u.paper),T(c,p,b+k-.015,y,B*.7,.018,.38,u.paper)}function Ti(c,p,b,y,E=1){T(c,p,b+.06*E,y,.48*E,.12*E,.48*E,u.brass),T(c,p,b+.4*E,y,.075*E,.65*E,.075*E,u.edge);let k=Ie(c.userData.station,p,b,y,0,c);k.userData.material=Fe;for(let B=0;B<5;B++){let U=(.68-B*.075)*E;T(k,0,(.6+B*.085)*E,0,U,.087*E,U,B===0?"#e59342":"#ffe4a7")}T(c,p,b+.968*E,y,.26*E,.029*E,.26*E,u.brass),$(c,[[p,b+.8*E,y]],5.3*E)}function N(c,p,b=u.cream,y=u.teal,E=u.oak){T(c,0,1.48,p,3.96,.068,.075,E);for(let k of[-1,1]){dt(c,k*1.99,1.48,p,.14,u.brass);for(let B=0;B<6;B++){dt(c,k*(1.12+B*.15),1.45,p,.072,u.brass);for(let U=0;U<13;U++){let se=.34+.57*Math.pow(Math.abs(U-9)/9,1.4),xe=k*(1.91-se*(B+.5)/6),H=p+(B%2?.1:.05),le=B%2?b:m(b,E,.24);T(c,xe,1.28-U*.212,H,se/6+.012,.215,.09,U===12?y:le)}}T(c,k*1.73,-.59,p+.1,.44,.13,.2,y),T(c,k*1.73,-.59,p+.21,.45,.034,.025,u.brass),T(c,k*1.56,-.78,p+.18,.052,.31,.052,u.brass),dt(c,k*1.56,-.95,p+.18,.11,y)}}function he(c,p,b,y,E){T(c,0,4.67,0,p,.16,.4,b),T(c,0,4.77,0,p+.06,.065,.49,E),T(c,0,4.86,0,p+.16,.13,.56,b);let k=Math.round(p/.36),B=p/k;for(let U=0;U<k;U++){let se=(U-(k-1)/2)*B;T(c,se,4.967,-.045,B-.009,.12,.55,U%3?y:m(y,E,.15)),T(c,se,4.88,-.38,B-.009,.11,.22,y),U%3===1&&T(c,se,4.57,.07,.13,.17,.32,b)}}function Ae(c,p,b,y){let E=Ie("",0,0,0,0,c),k=[];E.userData.material=Ke,pn.push(E);let B=p/b,U=se=>-y*4*se*(1-se);for(let se=0;se<b;se++){let xe=(se+.5)*B-p/2,H=U((se+.5)/b),le=U((se+1)/b)-U(se/b);T(c,xe,H,0,Math.hypot(B,le)+.012,.025,.025,u.edge,0,Math.atan2(le,B)),T(c,xe,H-.054,0,.065,.115,.065,u.brass),T(E,xe,H-.16,0,.12,.13,.12,u.paper),k.push([xe,H-.16,0])}return $(c,k,2.55),c}function Re(c,p,b,y,E){for(let k=0;k<E;k++){let B=Math.sin(k*1.24)*.063,U=k%2?1:-1;T(c,p+B,b-k*.128,y,.071,.17,.074,"#365442"),T(c,p+B+U*.077,b-k*.128,y+.04,.162,.126,.117,["#488052","#659646","#a6b741","#377358"][k%4],0,.37*U)}}T(ot,0,-.49,.6,12.05,.44,10.45,u.tealDark),T(ot,0,-.23,.6,12.14,.31,10.52,u.edge),T(ot,0,-.33,.6,12.19,.055,10.57,u.oak),T(ot,0,-.112,.6,12.23,.086,10.61,u.wood);for(let c of[-5.88,5.88])for(let p of[-4.45,5.65])T(ot,c,-.43,p,.46,.59,.46,u.edge),T(ot,c,-.26,p,.48,.13,.48,u.brass);let Ce=["#be8156","#cf9561","#dca675","#dfa969","#d19b69","#cf8f60","#d99d6b"];for(let c=0;c<27;c++)for(let p=0;p<7;p++){let b=-5.98+p*2.15-c*.85%2.15,y=Math.max(-5.98,b),E=Math.min(5.98,b+2.14);if(E<=y)continue;let k=-4.39+c*.378,B=E-y,U=c*37+p*11+c*p,se=Ce[U%Ce.length];T(qt,(y+E)/2,-.043,k,B,.065,.369,se);for(let xe=0;xe<3;xe++){let H=(U+xe*7)%19/19;T(qt,y+(.24+H*.52)*B,-.009,k+(xe-1)*.081,B*(.18+H*.27),.003,.013,m(se,xe===1?u.edge:u.cream,.18))}}T(Ct,0,.79,-4.47,12,1.58,.22,"#598578"),T(Ct,-5.62,3.16,-4.47,.76,3.2,.22,"#f0d6ae"),T(Ct,2.02,3.16,-4.47,7.96,3.2,.22,"#f0d6ae"),T(Ct,-3.6,4.49,-4.47,3.29,.53,.22,"#f0d6ae"),T(Pt,-5.9,.78,.6,.22,1.56,10.18,"#598578"),T(Pt,-5.9,3.15,-1.35,.22,3.2,6.3,"#ebcda7");for(let c=-5.5;c<5.8;c+=.52)T(Ct,c,.83,-4.31,.065,1.28,.1,"#92afa0");for(let c=-4.2;c<5.7;c+=.52)T(Pt,-5.74,.83,c,.1,1.28,.065,"#92afa0");for(let[c,p]of[[.19,u.tealDark],[1.45,u.tealDark],[1.55,u.oak]])T(Ct,0,c,-4.29,12,.1,.19,p),T(Pt,-5.72,c,.6,.19,.1,10.2,p);for(let c of[-5.8,-1.65,5.84])T(Ct,c,2.39,-4.36,.22,4.76,.38,u.wood);for(let[c,p]of[[1.72,4.7],[5.62,1.55]])T(Pt,-5.87,p/2,c,.4,p,.21,u.wood);T(Pt,-5.85,1.59,3.72,.47,.1,4.04,u.wood);for(let c=0;c<6;c++)for(let p=0;p<12;p++){let b=-1.25+p*.59+c%2*.295;T(Ct,b,1.9+c*.47,-4.353,.085,.085,.016,"#dbb688",0,Math.PI/4)}let ke=Ie("",0,0,-4.46,0,Ct),Je=Ie("",-5.9,0,-1.27,Math.PI/2,Pt);he(ke,12.24,u.edge,u.tealDark,u.oak),he(Je,6.14,u.edge,u.tealDark,u.oak);let nt=Ae(Ie("",3.59,4.58,-4.04),4.36,9,.42),it=Ae(Ie("",-5.52,4.55,-1.35,Math.PI/2),5.86,11,.34);for(let[c,p]of[[5.73,9],[5.4,5],[-1.82,6],[-5.38,8]])Re(Kt,c,4.65,-4.03,p);for(let[c,p]of[[1.56,9],[1.25,5]])Re(Kt,-5.52,4.62,c,p);let ft=Ie("",-3.6,2.94,-4.45),At=Ie("",0,0,0,0,ft);for(let c of[-1.65,1.65])T(At,c,0,.06,.16,2.83,.32,u.wood);for(let c of[-1.39,1.39])T(At,0,c,.07,3.49,.14,.34,u.wood);for(let c of[-.54,.54])T(At,c,0,.13,.074,2.72,.14,u.cream);for(let c of[-.31,.72])T(At,0,c,.13,3.24,.078,.14,u.cream);T(At,0,-1.48,.29,3.78,.14,.68,u.oak);for(let c of[-1.08,0,1.08])T(At,c,1.03,.17,.35,.35,.045,u.brass,0,Math.PI/4),T(At,c,1.03,.197,.23,.23,.022,u.teal,0,Math.PI/4);N(At,.34,"#fff0d1",u.rose,u.edge),Et(ft,-1.05,-1.4,.33,.48);let Lt=Ie("",0,0,0,0,ft);T(Lt,.7,-1.38,.41,.16,.3,.12,u.brass),T(Lt,.7,-1.24,.41,.1,.06,.1,u.mustard),T(Lt,.94,-1.38,.41,.06,.22,.06,u.cream),T(Lt,1.18,-1.39,.41,.32,.035,.23,u.teal),T(Lt,1.18,-1.355,.41,.29,.03,.2,u.rose),T(Lt,1.18,-1.32,.41,.24,.03,.16,u.paper);let pt=new Wn({color:"#d7e9e7",roughness:.16,metalness:0,transparent:!0,fog:!1,opacity:.13,depthWrite:!1,side:ci,forceSinglePass:!0}),Ht=new oi(3.16,2.62),mn=new Gt(Ht,pt);mn.position.set(-3.6,2.93,-4.415),mn.renderOrder=0,ee.add(mn);for(let[c,p,b,y,E,k,B]of[[0,.075,-4.325,11.86,.13,.07,u.cream],[-5.755,.075,.62,.07,.13,10.02,u.cream],[0,.148,-4.325,11.86,.022,.082,u.edge],[-5.755,.148,.62,.082,.022,10.02,u.edge],[0,4.735,-4.325,11.86,.055,.06,u.cream],[-5.76,2.4,-4.33,.055,4.55,.055,u.cream],[-5.17,2.93,-4.47,.072,2.7,.22,u.cream],[-1.98,2.93,-4.47,.072,2.7,.22,u.cream],[-3.575,4.235,-4.47,3.26,.075,.22,u.cream],[-3.575,1.61,-4.47,3.26,.075,.22,u.cream],[-5.16,2.93,-4.345,.018,2.74,.028,u.edge],[-1.99,2.93,-4.345,.018,2.74,.028,u.edge],[-3.575,4.242,-4.345,3.26,.018,.028,u.edge]])T(Kt,c,p,b,y,E,k,B);let Ft={x:1.38,y:3.36,z:-4.31,cell:.071};for(let c=-3;c<=3;c++)for(let p=-3;p<=3;p++){let b=Math.hypot(p,c);b>3.22||T(Kt,Ft.x+p*Ft.cell,Ft.y+c*Ft.cell,Ft.z,Ft.cell-.006,Ft.cell-.006,.035,b>2.55?u.edge:u.paper)}T(Kt,Ft.x,Ft.y+.035,Ft.z+.022,.022,.16,.018,u.dark),T(Kt,Ft.x+.045,Ft.y,Ft.z+.022,.12,.022,.018,u.dark),dt(Kt,Ft.x,Ft.y,Ft.z+.028,.034,u.brass),T(Kt,Ft.x,Ft.y+.25,Ft.z,.026,.09,.022,u.brass);for(let[c,p,b]of[[2.12,.4,u.rose],[4.46,.57,u.teal],[5.32,.41,u.oak]])Et(Kt,-5.77,1.63,c,p,b,c===4.46?u.cream:u.rose);for(let[c,p]of[[2.42,1.37],[5.12,1.04]]){T(Kt,c,3.005,-4.195,p,.104,.326,u.oak);for(let b of[-1,1])T(Kt,c+b*(p/2-.115),2.847,-4.25,.076,.22,.164,u.edge)}for(let c=0;c<4;c++)yn(Kt,1.943+c*.145,3.055,-4.21,[u.teal,u.rose,u.mustard,u.navy][c],.478-c*.043,.124);Et(Kt,2.866,3.052,-4.178,.434,u.teal),Et(Kt,4.963,3.052,-4.178,.52,u.rose,u.cream),Re(Kt,4.782,3.17,-3.974,5),T(Kt,5.385,3.221,-4.16,.156,.321,.176,u.cream),dt(Kt,5.385,3.42,-4.16,.085,u.mustard);let Rt=ge.desk=Ie("desk",-3.7,0,-3.45),Ot=Qe(Rt);T(Rt,0,1.22,0,3.3,.18,1.3,u.oak);for(let c=0;c<11;c++)T(Rt,-1.49+c*.298,1.318,0,.285,.017,1.27,c%3?"#d8b68b":"#c9a779");for(let c of[-1.42,1.42])for(let p of[-.46,.46])T(Ot,c,.58,p,.14,1.16,.14,u.edge);for(let c=0;c<3;c++)T(Ot,1.03,.43+c*.25,.02,.68,.235,1,u.teal),T(Ot,1.03,.43+c*.25,.55,.19,.05,.06,u.brass);for(let c of[-1,1]){T(Rt,c*.3-.12,1.365,.07,.59,.055,.76,u.rose,0,c*.045);for(let p=0;p<4;p++)T(Rt,c*.29-.12,1.397+p*.009,.07,.54,.008,.7,u.paper,0,c*.035);for(let p=0;p<6;p++)T(Rt,c*.29-.12,1.442,-.17+p*.073,.38,.007,.012,"#acb3a0")}T(Rt,.5,1.37,.28,.04,.045,.57,u.navy,-.26),Ti(Rt,-1.13,1.32,-.24,.76),T(Rt,.77,1.49,-.36,.26,.34,.26,u.cream);for(let c=0;c<4;c++)T(Rt,.69+c*.05,1.76,-.37,.027,.41,.03,c%2?u.rose:u.navy,0,(c-1)*.1);for(let c=0;c<3;c++)T(Rt,.34+c*.02,1.35+c*.028,-.42,.3,.023,.23,[u.mustard,u.rose,u.tealLight][c]);T(Rt,-1.34,1.42,.32,.17,.22,.17,u.cream),T(Rt,-1.45,1.47,.32,.05,.08,.05,u.cream),T(Rt,-1.34,1.53,.32,.12,.02,.12,u.edge),T(Rt,1.34,1.38,-.5,.38,.055,.29,u.teal),T(Rt,1.34,1.435,-.5,.34,.045,.26,u.rose),T(Rt,1.34,1.49,-.5,.28,.045,.22,u.paper);let nn=Ie("desk",-.4,0,1.27,-.18,Rt);T(nn,0,.7,0,.87,.17,.82,u.teal);for(let c of[-.34,.34])for(let p of[-.29,.29])T(nn,c,.34,p,.1,.68,.1,u.edge);for(let c=0;c<5;c++)T(nn,-.35+c*.176,1.18,.33,.12,.86,.12,u.teal);T(nn,0,1.59,.33,.9,.13,.16,u.tealDark),T(nn,0,.8,.02,.78,.065,.72,u.rose);let cn=ge.calendar=Ie("calendar",-5.69,2.84,-2.98,Math.PI/2);T(cn,0,0,0,1.9,1.72,.09,u.edge),T(cn,0,0,.06,1.72,1.54,.08,"#b59265"),T(cn,-.25,.11,.12,1,1.23,.07,u.paper),T(cn,-.25,.63,.17,1.01,.23,.05,u.rose);for(let c=0;c<7;c++)for(let p=0;p<4;p++)T(cn,-.65+c*.128,.34-p*.18,.17,.065,.064,.012,p===1&&c===3?u.rose:"#b6b5a2");for(let c=0;c<3;c++)T(cn,.58,.46-c*.43,.16,.4,.32,.03,[u.mustard,u.tealLight,u.cream][c],0,(c-1)*.08),dt(cn,.58,.56-c*.43,.19,.043,u.rose);let mt=ge.shelf=Ie("shelf",-5.19,0,-.1,Math.PI/2),St=Qe(mt);T(St,0,1.74,-.32,2.68,3.45,.09,u.edge);for(let c of[-1.37,1.37])T(St,c,1.77,0,.16,3.54,.78,u.oak);for(let c=0;c<5;c++)if(T(mt,0,.18+c*.84,0,2.9,.12,.85,u.oak),c!==4){for(let p=0;p<(c===2?6:11);p++)yn(mt,-1.17+p*.228,.245+c*.84,.035,[u.teal,u.rose,u.navy,u.mustard,u.cream][(p+c*2)%5],.49+(p*7+c)%4*.065,.15+p%2*.025);if(c===2){for(let p=0;p<3;p++)T(mt,.7,1.99+p*.12,.1,.65,.1,.42,p%2?u.tealLight:u.cream);T(mt,.7,2.42,.1,.35,.13,.3,u.brass)}}Et(mt,.87,3.6,0,.68,u.teal);for(let c of[-1,1]){for(let p of[.19,3.54])T(St,c*1.36,p,0,.17,.18,.84,u.wood);for(let p of[.18,1.02,1.86,2.7,3.54])dt(St,c*1.363,p,.382,.081,u.brass)}for(let c=0;c<5;c++)T(St,0,.128+c*.84,.395,2.79,.053,.059,u.wood);for(let c=0;c<3;c++)T(mt,-.67,3.67+c*.12,0,.66,.1,.47,[u.teal,u.paper,u.rose][c]);let Qt=ge.wardrobe=Ie("wardrobe",-.25,0,-3.63);T(Qt,0,1.68,-.39,2.55,3.25,.1,u.tealDark);for(let c of[-1.32,1.32])T(Qt,c,1.7,0,.16,3.4,1.05,u.teal);for(let c of[.2,3.4])T(Qt,0,c,0,2.85,.18,1.15,u.teal);T(Qt,0,2.83,0,2.53,.06,.06,u.brass);for(let c=0;c<6;c++){let p=-.91+c*.36;T(Qt,p,2.67,0,.04,.28,.04,u.brass);for(let b=0;b<9;b++)T(Qt,p,2.48-b*.125,.04,.21+(b<2?.1:b*.009),.122,.51,[u.rose,u.cream,u.navy,u.mustard,u.tealLight,u.paper][c])}for(let c of[-.67,.67])T(Qt,c,.51,0,1.15,.5,.89,u.oak),T(Qt,c,.54,.48,.26,.06,.06,u.brass);for(let c of[-1,1]){let p=Ie("wardrobe",c*1.31,0,.56,0,Qt);W.push({group:p,side:c});let b=Qe(p);T(b,-c*.647,1.84,0,1.28,2.92,.095,u.teal);let y=-c*.647;for(let E of[-.538,.538])T(b,y+E,1.84,.078,.082,2.69,.056,u.tealDark);for(let E of[.51,1.17,3.16])T(b,y,E,.078,1.12,.082,.06,u.tealDark);for(let[E,k]of[[.84,.465],[2.165,1.806]]){T(b,y,E,.065,.918,k,.06,"#498985");for(let B of[-.415,.415])T(b,y+B,E,.099,.021,k-.08,.018,u.tealLight);for(let B of[-1,1])T(b,y,E+B*(k/2-.04),.1,.85,.023,.018,u.tealLight)}T(b,y,2.42,.104,.313,.313,.022,u.tealDark,0,Math.PI/4),T(b,y,2.42,.12,.212,.212,.02,u.brass,0,Math.PI/4);for(let E=0;E<8;E++){let k=E*Math.PI/4;T(b,y+Math.cos(k)*.298,2.42+Math.sin(k)*.298,.11,E%2?.079:.112,.03,.021,u.brass,0,k)}for(let E of[1.56,1.91])T(p,-c*1.142,E,.102,.112,.091,.073,u.brass);T(p,-c*1.142,1.74,.117,.054,.37,.056,u.brass)}for(let[c,p,b]of[[-.58,1.04,u.wood],[.56,.88,u.mustard]]){T(Qt,c,3.69,-.05,p,.38,.73,b),T(Qt,c,3.88,-.05,p+.042,.073,.774,m(b,u.cream,.3));for(let y of[-.28,.28])T(Qt,c+y*p,3.71,-.05,.067,.439,.79,u.edge);T(Qt,c,3.78,.34,.14,.14,.048,u.brass)}T(Qt,.88,3.99,.18,.18,.16,.18,u.edge),T(Qt,.88,4.1,.18,.23,.045,.23,u.brass);for(let c=0;c<4;c++)T(Qt,.8+c*.055,4.15+c*.055,.18,.12,.1,.12,c%2?u.leaf:u.tealDark);Re(Qt,.89,4.09,.444,5),Re(Qt,1.136,3.92,.45,3);let Zt=ge.bed=Ie("bed",3.9,0,-2.2);for(let c of[-1.18,1.18])for(let p of[-1.64,1.64])T(Zt,c,.21,p,.17,.43,.17,u.edge);T(Zt,0,.43,0,2.81,.24,3.78,u.oak);let Bi=Qe(Zt);T(Bi,0,1.01,-1.89,2.7,1.18,.09,u.edge);for(let c=-6;c<=6;c++){let p=1.34-Math.abs(c)*.035;T(Bi,c*.198,.39+p/2,-1.82,.193,p,.15,u.teal),T(Bi,c*.198,.39+p,-1.82,.196,.07,.18,u.oak),c%2===0&&dt(Bi,c*.198,1.22,-1.739,.04,u.brass)}for(let c of[-1,1])T(Bi,c*1.317,1.06,-1.83,.15,1.37,.2,u.wood),T(Bi,c*1.317,1.74,-1.83,.17,.08,.21,u.brass);T(Zt,0,.325,0,2.72,.075,3.64,u.edge),T(Zt,0,.68,0,2.65,.28,3.59,u.paper),T(Zt,0,.645,0,2.68,.048,3.61,"#dabd98");for(let c=-11;c<=11;c++)for(let p=0;p<24;p++){let b=-.87+p*.115,y=Math.abs(c)===11,E=.995-(y?.06:0)+.019*Math.cos(c*1.19)-(p===23?.055:0),k=y||p===23?.57:.805,B=Math.abs((c+15)%6-3),U=Math.abs((p+2)%6-3),xe=p===0||p===1||p===22||B+U===3?"#a9c3ac":B+U===0?u.paper:B+U<3?"#6e9990":u.teal;T(Zt,c*.12,(k+E)/2,b,.12,E-k,.115,xe)}for(let c of[-1,1]){let p=c*.67;T(Zt,p,.93,-1.38,1.12,.17,.61,u.cream),T(Zt,p,1.03,-1.38,.98,.16,.55,u.paper),T(Zt,p,1.12,-1.38,.74,.055,.44,u.paper);for(let b of[-1,1])T(Zt,p+b*.47,1.04,-1.38,.05,.15,.58,u.tealLight)}T(Zt,.02,1.19,-1.16,.55,.5,.22,u.mustard,0,-.13),T(Zt,.02,1.2,-1.04,.22,.22,.03,u.cream,0,.68);for(let c=0;c<24;c++){let p=-1.39+c*.12,b=c%6===2,y=c===23?.115:.12,E=1.056+Math.sin(c*1.45)*.014;T(Zt,p,E,1.26,y,.106,.76,b?"#dc9b79":u.rose);for(let k of[-1,1])T(Zt,p,E+.056,1.26+k*.27,y,.016,.039,u.cream);c%2&&T(Zt,p,E-.045,1.712,.056,.045,.16,u.cream),(c===0||c===23)&&T(Zt,p,.82,1.26,y,.48,.76,u.rose)}T(Zt,.62,1.058,.28,.41,.062,.53,u.navy,-.26),T(Zt,.62,1.097,.28,.33,.036,.47,u.paper,-.26),T(Zt,.62,1.128,.28,.41,.026,.53,u.tealDark,-.26),T(Zt,.62,1.145,.24,.23,.012,.092,u.brass,-.26);for(let c of[-2.25,-1.71])for(let p of[-1.4,-.78])T(Zt,c,.12,p,.09,.24,.09,u.edge);T(Zt,-1.98,.535,-1.09,.69,.76,.76,u.wood),T(Zt,-1.98,.953,-1.09,.75,.102,.85,u.oak);for(let c of[.36,.707])T(Zt,-1.98,c,-.687,.59,.297,.076,u.cream),T(Zt,-1.98,c,-.606,.17,.052,.09,u.brass);Ti(Zt,-1.98,1.01,-1.09,.79);let ls=Qe(ge.rug=Ie("rug",-1.65,0,1.62));for(let c=-22;c<=22;c++)for(let p=-16;p<=16;p++){let b=Math.hypot(c/23,p/17);if(b>1)continue;let y=Math.cos(Math.atan2(p,c)*10),E=Math.abs((c+27)%9-4)+Math.abs((p+18)%9-4),k="#e5d8b8";b>.951?k=u.tealDark:b>.845?k=y>.46?u.mustard:u.rose:b>.78?k=u.paper:b>.725+y*.038?k=u.teal:E===2?k="#dbcaab":E===0&&(k=u.rose),T(ls,c*.115,.025,p*.115,.112,.036,.112,k)}let fn=ge.radio=Ie("radio",-5.12,0,3,Math.PI/2),Yi=Qe(fn);for(let c of[-.94,.94])for(let p of[-.34,.34])T(Yi,c,.17,p,.12,.34,.12,u.edge);T(Yi,0,.64,0,2.34,.78,.95,u.oak);for(let c=0;c<16;c++)T(Yi,-.97+c*.129,.65,.495,.06,.58,.07,u.edge);T(fn,-.35,1.37,-.02,1.3,.64,.5,u.tealDark),T(fn,-.55,1.38,.25,.69,.44,.035,u.cream);for(let c=0;c<7;c++)for(let p=0;p<4;p++)dt(fn,-.81+c*.088,1.24+p*.091,.278,.027,u.edge);T(fn,.055,1.45,.253,.24,.15,.04,u.mustard);for(let c=0;c<6;c++)T(fn,-.036+c*.036,1.46,.278,.012,c%2?.042:.081,.018,u.edge);T(fn,-.35,1.667,-.02,1.3,.06,.5,u.wood);for(let c of[-.68,-.021])T(fn,c,1.767,-.039,.078,.171,.086,u.brass);T(fn,-.35,1.84,-.039,.736,.083,.103,u.edge);for(let c of[-.01,.13])dt(fn,c,1.23,.29,.09,u.brass);T(fn,-.86,1.99,-.09,.027,.72,.027,u.brass,0,-.22);for(let c=0;c<4;c++)T(fn,.73,1.09+c*.075,.04,.49,.057,.51,c%2?u.paper:u.rose);Et(fn,.71,1.35,-.03,.47);let wi=ge.garden=Ie("garden",4.4,0,3.4),zs=Qe(wi);for(let c=0;c<3;c++){let p=.18+c*.26,b=-.62+c*.55;T(zs,b,p,-.13,.62,.09,.8,u.oak);for(let y of[-.45,.17])T(zs,b,p/2,y,.07,p,.07,u.edge);Et(wi,b,p+.05,-.11,[.73,.92,1.15][c],[u.teal,u.rose,u.oak][c],[u.cream,"#e9605c","#faf2cb"][c])}let gn=Qe(ge.lounge=Ie("lounge",-2.85,0,1.3,Math.PI/2));for(let c of[-.57,.57])for(let p of[-.5,.5])T(gn,c,.17,p,.13,.34,.13,u.edge);T(gn,0,.46,0,1.44,.25,1.5,u.oak);for(let c=0;c<10;c++)for(let p=0;p<9;p++)dt(gn,-.58+c*.13,.69+(c>0&&c<9&&p>0&&p<8?.04:0),-.48+p*.13,.132,(c+p)%4?"#c89669":"#d4a87a");for(let c=-5;c<=5;c++){let p=1.24-Math.abs(c)*.039;T(gn,c*.13,.53+p/2,-.64,.129,p,.2,c%2?u.rose:"#c97149")}for(let c of[-1,1]){let p=c*.76;T(gn,p,.8,0,.2,.75,1.45,u.wood),T(gn,p,1.2,.02,.24,.11,1.51,u.edge),T(gn,p,1.234,.02,.2,.067,1.45,u.oak),T(gn,c*.862,.823,.03,.023,.47,1.08,u.oak);for(let b=0;b<8;b++)T(gn,c*.875,.82,-.435+b*.134,.008,.37,.038,u.wood)}for(let c=-2;c<=2;c++)for(let p=-2;p<=2;p++){let b=Math.abs(c)+Math.abs(p);T(gn,c*.125,1.12+p*.125,-.397,.125,.125,b>=3?.16:.238,b===2?u.cream:u.mustard)}T(gn,0,1.668,-.64,1.304,.133,.217,u.wood),T(gn,-.36,1.811,-.6,.46,.153,.28,u.teal);for(let c=0;c<6;c++)T(gn,-.55+c*.078,1.47,-.47,.076,.55,.09,c%3?u.teal:u.tealLight),T(gn,-.55+c*.078,1.16,-.47,.035,.096,.06,u.paper);T(gn,.19,.833,.26,.42,.06,.45,u.paper,.26),T(gn,.19,.874,.26,.45,.021,.47,u.tealDark,.26);let Wa=Qe(ge.readingLamp=Ie("readingLamp",-4.1,0,.16));Ti(Wa,0,1.13,0,1.08),T(Wa,0,.61,0,.07,1.25,.07,u.edge),T(Wa,0,.065,0,.5,.13,.5,u.brass);let ks=Qe(ge.stool=Ie("stool",-.95,0,1.6));for(let c=0;c<5;c++)T(ks,0,.16+c*.095,0,.95-Math.abs(c-2)*.09,.095,.83,c%2?"#c89963":"#d9b486");T(ks,0,.67,0,1.25,.1,1,u.edge),T(ks,-.14,.75,.03,.74,.045,.56,u.oak);for(let c of[-.32,.02])T(ge.stool,c,.796,.02,.256,.032,.258,u.cream),T(ge.stool,c,.85,.02,.17,.102,.17,u.paper),T(ge.stool,c,.9,.02,.13,.015,.13,u.edge),T(ge.stool,c+.104,.87,.02,.067,.066,.041,u.paper);T(ge.stool,.343,.801,-.106,.244,.055,.263,u.teal);for(let c=0;c<3;c++)T(ge.stool,.343,.837+c*.027,-.106,.166,.027,.185,u.mustard,c*.4);let cr=ge.art=Ie("art",3.92,2.99,-4.25);T(cr,0,0,0,.58,.82,.08,u.edge),T(cr,0,0,.05,.46,.68,.04,u.paper),T(cr,0,-.03,.074,.024,.41,.014,u.tealDark,0,-.13);for(let c=0;c<4;c++){let p=c%2?-1:1;T(cr,p*.067,-.136+c*.068,.084,.153,.069,.022,c%2?u.green:u.teal,0,p*.55)}T(cr,.038,.185,.097,.142,.142,.032,u.rose),T(cr,.038,.185,.118,.067,.067,.028,u.mustard);let Nr=ge.entrance=Ie("entrance",5.89,0,1.25,-Math.PI/2),yt=Ie("entrance",0,0,0,0,Nr);for(let c of[-1,1]){T(yt,c*1.21,1.72,0,.29,3.45,.35,u.edge),T(yt,c*1.22,1.72,-.18,.17,3.42,.08,u.oak);for(let p of[.22,3.14])T(yt,c*1.21,p,0,.37,.19,.52,u.tealDark)}T(yt,0,3.33,0,2.82,.22,.52,u.edge),T(yt,0,3.43,0,3,.092,.64,u.oak);for(let c=-5;c<=5;c++)T(yt,c*.28,3.53,-.06,.273,.12,.66,u.tealDark),T(yt,c*.28,3.45,-.49,.273,.11,.24,u.tealDark);T(yt,0,.025,-.16,2.2,.05,.58,u.edge);for(let c=0;c<3;c++){let p=-.13-c*.17,b=-.54-c*.36;T(yt,0,p,b,2.48,.17,.4,"#c6cab9"),T(yt,0,p+.061,b,2.56,.06,.43,u.oak)}let hi=Ie("entrance",1.2,2.6,-.48,0,yt);T(hi,0,.38,.14,.08,.08,.54,u.edge),T(hi,0,.25,0,.045,.29,.045,u.brass);for(let c of[-.21,.21])T(hi,0,c,0,.37,.065,.37,u.edge);let jn=Ie("entrance",0,0,0,0,hi);jn.userData.material=Fe,T(jn,0,0,0,.28,.37,.28,"#ffe095"),$(hi,[[0,0,0]],5.1);let ui=Ie("entrance",-1.04,0,.03,0,Nr),ja=Ie("entrance",0,0,0,0,ui),zi=new Gt(Ht,pt);zi.scale.set(1.65/3.16,1.86/2.62,1),zi.position.set(1.025,2.065,0),zi.userData.station="entrance",ui.add(zi);function Hs(c,p,b,y,E=3,k=2){T(c,1.025,.59,0,2.03,1.12,.13,p),T(c,1.025,3.11,0,2.03,.24,.13,p);for(let B of[.11,1.94])T(c,B,2.07,0,.2,1.86,.13,p);for(let B=1;B<E;B++)T(c,.21+B*1.63/E,2.07,0,.052,1.87,.075,y);for(let B=1;B<k;B++)T(c,1.025,1.15+B*1.84/k,0,1.65,.058,.081,y);for(let B of[-1,1]){for(let U of[.18,1.87])T(c,U,1.62,B*.08,.067,2.91,.046,b);for(let U of[.19,1.14,3.02])T(c,1.025,U,B*.08,1.76,.076,.052,b);for(let U=0;U<7;U++)T(c,.34+U*.228,.66,B*.075,.185,.77,.04,m(p,b,.19));T(c,1.85,1.54,B*.14,.105,.31,.07,u.brass),T(c,1.73,1.6,B*.19,.31,.064,.087,u.brass)}}Hs(ja,u.tealDark,u.oak,u.tealDark),T(Nr,0,.06,.63,1.76,.045,.66,u.rose);for(let c=0;c<10;c++)T(Nr,-.76+c*.169,.086,.63,.02,.006,.54,u.cream);for(let c of Object.keys(ge))C[c]&&(ut[c]={});function hn(c,p){var B;let b=ge[c],y=Ie(c,0,0,0,0,b);y.visible=!1,ut[c][p]=y;let E=p==="cream",k=E?u.cream:u.navy;if(c==="bed"){for(let U=0;U<(E?3:9);U++)T(y,E?-.84+U*.84:-1.2+U*.3,1.18,-1.73,E?.8:.2,E?1.45:1.65-Math.abs(U-4)*.1,.23,k);T(y,0,.26,0,2.64,.24,3.58,E?u.paper:u.navy)}else if(c==="lounge"){T(y,0,1.17,-.49,1.23,E?1.12:1.48,.25,k);for(let U of[-.76,.76])T(y,U,.93,.05,.25,E?.62:.34,1.48,k)}else if(c==="desk")if(T(y,0,.95,-.47,2.64,.36,.12,k),E)T(y,1.04,1.17,.02,.74,.13,1.07,u.cream);else for(let U of[-1.43,1.43])T(y,U,.32,0,.16,.07,1.14,u.brass);else if(c==="shelf"){for(let U=0;U<4;U++)T(y,(U%2?1:-1)*.27,.59+U*.84,.05,.075,.72,.72,k);T(y,0,3.64,0,E?2.9:3.12,.13,E?.87:1,k)}else if(c==="wardrobe"){T(y,0,3.51,0,E?2.86:3.06,E?.1:.18,1.2,k);for(let U of W){let se=Ie(c,0,0,0,0,U.group);se.visible=!1,((B=y.userData).doorPanels||(B.doorPanels=[])).push(se);for(let xe=0;xe<3;xe++)T(se,-U.side*.65,.98+xe*.87,.077,1.08,E?.71:.025,.035,k)}}else if(c==="stool"){T(y,0,.7,0,E?1.38:1.27,.12,E?1.1:1.04,k);for(let U of[-.5,.5])T(y,U,.28,0,.09,.53,.78,E?u.cream:u.brass)}else if(c==="radio"){T(y,0,1.04,0,2.5,.12,1.06,k);for(let U of[-1.06,1.06])T(y,U,.63,.55,.07,.7,.1,E?u.cream:u.brass)}else if(c==="readingLamp")for(let U=0;U<3;U++)T(y,0,1.95+U*.1,0,E?.62:.8-U*.18,.1,E?.62:.8-U*.18,k);else if(c==="garden")for(let U=0;U<3;U++)T(y,-.62+U*.55,.1+U*.13,-.13,E?.42:.08,.18+U*.26,.56,k);else if(c==="rug")for(let U=-15;U<=15;U++)T(y,U*.14,.05,0,.06,.014,2.4*Math.sqrt(1-(U/18)**2),E?u.paper:U%3?u.navy:u.brass)}function un(c,p,b,y,E){let k=new P(...p),B=new P(...b),U=k.distanceTo(B),se=Math.ceil(U/(y*.7));for(let xe=0;xe<=se;xe++){let H=k.clone().lerp(B,xe/se);dt(c,H.x,H.y,H.z,y,E)}}function Ai(c,p,b,y,E,k,B){for(let U=0;U<=Math.floor(E/.13);U++)T(c,p-E/2+U*.13,b,y,.035,k,.038,B);for(let U=0;U<=Math.floor(k/.13);U++)T(c,p,b-k/2+U*.13,y+.021,E,.035,.025,B)}function Xn(c,p,b,y,E,k,B,U,se=0){for(let xe=-E;xe<=E;xe+=.11)for(let H=-k;H<=k;H+=.11){let le=Math.hypot(xe/E,H/k),Ge=se?.88+.12*Math.cos(Math.atan2(H/k,xe/E)*se):1;le<=Ge&&T(c,p+xe,b,y+H,.113,B,.113,U)}}function fi(c,p){var xe;let b=ge[c],y=d[p],E=Ie(c,0,0,0,0,b);E.visible=!1,E.userData.variant=p,ut[c][p]=E;let k=p==="rattan",B=p==="walnut",U=p==="loft",se=p==="blossom";if(c==="desk"){for(let H of[-1.39,1.39])if(U){for(let le of[-.46,.46])T(E,H,.58,le,.1,1.16,.1,y.edge);T(E,H,.08,0,.11,.1,1.02,y.edge),un(E,[H,.14,-.4],[H,1.13,.4],.07,y.edge)}else if(p==="nordic"){for(let le of[-.48,.48])un(E,[H,.08,le],[H,1.17,0],.11,y.wood);T(E,H,.43,0,.09,.09,.69,y.edge)}else for(let le of[-.43,.43])un(E,[H,.07,le],[H*.95,1.17,le*.85],se?.14:.11,y.edge);if(T(E,B||se?0:.99,1,.03,B||se?2.55:.81,.33,.98,y.wood),k)Ai(E,.99,1,.54,.69,.25,y.light);else for(let H=0;H<(B||se?3:1);H++){let le=B||se?-.85+H*.85:.99;T(E,le,1,.535,B||se?.79:.68,.27,.05,y.accent),T(E,le,1,.58,se?.09:.2,.045,.05,se?u.cream:u.brass)}U&&un(E,[-1.28,.18,-.47],[1.28,1.12,-.47],.065,y.edge)}else if(c==="shelf"){for(let H of[-1.36,1.36])for(let le of[-.31,.3])T(E,H,1.77,le,U?.085:.12,3.54,.12,y.edge);if(k)Ai(E,0,1.81,-.35,2.59,3.25,y.wood);else if(U)un(E,[-1.27,.26,-.35],[1.27,3.5,-.35],.06,y.edge),un(E,[1.27,.26,-.35],[-1.27,3.5,-.35],.06,y.edge);else{T(E,0,1.78,-.36,2.63,3.38,.075,B?y.dark:y.light);for(let H=0;H<4;H++)T(E,(H%2?1:-1)*.52,.6+H*.84,.04,.09,.73,.68,y.wood)}if(se)for(let H=-6;H<=6;H++)T(E,H*.21,3.5+.22*Math.sqrt(1-(H/7)**2),0,.205,.18,.79,y.accent);B&&(T(E,0,3.52,0,2.85,.15,.9,y.wood),T(E,0,.06,0,2.7,.12,.8,y.dark))}else if(c==="wardrobe"){for(let H of W){let le=Ie(c,0,0,0,0,H.group),Ge=-H.side*.647;le.visible=!1,le.userData.variant=p,((xe=E.userData).doorPanels||(xe.doorPanels=[])).push(le),T(le,Ge,1.84,-.015,1.28,2.92,.08,k?y.dark:y.accent);for(let rt of[-.59,.59])T(le,Ge+rt,1.84,.045,.075,2.92,.07,y.wood);for(let rt of[.43,3.25])T(le,Ge,rt,.045,1.22,.08,.07,y.wood);if(k)Ai(le,Ge,1.84,.052,1.1,2.66,y.light);else if(B)for(let rt=0;rt<8;rt++)T(le,Ge-.49+rt*.14,1.84,.06,.06,2.6,.04,rt%2?y.wood:y.dark);else if(U){for(let rt of[-.53,.53])for(let gt of[.62,1.4,2.22,3.06])dt(le,Ge+rt,gt,.087,.06,u.brass);for(let rt=0;rt<6;rt++)T(le,Ge,2.36+rt*.11,.042,.72,.035,.026,y.dark)}else if(se){for(let rt=-4;rt<=4;rt++)T(le,Ge+rt*.11,2.01+.12*Math.sqrt(1-(rt/5)**2),.05,.105,1.84+.24*Math.sqrt(1-(rt/5)**2),.04,y.light);for(let rt=0;rt<4;rt++)dt(le,Ge+Math.cos(rt*Math.PI/2)*.1,2.66+Math.sin(rt*Math.PI/2)*.1,.09,.12,u.cream)}else T(le,Ge-H.side*.23,1.84,.045,.53,2.74,.04,y.light),T(le,Ge,.97,.075,1.12,.06,.03,y.wood)}(B||se)&&T(E,0,3.49,0,2.92,.12,1.16,y.wood)}else if(c==="bed"){if(k){T(E,0,1.22,-1.87,2.65,1.68,.08,y.dark),Ai(E,0,1.26,-1.8,2.42,1.38,y.light);for(let H of[-1.3,1.3])T(E,H,1.14,-1.83,.11,1.94,.15,y.wood);for(let H of[.53,2.03])T(E,0,H,-1.8,2.7,.1,.13,y.wood)}else if(U){for(let H of[-1.27,1.27])T(E,H,1.05,-1.86,.1,1.91,.1,y.edge);for(let H of[.8,1.98])T(E,0,H,-1.86,2.58,.08,.1,y.edge);for(let H=-5;H<=5;H++)T(E,H*.22,1.4,-1.86,.055,1.12,.055,y.edge)}else for(let H=-7;H<=7;H++){let le=se?1.22+.6*Math.sqrt(1-(H/8)**2):B?1.25+.35*Math.abs(H/7):1.12+.5*(1-Math.abs(H/7));T(E,H*.175,.43+le/2,-1.84,.17,le,se?.26:.16,se?H%3?y.accent:y.light:B?y.wood:H<0?y.accent:y.light)}if(B)for(let H of[-1.35,1.35])T(E,H,1.18,-1.68,.12,1.5,.4,y.wood)}else if(c==="radio"){T(E,0,.98,0,2.36,.12,.98,y.wood),T(E,0,.37,0,2.2,.1,.88,y.wood);for(let H of[-1.06,1.06]){T(E,H,.68,0,.11,.56,.9,y.wood);for(let le of[-.32,.32])un(E,[H,.03,le],[H*.94,.38,le*.9],.095,y.edge)}for(let H of[-.54,.54])if(k)T(E,H,.67,.39,.98,.47,.045,y.dark),Ai(E,H,.67,.43,.93,.43,y.light);else{if(T(E,H,.67,.43,.97,.47,.05,B?y.wood:H<0?y.accent:y.light),T(E,H+.32,.7,.49,.09,.055,.04,u.brass),U)for(let le of[-.4,.4])for(let Ge of[.5,.84])dt(E,H+le,Ge,.48,.05,y.edge);if(B)for(let le=0;le<7;le++)T(E,H-.41+le*.137,.67,.47,.025,.42,.025,y.light)}}else if(c==="garden"){for(let H=0;H<3;H++){let le=-.62+H*.55,Ge=.18+H*.26;se?Xn(E,le,Ge,-.13,.4,.43,.08,H%2?y.light:y.accent,5):T(E,le,Ge,-.13,.66,.08,.79,y.wood);for(let rt of[-.43,.16])p==="nordic"&&un(E,[le-.24,.04,rt],[le,Ge,rt],.065,y.edge),T(E,le+(p==="nordic"?.24:0),Ge/2,rt,U?.06:.09,Ge,.07,y.edge)}(k||U)&&(un(E,[-.88,.1,-.48],[.78,.94,-.48],.065,y.edge),un(E,[-.88,.08,-.48],[-.88,.6,-.48],.07,y.edge))}else if(c==="lounge"){for(let H of[-.55,.55])for(let le of[-.49,.49])un(E,[H,.05,le],[H*.9,.63,le*.83],U?.075:.1,y.edge);if(T(E,0,.56,0,1.36,.18,1.35,y.wood),T(E,0,.71,.02,1.25,.19,1.19,y.fabric),k){Ai(E,0,1.27,-.59,1.25,1.02,y.light);for(let H of[-.66,.66])T(E,H,1.26,-.6,.09,1.2,.11,y.wood);T(E,0,1.85,-.6,1.42,.08,.13,y.wood)}else if(se||B){for(let H=-4;H<=4;H++){let le=.83+.45*Math.sqrt(1-(H/5)**2);T(E,H*.15,.65+le/2,-.55,.145,le,.22,se&&H%2?y.light:y.accent)}for(let H of[-.7,.7])T(E,H,1.32,-.38,.16,.88,.48,y.accent)}else{T(E,0,1.24,-.58,1.23,.98,.16,y.accent);for(let H of[-.68,.68])un(E,[H,.12,.6],[H,1.8,-.6],U?.08:.12,y.edge)}for(let H of[-.75,.75])T(E,H,.98,.1,.13,.47,.12,y.edge),T(E,H,1.19,0,.2,.1,1.43,B?y.wood:y.light);T(E,.12,1.01,-.31,.57,.49,.18,se?u.cream:y.light,0,-.13)}else if(c==="readingLamp"){if(p==="nordic")for(let H=0;H<3;H++){let le=H*Math.PI*2/3;un(E,[Math.cos(le)*.36,.06,Math.sin(le)*.36],[0,1.78,0],.07,y.wood)}else Xn(E,0,.07,0,.3,.3,.12,y.edge),T(E,0,.91,0,.07,1.76,.07,y.edge);if(k){for(let H of[1.7,2.31])T(E,0,H,0,.64,.08,.64,y.wood);for(let H of[-.29,.29])for(let le=-.27;le<.3;le+=.09)T(E,H,2,le,.045,.59,.045,y.wood);for(let H of[-.29,.29])for(let le=-.27;le<.3;le+=.09)T(E,le,2,H,.045,.59,.045,y.wood);T(E,0,2,0,.42,.49,.42,"#ffdfa0")}else if(U){un(E,[0,1.7,0],[.35,2.16,0],.08,y.edge),dt(E,0,1.7,0,.15,u.brass);for(let H=0;H<4;H++)T(E,.29,1.98+H*.09,0,.56-H*.1,.095,.47-H*.075,y.accent)}else for(let H=0;H<7;H++){let le=B?.44*Math.sqrt(1-(H/8)**2):se?.16+Math.sin(H/6*Math.PI)*.19:.43-H*.039;Xn(E,0,1.78+H*.077,0,le,le,.079,H===0?"#ffe2a6":se?H%2?y.light:y.accent:B?"#c58d49":y.light,se?5:0)}}else if(c==="stool")if(k){for(let H of[-.39,.39])Ai(E,0,.35,H,.91,.48,y.light);for(let H of[-.47,.47])T(E,H,.34,0,.07,.55,.8,y.wood);T(E,0,.69,0,1.25,.12,1.02,y.wood)}else{if(U){T(E,0,.69,0,1.29,.12,1.02,y.wood);for(let H of[-.52,.52]){for(let le of[-.39,.39])T(E,H,.33,le,.07,.59,.07,y.edge);T(E,H,.08,0,.075,.075,.86,y.edge)}}else{Xn(E,0,.69,0,B?.76:.7,.56,.11,se?y.light:y.wood,se?5:0);for(let H=0;H<3;H++){let le=H*Math.PI*2/3;un(E,[Math.cos(le)*.49,.04,Math.sin(le)*.4],[Math.cos(le)*.31,.66,Math.sin(le)*.3],.095,y.edge)}}B&&Xn(E,0,.23,0,.61,.43,.07,y.wood)}else if(c==="rug"){for(let H=-22;H<=22;H++)for(let le=-16;le<=16;le++){let Ge=H/22,rt=le/16,gt=Math.hypot(Ge,rt);if(!(se?gt<=.87+.13*Math.cos(Math.atan2(rt,Ge)*6):U?!0:gt<=1))continue;let wt=k?le%3?y.light:y.wood:B?(Math.abs(H)+Math.abs(le))%9<3?y.accent:y.light:U?(Math.floor((H+22)/6)+Math.floor((le+16)/6))%2?y.dark:y.fabric:se?gt<.24?u.mustard:gt>.68?y.accent:y.light:le+16<Math.abs(H)*.8?y.light:le%9<3?y.dark:y.fabric;T(E,H*.113,.027,le*.113,.111,.04,.111,wt)}if(k)for(let H=-11;H<=11;H++)for(let le of[-1,1])T(E,H*.14,.023,le*(1.76-Math.abs(H)*.038),.045,.028,.24,y.light)}}function ei(c){let p=v[c],b=Ie("");b.visible=!1,It[c]=b;let y=Ie("",0,0,0,0,ft),E=Ie("entrance",0,0,0,0,ui);y.visible=!1,E.visible=!1,b.userData.parts=[y,E];let k=c==="washitsu",B=c==="loft",U=c==="french",se=c==="coastal",xe=c==="cabin",H=xe?.28:B?.23:.3,le=B?.59:xe?1.47:.6;for(let Oe=0,qe=H/2;qe<4.8;Oe++,qe+=H){for(let vt=-5.98+(B&&Oe%2?-le/2:0);vt<5.99;vt+=le){let Wt=Math.max(-5.98,vt),kt=Math.min(5.99,vt+le),xn=qe-H/2,kn=qe+H/2>1.6&&xn<4.29?[[Wt,Math.min(kt,-5.25)],[Math.max(Wt,-1.93),kt]]:[[Wt,kt]];for(let[Hr,na]of kn)if(na-Hr>.018){let Gl=B?[p.wall,p.lower,"#c17a56","#a95947"][Math.abs(Oe+Math.round(vt*10+60))%4]:xe?[p.wall,p.lower,"#bc956e"][(Oe+60+Math.round(vt))%3]:qe<1.48?p.lower:p.wall;T(b,(Hr+na)/2,qe,-4.47,na-Hr-.012,H-.012,xe?.27:.22,Gl)}}for(let vt=-4.5+(B&&Oe%2?-le/2:0);vt<5.7;vt+=le){let Wt=Math.max(-4.5,vt),kt=Math.min(5.7,vt+le);if(qe>1.48&&(Wt+kt)/2>1.7)continue;let xn=B?[p.wall,p.lower,"#ba704d"][(Oe+Math.round(vt*10+60))%3]:qe<1.48?p.lower:p.wall;T(b,-5.9,qe,(Wt+kt)/2,xe?.27:.22,H-.012,kt-Wt-.012,xn)}}for(let Oe of[.13,4.8])T(b,0,Oe,-4.29,12,xe?.2:.09,xe?.3:.14,p.edge);if(T(b,-5.72,.13,.6,.14,.09,10.2,p.edge),T(b,-5.86,4.8,-1.35,xe?.35:.2,xe?.23:.1,6.1,p.edge),k||xe||B){for(let Oe of[-5.77,-1.73,5.79])T(b,Oe,2.43,-4.25,xe?.22:.13,4.8,xe?.28:.14,p.edge);for(let Oe of[-4.36,1.62])T(b,-5.7,2.41,Oe,.16,4.7,xe?.22:.14,p.edge)}if(B){for(let Oe of[-5.78,-1.73,5.78])for(let qe=.35;qe<4.65;qe+=.52)dt(b,Oe,qe,-4.16,.065,"#a1a69c");T(b,0,.76,-4.47,11.96,1.52,.16,"#67433e");for(let[Oe,qe]of[[-5.62,.72],[2.03,7.91]])T(b,Oe,3.12,-4.47,qe,3.2,.16,"#67433e");T(b,-3.6,4.53,-4.47,3.32,.46,.16,"#67433e"),T(b,-5.9,.76,.59,.16,1.52,10.17,"#67433e"),T(b,-5.9,3.1,-1.4,.16,3.2,6.2,"#67433e");for(let Oe of[4.44,4.65])T(b,0,Oe,-4.29,11.84,.055,.18,Oe>4.5?p.edge:p.accent);for(let Oe of[-5.77,-1.73,5.79]){T(b,Oe,2.44,-4.15,.059,4.75,.047,p.accent);for(let qe of[.24,1.65,3.01,4.6])T(b,Oe,qe,-4.137,.118,.081,.09,p.edge)}}if(U){for(let Oe of[.25,1.48,4.54,4.7])T(b,0,Oe,-4.28,11.85,.07,.08,"#fff4df"),T(b,-5.71,Math.min(Oe,1.48),.6,.08,.07,10.06,"#fff4df");for(let Oe=-5.23;Oe<5.6;Oe+=1.32){for(let qe of[-.5,.5])T(b,Oe+qe,.86,-4.23,.032,.97,.026,"#fff3db");for(let qe of[.37,1.34])T(b,Oe,qe,-4.23,1.03,.03,.026,"#fff3db")}for(let Oe of[2.35,4.68]){for(let qe of[-.96,.96])T(b,Oe+qe,3.07,-4.26,.04,2.17,.05,"#fff5e3");for(let qe of[1.97,4.17])T(b,Oe,qe,-4.26,1.96,.04,.05,"#fff5e3")}}if(se){T(b,0,1.5,-4.26,11.85,.075,.12,p.wood),T(b,-5.7,1.5,.6,.12,.075,10.09,p.wood);for(let Oe=-5.7;Oe<5.9;Oe+=.36)T(b,Oe,.78,-4.27,.026,1.3,.03,"#bccdc2")}if(k)for(let Oe=0;Oe<7;Oe++)for(let qe=0;qe<4;qe++){let vt=-4.47+qe*2.98,Wt=-3.75+Oe*1.455;T(b,vt,-.038,Wt,2.96,.065,1.435,p.edge),T(b,vt,-.006,Wt,2.81,.012,1.285,p.floor[(Oe+qe)%3]);for(let kt=0;kt<11;kt++)T(b,vt,.001,Wt-.55+kt*.11,2.76,.004,.018,"#a9a578")}else if(B){for(let Oe=0;Oe<21;Oe++){let qe=-4.47+(Oe+.5)*.483;for(let vt=0;vt<=5;vt++){let Wt=-5.94+vt*2.38-Oe%3*.793,kt=Math.max(-5.94,Wt),xn=Math.min(5.94,Wt+2.364);if(xn<=kt)continue;let _i=(kt+xn)/2;T(b,_i,-.032,qe,xn-kt,.054,.472,p.floor[(Oe*7+vt*5)%3]),T(b,_i,-.004,qe+.103,(xn-kt)*.62,.003,.017,p.wood)}}for(let Oe of[-5.98,5.98])T(b,Oe,-.03,.6,.138,.063,10.35,p.edge);for(let Oe of[-4.51,5.72])T(b,0,-.03,Oe,12.02,.063,.14,p.edge)}else if(se)for(let qe=0;qe<17;qe++)for(let vt=0;vt<20;vt++){let Wt=-5.662+vt*.596,kt=-4.47+.596/2+qe*.596,xn=qe===0||qe===16||vt===0||vt===19,_i=Math.min(.596,5.68-(kt-.596/2));T(b,Wt,-.032,kt-(.596-_i)/2,.596-.017,.05,_i-.017,xn?p.edge:p.floor[(qe*2+vt)%3]),xn&&T(b,Wt,-.004,kt,.2,.006,.2,"#eee9d5",Math.PI/4)}else for(let Oe=0;Oe<23;Oe++)for(let qe=0;qe<8;qe++){let vt=-5.96+qe*1.49,Wt=-4.46+Oe*.442;if(U){let kt=(Oe+qe)%2===0;for(let xn=0;xn<3;xn++)T(b,vt+.745+(kt?(xn-1)*.49:0),-.032,Wt+.223+(kt?0:(xn-1)*.145),kt?.48:1.47,.05,kt?.432:.139,p.floor[xn])}else{T(b,vt+.745,-.032,Wt+.223,1.474,.05,.432,p.floor[(Oe+qe)%3]);for(let kt of[-.12,.12])T(b,vt+.745,-.005,Wt+.223+kt,1.2,.004,.009,p.wood)}}for(let Oe of[-1.65,1.65])T(y,Oe,0,.1,xe?.2:.12,2.9,.28,p.wood);for(let Oe of[-1.4,1.4])T(y,0,Oe,.1,3.5,xe?.18:.12,.28,p.wood);if(T(y,0,-1.48,.24,3.7,.14,.68,p.wood),k)T(y,0,0,.014,3.19,2.67,.03,"#eee9cb"),Ai(y,0,0,.11,3.15,2.62,p.wood);else if(U){for(let Oe of[-.52,.52])T(y,Oe,-.22,.15,.055,2.25,.08,"#fff5df");for(let Oe=-14;Oe<=14;Oe++){let qe=Oe/14,vt=.62+.72*Math.sqrt(Math.max(0,1-qe*qe));T(y,qe*1.53,vt,.17,.117,.12,.12,"#fff6e2"),vt<1.28&&T(y,qe*1.53,(vt+1.36)/2,.06,.114,1.36-vt,.1,p.wall)}T(y,0,-.24,.15,3.16,.055,.08,"#fff5df")}else{for(let Oe=1;Oe<(B?5:3);Oe++)T(y,-1.65+Oe*3.3/(B?5:3),0,.14,B?.05:.07,2.7,.09,p.edge);for(let Oe of B?[-.68,0,.68]:[0])T(y,0,Oe,.14,3.24,.06,.09,p.edge)}if(se)for(let Oe of[-1,1]){T(y,Oe*1.85,0,.25,.38,2.88,.11,p.edge);for(let qe=0;qe<19;qe++)T(y,Oe*1.85,-1.29+qe*.143,.33,.34,.065,.1,p.accent)}if(xe){T(y,0,1.52,.05,3.96,.21,.45,p.edge);for(let Oe of[-1.74,1.74])for(let qe of[-1.32,1.32])dt(y,Oe,qe,.27,.09,"#343f37")}k||N(y,.34,U?"#fff6e6":se?"#f3f0dd":xe?"#d8c29f":B?"#d8cbb7":p.wall,se?p.wood:p.accent,p.wood);let Ge=k?"#e2ddbe":B?p.edge:U?p.wall:p.wood;Hs(E,Ge,p.edge,k?p.wood:p.edge,k?6:B?4:3,k?6:U?3:2);let rt=B?"#485464":U?"#688080":se?"#477f98":xe?"#3c594c":"#595455",gt=Ie("",0,0,-4.46,0,b),Tt=Ie("",-5.9,0,-1.27,Math.PI/2,b);he(gt,12.24,p.edge,rt,p.wood),he(Tt,6.14,p.edge,rt,p.wood),T(b,-5.85,1.59,3.72,.47,.1,4.04,p.wood),ee.updateMatrixWorld(!0);let wt=[b,y,gt,Tt],sn=0;for(let Oe of wt)sn+=De.get(Oe)?.length||0;if(sn>0){let Oe=new In(Ee,Pe,sn),qe=0,vt=new $n;for(let Wt of wt){let kt=De.get(Wt);if(!kt)continue;let xn=Wt.matrixWorld;for(let _i=0;_i<kt.length;_i++){let kn=kt[_i];de.set(kn.x,kn.y,kn.z),He.set(kn.w,kn.h,kn.d),$e.setFromEuler(vt.set(0,kn.ry,kn.rz)),Xe.compose(de,$e,He),Xe.premultiply(xn),Oe.setMatrixAt(qe,Xe),Oe.setColorAt(qe,at.set(kn.tint)),qe++}De.delete(Wt)}Oe.castShadow=!0,Oe.receiveShadow=!0,Oe.userData.station="",Oe.computeBoundingSphere(),b.add(Oe),Me.push(Oe)}b.userData.parts=[E],Gs()}function cs(c,p){let b=ge[c],y=Ie(c,0,0,0,0,b);(ln[c]||(ln[c]={}))[p]=y;let E=(U=1.15)=>{T(y,0,.76,0,U,.12,.8,u.oak),T(y,0,.694,0,U-.038,.045,.777,u.wood),(p==="telephone"||p==="instant")&&(T(y,0,.479,0,U-.265,.42,.61,u.wood),T(y,0,.49,.32,U-.338,.329,.05,u.cream),T(y,0,.533,.367,.168,.04,.046,u.brass));for(let se of[-1,1])for(let xe of[-1,1])T(y,se*(U/2-.12),.37,xe*.28,.12,.74,.12,u.edge)},k=(U,se,xe=1.45,H=.9)=>{T(y,0,U,se,xe+.16,H+.16,.16,u.dark),T(y,0,U,se+.09,xe,H,.035,u.tealDark);for(let le=0;le<8;le++)dt(y,-.52+le*.14,U-.25+le%3*.15,se+.115,.1,le%2?u.mustard:u.tealLight)},B=(U,se)=>{T(y,0,U,0,.8,se?.94:.19,se?.22:.57,u.teal),se||(T(y,0,U-.143,0,.74,.108,.52,u.tealDark),T(y,0,U+.097,.07,.41,.036,.37,u.cream),T(y,0,U+.12,.07,.17,.028,.16,u.tealDark));for(let H=0;H<10;H++){let le=H*Math.PI/5;dt(y,Math.cos(le)*.16,se?U-.07+Math.sin(le)*.16:U+.13,se?.14:.07+Math.sin(le)*.16,.065,u.brass)}let xe=se?.23:-.146;T(y,0,U+(se?.3:.23),xe,.72,.11,.125,u.rose);for(let H of[-.34,.34])T(y,H,U+(se?.25:.19),se?.25:xe,.184,.23,.225,u.rose),T(y,H,U+(se?.223:.105),se?.25:xe,.2,.042,.24,u.edge);for(let H=0;H<16;H++)dt(y,.44+H%2*.06,U-.04-H*.035,.1,.06,u.dark)};if(p==="chess"){E(1.55),T(y,0,.87,0,1.5,.12,1.3,u.edge);for(let U=0;U<8;U++)for(let se=0;se<8;se++)T(y,-.56+U*.16,.94,-.56+se*.16,.155,.025,.155,(U+se)%2?u.cream:u.tealDark);for(let U=0;U<8;U++)for(let se of[-1,1]){let xe=-.56+U*.16,H=se*.56,le=se<0?u.cream:u.rose;T(y,xe,.978,H,.122,.049,.122,le),T(y,xe,1.044,H,.07,.12,.07,le),dt(y,xe,1.1+U%3*.015,H,.08,le),T(y,xe,.982,se*.4,.093,.058,.093,le),dt(y,xe,1.046,se*.4,.072,le)}for(let U of[-1,1])T(y,U*.689,.933,0,.032,.018,1.27,u.brass),T(y,0,.627,U*.292,1.25,.183,.072,u.wood),T(y,0,.612,U*.358,.217,.051,.093,u.brass)}else if(p==="arcade"){T(y,0,.64,0,1.14,1.28,.95,u.teal),T(y,0,1.43,-.26,1.14,1.62,.44,u.teal),k(1.62,.005,.88,.66),T(y,0,2.25,-.06,1.2,.27,.8,u.rose),T(y,0,1.22,.31,1.2,.13,.62,u.dark),T(y,-.3,1.38,.37,.055,.22,.055,u.edge),dt(y,-.3,1.5,.37,.13,u.rose);for(let U=0;U<3;U++)dt(y,.13+U*.17,1.31,.39,.1,U%2?u.mustard:u.tealLight);for(let U=0;U<6;U++)dt(y,-.4+U*.16,2.25,.35,.08,u.cream)}else if(p==="console"){k(.1,.03),T(y,0,-.63,.16,1.62,.1,.45,u.oak),T(y,0,-.51,.19,.7,.15,.28,u.cream);for(let U of[-.22,.22])dt(y,U,-.42,.3,.1,u.rose)}else if(p==="camera"||p==="instant"){let U=p==="camera"?1.65:1.08;if(p==="instant")E();else{T(y,0,.95,0,.07,1.18,.07,u.edge);for(let[se,xe]of[[-.5,.32],[.5,.32],[0,-.5]])un(y,[0,1.25,0],[se,.07,xe],.065,u.edge)}T(y,0,U,0,.88,.57,.37,p==="instant"?u.cream:u.teal);for(let se of[-1,1])T(y,0,U+se*.222,0,.88,.078,.38,u.oak);T(y,-.06,U,.225,.412,.412,.131,u.dark),T(y,-.06,U,.305,.352,.352,.056,u.brass),T(y,-.06,U,.356,.286,.286,.079,u.navy),T(y,-.06,U,.395,.183,.183,.035,u.tealDark),T(y,-.108,U+.053,.409,.057,.057,.007,u.paper),T(y,.286,U+.103,.203,.133,.098,.048,u.cream),p==="camera"&&(T(y,0,1.319,0,.387,.106,.295,u.brass),T(y,0,1.225,0,.192,.083,.161,u.navy)),T(y,-.21,U+.33,-.02,.28,.11,.2,u.dark),dt(y,.28,U+.3,0,.12,u.rose),p==="instant"&&(T(y,0,U-.36,.23,.6,.025,.45,u.paper),T(y,0,U-.34,.23,.45,.012,.29,u.tealLight))}else if(p==="gallery"){T(y,0,.48,0,1.75,.065,.1,u.edge);for(let U=-1;U<=1;U++)T(y,U*.57,.07-U%2*.1,.04,.49,.67,.07,u.cream),T(y,U*.57,.12-U%2*.1,.085,.37,.43,.02,U===0?u.tealLight:u.rose),dt(y,U*.57,.44,.08,.09,u.brass)}else if(p==="telephone")E(),B(1.02,!1);else if(p==="wallPhone")B(0,!0),T(y,0,0,-.15,1.08,1.44,.1,u.oak);else if(p==="monitor")E(.9),T(y,0,1.08,0,.14,.35,.15,u.navy),T(y,0,1.48,0,1.13,.73,.12,u.navy),T(y,0,1.48,.071,.97,.57,.025,u.teal),T(y,-.18,1.56,.09,.47,.04,.025,u.paper),T(y,-.25,1.44,.09,.33,.04,.025,u.tealLight),T(y,0,.955,.32,.63,.04,.2,u.cream);else if(p==="pedestal")E(.8),T(y,0,.99,0,.52,.34,.44,u.teal),T(y,0,1.18,0,.58,.045,.5,u.paper),dt(y,0,1.28,0,.16,u.brass);else if(p==="globe"){T(y,0,.78,0,.86,.08,.86,u.oak),T(y,0,.72,0,.76,.05,.76,u.wood),T(y,0,.23,0,.66,.055,.66,u.wood);for(let Tt of[-.3,.3])for(let wt of[-.3,.3])T(y,Tt,.38,wt,.09,.76,.09,u.edge);T(y,-.09,.29,.08,.36,.065,.075,u.paper),T(y,-.09,.295,.08,.045,.072,.082,u.brass),T(y,.17,.28,-.08,.13,.045,.13,u.brass),T(y,.17,.305,-.08,.08,.016,.08,u.tealDark),T(y,0,.85,0,.44,.06,.44,u.edge),T(y,0,.905,0,.3,.05,.3,u.wood),T(y,0,.97,0,.1,.09,.1,u.brass);let U=Ie(c,0,1.42,0,0,y);U.rotation.z=ct.degToRad(-23.5);for(let Tt=-7;Tt<=7;Tt++){let wt=Tt/7*(Math.PI*.52);dt(U,Math.cos(wt)*.44,Math.sin(wt)*.44,0,.055,u.brass)}T(U,0,.41,0,.05,.12,.05,u.brass),T(U,0,-.41,0,.05,.12,.05,u.brass),dt(U,0,.48,0,.078,u.brass),dt(U,0,-.475,0,.066,u.brass);let se=Ie(c,0,0,0,0,U);se.userData.variant="globe";let xe=.078,H=(Tt,wt)=>Tt>.14&&Tt<.78&&wt>.2&&wt<2.25||Tt>-.48&&Tt<.24&&wt>-.22&&wt<.75||Tt>.18&&Tt<.76&&wt>-2.35&&wt<-1.05||Tt>-.58&&Tt<.14&&wt>-1.38&&wt<-.58||Tt>-.52&&Tt<-.18&&wt>1.85&&wt<2.65,le=[[.55,2.08],[.69,2.03],[.39,1.99],[.84,.28],[.89,.01],[.71,-.06],[.71,-1.29],[.6,-2.06],[.34,1.27],[-.41,-.81],[-.59,2.64],[.52,.54]],Ge=[];for(let Tt=-4;Tt<=4;Tt++)for(let wt=-4;wt<=4;wt++)for(let sn=-4;sn<=4;sn++){let Oe=Tt*Tt+wt*wt+sn*sn;if(Oe>18.2||Oe<10.2)continue;let qe=Math.sqrt(Oe)||1,vt=Tt/qe,Wt=wt/qe,kt=sn/qe,xn=Math.asin(Wt),_i=Math.atan2(kt,vt),kn,Hr,na=!1;if(Math.abs(wt)>=4||Math.abs(wt)===3&&(Tt+sn&1)===0)kn="#edf4f6",Hr="#6a8198";else if(H(xn,_i)){let Gl=(Tt+wt+sn&3)===0;kn=Gl?"#cfa96c":(Tt^sn)&1?"#6aa063":"#87b575",Hr=Gl?"#49493f":"#274142",na=le.some(([gg,vg])=>Math.abs(xn-gg)<.19&&Math.abs(_i-vg)<.24)}else kn=Tt+wt+sn&1?"#3b7ea4":"#2f6a8d",Hr=Tt+wt+sn&1?"#193550":"#142a40";dt(se,Tt*xe,wt*xe,sn*xe,xe*1.03,kn),Ge.push({nx:vt,ny:Wt,nz:kt,dayTint:kn,nightTint:Hr,isCity:na})}Gs();let rt=se.children.find(Tt=>Tt.isInstancedMesh)||null,gt=new Sn;gt.userData.station=c,se.add(gt),F.set(c,{spinner:se,earthMesh:rt,voxelMeta:Ge,overlay:gt,overlayDisposables:[],beacons:[],traveler:null,arcCurve:null,spinSpeed:.38,hoverLift:0}),Nl(c),rf(c,J.get(c)||null);return}Gs()}let Nn=null,Xa=0,qa=0,Gh=new Pn;function G0(){ee.updateMatrixWorld(!0);let c=new $n,p=[{g:ot,recolor:!0,station:""},{g:yt,recolor:!0,station:"entrance",measureEntrance:!0},{g:hi,recolor:!1,station:"entrance",measureEntrance:!0},{g:Nr,recolor:!1,station:"entrance",measureEntrance:!0},{g:Kt,recolor:!1,station:""},{g:nt,recolor:!1,station:""},{g:it,recolor:!1,station:""},{g:ft,recolor:!1,station:""},{g:Lt,recolor:!1,station:""}],b=[{g:qt,recolor:!1,station:""},{g:Ct,recolor:!1,station:""},{g:ke,recolor:!1,station:""},{g:Pt,recolor:!1,station:""},{g:Je,recolor:!1,station:""},{g:At,recolor:!1,station:""}],y=[...p,...b];if(Xa=p.reduce((k,B)=>k+(De.get(B.g)?.length||0),0),qa=y.reduce((k,B)=>k+(De.get(B.g)?.length||0),0),qa>0){let k=new Array(qa),B=[],U=new Pn(new P(-.5,-.5,-.5),new P(.5,.5,.5)),se=new Pn;Nn=new In(Ee,Pe,qa);let xe=0;for(let H of y){let le=De.get(H.g);if(!le)continue;let Ge=H.g.matrixWorld;for(let rt=0;rt<le.length;rt++){let gt=le[rt];de.set(gt.x,gt.y,gt.z),He.set(gt.w,gt.h,gt.d),$e.setFromEuler(c.set(0,gt.ry,gt.rz)),Xe.compose(de,$e,He),Xe.premultiply(Ge),Nn.setMatrixAt(xe,Xe),Nn.setColorAt(xe,at.set(gt.tint)),k[xe]=H.station,H.recolor&&B.push({index:xe,base:gt.tint}),H.measureEntrance&&(se.copy(U).applyMatrix4(Xe),Gh.union(se)),xe++}De.delete(H.g)}Nn.castShadow=!0,Nn.receiveShadow=!0,Nn.userData={station:"",instanceStations:k,recolorIndices:B},Nn.computeBoundingSphere(),ee.add(Nn),Me.push(Nn)}let E=pn.reduce((k,B)=>k+(De.get(B)?.length||0),0);if(E>0){let k=new In(Ee,Ke,E),B=0;for(let U of pn){let se=De.get(U);if(!se)continue;let xe=U.matrixWorld;for(let H=0;H<se.length;H++){let le=se[H];de.set(le.x,le.y,le.z),He.set(le.w,le.h,le.d),$e.setFromEuler(c.set(0,le.ry,le.rz)),Xe.compose(de,$e,He),Xe.premultiply(xe),k.setMatrixAt(B,Xe),k.setColorAt(B,at.set(le.tint)),B++}De.delete(U)}k.castShadow=!1,k.receiveShadow=!1,k.userData.station="",k.computeBoundingSphere(),ee.add(k),Me.push(k)}}G0();for(let[c,p,b]of[["game",.6,3.5],["image",2.9,4.65],["together",-2.2,4.5]])ge[c]=Ie(c,p,0,b),ut[c]={},cs(c,Object.keys(z[c])[0]);function Gs(){for(let[c,p]of De){let b=c.userData.material||Pe,y=new In(Ee,b,p.length);p.forEach((k,B)=>{de.set(k.x,k.y,k.z),He.set(k.w,k.h,k.d),$e.setFromEuler(new $n(0,k.ry,k.rz)),Xe.compose(de,$e,He),y.setMatrixAt(B,Xe),y.setColorAt(B,at.set(k.tint))});let E=b===Ke;y.castShadow=!E,y.receiveShadow=!E,y.userData.station=c.userData.station,y.userData.baseColors=p.map(k=>k.tint),y.userData.variant=c.userData.variant||"",c.add(y),Me.push(y)}De.clear(),S.dataset.voxelCount=String(xt)}Gs(),ne();let ml=new el,ti=new As;ti.castShadow=!0,ti.shadow.mapSize.set(2048,2048),Object.assign(ti.shadow.camera,{left:-15,right:15,top:15,bottom:-15,near:.5,far:52}),ti.shadow.normalBias=.023,ti.shadow.bias=-12e-5,ti.shadow.radius=3.5;let gl=new As;gl.position.set(5,6,10);let vl=new As;vl.position.set(-8,3,3),ee.add(ml,ti,gl,vl);let Vh=new is("#ffad5f",1,6,1.6);Vh.position.set(-1.98,1.78,-.97),Zt.add(Vh);let Wh=new is("#ffb663",1,5,1.6);Wh.position.set(-1.13,2.07,-.11),Rt.add(Wh);let jh=new is("#ffb459",1,6,1.6);jh.position.set(.15,2,.12),ge.readingLamp.add(jh);let Xh=new is("#ffb05b",1,6.75,1.7);Xh.position.set(1.13,2.65,-.37),Nr.add(Xh);let _l=document.createElement("canvas");_l.width=_l.height=64;let qh=_l.getContext("2d"),Yh=qh.createLinearGradient(0,0,0,64);Yh.addColorStop(0,"rgba(0,0,0,.34)"),Yh.addColorStop(1,"rgba(0,0,0,0)"),qh.fillStyle=Yh,qh.fillRect(0,0,64,64);let kp=new bi(_l),xl=document.createElement("canvas");xl.width=xl.height=64;let Zh=xl.getContext("2d"),Jh=Zh.createLinearGradient(0,0,64,0);Jh.addColorStop(0,"rgba(0,0,0,.34)"),Jh.addColorStop(1,"rgba(0,0,0,0)"),Zh.fillStyle=Jh,Zh.fillRect(0,0,64,64);let Hp=new bi(xl),Kh=new oi(1,1),$h=new Tn({map:kp,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1,fog:!1}),Qh=new Tn({map:Hp,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1,fog:!1}),Ya=new Gt(Kh,$h);Ya.rotation.x=-Math.PI/2,Ya.position.set(0,.012,-3.86),Ya.scale.set(11.86,1.05,1),Ya.renderOrder=1;let Za=new Gt(Kh,Qh);Za.rotation.x=-Math.PI/2,Za.position.set(-5.29,.012,.62),Za.scale.set(1.05,10.02,1),Za.renderOrder=1,ee.add(Ya,Za);let hs=k0(ee,Te);S.dataset.environment="courtyard";let qn=new il(new Pn,"#dfb55d");qn.material.depthTest=!0,qn.material.transparent=!0,qn.material.opacity=.32,qn.visible=!1,qn.renderOrder=8,ee.add(qn);let en=document.createElement("div");en.className="home-room-hover-title",en.hidden=!0,en.setAttribute("role","tooltip"),S.appendChild(en);let hr=!1,Ci="",eu="",Vs=0,yl=()=>{Vs&&(clearTimeout(Vs),Vs=0)},ur=()=>{yl(),hr=!1,Ci="",eu="",en.hidden=!0,en.classList.remove("is-interactive")},Gp=()=>{Vs||!Ci||(Vs=setTimeout(()=>{Vs=0,!hr&&bn!==Ci&&ur()},180))},Vp=()=>{Ci&&(hr=!0,yl())},Wp=()=>{Ci&&!hr&&(hr=!0,yl())},jp=()=>{hr=!1,bn!==Ci&&Gp()},Xp=c=>{c.stopPropagation()},qp=c=>{if(!c.target?.closest?.("[data-globe-tip-action]")||!Ci)return;c.preventDefault(),c.stopPropagation();let b=Ci;ur(),w.onSelect?.(b)};en.addEventListener("pointerenter",Vp),en.addEventListener("pointermove",Wp),en.addEventListener("pointerleave",jp),en.addEventListener("pointerdown",Xp),en.addEventListener("click",qp),qn.material.fog=!1;let Zi=new nl(12,48,"#547d71","#8ba698");Zi.material.fog=!1,Zi.position.set(0,.04,.6),Zi.scale.z=.85,Zi.visible=!1,Zi.material.transparent=!0,Zi.material.opacity=.3,ee.add(Zi);let Mn=!1,ni=!1,ki=0,ii="overview",bn="",Vt=!0,dr=!0,Ja=!0,Fr=null,Ka=0,Ml=!1,bl=0,Ri=!1,$a=-1,jt=null,tu=0,pr=!1,Or=0,us=0,Ws=0,fr=!1,Br=0,Mt=!1,Yn="lounge",zr=[],js=[],ri=null,mi="classic",Jt=null,Ji={},mr={},gi={},Ki={},gr={},Xs={},Pi="",vr=!1,Qa=[],Sl=!!w.reducedMotion,zn=Sl||!!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,nu=window.matchMedia?.("(prefers-reduced-motion: reduce)"),eo=new Ia,iu=new Ia,El=new Ne,Tl={x:0,y:0},$t=null,_r=null,to={},no={photo:null,work:null},ru=0,Fn=N0(ee,()=>({bounds:a,obstacles:[{id:"door-sweep",x:4.8,z:1.365,halfX:1.18,halfZ:1.285,angle:0},...Object.keys(C).filter(c=>c!=="rug"&&ge[c]?.visible&&gi[c]==="floor").map(c=>{let p=hu(c);return{id:c,x:p.center.x,z:p.center.z,halfX:p.half.x,halfZ:p.half.z,angle:ge[c].rotation.y}})],desk:ge.desk.visible?{approach:ge.desk.localToWorld(new P(-.4,0,2.28)),seat:ge.desk.localToWorld(new P(-.4,.795,1.27)),angle:ge.desk.rotation.y+Math.PI-.18}:null}),c=>w.onResidentChange?.(c)),su=0,Yp=new Hn(new P(0,1,0),0);for(let c of Object.keys(C)){let p=ge[c];p.updateWorldMatrix(!0,!0);let b=p.matrixWorld.clone().invert(),y=new Pn;p.traverse(E=>{E.isInstancedMesh&&(E.computeBoundingBox(),y.union(E.boundingBox.clone().applyMatrix4(b.clone().multiply(E.matrixWorld))))}),gr[c]=y,Xs[c]={legacy:y.clone()},mr[c]=z[c]?Object.keys(z[c])[0]:"default",gi[c]=c==="calendar"?"left-wall":c==="art"?"back-wall":"floor",Ki[c]={x:p.position.x,y:p.position.y,z:p.position.z,rotation:p.rotation.y*180/Math.PI,style:"oak",model:mr[c],surface:gi[c]},Ji[c]="oak"}function V0(c,p){if(c==="rug")return;if(p!=="floor"){je.delete(c);return}let b=gr[c];if(b.isEmpty()){je.delete(c);return}let y=b.getCenter(de),E=b.getSize(He);je.set(c,{cx:y.x,cz:y.z,sx:E.x*1.33+.46,sz:E.z*1.33+.46})}function qs(){let c=0;for(let[p,b]of je){if(c>=64)break;let y=ge[p];!y?.visible||gi[p]!=="floor"||(de.set(b.cx,.053,b.cz),He.set(b.sx,b.sz,1),me.compose(de,L,He),j.multiplyMatrices(y.matrixWorld,me),ht.setMatrixAt(c++,j))}ht.count=c,ht.visible=c>0,c>0&&(ht.instanceMatrix.needsUpdate=!0)}let W0=new Set(W.map(c=>c.group)),wl=new Set,xr=null,yr=null,io=!1,ro=!0;function ds(){ro=!0}function Ys(){if(io){for(let c of wl)c.visible=!0;wl.clear(),xr&&(xr.visible=!1),yr&&(yr.visible=!1),io=!1}}function Zp(c,p,b){b&&(b.removeFromParent(),b.dispose());let y=0;for(let xe of c)y+=xe.count;if(!y)return null;let E=new In(Ee,p,y),k=new Array(y),B=new lt,U=new Ze,se=0;for(let xe of c){let H=xe.matrixWorld,le=xe.userData.station||"";for(let Ge=0;Ge<xe.count;Ge++)xe.getMatrixAt(Ge,B),B.premultiply(H),E.setMatrixAt(se,B),xe.instanceColor?xe.getColorAt(Ge,U):U.set("#ffffff"),E.setColorAt(se,U),k[se]=le,se++;xe.visible=!1,wl.add(xe)}return E.castShadow=!0,E.receiveShadow=!0,E.userData={station:"",instanceStations:k},E.computeBoundingSphere(),ee.add(E),E}function au(){if(Mt){Ys(),ro=!1;return}if(!ro&&io)return;Ys(),ee.updateMatrixWorld(!0);let c=[],p=[],b=y=>{if(!(!y.visible||W0.has(y))){if(y.isInstancedMesh&&y.count>0){y.material===Pe?c.push(y):y.material===Fe&&p.push(y);return}for(let E of y.children)b(E)}};for(let y of Object.keys(C))F.has(y)||!ge[y]||b(ge[y]);jn&&b(jn),xr=Zp(c,Pe,xr),yr=Zp(p,Fe,yr),io=!!(xr||yr),ro=!1}let Jp=[];function Ii(c,p,b,y,E=1){let k=new Tn({color:y,transparent:E<1,opacity:E,depthWrite:E===1,fog:!1});Jp.push(k);let B=new Gt(Ee,k);return B.position.set(...p),B.scale.set(...b),c.add(B),B}let Kp=Ie("",-.32,.94,.02,0,ge.stool),$p=Array.from({length:7},(c,p)=>Ii(Kp,[0,p*.1,0],[.08,.07,.07],"#f9eee0",.35)),so=Ie("",0,1.8,0,0,ge.garden);Ii(so,[0,0,0],[.07,.2,.07],"#6b533c");let j0=[-1,1].map(c=>{let p=Ie("",c*.04,0,0,0,so);return Ii(p,[c*.11,.045,0],[.22,.21,.045],"#e3b15e"),Ii(p,[c*.08,-.09,0],[.15,.11,.045],"#e6d5a3"),Ii(p,[c*.16,.08,.025],[.06,.07,.025],"#825f4e"),p}),kr=Ie("",.86,-1.23,.41,0,ft);Ii(kr,[0,0,0],[.3,.25,.23],"#8c9e9a"),Ii(kr,[.14,.13,0],[.19,.2,.2],"#cabca0"),Ii(kr,[.24,.11,0],[.12,.065,.1],"#cb9a4c"),Ii(kr,[.19,.17,.105],[.035,.035,.02],"#344a47"),Ii(kr,[-.18,-.01,0],[.18,.08,.14],"#607d78");for(let c of[-.07,.07])Ii(kr,[c,-.15,.01],[.045,.1,.05],"#b08b52");let Qp=Ie("",0,1.4,0,0,ge.garden),X0=Array.from({length:8},(c,p)=>Ii(Qp,[Math.sin(p*2.4)*.6,p%3*.24,Math.cos(p*2.4)*.6],[.06,.06,.06],"#e6f4ae")),Al={steam:Kp,butterfly:so,bird:kr,fireflies:Qp};Object.values(Al).forEach(c=>{c.visible=!1});let q0={steam:"杯口升起一缕热气，慢慢散在小屋里。",butterfly:"一只小蝴蝶绕着绿植，轻轻停了一会儿。",bird:"窗沿落下一只小鸟，歪着脑袋看了看。",fireflies:"叶片间亮起几粒萤火，像藏起来的小星星。"},si=w.light||"day",Mr=w.weather||"unknown",Zs=!0,Js=!0,Cl=0,Ks=0,Rl=0,Cn="",ou="",ao=40+Math.random()*35;function lu(){return!ni||Mt||Ri}function Y0(){return{condition:Mr,light:si,motion:Zs&&!zn,events:Js,paused:lu(),weatherPaused:!ni||Mt||!Zs||zn,event:Cn||null,eventElapsed:Ks,nextIn:ao,elapsed:Cl,precipitation:hs.getState().particles>0,courtyard:hs.getState(),fog:{near:ee.fog?.near,far:ee.fog?.far}}}function oo(){Object.values(Al).forEach(c=>{c.visible=!1}),Cn="",Ks=0,Rl=0,ao=90+Math.random()*150,Vt=!0,w.onMoment?.(null)}function ef(c=!1){if(Mn||lu()||Cn||c&&!Js)return!1;let p=!["rain","snow","storm","mist"].includes(Mr),b=["steam"];si==="night"&&p&&b.push("fireflies"),si!=="night"&&p&&b.push("bird"),si!=="night"&&["clear","cloudy"].includes(Mr)&&b.push("butterfly");let y=b.filter(E=>E!==ou);return Cn=(y.length?y:b)[Math.floor(Math.random()*(y.length||b.length))],ou=Cn,Ks=0,Rl=12,Al[Cn].visible=!0,Pl(0),Vt=!0,Yt(),w.onMoment?.({id:Cn,caption:q0[Cn]}),!0}function Pl(c){Cn==="steam"&&$p.forEach((p,b)=>{let y=(b/$p.length+c*.2)%1;p.position.set(Math.sin(y*7+b)*.08,y*.72,Math.cos(y*6)*.025),p.material.opacity=Math.sin(y*Math.PI)*.46}),Cn==="butterfly"&&(so.position.set(Math.sin(c*.7)*.52,1.85+Math.sin(c*.9)*.18,Math.cos(c*.7)*.42),so.rotation.y=-c*.7,j0.forEach((p,b)=>{p.rotation.y=(b?1:-1)*(.4+Math.sin(c*9)*.55)})),Cn==="bird"&&(kr.rotation.y=Math.sin(c*.6)*.25),Cn==="fireflies"&&X0.forEach((p,b)=>{p.position.set(Math.sin(b*2.4+c*.3)*.65,b%3*.24+Math.sin(c*.6+b)*.1,Math.cos(b*2.4+c*.3)*.6)})}function Il(c,p=!1){let b=lu();for(let[E,k]of Object.entries(Al)){let B=E===Cn&&!b;k.visible!==B&&(k.visible=B,Vt=!0)}if(!ni||Mt)return;let y=Math.min(c,zn?.5:.1);Cn&&!b?(Rl-=y,Rl<=0&&oo()):!b&&Js&&!$t&&!jt&&(ao-=y,ao<=0&&ef(!0)),!(!Zs||zn)&&(Cl+=y,Cn&&!b&&(Ks+=y),p&&(hs.tick(Cl)&&(Vt=!0),Cn&&!b&&(Pl(Ks),Vt=!0)))}function Z0(c={}){let p=["clear","cloudy","rain","snow","storm","mist"].includes(c.condition)?c.condition:"unknown",b=Zs!==(c.motion!==!1),y=Js!==(c.events!==!1);Zs=c.motion!==!1,Js=c.events!==!1,p!==Mr&&(Mr=p,Cn&&oo(),go(si,!0)),y&&!Js&&Cn&&oo(),b&&(Zs||Pl(0),Vt=!0,Yt()),w.onAtmosphereChange?.()}function J0(){oo(),ou="",Cl=0,Ks=0,ao=40+Math.random()*35,Mr="unknown",go(si,!0)}let ps=c=>Math.round(c*100)/100;function vi(){return{version:1,houseStyle:Jt?.target||mi,items:{...structuredClone(ae),...Object.fromEntries(Object.keys(C).map(c=>[c,{x:ps(ge[c].position.x),y:ps(ge[c].position.y),z:ps(ge[c].position.z),rotation:ps(ct.radToDeg(ge[c].rotation.y)),style:Ji[c],model:mr[c],surface:gi[c],...Q.has(c)?{stored:!0}:{}}]))}}}function Ll(c){return ge[c].updateWorldMatrix(!0,!0),gr[c].clone().applyMatrix4(ge[c].matrixWorld)}function K0(){return Pi||(Q.has(Yn)?"已收纳。位置与外观仍保留，功能可以从清单打开。":gi[Yn]!=="floor"?"沿墙拖动；方向键左右移动、上下调高低。挂件会避开窗户和家具。":Yn==="rug"?"地毯可铺在家具下。拖动摆放，空白处旋转视角。":"拖动摆放，重叠时保留上一个位置。方向键微调，R 旋转，Ctrl / ⌘ Z 撤销。")}function fs(){S.dataset.placementBlocked=String(vr),w.onEditorChange?.({editing:Mt,houseStyle:mi,id:Yn,label:C[Yn],item:vi().items[Yn],canUndo:zr.length>0,canRedo:js.length>0,hint:K0(),blocked:vr})}function $s(c){JSON.stringify(c)!==JSON.stringify(vi())&&(zr.push(c),zr.length>60&&zr.shift(),js=[]),fs()}function Dl(c){if(typeof c!="string")return"classic";let p=M[c]||c;return Object.hasOwn(f,p)?p:"classic"}function lo(c){let p=Dl(c);if(S.dataset.houseStyle=p,p===mi){go(si,!0);return}p!=="classic"&&!It[p]&&ei(p),mi=p,Nn&&(Nn.count=p==="classic"?qa:Xa),ja.visible=p==="classic";for(let[E,k]of Object.entries(It))k.visible=E===p,k.userData.parts.forEach(B=>{B.visible=k.visible});let b=v[p],y=b?{[u.tealDark]:b.edge,[u.edge]:b.edge,[u.wood]:b.wood,[u.oak]:b.wood,"#c6cab9":b.floor[1]}:{};if(Nn?.userData?.recolorIndices?.length){for(let E of Nn.userData.recolorIndices)Nn.setColorAt(E.index,at.set(y[E.base]||E.base));Nn.instanceColor&&(Nn.instanceColor.needsUpdate=!0)}if(ee.updateMatrixWorld(!0),bn="",Vt=!0,_e.shadowMap.needsUpdate=!0,pr&&ii==="overview"&&!Mt&&!Ri&&!jt&&$i===null){let E=uo();ve.position.fromArray(E.position),pe.target.fromArray(E.target),ve.fov=E.fov,ve.updateProjectionMatrix()}go(si,!0)}function cu(c,p){let b=Dl(c);if(b===mi&&!Jt){p?.();return}if(b!=="classic"&&!It[b]&&ei(b),zn||!ni){Jt=null,Sr(1),lo(b),p?.(),Yt();return}let y=Jt?Y:1;Jt={target:b,phase:"degrade",elapsed:0,degradeDuration:Math.max(.18,.44*y),growDuration:.62,startProgress:y,onCommitted:p},Yt()}function $0(c){if(!Jt)return;Jt.elapsed+=Math.min(c,.06);let p=b=>b<.5?2*b*b:1-Math.pow(-2*b+2,2)/2;if(Jt.phase==="degrade"){let b=Math.min(1,Jt.elapsed/Jt.degradeDuration),y=ct.lerp(Jt.startProgress,0,p(b));Sr(y),b>=1&&(lo(Jt.target),Jt.onCommitted?.(),Jt.onCommitted=null,Jt.phase="grow",Jt.elapsed=0,Sr(0))}else{let b=Math.min(1,Jt.elapsed/Jt.growDuration),y=1-Math.pow(1-b,3);Sr(y),b>=1&&(Jt=null,Sr(1),_e.shadowMap.needsUpdate=!0)}Vt=!0}function Q0(c){if(!Mt)return;let p=vi(),b=Dl(c);b===mi&&!Jt||cu(b,()=>$s(p))}function tf(c,p){if(Ji[c]===p)return;Ys();let b=!z[c]&&h.includes(p),y=d[p];!z[c]&&(p==="cream"||p==="ink")&&!ut[c][p]&&(hn(c,p),Gs()),b&&!ut[c][p]&&(fi(c,p),Gs()),Ji[c]=p;let E=p==="cream"?{[u.oak]:"#e6ddc6",[u.wood]:"#c8b696",[u.edge]:"#ab987d",[u.teal]:"#d5cdb5",[u.tealDark]:"#879287",[u.tealLight]:"#e8dcc5",[u.rose]:"#cfa796"}:p==="ink"?{[u.oak]:"#78654f",[u.wood]:"#675541",[u.edge]:"#3f464b",[u.teal]:"#3f546c",[u.tealDark]:"#293b50",[u.tealLight]:"#74899b",[u.rose]:"#bc794f"}:y?{[u.oak]:y.wood,[u.wood]:y.wood,[u.edge]:y.edge,[u.teal]:y.accent,[u.tealDark]:y.dark,[u.tealLight]:y.light,[u.rose]:y.rose,"#d8b68b":y.wood,"#c9a779":y.light,"#dc9b79":y.rose}:{};p==="oak"&&V.has(c)&&(E[u.teal]=V.get(c).accent);let k=["#6e9990","#82a89a","#a9c3ac","#c89669","#d4a87a","#bd895d","#e5d8b8","#dbcaab","#6b9890","#498985","#c97149"];ge[c].traverse(B=>{!B.isInstancedMesh||B.userData.variant||(B.userData.baseColors.forEach((U,se)=>{let xe=p!=="oak"&&k.includes(U)?y?.fabric||(p==="cream"?"#e1d7c4":"#546c85"):U;B.setColorAt(se,at.set(E[U]||xe))}),B.instanceColor.needsUpdate=!0)});for(let[B,U]of Object.entries(ut[c])){U.visible=B===p;for(let se of U.userData.doorPanels||[])se.visible=U.visible}for(let B of Nt[c]||[])B.visible=!b;ds()}function eg(c){let p=`${mr[c]}:${Ji[c]}`;if(!Xs[c][p]){let b=W.map(B=>B.group.rotation.y);for(let B of W)B.group.rotation.y=0;let y=ge[c];y.updateWorldMatrix(!0,!0);let E=y.matrixWorld.clone().invert(),k=new Pn;y.traverse(B=>{if(B.isInstancedMesh){for(let U=B;U!==y;U=U.parent)if(!U.visible&&!wl.has(U))return;B.boundingBox||B.computeBoundingBox(),k.union(B.boundingBox.clone().applyMatrix4(E.clone().multiply(B.matrixWorld)))}}),Xs[c][p]=k,W.forEach((B,U)=>{B.group.rotation.y=b[U]})}gr[c]=Xs[c][p].clone()}function tg(c){return z[c]?.[mr[c]]?.surfaces||["floor"]}function br(c,p={}){Ys();let b=ge[c],y=Ki[c],E=(le,Ge)=>typeof le=="number"&&Number.isFinite(le)?le:Ge,k=z[c]&&typeof p.model=="string"&&Object.hasOwn(z[c],p.model)?p.model:y.model;if(k!==mr[c]){(V.has(c)||["game","image","together"].includes(c))&&!ln[c]?.[k]&&cs(c,k);for(let[le,Ge]of Object.entries(ln[c]||{}))Ge.visible=le===k;mr[c]=k,Ji[c]=""}tf(c,typeof p.style=="string"&&Object.hasOwn(o,p.style)?p.style:"oak"),eg(c);let B=tg(c);gi[c]=B.includes(p.surface)?p.surface:B.includes(y.surface)?y.surface:B[0];let U=gi[c],se=U!=="floor";V0(c,U),b.rotation.y=se?U==="left-wall"?Math.PI/2:0:ct.degToRad((E(p.rotation,y.rotation)%360+360)%360);let xe=gr[c].clone().applyMatrix4(new lt().makeRotationY(b.rotation.y));b.position.x=ps(ct.clamp(E(p.x,y.x),a.minX-xe.min.x,a.maxX-xe.max.x)),b.position.z=ps(ct.clamp(E(p.z,y.z),a.minZ-xe.min.z,a.maxZ-xe.max.z)),U==="back-wall"&&(b.position.z=a.minZ-xe.min.z),U==="left-wall"&&(b.position.x=a.minX-xe.min.x);let H=U==="left-wall"&&b.position.z+xe.max.z>a.lowWallStart?a.lowWallTop:a.wallTop;b.position.y=se?ps(ct.clamp(E(p.y,y.y||2.8),.22-xe.min.y,H-xe.max.y)):0,b.updateWorldMatrix(!0,!0),qs(),be(),ds(),Vt=!0,_e.shadowMap.needsUpdate=!0}function hu(c){let p=ge[c],b=gr[c],y=b.getCenter(new P),E=b.getSize(new P).multiplyScalar(.5),k=p.localToWorld(y),B=p.rotation.y;return{center:k,half:E,axes:[new P(Math.cos(B),0,-Math.sin(B)),new P(Math.sin(B),0,Math.cos(B))]}}function ng(c,p){let b=p.center.clone().sub(c.center);return Math.abs(b.y)>=c.half.y+p.half.y-.025?!1:[...c.axes,...p.axes].every(y=>{let E=k=>k.half.x*Math.abs(k.axes[0].dot(y))+k.half.z*Math.abs(k.axes[1].dot(y));return Math.abs(b.dot(y))<E(c)+E(p)-.025})}function co(c,p=Object.keys(C)){let b=Ll(c),y=gi[c];if(b.min.x<a.minX-.015||b.max.x>a.maxX+.015||b.min.z<a.minZ-.015||b.max.z>a.maxZ+.015||b.min.y<-.1||b.max.y>a.wallTop+.015)return"超出房间边界";if(y==="left-wall"&&b.max.z>a.lowWallStart&&b.max.y>a.lowWallTop+.015)return"此处是矮墙，挂件需要降低或移向里侧";if(y==="back-wall"&&b.max.x>-5.55&&b.min.x<-1.55&&b.max.y>1.38&&b.min.y<4.55)return"这里是窗户，请移到窗边的实墙";if(c!=="rug"&&b.max.x>3.62&&b.max.z>.08&&b.min.z<2.65&&b.min.y<3.48)return"请给房门留出开合空间";if(c==="rug")return"";let E=hu(c),k=p.find(B=>B!==c&&B!=="rug"&&ge[B]?.visible&&ng(E,hu(B)));return k?`与${C[k]}重叠`:""}function Ul(c,p,b){if(br(c,p),!co(c,b))return!0;let y=ge[c].position.clone(),E=gi[c],k=[],B=E!=="floor";for(let U=-48;U<=48;U++)for(let se=B?-19:-40;se<=(B?19:40);se++)k.push([U,se]);k.sort((U,se)=>U[0]**2+U[1]**2-se[0]**2-se[1]**2);for(let[U,se]of k){let xe=E==="left-wall"?y.x:y.x+U*.25,H=E==="back-wall"?y.z:y.z+(B?-U:se)*.25;if(br(c,{...p,x:xe,z:H,y:B?y.y+se*.25:0}),!co(c,b))return!0}return!1}function uu(c,p,b=!1){let y=vi().items[c];if(Q.has(c))return br(c,p),!0;br(c,p);let E=co(c);return vr=!1,Pi="",E&&!(b&&Ul(c,p))?(br(c,y),vr=!0,Pi=`${E}，已保留原位。可先移动家具再切换外观。`,!1):(E&&(Pi="已放到附近的空位，可继续拖动微调。"),ge[c].visible=!0,ie.delete(c),!0)}function Qs(c){let p=c?.version===1&&c.items&&typeof c.items=="object"?c.items:Ki;for(let y of Object.keys(ae))delete ae[y];for(let[y,E]of Object.entries(p))/^ext-[0-9a-f]{24}$/.test(y)&&!C[y]&&E&&typeof E=="object"&&(ae[y]=structuredClone(E));lo(c?.version===1?c.houseStyle:"classic"),Pi="",vr=!1,Qa=[];let b=[];for(let y of Object.keys(C)){ge[y].visible=!0,ie.delete(y),Q.delete(y);let E=p[y]&&typeof p[y]=="object"?p[y]:Ki[y];if(br(y,E),E.stored===!0){Q.add(y),ge[y].visible=!1;continue}if(co(y,b)&&(Qa.push(y),!Ul(y,E,b)&&!Ul(y,Ki[y],b))){if(V.has(y)){br(y,E),ge[y].visible=!1,ie.add(y);continue}if(p!==Ki){Qs(null),Pi="原布局没有足够空位，已恢复默认布置；浏览器中的原记录仍保留。",fs();return}}b.push(y)}Qa.length&&(Pi=`已为${Qa.map(y=>C[y]).join("、")}避让重叠或门窗；保存后记住新位置。`),ee.updateMatrixWorld(!0),qs(),be(),ds(),fs(),Yt()}function du(c){if(c){for(let p of c.overlayDisposables||[])try{p.dispose?.()}catch{}c.overlayDisposables=[],c.beacons=[],c.traveler=null,c.arcCurve=null,c.overlay&&c.overlay.clear()}}function nf(c,p,b=.355){let y=ct.degToRad(ct.clamp(Number(c)||0,-90,90)),E=ct.degToRad(ct.clamp(Number(p)||0,-180,180));return new P(b*Math.cos(y)*Math.cos(E),b*Math.sin(y),b*Math.cos(y)*Math.sin(E))}function ig(){let c=new Date,p=Date.UTC(c.getUTCFullYear(),0,0),b=Math.floor((c.getTime()-p)/864e5),y=ct.degToRad(-23.44*Math.cos(2*Math.PI*(b+10)/365)),E=c.getUTCHours()+c.getUTCMinutes()/60,k=ct.degToRad((12-E)*15);return new P(Math.cos(y)*Math.cos(k),Math.sin(y),Math.cos(y)*Math.sin(k)).normalize()}function Nl(c){let p=F.get(c);if(!p?.earthMesh||!p.voxelMeta?.length)return;let b=ig(),y=si==="night"?1:si==="dusk"?.72:.42,E=new Ze,k=new Ze,B=new Ze("#efb468"),U=new Ze("#f6d67a"),se=p.voxelMeta;for(let xe=0;xe<se.length;xe++){let H=se[xe],le=H.nx*b.x+H.ny*b.y+H.nz*b.z;if(le>.14)E.set(H.dayTint);else if(le>=-.14){let Ge=(le+.14)/.28;E.set(H.nightTint).lerp(k.set(H.dayTint),Ge).lerp(B,(1-Math.abs(Ge*2-1))*.34)}else H.isCity?E.set(H.nightTint).lerp(U,.55+y*.42):E.set(H.nightTint);p.earthMesh.setColorAt(xe,E)}p.earthMesh.instanceColor&&(p.earthMesh.instanceColor.needsUpdate=!0),Vt=!0}function rf(c,p){let b=F.get(c);if(!b?.overlay)return;du(b);let y=b.overlay,E=gt=>(b.overlayDisposables.push(gt),gt),k=gt=>gt&&Number.isFinite(Number(gt.lat))&&Number.isFinite(Number(gt.lon)),B=E(new Vn(.038,.062,.038)),U=E(new Vn(.056,.056,.056)),se=new P(0,1,0),xe=(gt,Tt,wt,sn,Oe=.355)=>{let qe=nf(gt,Tt,1).normalize(),vt=new Sn;vt.userData={station:c,baseRadius:Oe,dir:qe};let Wt=new Gt(B,E(new Tn({color:wt,toneMapped:!1,fog:!1})));Wt.position.y=.028,Wt.userData.station=c;let kt=new Gt(U,E(new Tn({color:sn,toneMapped:!1,fog:!1})));return kt.position.y=.074,kt.userData.station=c,vt.add(Wt,kt),vt.position.copy(qe).multiplyScalar(Oe),vt.quaternion.setFromUnitVectors(se,qe),y.add(vt),b.beacons.push(vt),vt.position.clone()},H=p?.primary;if(!k(H)){xe(35,118,"#d97a58","#f4ca64",.345),Vt=!0;return}let le=xe(Number(H.lat),Number(H.lon),"#e06d53","#f4ca64"),Ge=Array.isArray(p?.waypoints)?p.waypoints.slice(0,6).filter(k):[];if(Ge.length){let gt=E(new Vn(.028,.028,.028)),Tt=E(new Tn({color:"#fff6df",toneMapped:!1,fog:!1}));for(let wt of Ge){let sn=new Gt(gt,Tt);sn.position.copy(nf(Number(wt.lat),Number(wt.lon),.362)),sn.userData.station=c,y.add(sn)}}let rt=p?.companion_peer;if(p?.arc?.same_city||rt?.co_present){let gt=le.clone().normalize(),Tt=new P().crossVectors(gt,Math.abs(gt.y)<.9?se:new P(1,0,0)).normalize(),wt=new P().crossVectors(gt,Tt).normalize(),sn=Array.from({length:25},(qe,vt)=>{let Wt=vt/24*Math.PI*2;return le.clone().addScaledVector(gt,.042).addScaledVector(Tt,Math.cos(Wt)*.085).addScaledVector(wt,Math.sin(Wt)*.085)}),Oe=new bs(E(new zt().setFromPoints(sn)),E(new Dr({color:"#f6d67a",transparent:!0,opacity:.9,toneMapped:!1,fog:!1})));Oe.userData.station=c,y.add(Oe)}else if(k(rt)){let gt=xe(Number(rt.lat),Number(rt.lon),"#4f9d95","#a7e6dc"),Tt=le.distanceTo(gt);if(Tt>.03){let wt=le.clone().add(gt).multiplyScalar(.5);wt.lengthSq()<1e-4&&wt.set(0,1,0),wt.normalize().multiplyScalar(.355*(1.34+Math.min(.32,Tt*.35)));let sn=new Es(le.clone().multiplyScalar(1.06),wt,gt.clone().multiplyScalar(1.06)),Oe=new bs(E(new zt().setFromPoints(sn.getPoints(22))),E(new Dr({color:"#f4ca64",transparent:!0,opacity:.82,toneMapped:!1,fog:!1})));Oe.userData.station=c;let qe=new Gt(E(new Vn(.036,.036,.036)),E(new Tn({color:"#fff6df",toneMapped:!1,fog:!1})));qe.position.copy(sn.getPoint(0)),qe.userData.station=c,y.add(Oe,qe),b.arcCurve=sn,b.traveler=qe}}Vt=!0}function rg(c,p){Mn||!c||!p&&!J.get(c)||(J.set(c,p?structuredClone(p):null),F.has(c)&&(rf(c,p||null),Nl(c),Yt()))}function sf(c){Ys(),ae[c]=vi().items[c],je.delete(c),du(F.get(c)),ge[c].traverse(p=>{if(!p.isInstancedMesh)return;let b=Me.indexOf(p);b>=0&&Me.splice(b,1),xt-=p.count,p.dispose()}),ge[c].removeFromParent();for(let p of[ge,C,A,z,ut,ln,Ji,mr,gi,Ki,gr,Xs])delete p[c];V.delete(c),F.delete(c),ie.delete(c),Q.delete(c),qs(),ds()}function af(c){if(Mn||!Array.isArray(c))return;if(Mt){ue=structuredClone(c);return}let p=c.filter(y=>/^ext-[0-9a-f]{24}$/.test(y?.id)),b=new Set(p.map(y=>y.id));for(let y of V.keys())b.has(y)||sf(y);for(let y of p){let E=y.id,k=["pedestal","camera","telephone","chess","gallery","monitor","globe"].includes(y.model)?y.model:"pedestal",B={...y,model:k,accent:/^#[0-9a-f]{6}$/i.test(y.accent)?y.accent:u.teal},U=V.get(E);if(U&&U.model!==k&&sf(E),V.set(E,B),C[E]=String(B.label||"拓展家具"),A[E]={...A[E]||{},label:C[E],...B.richTooltip?{richTooltip:B.richTooltip}:{}},ge[E]){if(U.accent!==B.accent){let le=Ji[E];Ji[E]="",tf(E,le)}continue}let se=k==="gallery"?i:["floor"];z[E]={[k]:{label:C[E],surfaces:se}},ge[E]=Ie(E),ut[E]={},Xs[E]={},mr[E]=k,Ji[E]="",gi[E]=se[0];let xe=k==="globe"?{x:2.1,z:1.2}:{x:0,z:.5};Ki[E]={x:xe.x,y:k==="gallery"?3.4:0,z:k==="gallery"?-4.2:xe.z,rotation:0,style:"oak",model:k,surface:se[0]},cs(E,k);let H=ae[E]||Ki[E];H.stored===!0?(br(E,H),ge[E].visible=!1,Q.add(E)):Ul(E,H,Object.keys(C).filter(le=>le!==E))||(br(E,H),ge[E].visible=!1,ie.add(E)),delete ae[E]}C[Yn]||(Yn="lounge"),A[ii]||(ii="overview"),bn="",_r=null,qs(),be(),ds(),_e.shadowMap.needsUpdate=!0,Vt=!0,S.dataset.voxelCount=String(xt),fs(),Yt()}function ho(c){let p=to[c];p&&(p.removeFromParent(),p.geometry.dispose(),p.material.map?.dispose(),p.material.dispose(),delete to[c])}function of(c,p,b){ho(c),p.colorSpace=An;let y=c==="photo",E=new Gt(new oi(y?.47:.78,y?.69:.62),new Tn({map:p,side:ci,fog:!1}));E.userData={station:y?"art":"desk",roomObject:structuredClone(b.ref),title:b.title},y?(E.position.set(0,0,.16),ge.art.add(E)):(E.rotation.x=-Math.PI/2,E.rotation.z=-.12,E.position.set(.96,1.45,.27),ge.desk.add(E)),to[c]=E,Vt=!0,Yt()}function Fl(c){let p=c?.ref;return p?[p.kind,p.id,p.revision,p.scope].join("\0"):""}function sg(c){if(!(Mn||!c)){if(Object.hasOwn(c,"work")&&Fl(c.work)!==Fl(no.work)&&(no.work=c.work,ho("work"),c.work)){let p=document.createElement("canvas");p.width=520,p.height=410;let b=p.getContext("2d");b.fillStyle="#fff4d8",b.fillRect(0,0,520,410),b.fillStyle="#3e514a",b.font="bold 30px sans-serif",b.fillText(String(c.work.title||"原稿").slice(0,14),32,62),b.font="24px sans-serif";let y=[...String(c.work.summary||"")];for(let E=0;E<5;E++)b.fillText(y.slice(E*17,E*17+17).join(""),32,125+E*46);of("work",new bi(p),c.work)}if(Object.hasOwn(c,"photo")&&(Fl(c.photo)!==Fl(no.photo)||c.photo?.image!==no.photo?.image)){let p=++su;no.photo=c.photo,ho("photo");let b=c.photo;if(b&&/^data:image\/(jpeg|png);base64,/.test(b.image||"")){let y=new Image;y.onload=()=>{if(Mn||p!==su)return;let E=document.createElement("canvas");E.width=470,E.height=690;let k=E.getContext("2d"),B=Math.min(450/y.width,670/y.height);k.fillStyle="#fff4d8",k.fillRect(0,0,470,690),k.drawImage(y,(470-y.width*B)/2,(690-y.height*B)/2,y.width*B,y.height*B),of("photo",new bi(E),b)},y.src=b.image}}Vt=!0,Yt()}}function ag(c){if(!Mt)return;let p=vi(),b={...p.items[Yn],...c};c.model&&c.model!==p.items[Yn].model&&(delete b.surface,b.y=2.8),uu(Yn,b,!!(c.model||c.surface||c.style)),$s(p),Yt()}function og(c){if(!Mt||!C[Yn])return;let p=vi(),b=Yn;vr=!1,Pi="",c?(Q.add(b),ie.delete(b),ge[b].visible=!1):(Q.delete(b),uu(b,p.items[b],!0)||(p.items[b].stored&&Q.add(b),ge[b].visible=!1,Pi="房间暂时没有合适空位，仍保留在收纳中。可先移动或收纳其他家具。")),bn="",qs(),be(),ds(),_e.shadowMap.needsUpdate=!0,Vt=!0,$s(p),Yt()}function pu(c){!Mt||!C[c]||(Yn=c,bn="",Pi="",vr=!1,fs(),Yt())}function lg(c){if(vo(),!c&&Jt){let p=Jt;Jt=null,Sr(1),lo(p.target),p.onCommitted?.()}if(Mt=!!c,Zi.visible=Mt,zr=[],js=[],Mt?Ys():ds(),ii="overview",bn="",ur(),po("overview"),fs(),!Mt&&ue){let p=ue;ue=null,af(p)}Il(0),w.onAtmosphereChange?.(),Yt()}function cg(c=!1){if(!Mt)return;let p=c?js:zr,b=c?zr:js;p.length&&(b.push(vi()),Qs(p.pop()))}function uo(){let c=Math.max(1,1.23/ve.aspect),p=["coastal","washitsu","cabin"].includes(mi),b=p?17.34:15.6,y=ct.radToDeg(2*Math.atan(Math.tan(ct.degToRad(b))*c));return{position:[11.6,14.7,20.43],target:[0,.72,p?1.86:.63],fov:y,framed:!0}}let $i=null,fu=.7;function hg(){return Jt?Y<1:Y<fu}function Sr(c){if(Mn)return;let p=ct.clamp(Number(c)||0,0,1),b=Jt?p:Math.min(1,p/fu);if(b>=1)G.constant=1e6,oe&&(_e.shadowMap.needsUpdate=!0,oe=!1);else{let E=Jt?p:b;G.constant=E<.78?ct.lerp(.06,5.05,E/.78):ct.lerp(5.05,18.5,(E-.78)/(1-.78))}Y=p,gf(),Vt=!0}function mu(c){if(Mn)return;let p=ct.clamp(Number(c)||0,0,1);Ri&&ea(),$i=p<1?p:null,ii="overview",bn="",jt=null,gu(),pr=!0;let b=Ol(uo()),y=Y<1?.66:.38;ve.position.copy(b.t).lerp(b.p,y+(1-y)*p),pe.target.copy(b.t),ve.fov=b.fov,ve.updateProjectionMatrix(),Yt()}function lf(c){if(c==="overview")return Mt?{position:[7.8,17,12.8],target:[0,0,0],fov:40}:uo();let p=ge[c];if(!p||!p.visible)return uo();let b=gr[c]?.getCenter(new P)||new P(0,1.6,0),y=p.localToWorld(b),E=new P(c==="bed"?-2.55:2.7,3.4,7.2).applyAxisAngle(new P(0,1,0),p.rotation.y);return{position:fo(y.clone().add(E)).toArray(),target:y.toArray(),fov:40,focusId:c}}function cf(){return!Mt&&ro&&au(),[...io?[xr,yr].filter(Boolean):[],...Me,zi,...Object.values(to),...Mt?[]:Fn.meshes].filter(p=>{for(let b=p;b;b=b.parent)if(!b.visible)return!1;return!0})}function hf(c){if(!c)return"";let p=c.object?.userData;return p?.instanceStations&&Number.isInteger(c.instanceId)?p.instanceStations[c.instanceId]||"":p?.station||""}function Ol(c){let p=new P(...c.position),b=new P(...c.target);if(!c.framed&&ve.aspect<1.25&&p.sub(b).multiplyScalar(1+(1.25-ve.aspect)*.64).add(b),c.focusId){ee.updateMatrixWorld(!0);let y=cf(),E=p.clone().sub(b),k=[[0,0],[-.5,0],[.5,0],[-.9,1],[.9,1],[0,4]],B=Ll(c.focusId).getSize(new P).multiplyScalar(.37),U=[b,b.clone().add(new P(B.x,0,0)),b.clone().add(new P(-B.x,0,0)),b.clone().add(new P(0,0,B.z)),b.clone().add(new P(0,0,-B.z)),b.clone().add(new P(0,B.y,0))],se=-1;for(let[xe,H]of k){let le=fo(E.clone().applyAxisAngle(new P(0,1,0),xe).add(b));le.y+=H;let Ge=0;for(let rt of U){iu.set(le,rt.clone().sub(le).normalize()),iu.far=le.distanceTo(rt)+.1;let gt=iu.intersectObjects(y,!1)[0];(!gt||hf(gt)===c.focusId)&&Ge++}if(Ge>se&&(se=Ge,p.copy(le)),Ge===U.length)break}}return{p,t:b,fov:c.fov||38}}function gu(){pr||(pe.enableDamping=!1,pe.update(),pe.enableDamping=!0),ve.up.set(0,1,0)}function uf(c,p=1.45){let b=Ol(c);if(gu(),pr=!0,bn="",zn||ve.position.distanceToSquared(b.p)<1e-5)ve.position.copy(b.p),pe.target.copy(b.t),ve.fov=b.fov,ve.updateProjectionMatrix(),jt=null;else{let y=ve.position.clone(),E=pe.target.clone(),k=y.clone().lerp(b.p,.5),B=y.distanceTo(b.p);k.y+=Math.min(4,B*.26),k.x+=Math.min(2.8,B*.18),jt={curve:new Ss([y,k,b.p]),start:E,end:b.t,fov:ve.fov,endFov:b.fov,duration:p,time:0}}Yt()}function ea(){Ri=!1,Vt=!0,w.onTourChange?.(!1),w.onShotChange?.("自由观察"),w.onAtmosphereChange?.()}function po(c,p={}){$i=null,ea(),bn="",ii=A[c]?c:"overview",w.onFocusChange?.(ii);let b=typeof p?.duration=="number"&&Number.isFinite(p.duration)&&p.duration>=0?p.duration:1.45;uf(lf(ii),b)}function df(c){if(c==="resident"&&!Mt){Fn.greet(ve.position),w.onResidentSelect?.();return}if(c==="entrance"){bf();return}if(Mt){pu(c);return}A[c]&&(po(c),w.onSelect?.(c==="art"?"album":c))}function fo(c){c.x=Math.max(-5.25,c.x),c.z=Math.max(-3.85,c.z),c.y=Math.max(1.35,c.y);for(let p of Object.keys(C).filter(b=>b!=="rug"&&ge[b].visible)){let b=Ll(p).expandByScalar(.3);c.x>b.min.x&&c.x<b.max.x&&c.z>b.min.z&&c.z<b.max.z&&(c.y=Math.max(c.y,b.max.y+.3))}return c}function vu(){$a=($a+1)%x.length;let c=x[$a],p=ge[c.anchor],b=new P(...c.target);p&&p.localToWorld(b);let y=c.points.map(B=>{let U=new P(...B);return p&&p.localToWorld(U),fo(U)});gu(),pr=!0;let E=ve.position.clone(),k=E.clone().lerp(y[0],.5);k.y=Math.max(E.y,y[0].y)+1,jt={curve:new Ss([E,k,...y],!1,"centripetal"),start:pe.target.clone(),end:b,fov:ve.fov,fovs:[ve.fov,ve.fov,...c.fovs],endFov:c.fovs.at(-1),duration:c.seconds,time:0,bank:c.bank,cinematic:!0},w.onShotChange?.(c.label),Il(0),w.onAtmosphereChange?.()}function ug(){return Ri?(ea(),jt=null,!1):Mt?!1:zn?(w.onShotChange?.("已开启减少动态效果 · 可手动选择家具"),!1):(Ri=!0,bn="",ii="overview",$a=-1,w.onTourChange?.(!0),w.onFocusChange?.("overview"),vu(),!0)}function dg(c,p,b,y,E,k){let U=Math.max(1,E),se=Math.max(1,k),xe=Math.min(b,Math.max(120,U-20)),H=Math.min(y,Math.max(28,se-20)),le=c+14,Ge=p-H-12;return(le+xe>U-10||Ge<58&&le+xe>U-148)&&(le=c-xe-14),Ge<10&&(Ge=p+18),le<248&&Ge+H>se-54&&(Ge=Math.min(Ge,se-54-H-6)),{left:Math.round(ct.clamp(le,10,Math.max(10,U-xe-10))),top:Math.round(ct.clamp(Ge,10,Math.max(10,se-H-10)))}}function _u(){if(Ri||$t||jt){ur();return}let c=bn||(hr?Ci:""),p=c==="resident"?{label:Fn.getState().label+" · 查看角色"}:c==="entrance"?{label:fr?"关上房门":"打开房门"}:Mt&&C[c]?{label:C[c]}:A[c];if(!p){if(Ci&&!Mt){Gp();return}ur();return}yl();let b=!Mt&&!_r?.title&&p.richTooltip&&typeof p.richTooltip=="object"?p.richTooltip:null,y=!!(b&&b.connected&&b.actionLabel);y?(Ci=c,en.classList.add("is-interactive")):(Ci="",hr=!1,en.classList.remove("is-interactive")),en.hidden=!1,en.classList.toggle("is-rich-globe",!!b);let E=b?JSON.stringify([c,b.title,b.line1,b.line2,b.weatherText,b.actionLabel,b.connected]):`p:${c}:${!Mt&&_r?.title?_r.title:p.label}`;if(E!==eu)if(eu=E,b){let k=(U,se,xe)=>{let H=document.createElement(U);return se&&(H.className=se),xe&&(H.textContent=String(xe)),H};en.replaceChildren();let B=k("div","globe-tip-head");if(b.connected){let U=k("span","globe-tip-dot");U.setAttribute("aria-hidden","true"),B.appendChild(U)}if(B.appendChild(k("strong","",b.title||p.label||"")),en.appendChild(B),b.line1&&en.appendChild(k("div","globe-tip-line",b.line1)),y){let U=k("div","globe-tip-foot");b.weatherText&&U.appendChild(k("span","globe-tip-weather",b.weatherText));let se=k("button","globe-tip-action",`${b.actionLabel} ↗`);se.type="button",se.setAttribute("data-globe-tip-action","1"),U.appendChild(se),en.appendChild(U)}else b.line2&&en.appendChild(k("div","globe-tip-meta",b.line2))}else en.textContent=!Mt&&_r?.title?_r.title:p.label;if(!hr){let k=en.offsetWidth||(b?236:138),B=en.offsetHeight||(b?74:34),U=dg(Tl.x,Tl.y,k,B,Or,us);en.style.left=`${U.left}px`,en.style.top=`${U.top}px`}}function ms(){Mn||Ue||!Or||ki||document.hidden||!ni&&!dr||(clearTimeout(bl),ki=requestAnimationFrame(pf))}function Yt(){Vt=!0,ms()}let Bl=null;async function pg(){if(!Mn)return Bl||(Ue=!0,ki&&(cancelAnimationFrame(ki),ki=0),Bl=(async()=>{try{if(Mn||(await new Promise(E=>setTimeout(E,0)),Mn))return;au(),qs(),be(),mo(),Or>0&&us>0&&Ja&&(_e.setSize(Or,us,!1),Ja=!1);let c=G.constant,p=ee.fog?.near,b=ee.fog?.far;G.constant=1e6,ee.updateMatrixWorld(!0),ve.updateMatrixWorld(!0);let y=ve.position.distanceTo(pe.target);if(ee.fog&&(ee.fog.near=Math.max(.1,y+yu),ee.fog.far=ee.fog.near+Mu),Be?.compileAsync)await Be.compileAsync(ee);else if(typeof _e.compileAsync=="function"){let E=_e.shadowMap.needsUpdate;_e.shadowMap.needsUpdate=!1,_e.render(new Lr,ve),_e.shadowMap.needsUpdate=E,await _e.compileAsync(ee,ve)}if(Mn)return;_e.shadowMap.needsUpdate=!0,oe=!1;try{hs.captureWater(_e,ve,1,!1),Be?.prebake?Be.prebake(ee,y,Mt,mi):_e.render(ee,ve),Z=!0}catch(E){console.warn("小屋预热失败",E)}if(Mn)return;_e.shadowMap.needsUpdate=!1,G.constant=c,ee.fog&&Number.isFinite(p)&&Number.isFinite(b)&&(ee.fog.near=p,ee.fog.far=b),Vt=!0}finally{Ue=!1}Mn||(xu(),ni&&ms())})(),Bl)}function xu(){if(Ml=!pr&&pe.enabled&&pe.update(),!Ml&&!Vt)return;if(Fr){if(ze.clientWaitSync(Fr,0,0)===ze.TIMEOUT_EXPIRED){Vt=!0;return}ze.deleteSync(Fr),Fr=null}Ja&&(_e.setSize(Or,us,!1),Ja=!1),au(),Vt=!1;let c=Mt?Yn:bn,p=ge[c];qn.visible=!!p?.visible&&!Ri&&!jt&&(Mt||!$t),qn.material.opacity=Mt?.85:.32,qn.material.color.set(vr&&Mt?"#ca6859":"#dfb55d"),p&&(gr[c]?qn.box.copy(Ll(c)):c==="entrance"&&!Gh.isEmpty()?qn.box.copy(Gh):qn.box.setFromObject(p),qn.box.expandByScalar(.035)),pr&&ve.lookAt(pe.target);let b=ve.position.distanceTo(pe.target);ee.fog&&(ee.fog.near=Math.max(.1,b+yu),ee.fog.far=ee.fog.near+Mu);let y=hg();Z?y&&_e.shadowMap.needsUpdate?(oe=!0,_e.shadowMap.needsUpdate=!1):!y&&oe&&(oe=!1,_e.shadowMap.needsUpdate=!0):_e.shadowMap.needsUpdate=!0;let E=_e.shadowMap.needsUpdate;try{hs.captureWater(_e,ve,ti.shadow.intensity,y),Be?Be.render(ee,b,Mt,mi):_e.render(ee,ve),E&&(Z=!0)}catch(k){console.warn("小屋绘制失败",k),dr=!1,zl(!1),w.onError?.("小屋绘制失败，请重试加载");return}Fr=ze.fenceSync(ze.SYNC_GPU_COMMANDS_COMPLETE,0),dr=ni&&$i!==null,_u()}function pf(c){if(Mn||document.hidden||!ni){ki=0,!Mn&&!document.hidden&&dr&&(xu(),Vt&&ms());return}let p=jt||Jt||$t||Ml||$i!==null||Math.abs(Br-Number(fr))>.001||Math.abs(Ws-+(ii==="wardrobe"))>.001,b=c>=Ka-.5;if(!p&&!Vt&&!b){ki=requestAnimationFrame(pf);return}if(b){let B=41.666666666666664;Ka=(c-Ka>=B?c:Ka)+B}let y=Math.max(0,(c-tu)/1e3);if(tu=c,jt){Vt=!0,jt.time+=y;let B=Math.min(1,jt.time/jt.duration),U=jt.cinematic?B:ct.clamp(B*B*B*(B*(B*6-15)+10),0,1);if(ve.position.copy(jt.curve.getPointAt(U)),jt.cinematic&&fo(ve.position),pe.target.lerpVectors(jt.start,jt.end,jt.cinematic?Math.min(1,B*2.6)**.7:U),jt.fovs){let se=B*(jt.fovs.length-1),xe=Math.min(jt.fovs.length-2,Math.floor(se));ve.fov=ct.lerp(jt.fovs[xe],jt.fovs[xe+1],se-xe)}else ve.fov=ct.lerp(jt.fov,jt.endFov,U);ve.up.set(Math.sin(Math.PI*B)*(jt.bank||0),1,0).normalize(),ve.updateProjectionMatrix(),B>=1&&(jt=null,Ri&&vu())}let E=Ws;Ws=zn?ii==="wardrobe"?1:0:ct.damp(Ws,ii==="wardrobe"?1:0,5,y),Math.abs(E-Ws)>1e-4&&(Vt=!0,_e.shadowMap.needsUpdate=!0);for(let B of W)B.group.rotation.y=B.side*Ws*1.65;let k=Br;if(Br=zn?Number(fr):ct.damp(Br,Number(fr),4.5,y),ui.rotation.y=Br===0?0:-Br*Math.PI*.55,Math.abs(k-Br)>1e-4&&(Vt=!0,_e.shadowMap.needsUpdate=!0),$0(y),Il(y,b),ru+=y,Fn.tick(y,{paused:Mt,reduced:zn,viewer:ve.position})&&(Vt=!0,ru>=.16&&ti.shadow.intensity>.01&&(_e.shadowMap.needsUpdate=!0,ru=0)),!Mt&&F.size){if(re+=y,ce+=y,ce>=60){ce=0;for(let B of F.keys())Nl(B)}if(!zn){let B=!1;for(let[U,se]of F){if(!ge[U]?.visible||!se.spinner?.parent?.visible)continue;let xe=bn===U;if(se.spinSpeed=ct.damp(se.spinSpeed,xe?.105:.38,6,y),se.hoverLift=ct.damp(se.hoverLift,xe?.028:0,8,y),se.spinner.rotation.y=(se.spinner.rotation.y+y*se.spinSpeed)%(Math.PI*2),se.spinner.position.y=se.hoverLift,se.traveler&&se.arcCurve){let H=re*.22%1;se.traveler.position.copy(se.arcCurve.getPoint(H))}if(se.beacons.length){let H=Math.sin(re*2.6)*.009;for(let le of se.beacons)le.position.copy(le.userData.dir).multiplyScalar(le.userData.baseRadius+H)}B=!0}B&&(Vt=!0)}}xu(),ki=0,!(!ni||Mn)&&((zn||Mt)&&!p&&!Ml&&!Vt?bl=setTimeout(ms,250):ms())}function mo(){if(Mn||!ni&&!dr)return;let c=Math.max(1,S.clientWidth),p=Math.max(1,S.clientHeight);if(!(c===Or&&p===us)){if(Or=c,us=p,Ja=!0,ve.aspect=Or/us,ve.updateProjectionMatrix(),$i!==null){mu($i);return}if(!Ri){let b=Ol(lf(ii));ve.position.copy(b.p),pe.target.copy(b.t),ve.up.set(0,1,0),ve.fov=b.fov,ve.updateProjectionMatrix(),pr=!0,jt=null}Yt()}}function zl(c){let p=!!c&&!document.hidden;if(!Mn){if(p===ni){!ni&&dr&&ms();return}ni=p,ni?(mo(),tu=performance.now(),Ka=0,Yt()):(vo(),ur(),clearTimeout(bl),cancelAnimationFrame(ki),ki=0,dr&&ms()),Il(0),w.onAtmosphereChange?.()}}let yu=0,Mu=24,ff={clear:{hemi:1,sun:1,fog:1,tint:"#ffffff",mix:0,lamp:0},cloudy:{hemi:1.1,sun:.54,fog:.7,tint:"#c2d8f0",mix:.3,lamp:.1},rain:{hemi:.9,sun:.32,fog:.48,tint:"#92abc8",mix:.45,lamp:.4},storm:{hemi:.66,sun:.16,fog:.38,tint:"#6577a4",mix:.55,lamp:.6},snow:{hemi:1.06,sun:.61,fog:.6,tint:"#d3e6fa",mix:.47,lamp:.24},mist:{hemi:1.05,sun:.4,fog:.29,tint:"#c0d9db",mix:.55,lamp:.28}},mf=0,kl=0;function gf(){let c=Jt?1:Y,p=ct.smoothstep(c,fu,1),b=ct.smoothstep(c,.24,.91);ti.shadow.intensity=p,ti.intensity=mf*(.56+.44*p);let y=kl*(.42+.58*b),E=y*g[mi].lampBoost;Vh.intensity=8.6*E,Wh.intensity=6.4*E,jh.intensity=8*E,Xh.intensity=8.45*E,Fe.emissiveIntensity=.23+y*2.65;for(let k of X)k.material.opacity=y*.88,k.visible=kl>.12}function go(c,p=!1){let b=["night","dusk","dawn"].includes(c)?c:"day";if(!p&&b===si&&ee.background)return;b!==si&&Cn&&oo(),si=b;let y=b==="night",E=b==="dusk",k=b==="dawn",B=g[mi],U=ff[Mr]||ff.clear,se=new Ze(U.tint),xe=new Ze(B.sky[b]);xe.lerp(new Ze(y?"#1e2351":E?"#ea8475":k?"#f8beb1":"#99dbeb"),.46),xe.lerp(se,U.mix*(y?.08:E?.47:.9)),ee.background=xe,ee.fog=new Do(xe),yu=(B.fog[0]-24)*.55-4*(1-U.fog),Mu=(B.fog[1]-B.fog[0])*.63*U.fog+5,_e.toneMappingExposure=B.exposure*(y?.96:.91),ml.intensity=(y?1.32:E?1.67:k?1.82:2.04)*B.hemiScale*U.hemi,ml.color.set(B.hemiSky[b]).lerp(new Ze(y?"#7086e8":"#cadbff"),y?.83:.42),ml.groundColor.set(B.hemiGround[b]),mf=(y?1.22:E?5.3:k?4.6:5.25)*B.sunScale*U.sun,ti.position.set(...k?[14,10,-11]:E?[-12,8,-14]:y?[12,17,-9]:[-10,16,-14]),ti.color.set(B.sunColor[b]).lerp(se,U.mix),y&&ti.color.set("#889aff"),gl.intensity=(y?.93:E?1.19:1.54)*U.hemi,gl.color.set(B.fillTint).lerp(new Ze(y?"#c1b5f9":E?"#ff9762":"#ffe1c7"),.8),vl.intensity=(y?.46:.62)*U.hemi,vl.color.set(B.rimTint),kl=Math.max(U.lamp,y?1:E?.76:k?.42:.08),gf(),Ke.color.set(kl>.35?"#fff2bb":"#ffdb8b"),et.opacity=Be?.61:.47,$h.opacity=Qh.opacity=.92,pt.opacity=y?.08:.13,hs.setEnvironment(mi,Mr,si);for(let H of F.keys())Nl(H);S.dataset.weather=Mr,S.dataset.light=si,_e.shadowMap.needsUpdate=!0,Yt()}function ta(c){let p=_e.domElement.getBoundingClientRect();El.set((c.clientX-p.left)/p.width*2-1,-(c.clientY-p.top)/p.height*2+1),eo.setFromCamera(El,ve),ee.updateMatrixWorld(!0);let b=eo.intersectObjects(cf(),!1)[0],y=b?.object?.userData;_r=!Mt&&y?.roomObject?{ref:y.roomObject,title:y.title}:null;let E=hf(b);return A[E]||E==="entrance"||!Mt&&E==="resident"||Mt&&C[E]?E:""}function vf(c,p){ta(c);let b=gi[p],y=ge[p],E=b==="back-wall"?new Hn(new P(0,0,1),-y.position.z):b==="left-wall"?new Hn(new P(1,0,0),-y.position.x):Yp;return eo.ray.intersectPlane(E,new P)}function fg(c){let p=_e.domElement.getBoundingClientRect();El.set((c.clientX-p.left)/p.width*2-1,-(c.clientY-p.top)/p.height*2+1),eo.setFromCamera(El,ve);let b=eo.ray.intersectPlane(Yp,new P);return b?{x:b.x,z:b.z}:null}function mg(c){$t!==c||c.moved||!Fn.canPickUp()||(c.residentHeld=Fn.pickUp(),c.residentHeld&&(pe.enabled=!1,_e.domElement.style.cursor="grabbing",_e.domElement.hasPointerCapture(c.id)||_e.domElement.setPointerCapture(c.id),Yt()))}function _f(c){if(c.button!==0)return;if(Mt){let y=ta(c),E=C[y]?vf(c,y):null;C[y]&&E&&(c.stopImmediatePropagation(),c.preventDefault(),jt=null,pu(y),pe.enabled=!1,ri={id:y,before:vi(),offset:ge[y].position.clone().sub(E),pointerId:c.pointerId},_e.domElement.setPointerCapture(c.pointerId))}let p=Mt?"":ta(c),b=$t={x:c.clientX,y:c.clientY,id:c.pointerId,moved:!1,residentPress:p==="resident"&&Fn.canPickUp(),residentHeld:!1,pickupTimer:null};b.residentPress&&(_e.domElement.style.cursor="grab",b.pickupTimer=setTimeout(()=>mg(b),440)),bn="",ur(),Yt()}function xf(c){if($t&&Math.hypot(c.clientX-$t.x,c.clientY-$t.y)>7&&($t.moved=!0,!$t.residentHeld&&$t.pickupTimer&&(clearTimeout($t.pickupTimer),$t.pickupTimer=null)),$t?.residentHeld&&c.pointerId===$t.id){let p=fg(c);p&&Fn.moveHeld(p),Yt();return}if(ri&&c.pointerId===ri.pointerId){let p=vf(c,ri.id);p&&$t?.moved&&(p.add(ri.offset),uu(ri.id,{...vi().items[ri.id],x:Math.round(p.x*4)/4,y:Math.round(p.y*4)/4,z:Math.round(p.z*4)/4}),fs(),Yt());return}if(!$t&&c.pointerType!=="touch"){let p=_e.domElement.getBoundingClientRect();Tl.x=c.clientX-p.left,Tl.y=c.clientY-p.top;let b=ta(c);bn!==b&&Yt(),bn=b,_e.domElement.style.cursor=bn?"pointer":"grab",_u()}}function yf(c){if(ri&&c.pointerId===ri.pointerId){let p=ri.before;ri=null,$t=null,pe.enabled=!0,_e.domElement.hasPointerCapture(c.pointerId)&&_e.domElement.releasePointerCapture(c.pointerId),$s(p),Yt();return}if($t?.residentPress&&$t.id===c.pointerId){let p=$t;if(p.pickupTimer&&clearTimeout(p.pickupTimer),$t=null,p.residentHeld){Fn.putDown(ve.position),setTimeout(()=>{pe.enabled=!Mt,Yt()},0),Yt();return}!p.moved&&ta(c)==="resident"&&df("resident");return}if($t&&$t.id===c.pointerId&&!$t.moved){let p=ta(c);!Mt&&_r?w.onObjectSelect?.(structuredClone(_r.ref)):p&&df(p)}$t=null}function vo(){if(ri){let{before:c,pointerId:p}=ri;ri=null,pe.enabled=!0,Qs(c),_e.domElement.hasPointerCapture(p)&&_e.domElement.releasePointerCapture(p)}$t=null}function Hl(c){if(!(ri&&c.type==="pointerleave")){if($t?.residentPress){let p=$t;p.pickupTimer&&clearTimeout(p.pickupTimer),$t=null,p.residentHeld&&(Fn.putDown(ve.position),setTimeout(()=>{pe.enabled=!Mt,Yt()},0))}vo(),bn="",Yt(),_u()}}function Mf(){ea(),jt=null,pr=!1,ve.up.set(0,1,0),bn="",ur(),Yt()}function bf(c,p=!0){let b=typeof c=="boolean"?c:!fr;return b===fr?fr:(fr=b,S.dataset.doorOpen=String(b),Vt=!0,zn&&(Br=Number(b),ui.rotation.y=b?-Math.PI*.55:0,_e.shadowMap.needsUpdate=!0,Yt()),p&&w.onDoorChange?.(b),b)}function bu(c){if(zn=Sl||c.matches,zn){if(ea(),jt=null,Jt){let p=Jt;Jt=null,Sr(1),lo(p.target),p.onCommitted?.()}po(ii),Pl(0)}Vt=!0,Yt(),w.onAtmosphereChange?.()}function Sf(c){c.preventDefault(),Fr=null,dr=!1,zl(!1),w.onError?.("显卡连接中断，请重试加载小屋")}let Li=_e.domElement;Li.addEventListener("pointerdown",_f,!0),Li.addEventListener("pointermove",xf),Li.addEventListener("pointerup",yf),Li.addEventListener("pointercancel",Hl),Li.addEventListener("pointerleave",Hl),Li.addEventListener("webglcontextlost",Sf),pe.addEventListener("start",Mf),nu?.addEventListener?.("change",bu);let Ef=new ResizeObserver(mo);Ef.observe(S);let Tf=Ol(uo());return ve.position.copy(Tf.p),pe.target.copy(Tf.t),Qs(w.layout),mo(),w.onTourChange?.(!1),w.onShotChange?.("自由观察"),S.dataset.doorOpen="false",{setTheme(c){let p=Dl(c);if(Mt){let b=vi();cu(p,()=>$s(b))}else cu(p)},focus:po,resize:mo,setActive:zl,setLight:go,toggleTour:ug,setEntranceProgress:mu,setConstructionProgress:Sr,warmup:pg,setStationLabels(c){for(let[p,b]of Object.entries(c||{}))if(C[p]){if(typeof b=="string")A[p]={...A[p],label:b,richTooltip:null};else if(b&&typeof b=="object"){let y=typeof b.label=="string"&&b.label?b.label:A[p]?.label||C[p];A[p]={...A[p],label:y,richTooltip:b.richTooltip||null}}}Vt=!0,Yt()},setGlobeTelemetry:rg,setReducedMotion(c){Sl!==!!c&&(Sl=!!c,bu({matches:!!nu?.matches}))},setAtmosphere:Z0,getAmbientState:Y0,resetAtmosphere:J0,encounter:ef,nextShot(){return Mt||zn?!1:(Ri=!0,ii="overview",bn="",w.onTourChange?.(!0),vu(),!0)},getLayout:vi,setEditing:lg,selectFurniture:pu,updateFurniture:ag,setFurnitureStored:og,updateHouseStyle:Q0,undoEdit:cg,toggleDoor:bf,setFurnitureCatalog:af,setRoomTraces:sg,setResident(c){Fn.setContext(c);for(let p of Fn.meshes)p.material.fog=!1;Fn.tick(0,{paused:Mt,reduced:zn}),Vt=!0,_e.shadowMap.needsUpdate=!0,Yt()},getResidentState(){return Fn.getState()},focusResident(){if(Mt||!Fn.getState().visible)return;let c=Fn.getState(),{x:p,z:b}=c.position,y=c.appearance?.height||1,E=c.phase==="seated"?c.facing-1.05:c.facing+.6,k=c.phase==="seated"?2.25:3,B=fo(new P(p+Math.sin(E)*k,2.2*y,b+Math.cos(E)*k));ea(),uf({position:B.toArray(),target:[p,1.35*y,b],fov:42}),Fn.greet(B)},getCatalog(){return{furniture:{...C},styles:{...o},surfaces:{...n},objectModels:structuredClone(z),houseStyles:Object.fromEntries(Object.entries(f).map(([c,p])=>[c,{...p}])),styleDetails:Object.fromEntries(Object.entries(l).map(([c,p])=>[c,{note:p.note,models:Object.fromEntries(Object.keys(C).map((b,y)=>[b,p.models[y]]))}]))}},setLayout(c){vo(),Jt=null,zr=[],js=[],$i===null&&Sr(1),ni||(dr=!0),Qs(c),$i!==null&&mu($i)},restoreDefaults(){if(!Mt)return;let c=vi();Qs({version:1,items:Ki}),$s(c)},reset(){vo(),po("overview")},getState(){return{editing:Mt,editId:Yn,houseStyle:mi,placementBlocked:vr,placementMessage:Pi,storedFurniture:[...Q,...ie],roomTraces:Object.fromEntries(Object.entries(to).map(([c,p])=>[c,structuredClone(p.userData.roomObject)])),layoutRepairs:[...Qa],placementIssues:Object.fromEntries(Object.keys(C).filter(c=>ge[c].visible).map(c=>[c,co(c)]).filter(([,c])=>c)),doorOpen:fr,doorAngle:ui.rotation.y,tourRunning:Ri,shotIndex:$a,moving:!!jt,constructionProgress:Y,camera:{position:ve.position.toArray(),target:pe.target.toArray(),fov:ve.fov,up:ve.up.toArray()}}},dispose(){if(!Mn){zl(!1),Mn=!0,Ef.disconnect(),nu?.removeEventListener?.("change",bu),cancelAnimationFrame(ki),clearTimeout(bl),Fr&&ze.deleteSync(Fr),su++,ho("photo"),ho("work"),Fn.dispose(),hs.dispose(),pe.removeEventListener("start",Mf),pe.dispose(),Li.removeEventListener("pointerdown",_f,!0),Li.removeEventListener("pointermove",xf),Li.removeEventListener("pointerup",yf),Li.removeEventListener("pointercancel",Hl),Li.removeEventListener("pointerleave",Hl),Li.removeEventListener("webglcontextlost",Sf),ur(),en.removeEventListener("pointerenter",Vp),en.removeEventListener("pointermove",Wp),en.removeEventListener("pointerleave",jp),en.removeEventListener("pointerdown",Xp),en.removeEventListener("click",qp),Me.forEach(c=>c.dispose()),Ee.dispose(),Pe.dispose(),xr&&(xr.removeFromParent(),xr.dispose()),yr&&(yr.removeFromParent(),yr.dispose()),ht.dispose(),X.forEach(c=>{c.geometry.dispose(),c.material.dispose()}),te.dispose(),Ke.dispose(),Fe.dispose(),ti.shadow.dispose();for(let c of F.values())du(c);F.clear(),J.clear(),Jp.forEach(c=>c.dispose()),tt.dispose(),et.dispose(),Ve.dispose(),Kh.dispose(),$h.dispose(),Qh.dispose(),kp.dispose(),Hp.dispose(),Ht.dispose(),pt.dispose(),qn.geometry.dispose(),qn.material.dispose(),Zi.geometry.dispose(),Zi.material.dispose(),Be?.dispose(),_e.dispose(),ze.isContextLost()||_e.forceContextLoss(),S.replaceChildren(),r.delete(S)}}}}return{mount(S,w={}){if(r.has(S))return r.get(S);let A=_(S,w);return r.set(S,A),A}}})();})();
/**
 * @license
 * Copyright 2010-2026 Three.js Authors
 * SPDX-License-Identifier: MIT
 */
