(()=>{var Sc="183",as={LEFT:0,MIDDLE:1,RIGHT:2,ROTATE:0,DOLLY:1,PAN:2},os={ROTATE:0,PAN:1,DOLLY_PAN:2,DOLLY_ROTATE:3},cm=0,hd=1,hm=2;var Ps=1,um=2,Da=3,Ua=0,ui=1,Ei=2,or=0,al=1,Is=2,ud=3,dd=4,dm=5;var Na=100,pm=101,fm=102,mm=103,gm=104,vm=200,_m=201,xm=202,ym=203,Mm=204,bm=205,Sm=206,Em=207,Tm=208,wm=209,Am=210,Cm=211,Rm=212,Pm=213,Im=214,pd=0,fd=1,md=2,vh=3,gd=4,vd=5,_d=6,xd=7,Lm=0,Dm=1,Um=2,Xi=0,yd=1,Md=2,bd=3,ol=4,Sd=5,Ed=6,Td=7;var wd=300,Fa=301,Ls=302,_h=303,xh=304,ll=306,ya=1e3,Kr=1001,Ec=1002,hi=1003,Nm=1004;var cl=1005;var Jn=1006,yh=1007;var Ds=1008;var Ti=1009,Ad=1010,Cd=1011,Oa=1012,Mh=1013,qi=1014,Fi=1015,Oi=1016,bh=1017,Sh=1018,Ba=1020,Rd=35902,Pd=35899,Fm=1021,Om=1022,Yi=1023,ls=1026,Us=1027,Eh=1028,Th=1029,za=1030,Id=1031;var Ld=1033,wh=33776,Ah=33777,Ch=33778,Rh=33779,Dd=35840,Ud=35841,Nd=35842,Fd=35843,Od=36196,Bd=37492,zd=37496,kd=37488,Hd=37489,Vd=37490,Gd=37491,Wd=37808,jd=37809,Xd=37810,qd=37811,Yd=37812,Zd=37813,Jd=37814,Kd=37815,$d=37816,Qd=37817,ep=37818,tp=37819,np=37820,ip=37821,rp=36492,sp=36494,ap=36495,op=36283,lp=36284,cp=36285,hp=36286;var Lo=2300,Tc=2301,Mc=2302,Ju=2303,Ku=2400,$u=2401,Qu=2402;var Bm=0,zm=1,Ns="",wn="srgb",bs="srgb-linear",Do="linear",en="srgb";var Ms=7680;var km=512,Hm=513,Vm=514,Ph=515,Gm=516,Wm=517,Ih=518,jm=519,ed=35044,Lh=35048;var up="300 es",Lr=2e3,Ma=2001;function _g(r){return ArrayBuffer.isView(r)&&!(r instanceof DataView)}function ba(r){return document.createElementNS("http://www.w3.org/1999/xhtml",r)}function Xm(){let r=ba("canvas");return r.style.display="block",r}var wf={},Sa=null;function dp(...r){let e="THREE."+r.shift();Sa?Sa("log",e,...r):console.log(e,...r)}function qm(r){let e=r[0];if(typeof e=="string"&&e.startsWith("TSL:")){let t=r[1];t&&t.isStackTrace?r[0]+=" "+t.getLocation():r[1]='Stack trace not available. Enable "THREE.Node.captureStackTrace" to capture stack traces.'}return r}function pt(...r){let e="THREE."+(r=qm(r)).shift();if(Sa)Sa("warn",e,...r);else{let t=r[0];t&&t.isStackTrace?console.warn(t.getError(e)):console.warn(e,...r)}}function _t(...r){let e="THREE."+(r=qm(r)).shift();if(Sa)Sa("error",e,...r);else{let t=r[0];t&&t.isStackTrace?console.error(t.getError(e)):console.error(e,...r)}}function Uo(...r){let e=r.join(" ");e in wf||(wf[e]=!0,pt(...r))}function Ym(r,e,t){return new Promise(function(n,i){setTimeout(function s(){switch(r.clientWaitSync(e,r.SYNC_FLUSH_COMMANDS_BIT,0)){case r.WAIT_FAILED:i();break;case r.TIMEOUT_EXPIRED:setTimeout(s,t);break;default:n()}},t)})}var Zm={[pd]:1,[md]:6,[gd]:7,[vh]:5,[fd]:0,[_d]:2,[xd]:4,[vd]:3},rr=class{addEventListener(e,t){this._listeners===void 0&&(this._listeners={});let n=this._listeners;n[e]===void 0&&(n[e]=[]),n[e].indexOf(t)===-1&&n[e].push(t)}hasEventListener(e,t){let n=this._listeners;return n!==void 0&&n[e]!==void 0&&n[e].indexOf(t)!==-1}removeEventListener(e,t){let n=this._listeners;if(n===void 0)return;let i=n[e];if(i!==void 0){let s=i.indexOf(t);s!==-1&&i.splice(s,1)}}dispatchEvent(e){let t=this._listeners;if(t===void 0)return;let n=t[e.type];if(n!==void 0){e.target=this;let i=n.slice(0);for(let s=0,a=i.length;s<a;s++)i[s].call(this,e);e.target=null}}},qn=["00","01","02","03","04","05","06","07","08","09","0a","0b","0c","0d","0e","0f","10","11","12","13","14","15","16","17","18","19","1a","1b","1c","1d","1e","1f","20","21","22","23","24","25","26","27","28","29","2a","2b","2c","2d","2e","2f","30","31","32","33","34","35","36","37","38","39","3a","3b","3c","3d","3e","3f","40","41","42","43","44","45","46","47","48","49","4a","4b","4c","4d","4e","4f","50","51","52","53","54","55","56","57","58","59","5a","5b","5c","5d","5e","5f","60","61","62","63","64","65","66","67","68","69","6a","6b","6c","6d","6e","6f","70","71","72","73","74","75","76","77","78","79","7a","7b","7c","7d","7e","7f","80","81","82","83","84","85","86","87","88","89","8a","8b","8c","8d","8e","8f","90","91","92","93","94","95","96","97","98","99","9a","9b","9c","9d","9e","9f","a0","a1","a2","a3","a4","a5","a6","a7","a8","a9","aa","ab","ac","ad","ae","af","b0","b1","b2","b3","b4","b5","b6","b7","b8","b9","ba","bb","bc","bd","be","bf","c0","c1","c2","c3","c4","c5","c6","c7","c8","c9","ca","cb","cc","cd","ce","cf","d0","d1","d2","d3","d4","d5","d6","d7","d8","d9","da","db","dc","dd","de","df","e0","e1","e2","e3","e4","e5","e6","e7","e8","e9","ea","eb","ec","ed","ee","ef","f0","f1","f2","f3","f4","f5","f6","f7","f8","f9","fa","fb","fc","fd","fe","ff"],Af=1234567,_a=Math.PI/180,Ea=180/Math.PI;function Fs(){let r=4294967295*Math.random()|0,e=4294967295*Math.random()|0,t=4294967295*Math.random()|0,n=4294967295*Math.random()|0;return(qn[255&r]+qn[r>>8&255]+qn[r>>16&255]+qn[r>>24&255]+"-"+qn[255&e]+qn[e>>8&255]+"-"+qn[e>>16&15|64]+qn[e>>24&255]+"-"+qn[63&t|128]+qn[t>>8&255]+"-"+qn[t>>16&255]+qn[t>>24&255]+qn[255&n]+qn[n>>8&255]+qn[n>>16&255]+qn[n>>24&255]).toLowerCase()}function It(r,e,t){return Math.max(e,Math.min(t,r))}function td(r,e){return(r%e+e)%e}function Ro(r,e,t){return(1-t)*r+t*e}function va(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return r/4294967295;case Uint16Array:return r/65535;case Uint8Array:return r/255;case Int32Array:return Math.max(r/2147483647,-1);case Int16Array:return Math.max(r/32767,-1);case Int8Array:return Math.max(r/127,-1);default:throw new Error("Invalid component type.")}}function ri(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return Math.round(4294967295*r);case Uint16Array:return Math.round(65535*r);case Uint8Array:return Math.round(255*r);case Int32Array:return Math.round(2147483647*r);case Int16Array:return Math.round(32767*r);case Int8Array:return Math.round(127*r);default:throw new Error("Invalid component type.")}}var yt={DEG2RAD:_a,RAD2DEG:Ea,generateUUID:Fs,clamp:It,euclideanModulo:td,mapLinear:function(r,e,t,n,i){return n+(r-e)*(i-n)/(t-e)},inverseLerp:function(r,e,t){return r!==e?(t-r)/(e-r):0},lerp:Ro,damp:function(r,e,t,n){return Ro(r,e,1-Math.exp(-t*n))},pingpong:function(r,e=1){return e-Math.abs(td(r,2*e)-e)},smoothstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*(3-2*r)},smootherstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*r*(r*(6*r-15)+10)},randInt:function(r,e){return r+Math.floor(Math.random()*(e-r+1))},randFloat:function(r,e){return r+Math.random()*(e-r)},randFloatSpread:function(r){return r*(.5-Math.random())},seededRandom:function(r){r!==void 0&&(Af=r);let e=Af+=1831565813;return e=Math.imul(e^e>>>15,1|e),e^=e+Math.imul(e^e>>>7,61|e),((e^e>>>14)>>>0)/4294967296},degToRad:function(r){return r*_a},radToDeg:function(r){return r*Ea},isPowerOfTwo:function(r){return!(r&r-1)&&r!==0},ceilPowerOfTwo:function(r){return Math.pow(2,Math.ceil(Math.log(r)/Math.LN2))},floorPowerOfTwo:function(r){return Math.pow(2,Math.floor(Math.log(r)/Math.LN2))},setQuaternionFromProperEuler:function(r,e,t,n,i){let s=Math.cos,a=Math.sin,o=s(t/2),h=a(t/2),l=s((e+n)/2),d=a((e+n)/2),f=s((e-n)/2),v=a((e-n)/2),g=s((n-e)/2),M=a((n-e)/2);switch(i){case"XYX":r.set(o*d,h*f,h*v,o*l);break;case"YZY":r.set(h*v,o*d,h*f,o*l);break;case"ZXZ":r.set(h*f,h*v,o*d,o*l);break;case"XZX":r.set(o*d,h*M,h*g,o*l);break;case"YXY":r.set(h*g,o*d,h*M,o*l);break;case"ZYZ":r.set(h*M,h*g,o*d,o*l);break;default:pt("MathUtils: .setQuaternionFromProperEuler() encountered an unknown order: "+i)}},normalize:ri,denormalize:va},Oe=class r{constructor(e=0,t=0){r.prototype.isVector2=!0,this.x=e,this.y=t}get width(){return this.x}set width(e){this.x=e}get height(){return this.y}set height(e){this.y=e}set(e,t){return this.x=e,this.y=t,this}setScalar(e){return this.x=e,this.y=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y)}copy(e){return this.x=e.x,this.y=e.y,this}add(e){return this.x+=e.x,this.y+=e.y,this}addScalar(e){return this.x+=e,this.y+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this}subScalar(e){return this.x-=e,this.y-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this}multiply(e){return this.x*=e.x,this.y*=e.y,this}multiplyScalar(e){return this.x*=e,this.y*=e,this}divide(e){return this.x/=e.x,this.y/=e.y,this}divideScalar(e){return this.multiplyScalar(1/e)}applyMatrix3(e){let t=this.x,n=this.y,i=e.elements;return this.x=i[0]*t+i[3]*n+i[6],this.y=i[1]*t+i[4]*n+i[7],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this}clamp(e,t){return this.x=It(this.x,e.x,t.x),this.y=It(this.y,e.y,t.y),this}clampScalar(e,t){return this.x=It(this.x,e,t),this.y=It(this.y,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(It(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this}negate(){return this.x=-this.x,this.y=-this.y,this}dot(e){return this.x*e.x+this.y*e.y}cross(e){return this.x*e.y-this.y*e.x}lengthSq(){return this.x*this.x+this.y*this.y}length(){return Math.sqrt(this.x*this.x+this.y*this.y)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)}normalize(){return this.divideScalar(this.length()||1)}angle(){return Math.atan2(-this.y,-this.x)+Math.PI}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(It(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y;return t*t+n*n}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this}equals(e){return e.x===this.x&&e.y===this.y}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this}rotateAround(e,t){let n=Math.cos(t),i=Math.sin(t),s=this.x-e.x,a=this.y-e.y;return this.x=s*n-a*i+e.x,this.y=s*i+a*n+e.y,this}random(){return this.x=Math.random(),this.y=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y}},un=class{constructor(e=0,t=0,n=0,i=1){this.isQuaternion=!0,this._x=e,this._y=t,this._z=n,this._w=i}static slerpFlat(e,t,n,i,s,a,o){let h=n[i+0],l=n[i+1],d=n[i+2],f=n[i+3],v=s[a+0],g=s[a+1],M=s[a+2],_=s[a+3];if(f!==_||h!==v||l!==g||d!==M){let u=h*v+l*g+d*M+f*_;u<0&&(v=-v,g=-g,M=-M,_=-_,u=-u);let m=1-o;if(u<.9995){let x=Math.acos(u),S=Math.sin(x);m=Math.sin(m*x)/S,h=h*m+v*(o=Math.sin(o*x)/S),l=l*m+g*o,d=d*m+M*o,f=f*m+_*o}else{h=h*m+v*o,l=l*m+g*o,d=d*m+M*o,f=f*m+_*o;let x=1/Math.sqrt(h*h+l*l+d*d+f*f);h*=x,l*=x,d*=x,f*=x}}e[t]=h,e[t+1]=l,e[t+2]=d,e[t+3]=f}static multiplyQuaternionsFlat(e,t,n,i,s,a){let o=n[i],h=n[i+1],l=n[i+2],d=n[i+3],f=s[a],v=s[a+1],g=s[a+2],M=s[a+3];return e[t]=o*M+d*f+h*g-l*v,e[t+1]=h*M+d*v+l*f-o*g,e[t+2]=l*M+d*g+o*v-h*f,e[t+3]=d*M-o*f-h*v-l*g,e}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get w(){return this._w}set w(e){this._w=e,this._onChangeCallback()}set(e,t,n,i){return this._x=e,this._y=t,this._z=n,this._w=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._w)}copy(e){return this._x=e.x,this._y=e.y,this._z=e.z,this._w=e.w,this._onChangeCallback(),this}setFromEuler(e,t=!0){let n=e._x,i=e._y,s=e._z,a=e._order,o=Math.cos,h=Math.sin,l=o(n/2),d=o(i/2),f=o(s/2),v=h(n/2),g=h(i/2),M=h(s/2);switch(a){case"XYZ":this._x=v*d*f+l*g*M,this._y=l*g*f-v*d*M,this._z=l*d*M+v*g*f,this._w=l*d*f-v*g*M;break;case"YXZ":this._x=v*d*f+l*g*M,this._y=l*g*f-v*d*M,this._z=l*d*M-v*g*f,this._w=l*d*f+v*g*M;break;case"ZXY":this._x=v*d*f-l*g*M,this._y=l*g*f+v*d*M,this._z=l*d*M+v*g*f,this._w=l*d*f-v*g*M;break;case"ZYX":this._x=v*d*f-l*g*M,this._y=l*g*f+v*d*M,this._z=l*d*M-v*g*f,this._w=l*d*f+v*g*M;break;case"YZX":this._x=v*d*f+l*g*M,this._y=l*g*f+v*d*M,this._z=l*d*M-v*g*f,this._w=l*d*f-v*g*M;break;case"XZY":this._x=v*d*f-l*g*M,this._y=l*g*f-v*d*M,this._z=l*d*M+v*g*f,this._w=l*d*f+v*g*M;break;default:pt("Quaternion: .setFromEuler() encountered an unknown order: "+a)}return t===!0&&this._onChangeCallback(),this}setFromAxisAngle(e,t){let n=t/2,i=Math.sin(n);return this._x=e.x*i,this._y=e.y*i,this._z=e.z*i,this._w=Math.cos(n),this._onChangeCallback(),this}setFromRotationMatrix(e){let t=e.elements,n=t[0],i=t[4],s=t[8],a=t[1],o=t[5],h=t[9],l=t[2],d=t[6],f=t[10],v=n+o+f;if(v>0){let g=.5/Math.sqrt(v+1);this._w=.25/g,this._x=(d-h)*g,this._y=(s-l)*g,this._z=(a-i)*g}else if(n>o&&n>f){let g=2*Math.sqrt(1+n-o-f);this._w=(d-h)/g,this._x=.25*g,this._y=(i+a)/g,this._z=(s+l)/g}else if(o>f){let g=2*Math.sqrt(1+o-n-f);this._w=(s-l)/g,this._x=(i+a)/g,this._y=.25*g,this._z=(h+d)/g}else{let g=2*Math.sqrt(1+f-n-o);this._w=(a-i)/g,this._x=(s+l)/g,this._y=(h+d)/g,this._z=.25*g}return this._onChangeCallback(),this}setFromUnitVectors(e,t){let n=e.dot(t)+1;return n<1e-8?(n=0,Math.abs(e.x)>Math.abs(e.z)?(this._x=-e.y,this._y=e.x,this._z=0,this._w=n):(this._x=0,this._y=-e.z,this._z=e.y,this._w=n)):(this._x=e.y*t.z-e.z*t.y,this._y=e.z*t.x-e.x*t.z,this._z=e.x*t.y-e.y*t.x,this._w=n),this.normalize()}angleTo(e){return 2*Math.acos(Math.abs(It(this.dot(e),-1,1)))}rotateTowards(e,t){let n=this.angleTo(e);if(n===0)return this;let i=Math.min(1,t/n);return this.slerp(e,i),this}identity(){return this.set(0,0,0,1)}invert(){return this.conjugate()}conjugate(){return this._x*=-1,this._y*=-1,this._z*=-1,this._onChangeCallback(),this}dot(e){return this._x*e._x+this._y*e._y+this._z*e._z+this._w*e._w}lengthSq(){return this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w}length(){return Math.sqrt(this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w)}normalize(){let e=this.length();return e===0?(this._x=0,this._y=0,this._z=0,this._w=1):(e=1/e,this._x=this._x*e,this._y=this._y*e,this._z=this._z*e,this._w=this._w*e),this._onChangeCallback(),this}multiply(e){return this.multiplyQuaternions(this,e)}premultiply(e){return this.multiplyQuaternions(e,this)}multiplyQuaternions(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=t._x,h=t._y,l=t._z,d=t._w;return this._x=n*d+a*o+i*l-s*h,this._y=i*d+a*h+s*o-n*l,this._z=s*d+a*l+n*h-i*o,this._w=a*d-n*o-i*h-s*l,this._onChangeCallback(),this}slerp(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=this.dot(e);o<0&&(n=-n,i=-i,s=-s,a=-a,o=-o);let h=1-t;if(o<.9995){let l=Math.acos(o),d=Math.sin(l);h=Math.sin(h*l)/d,t=Math.sin(t*l)/d,this._x=this._x*h+n*t,this._y=this._y*h+i*t,this._z=this._z*h+s*t,this._w=this._w*h+a*t,this._onChangeCallback()}else this._x=this._x*h+n*t,this._y=this._y*h+i*t,this._z=this._z*h+s*t,this._w=this._w*h+a*t,this.normalize();return this}slerpQuaternions(e,t,n){return this.copy(e).slerp(t,n)}random(){let e=2*Math.PI*Math.random(),t=2*Math.PI*Math.random(),n=Math.random(),i=Math.sqrt(1-n),s=Math.sqrt(n);return this.set(i*Math.sin(e),i*Math.cos(e),s*Math.sin(t),s*Math.cos(t))}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._w===this._w}fromArray(e,t=0){return this._x=e[t],this._y=e[t+1],this._z=e[t+2],this._w=e[t+3],this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._w,e}fromBufferAttribute(e,t){return this._x=e.getX(t),this._y=e.getY(t),this._z=e.getZ(t),this._w=e.getW(t),this._onChangeCallback(),this}toJSON(){return this.toArray()}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._w}},P=class r{constructor(e=0,t=0,n=0){r.prototype.isVector3=!0,this.x=e,this.y=t,this.z=n}set(e,t,n){return n===void 0&&(n=this.z),this.x=e,this.y=t,this.z=n,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this}multiplyVectors(e,t){return this.x=e.x*t.x,this.y=e.y*t.y,this.z=e.z*t.z,this}applyEuler(e){return this.applyQuaternion(Cf.setFromEuler(e))}applyAxisAngle(e,t){return this.applyQuaternion(Cf.setFromAxisAngle(e,t))}applyMatrix3(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[3]*n+s[6]*i,this.y=s[1]*t+s[4]*n+s[7]*i,this.z=s[2]*t+s[5]*n+s[8]*i,this}applyNormalMatrix(e){return this.applyMatrix3(e).normalize()}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=e.elements,a=1/(s[3]*t+s[7]*n+s[11]*i+s[15]);return this.x=(s[0]*t+s[4]*n+s[8]*i+s[12])*a,this.y=(s[1]*t+s[5]*n+s[9]*i+s[13])*a,this.z=(s[2]*t+s[6]*n+s[10]*i+s[14])*a,this}applyQuaternion(e){let t=this.x,n=this.y,i=this.z,s=e.x,a=e.y,o=e.z,h=e.w,l=2*(a*i-o*n),d=2*(o*t-s*i),f=2*(s*n-a*t);return this.x=t+h*l+a*f-o*d,this.y=n+h*d+o*l-s*f,this.z=i+h*f+s*d-a*l,this}project(e){return this.applyMatrix4(e.matrixWorldInverse).applyMatrix4(e.projectionMatrix)}unproject(e){return this.applyMatrix4(e.projectionMatrixInverse).applyMatrix4(e.matrixWorld)}transformDirection(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[4]*n+s[8]*i,this.y=s[1]*t+s[5]*n+s[9]*i,this.z=s[2]*t+s[6]*n+s[10]*i,this.normalize()}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this}divideScalar(e){return this.multiplyScalar(1/e)}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this}clamp(e,t){return this.x=It(this.x,e.x,t.x),this.y=It(this.y,e.y,t.y),this.z=It(this.z,e.z,t.z),this}clampScalar(e,t){return this.x=It(this.x,e,t),this.y=It(this.y,e,t),this.z=It(this.z,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(It(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this}cross(e){return this.crossVectors(this,e)}crossVectors(e,t){let n=e.x,i=e.y,s=e.z,a=t.x,o=t.y,h=t.z;return this.x=i*h-s*o,this.y=s*a-n*h,this.z=n*o-i*a,this}projectOnVector(e){let t=e.lengthSq();if(t===0)return this.set(0,0,0);let n=e.dot(this)/t;return this.copy(e).multiplyScalar(n)}projectOnPlane(e){return bu.copy(this).projectOnVector(e),this.sub(bu)}reflect(e){return this.sub(bu.copy(e).multiplyScalar(2*this.dot(e)))}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(It(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y,i=this.z-e.z;return t*t+n*n+i*i}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)+Math.abs(this.z-e.z)}setFromSpherical(e){return this.setFromSphericalCoords(e.radius,e.phi,e.theta)}setFromSphericalCoords(e,t,n){let i=Math.sin(t)*e;return this.x=i*Math.sin(n),this.y=Math.cos(t)*e,this.z=i*Math.cos(n),this}setFromCylindrical(e){return this.setFromCylindricalCoords(e.radius,e.theta,e.y)}setFromCylindricalCoords(e,t,n){return this.x=e*Math.sin(t),this.y=n,this.z=e*Math.cos(t),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this}setFromMatrixScale(e){let t=this.setFromMatrixColumn(e,0).length(),n=this.setFromMatrixColumn(e,1).length(),i=this.setFromMatrixColumn(e,2).length();return this.x=t,this.y=n,this.z=i,this}setFromMatrixColumn(e,t){return this.fromArray(e.elements,4*t)}setFromMatrix3Column(e,t){return this.fromArray(e.elements,3*t)}setFromEuler(e){return this.x=e._x,this.y=e._y,this.z=e._z,this}setFromColor(e){return this.x=e.r,this.y=e.g,this.z=e.b,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this}randomDirection(){let e=Math.random()*Math.PI*2,t=2*Math.random()-1,n=Math.sqrt(1-t*t);return this.x=n*Math.cos(e),this.y=t,this.z=n*Math.sin(e),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z}},bu=new P,Cf=new un,Pt=class r{constructor(e,t,n,i,s,a,o,h,l){r.prototype.isMatrix3=!0,this.elements=[1,0,0,0,1,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,h,l)}set(e,t,n,i,s,a,o,h,l){let d=this.elements;return d[0]=e,d[1]=i,d[2]=o,d[3]=t,d[4]=s,d[5]=h,d[6]=n,d[7]=a,d[8]=l,this}identity(){return this.set(1,0,0,0,1,0,0,0,1),this}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],this}extractBasis(e,t,n){return e.setFromMatrix3Column(this,0),t.setFromMatrix3Column(this,1),n.setFromMatrix3Column(this,2),this}setFromMatrix4(e){let t=e.elements;return this.set(t[0],t[4],t[8],t[1],t[5],t[9],t[2],t[6],t[10]),this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[3],h=n[6],l=n[1],d=n[4],f=n[7],v=n[2],g=n[5],M=n[8],_=i[0],u=i[3],m=i[6],x=i[1],S=i[4],w=i[7],A=i[2],R=i[5],O=i[8];return s[0]=a*_+o*x+h*A,s[3]=a*u+o*S+h*R,s[6]=a*m+o*w+h*O,s[1]=l*_+d*x+f*A,s[4]=l*u+d*S+f*R,s[7]=l*m+d*w+f*O,s[2]=v*_+g*x+M*A,s[5]=v*u+g*S+M*R,s[8]=v*m+g*w+M*O,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[3]*=e,t[6]*=e,t[1]*=e,t[4]*=e,t[7]*=e,t[2]*=e,t[5]*=e,t[8]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8];return t*a*d-t*o*l-n*s*d+n*o*h+i*s*l-i*a*h}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8],f=d*a-o*l,v=o*h-d*s,g=l*s-a*h,M=t*f+n*v+i*g;if(M===0)return this.set(0,0,0,0,0,0,0,0,0);let _=1/M;return e[0]=f*_,e[1]=(i*l-d*n)*_,e[2]=(o*n-i*a)*_,e[3]=v*_,e[4]=(d*t-i*h)*_,e[5]=(i*s-o*t)*_,e[6]=g*_,e[7]=(n*h-l*t)*_,e[8]=(a*t-n*s)*_,this}transpose(){let e,t=this.elements;return e=t[1],t[1]=t[3],t[3]=e,e=t[2],t[2]=t[6],t[6]=e,e=t[5],t[5]=t[7],t[7]=e,this}getNormalMatrix(e){return this.setFromMatrix4(e).invert().transpose()}transposeIntoArray(e){let t=this.elements;return e[0]=t[0],e[1]=t[3],e[2]=t[6],e[3]=t[1],e[4]=t[4],e[5]=t[7],e[6]=t[2],e[7]=t[5],e[8]=t[8],this}setUvTransform(e,t,n,i,s,a,o){let h=Math.cos(s),l=Math.sin(s);return this.set(n*h,n*l,-n*(h*a+l*o)+a+e,-i*l,i*h,-i*(-l*a+h*o)+o+t,0,0,1),this}scale(e,t){return this.premultiply(Su.makeScale(e,t)),this}rotate(e){return this.premultiply(Su.makeRotation(-e)),this}translate(e,t){return this.premultiply(Su.makeTranslation(e,t)),this}makeTranslation(e,t){return e.isVector2?this.set(1,0,e.x,0,1,e.y,0,0,1):this.set(1,0,e,0,1,t,0,0,1),this}makeRotation(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,n,t,0,0,0,1),this}makeScale(e,t){return this.set(e,0,0,0,t,0,0,0,1),this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<9;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<9;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e}clone(){return new this.constructor().fromArray(this.elements)}},Su=new Pt,Rf=new Pt().set(.4123908,.3575843,.1804808,.212639,.7151687,.0721923,.0193308,.1191948,.9505322),Pf=new Pt().set(3.2409699,-1.5373832,-.4986108,-.9692436,1.8759675,.0415551,.0556301,-.203977,1.0569715);function xg(){let r={enabled:!0,workingColorSpace:bs,spaces:{},convert:function(i,s,a){return this.enabled!==!1&&s!==a&&s&&a&&(this.spaces[s].transfer===en&&(i.r=Ir(i.r),i.g=Ir(i.g),i.b=Ir(i.b)),this.spaces[s].primaries!==this.spaces[a].primaries&&(i.applyMatrix3(this.spaces[s].toXYZ),i.applyMatrix3(this.spaces[a].fromXYZ)),this.spaces[a].transfer===en&&(i.r=xa(i.r),i.g=xa(i.g),i.b=xa(i.b))),i},workingToColorSpace:function(i,s){return this.convert(i,this.workingColorSpace,s)},colorSpaceToWorking:function(i,s){return this.convert(i,s,this.workingColorSpace)},getPrimaries:function(i){return this.spaces[i].primaries},getTransfer:function(i){return i===""?Do:this.spaces[i].transfer},getToneMappingMode:function(i){return this.spaces[i].outputColorSpaceConfig.toneMappingMode||"standard"},getLuminanceCoefficients:function(i,s=this.workingColorSpace){return i.fromArray(this.spaces[s].luminanceCoefficients)},define:function(i){Object.assign(this.spaces,i)},_getMatrix:function(i,s,a){return i.copy(this.spaces[s].toXYZ).multiply(this.spaces[a].fromXYZ)},_getDrawingBufferColorSpace:function(i){return this.spaces[i].outputColorSpaceConfig.drawingBufferColorSpace},_getUnpackColorSpace:function(i=this.workingColorSpace){return this.spaces[i].workingColorSpaceConfig.unpackColorSpace},fromWorkingColorSpace:function(i,s){return Uo("ColorManagement: .fromWorkingColorSpace() has been renamed to .workingToColorSpace()."),r.workingToColorSpace(i,s)},toWorkingColorSpace:function(i,s){return Uo("ColorManagement: .toWorkingColorSpace() has been renamed to .colorSpaceToWorking()."),r.colorSpaceToWorking(i,s)}},e=[.64,.33,.3,.6,.15,.06],t=[.2126,.7152,.0722],n=[.3127,.329];return r.define({[bs]:{primaries:e,whitePoint:n,transfer:Do,toXYZ:Rf,fromXYZ:Pf,luminanceCoefficients:t,workingColorSpaceConfig:{unpackColorSpace:wn},outputColorSpaceConfig:{drawingBufferColorSpace:wn}},[wn]:{primaries:e,whitePoint:n,transfer:en,toXYZ:Rf,fromXYZ:Pf,luminanceCoefficients:t,outputColorSpaceConfig:{drawingBufferColorSpace:wn}}}),r}var Gt=xg();function Ir(r){return r<.04045?.0773993808*r:Math.pow(.9478672986*r+.0521327014,2.4)}function xa(r){return r<.0031308?12.92*r:1.055*Math.pow(r,.41666)-.055}var ra,wc=class{static getDataURL(e,t="image/png"){if(/^data:/i.test(e.src)||typeof HTMLCanvasElement>"u")return e.src;let n;if(e instanceof HTMLCanvasElement)n=e;else{ra===void 0&&(ra=ba("canvas")),ra.width=e.width,ra.height=e.height;let i=ra.getContext("2d");e instanceof ImageData?i.putImageData(e,0,0):i.drawImage(e,0,0,e.width,e.height),n=ra}return n.toDataURL(t)}static sRGBToLinear(e){if(typeof HTMLImageElement<"u"&&e instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&e instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&e instanceof ImageBitmap){let t=ba("canvas");t.width=e.width,t.height=e.height;let n=t.getContext("2d");n.drawImage(e,0,0,e.width,e.height);let i=n.getImageData(0,0,e.width,e.height),s=i.data;for(let a=0;a<s.length;a++)s[a]=255*Ir(s[a]/255);return n.putImageData(i,0,0),t}if(e.data){let t=e.data.slice(0);for(let n=0;n<t.length;n++)t instanceof Uint8Array||t instanceof Uint8ClampedArray?t[n]=Math.floor(255*Ir(t[n]/255)):t[n]=Ir(t[n]);return{data:t,width:e.width,height:e.height}}return pt("ImageUtils.sRGBToLinear(): Unsupported image type. No color space conversion applied."),e}},yg=0,Ta=class{constructor(e=null){this.isSource=!0,Object.defineProperty(this,"id",{value:yg++}),this.uuid=Fs(),this.data=e,this.dataReady=!0,this.version=0}getSize(e){let t=this.data;return typeof HTMLVideoElement<"u"&&t instanceof HTMLVideoElement?e.set(t.videoWidth,t.videoHeight,0):typeof VideoFrame<"u"&&t instanceof VideoFrame?e.set(t.displayHeight,t.displayWidth,0):t!==null?e.set(t.width,t.height,t.depth||0):e.set(0,0,0),e}set needsUpdate(e){e===!0&&this.version++}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.images[this.uuid]!==void 0)return e.images[this.uuid];let n={uuid:this.uuid,url:""},i=this.data;if(i!==null){let s;if(Array.isArray(i)){s=[];for(let a=0,o=i.length;a<o;a++)i[a].isDataTexture?s.push(Eu(i[a].image)):s.push(Eu(i[a]))}else s=Eu(i);n.url=s}return t||(e.images[this.uuid]=n),n}};function Eu(r){return typeof HTMLImageElement<"u"&&r instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&r instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&r instanceof ImageBitmap?wc.getDataURL(r):r.data?{data:Array.from(r.data),width:r.width,height:r.height,type:r.data.constructor.name}:(pt("Texture: Unable to serialize Texture."),{})}var Mg=0,Tu=new P,Zn=class r extends rr{constructor(e=r.DEFAULT_IMAGE,t=r.DEFAULT_MAPPING,n=1001,i=1001,s=1006,a=1008,o=1023,h=1009,l=r.DEFAULT_ANISOTROPY,d=""){super(),this.isTexture=!0,Object.defineProperty(this,"id",{value:Mg++}),this.uuid=Fs(),this.name="",this.source=new Ta(e),this.mipmaps=[],this.mapping=t,this.channel=0,this.wrapS=n,this.wrapT=i,this.magFilter=s,this.minFilter=a,this.anisotropy=l,this.format=o,this.internalFormat=null,this.type=h,this.offset=new Oe(0,0),this.repeat=new Oe(1,1),this.center=new Oe(0,0),this.rotation=0,this.matrixAutoUpdate=!0,this.matrix=new Pt,this.generateMipmaps=!0,this.premultiplyAlpha=!1,this.flipY=!0,this.unpackAlignment=4,this.colorSpace=d,this.userData={},this.updateRanges=[],this.version=0,this.onUpdate=null,this.renderTarget=null,this.isRenderTargetTexture=!1,this.isArrayTexture=!!(e&&e.depth&&e.depth>1),this.pmremVersion=0}get width(){return this.source.getSize(Tu).x}get height(){return this.source.getSize(Tu).y}get depth(){return this.source.getSize(Tu).z}get image(){return this.source.data}set image(e=null){this.source.data=e}updateMatrix(){this.matrix.setUvTransform(this.offset.x,this.offset.y,this.repeat.x,this.repeat.y,this.rotation,this.center.x,this.center.y)}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}clone(){return new this.constructor().copy(this)}copy(e){return this.name=e.name,this.source=e.source,this.mipmaps=e.mipmaps.slice(0),this.mapping=e.mapping,this.channel=e.channel,this.wrapS=e.wrapS,this.wrapT=e.wrapT,this.magFilter=e.magFilter,this.minFilter=e.minFilter,this.anisotropy=e.anisotropy,this.format=e.format,this.internalFormat=e.internalFormat,this.type=e.type,this.offset.copy(e.offset),this.repeat.copy(e.repeat),this.center.copy(e.center),this.rotation=e.rotation,this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrix.copy(e.matrix),this.generateMipmaps=e.generateMipmaps,this.premultiplyAlpha=e.premultiplyAlpha,this.flipY=e.flipY,this.unpackAlignment=e.unpackAlignment,this.colorSpace=e.colorSpace,this.renderTarget=e.renderTarget,this.isRenderTargetTexture=e.isRenderTargetTexture,this.isArrayTexture=e.isArrayTexture,this.userData=JSON.parse(JSON.stringify(e.userData)),this.needsUpdate=!0,this}setValues(e){for(let t in e){let n=e[t];if(n===void 0){pt(`Texture.setValues(): parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&n&&i.isVector2&&n.isVector2||i&&n&&i.isVector3&&n.isVector3||i&&n&&i.isMatrix3&&n.isMatrix3?i.copy(n):this[t]=n:pt(`Texture.setValues(): property '${t}' does not exist.`)}}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.textures[this.uuid]!==void 0)return e.textures[this.uuid];let n={metadata:{version:4.7,type:"Texture",generator:"Texture.toJSON"},uuid:this.uuid,name:this.name,image:this.source.toJSON(e).uuid,mapping:this.mapping,channel:this.channel,repeat:[this.repeat.x,this.repeat.y],offset:[this.offset.x,this.offset.y],center:[this.center.x,this.center.y],rotation:this.rotation,wrap:[this.wrapS,this.wrapT],format:this.format,internalFormat:this.internalFormat,type:this.type,colorSpace:this.colorSpace,minFilter:this.minFilter,magFilter:this.magFilter,anisotropy:this.anisotropy,flipY:this.flipY,generateMipmaps:this.generateMipmaps,premultiplyAlpha:this.premultiplyAlpha,unpackAlignment:this.unpackAlignment};return Object.keys(this.userData).length>0&&(n.userData=this.userData),t||(e.textures[this.uuid]=n),n}dispose(){this.dispatchEvent({type:"dispose"})}transformUv(e){if(this.mapping!==wd)return e;if(e.applyMatrix3(this.matrix),e.x<0||e.x>1)switch(this.wrapS){case ya:e.x=e.x-Math.floor(e.x);break;case Kr:e.x=e.x<0?0:1;break;case Ec:Math.abs(Math.floor(e.x)%2)===1?e.x=Math.ceil(e.x)-e.x:e.x=e.x-Math.floor(e.x)}if(e.y<0||e.y>1)switch(this.wrapT){case ya:e.y=e.y-Math.floor(e.y);break;case Kr:e.y=e.y<0?0:1;break;case Ec:Math.abs(Math.floor(e.y)%2)===1?e.y=Math.ceil(e.y)-e.y:e.y=e.y-Math.floor(e.y)}return this.flipY&&(e.y=1-e.y),e}set needsUpdate(e){e===!0&&(this.version++,this.source.needsUpdate=!0)}set needsPMREMUpdate(e){e===!0&&this.pmremVersion++}};Zn.DEFAULT_IMAGE=null,Zn.DEFAULT_MAPPING=wd,Zn.DEFAULT_ANISOTROPY=1;var sn=class r{constructor(e=0,t=0,n=0,i=1){r.prototype.isVector4=!0,this.x=e,this.y=t,this.z=n,this.w=i}get width(){return this.z}set width(e){this.z=e}get height(){return this.w}set height(e){this.w=e}set(e,t,n,i){return this.x=e,this.y=t,this.z=n,this.w=i,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this.w=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setW(e){return this.w=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;case 3:this.w=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;case 3:return this.w;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z,this.w)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this.w=e.w!==void 0?e.w:1,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this.w+=e.w,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this.w+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this.w=e.w+t.w,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this.w+=e.w*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this.w-=e.w,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this.w-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this.w=e.w-t.w,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this.w*=e.w,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this.w*=e,this}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=this.w,a=e.elements;return this.x=a[0]*t+a[4]*n+a[8]*i+a[12]*s,this.y=a[1]*t+a[5]*n+a[9]*i+a[13]*s,this.z=a[2]*t+a[6]*n+a[10]*i+a[14]*s,this.w=a[3]*t+a[7]*n+a[11]*i+a[15]*s,this}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this.w/=e.w,this}divideScalar(e){return this.multiplyScalar(1/e)}setAxisAngleFromQuaternion(e){this.w=2*Math.acos(e.w);let t=Math.sqrt(1-e.w*e.w);return t<1e-4?(this.x=1,this.y=0,this.z=0):(this.x=e.x/t,this.y=e.y/t,this.z=e.z/t),this}setAxisAngleFromRotationMatrix(e){let t,n,i,s,h=e.elements,l=h[0],d=h[4],f=h[8],v=h[1],g=h[5],M=h[9],_=h[2],u=h[6],m=h[10];if(Math.abs(d-v)<.01&&Math.abs(f-_)<.01&&Math.abs(M-u)<.01){if(Math.abs(d+v)<.1&&Math.abs(f+_)<.1&&Math.abs(M+u)<.1&&Math.abs(l+g+m-3)<.1)return this.set(1,0,0,0),this;t=Math.PI;let S=(l+1)/2,w=(g+1)/2,A=(m+1)/2,R=(d+v)/4,O=(f+_)/4,H=(M+u)/4;return S>w&&S>A?S<.01?(n=0,i=.707106781,s=.707106781):(n=Math.sqrt(S),i=R/n,s=O/n):w>A?w<.01?(n=.707106781,i=0,s=.707106781):(i=Math.sqrt(w),n=R/i,s=H/i):A<.01?(n=.707106781,i=.707106781,s=0):(s=Math.sqrt(A),n=O/s,i=H/s),this.set(n,i,s,t),this}let x=Math.sqrt((u-M)*(u-M)+(f-_)*(f-_)+(v-d)*(v-d));return Math.abs(x)<.001&&(x=1),this.x=(u-M)/x,this.y=(f-_)/x,this.z=(v-d)/x,this.w=Math.acos((l+g+m-1)/2),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this.w=t[15],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this.w=Math.min(this.w,e.w),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this.w=Math.max(this.w,e.w),this}clamp(e,t){return this.x=It(this.x,e.x,t.x),this.y=It(this.y,e.y,t.y),this.z=It(this.z,e.z,t.z),this.w=It(this.w,e.w,t.w),this}clampScalar(e,t){return this.x=It(this.x,e,t),this.y=It(this.y,e,t),this.z=It(this.z,e,t),this.w=It(this.w,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(It(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this.w=Math.floor(this.w),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this.w=Math.ceil(this.w),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this.w=Math.round(this.w),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this.w=Math.trunc(this.w),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this.w=-this.w,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z+this.w*e.w}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)+Math.abs(this.w)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this.w+=(e.w-this.w)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this.w=e.w+(t.w-e.w)*n,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z&&e.w===this.w}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this.w=e[t+3],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e[t+3]=this.w,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this.w=e.getW(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this.w=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z,yield this.w}},Ac=class extends rr{constructor(e=1,t=1,n={}){super(),n=Object.assign({generateMipmaps:!1,internalFormat:null,minFilter:Jn,depthBuffer:!0,stencilBuffer:!1,resolveDepthBuffer:!0,resolveStencilBuffer:!0,depthTexture:null,samples:0,count:1,depth:1,multiview:!1},n),this.isRenderTarget=!0,this.width=e,this.height=t,this.depth=n.depth,this.scissor=new sn(0,0,e,t),this.scissorTest=!1,this.viewport=new sn(0,0,e,t),this.textures=[];let i={width:e,height:t,depth:n.depth},s=new Zn(i),a=n.count;for(let o=0;o<a;o++)this.textures[o]=s.clone(),this.textures[o].isRenderTargetTexture=!0,this.textures[o].renderTarget=this;this._setTextureOptions(n),this.depthBuffer=n.depthBuffer,this.stencilBuffer=n.stencilBuffer,this.resolveDepthBuffer=n.resolveDepthBuffer,this.resolveStencilBuffer=n.resolveStencilBuffer,this._depthTexture=null,this.depthTexture=n.depthTexture,this.samples=n.samples,this.multiview=n.multiview}_setTextureOptions(e={}){let t={minFilter:Jn,generateMipmaps:!1,flipY:!1,internalFormat:null};e.mapping!==void 0&&(t.mapping=e.mapping),e.wrapS!==void 0&&(t.wrapS=e.wrapS),e.wrapT!==void 0&&(t.wrapT=e.wrapT),e.wrapR!==void 0&&(t.wrapR=e.wrapR),e.magFilter!==void 0&&(t.magFilter=e.magFilter),e.minFilter!==void 0&&(t.minFilter=e.minFilter),e.format!==void 0&&(t.format=e.format),e.type!==void 0&&(t.type=e.type),e.anisotropy!==void 0&&(t.anisotropy=e.anisotropy),e.colorSpace!==void 0&&(t.colorSpace=e.colorSpace),e.flipY!==void 0&&(t.flipY=e.flipY),e.generateMipmaps!==void 0&&(t.generateMipmaps=e.generateMipmaps),e.internalFormat!==void 0&&(t.internalFormat=e.internalFormat);for(let n=0;n<this.textures.length;n++)this.textures[n].setValues(t)}get texture(){return this.textures[0]}set texture(e){this.textures[0]=e}set depthTexture(e){this._depthTexture!==null&&(this._depthTexture.renderTarget=null),e!==null&&(e.renderTarget=this),this._depthTexture=e}get depthTexture(){return this._depthTexture}setSize(e,t,n=1){if(this.width!==e||this.height!==t||this.depth!==n){this.width=e,this.height=t,this.depth=n;for(let i=0,s=this.textures.length;i<s;i++)this.textures[i].image.width=e,this.textures[i].image.height=t,this.textures[i].image.depth=n,this.textures[i].isData3DTexture!==!0&&(this.textures[i].isArrayTexture=this.textures[i].image.depth>1);this.dispose()}this.viewport.set(0,0,e,t),this.scissor.set(0,0,e,t)}clone(){return new this.constructor().copy(this)}copy(e){this.width=e.width,this.height=e.height,this.depth=e.depth,this.scissor.copy(e.scissor),this.scissorTest=e.scissorTest,this.viewport.copy(e.viewport),this.textures.length=0;for(let t=0,n=e.textures.length;t<n;t++){this.textures[t]=e.textures[t].clone(),this.textures[t].isRenderTargetTexture=!0,this.textures[t].renderTarget=this;let i=Object.assign({},e.textures[t].image);this.textures[t].source=new Ta(i)}return this.depthBuffer=e.depthBuffer,this.stencilBuffer=e.stencilBuffer,this.resolveDepthBuffer=e.resolveDepthBuffer,this.resolveStencilBuffer=e.resolveStencilBuffer,e.depthTexture!==null&&(this.depthTexture=e.depthTexture.clone()),this.samples=e.samples,this}dispose(){this.dispatchEvent({type:"dispose"})}},Vn=class extends Ac{constructor(e=1,t=1,n={}){super(e,t,n),this.isWebGLRenderTarget=!0}},No=class extends Zn{constructor(e=null,t=1,n=1,i=1){super(null),this.isDataArrayTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=hi,this.minFilter=hi,this.wrapR=Kr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1,this.layerUpdates=new Set}addLayerUpdate(e){this.layerUpdates.add(e)}clearLayerUpdates(){this.layerUpdates.clear()}};var Cc=class extends Zn{constructor(e=null,t=1,n=1,i=1){super(null),this.isData3DTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=hi,this.minFilter=hi,this.wrapR=Kr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}};var at=class r{constructor(e,t,n,i,s,a,o,h,l,d,f,v,g,M,_,u){r.prototype.isMatrix4=!0,this.elements=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,h,l,d,f,v,g,M,_,u)}set(e,t,n,i,s,a,o,h,l,d,f,v,g,M,_,u){let m=this.elements;return m[0]=e,m[4]=t,m[8]=n,m[12]=i,m[1]=s,m[5]=a,m[9]=o,m[13]=h,m[2]=l,m[6]=d,m[10]=f,m[14]=v,m[3]=g,m[7]=M,m[11]=_,m[15]=u,this}identity(){return this.set(1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1),this}clone(){return new r().fromArray(this.elements)}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],t[9]=n[9],t[10]=n[10],t[11]=n[11],t[12]=n[12],t[13]=n[13],t[14]=n[14],t[15]=n[15],this}copyPosition(e){let t=this.elements,n=e.elements;return t[12]=n[12],t[13]=n[13],t[14]=n[14],this}setFromMatrix3(e){let t=e.elements;return this.set(t[0],t[3],t[6],0,t[1],t[4],t[7],0,t[2],t[5],t[8],0,0,0,0,1),this}extractBasis(e,t,n){return this.determinant()===0?(e.set(1,0,0),t.set(0,1,0),n.set(0,0,1),this):(e.setFromMatrixColumn(this,0),t.setFromMatrixColumn(this,1),n.setFromMatrixColumn(this,2),this)}makeBasis(e,t,n){return this.set(e.x,t.x,n.x,0,e.y,t.y,n.y,0,e.z,t.z,n.z,0,0,0,0,1),this}extractRotation(e){if(e.determinant()===0)return this.identity();let t=this.elements,n=e.elements,i=1/sa.setFromMatrixColumn(e,0).length(),s=1/sa.setFromMatrixColumn(e,1).length(),a=1/sa.setFromMatrixColumn(e,2).length();return t[0]=n[0]*i,t[1]=n[1]*i,t[2]=n[2]*i,t[3]=0,t[4]=n[4]*s,t[5]=n[5]*s,t[6]=n[6]*s,t[7]=0,t[8]=n[8]*a,t[9]=n[9]*a,t[10]=n[10]*a,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromEuler(e){let t=this.elements,n=e.x,i=e.y,s=e.z,a=Math.cos(n),o=Math.sin(n),h=Math.cos(i),l=Math.sin(i),d=Math.cos(s),f=Math.sin(s);if(e.order==="XYZ"){let v=a*d,g=a*f,M=o*d,_=o*f;t[0]=h*d,t[4]=-h*f,t[8]=l,t[1]=g+M*l,t[5]=v-_*l,t[9]=-o*h,t[2]=_-v*l,t[6]=M+g*l,t[10]=a*h}else if(e.order==="YXZ"){let v=h*d,g=h*f,M=l*d,_=l*f;t[0]=v+_*o,t[4]=M*o-g,t[8]=a*l,t[1]=a*f,t[5]=a*d,t[9]=-o,t[2]=g*o-M,t[6]=_+v*o,t[10]=a*h}else if(e.order==="ZXY"){let v=h*d,g=h*f,M=l*d,_=l*f;t[0]=v-_*o,t[4]=-a*f,t[8]=M+g*o,t[1]=g+M*o,t[5]=a*d,t[9]=_-v*o,t[2]=-a*l,t[6]=o,t[10]=a*h}else if(e.order==="ZYX"){let v=a*d,g=a*f,M=o*d,_=o*f;t[0]=h*d,t[4]=M*l-g,t[8]=v*l+_,t[1]=h*f,t[5]=_*l+v,t[9]=g*l-M,t[2]=-l,t[6]=o*h,t[10]=a*h}else if(e.order==="YZX"){let v=a*h,g=a*l,M=o*h,_=o*l;t[0]=h*d,t[4]=_-v*f,t[8]=M*f+g,t[1]=f,t[5]=a*d,t[9]=-o*d,t[2]=-l*d,t[6]=g*f+M,t[10]=v-_*f}else if(e.order==="XZY"){let v=a*h,g=a*l,M=o*h,_=o*l;t[0]=h*d,t[4]=-f,t[8]=l*d,t[1]=v*f+_,t[5]=a*d,t[9]=g*f-M,t[2]=M*f-g,t[6]=o*d,t[10]=_*f+v}return t[3]=0,t[7]=0,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromQuaternion(e){return this.compose(bg,e,Sg)}lookAt(e,t,n){let i=this.elements;return _i.subVectors(e,t),_i.lengthSq()===0&&(_i.z=1),_i.normalize(),Gr.crossVectors(n,_i),Gr.lengthSq()===0&&(Math.abs(n.z)===1?_i.x+=1e-4:_i.z+=1e-4,_i.normalize(),Gr.crossVectors(n,_i)),Gr.normalize(),Wl.crossVectors(_i,Gr),i[0]=Gr.x,i[4]=Wl.x,i[8]=_i.x,i[1]=Gr.y,i[5]=Wl.y,i[9]=_i.y,i[2]=Gr.z,i[6]=Wl.z,i[10]=_i.z,this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[4],h=n[8],l=n[12],d=n[1],f=n[5],v=n[9],g=n[13],M=n[2],_=n[6],u=n[10],m=n[14],x=n[3],S=n[7],w=n[11],A=n[15],R=i[0],O=i[4],H=i[8],U=i[12],j=i[1],J=i[5],Q=i[9],$=i[13],ie=i[2],ae=i[6],he=i[10],ne=i[14],de=i[3],ye=i[7],ke=i[11],Ee=i[15];return s[0]=a*R+o*j+h*ie+l*de,s[4]=a*O+o*J+h*ae+l*ye,s[8]=a*H+o*Q+h*he+l*ke,s[12]=a*U+o*$+h*ne+l*Ee,s[1]=d*R+f*j+v*ie+g*de,s[5]=d*O+f*J+v*ae+g*ye,s[9]=d*H+f*Q+v*he+g*ke,s[13]=d*U+f*$+v*ne+g*Ee,s[2]=M*R+_*j+u*ie+m*de,s[6]=M*O+_*J+u*ae+m*ye,s[10]=M*H+_*Q+u*he+m*ke,s[14]=M*U+_*$+u*ne+m*Ee,s[3]=x*R+S*j+w*ie+A*de,s[7]=x*O+S*J+w*ae+A*ye,s[11]=x*H+S*Q+w*he+A*ke,s[15]=x*U+S*$+w*ne+A*Ee,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[4]*=e,t[8]*=e,t[12]*=e,t[1]*=e,t[5]*=e,t[9]*=e,t[13]*=e,t[2]*=e,t[6]*=e,t[10]*=e,t[14]*=e,t[3]*=e,t[7]*=e,t[11]*=e,t[15]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[4],i=e[8],s=e[12],a=e[1],o=e[5],h=e[9],l=e[13],d=e[2],f=e[6],v=e[10],g=e[14],M=e[3],_=e[7],u=e[11],m=e[15],x=h*g-l*v,S=o*g-l*f,w=o*v-h*f,A=a*g-l*d,R=a*v-h*d,O=a*f-o*d;return t*(_*x-u*S+m*w)-n*(M*x-u*A+m*R)+i*(M*S-_*A+m*O)-s*(M*w-_*R+u*O)}transpose(){let e=this.elements,t;return t=e[1],e[1]=e[4],e[4]=t,t=e[2],e[2]=e[8],e[8]=t,t=e[6],e[6]=e[9],e[9]=t,t=e[3],e[3]=e[12],e[12]=t,t=e[7],e[7]=e[13],e[13]=t,t=e[11],e[11]=e[14],e[14]=t,this}setPosition(e,t,n){let i=this.elements;return e.isVector3?(i[12]=e.x,i[13]=e.y,i[14]=e.z):(i[12]=e,i[13]=t,i[14]=n),this}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8],f=e[9],v=e[10],g=e[11],M=e[12],_=e[13],u=e[14],m=e[15],x=t*o-n*a,S=t*h-i*a,w=t*l-s*a,A=n*h-i*o,R=n*l-s*o,O=i*l-s*h,H=d*_-f*M,U=d*u-v*M,j=d*m-g*M,J=f*u-v*_,Q=f*m-g*_,$=v*m-g*u,ie=x*$-S*Q+w*J+A*j-R*U+O*H;if(ie===0)return this.set(0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0);let ae=1/ie;return e[0]=(o*$-h*Q+l*J)*ae,e[1]=(i*Q-n*$-s*J)*ae,e[2]=(_*O-u*R+m*A)*ae,e[3]=(v*R-f*O-g*A)*ae,e[4]=(h*j-a*$-l*U)*ae,e[5]=(t*$-i*j+s*U)*ae,e[6]=(u*w-M*O-m*S)*ae,e[7]=(d*O-v*w+g*S)*ae,e[8]=(a*Q-o*j+l*H)*ae,e[9]=(n*j-t*Q-s*H)*ae,e[10]=(M*R-_*w+m*x)*ae,e[11]=(f*w-d*R-g*x)*ae,e[12]=(o*U-a*J-h*H)*ae,e[13]=(t*J-n*U+i*H)*ae,e[14]=(_*S-M*A-u*x)*ae,e[15]=(d*A-f*S+v*x)*ae,this}scale(e){let t=this.elements,n=e.x,i=e.y,s=e.z;return t[0]*=n,t[4]*=i,t[8]*=s,t[1]*=n,t[5]*=i,t[9]*=s,t[2]*=n,t[6]*=i,t[10]*=s,t[3]*=n,t[7]*=i,t[11]*=s,this}getMaxScaleOnAxis(){let e=this.elements,t=e[0]*e[0]+e[1]*e[1]+e[2]*e[2],n=e[4]*e[4]+e[5]*e[5]+e[6]*e[6],i=e[8]*e[8]+e[9]*e[9]+e[10]*e[10];return Math.sqrt(Math.max(t,n,i))}makeTranslation(e,t,n){return e.isVector3?this.set(1,0,0,e.x,0,1,0,e.y,0,0,1,e.z,0,0,0,1):this.set(1,0,0,e,0,1,0,t,0,0,1,n,0,0,0,1),this}makeRotationX(e){let t=Math.cos(e),n=Math.sin(e);return this.set(1,0,0,0,0,t,-n,0,0,n,t,0,0,0,0,1),this}makeRotationY(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,0,n,0,0,1,0,0,-n,0,t,0,0,0,0,1),this}makeRotationZ(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,0,n,t,0,0,0,0,1,0,0,0,0,1),this}makeRotationAxis(e,t){let n=Math.cos(t),i=Math.sin(t),s=1-n,a=e.x,o=e.y,h=e.z,l=s*a,d=s*o;return this.set(l*a+n,l*o-i*h,l*h+i*o,0,l*o+i*h,d*o+n,d*h-i*a,0,l*h-i*o,d*h+i*a,s*h*h+n,0,0,0,0,1),this}makeScale(e,t,n){return this.set(e,0,0,0,0,t,0,0,0,0,n,0,0,0,0,1),this}makeShear(e,t,n,i,s,a){return this.set(1,n,s,0,e,1,a,0,t,i,1,0,0,0,0,1),this}compose(e,t,n){let i=this.elements,s=t._x,a=t._y,o=t._z,h=t._w,l=s+s,d=a+a,f=o+o,v=s*l,g=s*d,M=s*f,_=a*d,u=a*f,m=o*f,x=h*l,S=h*d,w=h*f,A=n.x,R=n.y,O=n.z;return i[0]=(1-(_+m))*A,i[1]=(g+w)*A,i[2]=(M-S)*A,i[3]=0,i[4]=(g-w)*R,i[5]=(1-(v+m))*R,i[6]=(u+x)*R,i[7]=0,i[8]=(M+S)*O,i[9]=(u-x)*O,i[10]=(1-(v+_))*O,i[11]=0,i[12]=e.x,i[13]=e.y,i[14]=e.z,i[15]=1,this}decompose(e,t,n){let i=this.elements;e.x=i[12],e.y=i[13],e.z=i[14];let s=this.determinant();if(s===0)return n.set(1,1,1),t.identity(),this;let a=sa.set(i[0],i[1],i[2]).length(),o=sa.set(i[4],i[5],i[6]).length(),h=sa.set(i[8],i[9],i[10]).length();s<0&&(a=-a),Hi.copy(this);let l=1/a,d=1/o,f=1/h;return Hi.elements[0]*=l,Hi.elements[1]*=l,Hi.elements[2]*=l,Hi.elements[4]*=d,Hi.elements[5]*=d,Hi.elements[6]*=d,Hi.elements[8]*=f,Hi.elements[9]*=f,Hi.elements[10]*=f,t.setFromRotationMatrix(Hi),n.x=a,n.y=o,n.z=h,this}makePerspective(e,t,n,i,s,a,o=2e3,h=!1){let l=this.elements,d=2*s/(t-e),f=2*s/(n-i),v=(t+e)/(t-e),g=(n+i)/(n-i),M,_;if(h)M=s/(a-s),_=a*s/(a-s);else if(o===Lr)M=-(a+s)/(a-s),_=-2*a*s/(a-s);else{if(o!==Ma)throw new Error("THREE.Matrix4.makePerspective(): Invalid coordinate system: "+o);M=-a/(a-s),_=-a*s/(a-s)}return l[0]=d,l[4]=0,l[8]=v,l[12]=0,l[1]=0,l[5]=f,l[9]=g,l[13]=0,l[2]=0,l[6]=0,l[10]=M,l[14]=_,l[3]=0,l[7]=0,l[11]=-1,l[15]=0,this}makeOrthographic(e,t,n,i,s,a,o=2e3,h=!1){let l=this.elements,d=2/(t-e),f=2/(n-i),v=-(t+e)/(t-e),g=-(n+i)/(n-i),M,_;if(h)M=1/(a-s),_=a/(a-s);else if(o===Lr)M=-2/(a-s),_=-(a+s)/(a-s);else{if(o!==Ma)throw new Error("THREE.Matrix4.makeOrthographic(): Invalid coordinate system: "+o);M=-1/(a-s),_=-s/(a-s)}return l[0]=d,l[4]=0,l[8]=0,l[12]=v,l[1]=0,l[5]=f,l[9]=0,l[13]=g,l[2]=0,l[6]=0,l[10]=M,l[14]=_,l[3]=0,l[7]=0,l[11]=0,l[15]=1,this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<16;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<16;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e[t+9]=n[9],e[t+10]=n[10],e[t+11]=n[11],e[t+12]=n[12],e[t+13]=n[13],e[t+14]=n[14],e[t+15]=n[15],e}},sa=new P,Hi=new at,bg=new P(0,0,0),Sg=new P(1,1,1),Gr=new P,Wl=new P,_i=new P,If=new at,Lf=new un,Bn=class r{constructor(e=0,t=0,n=0,i=r.DEFAULT_ORDER){this.isEuler=!0,this._x=e,this._y=t,this._z=n,this._order=i}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get order(){return this._order}set order(e){this._order=e,this._onChangeCallback()}set(e,t,n,i=this._order){return this._x=e,this._y=t,this._z=n,this._order=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._order)}copy(e){return this._x=e._x,this._y=e._y,this._z=e._z,this._order=e._order,this._onChangeCallback(),this}setFromRotationMatrix(e,t=this._order,n=!0){let i=e.elements,s=i[0],a=i[4],o=i[8],h=i[1],l=i[5],d=i[9],f=i[2],v=i[6],g=i[10];switch(t){case"XYZ":this._y=Math.asin(It(o,-1,1)),Math.abs(o)<.9999999?(this._x=Math.atan2(-d,g),this._z=Math.atan2(-a,s)):(this._x=Math.atan2(v,l),this._z=0);break;case"YXZ":this._x=Math.asin(-It(d,-1,1)),Math.abs(d)<.9999999?(this._y=Math.atan2(o,g),this._z=Math.atan2(h,l)):(this._y=Math.atan2(-f,s),this._z=0);break;case"ZXY":this._x=Math.asin(It(v,-1,1)),Math.abs(v)<.9999999?(this._y=Math.atan2(-f,g),this._z=Math.atan2(-a,l)):(this._y=0,this._z=Math.atan2(h,s));break;case"ZYX":this._y=Math.asin(-It(f,-1,1)),Math.abs(f)<.9999999?(this._x=Math.atan2(v,g),this._z=Math.atan2(h,s)):(this._x=0,this._z=Math.atan2(-a,l));break;case"YZX":this._z=Math.asin(It(h,-1,1)),Math.abs(h)<.9999999?(this._x=Math.atan2(-d,l),this._y=Math.atan2(-f,s)):(this._x=0,this._y=Math.atan2(o,g));break;case"XZY":this._z=Math.asin(-It(a,-1,1)),Math.abs(a)<.9999999?(this._x=Math.atan2(v,l),this._y=Math.atan2(o,s)):(this._x=Math.atan2(-d,g),this._y=0);break;default:pt("Euler: .setFromRotationMatrix() encountered an unknown order: "+t)}return this._order=t,n===!0&&this._onChangeCallback(),this}setFromQuaternion(e,t,n){return If.makeRotationFromQuaternion(e),this.setFromRotationMatrix(If,t,n)}setFromVector3(e,t=this._order){return this.set(e.x,e.y,e.z,t)}reorder(e){return Lf.setFromEuler(this),this.setFromQuaternion(Lf,e)}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._order===this._order}fromArray(e){return this._x=e[0],this._y=e[1],this._z=e[2],e[3]!==void 0&&(this._order=e[3]),this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._order,e}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._order}};Bn.DEFAULT_ORDER="XYZ";var wa=class{constructor(){this.mask=1}set(e){this.mask=1<<e>>>0}enable(e){this.mask|=1<<e}enableAll(){this.mask=-1}toggle(e){this.mask^=1<<e}disable(e){this.mask&=~(1<<e)}disableAll(){this.mask=0}test(e){return(this.mask&e.mask)!==0}isEnabled(e){return!!(this.mask&1<<e)}},Eg=0,Df=new P,aa=new un,Tr=new at,jl=new P,Mo=new P,Tg=new P,wg=new un,Uf=new P(1,0,0),Nf=new P(0,1,0),Ff=new P(0,0,1),Of={type:"added"},Ag={type:"removed"},oa={type:"childadded",child:null},wu={type:"childremoved",child:null},bn=class r extends rr{constructor(){super(),this.isObject3D=!0,Object.defineProperty(this,"id",{value:Eg++}),this.uuid=Fs(),this.name="",this.type="Object3D",this.parent=null,this.children=[],this.up=r.DEFAULT_UP.clone();let e=new P,t=new Bn,n=new un,i=new P(1,1,1);t._onChange(function(){n.setFromEuler(t,!1)}),n._onChange(function(){t.setFromQuaternion(n,void 0,!1)}),Object.defineProperties(this,{position:{configurable:!0,enumerable:!0,value:e},rotation:{configurable:!0,enumerable:!0,value:t},quaternion:{configurable:!0,enumerable:!0,value:n},scale:{configurable:!0,enumerable:!0,value:i},modelViewMatrix:{value:new at},normalMatrix:{value:new Pt}}),this.matrix=new at,this.matrixWorld=new at,this.matrixAutoUpdate=r.DEFAULT_MATRIX_AUTO_UPDATE,this.matrixWorldAutoUpdate=r.DEFAULT_MATRIX_WORLD_AUTO_UPDATE,this.matrixWorldNeedsUpdate=!1,this.layers=new wa,this.visible=!0,this.castShadow=!1,this.receiveShadow=!1,this.frustumCulled=!0,this.renderOrder=0,this.animations=[],this.customDepthMaterial=void 0,this.customDistanceMaterial=void 0,this.static=!1,this.userData={},this.pivot=null}onBeforeShadow(){}onAfterShadow(){}onBeforeRender(){}onAfterRender(){}applyMatrix4(e){this.matrixAutoUpdate&&this.updateMatrix(),this.matrix.premultiply(e),this.matrix.decompose(this.position,this.quaternion,this.scale)}applyQuaternion(e){return this.quaternion.premultiply(e),this}setRotationFromAxisAngle(e,t){this.quaternion.setFromAxisAngle(e,t)}setRotationFromEuler(e){this.quaternion.setFromEuler(e,!0)}setRotationFromMatrix(e){this.quaternion.setFromRotationMatrix(e)}setRotationFromQuaternion(e){this.quaternion.copy(e)}rotateOnAxis(e,t){return aa.setFromAxisAngle(e,t),this.quaternion.multiply(aa),this}rotateOnWorldAxis(e,t){return aa.setFromAxisAngle(e,t),this.quaternion.premultiply(aa),this}rotateX(e){return this.rotateOnAxis(Uf,e)}rotateY(e){return this.rotateOnAxis(Nf,e)}rotateZ(e){return this.rotateOnAxis(Ff,e)}translateOnAxis(e,t){return Df.copy(e).applyQuaternion(this.quaternion),this.position.add(Df.multiplyScalar(t)),this}translateX(e){return this.translateOnAxis(Uf,e)}translateY(e){return this.translateOnAxis(Nf,e)}translateZ(e){return this.translateOnAxis(Ff,e)}localToWorld(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(this.matrixWorld)}worldToLocal(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(Tr.copy(this.matrixWorld).invert())}lookAt(e,t,n){e.isVector3?jl.copy(e):jl.set(e,t,n);let i=this.parent;this.updateWorldMatrix(!0,!1),Mo.setFromMatrixPosition(this.matrixWorld),this.isCamera||this.isLight?Tr.lookAt(Mo,jl,this.up):Tr.lookAt(jl,Mo,this.up),this.quaternion.setFromRotationMatrix(Tr),i&&(Tr.extractRotation(i.matrixWorld),aa.setFromRotationMatrix(Tr),this.quaternion.premultiply(aa.invert()))}add(e){if(arguments.length>1){for(let t=0;t<arguments.length;t++)this.add(arguments[t]);return this}return e===this?(_t("Object3D.add: object can't be added as a child of itself.",e),this):(e&&e.isObject3D?(e.removeFromParent(),e.parent=this,this.children.push(e),e.dispatchEvent(Of),oa.child=e,this.dispatchEvent(oa),oa.child=null):_t("Object3D.add: object not an instance of THREE.Object3D.",e),this)}remove(e){if(arguments.length>1){for(let n=0;n<arguments.length;n++)this.remove(arguments[n]);return this}let t=this.children.indexOf(e);return t!==-1&&(e.parent=null,this.children.splice(t,1),e.dispatchEvent(Ag),wu.child=e,this.dispatchEvent(wu),wu.child=null),this}removeFromParent(){let e=this.parent;return e!==null&&e.remove(this),this}clear(){return this.remove(...this.children)}attach(e){return this.updateWorldMatrix(!0,!1),Tr.copy(this.matrixWorld).invert(),e.parent!==null&&(e.parent.updateWorldMatrix(!0,!1),Tr.multiply(e.parent.matrixWorld)),e.applyMatrix4(Tr),e.removeFromParent(),e.parent=this,this.children.push(e),e.updateWorldMatrix(!1,!0),e.dispatchEvent(Of),oa.child=e,this.dispatchEvent(oa),oa.child=null,this}getObjectById(e){return this.getObjectByProperty("id",e)}getObjectByName(e){return this.getObjectByProperty("name",e)}getObjectByProperty(e,t){if(this[e]===t)return this;for(let n=0,i=this.children.length;n<i;n++){let s=this.children[n].getObjectByProperty(e,t);if(s!==void 0)return s}}getObjectsByProperty(e,t,n=[]){this[e]===t&&n.push(this);let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].getObjectsByProperty(e,t,n);return n}getWorldPosition(e){return this.updateWorldMatrix(!0,!1),e.setFromMatrixPosition(this.matrixWorld)}getWorldQuaternion(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(Mo,e,Tg),e}getWorldScale(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(Mo,wg,e),e}getWorldDirection(e){this.updateWorldMatrix(!0,!1);let t=this.matrixWorld.elements;return e.set(t[8],t[9],t[10]).normalize()}raycast(){}traverse(e){e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverse(e)}traverseVisible(e){if(this.visible===!1)return;e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverseVisible(e)}traverseAncestors(e){let t=this.parent;t!==null&&(e(t),t.traverseAncestors(e))}updateMatrix(){this.matrix.compose(this.position,this.quaternion,this.scale);let e=this.pivot;if(e!==null){let t=e.x,n=e.y,i=e.z,s=this.matrix.elements;s[12]+=t-s[0]*t-s[4]*n-s[8]*i,s[13]+=n-s[1]*t-s[5]*n-s[9]*i,s[14]+=i-s[2]*t-s[6]*n-s[10]*i}this.matrixWorldNeedsUpdate=!0}updateMatrixWorld(e){this.matrixAutoUpdate&&this.updateMatrix(),(this.matrixWorldNeedsUpdate||e)&&(this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),this.matrixWorldNeedsUpdate=!1,e=!0);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].updateMatrixWorld(e)}updateWorldMatrix(e,t){let n=this.parent;if(e===!0&&n!==null&&n.updateWorldMatrix(!0,!1),this.matrixAutoUpdate&&this.updateMatrix(),this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),t===!0){let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].updateWorldMatrix(!1,!0)}}toJSON(e){let t=e===void 0||typeof e=="string",n={};t&&(e={geometries:{},materials:{},textures:{},images:{},shapes:{},skeletons:{},animations:{},nodes:{}},n.metadata={version:4.7,type:"Object",generator:"Object3D.toJSON"});let i={};function s(o,h){return o[h.uuid]===void 0&&(o[h.uuid]=h.toJSON(e)),h.uuid}if(i.uuid=this.uuid,i.type=this.type,this.name!==""&&(i.name=this.name),this.castShadow===!0&&(i.castShadow=!0),this.receiveShadow===!0&&(i.receiveShadow=!0),this.visible===!1&&(i.visible=!1),this.frustumCulled===!1&&(i.frustumCulled=!1),this.renderOrder!==0&&(i.renderOrder=this.renderOrder),this.static!==!1&&(i.static=this.static),Object.keys(this.userData).length>0&&(i.userData=this.userData),i.layers=this.layers.mask,i.matrix=this.matrix.toArray(),i.up=this.up.toArray(),this.pivot!==null&&(i.pivot=this.pivot.toArray()),this.matrixAutoUpdate===!1&&(i.matrixAutoUpdate=!1),this.morphTargetDictionary!==void 0&&(i.morphTargetDictionary=Object.assign({},this.morphTargetDictionary)),this.morphTargetInfluences!==void 0&&(i.morphTargetInfluences=this.morphTargetInfluences.slice()),this.isInstancedMesh&&(i.type="InstancedMesh",i.count=this.count,i.instanceMatrix=this.instanceMatrix.toJSON(),this.instanceColor!==null&&(i.instanceColor=this.instanceColor.toJSON())),this.isBatchedMesh&&(i.type="BatchedMesh",i.perObjectFrustumCulled=this.perObjectFrustumCulled,i.sortObjects=this.sortObjects,i.drawRanges=this._drawRanges,i.reservedRanges=this._reservedRanges,i.geometryInfo=this._geometryInfo.map(o=>({...o,boundingBox:o.boundingBox?o.boundingBox.toJSON():void 0,boundingSphere:o.boundingSphere?o.boundingSphere.toJSON():void 0})),i.instanceInfo=this._instanceInfo.map(o=>({...o})),i.availableInstanceIds=this._availableInstanceIds.slice(),i.availableGeometryIds=this._availableGeometryIds.slice(),i.nextIndexStart=this._nextIndexStart,i.nextVertexStart=this._nextVertexStart,i.geometryCount=this._geometryCount,i.maxInstanceCount=this._maxInstanceCount,i.maxVertexCount=this._maxVertexCount,i.maxIndexCount=this._maxIndexCount,i.geometryInitialized=this._geometryInitialized,i.matricesTexture=this._matricesTexture.toJSON(e),i.indirectTexture=this._indirectTexture.toJSON(e),this._colorsTexture!==null&&(i.colorsTexture=this._colorsTexture.toJSON(e)),this.boundingSphere!==null&&(i.boundingSphere=this.boundingSphere.toJSON()),this.boundingBox!==null&&(i.boundingBox=this.boundingBox.toJSON())),this.isScene)this.background&&(this.background.isColor?i.background=this.background.toJSON():this.background.isTexture&&(i.background=this.background.toJSON(e).uuid)),this.environment&&this.environment.isTexture&&this.environment.isRenderTargetTexture!==!0&&(i.environment=this.environment.toJSON(e).uuid);else if(this.isMesh||this.isLine||this.isPoints){i.geometry=s(e.geometries,this.geometry);let o=this.geometry.parameters;if(o!==void 0&&o.shapes!==void 0){let h=o.shapes;if(Array.isArray(h))for(let l=0,d=h.length;l<d;l++){let f=h[l];s(e.shapes,f)}else s(e.shapes,h)}}if(this.isSkinnedMesh&&(i.bindMode=this.bindMode,i.bindMatrix=this.bindMatrix.toArray(),this.skeleton!==void 0&&(s(e.skeletons,this.skeleton),i.skeleton=this.skeleton.uuid)),this.material!==void 0)if(Array.isArray(this.material)){let o=[];for(let h=0,l=this.material.length;h<l;h++)o.push(s(e.materials,this.material[h]));i.material=o}else i.material=s(e.materials,this.material);if(this.children.length>0){i.children=[];for(let o=0;o<this.children.length;o++)i.children.push(this.children[o].toJSON(e).object)}if(this.animations.length>0){i.animations=[];for(let o=0;o<this.animations.length;o++){let h=this.animations[o];i.animations.push(s(e.animations,h))}}if(t){let o=a(e.geometries),h=a(e.materials),l=a(e.textures),d=a(e.images),f=a(e.shapes),v=a(e.skeletons),g=a(e.animations),M=a(e.nodes);o.length>0&&(n.geometries=o),h.length>0&&(n.materials=h),l.length>0&&(n.textures=l),d.length>0&&(n.images=d),f.length>0&&(n.shapes=f),v.length>0&&(n.skeletons=v),g.length>0&&(n.animations=g),M.length>0&&(n.nodes=M)}return n.object=i,n;function a(o){let h=[];for(let l in o){let d=o[l];delete d.metadata,h.push(d)}return h}}clone(e){return new this.constructor().copy(this,e)}copy(e,t=!0){if(this.name=e.name,this.up.copy(e.up),this.position.copy(e.position),this.rotation.order=e.rotation.order,this.quaternion.copy(e.quaternion),this.scale.copy(e.scale),e.pivot!==null&&(this.pivot=e.pivot.clone()),this.matrix.copy(e.matrix),this.matrixWorld.copy(e.matrixWorld),this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrixWorldAutoUpdate=e.matrixWorldAutoUpdate,this.matrixWorldNeedsUpdate=e.matrixWorldNeedsUpdate,this.layers.mask=e.layers.mask,this.visible=e.visible,this.castShadow=e.castShadow,this.receiveShadow=e.receiveShadow,this.frustumCulled=e.frustumCulled,this.renderOrder=e.renderOrder,this.static=e.static,this.animations=e.animations.slice(),this.userData=JSON.parse(JSON.stringify(e.userData)),t===!0)for(let n=0;n<e.children.length;n++){let i=e.children[n];this.add(i.clone())}return this}};bn.DEFAULT_UP=new P(0,1,0),bn.DEFAULT_MATRIX_AUTO_UPDATE=!0,bn.DEFAULT_MATRIX_WORLD_AUTO_UPDATE=!0;var An=class extends bn{constructor(){super(),this.isGroup=!0,this.type="Group"}},Cg={type:"move"},Aa=class{constructor(){this._targetRay=null,this._grip=null,this._hand=null}getHandSpace(){return this._hand===null&&(this._hand=new An,this._hand.matrixAutoUpdate=!1,this._hand.visible=!1,this._hand.joints={},this._hand.inputState={pinching:!1}),this._hand}getTargetRaySpace(){return this._targetRay===null&&(this._targetRay=new An,this._targetRay.matrixAutoUpdate=!1,this._targetRay.visible=!1,this._targetRay.hasLinearVelocity=!1,this._targetRay.linearVelocity=new P,this._targetRay.hasAngularVelocity=!1,this._targetRay.angularVelocity=new P),this._targetRay}getGripSpace(){return this._grip===null&&(this._grip=new An,this._grip.matrixAutoUpdate=!1,this._grip.visible=!1,this._grip.hasLinearVelocity=!1,this._grip.linearVelocity=new P,this._grip.hasAngularVelocity=!1,this._grip.angularVelocity=new P),this._grip}dispatchEvent(e){return this._targetRay!==null&&this._targetRay.dispatchEvent(e),this._grip!==null&&this._grip.dispatchEvent(e),this._hand!==null&&this._hand.dispatchEvent(e),this}connect(e){if(e&&e.hand){let t=this._hand;if(t)for(let n of e.hand.values())this._getHandJoint(t,n)}return this.dispatchEvent({type:"connected",data:e}),this}disconnect(e){return this.dispatchEvent({type:"disconnected",data:e}),this._targetRay!==null&&(this._targetRay.visible=!1),this._grip!==null&&(this._grip.visible=!1),this._hand!==null&&(this._hand.visible=!1),this}update(e,t,n){let i=null,s=null,a=null,o=this._targetRay,h=this._grip,l=this._hand;if(e&&t.session.visibilityState!=="visible-blurred"){if(l&&e.hand){a=!0;for(let _ of e.hand.values()){let u=t.getJointPose(_,n),m=this._getHandJoint(l,_);u!==null&&(m.matrix.fromArray(u.transform.matrix),m.matrix.decompose(m.position,m.rotation,m.scale),m.matrixWorldNeedsUpdate=!0,m.jointRadius=u.radius),m.visible=u!==null}let d=l.joints["index-finger-tip"],f=l.joints["thumb-tip"],v=d.position.distanceTo(f.position),g=.02,M=.005;l.inputState.pinching&&v>g+M?(l.inputState.pinching=!1,this.dispatchEvent({type:"pinchend",handedness:e.handedness,target:this})):!l.inputState.pinching&&v<=g-M&&(l.inputState.pinching=!0,this.dispatchEvent({type:"pinchstart",handedness:e.handedness,target:this}))}else h!==null&&e.gripSpace&&(s=t.getPose(e.gripSpace,n),s!==null&&(h.matrix.fromArray(s.transform.matrix),h.matrix.decompose(h.position,h.rotation,h.scale),h.matrixWorldNeedsUpdate=!0,s.linearVelocity?(h.hasLinearVelocity=!0,h.linearVelocity.copy(s.linearVelocity)):h.hasLinearVelocity=!1,s.angularVelocity?(h.hasAngularVelocity=!0,h.angularVelocity.copy(s.angularVelocity)):h.hasAngularVelocity=!1));o!==null&&(i=t.getPose(e.targetRaySpace,n),i===null&&s!==null&&(i=s),i!==null&&(o.matrix.fromArray(i.transform.matrix),o.matrix.decompose(o.position,o.rotation,o.scale),o.matrixWorldNeedsUpdate=!0,i.linearVelocity?(o.hasLinearVelocity=!0,o.linearVelocity.copy(i.linearVelocity)):o.hasLinearVelocity=!1,i.angularVelocity?(o.hasAngularVelocity=!0,o.angularVelocity.copy(i.angularVelocity)):o.hasAngularVelocity=!1,this.dispatchEvent(Cg)))}return o!==null&&(o.visible=i!==null),h!==null&&(h.visible=s!==null),l!==null&&(l.visible=a!==null),this}_getHandJoint(e,t){if(e.joints[t.jointName]===void 0){let n=new An;n.matrixAutoUpdate=!1,n.visible=!1,e.joints[t.jointName]=n,e.add(n)}return e.joints[t.jointName]}},Jm={aliceblue:15792383,antiquewhite:16444375,aqua:65535,aquamarine:8388564,azure:15794175,beige:16119260,bisque:16770244,black:0,blanchedalmond:16772045,blue:255,blueviolet:9055202,brown:10824234,burlywood:14596231,cadetblue:6266528,chartreuse:8388352,chocolate:13789470,coral:16744272,cornflowerblue:6591981,cornsilk:16775388,crimson:14423100,cyan:65535,darkblue:139,darkcyan:35723,darkgoldenrod:12092939,darkgray:11119017,darkgreen:25600,darkgrey:11119017,darkkhaki:12433259,darkmagenta:9109643,darkolivegreen:5597999,darkorange:16747520,darkorchid:10040012,darkred:9109504,darksalmon:15308410,darkseagreen:9419919,darkslateblue:4734347,darkslategray:3100495,darkslategrey:3100495,darkturquoise:52945,darkviolet:9699539,deeppink:16716947,deepskyblue:49151,dimgray:6908265,dimgrey:6908265,dodgerblue:2003199,firebrick:11674146,floralwhite:16775920,forestgreen:2263842,fuchsia:16711935,gainsboro:14474460,ghostwhite:16316671,gold:16766720,goldenrod:14329120,gray:8421504,green:32768,greenyellow:11403055,grey:8421504,honeydew:15794160,hotpink:16738740,indianred:13458524,indigo:4915330,ivory:16777200,khaki:15787660,lavender:15132410,lavenderblush:16773365,lawngreen:8190976,lemonchiffon:16775885,lightblue:11393254,lightcoral:15761536,lightcyan:14745599,lightgoldenrodyellow:16448210,lightgray:13882323,lightgreen:9498256,lightgrey:13882323,lightpink:16758465,lightsalmon:16752762,lightseagreen:2142890,lightskyblue:8900346,lightslategray:7833753,lightslategrey:7833753,lightsteelblue:11584734,lightyellow:16777184,lime:65280,limegreen:3329330,linen:16445670,magenta:16711935,maroon:8388608,mediumaquamarine:6737322,mediumblue:205,mediumorchid:12211667,mediumpurple:9662683,mediumseagreen:3978097,mediumslateblue:8087790,mediumspringgreen:64154,mediumturquoise:4772300,mediumvioletred:13047173,midnightblue:1644912,mintcream:16121850,mistyrose:16770273,moccasin:16770229,navajowhite:16768685,navy:128,oldlace:16643558,olive:8421376,olivedrab:7048739,orange:16753920,orangered:16729344,orchid:14315734,palegoldenrod:15657130,palegreen:10025880,paleturquoise:11529966,palevioletred:14381203,papayawhip:16773077,peachpuff:16767673,peru:13468991,pink:16761035,plum:14524637,powderblue:11591910,purple:8388736,rebeccapurple:6697881,red:16711680,rosybrown:12357519,royalblue:4286945,saddlebrown:9127187,salmon:16416882,sandybrown:16032864,seagreen:3050327,seashell:16774638,sienna:10506797,silver:12632256,skyblue:8900331,slateblue:6970061,slategray:7372944,slategrey:7372944,snow:16775930,springgreen:65407,steelblue:4620980,tan:13808780,teal:32896,thistle:14204888,tomato:16737095,turquoise:4251856,violet:15631086,wheat:16113331,white:16777215,whitesmoke:16119285,yellow:16776960,yellowgreen:10145074},Wr={h:0,s:0,l:0},Xl={h:0,s:0,l:0};function Au(r,e,t){return t<0&&(t+=1),t>1&&(t-=1),t<1/6?r+6*(e-r)*t:t<.5?e:t<2/3?r+6*(e-r)*(2/3-t):r}var Ze=class{constructor(e,t,n){return this.isColor=!0,this.r=1,this.g=1,this.b=1,this.set(e,t,n)}set(e,t,n){if(t===void 0&&n===void 0){let i=e;i&&i.isColor?this.copy(i):typeof i=="number"?this.setHex(i):typeof i=="string"&&this.setStyle(i)}else this.setRGB(e,t,n);return this}setScalar(e){return this.r=e,this.g=e,this.b=e,this}setHex(e,t=wn){return e=Math.floor(e),this.r=(e>>16&255)/255,this.g=(e>>8&255)/255,this.b=(255&e)/255,Gt.colorSpaceToWorking(this,t),this}setRGB(e,t,n,i=Gt.workingColorSpace){return this.r=e,this.g=t,this.b=n,Gt.colorSpaceToWorking(this,i),this}setHSL(e,t,n,i=Gt.workingColorSpace){if(e=td(e,1),t=It(t,0,1),n=It(n,0,1),t===0)this.r=this.g=this.b=n;else{let s=n<=.5?n*(1+t):n+t-n*t,a=2*n-s;this.r=Au(a,s,e+1/3),this.g=Au(a,s,e),this.b=Au(a,s,e-1/3)}return Gt.colorSpaceToWorking(this,i),this}setStyle(e,t=wn){function n(s){s!==void 0&&parseFloat(s)<1&&pt("Color: Alpha component of "+e+" will be ignored.")}let i;if(i=/^(\w+)\(([^\)]*)\)/.exec(e)){let s,a=i[1],o=i[2];switch(a){case"rgb":case"rgba":if(s=/^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(255,parseInt(s[1],10))/255,Math.min(255,parseInt(s[2],10))/255,Math.min(255,parseInt(s[3],10))/255,t);if(s=/^\s*(\d+)\%\s*,\s*(\d+)\%\s*,\s*(\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(100,parseInt(s[1],10))/100,Math.min(100,parseInt(s[2],10))/100,Math.min(100,parseInt(s[3],10))/100,t);break;case"hsl":case"hsla":if(s=/^\s*(\d*\.?\d+)\s*,\s*(\d*\.?\d+)\%\s*,\s*(\d*\.?\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setHSL(parseFloat(s[1])/360,parseFloat(s[2])/100,parseFloat(s[3])/100,t);break;default:pt("Color: Unknown color model "+e)}}else if(i=/^\#([A-Fa-f\d]+)$/.exec(e)){let s=i[1],a=s.length;if(a===3)return this.setRGB(parseInt(s.charAt(0),16)/15,parseInt(s.charAt(1),16)/15,parseInt(s.charAt(2),16)/15,t);if(a===6)return this.setHex(parseInt(s,16),t);pt("Color: Invalid hex color "+e)}else if(e&&e.length>0)return this.setColorName(e,t);return this}setColorName(e,t=wn){let n=Jm[e.toLowerCase()];return n!==void 0?this.setHex(n,t):pt("Color: Unknown color "+e),this}clone(){return new this.constructor(this.r,this.g,this.b)}copy(e){return this.r=e.r,this.g=e.g,this.b=e.b,this}copySRGBToLinear(e){return this.r=Ir(e.r),this.g=Ir(e.g),this.b=Ir(e.b),this}copyLinearToSRGB(e){return this.r=xa(e.r),this.g=xa(e.g),this.b=xa(e.b),this}convertSRGBToLinear(){return this.copySRGBToLinear(this),this}convertLinearToSRGB(){return this.copyLinearToSRGB(this),this}getHex(e=wn){return Gt.workingToColorSpace(Yn.copy(this),e),65536*Math.round(It(255*Yn.r,0,255))+256*Math.round(It(255*Yn.g,0,255))+Math.round(It(255*Yn.b,0,255))}getHexString(e=wn){return("000000"+this.getHex(e).toString(16)).slice(-6)}getHSL(e,t=Gt.workingColorSpace){Gt.workingToColorSpace(Yn.copy(this),t);let n=Yn.r,i=Yn.g,s=Yn.b,a=Math.max(n,i,s),o=Math.min(n,i,s),h,l,d=(o+a)/2;if(o===a)h=0,l=0;else{let f=a-o;switch(l=d<=.5?f/(a+o):f/(2-a-o),a){case n:h=(i-s)/f+(i<s?6:0);break;case i:h=(s-n)/f+2;break;case s:h=(n-i)/f+4}h/=6}return e.h=h,e.s=l,e.l=d,e}getRGB(e,t=Gt.workingColorSpace){return Gt.workingToColorSpace(Yn.copy(this),t),e.r=Yn.r,e.g=Yn.g,e.b=Yn.b,e}getStyle(e=wn){Gt.workingToColorSpace(Yn.copy(this),e);let t=Yn.r,n=Yn.g,i=Yn.b;return e!==wn?`color(${e} ${t.toFixed(3)} ${n.toFixed(3)} ${i.toFixed(3)})`:`rgb(${Math.round(255*t)},${Math.round(255*n)},${Math.round(255*i)})`}offsetHSL(e,t,n){return this.getHSL(Wr),this.setHSL(Wr.h+e,Wr.s+t,Wr.l+n)}add(e){return this.r+=e.r,this.g+=e.g,this.b+=e.b,this}addColors(e,t){return this.r=e.r+t.r,this.g=e.g+t.g,this.b=e.b+t.b,this}addScalar(e){return this.r+=e,this.g+=e,this.b+=e,this}sub(e){return this.r=Math.max(0,this.r-e.r),this.g=Math.max(0,this.g-e.g),this.b=Math.max(0,this.b-e.b),this}multiply(e){return this.r*=e.r,this.g*=e.g,this.b*=e.b,this}multiplyScalar(e){return this.r*=e,this.g*=e,this.b*=e,this}lerp(e,t){return this.r+=(e.r-this.r)*t,this.g+=(e.g-this.g)*t,this.b+=(e.b-this.b)*t,this}lerpColors(e,t,n){return this.r=e.r+(t.r-e.r)*n,this.g=e.g+(t.g-e.g)*n,this.b=e.b+(t.b-e.b)*n,this}lerpHSL(e,t){this.getHSL(Wr),e.getHSL(Xl);let n=Ro(Wr.h,Xl.h,t),i=Ro(Wr.s,Xl.s,t),s=Ro(Wr.l,Xl.l,t);return this.setHSL(n,i,s),this}setFromVector3(e){return this.r=e.x,this.g=e.y,this.b=e.z,this}applyMatrix3(e){let t=this.r,n=this.g,i=this.b,s=e.elements;return this.r=s[0]*t+s[3]*n+s[6]*i,this.g=s[1]*t+s[4]*n+s[7]*i,this.b=s[2]*t+s[5]*n+s[8]*i,this}equals(e){return e.r===this.r&&e.g===this.g&&e.b===this.b}fromArray(e,t=0){return this.r=e[t],this.g=e[t+1],this.b=e[t+2],this}toArray(e=[],t=0){return e[t]=this.r,e[t+1]=this.g,e[t+2]=this.b,e}fromBufferAttribute(e,t){return this.r=e.getX(t),this.g=e.getY(t),this.b=e.getZ(t),this}toJSON(){return this.getHex()}*[Symbol.iterator](){yield this.r,yield this.g,yield this.b}},Yn=new Ze;Ze.NAMES=Jm;var Fo=class r{constructor(e,t=1,n=1e3){this.isFog=!0,this.name="",this.color=new Ze(e),this.near=t,this.far=n}clone(){return new r(this.color,this.near,this.far)}toJSON(){return{type:"Fog",name:this.name,color:this.color.getHex(),near:this.near,far:this.far}}},Wi=class extends bn{constructor(){super(),this.isScene=!0,this.type="Scene",this.background=null,this.environment=null,this.fog=null,this.backgroundBlurriness=0,this.backgroundIntensity=1,this.backgroundRotation=new Bn,this.environmentIntensity=1,this.environmentRotation=new Bn,this.overrideMaterial=null,typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}copy(e,t){return super.copy(e,t),e.background!==null&&(this.background=e.background.clone()),e.environment!==null&&(this.environment=e.environment.clone()),e.fog!==null&&(this.fog=e.fog.clone()),this.backgroundBlurriness=e.backgroundBlurriness,this.backgroundIntensity=e.backgroundIntensity,this.backgroundRotation.copy(e.backgroundRotation),this.environmentIntensity=e.environmentIntensity,this.environmentRotation.copy(e.environmentRotation),e.overrideMaterial!==null&&(this.overrideMaterial=e.overrideMaterial.clone()),this.matrixAutoUpdate=e.matrixAutoUpdate,this}toJSON(e){let t=super.toJSON(e);return this.fog!==null&&(t.object.fog=this.fog.toJSON()),this.backgroundBlurriness>0&&(t.object.backgroundBlurriness=this.backgroundBlurriness),this.backgroundIntensity!==1&&(t.object.backgroundIntensity=this.backgroundIntensity),t.object.backgroundRotation=this.backgroundRotation.toArray(),this.environmentIntensity!==1&&(t.object.environmentIntensity=this.environmentIntensity),t.object.environmentRotation=this.environmentRotation.toArray(),t}},Vi=new P,wr=new P,Cu=new P,Ar=new P,la=new P,ca=new P,Bf=new P,Ru=new P,Pu=new P,Iu=new P,Lu=new sn,Du=new sn,Uu=new sn,Pr=class r{constructor(e=new P,t=new P,n=new P){this.a=e,this.b=t,this.c=n}static getNormal(e,t,n,i){i.subVectors(n,t),Vi.subVectors(e,t),i.cross(Vi);let s=i.lengthSq();return s>0?i.multiplyScalar(1/Math.sqrt(s)):i.set(0,0,0)}static getBarycoord(e,t,n,i,s){Vi.subVectors(i,t),wr.subVectors(n,t),Cu.subVectors(e,t);let a=Vi.dot(Vi),o=Vi.dot(wr),h=Vi.dot(Cu),l=wr.dot(wr),d=wr.dot(Cu),f=a*l-o*o;if(f===0)return s.set(0,0,0),null;let v=1/f,g=(l*h-o*d)*v,M=(a*d-o*h)*v;return s.set(1-g-M,M,g)}static containsPoint(e,t,n,i){return this.getBarycoord(e,t,n,i,Ar)!==null&&Ar.x>=0&&Ar.y>=0&&Ar.x+Ar.y<=1}static getInterpolation(e,t,n,i,s,a,o,h){return this.getBarycoord(e,t,n,i,Ar)===null?(h.x=0,h.y=0,"z"in h&&(h.z=0),"w"in h&&(h.w=0),null):(h.setScalar(0),h.addScaledVector(s,Ar.x),h.addScaledVector(a,Ar.y),h.addScaledVector(o,Ar.z),h)}static getInterpolatedAttribute(e,t,n,i,s,a){return Lu.setScalar(0),Du.setScalar(0),Uu.setScalar(0),Lu.fromBufferAttribute(e,t),Du.fromBufferAttribute(e,n),Uu.fromBufferAttribute(e,i),a.setScalar(0),a.addScaledVector(Lu,s.x),a.addScaledVector(Du,s.y),a.addScaledVector(Uu,s.z),a}static isFrontFacing(e,t,n,i){return Vi.subVectors(n,t),wr.subVectors(e,t),Vi.cross(wr).dot(i)<0}set(e,t,n){return this.a.copy(e),this.b.copy(t),this.c.copy(n),this}setFromPointsAndIndices(e,t,n,i){return this.a.copy(e[t]),this.b.copy(e[n]),this.c.copy(e[i]),this}setFromAttributeAndIndices(e,t,n,i){return this.a.fromBufferAttribute(e,t),this.b.fromBufferAttribute(e,n),this.c.fromBufferAttribute(e,i),this}clone(){return new this.constructor().copy(this)}copy(e){return this.a.copy(e.a),this.b.copy(e.b),this.c.copy(e.c),this}getArea(){return Vi.subVectors(this.c,this.b),wr.subVectors(this.a,this.b),.5*Vi.cross(wr).length()}getMidpoint(e){return e.addVectors(this.a,this.b).add(this.c).multiplyScalar(1/3)}getNormal(e){return r.getNormal(this.a,this.b,this.c,e)}getPlane(e){return e.setFromCoplanarPoints(this.a,this.b,this.c)}getBarycoord(e,t){return r.getBarycoord(e,this.a,this.b,this.c,t)}getInterpolation(e,t,n,i,s){return r.getInterpolation(e,this.a,this.b,this.c,t,n,i,s)}containsPoint(e){return r.containsPoint(e,this.a,this.b,this.c)}isFrontFacing(e){return r.isFrontFacing(this.a,this.b,this.c,e)}intersectsBox(e){return e.intersectsTriangle(this)}closestPointToPoint(e,t){let n=this.a,i=this.b,s=this.c,a,o;la.subVectors(i,n),ca.subVectors(s,n),Ru.subVectors(e,n);let h=la.dot(Ru),l=ca.dot(Ru);if(h<=0&&l<=0)return t.copy(n);Pu.subVectors(e,i);let d=la.dot(Pu),f=ca.dot(Pu);if(d>=0&&f<=d)return t.copy(i);let v=h*f-d*l;if(v<=0&&h>=0&&d<=0)return a=h/(h-d),t.copy(n).addScaledVector(la,a);Iu.subVectors(e,s);let g=la.dot(Iu),M=ca.dot(Iu);if(M>=0&&g<=M)return t.copy(s);let _=g*l-h*M;if(_<=0&&l>=0&&M<=0)return o=l/(l-M),t.copy(n).addScaledVector(ca,o);let u=d*M-g*f;if(u<=0&&f-d>=0&&g-M>=0)return Bf.subVectors(s,i),o=(f-d)/(f-d+(g-M)),t.copy(i).addScaledVector(Bf,o);let m=1/(u+_+v);return a=_*m,o=v*m,t.copy(n).addScaledVector(la,a).addScaledVector(ca,o)}equals(e){return e.a.equals(this.a)&&e.b.equals(this.b)&&e.c.equals(this.c)}},Sn=class{constructor(e=new P(1/0,1/0,1/0),t=new P(-1/0,-1/0,-1/0)){this.isBox3=!0,this.min=e,this.max=t}set(e,t){return this.min.copy(e),this.max.copy(t),this}setFromArray(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t+=3)this.expandByPoint(Gi.fromArray(e,t));return this}setFromBufferAttribute(e){this.makeEmpty();for(let t=0,n=e.count;t<n;t++)this.expandByPoint(Gi.fromBufferAttribute(e,t));return this}setFromPoints(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t++)this.expandByPoint(e[t]);return this}setFromCenterAndSize(e,t){let n=Gi.copy(t).multiplyScalar(.5);return this.min.copy(e).sub(n),this.max.copy(e).add(n),this}setFromObject(e,t=!1){return this.makeEmpty(),this.expandByObject(e,t)}clone(){return new this.constructor().copy(this)}copy(e){return this.min.copy(e.min),this.max.copy(e.max),this}makeEmpty(){return this.min.x=this.min.y=this.min.z=1/0,this.max.x=this.max.y=this.max.z=-1/0,this}isEmpty(){return this.max.x<this.min.x||this.max.y<this.min.y||this.max.z<this.min.z}getCenter(e){return this.isEmpty()?e.set(0,0,0):e.addVectors(this.min,this.max).multiplyScalar(.5)}getSize(e){return this.isEmpty()?e.set(0,0,0):e.subVectors(this.max,this.min)}expandByPoint(e){return this.min.min(e),this.max.max(e),this}expandByVector(e){return this.min.sub(e),this.max.add(e),this}expandByScalar(e){return this.min.addScalar(-e),this.max.addScalar(e),this}expandByObject(e,t=!1){e.updateWorldMatrix(!1,!1);let n=e.geometry;if(n!==void 0){let s=n.getAttribute("position");if(t===!0&&s!==void 0&&e.isInstancedMesh!==!0)for(let a=0,o=s.count;a<o;a++)e.isMesh===!0?e.getVertexPosition(a,Gi):Gi.fromBufferAttribute(s,a),Gi.applyMatrix4(e.matrixWorld),this.expandByPoint(Gi);else e.boundingBox!==void 0?(e.boundingBox===null&&e.computeBoundingBox(),ql.copy(e.boundingBox)):(n.boundingBox===null&&n.computeBoundingBox(),ql.copy(n.boundingBox)),ql.applyMatrix4(e.matrixWorld),this.union(ql)}let i=e.children;for(let s=0,a=i.length;s<a;s++)this.expandByObject(i[s],t);return this}containsPoint(e){return e.x>=this.min.x&&e.x<=this.max.x&&e.y>=this.min.y&&e.y<=this.max.y&&e.z>=this.min.z&&e.z<=this.max.z}containsBox(e){return this.min.x<=e.min.x&&e.max.x<=this.max.x&&this.min.y<=e.min.y&&e.max.y<=this.max.y&&this.min.z<=e.min.z&&e.max.z<=this.max.z}getParameter(e,t){return t.set((e.x-this.min.x)/(this.max.x-this.min.x),(e.y-this.min.y)/(this.max.y-this.min.y),(e.z-this.min.z)/(this.max.z-this.min.z))}intersectsBox(e){return e.max.x>=this.min.x&&e.min.x<=this.max.x&&e.max.y>=this.min.y&&e.min.y<=this.max.y&&e.max.z>=this.min.z&&e.min.z<=this.max.z}intersectsSphere(e){return this.clampPoint(e.center,Gi),Gi.distanceToSquared(e.center)<=e.radius*e.radius}intersectsPlane(e){let t,n;return e.normal.x>0?(t=e.normal.x*this.min.x,n=e.normal.x*this.max.x):(t=e.normal.x*this.max.x,n=e.normal.x*this.min.x),e.normal.y>0?(t+=e.normal.y*this.min.y,n+=e.normal.y*this.max.y):(t+=e.normal.y*this.max.y,n+=e.normal.y*this.min.y),e.normal.z>0?(t+=e.normal.z*this.min.z,n+=e.normal.z*this.max.z):(t+=e.normal.z*this.max.z,n+=e.normal.z*this.min.z),t<=-e.constant&&n>=-e.constant}intersectsTriangle(e){if(this.isEmpty())return!1;this.getCenter(bo),Yl.subVectors(this.max,bo),ha.subVectors(e.a,bo),ua.subVectors(e.b,bo),da.subVectors(e.c,bo),jr.subVectors(ua,ha),Xr.subVectors(da,ua),vs.subVectors(ha,da);let t=[0,-jr.z,jr.y,0,-Xr.z,Xr.y,0,-vs.z,vs.y,jr.z,0,-jr.x,Xr.z,0,-Xr.x,vs.z,0,-vs.x,-jr.y,jr.x,0,-Xr.y,Xr.x,0,-vs.y,vs.x,0];return!!Nu(t,ha,ua,da,Yl)&&(t=[1,0,0,0,1,0,0,0,1],!!Nu(t,ha,ua,da,Yl)&&(Zl.crossVectors(jr,Xr),t=[Zl.x,Zl.y,Zl.z],Nu(t,ha,ua,da,Yl)))}clampPoint(e,t){return t.copy(e).clamp(this.min,this.max)}distanceToPoint(e){return this.clampPoint(e,Gi).distanceTo(e)}getBoundingSphere(e){return this.isEmpty()?e.makeEmpty():(this.getCenter(e.center),e.radius=.5*this.getSize(Gi).length()),e}intersect(e){return this.min.max(e.min),this.max.min(e.max),this.isEmpty()&&this.makeEmpty(),this}union(e){return this.min.min(e.min),this.max.max(e.max),this}applyMatrix4(e){return this.isEmpty()||(Cr[0].set(this.min.x,this.min.y,this.min.z).applyMatrix4(e),Cr[1].set(this.min.x,this.min.y,this.max.z).applyMatrix4(e),Cr[2].set(this.min.x,this.max.y,this.min.z).applyMatrix4(e),Cr[3].set(this.min.x,this.max.y,this.max.z).applyMatrix4(e),Cr[4].set(this.max.x,this.min.y,this.min.z).applyMatrix4(e),Cr[5].set(this.max.x,this.min.y,this.max.z).applyMatrix4(e),Cr[6].set(this.max.x,this.max.y,this.min.z).applyMatrix4(e),Cr[7].set(this.max.x,this.max.y,this.max.z).applyMatrix4(e),this.setFromPoints(Cr)),this}translate(e){return this.min.add(e),this.max.add(e),this}equals(e){return e.min.equals(this.min)&&e.max.equals(this.max)}toJSON(){return{min:this.min.toArray(),max:this.max.toArray()}}fromJSON(e){return this.min.fromArray(e.min),this.max.fromArray(e.max),this}},Cr=[new P,new P,new P,new P,new P,new P,new P,new P],Gi=new P,ql=new Sn,ha=new P,ua=new P,da=new P,jr=new P,Xr=new P,vs=new P,bo=new P,Yl=new P,Zl=new P,_s=new P;function Nu(r,e,t,n,i){for(let s=0,a=r.length-3;s<=a;s+=3){_s.fromArray(r,s);let o=i.x*Math.abs(_s.x)+i.y*Math.abs(_s.y)+i.z*Math.abs(_s.z),h=e.dot(_s),l=t.dot(_s),d=n.dot(_s);if(Math.max(-Math.max(h,l,d),Math.min(h,l,d))>o)return!1}return!0}var e_=Rg();function Rg(){let r=new ArrayBuffer(4),e=new Float32Array(r),t=new Uint32Array(r),n=new Uint32Array(512),i=new Uint32Array(512);for(let h=0;h<256;++h){let l=h-127;l<-27?(n[h]=0,n[256|h]=32768,i[h]=24,i[256|h]=24):l<-14?(n[h]=1024>>-l-14,n[256|h]=1024>>-l-14|32768,i[h]=-l-1,i[256|h]=-l-1):l<=15?(n[h]=l+15<<10,n[256|h]=l+15<<10|32768,i[h]=13,i[256|h]=13):l<128?(n[h]=31744,n[256|h]=64512,i[h]=24,i[256|h]=24):(n[h]=31744,n[256|h]=64512,i[h]=13,i[256|h]=13)}let s=new Uint32Array(2048),a=new Uint32Array(64),o=new Uint32Array(64);for(let h=1;h<1024;++h){let l=h<<13,d=0;for(;!(8388608&l);)l<<=1,d-=8388608;l&=-8388609,d+=947912704,s[h]=l|d}for(let h=1024;h<2048;++h)s[h]=939524096+(h-1024<<13);for(let h=1;h<31;++h)a[h]=h<<23;a[31]=1199570944,a[32]=2147483648;for(let h=33;h<63;++h)a[h]=2147483648+(h-32<<23);a[63]=3347054592;for(let h=1;h<64;++h)h!==32&&(o[h]=1024);return{floatView:e,uint32View:t,baseTable:n,shiftTable:i,mantissaTable:s,exponentTable:a,offsetTable:o}}var Tn=new P,Jl=new Oe,Pg=0,an=class{constructor(e,t,n=!1){if(Array.isArray(e))throw new TypeError("THREE.BufferAttribute: array should be a Typed Array.");this.isBufferAttribute=!0,Object.defineProperty(this,"id",{value:Pg++}),this.name="",this.array=e,this.itemSize=t,this.count=e!==void 0?e.length/t:0,this.normalized=n,this.usage=ed,this.updateRanges=[],this.gpuType=Fi,this.version=0}onUploadCallback(){}set needsUpdate(e){e===!0&&this.version++}setUsage(e){return this.usage=e,this}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}copy(e){return this.name=e.name,this.array=new e.array.constructor(e.array),this.itemSize=e.itemSize,this.count=e.count,this.normalized=e.normalized,this.usage=e.usage,this.gpuType=e.gpuType,this}copyAt(e,t,n){e*=this.itemSize,n*=t.itemSize;for(let i=0,s=this.itemSize;i<s;i++)this.array[e+i]=t.array[n+i];return this}copyArray(e){return this.array.set(e),this}applyMatrix3(e){if(this.itemSize===2)for(let t=0,n=this.count;t<n;t++)Jl.fromBufferAttribute(this,t),Jl.applyMatrix3(e),this.setXY(t,Jl.x,Jl.y);else if(this.itemSize===3)for(let t=0,n=this.count;t<n;t++)Tn.fromBufferAttribute(this,t),Tn.applyMatrix3(e),this.setXYZ(t,Tn.x,Tn.y,Tn.z);return this}applyMatrix4(e){for(let t=0,n=this.count;t<n;t++)Tn.fromBufferAttribute(this,t),Tn.applyMatrix4(e),this.setXYZ(t,Tn.x,Tn.y,Tn.z);return this}applyNormalMatrix(e){for(let t=0,n=this.count;t<n;t++)Tn.fromBufferAttribute(this,t),Tn.applyNormalMatrix(e),this.setXYZ(t,Tn.x,Tn.y,Tn.z);return this}transformDirection(e){for(let t=0,n=this.count;t<n;t++)Tn.fromBufferAttribute(this,t),Tn.transformDirection(e),this.setXYZ(t,Tn.x,Tn.y,Tn.z);return this}set(e,t=0){return this.array.set(e,t),this}getComponent(e,t){let n=this.array[e*this.itemSize+t];return this.normalized&&(n=va(n,this.array)),n}setComponent(e,t,n){return this.normalized&&(n=ri(n,this.array)),this.array[e*this.itemSize+t]=n,this}getX(e){let t=this.array[e*this.itemSize];return this.normalized&&(t=va(t,this.array)),t}setX(e,t){return this.normalized&&(t=ri(t,this.array)),this.array[e*this.itemSize]=t,this}getY(e){let t=this.array[e*this.itemSize+1];return this.normalized&&(t=va(t,this.array)),t}setY(e,t){return this.normalized&&(t=ri(t,this.array)),this.array[e*this.itemSize+1]=t,this}getZ(e){let t=this.array[e*this.itemSize+2];return this.normalized&&(t=va(t,this.array)),t}setZ(e,t){return this.normalized&&(t=ri(t,this.array)),this.array[e*this.itemSize+2]=t,this}getW(e){let t=this.array[e*this.itemSize+3];return this.normalized&&(t=va(t,this.array)),t}setW(e,t){return this.normalized&&(t=ri(t,this.array)),this.array[e*this.itemSize+3]=t,this}setXY(e,t,n){return e*=this.itemSize,this.normalized&&(t=ri(t,this.array),n=ri(n,this.array)),this.array[e+0]=t,this.array[e+1]=n,this}setXYZ(e,t,n,i){return e*=this.itemSize,this.normalized&&(t=ri(t,this.array),n=ri(n,this.array),i=ri(i,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this}setXYZW(e,t,n,i,s){return e*=this.itemSize,this.normalized&&(t=ri(t,this.array),n=ri(n,this.array),i=ri(i,this.array),s=ri(s,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this.array[e+3]=s,this}onUpload(e){return this.onUploadCallback=e,this}clone(){return new this.constructor(this.array,this.itemSize).copy(this)}toJSON(){let e={itemSize:this.itemSize,type:this.array.constructor.name,array:Array.from(this.array),normalized:this.normalized};return this.name!==""&&(e.name=this.name),this.usage!==ed&&(e.usage=this.usage),e}};var Oo=class extends an{constructor(e,t,n){super(new Uint16Array(e),t,n)}};var Bo=class extends an{constructor(e,t,n){super(new Uint32Array(e),t,n)}};var tt=class extends an{constructor(e,t,n){super(new Float32Array(e),t,n)}},Ig=new Sn,So=new P,Fu=new P,Ni=class{constructor(e=new P,t=-1){this.isSphere=!0,this.center=e,this.radius=t}set(e,t){return this.center.copy(e),this.radius=t,this}setFromPoints(e,t){let n=this.center;t!==void 0?n.copy(t):Ig.setFromPoints(e).getCenter(n);let i=0;for(let s=0,a=e.length;s<a;s++)i=Math.max(i,n.distanceToSquared(e[s]));return this.radius=Math.sqrt(i),this}copy(e){return this.center.copy(e.center),this.radius=e.radius,this}isEmpty(){return this.radius<0}makeEmpty(){return this.center.set(0,0,0),this.radius=-1,this}containsPoint(e){return e.distanceToSquared(this.center)<=this.radius*this.radius}distanceToPoint(e){return e.distanceTo(this.center)-this.radius}intersectsSphere(e){let t=this.radius+e.radius;return e.center.distanceToSquared(this.center)<=t*t}intersectsBox(e){return e.intersectsSphere(this)}intersectsPlane(e){return Math.abs(e.distanceToPoint(this.center))<=this.radius}clampPoint(e,t){let n=this.center.distanceToSquared(e);return t.copy(e),n>this.radius*this.radius&&(t.sub(this.center).normalize(),t.multiplyScalar(this.radius).add(this.center)),t}getBoundingBox(e){return this.isEmpty()?(e.makeEmpty(),e):(e.set(this.center,this.center),e.expandByScalar(this.radius),e)}applyMatrix4(e){return this.center.applyMatrix4(e),this.radius=this.radius*e.getMaxScaleOnAxis(),this}translate(e){return this.center.add(e),this}expandByPoint(e){if(this.isEmpty())return this.center.copy(e),this.radius=0,this;So.subVectors(e,this.center);let t=So.lengthSq();if(t>this.radius*this.radius){let n=Math.sqrt(t),i=.5*(n-this.radius);this.center.addScaledVector(So,i/n),this.radius+=i}return this}union(e){return e.isEmpty()?this:this.isEmpty()?(this.copy(e),this):(this.center.equals(e.center)===!0?this.radius=Math.max(this.radius,e.radius):(Fu.subVectors(e.center,this.center).setLength(e.radius),this.expandByPoint(So.copy(e.center).add(Fu)),this.expandByPoint(So.copy(e.center).sub(Fu))),this)}equals(e){return e.center.equals(this.center)&&e.radius===this.radius}clone(){return new this.constructor().copy(this)}toJSON(){return{radius:this.radius,center:this.center.toArray()}}fromJSON(e){return this.radius=e.radius,this.center.fromArray(e.center),this}},Lg=0,Ui=new at,Ou=new bn,pa=new P,xi=new Sn,Eo=new Sn,On=new P,Lt=class r extends rr{constructor(){super(),this.isBufferGeometry=!0,Object.defineProperty(this,"id",{value:Lg++}),this.uuid=Fs(),this.name="",this.type="BufferGeometry",this.index=null,this.indirect=null,this.indirectOffset=0,this.attributes={},this.morphAttributes={},this.morphTargetsRelative=!1,this.groups=[],this.boundingBox=null,this.boundingSphere=null,this.drawRange={start:0,count:1/0},this.userData={}}getIndex(){return this.index}setIndex(e){return Array.isArray(e)?this.index=new(function(t){for(let n=t.length-1;n>=0;--n)if(t[n]>=65535)return!0;return!1}(e)?Bo:Oo)(e,1):this.index=e,this}setIndirect(e,t=0){return this.indirect=e,this.indirectOffset=t,this}getIndirect(){return this.indirect}getAttribute(e){return this.attributes[e]}setAttribute(e,t){return this.attributes[e]=t,this}deleteAttribute(e){return delete this.attributes[e],this}hasAttribute(e){return this.attributes[e]!==void 0}addGroup(e,t,n=0){this.groups.push({start:e,count:t,materialIndex:n})}clearGroups(){this.groups=[]}setDrawRange(e,t){this.drawRange.start=e,this.drawRange.count=t}applyMatrix4(e){let t=this.attributes.position;t!==void 0&&(t.applyMatrix4(e),t.needsUpdate=!0);let n=this.attributes.normal;if(n!==void 0){let s=new Pt().getNormalMatrix(e);n.applyNormalMatrix(s),n.needsUpdate=!0}let i=this.attributes.tangent;return i!==void 0&&(i.transformDirection(e),i.needsUpdate=!0),this.boundingBox!==null&&this.computeBoundingBox(),this.boundingSphere!==null&&this.computeBoundingSphere(),this}applyQuaternion(e){return Ui.makeRotationFromQuaternion(e),this.applyMatrix4(Ui),this}rotateX(e){return Ui.makeRotationX(e),this.applyMatrix4(Ui),this}rotateY(e){return Ui.makeRotationY(e),this.applyMatrix4(Ui),this}rotateZ(e){return Ui.makeRotationZ(e),this.applyMatrix4(Ui),this}translate(e,t,n){return Ui.makeTranslation(e,t,n),this.applyMatrix4(Ui),this}scale(e,t,n){return Ui.makeScale(e,t,n),this.applyMatrix4(Ui),this}lookAt(e){return Ou.lookAt(e),Ou.updateMatrix(),this.applyMatrix4(Ou.matrix),this}center(){return this.computeBoundingBox(),this.boundingBox.getCenter(pa).negate(),this.translate(pa.x,pa.y,pa.z),this}setFromPoints(e){let t=this.getAttribute("position");if(t===void 0){let n=[];for(let i=0,s=e.length;i<s;i++){let a=e[i];n.push(a.x,a.y,a.z||0)}this.setAttribute("position",new tt(n,3))}else{let n=Math.min(e.length,t.count);for(let i=0;i<n;i++){let s=e[i];t.setXYZ(i,s.x,s.y,s.z||0)}e.length>t.count&&pt("BufferGeometry: Buffer size too small for points data. Use .dispose() and create a new geometry."),t.needsUpdate=!0}return this}computeBoundingBox(){this.boundingBox===null&&(this.boundingBox=new Sn);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return _t("BufferGeometry.computeBoundingBox(): GLBufferAttribute requires a manual bounding box.",this),void this.boundingBox.set(new P(-1/0,-1/0,-1/0),new P(1/0,1/0,1/0));if(e!==void 0){if(this.boundingBox.setFromBufferAttribute(e),t)for(let n=0,i=t.length;n<i;n++){let s=t[n];xi.setFromBufferAttribute(s),this.morphTargetsRelative?(On.addVectors(this.boundingBox.min,xi.min),this.boundingBox.expandByPoint(On),On.addVectors(this.boundingBox.max,xi.max),this.boundingBox.expandByPoint(On)):(this.boundingBox.expandByPoint(xi.min),this.boundingBox.expandByPoint(xi.max))}}else this.boundingBox.makeEmpty();(isNaN(this.boundingBox.min.x)||isNaN(this.boundingBox.min.y)||isNaN(this.boundingBox.min.z))&&_t('BufferGeometry.computeBoundingBox(): Computed min/max have NaN values. The "position" attribute is likely to have NaN values.',this)}computeBoundingSphere(){this.boundingSphere===null&&(this.boundingSphere=new Ni);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return _t("BufferGeometry.computeBoundingSphere(): GLBufferAttribute requires a manual bounding sphere.",this),void this.boundingSphere.set(new P,1/0);if(e){let n=this.boundingSphere.center;if(xi.setFromBufferAttribute(e),t)for(let s=0,a=t.length;s<a;s++){let o=t[s];Eo.setFromBufferAttribute(o),this.morphTargetsRelative?(On.addVectors(xi.min,Eo.min),xi.expandByPoint(On),On.addVectors(xi.max,Eo.max),xi.expandByPoint(On)):(xi.expandByPoint(Eo.min),xi.expandByPoint(Eo.max))}xi.getCenter(n);let i=0;for(let s=0,a=e.count;s<a;s++)On.fromBufferAttribute(e,s),i=Math.max(i,n.distanceToSquared(On));if(t)for(let s=0,a=t.length;s<a;s++){let o=t[s],h=this.morphTargetsRelative;for(let l=0,d=o.count;l<d;l++)On.fromBufferAttribute(o,l),h&&(pa.fromBufferAttribute(e,l),On.add(pa)),i=Math.max(i,n.distanceToSquared(On))}this.boundingSphere.radius=Math.sqrt(i),isNaN(this.boundingSphere.radius)&&_t('BufferGeometry.computeBoundingSphere(): Computed radius is NaN. The "position" attribute is likely to have NaN values.',this)}}computeTangents(){let e=this.index,t=this.attributes;if(e===null||t.position===void 0||t.normal===void 0||t.uv===void 0)return void _t("BufferGeometry: .computeTangents() failed. Missing required attributes (index, position, normal or uv)");let n=t.position,i=t.normal,s=t.uv;this.hasAttribute("tangent")===!1&&this.setAttribute("tangent",new an(new Float32Array(4*n.count),4));let a=this.getAttribute("tangent"),o=[],h=[];for(let H=0;H<n.count;H++)o[H]=new P,h[H]=new P;let l=new P,d=new P,f=new P,v=new Oe,g=new Oe,M=new Oe,_=new P,u=new P;function m(H,U,j){l.fromBufferAttribute(n,H),d.fromBufferAttribute(n,U),f.fromBufferAttribute(n,j),v.fromBufferAttribute(s,H),g.fromBufferAttribute(s,U),M.fromBufferAttribute(s,j),d.sub(l),f.sub(l),g.sub(v),M.sub(v);let J=1/(g.x*M.y-M.x*g.y);isFinite(J)&&(_.copy(d).multiplyScalar(M.y).addScaledVector(f,-g.y).multiplyScalar(J),u.copy(f).multiplyScalar(g.x).addScaledVector(d,-M.x).multiplyScalar(J),o[H].add(_),o[U].add(_),o[j].add(_),h[H].add(u),h[U].add(u),h[j].add(u))}let x=this.groups;x.length===0&&(x=[{start:0,count:e.count}]);for(let H=0,U=x.length;H<U;++H){let j=x[H],J=j.start;for(let Q=J,$=J+j.count;Q<$;Q+=3)m(e.getX(Q+0),e.getX(Q+1),e.getX(Q+2))}let S=new P,w=new P,A=new P,R=new P;function O(H){A.fromBufferAttribute(i,H),R.copy(A);let U=o[H];S.copy(U),S.sub(A.multiplyScalar(A.dot(U))).normalize(),w.crossVectors(R,U);let j=w.dot(h[H])<0?-1:1;a.setXYZW(H,S.x,S.y,S.z,j)}for(let H=0,U=x.length;H<U;++H){let j=x[H],J=j.start;for(let Q=J,$=J+j.count;Q<$;Q+=3)O(e.getX(Q+0)),O(e.getX(Q+1)),O(e.getX(Q+2))}}computeVertexNormals(){let e=this.index,t=this.getAttribute("position");if(t!==void 0){let n=this.getAttribute("normal");if(n===void 0)n=new an(new Float32Array(3*t.count),3),this.setAttribute("normal",n);else for(let v=0,g=n.count;v<g;v++)n.setXYZ(v,0,0,0);let i=new P,s=new P,a=new P,o=new P,h=new P,l=new P,d=new P,f=new P;if(e)for(let v=0,g=e.count;v<g;v+=3){let M=e.getX(v+0),_=e.getX(v+1),u=e.getX(v+2);i.fromBufferAttribute(t,M),s.fromBufferAttribute(t,_),a.fromBufferAttribute(t,u),d.subVectors(a,s),f.subVectors(i,s),d.cross(f),o.fromBufferAttribute(n,M),h.fromBufferAttribute(n,_),l.fromBufferAttribute(n,u),o.add(d),h.add(d),l.add(d),n.setXYZ(M,o.x,o.y,o.z),n.setXYZ(_,h.x,h.y,h.z),n.setXYZ(u,l.x,l.y,l.z)}else for(let v=0,g=t.count;v<g;v+=3)i.fromBufferAttribute(t,v+0),s.fromBufferAttribute(t,v+1),a.fromBufferAttribute(t,v+2),d.subVectors(a,s),f.subVectors(i,s),d.cross(f),n.setXYZ(v+0,d.x,d.y,d.z),n.setXYZ(v+1,d.x,d.y,d.z),n.setXYZ(v+2,d.x,d.y,d.z);this.normalizeNormals(),n.needsUpdate=!0}}normalizeNormals(){let e=this.attributes.normal;for(let t=0,n=e.count;t<n;t++)On.fromBufferAttribute(e,t),On.normalize(),e.setXYZ(t,On.x,On.y,On.z)}toNonIndexed(){function e(o,h){let l=o.array,d=o.itemSize,f=o.normalized,v=new l.constructor(h.length*d),g=0,M=0;for(let _=0,u=h.length;_<u;_++){g=o.isInterleavedBufferAttribute?h[_]*o.data.stride+o.offset:h[_]*d;for(let m=0;m<d;m++)v[M++]=l[g++]}return new an(v,d,f)}if(this.index===null)return pt("BufferGeometry.toNonIndexed(): BufferGeometry is already non-indexed."),this;let t=new r,n=this.index.array,i=this.attributes;for(let o in i){let h=e(i[o],n);t.setAttribute(o,h)}let s=this.morphAttributes;for(let o in s){let h=[],l=s[o];for(let d=0,f=l.length;d<f;d++){let v=e(l[d],n);h.push(v)}t.morphAttributes[o]=h}t.morphTargetsRelative=this.morphTargetsRelative;let a=this.groups;for(let o=0,h=a.length;o<h;o++){let l=a[o];t.addGroup(l.start,l.count,l.materialIndex)}return t}toJSON(){let e={metadata:{version:4.7,type:"BufferGeometry",generator:"BufferGeometry.toJSON"}};if(e.uuid=this.uuid,e.type=this.type,this.name!==""&&(e.name=this.name),Object.keys(this.userData).length>0&&(e.userData=this.userData),this.parameters!==void 0){let h=this.parameters;for(let l in h)h[l]!==void 0&&(e[l]=h[l]);return e}e.data={attributes:{}};let t=this.index;t!==null&&(e.data.index={type:t.array.constructor.name,array:Array.prototype.slice.call(t.array)});let n=this.attributes;for(let h in n){let l=n[h];e.data.attributes[h]=l.toJSON(e.data)}let i={},s=!1;for(let h in this.morphAttributes){let l=this.morphAttributes[h],d=[];for(let f=0,v=l.length;f<v;f++){let g=l[f];d.push(g.toJSON(e.data))}d.length>0&&(i[h]=d,s=!0)}s&&(e.data.morphAttributes=i,e.data.morphTargetsRelative=this.morphTargetsRelative);let a=this.groups;a.length>0&&(e.data.groups=JSON.parse(JSON.stringify(a)));let o=this.boundingSphere;return o!==null&&(e.data.boundingSphere=o.toJSON()),e}clone(){return new this.constructor().copy(this)}copy(e){this.index=null,this.attributes={},this.morphAttributes={},this.groups=[],this.boundingBox=null,this.boundingSphere=null;let t={};this.name=e.name;let n=e.index;n!==null&&this.setIndex(n.clone());let i=e.attributes;for(let l in i){let d=i[l];this.setAttribute(l,d.clone(t))}let s=e.morphAttributes;for(let l in s){let d=[],f=s[l];for(let v=0,g=f.length;v<g;v++)d.push(f[v].clone(t));this.morphAttributes[l]=d}this.morphTargetsRelative=e.morphTargetsRelative;let a=e.groups;for(let l=0,d=a.length;l<d;l++){let f=a[l];this.addGroup(f.start,f.count,f.materialIndex)}let o=e.boundingBox;o!==null&&(this.boundingBox=o.clone());let h=e.boundingSphere;return h!==null&&(this.boundingSphere=h.clone()),this.drawRange.start=e.drawRange.start,this.drawRange.count=e.drawRange.count,this.userData=e.userData,this}dispose(){this.dispatchEvent({type:"dispose"})}};var t_=new P;var Dg=0,ji=class extends rr{constructor(){super(),this.isMaterial=!0,Object.defineProperty(this,"id",{value:Dg++}),this.uuid=Fs(),this.name="",this.type="Material",this.blending=1,this.side=0,this.vertexColors=!1,this.opacity=1,this.transparent=!1,this.alphaHash=!1,this.blendSrc=204,this.blendDst=205,this.blendEquation=100,this.blendSrcAlpha=null,this.blendDstAlpha=null,this.blendEquationAlpha=null,this.blendColor=new Ze(0,0,0),this.blendAlpha=0,this.depthFunc=3,this.depthTest=!0,this.depthWrite=!0,this.stencilWriteMask=255,this.stencilFunc=519,this.stencilRef=0,this.stencilFuncMask=255,this.stencilFail=Ms,this.stencilZFail=Ms,this.stencilZPass=Ms,this.stencilWrite=!1,this.clippingPlanes=null,this.clipIntersection=!1,this.clipShadows=!1,this.shadowSide=null,this.colorWrite=!0,this.precision=null,this.polygonOffset=!1,this.polygonOffsetFactor=0,this.polygonOffsetUnits=0,this.dithering=!1,this.alphaToCoverage=!1,this.premultipliedAlpha=!1,this.forceSinglePass=!1,this.allowOverride=!0,this.visible=!0,this.toneMapped=!0,this.userData={},this.version=0,this._alphaTest=0}get alphaTest(){return this._alphaTest}set alphaTest(e){this._alphaTest>0!=e>0&&this.version++,this._alphaTest=e}onBeforeRender(){}onBeforeCompile(){}customProgramCacheKey(){return this.onBeforeCompile.toString()}setValues(e){if(e!==void 0)for(let t in e){let n=e[t];if(n===void 0){pt(`Material: parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&i.isColor?i.set(n):i&&i.isVector3&&n&&n.isVector3?i.copy(n):this[t]=n:pt(`Material: '${t}' is not a property of THREE.${this.type}.`)}}toJSON(e){let t=e===void 0||typeof e=="string";t&&(e={textures:{},images:{}});let n={metadata:{version:4.7,type:"Material",generator:"Material.toJSON"}};function i(s){let a=[];for(let o in s){let h=s[o];delete h.metadata,a.push(h)}return a}if(n.uuid=this.uuid,n.type=this.type,this.name!==""&&(n.name=this.name),this.color&&this.color.isColor&&(n.color=this.color.getHex()),this.roughness!==void 0&&(n.roughness=this.roughness),this.metalness!==void 0&&(n.metalness=this.metalness),this.sheen!==void 0&&(n.sheen=this.sheen),this.sheenColor&&this.sheenColor.isColor&&(n.sheenColor=this.sheenColor.getHex()),this.sheenRoughness!==void 0&&(n.sheenRoughness=this.sheenRoughness),this.emissive&&this.emissive.isColor&&(n.emissive=this.emissive.getHex()),this.emissiveIntensity!==void 0&&this.emissiveIntensity!==1&&(n.emissiveIntensity=this.emissiveIntensity),this.specular&&this.specular.isColor&&(n.specular=this.specular.getHex()),this.specularIntensity!==void 0&&(n.specularIntensity=this.specularIntensity),this.specularColor&&this.specularColor.isColor&&(n.specularColor=this.specularColor.getHex()),this.shininess!==void 0&&(n.shininess=this.shininess),this.clearcoat!==void 0&&(n.clearcoat=this.clearcoat),this.clearcoatRoughness!==void 0&&(n.clearcoatRoughness=this.clearcoatRoughness),this.clearcoatMap&&this.clearcoatMap.isTexture&&(n.clearcoatMap=this.clearcoatMap.toJSON(e).uuid),this.clearcoatRoughnessMap&&this.clearcoatRoughnessMap.isTexture&&(n.clearcoatRoughnessMap=this.clearcoatRoughnessMap.toJSON(e).uuid),this.clearcoatNormalMap&&this.clearcoatNormalMap.isTexture&&(n.clearcoatNormalMap=this.clearcoatNormalMap.toJSON(e).uuid,n.clearcoatNormalScale=this.clearcoatNormalScale.toArray()),this.sheenColorMap&&this.sheenColorMap.isTexture&&(n.sheenColorMap=this.sheenColorMap.toJSON(e).uuid),this.sheenRoughnessMap&&this.sheenRoughnessMap.isTexture&&(n.sheenRoughnessMap=this.sheenRoughnessMap.toJSON(e).uuid),this.dispersion!==void 0&&(n.dispersion=this.dispersion),this.iridescence!==void 0&&(n.iridescence=this.iridescence),this.iridescenceIOR!==void 0&&(n.iridescenceIOR=this.iridescenceIOR),this.iridescenceThicknessRange!==void 0&&(n.iridescenceThicknessRange=this.iridescenceThicknessRange),this.iridescenceMap&&this.iridescenceMap.isTexture&&(n.iridescenceMap=this.iridescenceMap.toJSON(e).uuid),this.iridescenceThicknessMap&&this.iridescenceThicknessMap.isTexture&&(n.iridescenceThicknessMap=this.iridescenceThicknessMap.toJSON(e).uuid),this.anisotropy!==void 0&&(n.anisotropy=this.anisotropy),this.anisotropyRotation!==void 0&&(n.anisotropyRotation=this.anisotropyRotation),this.anisotropyMap&&this.anisotropyMap.isTexture&&(n.anisotropyMap=this.anisotropyMap.toJSON(e).uuid),this.map&&this.map.isTexture&&(n.map=this.map.toJSON(e).uuid),this.matcap&&this.matcap.isTexture&&(n.matcap=this.matcap.toJSON(e).uuid),this.alphaMap&&this.alphaMap.isTexture&&(n.alphaMap=this.alphaMap.toJSON(e).uuid),this.lightMap&&this.lightMap.isTexture&&(n.lightMap=this.lightMap.toJSON(e).uuid,n.lightMapIntensity=this.lightMapIntensity),this.aoMap&&this.aoMap.isTexture&&(n.aoMap=this.aoMap.toJSON(e).uuid,n.aoMapIntensity=this.aoMapIntensity),this.bumpMap&&this.bumpMap.isTexture&&(n.bumpMap=this.bumpMap.toJSON(e).uuid,n.bumpScale=this.bumpScale),this.normalMap&&this.normalMap.isTexture&&(n.normalMap=this.normalMap.toJSON(e).uuid,n.normalMapType=this.normalMapType,n.normalScale=this.normalScale.toArray()),this.displacementMap&&this.displacementMap.isTexture&&(n.displacementMap=this.displacementMap.toJSON(e).uuid,n.displacementScale=this.displacementScale,n.displacementBias=this.displacementBias),this.roughnessMap&&this.roughnessMap.isTexture&&(n.roughnessMap=this.roughnessMap.toJSON(e).uuid),this.metalnessMap&&this.metalnessMap.isTexture&&(n.metalnessMap=this.metalnessMap.toJSON(e).uuid),this.emissiveMap&&this.emissiveMap.isTexture&&(n.emissiveMap=this.emissiveMap.toJSON(e).uuid),this.specularMap&&this.specularMap.isTexture&&(n.specularMap=this.specularMap.toJSON(e).uuid),this.specularIntensityMap&&this.specularIntensityMap.isTexture&&(n.specularIntensityMap=this.specularIntensityMap.toJSON(e).uuid),this.specularColorMap&&this.specularColorMap.isTexture&&(n.specularColorMap=this.specularColorMap.toJSON(e).uuid),this.envMap&&this.envMap.isTexture&&(n.envMap=this.envMap.toJSON(e).uuid,this.combine!==void 0&&(n.combine=this.combine)),this.envMapRotation!==void 0&&(n.envMapRotation=this.envMapRotation.toArray()),this.envMapIntensity!==void 0&&(n.envMapIntensity=this.envMapIntensity),this.reflectivity!==void 0&&(n.reflectivity=this.reflectivity),this.refractionRatio!==void 0&&(n.refractionRatio=this.refractionRatio),this.gradientMap&&this.gradientMap.isTexture&&(n.gradientMap=this.gradientMap.toJSON(e).uuid),this.transmission!==void 0&&(n.transmission=this.transmission),this.transmissionMap&&this.transmissionMap.isTexture&&(n.transmissionMap=this.transmissionMap.toJSON(e).uuid),this.thickness!==void 0&&(n.thickness=this.thickness),this.thicknessMap&&this.thicknessMap.isTexture&&(n.thicknessMap=this.thicknessMap.toJSON(e).uuid),this.attenuationDistance!==void 0&&this.attenuationDistance!==1/0&&(n.attenuationDistance=this.attenuationDistance),this.attenuationColor!==void 0&&(n.attenuationColor=this.attenuationColor.getHex()),this.size!==void 0&&(n.size=this.size),this.shadowSide!==null&&(n.shadowSide=this.shadowSide),this.sizeAttenuation!==void 0&&(n.sizeAttenuation=this.sizeAttenuation),this.blending!==1&&(n.blending=this.blending),this.side!==0&&(n.side=this.side),this.vertexColors===!0&&(n.vertexColors=!0),this.opacity<1&&(n.opacity=this.opacity),this.transparent===!0&&(n.transparent=!0),this.blendSrc!==204&&(n.blendSrc=this.blendSrc),this.blendDst!==205&&(n.blendDst=this.blendDst),this.blendEquation!==100&&(n.blendEquation=this.blendEquation),this.blendSrcAlpha!==null&&(n.blendSrcAlpha=this.blendSrcAlpha),this.blendDstAlpha!==null&&(n.blendDstAlpha=this.blendDstAlpha),this.blendEquationAlpha!==null&&(n.blendEquationAlpha=this.blendEquationAlpha),this.blendColor&&this.blendColor.isColor&&(n.blendColor=this.blendColor.getHex()),this.blendAlpha!==0&&(n.blendAlpha=this.blendAlpha),this.depthFunc!==3&&(n.depthFunc=this.depthFunc),this.depthTest===!1&&(n.depthTest=this.depthTest),this.depthWrite===!1&&(n.depthWrite=this.depthWrite),this.colorWrite===!1&&(n.colorWrite=this.colorWrite),this.stencilWriteMask!==255&&(n.stencilWriteMask=this.stencilWriteMask),this.stencilFunc!==519&&(n.stencilFunc=this.stencilFunc),this.stencilRef!==0&&(n.stencilRef=this.stencilRef),this.stencilFuncMask!==255&&(n.stencilFuncMask=this.stencilFuncMask),this.stencilFail!==Ms&&(n.stencilFail=this.stencilFail),this.stencilZFail!==Ms&&(n.stencilZFail=this.stencilZFail),this.stencilZPass!==Ms&&(n.stencilZPass=this.stencilZPass),this.stencilWrite===!0&&(n.stencilWrite=this.stencilWrite),this.rotation!==void 0&&this.rotation!==0&&(n.rotation=this.rotation),this.polygonOffset===!0&&(n.polygonOffset=!0),this.polygonOffsetFactor!==0&&(n.polygonOffsetFactor=this.polygonOffsetFactor),this.polygonOffsetUnits!==0&&(n.polygonOffsetUnits=this.polygonOffsetUnits),this.linewidth!==void 0&&this.linewidth!==1&&(n.linewidth=this.linewidth),this.dashSize!==void 0&&(n.dashSize=this.dashSize),this.gapSize!==void 0&&(n.gapSize=this.gapSize),this.scale!==void 0&&(n.scale=this.scale),this.dithering===!0&&(n.dithering=!0),this.alphaTest>0&&(n.alphaTest=this.alphaTest),this.alphaHash===!0&&(n.alphaHash=!0),this.alphaToCoverage===!0&&(n.alphaToCoverage=!0),this.premultipliedAlpha===!0&&(n.premultipliedAlpha=!0),this.forceSinglePass===!0&&(n.forceSinglePass=!0),this.allowOverride===!1&&(n.allowOverride=!1),this.wireframe===!0&&(n.wireframe=!0),this.wireframeLinewidth>1&&(n.wireframeLinewidth=this.wireframeLinewidth),this.wireframeLinecap!=="round"&&(n.wireframeLinecap=this.wireframeLinecap),this.wireframeLinejoin!=="round"&&(n.wireframeLinejoin=this.wireframeLinejoin),this.flatShading===!0&&(n.flatShading=!0),this.visible===!1&&(n.visible=!1),this.toneMapped===!1&&(n.toneMapped=!1),this.fog===!1&&(n.fog=!1),Object.keys(this.userData).length>0&&(n.userData=this.userData),t){let s=i(e.textures),a=i(e.images);s.length>0&&(n.textures=s),a.length>0&&(n.images=a)}return n}clone(){return new this.constructor().copy(this)}copy(e){this.name=e.name,this.blending=e.blending,this.side=e.side,this.vertexColors=e.vertexColors,this.opacity=e.opacity,this.transparent=e.transparent,this.blendSrc=e.blendSrc,this.blendDst=e.blendDst,this.blendEquation=e.blendEquation,this.blendSrcAlpha=e.blendSrcAlpha,this.blendDstAlpha=e.blendDstAlpha,this.blendEquationAlpha=e.blendEquationAlpha,this.blendColor.copy(e.blendColor),this.blendAlpha=e.blendAlpha,this.depthFunc=e.depthFunc,this.depthTest=e.depthTest,this.depthWrite=e.depthWrite,this.stencilWriteMask=e.stencilWriteMask,this.stencilFunc=e.stencilFunc,this.stencilRef=e.stencilRef,this.stencilFuncMask=e.stencilFuncMask,this.stencilFail=e.stencilFail,this.stencilZFail=e.stencilZFail,this.stencilZPass=e.stencilZPass,this.stencilWrite=e.stencilWrite;let t=e.clippingPlanes,n=null;if(t!==null){let i=t.length;n=new Array(i);for(let s=0;s!==i;++s)n[s]=t[s].clone()}return this.clippingPlanes=n,this.clipIntersection=e.clipIntersection,this.clipShadows=e.clipShadows,this.shadowSide=e.shadowSide,this.colorWrite=e.colorWrite,this.precision=e.precision,this.polygonOffset=e.polygonOffset,this.polygonOffsetFactor=e.polygonOffsetFactor,this.polygonOffsetUnits=e.polygonOffsetUnits,this.dithering=e.dithering,this.alphaTest=e.alphaTest,this.alphaHash=e.alphaHash,this.alphaToCoverage=e.alphaToCoverage,this.premultipliedAlpha=e.premultipliedAlpha,this.forceSinglePass=e.forceSinglePass,this.allowOverride=e.allowOverride,this.visible=e.visible,this.toneMapped=e.toneMapped,this.userData=JSON.parse(JSON.stringify(e.userData)),this}dispose(){this.dispatchEvent({type:"dispose"})}set needsUpdate(e){e===!0&&this.version++}};var n_=new P,i_=new P,r_=new P,s_=new Oe,a_=new Oe,o_=new at,l_=new P,c_=new P,h_=new P,u_=new Oe,d_=new Oe,p_=new Oe;var f_=new P,m_=new P;var Rr=new P,Bu=new P,Kl=new P,qr=new P,zu=new P,$l=new P,ku=new P,sr=class{constructor(e=new P,t=new P(0,0,-1)){this.origin=e,this.direction=t}set(e,t){return this.origin.copy(e),this.direction.copy(t),this}copy(e){return this.origin.copy(e.origin),this.direction.copy(e.direction),this}at(e,t){return t.copy(this.origin).addScaledVector(this.direction,e)}lookAt(e){return this.direction.copy(e).sub(this.origin).normalize(),this}recast(e){return this.origin.copy(this.at(e,Rr)),this}closestPointToPoint(e,t){t.subVectors(e,this.origin);let n=t.dot(this.direction);return n<0?t.copy(this.origin):t.copy(this.origin).addScaledVector(this.direction,n)}distanceToPoint(e){return Math.sqrt(this.distanceSqToPoint(e))}distanceSqToPoint(e){let t=Rr.subVectors(e,this.origin).dot(this.direction);return t<0?this.origin.distanceToSquared(e):(Rr.copy(this.origin).addScaledVector(this.direction,t),Rr.distanceToSquared(e))}distanceSqToSegment(e,t,n,i){Bu.copy(e).add(t).multiplyScalar(.5),Kl.copy(t).sub(e).normalize(),qr.copy(this.origin).sub(Bu);let s=.5*e.distanceTo(t),a=-this.direction.dot(Kl),o=qr.dot(this.direction),h=-qr.dot(Kl),l=qr.lengthSq(),d=Math.abs(1-a*a),f,v,g,M;if(d>0)if(f=a*h-o,v=a*o-h,M=s*d,f>=0)if(v>=-M)if(v<=M){let _=1/d;f*=_,v*=_,g=f*(f+a*v+2*o)+v*(a*f+v+2*h)+l}else v=s,f=Math.max(0,-(a*v+o)),g=-f*f+v*(v+2*h)+l;else v=-s,f=Math.max(0,-(a*v+o)),g=-f*f+v*(v+2*h)+l;else v<=-M?(f=Math.max(0,-(-a*s+o)),v=f>0?-s:Math.min(Math.max(-s,-h),s),g=-f*f+v*(v+2*h)+l):v<=M?(f=0,v=Math.min(Math.max(-s,-h),s),g=v*(v+2*h)+l):(f=Math.max(0,-(a*s+o)),v=f>0?s:Math.min(Math.max(-s,-h),s),g=-f*f+v*(v+2*h)+l);else v=a>0?-s:s,f=Math.max(0,-(a*v+o)),g=-f*f+v*(v+2*h)+l;return n&&n.copy(this.origin).addScaledVector(this.direction,f),i&&i.copy(Bu).addScaledVector(Kl,v),g}intersectSphere(e,t){Rr.subVectors(e.center,this.origin);let n=Rr.dot(this.direction),i=Rr.dot(Rr)-n*n,s=e.radius*e.radius;if(i>s)return null;let a=Math.sqrt(s-i),o=n-a,h=n+a;return h<0?null:o<0?this.at(h,t):this.at(o,t)}intersectsSphere(e){return!(e.radius<0)&&this.distanceSqToPoint(e.center)<=e.radius*e.radius}distanceToPlane(e){let t=e.normal.dot(this.direction);if(t===0)return e.distanceToPoint(this.origin)===0?0:null;let n=-(this.origin.dot(e.normal)+e.constant)/t;return n>=0?n:null}intersectPlane(e,t){let n=this.distanceToPlane(e);return n===null?null:this.at(n,t)}intersectsPlane(e){let t=e.distanceToPoint(this.origin);return t===0?!0:e.normal.dot(this.direction)*t<0}intersectBox(e,t){let n,i,s,a,o,h,l=1/this.direction.x,d=1/this.direction.y,f=1/this.direction.z,v=this.origin;return l>=0?(n=(e.min.x-v.x)*l,i=(e.max.x-v.x)*l):(n=(e.max.x-v.x)*l,i=(e.min.x-v.x)*l),d>=0?(s=(e.min.y-v.y)*d,a=(e.max.y-v.y)*d):(s=(e.max.y-v.y)*d,a=(e.min.y-v.y)*d),n>a||s>i?null:((s>n||isNaN(n))&&(n=s),(a<i||isNaN(i))&&(i=a),f>=0?(o=(e.min.z-v.z)*f,h=(e.max.z-v.z)*f):(o=(e.max.z-v.z)*f,h=(e.min.z-v.z)*f),n>h||o>i?null:((o>n||n!=n)&&(n=o),(h<i||i!=i)&&(i=h),i<0?null:this.at(n>=0?n:i,t)))}intersectsBox(e){return this.intersectBox(e,Rr)!==null}intersectTriangle(e,t,n,i,s){zu.subVectors(t,e),$l.subVectors(n,e),ku.crossVectors(zu,$l);let a,o=this.direction.dot(ku);if(o>0){if(i)return null;a=1}else{if(!(o<0))return null;a=-1,o=-o}qr.subVectors(this.origin,e);let h=a*this.direction.dot($l.crossVectors(qr,$l));if(h<0)return null;let l=a*this.direction.dot(zu.cross(qr));if(l<0||h+l>o)return null;let d=-a*qr.dot(ku);return d<0?null:this.at(d/o,s)}applyMatrix4(e){return this.origin.applyMatrix4(e),this.direction.transformDirection(e),this}equals(e){return e.origin.equals(this.origin)&&e.direction.equals(this.direction)}clone(){return new this.constructor().copy(this)}},Pn=class extends ji{constructor(e){super(),this.isMeshBasicMaterial=!0,this.type="MeshBasicMaterial",this.color=new Ze(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Bn,this.combine=0,this.reflectivity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.fog=e.fog,this}},zf=new at,xs=new sr,Ql=new Ni,kf=new P,ec=new P,tc=new P,nc=new P,Hu=new P,ic=new P,Hf=new P,rc=new P,Wt=class extends bn{constructor(e=new Lt,t=new Pn){super(),this.isMesh=!0,this.type="Mesh",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.count=1,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),e.morphTargetInfluences!==void 0&&(this.morphTargetInfluences=e.morphTargetInfluences.slice()),e.morphTargetDictionary!==void 0&&(this.morphTargetDictionary=Object.assign({},e.morphTargetDictionary)),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}getVertexPosition(e,t){let n=this.geometry,i=n.attributes.position,s=n.morphAttributes.position,a=n.morphTargetsRelative;t.fromBufferAttribute(i,e);let o=this.morphTargetInfluences;if(s&&o){ic.set(0,0,0);for(let h=0,l=s.length;h<l;h++){let d=o[h],f=s[h];d!==0&&(Hu.fromBufferAttribute(f,e),a?ic.addScaledVector(Hu,d):ic.addScaledVector(Hu.sub(t),d))}t.add(ic)}return t}raycast(e,t){let n=this.geometry,i=this.material,s=this.matrixWorld;if(i!==void 0){if(n.boundingSphere===null&&n.computeBoundingSphere(),Ql.copy(n.boundingSphere),Ql.applyMatrix4(s),xs.copy(e.ray).recast(e.near),Ql.containsPoint(xs.origin)===!1&&(xs.intersectSphere(Ql,kf)===null||xs.origin.distanceToSquared(kf)>(e.far-e.near)**2))return;zf.copy(s).invert(),xs.copy(e.ray).applyMatrix4(zf),n.boundingBox!==null&&xs.intersectsBox(n.boundingBox)===!1||this._computeIntersections(e,t,xs)}}_computeIntersections(e,t,n){let i,s=this.geometry,a=this.material,o=s.index,h=s.attributes.position,l=s.attributes.uv,d=s.attributes.uv1,f=s.attributes.normal,v=s.groups,g=s.drawRange;if(o!==null)if(Array.isArray(a))for(let M=0,_=v.length;M<_;M++){let u=v[M],m=a[u.materialIndex];for(let x=Math.max(u.start,g.start),S=Math.min(o.count,Math.min(u.start+u.count,g.start+g.count));x<S;x+=3)i=sc(this,m,e,n,l,d,f,o.getX(x),o.getX(x+1),o.getX(x+2)),i&&(i.faceIndex=Math.floor(x/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let M=Math.max(0,g.start),_=Math.min(o.count,g.start+g.count);M<_;M+=3)i=sc(this,a,e,n,l,d,f,o.getX(M),o.getX(M+1),o.getX(M+2)),i&&(i.faceIndex=Math.floor(M/3),t.push(i));else if(h!==void 0)if(Array.isArray(a))for(let M=0,_=v.length;M<_;M++){let u=v[M],m=a[u.materialIndex];for(let x=Math.max(u.start,g.start),S=Math.min(h.count,Math.min(u.start+u.count,g.start+g.count));x<S;x+=3)i=sc(this,m,e,n,l,d,f,x,x+1,x+2),i&&(i.faceIndex=Math.floor(x/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let M=Math.max(0,g.start),_=Math.min(h.count,g.start+g.count);M<_;M+=3)i=sc(this,a,e,n,l,d,f,M,M+1,M+2),i&&(i.faceIndex=Math.floor(M/3),t.push(i))}};function sc(r,e,t,n,i,s,a,o,h,l){r.getVertexPosition(o,ec),r.getVertexPosition(h,tc),r.getVertexPosition(l,nc);let d=function(f,v,g,M,_,u,m,x){let S;if(S=v.side===1?M.intersectTriangle(m,u,_,!0,x):M.intersectTriangle(_,u,m,v.side===0,x),S===null)return null;rc.copy(x),rc.applyMatrix4(f.matrixWorld);let w=g.ray.origin.distanceTo(rc);return w<g.near||w>g.far?null:{distance:w,point:rc.clone(),object:f}}(r,e,t,n,ec,tc,nc,Hf);if(d){let f=new P;Pr.getBarycoord(Hf,ec,tc,nc,f),i&&(d.uv=Pr.getInterpolatedAttribute(i,o,h,l,f,new Oe)),s&&(d.uv1=Pr.getInterpolatedAttribute(s,o,h,l,f,new Oe)),a&&(d.normal=Pr.getInterpolatedAttribute(a,o,h,l,f,new P),d.normal.dot(n.direction)>0&&d.normal.multiplyScalar(-1));let v={a:o,b:h,c:l,normal:new P,materialIndex:0};Pr.getNormal(ec,tc,nc,v.normal),d.face=v,d.barycoord=f}return d}var g_=new P,v_=new sn,__=new sn,x_=new P,y_=new at,M_=new P,b_=new Ni,S_=new at,E_=new sr;var zo=class extends Zn{constructor(e=null,t=1,n=1,i,s,a,o,h,l=1003,d=1003,f,v){super(null,a,o,h,l,d,i,s,f,v),this.isDataTexture=!0,this.image={data:e,width:t,height:n},this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}},T_=new at,w_=new at;var ko=class extends an{constructor(e,t,n,i=1){super(e,t,n),this.isInstancedBufferAttribute=!0,this.meshPerAttribute=i}copy(e){return super.copy(e),this.meshPerAttribute=e.meshPerAttribute,this}toJSON(){let e=super.toJSON();return e.meshPerAttribute=this.meshPerAttribute,e.isInstancedBufferAttribute=!0,e}},fa=new at,Vf=new at,ac=[],Gf=new Sn,Ug=new at,To=new Wt,wo=new Ni,In=class extends Wt{constructor(e,t,n){super(e,t),this.isInstancedMesh=!0,this.instanceMatrix=new ko(new Float32Array(16*n),16),this.previousInstanceMatrix=null,this.instanceColor=null,this.morphTexture=null,this.count=n,this.boundingBox=null,this.boundingSphere=null;for(let i=0;i<n;i++)this.setMatrixAt(i,Ug)}computeBoundingBox(){let e=this.geometry,t=this.count;this.boundingBox===null&&(this.boundingBox=new Sn),e.boundingBox===null&&e.computeBoundingBox(),this.boundingBox.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,fa),Gf.copy(e.boundingBox).applyMatrix4(fa),this.boundingBox.union(Gf)}computeBoundingSphere(){let e=this.geometry,t=this.count;this.boundingSphere===null&&(this.boundingSphere=new Ni),e.boundingSphere===null&&e.computeBoundingSphere(),this.boundingSphere.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,fa),wo.copy(e.boundingSphere).applyMatrix4(fa),this.boundingSphere.union(wo)}copy(e,t){return super.copy(e,t),this.instanceMatrix.copy(e.instanceMatrix),e.previousInstanceMatrix!==null&&(this.previousInstanceMatrix=e.previousInstanceMatrix.clone()),e.morphTexture!==null&&(this.morphTexture=e.morphTexture.clone()),e.instanceColor!==null&&(this.instanceColor=e.instanceColor.clone()),this.count=e.count,e.boundingBox!==null&&(this.boundingBox=e.boundingBox.clone()),e.boundingSphere!==null&&(this.boundingSphere=e.boundingSphere.clone()),this}getColorAt(e,t){t.fromArray(this.instanceColor.array,3*e)}getMatrixAt(e,t){t.fromArray(this.instanceMatrix.array,16*e)}getMorphAt(e,t){let n=t.morphTargetInfluences,i=this.morphTexture.source.data.data,s=e*(n.length+1)+1;for(let a=0;a<n.length;a++)n[a]=i[s+a]}raycast(e,t){let n=this.matrixWorld,i=this.count;if(To.geometry=this.geometry,To.material=this.material,To.material!==void 0&&(this.boundingSphere===null&&this.computeBoundingSphere(),wo.copy(this.boundingSphere),wo.applyMatrix4(n),e.ray.intersectsSphere(wo)!==!1))for(let s=0;s<i;s++){this.getMatrixAt(s,fa),Vf.multiplyMatrices(n,fa),To.matrixWorld=Vf,To.raycast(e,ac);for(let a=0,o=ac.length;a<o;a++){let h=ac[a];h.instanceId=s,h.object=this,t.push(h)}ac.length=0}}setColorAt(e,t){this.instanceColor===null&&(this.instanceColor=new ko(new Float32Array(3*this.instanceMatrix.count).fill(1),3)),t.toArray(this.instanceColor.array,3*e)}setMatrixAt(e,t){t.toArray(this.instanceMatrix.array,16*e)}setMorphAt(e,t){let n=t.morphTargetInfluences,i=n.length+1;this.morphTexture===null&&(this.morphTexture=new zo(new Float32Array(i*this.count),i,this.count,Eh,Fi));let s=this.morphTexture.source.data.data,a=0;for(let l=0;l<n.length;l++)a+=n[l];let o=this.geometry.morphTargetsRelative?1:1-a,h=i*e;s[h]=o,s.set(n,h+1)}updateMorphTargets(){}dispose(){this.dispatchEvent({type:"dispose"}),this.morphTexture!==null&&(this.morphTexture.dispose(),this.morphTexture=null)}},Vu=new P,Ng=new P,Fg=new Pt,Hn=class{constructor(e=new P(1,0,0),t=0){this.isPlane=!0,this.normal=e,this.constant=t}set(e,t){return this.normal.copy(e),this.constant=t,this}setComponents(e,t,n,i){return this.normal.set(e,t,n),this.constant=i,this}setFromNormalAndCoplanarPoint(e,t){return this.normal.copy(e),this.constant=-t.dot(this.normal),this}setFromCoplanarPoints(e,t,n){let i=Vu.subVectors(n,t).cross(Ng.subVectors(e,t)).normalize();return this.setFromNormalAndCoplanarPoint(i,e),this}copy(e){return this.normal.copy(e.normal),this.constant=e.constant,this}normalize(){let e=1/this.normal.length();return this.normal.multiplyScalar(e),this.constant*=e,this}negate(){return this.constant*=-1,this.normal.negate(),this}distanceToPoint(e){return this.normal.dot(e)+this.constant}distanceToSphere(e){return this.distanceToPoint(e.center)-e.radius}projectPoint(e,t){return t.copy(e).addScaledVector(this.normal,-this.distanceToPoint(e))}intersectLine(e,t){let n=e.delta(Vu),i=this.normal.dot(n);if(i===0)return this.distanceToPoint(e.start)===0?t.copy(e.start):null;let s=-(e.start.dot(this.normal)+this.constant)/i;return s<0||s>1?null:t.copy(e.start).addScaledVector(n,s)}intersectsLine(e){let t=this.distanceToPoint(e.start),n=this.distanceToPoint(e.end);return t<0&&n>0||n<0&&t>0}intersectsBox(e){return e.intersectsPlane(this)}intersectsSphere(e){return e.intersectsPlane(this)}coplanarPoint(e){return e.copy(this.normal).multiplyScalar(-this.constant)}applyMatrix4(e,t){let n=t||Fg.getNormalMatrix(e),i=this.coplanarPoint(Vu).applyMatrix4(e),s=this.normal.applyMatrix3(n).normalize();return this.constant=-i.dot(s),this}translate(e){return this.constant-=e.dot(this.normal),this}equals(e){return e.normal.equals(this.normal)&&e.constant===this.constant}clone(){return new this.constructor().copy(this)}},ys=new Ni,Og=new Oe(.5,.5),oc=new P,$r=class{constructor(e=new Hn,t=new Hn,n=new Hn,i=new Hn,s=new Hn,a=new Hn){this.planes=[e,t,n,i,s,a]}set(e,t,n,i,s,a){let o=this.planes;return o[0].copy(e),o[1].copy(t),o[2].copy(n),o[3].copy(i),o[4].copy(s),o[5].copy(a),this}copy(e){let t=this.planes;for(let n=0;n<6;n++)t[n].copy(e.planes[n]);return this}setFromProjectionMatrix(e,t=2e3,n=!1){let i=this.planes,s=e.elements,a=s[0],o=s[1],h=s[2],l=s[3],d=s[4],f=s[5],v=s[6],g=s[7],M=s[8],_=s[9],u=s[10],m=s[11],x=s[12],S=s[13],w=s[14],A=s[15];if(i[0].setComponents(l-a,g-d,m-M,A-x).normalize(),i[1].setComponents(l+a,g+d,m+M,A+x).normalize(),i[2].setComponents(l+o,g+f,m+_,A+S).normalize(),i[3].setComponents(l-o,g-f,m-_,A-S).normalize(),n)i[4].setComponents(h,v,u,w).normalize(),i[5].setComponents(l-h,g-v,m-u,A-w).normalize();else if(i[4].setComponents(l-h,g-v,m-u,A-w).normalize(),t===Lr)i[5].setComponents(l+h,g+v,m+u,A+w).normalize();else{if(t!==Ma)throw new Error("THREE.Frustum.setFromProjectionMatrix(): Invalid coordinate system: "+t);i[5].setComponents(h,v,u,w).normalize()}return this}intersectsObject(e){if(e.boundingSphere!==void 0)e.boundingSphere===null&&e.computeBoundingSphere(),ys.copy(e.boundingSphere).applyMatrix4(e.matrixWorld);else{let t=e.geometry;t.boundingSphere===null&&t.computeBoundingSphere(),ys.copy(t.boundingSphere).applyMatrix4(e.matrixWorld)}return this.intersectsSphere(ys)}intersectsSprite(e){ys.center.set(0,0,0);let t=Og.distanceTo(e.center);return ys.radius=.7071067811865476+t,ys.applyMatrix4(e.matrixWorld),this.intersectsSphere(ys)}intersectsSphere(e){let t=this.planes,n=e.center,i=-e.radius;for(let s=0;s<6;s++)if(t[s].distanceToPoint(n)<i)return!1;return!0}intersectsBox(e){let t=this.planes;for(let n=0;n<6;n++){let i=t[n];if(oc.x=i.normal.x>0?e.max.x:e.min.x,oc.y=i.normal.y>0?e.max.y:e.min.y,oc.z=i.normal.z>0?e.max.z:e.min.z,i.distanceToPoint(oc)<0)return!1}return!0}containsPoint(e){let t=this.planes;for(let n=0;n<6;n++)if(t[n].distanceToPoint(e)<0)return!1;return!0}clone(){return new this.constructor().copy(this)}},er=new at,tr=new $r,Rc=class r{constructor(){this.coordinateSystem=Lr}intersectsObject(e,t){if(!t.isArrayCamera||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.intersectsObject(e))return!0}return!1}intersectsSprite(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.intersectsSprite(e))return!0}return!1}intersectsSphere(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.intersectsSphere(e))return!0}return!1}intersectsBox(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.intersectsBox(e))return!0}return!1}containsPoint(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.containsPoint(e))return!0}return!1}clone(){return new r}};var nd=class{constructor(){this.index=0,this.pool=[],this.list=[]}push(e,t,n,i){let s=this.pool,a=this.list;this.index>=s.length&&s.push({start:-1,count:-1,z:-1,index:-1});let o=s[this.index];a.push(o),this.index++,o.start=e,o.count=t,o.z=n,o.index=i}reset(){this.list.length=0,this.index=0}},A_=new at,C_=new Ze(1,1,1),R_=new $r,P_=new Rc,I_=new Sn,L_=new Ni,D_=new P,U_=new P,N_=new P,F_=new nd,O_=new Wt;var Dr=class extends ji{constructor(e){super(),this.isLineBasicMaterial=!0,this.type="LineBasicMaterial",this.color=new Ze(16777215),this.map=null,this.linewidth=1,this.linecap="round",this.linejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.linewidth=e.linewidth,this.linecap=e.linecap,this.linejoin=e.linejoin,this.fog=e.fog,this}},Pc=new P,Ic=new P,Wf=new at,Ao=new sr,lc=new Ni,Gu=new P,jf=new P,Ss=class extends bn{constructor(e=new Lt,t=new Dr){super(),this.isLine=!0,this.type="Line",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[0];for(let i=1,s=t.count;i<s;i++)Pc.fromBufferAttribute(t,i-1),Ic.fromBufferAttribute(t,i),n[i]=n[i-1],n[i]+=Pc.distanceTo(Ic);e.setAttribute("lineDistance",new tt(n,1))}else pt("Line.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Line.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),lc.copy(n.boundingSphere),lc.applyMatrix4(i),lc.radius+=s,e.ray.intersectsSphere(lc)===!1)return;Wf.copy(i).invert(),Ao.copy(e.ray).applyMatrix4(Wf);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),h=o*o,l=this.isLineSegments?2:1,d=n.index,f=n.attributes.position;if(d!==null){let v=Math.max(0,a.start),g=Math.min(d.count,a.start+a.count);for(let M=v,_=g-1;M<_;M+=l){let u=d.getX(M),m=d.getX(M+1),x=cc(this,e,Ao,h,u,m,M);x&&t.push(x)}if(this.isLineLoop){let M=d.getX(g-1),_=d.getX(v),u=cc(this,e,Ao,h,M,_,g-1);u&&t.push(u)}}else{let v=Math.max(0,a.start),g=Math.min(f.count,a.start+a.count);for(let M=v,_=g-1;M<_;M+=l){let u=cc(this,e,Ao,h,M,M+1,M);u&&t.push(u)}if(this.isLineLoop){let M=cc(this,e,Ao,h,g-1,v,g-1);M&&t.push(M)}}}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function cc(r,e,t,n,i,s,a){let o=r.geometry.attributes.position;if(Pc.fromBufferAttribute(o,i),Ic.fromBufferAttribute(o,s),t.distanceSqToSegment(Pc,Ic,Gu,jf)>n)return;Gu.applyMatrix4(r.matrixWorld);let h=e.ray.origin.distanceTo(Gu);return h<e.near||h>e.far?void 0:{distance:h,point:jf.clone().applyMatrix4(r.matrixWorld),index:a,face:null,faceIndex:null,barycoord:null,object:r}}var Xf=new P,qf=new P,Ho=class extends Ss{constructor(e,t){super(e,t),this.isLineSegments=!0,this.type="LineSegments"}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[];for(let i=0,s=t.count;i<s;i+=2)Xf.fromBufferAttribute(t,i),qf.fromBufferAttribute(t,i+1),n[i]=i===0?0:n[i-1],n[i+1]=n[i]+Xf.distanceTo(qf);e.setAttribute("lineDistance",new tt(n,1))}else pt("LineSegments.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}};var Qr=class extends ji{constructor(e){super(),this.isPointsMaterial=!0,this.type="PointsMaterial",this.color=new Ze(16777215),this.map=null,this.alphaMap=null,this.size=1,this.sizeAttenuation=!0,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.alphaMap=e.alphaMap,this.size=e.size,this.sizeAttenuation=e.sizeAttenuation,this.fog=e.fog,this}},Yf=new at,id=new sr,hc=new Ni,uc=new P,es=class extends bn{constructor(e=new Lt,t=new Qr){super(),this.isPoints=!0,this.type="Points",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Points.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),hc.copy(n.boundingSphere),hc.applyMatrix4(i),hc.radius+=s,e.ray.intersectsSphere(hc)===!1)return;Yf.copy(i).invert(),id.copy(e.ray).applyMatrix4(Yf);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),h=o*o,l=n.index,d=n.attributes.position;if(l!==null)for(let f=Math.max(0,a.start),v=Math.min(l.count,a.start+a.count);f<v;f++){let g=l.getX(f);uc.fromBufferAttribute(d,g),Zf(uc,g,h,i,e,t,this)}else for(let f=Math.max(0,a.start),v=Math.min(d.count,a.start+a.count);f<v;f++)uc.fromBufferAttribute(d,f),Zf(uc,f,h,i,e,t,this)}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function Zf(r,e,t,n,i,s,a){let o=id.distanceSqToPoint(r);if(o<t){let h=new P;id.closestPointToPoint(r,h),h.applyMatrix4(n);let l=i.ray.origin.distanceTo(h);if(l<i.near||l>i.far)return;s.push({distance:l,distanceToRay:Math.sqrt(o),point:h,index:e,face:null,faceIndex:null,barycoord:null,object:a})}}var Vo=class extends Zn{constructor(e=[],t=301,n,i,s,a,o,h,l,d){super(e,t,n,i,s,a,o,h,l,d),this.isCubeTexture=!0,this.flipY=!1}get images(){return this.image}set images(e){this.image=e}},Mi=class extends Zn{constructor(e,t,n,i,s,a,o,h,l){super(e,t,n,i,s,a,o,h,l),this.isCanvasTexture=!0,this.needsUpdate=!0}},ar=class extends Zn{constructor(e,t,n=1014,i,s,a,o=1003,h=1003,l,d=1026,f=1){if(d!==ls&&d!==1027)throw new Error("DepthTexture format must be either THREE.DepthFormat or THREE.DepthStencilFormat");super({width:e,height:t,depth:f},i,s,a,o,h,d,n,l),this.isDepthTexture=!0,this.flipY=!1,this.generateMipmaps=!1,this.compareFunction=null}copy(e){return super.copy(e),this.source=new Ta(Object.assign({},e.image)),this.compareFunction=e.compareFunction,this}toJSON(e){let t=super.toJSON(e);return this.compareFunction!==null&&(t.compareFunction=this.compareFunction),t}},Lc=class extends ar{constructor(e,t=1014,n=301,i,s,a=1003,o=1003,h,l=1026){let d={width:e,height:e,depth:1},f=[d,d,d,d,d,d];super(e,e,t,n,i,s,a,o,h,l),this.image=f,this.isCubeDepthTexture=!0,this.isCubeTexture=!0}get images(){return this.image}set images(e){this.image=e}},Go=class extends Zn{constructor(e=null){super(),this.sourceTexture=e,this.isExternalTexture=!0}copy(e){return super.copy(e),this.sourceTexture=e.sourceTexture,this}},si=class r extends Lt{constructor(e=1,t=1,n=1,i=1,s=1,a=1){super(),this.type="BoxGeometry",this.parameters={width:e,height:t,depth:n,widthSegments:i,heightSegments:s,depthSegments:a};let o=this;i=Math.floor(i),s=Math.floor(s),a=Math.floor(a);let h=[],l=[],d=[],f=[],v=0,g=0;function M(_,u,m,x,S,w,A,R,O,H,U){let j=w/O,J=A/H,Q=w/2,$=A/2,ie=R/2,ae=O+1,he=H+1,ne=0,de=0,ye=new P;for(let ke=0;ke<he;ke++){let Ee=ke*J-$;for(let Me=0;Me<ae;Me++){let _e=Me*j-Q;ye[_]=_e*x,ye[u]=Ee*S,ye[m]=ie,l.push(ye.x,ye.y,ye.z),ye[_]=0,ye[u]=0,ye[m]=R>0?1:-1,d.push(ye.x,ye.y,ye.z),f.push(Me/O),f.push(1-ke/H),ne+=1}}for(let ke=0;ke<H;ke++)for(let Ee=0;Ee<O;Ee++){let Me=v+Ee+ae*ke,_e=v+Ee+ae*(ke+1),Fe=v+(Ee+1)+ae*(ke+1),Pe=v+(Ee+1)+ae*ke;h.push(Me,_e,Pe),h.push(_e,Fe,Pe),de+=6}o.addGroup(g,de,U),g+=de,v+=ne}M("z","y","x",-1,-1,n,t,e,a,s,0),M("z","y","x",1,-1,n,t,-e,a,s,1),M("x","z","y",1,1,e,n,t,i,a,2),M("x","z","y",1,-1,e,n,-t,i,a,3),M("x","y","z",1,-1,e,t,n,i,s,4),M("x","y","z",-1,-1,e,t,-n,i,s,5),this.setIndex(h),this.setAttribute("position",new tt(l,3)),this.setAttribute("normal",new tt(d,3)),this.setAttribute("uv",new tt(f,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.depth,e.widthSegments,e.heightSegments,e.depthSegments)}},Dc=class r extends Lt{constructor(e=1,t=1,n=4,i=8,s=1){super(),this.type="CapsuleGeometry",this.parameters={radius:e,height:t,capSegments:n,radialSegments:i,heightSegments:s},t=Math.max(0,t),n=Math.max(1,Math.floor(n)),i=Math.max(3,Math.floor(i)),s=Math.max(1,Math.floor(s));let a=[],o=[],h=[],l=[],d=t/2,f=Math.PI/2*e,v=t,g=2*f+v,M=2*n+s,_=i+1,u=new P,m=new P;for(let x=0;x<=M;x++){let S=0,w=0,A=0,R=0;if(x<=n){let U=x/n,j=U*Math.PI/2;w=-d-e*Math.cos(j),A=e*Math.sin(j),R=-e*Math.cos(j),S=U*f}else if(x<=n+s){let U=(x-n)/s;w=U*t-d,A=e,R=0,S=f+U*v}else{let U=(x-n-s)/n,j=U*Math.PI/2;w=d+e*Math.sin(j),A=e*Math.cos(j),R=e*Math.sin(j),S=f+v+U*f}let O=Math.max(0,Math.min(1,S/g)),H=0;x===0?H=.5/i:x===M&&(H=-.5/i);for(let U=0;U<=i;U++){let j=U/i,J=j*Math.PI*2,Q=Math.sin(J),$=Math.cos(J);m.x=-A*$,m.y=w,m.z=A*Q,o.push(m.x,m.y,m.z),u.set(-A*$,R,A*Q),u.normalize(),h.push(u.x,u.y,u.z),l.push(j+H,O)}if(x>0){let U=(x-1)*_;for(let j=0;j<i;j++){let J=U+j,Q=U+j+1,$=x*_+j,ie=x*_+j+1;a.push(J,Q,$),a.push(Q,ie,$)}}}this.setIndex(a),this.setAttribute("position",new tt(o,3)),this.setAttribute("normal",new tt(h,3)),this.setAttribute("uv",new tt(l,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.height,e.capSegments,e.radialSegments,e.heightSegments)}},Uc=class r extends Lt{constructor(e=1,t=32,n=0,i=2*Math.PI){super(),this.type="CircleGeometry",this.parameters={radius:e,segments:t,thetaStart:n,thetaLength:i},t=Math.max(3,t);let s=[],a=[],o=[],h=[],l=new P,d=new Oe;a.push(0,0,0),o.push(0,0,1),h.push(.5,.5);for(let f=0,v=3;f<=t;f++,v+=3){let g=n+f/t*i;l.x=e*Math.cos(g),l.y=e*Math.sin(g),a.push(l.x,l.y,l.z),o.push(0,0,1),d.x=(a[v]/e+1)/2,d.y=(a[v+1]/e+1)/2,h.push(d.x,d.y)}for(let f=1;f<=t;f++)s.push(f,f+1,0);this.setIndex(s),this.setAttribute("position",new tt(a,3)),this.setAttribute("normal",new tt(o,3)),this.setAttribute("uv",new tt(h,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.segments,e.thetaStart,e.thetaLength)}},Wo=class r extends Lt{constructor(e=1,t=1,n=1,i=32,s=1,a=!1,o=0,h=2*Math.PI){super(),this.type="CylinderGeometry",this.parameters={radiusTop:e,radiusBottom:t,height:n,radialSegments:i,heightSegments:s,openEnded:a,thetaStart:o,thetaLength:h};let l=this;i=Math.floor(i),s=Math.floor(s);let d=[],f=[],v=[],g=[],M=0,_=[],u=n/2,m=0;function x(S){let w=M,A=new Oe,R=new P,O=0,H=S===!0?e:t,U=S===!0?1:-1;for(let J=1;J<=i;J++)f.push(0,u*U,0),v.push(0,U,0),g.push(.5,.5),M++;let j=M;for(let J=0;J<=i;J++){let Q=J/i*h+o,$=Math.cos(Q),ie=Math.sin(Q);R.x=H*ie,R.y=u*U,R.z=H*$,f.push(R.x,R.y,R.z),v.push(0,U,0),A.x=.5*$+.5,A.y=.5*ie*U+.5,g.push(A.x,A.y),M++}for(let J=0;J<i;J++){let Q=w+J,$=j+J;S===!0?d.push($,$+1,Q):d.push($+1,$,Q),O+=3}l.addGroup(m,O,S===!0?1:2),m+=O}(function(){let S=new P,w=new P,A=0,R=(t-e)/n;for(let O=0;O<=s;O++){let H=[],U=O/s,j=U*(t-e)+e;for(let J=0;J<=i;J++){let Q=J/i,$=Q*h+o,ie=Math.sin($),ae=Math.cos($);w.x=j*ie,w.y=-U*n+u,w.z=j*ae,f.push(w.x,w.y,w.z),S.set(ie,R,ae).normalize(),v.push(S.x,S.y,S.z),g.push(Q,1-U),H.push(M++)}_.push(H)}for(let O=0;O<i;O++)for(let H=0;H<s;H++){let U=_[H][O],j=_[H+1][O],J=_[H+1][O+1],Q=_[H][O+1];(e>0||H!==0)&&(d.push(U,j,Q),A+=3),(t>0||H!==s-1)&&(d.push(j,J,Q),A+=3)}l.addGroup(m,A,0),m+=A})(),a===!1&&(e>0&&x(!0),t>0&&x(!1)),this.setIndex(d),this.setAttribute("position",new tt(f,3)),this.setAttribute("normal",new tt(v,3)),this.setAttribute("uv",new tt(g,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radiusTop,e.radiusBottom,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},Nc=class r extends Wo{constructor(e=1,t=1,n=32,i=1,s=!1,a=0,o=2*Math.PI){super(0,e,t,n,i,s,a,o),this.type="ConeGeometry",this.parameters={radius:e,height:t,radialSegments:n,heightSegments:i,openEnded:s,thetaStart:a,thetaLength:o}}static fromJSON(e){return new r(e.radius,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},ts=class r extends Lt{constructor(e=[],t=[],n=1,i=0){super(),this.type="PolyhedronGeometry",this.parameters={vertices:e,indices:t,radius:n,detail:i};let s=[],a=[];function o(g,M,_,u){let m=u+1,x=[];for(let S=0;S<=m;S++){x[S]=[];let w=g.clone().lerp(_,S/m),A=M.clone().lerp(_,S/m),R=m-S;for(let O=0;O<=R;O++)x[S][O]=O===0&&S===m?w:w.clone().lerp(A,O/R)}for(let S=0;S<m;S++)for(let w=0;w<2*(m-S)-1;w++){let A=Math.floor(w/2);w%2==0?(h(x[S][A+1]),h(x[S+1][A]),h(x[S][A])):(h(x[S][A+1]),h(x[S+1][A+1]),h(x[S+1][A]))}}function h(g){s.push(g.x,g.y,g.z)}function l(g,M){let _=3*g;M.x=e[_+0],M.y=e[_+1],M.z=e[_+2]}function d(g,M,_,u){u<0&&g.x===1&&(a[M]=g.x-1),_.x===0&&_.z===0&&(a[M]=u/2/Math.PI+.5)}function f(g){return Math.atan2(g.z,-g.x)}function v(g){return Math.atan2(-g.y,Math.sqrt(g.x*g.x+g.z*g.z))}(function(g){let M=new P,_=new P,u=new P;for(let m=0;m<t.length;m+=3)l(t[m+0],M),l(t[m+1],_),l(t[m+2],u),o(M,_,u,g)})(i),function(g){let M=new P;for(let _=0;_<s.length;_+=3)M.x=s[_+0],M.y=s[_+1],M.z=s[_+2],M.normalize().multiplyScalar(g),s[_+0]=M.x,s[_+1]=M.y,s[_+2]=M.z}(n),function(){let g=new P;for(let M=0;M<s.length;M+=3){g.x=s[M+0],g.y=s[M+1],g.z=s[M+2];let _=f(g)/2/Math.PI+.5,u=v(g)/Math.PI+.5;a.push(_,1-u)}(function(){let M=new P,_=new P,u=new P,m=new P,x=new Oe,S=new Oe,w=new Oe;for(let A=0,R=0;A<s.length;A+=9,R+=6){M.set(s[A+0],s[A+1],s[A+2]),_.set(s[A+3],s[A+4],s[A+5]),u.set(s[A+6],s[A+7],s[A+8]),x.set(a[R+0],a[R+1]),S.set(a[R+2],a[R+3]),w.set(a[R+4],a[R+5]),m.copy(M).add(_).add(u).divideScalar(3);let O=f(m);d(x,R+0,M,O),d(S,R+2,_,O),d(w,R+4,u,O)}})(),function(){for(let M=0;M<a.length;M+=6){let _=a[M+0],u=a[M+2],m=a[M+4],x=Math.max(_,u,m),S=Math.min(_,u,m);x>.9&&S<.1&&(_<.2&&(a[M+0]+=1),u<.2&&(a[M+2]+=1),m<.2&&(a[M+4]+=1))}}()}(),this.setAttribute("position",new tt(s,3)),this.setAttribute("normal",new tt(s.slice(),3)),this.setAttribute("uv",new tt(a,2)),i===0?this.computeVertexNormals():this.normalizeNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.vertices,e.indices,e.radius,e.detail)}},Fc=class r extends ts{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2,i=1/n;super([-1,-1,-1,-1,-1,1,-1,1,-1,-1,1,1,1,-1,-1,1,-1,1,1,1,-1,1,1,1,0,-i,-n,0,-i,n,0,i,-n,0,i,n,-i,-n,0,-i,n,0,i,-n,0,i,n,0,-n,0,-i,n,0,-i,-n,0,i,n,0,i],[3,11,7,3,7,15,3,15,13,7,19,17,7,17,6,7,6,15,17,4,8,17,8,10,17,10,6,8,0,16,8,16,2,8,2,10,0,12,1,0,1,18,0,18,16,6,10,2,6,2,13,6,13,15,2,16,18,2,18,3,2,3,13,18,1,9,18,9,11,18,11,3,4,14,12,4,12,0,4,0,8,11,9,5,11,5,19,11,19,7,19,5,14,19,14,4,19,4,17,1,12,14,1,14,5,1,5,9],e,t),this.type="DodecahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},dc=new P,pc=new P,Wu=new P,fc=new Pr,Oc=class extends Lt{constructor(e=null,t=1){if(super(),this.type="EdgesGeometry",this.parameters={geometry:e,thresholdAngle:t},e!==null){let i=Math.pow(10,4),s=Math.cos(_a*t),a=e.getIndex(),o=e.getAttribute("position"),h=a?a.count:o.count,l=[0,0,0],d=["a","b","c"],f=new Array(3),v={},g=[];for(let M=0;M<h;M+=3){a?(l[0]=a.getX(M),l[1]=a.getX(M+1),l[2]=a.getX(M+2)):(l[0]=M,l[1]=M+1,l[2]=M+2);let{a:_,b:u,c:m}=fc;if(_.fromBufferAttribute(o,l[0]),u.fromBufferAttribute(o,l[1]),m.fromBufferAttribute(o,l[2]),fc.getNormal(Wu),f[0]=`${Math.round(_.x*i)},${Math.round(_.y*i)},${Math.round(_.z*i)}`,f[1]=`${Math.round(u.x*i)},${Math.round(u.y*i)},${Math.round(u.z*i)}`,f[2]=`${Math.round(m.x*i)},${Math.round(m.y*i)},${Math.round(m.z*i)}`,f[0]!==f[1]&&f[1]!==f[2]&&f[2]!==f[0])for(let x=0;x<3;x++){let S=(x+1)%3,w=f[x],A=f[S],R=fc[d[x]],O=fc[d[S]],H=`${w}_${A}`,U=`${A}_${w}`;U in v&&v[U]?(Wu.dot(v[U].normal)<=s&&(g.push(R.x,R.y,R.z),g.push(O.x,O.y,O.z)),v[U]=null):H in v||(v[H]={index0:l[x],index1:l[S],normal:Wu.clone()})}}for(let M in v)if(v[M]){let{index0:_,index1:u}=v[M];dc.fromBufferAttribute(o,_),pc.fromBufferAttribute(o,u),g.push(dc.x,dc.y,dc.z),g.push(pc.x,pc.y,pc.z)}this.setAttribute("position",new tt(g,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}},bi=class{constructor(){this.type="Curve",this.arcLengthDivisions=200,this.needsUpdate=!1,this.cacheArcLengths=null}getPoint(){pt("Curve: .getPoint() not implemented.")}getPointAt(e,t){let n=this.getUtoTmapping(e);return this.getPoint(n,t)}getPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return t}getSpacedPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPointAt(n/e));return t}getLength(){let e=this.getLengths();return e[e.length-1]}getLengths(e=this.arcLengthDivisions){if(this.cacheArcLengths&&this.cacheArcLengths.length===e+1&&!this.needsUpdate)return this.cacheArcLengths;this.needsUpdate=!1;let t=[],n,i=this.getPoint(0),s=0;t.push(0);for(let a=1;a<=e;a++)n=this.getPoint(a/e),s+=n.distanceTo(i),t.push(s),i=n;return this.cacheArcLengths=t,t}updateArcLengths(){this.needsUpdate=!0,this.getLengths()}getUtoTmapping(e,t=null){let n=this.getLengths(),i=0,s=n.length,a;a=t||e*n[s-1];let o,h=0,l=s-1;for(;h<=l;)if(i=Math.floor(h+(l-h)/2),o=n[i]-a,o<0)h=i+1;else{if(!(o>0)){l=i;break}l=i-1}if(i=l,n[i]===a)return i/(s-1);let d=n[i];return(i+(a-d)/(n[i+1]-d))/(s-1)}getTangent(e,t){let i=e-1e-4,s=e+1e-4;i<0&&(i=0),s>1&&(s=1);let a=this.getPoint(i),o=this.getPoint(s),h=t||(a.isVector2?new Oe:new P);return h.copy(o).sub(a).normalize(),h}getTangentAt(e,t){let n=this.getUtoTmapping(e);return this.getTangent(n,t)}computeFrenetFrames(e,t=!1){let n=new P,i=[],s=[],a=[],o=new P,h=new at;for(let g=0;g<=e;g++){let M=g/e;i[g]=this.getTangentAt(M,new P)}s[0]=new P,a[0]=new P;let l=Number.MAX_VALUE,d=Math.abs(i[0].x),f=Math.abs(i[0].y),v=Math.abs(i[0].z);d<=l&&(l=d,n.set(1,0,0)),f<=l&&(l=f,n.set(0,1,0)),v<=l&&n.set(0,0,1),o.crossVectors(i[0],n).normalize(),s[0].crossVectors(i[0],o),a[0].crossVectors(i[0],s[0]);for(let g=1;g<=e;g++){if(s[g]=s[g-1].clone(),a[g]=a[g-1].clone(),o.crossVectors(i[g-1],i[g]),o.length()>Number.EPSILON){o.normalize();let M=Math.acos(It(i[g-1].dot(i[g]),-1,1));s[g].applyMatrix4(h.makeRotationAxis(o,M))}a[g].crossVectors(i[g],s[g])}if(t===!0){let g=Math.acos(It(s[0].dot(s[e]),-1,1));g/=e,i[0].dot(o.crossVectors(s[0],s[e]))>0&&(g=-g);for(let M=1;M<=e;M++)s[M].applyMatrix4(h.makeRotationAxis(i[M],g*M)),a[M].crossVectors(i[M],s[M])}return{tangents:i,normals:s,binormals:a}}clone(){return new this.constructor().copy(this)}copy(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}toJSON(){let e={metadata:{version:4.7,type:"Curve",generator:"Curve.toJSON"}};return e.arcLengthDivisions=this.arcLengthDivisions,e.type=this.type,e}fromJSON(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}},Ca=class extends bi{constructor(e=0,t=0,n=1,i=1,s=0,a=2*Math.PI,o=!1,h=0){super(),this.isEllipseCurve=!0,this.type="EllipseCurve",this.aX=e,this.aY=t,this.xRadius=n,this.yRadius=i,this.aStartAngle=s,this.aEndAngle=a,this.aClockwise=o,this.aRotation=h}getPoint(e,t=new Oe){let n=t,i=2*Math.PI,s=this.aEndAngle-this.aStartAngle,a=Math.abs(s)<Number.EPSILON;for(;s<0;)s+=i;for(;s>i;)s-=i;s<Number.EPSILON&&(s=a?0:i),this.aClockwise!==!0||a||(s===i?s=-i:s-=i);let o=this.aStartAngle+e*s,h=this.aX+this.xRadius*Math.cos(o),l=this.aY+this.yRadius*Math.sin(o);if(this.aRotation!==0){let d=Math.cos(this.aRotation),f=Math.sin(this.aRotation),v=h-this.aX,g=l-this.aY;h=v*d-g*f+this.aX,l=v*f+g*d+this.aY}return n.set(h,l)}copy(e){return super.copy(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}toJSON(){let e=super.toJSON();return e.aX=this.aX,e.aY=this.aY,e.xRadius=this.xRadius,e.yRadius=this.yRadius,e.aStartAngle=this.aStartAngle,e.aEndAngle=this.aEndAngle,e.aClockwise=this.aClockwise,e.aRotation=this.aRotation,e}fromJSON(e){return super.fromJSON(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}},Bc=class extends Ca{constructor(e,t,n,i,s,a){super(e,t,n,n,i,s,a),this.isArcCurve=!0,this.type="ArcCurve"}};function pp(){let r=0,e=0,t=0,n=0;function i(s,a,o,h){r=s,e=o,t=-3*s+3*a-2*o-h,n=2*s-2*a+o+h}return{initCatmullRom:function(s,a,o,h,l){i(a,o,l*(o-s),l*(h-a))},initNonuniformCatmullRom:function(s,a,o,h,l,d,f){let v=(a-s)/l-(o-s)/(l+d)+(o-a)/d,g=(o-a)/d-(h-a)/(d+f)+(h-o)/f;v*=d,g*=d,i(a,o,v,g)},calc:function(s){let a=s*s;return r+e*s+t*a+n*(a*s)}}}var mc=new P,ju=new pp,Xu=new pp,qu=new pp,Es=class extends bi{constructor(e=[],t=!1,n="centripetal",i=.5){super(),this.isCatmullRomCurve3=!0,this.type="CatmullRomCurve3",this.points=e,this.closed=t,this.curveType=n,this.tension=i}getPoint(e,t=new P){let n=t,i=this.points,s=i.length,a=(s-(this.closed?0:1))*e,o,h,l=Math.floor(a),d=a-l;this.closed?l+=l>0?0:(Math.floor(Math.abs(l)/s)+1)*s:d===0&&l===s-1&&(l=s-2,d=1),this.closed||l>0?o=i[(l-1)%s]:(mc.subVectors(i[0],i[1]).add(i[0]),o=mc);let f=i[l%s],v=i[(l+1)%s];if(this.closed||l+2<s?h=i[(l+2)%s]:(mc.subVectors(i[s-1],i[s-2]).add(i[s-1]),h=mc),this.curveType==="centripetal"||this.curveType==="chordal"){let g=this.curveType==="chordal"?.5:.25,M=Math.pow(o.distanceToSquared(f),g),_=Math.pow(f.distanceToSquared(v),g),u=Math.pow(v.distanceToSquared(h),g);_<1e-4&&(_=1),M<1e-4&&(M=_),u<1e-4&&(u=_),ju.initNonuniformCatmullRom(o.x,f.x,v.x,h.x,M,_,u),Xu.initNonuniformCatmullRom(o.y,f.y,v.y,h.y,M,_,u),qu.initNonuniformCatmullRom(o.z,f.z,v.z,h.z,M,_,u)}else this.curveType==="catmullrom"&&(ju.initCatmullRom(o.x,f.x,v.x,h.x,this.tension),Xu.initCatmullRom(o.y,f.y,v.y,h.y,this.tension),qu.initCatmullRom(o.z,f.z,v.z,h.z,this.tension));return n.set(ju.calc(d),Xu.calc(d),qu.calc(d)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e.closed=this.closed,e.curveType=this.curveType,e.tension=this.tension,e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new P().fromArray(i))}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}};function Jf(r,e,t,n,i){let s=.5*(n-e),a=.5*(i-t),o=r*r;return(2*t-2*n+s+a)*(r*o)+(-3*t+3*n-2*s-a)*o+s*r+t}function Po(r,e,t,n){return function(i,s){let a=1-i;return a*a*s}(r,e)+function(i,s){return 2*(1-i)*i*s}(r,t)+function(i,s){return i*i*s}(r,n)}function Io(r,e,t,n,i){return function(s,a){let o=1-s;return o*o*o*a}(r,e)+function(s,a){let o=1-s;return 3*o*o*s*a}(r,t)+function(s,a){return 3*(1-s)*s*s*a}(r,n)+function(s,a){return s*s*s*a}(r,i)}var jo=class extends bi{constructor(e=new Oe,t=new Oe,n=new Oe,i=new Oe){super(),this.isCubicBezierCurve=!0,this.type="CubicBezierCurve",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new Oe){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(Io(e,i.x,s.x,a.x,o.x),Io(e,i.y,s.y,a.y,o.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},zc=class extends bi{constructor(e=new P,t=new P,n=new P,i=new P){super(),this.isCubicBezierCurve3=!0,this.type="CubicBezierCurve3",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new P){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(Io(e,i.x,s.x,a.x,o.x),Io(e,i.y,s.y,a.y,o.y),Io(e,i.z,s.z,a.z,o.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},Xo=class extends bi{constructor(e=new Oe,t=new Oe){super(),this.isLineCurve=!0,this.type="LineCurve",this.v1=e,this.v2=t}getPoint(e,t=new Oe){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new Oe){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},kc=class extends bi{constructor(e=new P,t=new P){super(),this.isLineCurve3=!0,this.type="LineCurve3",this.v1=e,this.v2=t}getPoint(e,t=new P){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new P){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},qo=class extends bi{constructor(e=new Oe,t=new Oe,n=new Oe){super(),this.isQuadraticBezierCurve=!0,this.type="QuadraticBezierCurve",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new Oe){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Po(e,i.x,s.x,a.x),Po(e,i.y,s.y,a.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Ts=class extends bi{constructor(e=new P,t=new P,n=new P){super(),this.isQuadraticBezierCurve3=!0,this.type="QuadraticBezierCurve3",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new P){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Po(e,i.x,s.x,a.x),Po(e,i.y,s.y,a.y),Po(e,i.z,s.z,a.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Yo=class extends bi{constructor(e=[]){super(),this.isSplineCurve=!0,this.type="SplineCurve",this.points=e}getPoint(e,t=new Oe){let n=t,i=this.points,s=(i.length-1)*e,a=Math.floor(s),o=s-a,h=i[a===0?a:a-1],l=i[a],d=i[a>i.length-2?i.length-1:a+1],f=i[a>i.length-3?i.length-1:a+2];return n.set(Jf(o,h.x,l.x,d.x,f.x),Jf(o,h.y,l.y,d.y,f.y)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new Oe().fromArray(i))}return this}},Hc=Object.freeze({__proto__:null,ArcCurve:Bc,CatmullRomCurve3:Es,CubicBezierCurve:jo,CubicBezierCurve3:zc,EllipseCurve:Ca,LineCurve:Xo,LineCurve3:kc,QuadraticBezierCurve:qo,QuadraticBezierCurve3:Ts,SplineCurve:Yo}),Vc=class extends bi{constructor(){super(),this.type="CurvePath",this.curves=[],this.autoClose=!1}add(e){this.curves.push(e)}closePath(){let e=this.curves[0].getPoint(0),t=this.curves[this.curves.length-1].getPoint(1);if(!e.equals(t)){let n=e.isVector2===!0?"LineCurve":"LineCurve3";this.curves.push(new Hc[n](t,e))}return this}getPoint(e,t){let n=e*this.getLength(),i=this.getCurveLengths(),s=0;for(;s<i.length;){if(i[s]>=n){let a=i[s]-n,o=this.curves[s],h=o.getLength(),l=h===0?0:1-a/h;return o.getPointAt(l,t)}s++}return null}getLength(){let e=this.getCurveLengths();return e[e.length-1]}updateArcLengths(){this.needsUpdate=!0,this.cacheLengths=null,this.getCurveLengths()}getCurveLengths(){if(this.cacheLengths&&this.cacheLengths.length===this.curves.length)return this.cacheLengths;let e=[],t=0;for(let n=0,i=this.curves.length;n<i;n++)t+=this.curves[n].getLength(),e.push(t);return this.cacheLengths=e,e}getSpacedPoints(e=40){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return this.autoClose&&t.push(t[0]),t}getPoints(e=12){let t=[],n;for(let i=0,s=this.curves;i<s.length;i++){let a=s[i],o=a.isEllipseCurve?2*e:a.isLineCurve||a.isLineCurve3?1:a.isSplineCurve?e*a.points.length:e,h=a.getPoints(o);for(let l=0;l<h.length;l++){let d=h[l];n&&n.equals(d)||(t.push(d),n=d)}}return this.autoClose&&t.length>1&&!t[t.length-1].equals(t[0])&&t.push(t[0]),t}copy(e){super.copy(e),this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(i.clone())}return this.autoClose=e.autoClose,this}toJSON(){let e=super.toJSON();e.autoClose=this.autoClose,e.curves=[];for(let t=0,n=this.curves.length;t<n;t++){let i=this.curves[t];e.curves.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.autoClose=e.autoClose,this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(new Hc[i.type]().fromJSON(i))}return this}},Zo=class extends Vc{constructor(e){super(),this.type="Path",this.currentPoint=new Oe,e&&this.setFromPoints(e)}setFromPoints(e){this.moveTo(e[0].x,e[0].y);for(let t=1,n=e.length;t<n;t++)this.lineTo(e[t].x,e[t].y);return this}moveTo(e,t){return this.currentPoint.set(e,t),this}lineTo(e,t){let n=new Xo(this.currentPoint.clone(),new Oe(e,t));return this.curves.push(n),this.currentPoint.set(e,t),this}quadraticCurveTo(e,t,n,i){let s=new qo(this.currentPoint.clone(),new Oe(e,t),new Oe(n,i));return this.curves.push(s),this.currentPoint.set(n,i),this}bezierCurveTo(e,t,n,i,s,a){let o=new jo(this.currentPoint.clone(),new Oe(e,t),new Oe(n,i),new Oe(s,a));return this.curves.push(o),this.currentPoint.set(s,a),this}splineThru(e){let t=[this.currentPoint.clone()].concat(e),n=new Yo(t);return this.curves.push(n),this.currentPoint.copy(e[e.length-1]),this}arc(e,t,n,i,s,a){let o=this.currentPoint.x,h=this.currentPoint.y;return this.absarc(e+o,t+h,n,i,s,a),this}absarc(e,t,n,i,s,a){return this.absellipse(e,t,n,n,i,s,a),this}ellipse(e,t,n,i,s,a,o,h){let l=this.currentPoint.x,d=this.currentPoint.y;return this.absellipse(e+l,t+d,n,i,s,a,o,h),this}absellipse(e,t,n,i,s,a,o,h){let l=new Ca(e,t,n,i,s,a,o,h);if(this.curves.length>0){let f=l.getPoint(0);f.equals(this.currentPoint)||this.lineTo(f.x,f.y)}this.curves.push(l);let d=l.getPoint(1);return this.currentPoint.copy(d),this}copy(e){return super.copy(e),this.currentPoint.copy(e.currentPoint),this}toJSON(){let e=super.toJSON();return e.currentPoint=this.currentPoint.toArray(),e}fromJSON(e){return super.fromJSON(e),this.currentPoint.fromArray(e.currentPoint),this}},Jo=class extends Zo{constructor(e){super(e),this.uuid=Fs(),this.type="Shape",this.holes=[]}getPointsHoles(e){let t=[];for(let n=0,i=this.holes.length;n<i;n++)t[n]=this.holes[n].getPoints(e);return t}extractPoints(e){return{shape:this.getPoints(e),holes:this.getPointsHoles(e)}}copy(e){super.copy(e),this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.uuid=this.uuid,e.holes=[];for(let t=0,n=this.holes.length;t<n;t++){let i=this.holes[t];e.holes.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.uuid=e.uuid,this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(new Zo().fromJSON(i))}return this}};function Bg(r,e,t=2){let n=e&&e.length,i=n?e[0]*t:r.length,s=Kf(r,0,i,t,!0),a=[];if(!s||s.next===s.prev)return a;let o,h,l;if(n&&(s=function(d,f,v,g){let M=[];for(let _=0,u=f.length;_<u;_++){let m=Kf(d,f[_]*g,_<u-1?f[_+1]*g:d.length,g,!1);m===m.next&&(m.steiner=!0),M.push(Xg(m))}M.sort(Gg);for(let _=0;_<M.length;_++)v=Wg(M[_],v);return v}(r,e,s,t)),r.length>80*t){o=r[0],h=r[1];let d=o,f=h;for(let v=t;v<i;v+=t){let g=r[v],M=r[v+1];g<o&&(o=g),M<h&&(h=M),g>d&&(d=g),M>f&&(f=M)}l=Math.max(d-o,f-h),l=l!==0?32767/l:0}return Ko(s,a,t,o,h,l,0),a}function Kf(r,e,t,n,i){let s;if(i===function(a,o,h,l){let d=0;for(let f=o,v=h-l;f<h;f+=l)d+=(a[v]-a[f])*(a[f+1]+a[v+1]),v=f;return d}(r,e,t,n)>0)for(let a=e;a<t;a+=n)s=$f(a/n|0,r[a],r[a+1],s);else for(let a=t-n;a>=e;a-=n)s=$f(a/n|0,r[a],r[a+1],s);return s&&Ra(s,s.next)&&(Qo(s),s=s.next),s}function ws(r,e){if(!r)return r;e||(e=r);let t,n=r;do if(t=!1,n.steiner||!Ra(n,n.next)&&mn(n.prev,n,n.next)!==0)n=n.next;else{if(Qo(n),n=e=n.prev,n===n.next)break;t=!0}while(t||n!==e);return e}function Ko(r,e,t,n,i,s,a){if(!r)return;!a&&s&&function(h,l,d,f){let v=h;do v.z===0&&(v.z=rd(v.x,v.y,l,d,f)),v.prevZ=v.prev,v.nextZ=v.next,v=v.next;while(v!==h);v.prevZ.nextZ=null,v.prevZ=null,function(g){let M,_=1;do{let u,m=g;g=null;let x=null;for(M=0;m;){M++;let S=m,w=0;for(let R=0;R<_&&(w++,S=S.nextZ,S);R++);let A=_;for(;w>0||A>0&&S;)w!==0&&(A===0||!S||m.z<=S.z)?(u=m,m=m.nextZ,w--):(u=S,S=S.nextZ,A--),x?x.nextZ=u:g=u,u.prevZ=x,x=u;m=S}x.nextZ=null,_*=2}while(M>1)}(v)}(r,n,i,s);let o=r;for(;r.prev!==r.next;){let h=r.prev,l=r.next;if(s?kg(r,n,i,s):zg(r))e.push(h.i,r.i,l.i),Qo(r),r=l.next,o=l.next;else if((r=l)===o){a?a===1?Ko(r=Hg(ws(r),e),e,t,n,i,s,2):a===2&&Vg(r,e,t,n,i,s):Ko(ws(r),e,t,n,i,s,1);break}}}function zg(r){let e=r.prev,t=r,n=r.next;if(mn(e,t,n)>=0)return!1;let i=e.x,s=t.x,a=n.x,o=e.y,h=t.y,l=n.y,d=Math.min(i,s,a),f=Math.min(o,h,l),v=Math.max(i,s,a),g=Math.max(o,h,l),M=n.next;for(;M!==e;){if(M.x>=d&&M.x<=v&&M.y>=f&&M.y<=g&&Co(i,o,s,h,a,l,M.x,M.y)&&mn(M.prev,M,M.next)>=0)return!1;M=M.next}return!0}function kg(r,e,t,n){let i=r.prev,s=r,a=r.next;if(mn(i,s,a)>=0)return!1;let o=i.x,h=s.x,l=a.x,d=i.y,f=s.y,v=a.y,g=Math.min(o,h,l),M=Math.min(d,f,v),_=Math.max(o,h,l),u=Math.max(d,f,v),m=rd(g,M,e,t,n),x=rd(_,u,e,t,n),S=r.prevZ,w=r.nextZ;for(;S&&S.z>=m&&w&&w.z<=x;){if(S.x>=g&&S.x<=_&&S.y>=M&&S.y<=u&&S!==i&&S!==a&&Co(o,d,h,f,l,v,S.x,S.y)&&mn(S.prev,S,S.next)>=0||(S=S.prevZ,w.x>=g&&w.x<=_&&w.y>=M&&w.y<=u&&w!==i&&w!==a&&Co(o,d,h,f,l,v,w.x,w.y)&&mn(w.prev,w,w.next)>=0))return!1;w=w.nextZ}for(;S&&S.z>=m;){if(S.x>=g&&S.x<=_&&S.y>=M&&S.y<=u&&S!==i&&S!==a&&Co(o,d,h,f,l,v,S.x,S.y)&&mn(S.prev,S,S.next)>=0)return!1;S=S.prevZ}for(;w&&w.z<=x;){if(w.x>=g&&w.x<=_&&w.y>=M&&w.y<=u&&w!==i&&w!==a&&Co(o,d,h,f,l,v,w.x,w.y)&&mn(w.prev,w,w.next)>=0)return!1;w=w.nextZ}return!0}function Hg(r,e){let t=r;do{let n=t.prev,i=t.next.next;!Ra(n,i)&&$m(n,t,t.next,i)&&$o(n,i)&&$o(i,n)&&(e.push(n.i,t.i,i.i),Qo(t),Qo(t.next),t=r=i),t=t.next}while(t!==r);return ws(t)}function Vg(r,e,t,n,i,s){let a=r;do{let o=a.next.next;for(;o!==a.prev;){if(a.i!==o.i&&qg(a,o)){let h=Qm(a,o);return a=ws(a,a.next),h=ws(h,h.next),Ko(a,e,t,n,i,s,0),void Ko(h,e,t,n,i,s,0)}o=o.next}a=a.next}while(a!==r)}function Gg(r,e){let t=r.x-e.x;return t===0&&(t=r.y-e.y,t===0)&&(t=(r.next.y-r.y)/(r.next.x-r.x)-(e.next.y-e.y)/(e.next.x-e.x)),t}function Wg(r,e){let t=function(i,s){let a=s,o=i.x,h=i.y,l,d=-1/0;if(Ra(i,a))return a;do{if(Ra(i,a.next))return a.next;if(h<=a.y&&h>=a.next.y&&a.next.y!==a.y){let _=a.x+(h-a.y)*(a.next.x-a.x)/(a.next.y-a.y);if(_<=o&&_>d&&(d=_,l=a.x<a.next.x?a:a.next,_===o))return l}a=a.next}while(a!==s);if(!l)return null;let f=l,v=l.x,g=l.y,M=1/0;a=l;do{if(o>=a.x&&a.x>=v&&o!==a.x&&Km(h<g?o:d,h,v,g,h<g?d:o,h,a.x,a.y)){let _=Math.abs(h-a.y)/(o-a.x);$o(a,i)&&(_<M||_===M&&(a.x>l.x||a.x===l.x&&jg(l,a)))&&(l=a,M=_)}a=a.next}while(a!==f);return l}(r,e);if(!t)return e;let n=Qm(t,r);return ws(n,n.next),ws(t,t.next)}function jg(r,e){return mn(r.prev,r,e.prev)<0&&mn(e.next,r,r.next)<0}function rd(r,e,t,n,i){return(r=1431655765&((r=858993459&((r=252645135&((r=16711935&((r=(r-t)*i|0)|r<<8))|r<<4))|r<<2))|r<<1))|(e=1431655765&((e=858993459&((e=252645135&((e=16711935&((e=(e-n)*i|0)|e<<8))|e<<4))|e<<2))|e<<1))<<1}function Xg(r){let e=r,t=r;do(e.x<t.x||e.x===t.x&&e.y<t.y)&&(t=e),e=e.next;while(e!==r);return t}function Km(r,e,t,n,i,s,a,o){return(i-a)*(e-o)>=(r-a)*(s-o)&&(r-a)*(n-o)>=(t-a)*(e-o)&&(t-a)*(s-o)>=(i-a)*(n-o)}function Co(r,e,t,n,i,s,a,o){return!(r===a&&e===o)&&Km(r,e,t,n,i,s,a,o)}function qg(r,e){return r.next.i!==e.i&&r.prev.i!==e.i&&!function(t,n){let i=t;do{if(i.i!==t.i&&i.next.i!==t.i&&i.i!==n.i&&i.next.i!==n.i&&$m(i,i.next,t,n))return!0;i=i.next}while(i!==t);return!1}(r,e)&&($o(r,e)&&$o(e,r)&&function(t,n){let i=t,s=!1,a=(t.x+n.x)/2,o=(t.y+n.y)/2;do i.y>o!=i.next.y>o&&i.next.y!==i.y&&a<(i.next.x-i.x)*(o-i.y)/(i.next.y-i.y)+i.x&&(s=!s),i=i.next;while(i!==t);return s}(r,e)&&(mn(r.prev,r,e.prev)||mn(r,e.prev,e))||Ra(r,e)&&mn(r.prev,r,r.next)>0&&mn(e.prev,e,e.next)>0)}function mn(r,e,t){return(e.y-r.y)*(t.x-e.x)-(e.x-r.x)*(t.y-e.y)}function Ra(r,e){return r.x===e.x&&r.y===e.y}function $m(r,e,t,n){let i=vc(mn(r,e,t)),s=vc(mn(r,e,n)),a=vc(mn(t,n,r)),o=vc(mn(t,n,e));return i!==s&&a!==o||!(i!==0||!gc(r,t,e))||!(s!==0||!gc(r,n,e))||!(a!==0||!gc(t,r,n))||!(o!==0||!gc(t,e,n))}function gc(r,e,t){return e.x<=Math.max(r.x,t.x)&&e.x>=Math.min(r.x,t.x)&&e.y<=Math.max(r.y,t.y)&&e.y>=Math.min(r.y,t.y)}function vc(r){return r>0?1:r<0?-1:0}function $o(r,e){return mn(r.prev,r,r.next)<0?mn(r,e,r.next)>=0&&mn(r,r.prev,e)>=0:mn(r,e,r.prev)<0||mn(r,r.next,e)<0}function Qm(r,e){let t=sd(r.i,r.x,r.y),n=sd(e.i,e.x,e.y),i=r.next,s=e.prev;return r.next=e,e.prev=r,t.next=i,i.prev=t,n.next=t,t.prev=n,s.next=n,n.prev=s,n}function $f(r,e,t,n){let i=sd(r,e,t);return n?(i.next=n.next,i.prev=n,n.next.prev=i,n.next=i):(i.prev=i,i.next=i),i}function Qo(r){r.next.prev=r.prev,r.prev.next=r.next,r.prevZ&&(r.prevZ.nextZ=r.nextZ),r.nextZ&&(r.nextZ.prevZ=r.prevZ)}function sd(r,e,t){return{i:r,x:e,y:t,prev:null,next:null,z:0,prevZ:null,nextZ:null,steiner:!1}}var ad=class{static triangulate(e,t,n=2){return Bg(e,t,n)}},ir=class r{static area(e){let t=e.length,n=0;for(let i=t-1,s=0;s<t;i=s++)n+=e[i].x*e[s].y-e[s].x*e[i].y;return .5*n}static isClockWise(e){return r.area(e)<0}static triangulateShape(e,t){let n=[],i=[],s=[];Qf(e),em(n,e);let a=e.length;t.forEach(Qf);for(let h=0;h<t.length;h++)i.push(a),a+=t[h].length,em(n,t[h]);let o=ad.triangulate(n,i);for(let h=0;h<o.length;h+=3)s.push(o.slice(h,h+3));return s}};function Qf(r){let e=r.length;e>2&&r[e-1].equals(r[0])&&r.pop()}function em(r,e){for(let t=0;t<e.length;t++)r.push(e[t].x),r.push(e[t].y)}var Gc=class r extends Lt{constructor(e=new Jo([new Oe(.5,.5),new Oe(-.5,.5),new Oe(-.5,-.5),new Oe(.5,-.5)]),t={}){super(),this.type="ExtrudeGeometry",this.parameters={shapes:e,options:t},e=Array.isArray(e)?e:[e];let n=this,i=[],s=[];for(let o=0,h=e.length;o<h;o++)a(e[o]);function a(o){let h=[],l=t.curveSegments!==void 0?t.curveSegments:12,d=t.steps!==void 0?t.steps:1,f=t.depth!==void 0?t.depth:1,v=t.bevelEnabled===void 0||t.bevelEnabled,g=t.bevelThickness!==void 0?t.bevelThickness:.2,M=t.bevelSize!==void 0?t.bevelSize:g-.1,_=t.bevelOffset!==void 0?t.bevelOffset:0,u=t.bevelSegments!==void 0?t.bevelSegments:3,m=t.extrudePath,x=t.UVGenerator!==void 0?t.UVGenerator:Yg,S,w,A,R,O,H=!1;if(m){S=m.getSpacedPoints(d),H=!0,v=!1;let q=!!m.isCatmullRomCurve3&&m.closed;w=m.computeFrenetFrames(d,q),A=new P,R=new P,O=new P}v||(u=0,g=0,M=0,_=0);let U=o.extractPoints(l),j=U.shape,J=U.holes;if(!ir.isClockWise(j)){j=j.reverse();for(let q=0,C=J.length;q<C;q++){let z=J[q];ir.isClockWise(z)&&(J[q]=z.reverse())}}function Q(q){let C=10000000000000001e-36,z=q[0];for(let ee=1;ee<=q.length;ee++){let te=ee%q.length,be=q[te],xe=be.x-z.x,pe=be.y-z.y,Ie=xe*xe+pe*pe,we=Math.max(Math.abs(be.x),Math.abs(be.y),Math.abs(z.x),Math.abs(z.y));Ie<=C*we*we?(q.splice(te,1),ee--):z=be}}Q(j),J.forEach(Q);let $=J.length,ie=j;for(let q=0;q<$;q++){let C=J[q];j=j.concat(C)}function ae(q,C,z){return C||_t("ExtrudeGeometry: vec does not exist"),q.clone().addScaledVector(C,z)}let he=j.length;function ne(q,C,z){let ee,te,be,xe=q.x-C.x,pe=q.y-C.y,Ie=z.x-q.x,we=z.y-q.y,Ae=xe*xe+pe*pe,Ce=xe*we-pe*Ie;if(Math.abs(Ce)>Number.EPSILON){let De=Math.sqrt(Ae),Qe=Math.sqrt(Ie*Ie+we*we),ft=C.x-pe/De,Ot=C.y+xe/De,St=((z.x-we/Qe-ft)*we-(z.y+Ie/Qe-Ot)*Ie)/(xe*we-pe*Ie);ee=ft+xe*St-q.x,te=Ot+pe*St-q.y;let Ye=ee*ee+te*te;if(Ye<=2)return new Oe(ee,te);be=Math.sqrt(Ye/2)}else{let De=!1;xe>Number.EPSILON?Ie>Number.EPSILON&&(De=!0):xe<-Number.EPSILON?Ie<-Number.EPSILON&&(De=!0):Math.sign(pe)===Math.sign(we)&&(De=!0),De?(ee=-pe,te=xe,be=Math.sqrt(Ae)):(ee=xe,te=pe,be=Math.sqrt(Ae/2))}return new Oe(ee/be,te/be)}let de=[];for(let q=0,C=ie.length,z=C-1,ee=q+1;q<C;q++,z++,ee++)z===C&&(z=0),ee===C&&(ee=0),de[q]=ne(ie[q],ie[z],ie[ee]);let ye=[],ke,Ee,Me=de.concat();for(let q=0,C=$;q<C;q++){let z=J[q];ke=[];for(let ee=0,te=z.length,be=te-1,xe=ee+1;ee<te;ee++,be++,xe++)be===te&&(be=0),xe===te&&(xe=0),ke[ee]=ne(z[ee],z[be],z[xe]);ye.push(ke),Me=Me.concat(ke)}if(u===0)Ee=ir.triangulateShape(ie,J);else{let q=[],C=[];for(let z=0;z<u;z++){let ee=z/u,te=g*Math.cos(ee*Math.PI/2),be=M*Math.sin(ee*Math.PI/2)+_;for(let xe=0,pe=ie.length;xe<pe;xe++){let Ie=ae(ie[xe],de[xe],be);He(Ie.x,Ie.y,-te),ee===0&&q.push(Ie)}for(let xe=0,pe=$;xe<pe;xe++){let Ie=J[xe];ke=ye[xe];let we=[];for(let Ae=0,Ce=Ie.length;Ae<Ce;Ae++){let De=ae(Ie[Ae],ke[Ae],be);He(De.x,De.y,-te),ee===0&&we.push(De)}ee===0&&C.push(we)}}Ee=ir.triangulateShape(q,C)}let _e=Ee.length,Fe=M+_;for(let q=0;q<he;q++){let C=v?ae(j[q],Me[q],Fe):j[q];H?(R.copy(w.normals[0]).multiplyScalar(C.x),A.copy(w.binormals[0]).multiplyScalar(C.y),O.copy(S[0]).add(R).add(A),He(O.x,O.y,O.z)):He(C.x,C.y,0)}for(let q=1;q<=d;q++)for(let C=0;C<he;C++){let z=v?ae(j[C],Me[C],Fe):j[C];H?(R.copy(w.normals[q]).multiplyScalar(z.x),A.copy(w.binormals[q]).multiplyScalar(z.y),O.copy(S[q]).add(R).add(A),He(O.x,O.y,O.z)):He(z.x,z.y,f/d*q)}for(let q=u-1;q>=0;q--){let C=q/u,z=g*Math.cos(C*Math.PI/2),ee=M*Math.sin(C*Math.PI/2)+_;for(let te=0,be=ie.length;te<be;te++){let xe=ae(ie[te],de[te],ee);He(xe.x,xe.y,f+z)}for(let te=0,be=J.length;te<be;te++){let xe=J[te];ke=ye[te];for(let pe=0,Ie=xe.length;pe<Ie;pe++){let we=ae(xe[pe],ke[pe],ee);H?He(we.x,we.y+S[d-1].y,S[d-1].x+z):He(we.x,we.y,f+z)}}}function Pe(q,C){let z=q.length;for(;--z>=0;){let ee=z,te=z-1;te<0&&(te=q.length-1);for(let be=0,xe=d+2*u;be<xe;be++){let pe=he*be,Ie=he*(be+1);D(C+ee+pe,C+te+pe,C+te+Ie,C+ee+Ie)}}}function He(q,C,z){h.push(q),h.push(C),h.push(z)}function $e(q,C,z){L(q),L(C),L(z);let ee=i.length/3,te=x.generateTopUV(n,i,ee-3,ee-2,ee-1);re(te[0]),re(te[1]),re(te[2])}function D(q,C,z,ee){L(q),L(C),L(ee),L(C),L(z),L(ee);let te=i.length/3,be=x.generateSideWallUV(n,i,te-6,te-3,te-2,te-1);re(be[0]),re(be[1]),re(be[3]),re(be[1]),re(be[2]),re(be[3])}function L(q){i.push(h[3*q+0]),i.push(h[3*q+1]),i.push(h[3*q+2])}function re(q){s.push(q.x),s.push(q.y)}(function(){let q=i.length/3;if(v){let C=0,z=he*C;for(let ee=0;ee<_e;ee++){let te=Ee[ee];$e(te[2]+z,te[1]+z,te[0]+z)}C=d+2*u,z=he*C;for(let ee=0;ee<_e;ee++){let te=Ee[ee];$e(te[0]+z,te[1]+z,te[2]+z)}}else{for(let C=0;C<_e;C++){let z=Ee[C];$e(z[2],z[1],z[0])}for(let C=0;C<_e;C++){let z=Ee[C];$e(z[0]+he*d,z[1]+he*d,z[2]+he*d)}}n.addGroup(q,i.length/3-q,0)})(),function(){let q=i.length/3,C=0;Pe(ie,C),C+=ie.length;for(let z=0,ee=J.length;z<ee;z++){let te=J[z];Pe(te,C),C+=te.length}n.addGroup(q,i.length/3-q,1)}()}this.setAttribute("position",new tt(i,3)),this.setAttribute("uv",new tt(s,2)),this.computeVertexNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n,i){if(i.shapes=[],Array.isArray(t))for(let s=0,a=t.length;s<a;s++){let o=t[s];i.shapes.push(o.uuid)}else i.shapes.push(t.uuid);return i.options=Object.assign({},n),n.extrudePath!==void 0&&(i.options.extrudePath=n.extrudePath.toJSON()),i}(this.parameters.shapes,this.parameters.options,e)}static fromJSON(e,t){let n=[];for(let s=0,a=e.shapes.length;s<a;s++){let o=t[e.shapes[s]];n.push(o)}let i=e.options.extrudePath;return i!==void 0&&(e.options.extrudePath=new Hc[i.type]().fromJSON(i)),new r(n,e.options)}},Yg={generateTopUV:function(r,e,t,n,i){let s=e[3*t],a=e[3*t+1],o=e[3*n],h=e[3*n+1],l=e[3*i],d=e[3*i+1];return[new Oe(s,a),new Oe(o,h),new Oe(l,d)]},generateSideWallUV:function(r,e,t,n,i,s){let a=e[3*t],o=e[3*t+1],h=e[3*t+2],l=e[3*n],d=e[3*n+1],f=e[3*n+2],v=e[3*i],g=e[3*i+1],M=e[3*i+2],_=e[3*s],u=e[3*s+1],m=e[3*s+2];return Math.abs(o-d)<Math.abs(a-l)?[new Oe(a,1-h),new Oe(l,1-f),new Oe(v,1-M),new Oe(_,1-m)]:[new Oe(o,1-h),new Oe(d,1-f),new Oe(g,1-M),new Oe(u,1-m)]}},Wc=class r extends ts{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2;super([-1,n,0,1,n,0,-1,-n,0,1,-n,0,0,-1,n,0,1,n,0,-1,-n,0,1,-n,n,0,-1,n,0,1,-n,0,-1,-n,0,1],[0,11,5,0,5,1,0,1,7,0,7,10,0,10,11,1,5,9,5,11,4,11,10,2,10,7,6,7,1,8,3,9,4,3,4,2,3,2,6,3,6,8,3,8,9,4,9,5,2,4,11,6,2,10,8,6,7,9,8,1],e,t),this.type="IcosahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},jc=class r extends Lt{constructor(e=[new Oe(0,-.5),new Oe(.5,0),new Oe(0,.5)],t=12,n=0,i=2*Math.PI){super(),this.type="LatheGeometry",this.parameters={points:e,segments:t,phiStart:n,phiLength:i},t=Math.floor(t),i=It(i,0,2*Math.PI);let s=[],a=[],o=[],h=[],l=[],d=1/t,f=new P,v=new Oe,g=new P,M=new P,_=new P,u=0,m=0;for(let x=0;x<=e.length-1;x++)switch(x){case 0:u=e[x+1].x-e[x].x,m=e[x+1].y-e[x].y,g.x=1*m,g.y=-u,g.z=0*m,_.copy(g),g.normalize(),h.push(g.x,g.y,g.z);break;case e.length-1:h.push(_.x,_.y,_.z);break;default:u=e[x+1].x-e[x].x,m=e[x+1].y-e[x].y,g.x=1*m,g.y=-u,g.z=0*m,M.copy(g),g.x+=_.x,g.y+=_.y,g.z+=_.z,g.normalize(),h.push(g.x,g.y,g.z),_.copy(M)}for(let x=0;x<=t;x++){let S=n+x*d*i,w=Math.sin(S),A=Math.cos(S);for(let R=0;R<=e.length-1;R++){f.x=e[R].x*w,f.y=e[R].y,f.z=e[R].x*A,a.push(f.x,f.y,f.z),v.x=x/t,v.y=R/(e.length-1),o.push(v.x,v.y);let O=h[3*R+0]*w,H=h[3*R+1],U=h[3*R+0]*A;l.push(O,H,U)}}for(let x=0;x<t;x++)for(let S=0;S<e.length-1;S++){let w=S+x*e.length,A=w,R=w+e.length,O=w+e.length+1,H=w+1;s.push(A,R,H),s.push(O,H,R)}this.setIndex(s),this.setAttribute("position",new tt(a,3)),this.setAttribute("uv",new tt(o,2)),this.setAttribute("normal",new tt(l,3))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.points,e.segments,e.phiStart,e.phiLength)}},Xc=class r extends ts{constructor(e=1,t=0){super([1,0,0,-1,0,0,0,1,0,0,-1,0,0,0,1,0,0,-1],[0,2,4,0,4,3,0,3,5,0,5,2,1,2,5,1,5,3,1,3,4,1,4,2],e,t),this.type="OctahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Si=class r extends Lt{constructor(e=1,t=1,n=1,i=1){super(),this.type="PlaneGeometry",this.parameters={width:e,height:t,widthSegments:n,heightSegments:i};let s=e/2,a=t/2,o=Math.floor(n),h=Math.floor(i),l=o+1,d=h+1,f=e/o,v=t/h,g=[],M=[],_=[],u=[];for(let m=0;m<d;m++){let x=m*v-a;for(let S=0;S<l;S++){let w=S*f-s;M.push(w,-x,0),_.push(0,0,1),u.push(S/o),u.push(1-m/h)}}for(let m=0;m<h;m++)for(let x=0;x<o;x++){let S=x+l*m,w=x+l*(m+1),A=x+1+l*(m+1),R=x+1+l*m;g.push(S,w,R),g.push(w,A,R)}this.setIndex(g),this.setAttribute("position",new tt(M,3)),this.setAttribute("normal",new tt(_,3)),this.setAttribute("uv",new tt(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.widthSegments,e.heightSegments)}},qc=class r extends Lt{constructor(e=.5,t=1,n=32,i=1,s=0,a=2*Math.PI){super(),this.type="RingGeometry",this.parameters={innerRadius:e,outerRadius:t,thetaSegments:n,phiSegments:i,thetaStart:s,thetaLength:a},n=Math.max(3,n);let o=[],h=[],l=[],d=[],f=e,v=(t-e)/(i=Math.max(1,i)),g=new P,M=new Oe;for(let _=0;_<=i;_++){for(let u=0;u<=n;u++){let m=s+u/n*a;g.x=f*Math.cos(m),g.y=f*Math.sin(m),h.push(g.x,g.y,g.z),l.push(0,0,1),M.x=(g.x/t+1)/2,M.y=(g.y/t+1)/2,d.push(M.x,M.y)}f+=v}for(let _=0;_<i;_++){let u=_*(n+1);for(let m=0;m<n;m++){let x=m+u,S=x,w=x+n+1,A=x+n+2,R=x+1;o.push(S,w,R),o.push(w,A,R)}}this.setIndex(o),this.setAttribute("position",new tt(h,3)),this.setAttribute("normal",new tt(l,3)),this.setAttribute("uv",new tt(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.innerRadius,e.outerRadius,e.thetaSegments,e.phiSegments,e.thetaStart,e.thetaLength)}},Yc=class r extends Lt{constructor(e=new Jo([new Oe(0,.5),new Oe(-.5,-.5),new Oe(.5,-.5)]),t=12){super(),this.type="ShapeGeometry",this.parameters={shapes:e,curveSegments:t};let n=[],i=[],s=[],a=[],o=0,h=0;if(Array.isArray(e)===!1)l(e);else for(let d=0;d<e.length;d++)l(e[d]),this.addGroup(o,h,d),o+=h,h=0;function l(d){let f=i.length/3,v=d.extractPoints(t),g=v.shape,M=v.holes;ir.isClockWise(g)===!1&&(g=g.reverse());for(let u=0,m=M.length;u<m;u++){let x=M[u];ir.isClockWise(x)===!0&&(M[u]=x.reverse())}let _=ir.triangulateShape(g,M);for(let u=0,m=M.length;u<m;u++){let x=M[u];g=g.concat(x)}for(let u=0,m=g.length;u<m;u++){let x=g[u];i.push(x.x,x.y,0),s.push(0,0,1),a.push(x.x,x.y)}for(let u=0,m=_.length;u<m;u++){let x=_[u],S=x[0]+f,w=x[1]+f,A=x[2]+f;n.push(S,w,A),h+=3}}this.setIndex(n),this.setAttribute("position",new tt(i,3)),this.setAttribute("normal",new tt(s,3)),this.setAttribute("uv",new tt(a,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n){if(n.shapes=[],Array.isArray(t))for(let i=0,s=t.length;i<s;i++){let a=t[i];n.shapes.push(a.uuid)}else n.shapes.push(t.uuid);return n}(this.parameters.shapes,e)}static fromJSON(e,t){let n=[];for(let i=0,s=e.shapes.length;i<s;i++){let a=t[e.shapes[i]];n.push(a)}return new r(n,e.curveSegments)}},Zc=class r extends Lt{constructor(e=1,t=32,n=16,i=0,s=2*Math.PI,a=0,o=Math.PI){super(),this.type="SphereGeometry",this.parameters={radius:e,widthSegments:t,heightSegments:n,phiStart:i,phiLength:s,thetaStart:a,thetaLength:o},t=Math.max(3,Math.floor(t)),n=Math.max(2,Math.floor(n));let h=Math.min(a+o,Math.PI),l=0,d=[],f=new P,v=new P,g=[],M=[],_=[],u=[];for(let m=0;m<=n;m++){let x=[],S=m/n,w=0;m===0&&a===0?w=.5/t:m===n&&h===Math.PI&&(w=-.5/t);for(let A=0;A<=t;A++){let R=A/t;f.x=-e*Math.cos(i+R*s)*Math.sin(a+S*o),f.y=e*Math.cos(a+S*o),f.z=e*Math.sin(i+R*s)*Math.sin(a+S*o),M.push(f.x,f.y,f.z),v.copy(f).normalize(),_.push(v.x,v.y,v.z),u.push(R+w,1-S),x.push(l++)}d.push(x)}for(let m=0;m<n;m++)for(let x=0;x<t;x++){let S=d[m][x+1],w=d[m][x],A=d[m+1][x],R=d[m+1][x+1];(m!==0||a>0)&&g.push(S,w,R),(m!==n-1||h<Math.PI)&&g.push(w,A,R)}this.setIndex(g),this.setAttribute("position",new tt(M,3)),this.setAttribute("normal",new tt(_,3)),this.setAttribute("uv",new tt(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.widthSegments,e.heightSegments,e.phiStart,e.phiLength,e.thetaStart,e.thetaLength)}},Jc=class r extends ts{constructor(e=1,t=0){super([1,1,1,-1,-1,1,-1,1,-1,1,-1,-1],[2,1,0,0,3,2,1,3,0,2,3,1],e,t),this.type="TetrahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Kc=class r extends Lt{constructor(e=1,t=.4,n=12,i=48,s=2*Math.PI,a=0,o=2*Math.PI){super(),this.type="TorusGeometry",this.parameters={radius:e,tube:t,radialSegments:n,tubularSegments:i,arc:s,thetaStart:a,thetaLength:o},n=Math.floor(n),i=Math.floor(i);let h=[],l=[],d=[],f=[],v=new P,g=new P,M=new P;for(let _=0;_<=n;_++){let u=a+_/n*o;for(let m=0;m<=i;m++){let x=m/i*s;g.x=(e+t*Math.cos(u))*Math.cos(x),g.y=(e+t*Math.cos(u))*Math.sin(x),g.z=t*Math.sin(u),l.push(g.x,g.y,g.z),v.x=e*Math.cos(x),v.y=e*Math.sin(x),M.subVectors(g,v).normalize(),d.push(M.x,M.y,M.z),f.push(m/i),f.push(_/n)}}for(let _=1;_<=n;_++)for(let u=1;u<=i;u++){let m=(i+1)*_+u-1,x=(i+1)*(_-1)+u-1,S=(i+1)*(_-1)+u,w=(i+1)*_+u;h.push(m,x,w),h.push(x,S,w)}this.setIndex(h),this.setAttribute("position",new tt(l,3)),this.setAttribute("normal",new tt(d,3)),this.setAttribute("uv",new tt(f,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.radialSegments,e.tubularSegments,e.arc)}},$c=class r extends Lt{constructor(e=1,t=.4,n=64,i=8,s=2,a=3){super(),this.type="TorusKnotGeometry",this.parameters={radius:e,tube:t,tubularSegments:n,radialSegments:i,p:s,q:a},n=Math.floor(n),i=Math.floor(i);let o=[],h=[],l=[],d=[],f=new P,v=new P,g=new P,M=new P,_=new P,u=new P,m=new P;for(let S=0;S<=n;++S){let w=S/n*s*Math.PI*2;x(w,s,a,e,g),x(w+.01,s,a,e,M),u.subVectors(M,g),m.addVectors(M,g),_.crossVectors(u,m),m.crossVectors(_,u),_.normalize(),m.normalize();for(let A=0;A<=i;++A){let R=A/i*Math.PI*2,O=-t*Math.cos(R),H=t*Math.sin(R);f.x=g.x+(O*m.x+H*_.x),f.y=g.y+(O*m.y+H*_.y),f.z=g.z+(O*m.z+H*_.z),h.push(f.x,f.y,f.z),v.subVectors(f,g).normalize(),l.push(v.x,v.y,v.z),d.push(S/n),d.push(A/i)}}for(let S=1;S<=n;S++)for(let w=1;w<=i;w++){let A=(i+1)*(S-1)+(w-1),R=(i+1)*S+(w-1),O=(i+1)*S+w,H=(i+1)*(S-1)+w;o.push(A,R,H),o.push(R,O,H)}function x(S,w,A,R,O){let H=Math.cos(S),U=Math.sin(S),j=A/w*S,J=Math.cos(j);O.x=R*(2+J)*.5*H,O.y=R*(2+J)*U*.5,O.z=R*Math.sin(j)*.5}this.setIndex(o),this.setAttribute("position",new tt(h,3)),this.setAttribute("normal",new tt(l,3)),this.setAttribute("uv",new tt(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.tubularSegments,e.radialSegments,e.p,e.q)}},Qc=class r extends Lt{constructor(e=new Ts(new P(-1,-1,0),new P(-1,1,0),new P(1,1,0)),t=64,n=1,i=8,s=!1){super(),this.type="TubeGeometry",this.parameters={path:e,tubularSegments:t,radius:n,radialSegments:i,closed:s};let a=e.computeFrenetFrames(t,s);this.tangents=a.tangents,this.normals=a.normals,this.binormals=a.binormals;let o=new P,h=new P,l=new Oe,d=new P,f=[],v=[],g=[],M=[];function _(u){d=e.getPointAt(u/t,d);let m=a.normals[u],x=a.binormals[u];for(let S=0;S<=i;S++){let w=S/i*Math.PI*2,A=Math.sin(w),R=-Math.cos(w);h.x=R*m.x+A*x.x,h.y=R*m.y+A*x.y,h.z=R*m.z+A*x.z,h.normalize(),v.push(h.x,h.y,h.z),o.x=d.x+n*h.x,o.y=d.y+n*h.y,o.z=d.z+n*h.z,f.push(o.x,o.y,o.z)}}(function(){for(let u=0;u<t;u++)_(u);_(s===!1?t:0),function(){for(let u=0;u<=t;u++)for(let m=0;m<=i;m++)l.x=u/t,l.y=m/i,g.push(l.x,l.y)}(),function(){for(let u=1;u<=t;u++)for(let m=1;m<=i;m++){let x=(i+1)*(u-1)+(m-1),S=(i+1)*u+(m-1),w=(i+1)*u+m,A=(i+1)*(u-1)+m;M.push(x,S,A),M.push(S,w,A)}}()})(),this.setIndex(M),this.setAttribute("position",new tt(f,3)),this.setAttribute("normal",new tt(v,3)),this.setAttribute("uv",new tt(g,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return e.path=this.parameters.path.toJSON(),e}static fromJSON(e){return new r(new Hc[e.path.type]().fromJSON(e.path),e.tubularSegments,e.radius,e.radialSegments,e.closed)}},eh=class extends Lt{constructor(e=null){if(super(),this.type="WireframeGeometry",this.parameters={geometry:e},e!==null){let t=[],n=new Set,i=new P,s=new P;if(e.index!==null){let a=e.attributes.position,o=e.index,h=e.groups;h.length===0&&(h=[{start:0,count:o.count,materialIndex:0}]);for(let l=0,d=h.length;l<d;++l){let f=h[l],v=f.start;for(let g=v,M=v+f.count;g<M;g+=3)for(let _=0;_<3;_++){let u=o.getX(g+_),m=o.getX(g+(_+1)%3);i.fromBufferAttribute(a,u),s.fromBufferAttribute(a,m),tm(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}}else{let a=e.attributes.position;for(let o=0,h=a.count/3;o<h;o++)for(let l=0;l<3;l++){let d=3*o+l,f=3*o+(l+1)%3;i.fromBufferAttribute(a,d),s.fromBufferAttribute(a,f),tm(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}this.setAttribute("position",new tt(t,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}};function tm(r,e,t){let n=`${r.x},${r.y},${r.z}-${e.x},${e.y},${e.z}`,i=`${e.x},${e.y},${e.z}-${r.x},${r.y},${r.z}`;return t.has(n)!==!0&&t.has(i)!==!0&&(t.add(n),t.add(i),!0)}var B_=Object.freeze({__proto__:null,BoxGeometry:si,CapsuleGeometry:Dc,CircleGeometry:Uc,ConeGeometry:Nc,CylinderGeometry:Wo,DodecahedronGeometry:Fc,EdgesGeometry:Oc,ExtrudeGeometry:Gc,IcosahedronGeometry:Wc,LatheGeometry:jc,OctahedronGeometry:Xc,PlaneGeometry:Si,PolyhedronGeometry:ts,RingGeometry:qc,ShapeGeometry:Yc,SphereGeometry:Zc,TetrahedronGeometry:Jc,TorusGeometry:Kc,TorusKnotGeometry:$c,TubeGeometry:Qc,WireframeGeometry:eh});function Os(r){let e={};for(let t in r){e[t]={};for(let n in r[t]){let i=r[t][n];i&&(i.isColor||i.isMatrix3||i.isMatrix4||i.isVector2||i.isVector3||i.isVector4||i.isTexture||i.isQuaternion)?i.isRenderTargetTexture?(pt("UniformsUtils: Textures of render targets cannot be cloned via cloneUniforms() or mergeUniforms()."),e[t][n]=null):e[t][n]=i.clone():Array.isArray(i)?e[t][n]=i.slice():e[t][n]=i}}return e}function Kn(r){let e={};for(let t=0;t<r.length;t++){let n=Os(r[t]);for(let i in n)e[i]=n[i]}return e}function fp(r){let e=r.getRenderTarget();return e===null?r.outputColorSpace:e.isXRRenderTarget===!0?e.texture.colorSpace:Gt.workingColorSpace}var e0={clone:Os,merge:Kn},ai=class extends ji{constructor(e){super(),this.isShaderMaterial=!0,this.type="ShaderMaterial",this.defines={},this.uniforms={},this.uniformsGroups=[],this.vertexShader=`void main() {
	gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
}`,this.fragmentShader=`void main() {
	gl_FragColor = vec4( 1.0, 0.0, 0.0, 1.0 );
}`,this.linewidth=1,this.wireframe=!1,this.wireframeLinewidth=1,this.fog=!1,this.lights=!1,this.clipping=!1,this.forceSinglePass=!0,this.extensions={clipCullDistance:!1,multiDraw:!1},this.defaultAttributeValues={color:[1,1,1],uv:[0,0],uv1:[0,0]},this.index0AttributeName=void 0,this.uniformsNeedUpdate=!1,this.glslVersion=null,e!==void 0&&this.setValues(e)}copy(e){return super.copy(e),this.fragmentShader=e.fragmentShader,this.vertexShader=e.vertexShader,this.uniforms=Os(e.uniforms),this.uniformsGroups=function(t){let n=[];for(let i=0;i<t.length;i++)n.push(t[i].clone());return n}(e.uniformsGroups),this.defines=Object.assign({},e.defines),this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.fog=e.fog,this.lights=e.lights,this.clipping=e.clipping,this.extensions=Object.assign({},e.extensions),this.glslVersion=e.glslVersion,this.defaultAttributeValues=Object.assign({},e.defaultAttributeValues),this.index0AttributeName=e.index0AttributeName,this.uniformsNeedUpdate=e.uniformsNeedUpdate,this}toJSON(e){let t=super.toJSON(e);t.glslVersion=this.glslVersion,t.uniforms={};for(let i in this.uniforms){let s=this.uniforms[i].value;s&&s.isTexture?t.uniforms[i]={type:"t",value:s.toJSON(e).uuid}:s&&s.isColor?t.uniforms[i]={type:"c",value:s.getHex()}:s&&s.isVector2?t.uniforms[i]={type:"v2",value:s.toArray()}:s&&s.isVector3?t.uniforms[i]={type:"v3",value:s.toArray()}:s&&s.isVector4?t.uniforms[i]={type:"v4",value:s.toArray()}:s&&s.isMatrix3?t.uniforms[i]={type:"m3",value:s.toArray()}:s&&s.isMatrix4?t.uniforms[i]={type:"m4",value:s.toArray()}:t.uniforms[i]={value:s}}Object.keys(this.defines).length>0&&(t.defines=this.defines),t.vertexShader=this.vertexShader,t.fragmentShader=this.fragmentShader,t.lights=this.lights,t.clipping=this.clipping;let n={};for(let i in this.extensions)this.extensions[i]===!0&&(n[i]=!0);return Object.keys(n).length>0&&(t.extensions=n),t}},th=class extends ai{constructor(e){super(e),this.isRawShaderMaterial=!0,this.type="RawShaderMaterial"}},oi=class extends ji{constructor(e){super(),this.isMeshStandardMaterial=!0,this.type="MeshStandardMaterial",this.defines={STANDARD:""},this.color=new Ze(16777215),this.roughness=1,this.metalness=0,this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new Ze(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Oe(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.roughnessMap=null,this.metalnessMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Bn,this.envMapIntensity=1,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.defines={STANDARD:""},this.color.copy(e.color),this.roughness=e.roughness,this.metalness=e.metalness,this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.roughnessMap=e.roughnessMap,this.metalnessMap=e.metalnessMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.envMapIntensity=e.envMapIntensity,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}};var As=class extends ji{constructor(e){super(),this.isMeshLambertMaterial=!0,this.type="MeshLambertMaterial",this.color=new Ze(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new Ze(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Oe(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Bn,this.combine=0,this.reflectivity=1,this.envMapIntensity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.envMapIntensity=e.envMapIntensity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}},nh=class extends ji{constructor(e){super(),this.isMeshDepthMaterial=!0,this.type="MeshDepthMaterial",this.depthPacking=3200,this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.wireframe=!1,this.wireframeLinewidth=1,this.setValues(e)}copy(e){return super.copy(e),this.depthPacking=e.depthPacking,this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this}},ih=class extends ji{constructor(e){super(),this.isMeshDistanceMaterial=!0,this.type="MeshDistanceMaterial",this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.setValues(e)}copy(e){return super.copy(e),this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this}};function _c(r,e){return r&&r.constructor!==e?typeof e.BYTES_PER_ELEMENT=="number"?new e(r):Array.prototype.slice.call(r):r}var ns=class{constructor(e,t,n,i){this.parameterPositions=e,this._cachedIndex=0,this.resultBuffer=i!==void 0?i:new t.constructor(n),this.sampleValues=t,this.valueSize=n,this.settings=null,this.DefaultSettings_={}}evaluate(e){let t=this.parameterPositions,n=this._cachedIndex,i=t[n],s=t[n-1];n:{e:{let a;t:{i:if(!(e<i)){for(let o=n+2;;){if(i===void 0){if(e<s)break i;return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}if(n===o)break;if(s=i,i=t[++n],e<i)break e}a=t.length;break t}if(!(e>=s)){let o=t[1];e<o&&(n=2,s=o);for(let h=n-2;;){if(s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(n===h)break;if(i=s,s=t[--n-1],e>=s)break e}a=n,n=0;break t}break n}for(;n<a;){let o=n+a>>>1;e<t[o]?a=o:n=o+1}if(i=t[n],s=t[n-1],s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(i===void 0)return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}this._cachedIndex=n,this.intervalChanged_(n,s,i)}return this.interpolate_(n,s,e,i)}getSettings_(){return this.settings||this.DefaultSettings_}copySampleValue_(e){let t=this.resultBuffer,n=this.sampleValues,i=this.valueSize,s=e*i;for(let a=0;a!==i;++a)t[a]=n[s+a];return t}interpolate_(){throw new Error("call to abstract method")}intervalChanged_(){}},rh=class extends ns{constructor(e,t,n,i){super(e,t,n,i),this._weightPrev=-0,this._offsetPrev=-0,this._weightNext=-0,this._offsetNext=-0,this.DefaultSettings_={endingStart:Ku,endingEnd:Ku}}intervalChanged_(e,t,n){let i=this.parameterPositions,s=e-2,a=e+1,o=i[s],h=i[a];if(o===void 0)switch(this.getSettings_().endingStart){case $u:s=e,o=2*t-n;break;case Qu:s=i.length-2,o=t+i[s]-i[s+1];break;default:s=e,o=n}if(h===void 0)switch(this.getSettings_().endingEnd){case $u:a=e,h=2*n-t;break;case Qu:a=1,h=n+i[1]-i[0];break;default:a=e-1,h=t}let l=.5*(n-t),d=this.valueSize;this._weightPrev=l/(t-o),this._weightNext=l/(h-n),this._offsetPrev=s*d,this._offsetNext=a*d}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=this._offsetPrev,f=this._offsetNext,v=this._weightPrev,g=this._weightNext,M=(n-t)/(i-t),_=M*M,u=_*M,m=-v*u+2*v*_-v*M,x=(1+v)*u+(-1.5-2*v)*_+(-.5+v)*M+1,S=(-1-g)*u+(1.5+g)*_+.5*M,w=g*u-g*_;for(let A=0;A!==o;++A)s[A]=m*a[d+A]+x*a[l+A]+S*a[h+A]+w*a[f+A];return s}},sh=class extends ns{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=(n-t)/(i-t),f=1-d;for(let v=0;v!==o;++v)s[v]=a[l+v]*f+a[h+v]*d;return s}},ah=class extends ns{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e){return this.copySampleValue_(e-1)}},oh=class extends ns{interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=this.settings||this.DefaultSettings_,f=d.inTangents,v=d.outTangents;if(!f||!v){let _=(n-t)/(i-t),u=1-_;for(let m=0;m!==o;++m)s[m]=a[l+m]*u+a[h+m]*_;return s}let g=2*o,M=e-1;for(let _=0;_!==o;++_){let u=a[l+_],m=a[h+_],x=M*g+2*_,S=v[x],w=v[x+1],A=e*g+2*_,R=f[A],O=f[A+1],H,U,j,J,Q,$=(n-t)/(i-t);for(let ie=0;ie<8;ie++){H=$*$,U=H*$,j=1-$,J=j*j,Q=J*j;let ae=Q*t+3*J*$*S+3*j*H*R+U*i-n;if(Math.abs(ae)<1e-10)break;let he=3*J*(S-t)+6*j*$*(R-S)+3*H*(i-R);if(Math.abs(he)<1e-10)break;$-=ae/he,$=Math.max(0,Math.min(1,$))}s[_]=Q*u+3*J*$*w+3*j*H*O+U*m}return s}},yi=class{constructor(e,t,n,i){if(e===void 0)throw new Error("THREE.KeyframeTrack: track name is undefined");if(t===void 0||t.length===0)throw new Error("THREE.KeyframeTrack: no keyframes in track named "+e);this.name=e,this.times=_c(t,this.TimeBufferType),this.values=_c(n,this.ValueBufferType),this.setInterpolation(i||this.DefaultInterpolation)}static toJSON(e){let t=e.constructor,n;if(t.toJSON!==this.toJSON)n=t.toJSON(e);else{n={name:e.name,times:_c(e.times,Array),values:_c(e.values,Array)};let i=e.getInterpolation();i!==e.DefaultInterpolation&&(n.interpolation=i)}return n.type=e.ValueTypeName,n}InterpolantFactoryMethodDiscrete(e){return new ah(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodLinear(e){return new sh(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodSmooth(e){return new rh(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodBezier(e){let t=new oh(this.times,this.values,this.getValueSize(),e);return this.settings&&(t.settings=this.settings),t}setInterpolation(e){let t;switch(e){case Lo:t=this.InterpolantFactoryMethodDiscrete;break;case Tc:t=this.InterpolantFactoryMethodLinear;break;case Mc:t=this.InterpolantFactoryMethodSmooth;break;case Ju:t=this.InterpolantFactoryMethodBezier}if(t===void 0){let n="unsupported interpolation for "+this.ValueTypeName+" keyframe track named "+this.name;if(this.createInterpolant===void 0){if(e===this.DefaultInterpolation)throw new Error(n);this.setInterpolation(this.DefaultInterpolation)}return pt("KeyframeTrack:",n),this}return this.createInterpolant=t,this}getInterpolation(){switch(this.createInterpolant){case this.InterpolantFactoryMethodDiscrete:return Lo;case this.InterpolantFactoryMethodLinear:return Tc;case this.InterpolantFactoryMethodSmooth:return Mc;case this.InterpolantFactoryMethodBezier:return Ju}}getValueSize(){return this.values.length/this.times.length}shift(e){if(e!==0){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]+=e}return this}scale(e){if(e!==1){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]*=e}return this}trim(e,t){let n=this.times,i=n.length,s=0,a=i-1;for(;s!==i&&n[s]<e;)++s;for(;a!==-1&&n[a]>t;)--a;if(++a,s!==0||a!==i){s>=a&&(a=Math.max(a,1),s=a-1);let o=this.getValueSize();this.times=n.slice(s,a),this.values=this.values.slice(s*o,a*o)}return this}validate(){let e=!0,t=this.getValueSize();t-Math.floor(t)!==0&&(_t("KeyframeTrack: Invalid value size in track.",this),e=!1);let n=this.times,i=this.values,s=n.length;s===0&&(_t("KeyframeTrack: Track is empty.",this),e=!1);let a=null;for(let o=0;o!==s;o++){let h=n[o];if(typeof h=="number"&&isNaN(h)){_t("KeyframeTrack: Time is not a valid number.",this,o,h),e=!1;break}if(a!==null&&a>h){_t("KeyframeTrack: Out of order keys.",this,o,h,a),e=!1;break}a=h}if(i!==void 0&&_g(i))for(let o=0,h=i.length;o!==h;++o){let l=i[o];if(isNaN(l)){_t("KeyframeTrack: Value is not a valid number.",this,o,l),e=!1;break}}return e}optimize(){let e=this.times.slice(),t=this.values.slice(),n=this.getValueSize(),i=this.getInterpolation()===Mc,s=e.length-1,a=1;for(let o=1;o<s;++o){let h=!1,l=e[o];if(l!==e[o+1]&&(o!==1||l!==e[0]))if(i)h=!0;else{let d=o*n,f=d-n,v=d+n;for(let g=0;g!==n;++g){let M=t[d+g];if(M!==t[f+g]||M!==t[v+g]){h=!0;break}}}if(h){if(o!==a){e[a]=e[o];let d=o*n,f=a*n;for(let v=0;v!==n;++v)t[f+v]=t[d+v]}++a}}if(s>0){e[a]=e[s];for(let o=s*n,h=a*n,l=0;l!==n;++l)t[h+l]=t[o+l];++a}return a!==e.length?(this.times=e.slice(0,a),this.values=t.slice(0,a*n)):(this.times=e,this.values=t),this}clone(){let e=this.times.slice(),t=this.values.slice(),n=new this.constructor(this.name,e,t);return n.createInterpolant=this.createInterpolant,n}};yi.prototype.ValueTypeName="",yi.prototype.TimeBufferType=Float32Array,yi.prototype.ValueBufferType=Float32Array,yi.prototype.DefaultInterpolation=Tc;var Zr=class extends yi{constructor(e,t,n){super(e,t,n)}};Zr.prototype.ValueTypeName="bool",Zr.prototype.ValueBufferType=Array,Zr.prototype.DefaultInterpolation=Lo,Zr.prototype.InterpolantFactoryMethodLinear=void 0,Zr.prototype.InterpolantFactoryMethodSmooth=void 0;var lh=class extends yi{constructor(e,t,n,i){super(e,t,n,i)}};lh.prototype.ValueTypeName="color";var ch=class extends yi{constructor(e,t,n,i){super(e,t,n,i)}};ch.prototype.ValueTypeName="number";var hh=class extends ns{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=(n-t)/(i-t),l=e*o;for(let d=l+o;l!==d;l+=4)un.slerpFlat(s,0,a,l-o,a,l,h);return s}},el=class extends yi{constructor(e,t,n,i){super(e,t,n,i)}InterpolantFactoryMethodLinear(e){return new hh(this.times,this.values,this.getValueSize(),e)}};el.prototype.ValueTypeName="quaternion",el.prototype.InterpolantFactoryMethodSmooth=void 0;var Jr=class extends yi{constructor(e,t,n){super(e,t,n)}};Jr.prototype.ValueTypeName="string",Jr.prototype.ValueBufferType=Array,Jr.prototype.DefaultInterpolation=Lo,Jr.prototype.InterpolantFactoryMethodLinear=void 0,Jr.prototype.InterpolantFactoryMethodSmooth=void 0;var uh=class extends yi{constructor(e,t,n,i){super(e,t,n,i)}};uh.prototype.ValueTypeName="vector";var bc={enabled:!1,files:{},add:function(r,e){this.enabled!==!1&&(nm(r)||(this.files[r]=e))},get:function(r){if(this.enabled!==!1&&!nm(r))return this.files[r]},remove:function(r){delete this.files[r]},clear:function(){this.files={}}};function nm(r){try{let e=r.slice(r.indexOf(":")+1);return new URL(e).protocol==="blob:"}catch{return!1}}var dh=class{constructor(e,t,n){let i=this,s,a=!1,o=0,h=0,l=[];this.onStart=void 0,this.onLoad=e,this.onProgress=t,this.onError=n,this._abortController=null,this.itemStart=function(d){h++,a===!1&&i.onStart!==void 0&&i.onStart(d,o,h),a=!0},this.itemEnd=function(d){o++,i.onProgress!==void 0&&i.onProgress(d,o,h),o===h&&(a=!1,i.onLoad!==void 0&&i.onLoad())},this.itemError=function(d){i.onError!==void 0&&i.onError(d)},this.resolveURL=function(d){return s?s(d):d},this.setURLModifier=function(d){return s=d,this},this.addHandler=function(d,f){return l.push(d,f),this},this.removeHandler=function(d){let f=l.indexOf(d);return f!==-1&&l.splice(f,2),this},this.getHandler=function(d){for(let f=0,v=l.length;f<v;f+=2){let g=l[f],M=l[f+1];if(g.global&&(g.lastIndex=0),g.test(d))return M}return null},this.abort=function(){return this.abortController.abort(),this._abortController=null,this}}get abortController(){return this._abortController||(this._abortController=new AbortController),this._abortController}},t0=new dh,Pa=class{constructor(e){this.manager=e!==void 0?e:t0,this.crossOrigin="anonymous",this.withCredentials=!1,this.path="",this.resourcePath="",this.requestHeader={},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}load(){}loadAsync(e,t){let n=this;return new Promise(function(i,s){n.load(e,i,t,s)})}parse(){}setCrossOrigin(e){return this.crossOrigin=e,this}setWithCredentials(e){return this.withCredentials=e,this}setPath(e){return this.path=e,this}setResourcePath(e){return this.resourcePath=e,this}setRequestHeader(e){return this.requestHeader=e,this}abort(){return this}};Pa.DEFAULT_MATERIAL_NAME="__DEFAULT";var ma=new WeakMap,ph=class extends Pa{constructor(e){super(e)}load(e,t,n,i){this.path!==void 0&&(e=this.path+e),e=this.manager.resolveURL(e);let s=this,a=bc.get(`image:${e}`);if(a!==void 0){if(a.complete===!0)s.manager.itemStart(e),setTimeout(function(){t&&t(a),s.manager.itemEnd(e)},0);else{let f=ma.get(a);f===void 0&&(f=[],ma.set(a,f)),f.push({onLoad:t,onError:i})}return a}let o=ba("img");function h(){d(),t&&t(this);let f=ma.get(this)||[];for(let v=0;v<f.length;v++){let g=f[v];g.onLoad&&g.onLoad(this)}ma.delete(this),s.manager.itemEnd(e)}function l(f){d(),i&&i(f),bc.remove(`image:${e}`);let v=ma.get(this)||[];for(let g=0;g<v.length;g++){let M=v[g];M.onError&&M.onError(f)}ma.delete(this),s.manager.itemError(e),s.manager.itemEnd(e)}function d(){o.removeEventListener("load",h,!1),o.removeEventListener("error",l,!1)}return o.addEventListener("load",h,!1),o.addEventListener("error",l,!1),e.slice(0,5)!=="data:"&&this.crossOrigin!==void 0&&(o.crossOrigin=this.crossOrigin),bc.add(`image:${e}`,o),s.manager.itemStart(e),o.src=e,o}};var tl=class extends Pa{constructor(e){super(e)}load(e,t,n,i){let s=new Zn,a=new ph(this.manager);return a.setCrossOrigin(this.crossOrigin),a.setPath(this.path),a.load(e,function(o){s.image=o,s.needsUpdate=!0,t!==void 0&&t(s)},n,i),s}},Cs=class extends bn{constructor(e,t=1){super(),this.isLight=!0,this.type="Light",this.color=new Ze(e),this.intensity=t}dispose(){this.dispatchEvent({type:"dispose"})}copy(e,t){return super.copy(e,t),this.color.copy(e.color),this.intensity=e.intensity,this}toJSON(e){let t=super.toJSON(e);return t.object.color=this.color.getHex(),t.object.intensity=this.intensity,t}},Rs=class extends Cs{constructor(e,t,n){super(e,n),this.isHemisphereLight=!0,this.type="HemisphereLight",this.position.copy(bn.DEFAULT_UP),this.updateMatrix(),this.groundColor=new Ze(t)}copy(e,t){return super.copy(e,t),this.groundColor.copy(e.groundColor),this}toJSON(e){let t=super.toJSON(e);return t.object.groundColor=this.groundColor.getHex(),t}},Yu=new at,im=new P,rm=new P,fh=class{constructor(e){this.camera=e,this.intensity=1,this.bias=0,this.biasNode=null,this.normalBias=0,this.radius=1,this.blurSamples=8,this.mapSize=new Oe(512,512),this.mapType=Ti,this.map=null,this.mapPass=null,this.matrix=new at,this.autoUpdate=!0,this.needsUpdate=!1,this._frustum=new $r,this._frameExtents=new Oe(1,1),this._viewportCount=1,this._viewports=[new sn(0,0,1,1)]}getViewportCount(){return this._viewportCount}getFrustum(){return this._frustum}updateMatrices(e){let t=this.camera,n=this.matrix;im.setFromMatrixPosition(e.matrixWorld),t.position.copy(im),rm.setFromMatrixPosition(e.target.matrixWorld),t.lookAt(rm),t.updateMatrixWorld(),Yu.multiplyMatrices(t.projectionMatrix,t.matrixWorldInverse),this._frustum.setFromProjectionMatrix(Yu,t.coordinateSystem,t.reversedDepth),t.coordinateSystem===Ma||t.reversedDepth?n.set(.5,0,0,.5,0,.5,0,.5,0,0,1,0,0,0,0,1):n.set(.5,0,0,.5,0,.5,0,.5,0,0,.5,.5,0,0,0,1),n.multiply(Yu)}getViewport(e){return this._viewports[e]}getFrameExtents(){return this._frameExtents}dispose(){this.map&&this.map.dispose(),this.mapPass&&this.mapPass.dispose()}copy(e){return this.camera=e.camera.clone(),this.intensity=e.intensity,this.bias=e.bias,this.radius=e.radius,this.autoUpdate=e.autoUpdate,this.needsUpdate=e.needsUpdate,this.normalBias=e.normalBias,this.blurSamples=e.blurSamples,this.mapSize.copy(e.mapSize),this.biasNode=e.biasNode,this}clone(){return new this.constructor().copy(this)}toJSON(){let e={};return this.intensity!==1&&(e.intensity=this.intensity),this.bias!==0&&(e.bias=this.bias),this.normalBias!==0&&(e.normalBias=this.normalBias),this.radius!==1&&(e.radius=this.radius),this.mapSize.x===512&&this.mapSize.y===512||(e.mapSize=this.mapSize.toArray()),e.camera=this.camera.toJSON(!1).object,delete e.camera.matrix,e}},xc=new P,yc=new un,nr=new P,is=class extends bn{constructor(){super(),this.isCamera=!0,this.type="Camera",this.matrixWorldInverse=new at,this.projectionMatrix=new at,this.projectionMatrixInverse=new at,this.coordinateSystem=Lr,this._reversedDepth=!1}get reversedDepth(){return this._reversedDepth}copy(e,t){return super.copy(e,t),this.matrixWorldInverse.copy(e.matrixWorldInverse),this.projectionMatrix.copy(e.projectionMatrix),this.projectionMatrixInverse.copy(e.projectionMatrixInverse),this.coordinateSystem=e.coordinateSystem,this}getWorldDirection(e){return super.getWorldDirection(e).negate()}updateMatrixWorld(e){super.updateMatrixWorld(e),this.matrixWorld.decompose(xc,yc,nr),nr.x===1&&nr.y===1&&nr.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(xc,yc,nr.set(1,1,1)).invert()}updateWorldMatrix(e,t){super.updateWorldMatrix(e,t),this.matrixWorld.decompose(xc,yc,nr),nr.x===1&&nr.y===1&&nr.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(xc,yc,nr.set(1,1,1)).invert()}clone(){return new this.constructor().copy(this)}},Yr=new P,sm=new Oe,am=new Oe,Rn=class extends is{constructor(e=50,t=1,n=.1,i=2e3){super(),this.isPerspectiveCamera=!0,this.type="PerspectiveCamera",this.fov=e,this.zoom=1,this.near=n,this.far=i,this.focus=10,this.aspect=t,this.view=null,this.filmGauge=35,this.filmOffset=0,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.fov=e.fov,this.zoom=e.zoom,this.near=e.near,this.far=e.far,this.focus=e.focus,this.aspect=e.aspect,this.view=e.view===null?null:Object.assign({},e.view),this.filmGauge=e.filmGauge,this.filmOffset=e.filmOffset,this}setFocalLength(e){let t=.5*this.getFilmHeight()/e;this.fov=2*Ea*Math.atan(t),this.updateProjectionMatrix()}getFocalLength(){let e=Math.tan(.5*_a*this.fov);return .5*this.getFilmHeight()/e}getEffectiveFOV(){return 2*Ea*Math.atan(Math.tan(.5*_a*this.fov)/this.zoom)}getFilmWidth(){return this.filmGauge*Math.min(this.aspect,1)}getFilmHeight(){return this.filmGauge/Math.max(this.aspect,1)}getViewBounds(e,t,n){Yr.set(-1,-1,.5).applyMatrix4(this.projectionMatrixInverse),t.set(Yr.x,Yr.y).multiplyScalar(-e/Yr.z),Yr.set(1,1,.5).applyMatrix4(this.projectionMatrixInverse),n.set(Yr.x,Yr.y).multiplyScalar(-e/Yr.z)}getViewSize(e,t){return this.getViewBounds(e,sm,am),t.subVectors(am,sm)}setViewOffset(e,t,n,i,s,a){this.aspect=e/t,this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=this.near,t=e*Math.tan(.5*_a*this.fov)/this.zoom,n=2*t,i=this.aspect*n,s=-.5*i,a=this.view;if(this.view!==null&&this.view.enabled){let h=a.fullWidth,l=a.fullHeight;s+=a.offsetX*i/h,t-=a.offsetY*n/l,i*=a.width/h,n*=a.height/l}let o=this.filmOffset;o!==0&&(s+=e*o/this.getFilmWidth()),this.projectionMatrix.makePerspective(s,s+i,t,t-n,e,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.fov=this.fov,t.object.zoom=this.zoom,t.object.near=this.near,t.object.far=this.far,t.object.focus=this.focus,t.object.aspect=this.aspect,this.view!==null&&(t.object.view=Object.assign({},this.view)),t.object.filmGauge=this.filmGauge,t.object.filmOffset=this.filmOffset,t}};var od=class extends fh{constructor(){super(new Rn(90,1,.5,500)),this.isPointLightShadow=!0}},rs=class extends Cs{constructor(e,t,n=0,i=2){super(e,t),this.isPointLight=!0,this.type="PointLight",this.distance=n,this.decay=i,this.shadow=new od}get power(){return 4*this.intensity*Math.PI}set power(e){this.intensity=e/(4*Math.PI)}dispose(){super.dispose(),this.shadow.dispose()}copy(e,t){return super.copy(e,t),this.distance=e.distance,this.decay=e.decay,this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.distance=this.distance,t.object.decay=this.decay,t.object.shadow=this.shadow.toJSON(),t}},ss=class extends is{constructor(e=-1,t=1,n=1,i=-1,s=.1,a=2e3){super(),this.isOrthographicCamera=!0,this.type="OrthographicCamera",this.zoom=1,this.view=null,this.left=e,this.right=t,this.top=n,this.bottom=i,this.near=s,this.far=a,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.left=e.left,this.right=e.right,this.top=e.top,this.bottom=e.bottom,this.near=e.near,this.far=e.far,this.zoom=e.zoom,this.view=e.view===null?null:Object.assign({},e.view),this}setViewOffset(e,t,n,i,s,a){this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=(this.right-this.left)/(2*this.zoom),t=(this.top-this.bottom)/(2*this.zoom),n=(this.right+this.left)/2,i=(this.top+this.bottom)/2,s=n-e,a=n+e,o=i+t,h=i-t;if(this.view!==null&&this.view.enabled){let l=(this.right-this.left)/this.view.fullWidth/this.zoom,d=(this.top-this.bottom)/this.view.fullHeight/this.zoom;s+=l*this.view.offsetX,a=s+l*this.view.width,o-=d*this.view.offsetY,h=o-d*this.view.height}this.projectionMatrix.makeOrthographic(s,a,o,h,this.near,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.zoom=this.zoom,t.object.left=this.left,t.object.right=this.right,t.object.top=this.top,t.object.bottom=this.bottom,t.object.near=this.near,t.object.far=this.far,this.view!==null&&(t.object.view=Object.assign({},this.view)),t}},ld=class extends fh{constructor(){super(new ss(-5,5,5,-5,.5,500)),this.isDirectionalLightShadow=!0}},Ur=class extends Cs{constructor(e,t){super(e,t),this.isDirectionalLight=!0,this.type="DirectionalLight",this.position.copy(bn.DEFAULT_UP),this.updateMatrix(),this.target=new bn,this.shadow=new ld}dispose(){super.dispose(),this.shadow.dispose()}copy(e){return super.copy(e),this.target=e.target.clone(),this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.shadow=this.shadow.toJSON(),t.object.target=this.target.uuid,t}},nl=class extends Cs{constructor(e,t){super(e,t),this.isAmbientLight=!0,this.type="AmbientLight"}};var z_=new at,k_=new at,H_=new at;var ga=-90,mh=class extends bn{constructor(e,t,n){super(),this.type="CubeCamera",this.renderTarget=n,this.coordinateSystem=null,this.activeMipmapLevel=0;let i=new Rn(ga,1,e,t);i.layers=this.layers,this.add(i);let s=new Rn(ga,1,e,t);s.layers=this.layers,this.add(s);let a=new Rn(ga,1,e,t);a.layers=this.layers,this.add(a);let o=new Rn(ga,1,e,t);o.layers=this.layers,this.add(o);let h=new Rn(ga,1,e,t);h.layers=this.layers,this.add(h);let l=new Rn(ga,1,e,t);l.layers=this.layers,this.add(l)}updateCoordinateSystem(){let e=this.coordinateSystem,t=this.children.concat(),[n,i,s,a,o,h]=t;for(let l of t)this.remove(l);if(e===Lr)n.up.set(0,1,0),n.lookAt(1,0,0),i.up.set(0,1,0),i.lookAt(-1,0,0),s.up.set(0,0,-1),s.lookAt(0,1,0),a.up.set(0,0,1),a.lookAt(0,-1,0),o.up.set(0,1,0),o.lookAt(0,0,1),h.up.set(0,1,0),h.lookAt(0,0,-1);else{if(e!==Ma)throw new Error("THREE.CubeCamera.updateCoordinateSystem(): Invalid coordinate system: "+e);n.up.set(0,-1,0),n.lookAt(-1,0,0),i.up.set(0,-1,0),i.lookAt(1,0,0),s.up.set(0,0,1),s.lookAt(0,1,0),a.up.set(0,0,-1),a.lookAt(0,-1,0),o.up.set(0,-1,0),o.lookAt(0,0,1),h.up.set(0,-1,0),h.lookAt(0,0,-1)}for(let l of t)this.add(l),l.updateMatrixWorld()}update(e,t){this.parent===null&&this.updateMatrixWorld();let{renderTarget:n,activeMipmapLevel:i}=this;this.coordinateSystem!==e.coordinateSystem&&(this.coordinateSystem=e.coordinateSystem,this.updateCoordinateSystem());let[s,a,o,h,l,d]=this.children,f=e.getRenderTarget(),v=e.getActiveCubeFace(),g=e.getActiveMipmapLevel(),M=e.xr.enabled;e.xr.enabled=!1;let _=n.texture.generateMipmaps;n.texture.generateMipmaps=!1;let u=!1;u=e.isWebGLRenderer===!0?e.state.buffers.depth.getReversed():e.reversedDepthBuffer,e.setRenderTarget(n,0,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,s),e.setRenderTarget(n,1,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,a),e.setRenderTarget(n,2,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,o),e.setRenderTarget(n,3,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,h),e.setRenderTarget(n,4,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,l),n.texture.generateMipmaps=_,e.setRenderTarget(n,5,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,d),e.setRenderTarget(f,v,g),e.xr.enabled=M,n.texture.needsPMREMUpdate=!0}},gh=class extends Rn{constructor(e=[]){super(),this.isArrayCamera=!0,this.isMultiViewCamera=!1,this.cameras=e}};var V_=new P,G_=new un,W_=new P,j_=new P,X_=new P;var q_=new P,Y_=new un,Z_=new P,J_=new P;var mp="\\[\\]\\.:\\/",Zg=new RegExp("["+mp+"]","g"),Zu="[^"+mp+"]",Jg="[^"+mp.replace("\\.","")+"]",Kg=new RegExp("^"+/((?:WC+[\/:])*)/.source.replace("WC",Zu)+/(WCOD+)?/.source.replace("WCOD",Jg)+/(?:\.(WC+)(?:\[(.+)\])?)?/.source.replace("WC",Zu)+/\.(WC+)(?:\[(.+)\])?/.source.replace("WC",Zu)+"$"),$g=["material","materials","bones","map"],hn=class r{constructor(e,t,n){this.path=t,this.parsedPath=n||r.parseTrackName(t),this.node=r.findNode(e,this.parsedPath.nodeName),this.rootNode=e,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}static create(e,t,n){return e&&e.isAnimationObjectGroup?new r.Composite(e,t,n):new r(e,t,n)}static sanitizeNodeName(e){return e.replace(/\s/g,"_").replace(Zg,"")}static parseTrackName(e){let t=Kg.exec(e);if(t===null)throw new Error("PropertyBinding: Cannot parse trackName: "+e);let n={nodeName:t[2],objectName:t[3],objectIndex:t[4],propertyName:t[5],propertyIndex:t[6]},i=n.nodeName&&n.nodeName.lastIndexOf(".");if(i!==void 0&&i!==-1){let s=n.nodeName.substring(i+1);$g.indexOf(s)!==-1&&(n.nodeName=n.nodeName.substring(0,i),n.objectName=s)}if(n.propertyName===null||n.propertyName.length===0)throw new Error("PropertyBinding: can not parse propertyName from trackName: "+e);return n}static findNode(e,t){if(t===void 0||t===""||t==="."||t===-1||t===e.name||t===e.uuid)return e;if(e.skeleton){let n=e.skeleton.getBoneByName(t);if(n!==void 0)return n}if(e.children){let n=function(s){for(let a=0;a<s.length;a++){let o=s[a];if(o.name===t||o.uuid===t)return o;let h=n(o.children);if(h)return h}return null},i=n(e.children);if(i)return i}return null}_getValue_unavailable(){}_setValue_unavailable(){}_getValue_direct(e,t){e[t]=this.targetObject[this.propertyName]}_getValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)e[t++]=n[i]}_getValue_arrayElement(e,t){e[t]=this.resolvedProperty[this.propertyIndex]}_getValue_toArray(e,t){this.resolvedProperty.toArray(e,t)}_setValue_direct(e,t){this.targetObject[this.propertyName]=e[t]}_setValue_direct_setNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.needsUpdate=!0}_setValue_direct_setMatrixWorldNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++]}_setValue_array_setNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.needsUpdate=!0}_setValue_array_setMatrixWorldNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_arrayElement(e,t){this.resolvedProperty[this.propertyIndex]=e[t]}_setValue_arrayElement_setNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.needsUpdate=!0}_setValue_arrayElement_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_fromArray(e,t){this.resolvedProperty.fromArray(e,t)}_setValue_fromArray_setNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.needsUpdate=!0}_setValue_fromArray_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.matrixWorldNeedsUpdate=!0}_getValue_unbound(e,t){this.bind(),this.getValue(e,t)}_setValue_unbound(e,t){this.bind(),this.setValue(e,t)}bind(){let e=this.node,t=this.parsedPath,n=t.objectName,i=t.propertyName,s=t.propertyIndex;if(e||(e=r.findNode(this.rootNode,t.nodeName),this.node=e),this.getValue=this._getValue_unavailable,this.setValue=this._setValue_unavailable,!e)return void pt("PropertyBinding: No target node found for track: "+this.path+".");if(n){let l=t.objectIndex;switch(n){case"materials":if(!e.material)return void _t("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.materials)return void _t("PropertyBinding: Can not bind to material.materials as node.material does not have a materials array.",this);e=e.material.materials;break;case"bones":if(!e.skeleton)return void _t("PropertyBinding: Can not bind to bones as node does not have a skeleton.",this);e=e.skeleton.bones;for(let d=0;d<e.length;d++)if(e[d].name===l){l=d;break}break;case"map":if("map"in e){e=e.map;break}if(!e.material)return void _t("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.map)return void _t("PropertyBinding: Can not bind to material.map as node.material does not have a map.",this);e=e.material.map;break;default:if(e[n]===void 0)return void _t("PropertyBinding: Can not bind to objectName of node undefined.",this);e=e[n]}if(l!==void 0){if(e[l]===void 0)return void _t("PropertyBinding: Trying to bind to objectIndex of objectName, but is undefined.",this,e);e=e[l]}}let a=e[i];if(a===void 0)return void _t("PropertyBinding: Trying to update property for track: "+t.nodeName+"."+i+" but it wasn't found.",e);let o=this.Versioning.None;this.targetObject=e,e.isMaterial===!0?o=this.Versioning.NeedsUpdate:e.isObject3D===!0&&(o=this.Versioning.MatrixWorldNeedsUpdate);let h=this.BindingType.Direct;if(s!==void 0){if(i==="morphTargetInfluences"){if(!e.geometry)return void _t("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.",this);if(!e.geometry.morphAttributes)return void _t("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.morphAttributes.",this);e.morphTargetDictionary[s]!==void 0&&(s=e.morphTargetDictionary[s])}h=this.BindingType.ArrayElement,this.resolvedProperty=a,this.propertyIndex=s}else a.fromArray!==void 0&&a.toArray!==void 0?(h=this.BindingType.HasFromToArray,this.resolvedProperty=a):Array.isArray(a)?(h=this.BindingType.EntireArray,this.resolvedProperty=a):this.propertyName=i;this.getValue=this.GetterByBindingType[h],this.setValue=this.SetterByBindingTypeAndVersioning[h][o]}unbind(){this.node=null,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}};hn.Composite=class{constructor(r,e,t){let n=t||hn.parseTrackName(e);this._targetGroup=r,this._bindings=r.subscribe_(e,n)}getValue(r,e){this.bind();let t=this._targetGroup.nCachedObjects_,n=this._bindings[t];n!==void 0&&n.getValue(r,e)}setValue(r,e){let t=this._bindings;for(let n=this._targetGroup.nCachedObjects_,i=t.length;n!==i;++n)t[n].setValue(r,e)}bind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].bind()}unbind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].unbind()}},hn.prototype.BindingType={Direct:0,EntireArray:1,ArrayElement:2,HasFromToArray:3},hn.prototype.Versioning={None:0,NeedsUpdate:1,MatrixWorldNeedsUpdate:2},hn.prototype.GetterByBindingType=[hn.prototype._getValue_direct,hn.prototype._getValue_array,hn.prototype._getValue_arrayElement,hn.prototype._getValue_toArray],hn.prototype.SetterByBindingTypeAndVersioning=[[hn.prototype._setValue_direct,hn.prototype._setValue_direct_setNeedsUpdate,hn.prototype._setValue_direct_setMatrixWorldNeedsUpdate],[hn.prototype._setValue_array,hn.prototype._setValue_array_setNeedsUpdate,hn.prototype._setValue_array_setMatrixWorldNeedsUpdate],[hn.prototype._setValue_arrayElement,hn.prototype._setValue_arrayElement_setNeedsUpdate,hn.prototype._setValue_arrayElement_setMatrixWorldNeedsUpdate],[hn.prototype._setValue_fromArray,hn.prototype._setValue_fromArray_setNeedsUpdate,hn.prototype._setValue_fromArray_setMatrixWorldNeedsUpdate]];var K_=new Float32Array(1);var om=new at,Ia=class{constructor(e,t,n=0,i=1/0){this.ray=new sr(e,t),this.near=n,this.far=i,this.camera=null,this.layers=new wa,this.params={Mesh:{},Line:{threshold:1},LOD:{},Points:{threshold:1},Sprite:{}}}set(e,t){this.ray.set(e,t)}setFromCamera(e,t){t.isPerspectiveCamera?(this.ray.origin.setFromMatrixPosition(t.matrixWorld),this.ray.direction.set(e.x,e.y,.5).unproject(t).sub(this.ray.origin).normalize(),this.camera=t):t.isOrthographicCamera?(this.ray.origin.set(e.x,e.y,(t.near+t.far)/(t.near-t.far)).unproject(t),this.ray.direction.set(0,0,-1).transformDirection(t.matrixWorld),this.camera=t):_t("Raycaster: Unsupported camera type: "+t.type)}setFromXRController(e){return om.identity().extractRotation(e.matrixWorld),this.ray.origin.setFromMatrixPosition(e.matrixWorld),this.ray.direction.set(0,0,-1).applyMatrix4(om),this}intersectObject(e,t=!0,n=[]){return cd(e,this,n,t),n.sort(lm),n}intersectObjects(e,t=!0,n=[]){for(let i=0,s=e.length;i<s;i++)cd(e[i],this,n,t);return n.sort(lm),n}};function lm(r,e){return r.distance-e.distance}function cd(r,e,t,n){let i=!0;if(r.layers.test(e.layers)&&r.raycast(e,t)===!1&&(i=!1),i===!0&&n===!0){let s=r.children;for(let a=0,o=s.length;a<o;a++)cd(s[a],e,t,!0)}}var La=class{constructor(e=1,t=0,n=0){this.radius=e,this.phi=t,this.theta=n}set(e,t,n){return this.radius=e,this.phi=t,this.theta=n,this}copy(e){return this.radius=e.radius,this.phi=e.phi,this.theta=e.theta,this}makeSafe(){return this.phi=It(this.phi,1e-6,Math.PI-1e-6),this}setFromVector3(e){return this.setFromCartesianCoords(e.x,e.y,e.z)}setFromCartesianCoords(e,t,n){return this.radius=Math.sqrt(e*e+t*t+n*n),this.radius===0?(this.theta=0,this.phi=0):(this.theta=Math.atan2(e,n),this.phi=Math.acos(It(t/this.radius,-1,1))),this}clone(){return new this.constructor().copy(this)}};var $_=new Oe;var Q_=new P,ex=new P,tx=new P,nx=new P,ix=new P,rx=new P,sx=new P;var ax=new P;var ox=new P,lx=new at,cx=new at;var hx=new P,ux=new Ze,dx=new Ze;var il=class extends Ho{constructor(e=10,t=10,n=4473924,i=8947848){n=new Ze(n),i=new Ze(i);let s=t/2,a=e/t,o=e/2,h=[],l=[];for(let f=0,v=0,g=-o;f<=t;f++,g+=a){h.push(-o,0,g,o,0,g),h.push(g,0,-o,g,0,o);let M=f===s?n:i;M.toArray(l,v),v+=3,M.toArray(l,v),v+=3,M.toArray(l,v),v+=3,M.toArray(l,v),v+=3}let d=new Lt;d.setAttribute("position",new tt(h,3)),d.setAttribute("color",new tt(l,3)),super(d,new Dr({vertexColors:!0,toneMapped:!1})),this.type="GridHelper"}dispose(){this.geometry.dispose(),this.material.dispose()}};var px=new P,fx=new P,mx=new P;var gx=new P,vx=new is;var _x=new Sn;var rl=class extends Ho{constructor(e,t=16776960){let n=new Uint16Array([0,1,1,2,2,3,3,0,4,5,5,6,6,7,7,4,0,4,1,5,2,6,3,7]),i=new Lt;i.setIndex(new an(n,1)),i.setAttribute("position",new tt([1,1,1,-1,1,1,-1,-1,1,1,-1,1,1,1,-1,-1,1,-1,-1,-1,-1,1,-1,-1],3)),super(i,new Dr({color:t,toneMapped:!1})),this.box=e,this.type="Box3Helper",this.geometry.computeBoundingSphere()}updateMatrixWorld(e){let t=this.box;t.isEmpty()||(t.getCenter(this.position),t.getSize(this.scale),this.scale.multiplyScalar(.5),super.updateMatrixWorld(e))}dispose(){this.geometry.dispose(),this.material.dispose()}};var xx=new P;var sl=class extends rr{constructor(e,t=null){super(),this.object=e,this.domElement=t,this.enabled=!0,this.state=-1,this.keys={},this.mouseButtons={LEFT:null,MIDDLE:null,RIGHT:null},this.touches={ONE:null,TWO:null}}connect(e){e!==void 0?(this.domElement!==null&&this.disconnect(),this.domElement=e):pt("Controls: connect() now requires an element.")}disconnect(){}dispose(){}update(){}};function gp(r,e,t,n){let i=function(s){switch(s){case Ti:case Ad:return{byteLength:1,components:1};case Oa:case Cd:case Oi:return{byteLength:2,components:1};case bh:case Sh:return{byteLength:2,components:4};case qi:case Mh:case Fi:return{byteLength:4,components:1};case Rd:case Pd:return{byteLength:4,components:3}}throw new Error(`Unknown texture type ${s}.`)}(n);switch(t){case 1021:return r*e;case Eh:case Th:return r*e/i.components*i.byteLength;case 1030:case 1031:return r*e*2/i.components*i.byteLength;case 1022:return r*e*3/i.components*i.byteLength;case Yi:case 1033:return r*e*4/i.components*i.byteLength;case 33776:case 33777:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 33778:case 33779:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 35841:case 35843:return Math.max(r,16)*Math.max(e,8)/4;case 35840:case 35842:return Math.max(r,8)*Math.max(e,8)/2;case 36196:case 37492:case 37488:case 37489:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 37496:case 37490:case 37491:case 37808:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 37809:return Math.floor((r+4)/5)*Math.floor((e+3)/4)*16;case 37810:return Math.floor((r+4)/5)*Math.floor((e+4)/5)*16;case 37811:return Math.floor((r+5)/6)*Math.floor((e+4)/5)*16;case 37812:return Math.floor((r+5)/6)*Math.floor((e+5)/6)*16;case 37813:return Math.floor((r+7)/8)*Math.floor((e+4)/5)*16;case 37814:return Math.floor((r+7)/8)*Math.floor((e+5)/6)*16;case 37815:return Math.floor((r+7)/8)*Math.floor((e+7)/8)*16;case 37816:return Math.floor((r+9)/10)*Math.floor((e+4)/5)*16;case 37817:return Math.floor((r+9)/10)*Math.floor((e+5)/6)*16;case 37818:return Math.floor((r+9)/10)*Math.floor((e+7)/8)*16;case 37819:return Math.floor((r+9)/10)*Math.floor((e+9)/10)*16;case 37820:return Math.floor((r+11)/12)*Math.floor((e+9)/10)*16;case 37821:return Math.floor((r+11)/12)*Math.floor((e+11)/12)*16;case 36492:case 36494:case 36495:return Math.ceil(r/4)*Math.ceil(e/4)*16;case 36283:case 36284:return Math.ceil(r/4)*Math.ceil(e/4)*8;case 36285:case 36286:return Math.ceil(r/4)*Math.ceil(e/4)*16}throw new Error(`Unable to determine texture byte length for ${t} format.`)}typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("register",{detail:{revision:Sc}})),typeof window<"u"&&(window.__THREE__?pt("WARNING: Multiple instances of Three.js being imported."):window.__THREE__=Sc);function E0(){let r=null,e=!1,t=null,n=null;function i(s,a){t(s,a),n=r.requestAnimationFrame(i)}return{start:function(){e!==!0&&t!==null&&(n=r.requestAnimationFrame(i),e=!0)},stop:function(){r.cancelAnimationFrame(n),e=!1},setAnimationLoop:function(s){t=s},setContext:function(s){r=s}}}function Qg(r){let e=new WeakMap;return{get:function(t){return t.isInterleavedBufferAttribute&&(t=t.data),e.get(t)},remove:function(t){t.isInterleavedBufferAttribute&&(t=t.data);let n=e.get(t);n&&(r.deleteBuffer(n.buffer),e.delete(t))},update:function(t,n){if(t.isInterleavedBufferAttribute&&(t=t.data),t.isGLBufferAttribute){let s=e.get(t);return void((!s||s.version<t.version)&&e.set(t,{buffer:t.buffer,type:t.type,bytesPerElement:t.elementSize,version:t.version}))}let i=e.get(t);if(i===void 0)e.set(t,function(s,a){let o=s.array,h=s.usage,l=o.byteLength,d=r.createBuffer(),f;if(r.bindBuffer(a,d),r.bufferData(a,o,h),s.onUploadCallback(),o instanceof Float32Array)f=r.FLOAT;else if(typeof Float16Array<"u"&&o instanceof Float16Array)f=r.HALF_FLOAT;else if(o instanceof Uint16Array)f=s.isFloat16BufferAttribute?r.HALF_FLOAT:r.UNSIGNED_SHORT;else if(o instanceof Int16Array)f=r.SHORT;else if(o instanceof Uint32Array)f=r.UNSIGNED_INT;else if(o instanceof Int32Array)f=r.INT;else if(o instanceof Int8Array)f=r.BYTE;else if(o instanceof Uint8Array)f=r.UNSIGNED_BYTE;else{if(!(o instanceof Uint8ClampedArray))throw new Error("THREE.WebGLAttributes: Unsupported buffer data format: "+o);f=r.UNSIGNED_BYTE}return{buffer:d,type:f,bytesPerElement:o.BYTES_PER_ELEMENT,version:s.version,size:l}}(t,n));else if(i.version<t.version){if(i.size!==t.array.byteLength)throw new Error("THREE.WebGLAttributes: The size of the buffer attribute's array buffer does not match the original size. Resizing buffer attributes is not supported.");(function(s,a,o){let h=a.array,l=a.updateRanges;if(r.bindBuffer(o,s),l.length===0)r.bufferSubData(o,0,h);else{l.sort((f,v)=>f.start-v.start);let d=0;for(let f=1;f<l.length;f++){let v=l[d],g=l[f];g.start<=v.start+v.count+1?v.count=Math.max(v.count,g.start+g.count-v.start):(++d,l[d]=g)}l.length=d+1;for(let f=0,v=l.length;f<v;f++){let g=l[f];r.bufferSubData(o,g.start*h.BYTES_PER_ELEMENT,h,g.start,g.count)}a.clearUpdateRanges()}a.onUploadCallback()})(i.buffer,t,n),i.version=t.version}}}}var Nt={alphahash_fragment:`#ifdef USE_ALPHAHASH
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
}`},je={common:{diffuse:{value:new Ze(16777215)},opacity:{value:1},map:{value:null},mapTransform:{value:new Pt},alphaMap:{value:null},alphaMapTransform:{value:new Pt},alphaTest:{value:0}},specularmap:{specularMap:{value:null},specularMapTransform:{value:new Pt}},envmap:{envMap:{value:null},envMapRotation:{value:new Pt},flipEnvMap:{value:-1},reflectivity:{value:1},ior:{value:1.5},refractionRatio:{value:.98},dfgLUT:{value:null}},aomap:{aoMap:{value:null},aoMapIntensity:{value:1},aoMapTransform:{value:new Pt}},lightmap:{lightMap:{value:null},lightMapIntensity:{value:1},lightMapTransform:{value:new Pt}},bumpmap:{bumpMap:{value:null},bumpMapTransform:{value:new Pt},bumpScale:{value:1}},normalmap:{normalMap:{value:null},normalMapTransform:{value:new Pt},normalScale:{value:new Oe(1,1)}},displacementmap:{displacementMap:{value:null},displacementMapTransform:{value:new Pt},displacementScale:{value:1},displacementBias:{value:0}},emissivemap:{emissiveMap:{value:null},emissiveMapTransform:{value:new Pt}},metalnessmap:{metalnessMap:{value:null},metalnessMapTransform:{value:new Pt}},roughnessmap:{roughnessMap:{value:null},roughnessMapTransform:{value:new Pt}},gradientmap:{gradientMap:{value:null}},fog:{fogDensity:{value:25e-5},fogNear:{value:1},fogFar:{value:2e3},fogColor:{value:new Ze(16777215)}},lights:{ambientLightColor:{value:[]},lightProbe:{value:[]},directionalLights:{value:[],properties:{direction:{},color:{}}},directionalLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},directionalShadowMatrix:{value:[]},spotLights:{value:[],properties:{color:{},position:{},direction:{},distance:{},coneCos:{},penumbraCos:{},decay:{}}},spotLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},spotLightMap:{value:[]},spotLightMatrix:{value:[]},pointLights:{value:[],properties:{color:{},position:{},decay:{},distance:{}}},pointLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{},shadowCameraNear:{},shadowCameraFar:{}}},pointShadowMatrix:{value:[]},hemisphereLights:{value:[],properties:{direction:{},skyColor:{},groundColor:{}}},rectAreaLights:{value:[],properties:{color:{},position:{},width:{},height:{}}},ltc_1:{value:null},ltc_2:{value:null}},points:{diffuse:{value:new Ze(16777215)},opacity:{value:1},size:{value:1},scale:{value:1},map:{value:null},alphaMap:{value:null},alphaMapTransform:{value:new Pt},alphaTest:{value:0},uvTransform:{value:new Pt}},sprite:{diffuse:{value:new Ze(16777215)},opacity:{value:1},center:{value:new Oe(.5,.5)},rotation:{value:0},map:{value:null},mapTransform:{value:new Pt},alphaMap:{value:null},alphaMapTransform:{value:new Pt},alphaTest:{value:0}}},cr={basic:{uniforms:Kn([je.common,je.specularmap,je.envmap,je.aomap,je.lightmap,je.fog]),vertexShader:Nt.meshbasic_vert,fragmentShader:Nt.meshbasic_frag},lambert:{uniforms:Kn([je.common,je.specularmap,je.envmap,je.aomap,je.lightmap,je.emissivemap,je.bumpmap,je.normalmap,je.displacementmap,je.fog,je.lights,{emissive:{value:new Ze(0)},envMapIntensity:{value:1}}]),vertexShader:Nt.meshlambert_vert,fragmentShader:Nt.meshlambert_frag},phong:{uniforms:Kn([je.common,je.specularmap,je.envmap,je.aomap,je.lightmap,je.emissivemap,je.bumpmap,je.normalmap,je.displacementmap,je.fog,je.lights,{emissive:{value:new Ze(0)},specular:{value:new Ze(1118481)},shininess:{value:30},envMapIntensity:{value:1}}]),vertexShader:Nt.meshphong_vert,fragmentShader:Nt.meshphong_frag},standard:{uniforms:Kn([je.common,je.envmap,je.aomap,je.lightmap,je.emissivemap,je.bumpmap,je.normalmap,je.displacementmap,je.roughnessmap,je.metalnessmap,je.fog,je.lights,{emissive:{value:new Ze(0)},roughness:{value:1},metalness:{value:0},envMapIntensity:{value:1}}]),vertexShader:Nt.meshphysical_vert,fragmentShader:Nt.meshphysical_frag},toon:{uniforms:Kn([je.common,je.aomap,je.lightmap,je.emissivemap,je.bumpmap,je.normalmap,je.displacementmap,je.gradientmap,je.fog,je.lights,{emissive:{value:new Ze(0)}}]),vertexShader:Nt.meshtoon_vert,fragmentShader:Nt.meshtoon_frag},matcap:{uniforms:Kn([je.common,je.bumpmap,je.normalmap,je.displacementmap,je.fog,{matcap:{value:null}}]),vertexShader:Nt.meshmatcap_vert,fragmentShader:Nt.meshmatcap_frag},points:{uniforms:Kn([je.points,je.fog]),vertexShader:Nt.points_vert,fragmentShader:Nt.points_frag},dashed:{uniforms:Kn([je.common,je.fog,{scale:{value:1},dashSize:{value:1},totalSize:{value:2}}]),vertexShader:Nt.linedashed_vert,fragmentShader:Nt.linedashed_frag},depth:{uniforms:Kn([je.common,je.displacementmap]),vertexShader:Nt.depth_vert,fragmentShader:Nt.depth_frag},normal:{uniforms:Kn([je.common,je.bumpmap,je.normalmap,je.displacementmap,{opacity:{value:1}}]),vertexShader:Nt.meshnormal_vert,fragmentShader:Nt.meshnormal_frag},sprite:{uniforms:Kn([je.sprite,je.fog]),vertexShader:Nt.sprite_vert,fragmentShader:Nt.sprite_frag},background:{uniforms:{uvTransform:{value:new Pt},t2D:{value:null},backgroundIntensity:{value:1}},vertexShader:Nt.background_vert,fragmentShader:Nt.background_frag},backgroundCube:{uniforms:{envMap:{value:null},flipEnvMap:{value:-1},backgroundBlurriness:{value:0},backgroundIntensity:{value:1},backgroundRotation:{value:new Pt}},vertexShader:Nt.backgroundCube_vert,fragmentShader:Nt.backgroundCube_frag},cube:{uniforms:{tCube:{value:null},tFlip:{value:-1},opacity:{value:1}},vertexShader:Nt.cube_vert,fragmentShader:Nt.cube_frag},equirect:{uniforms:{tEquirect:{value:null}},vertexShader:Nt.equirect_vert,fragmentShader:Nt.equirect_frag},distance:{uniforms:Kn([je.common,je.displacementmap,{referencePosition:{value:new P},nearDistance:{value:1},farDistance:{value:1e3}}]),vertexShader:Nt.distance_vert,fragmentShader:Nt.distance_frag},shadow:{uniforms:Kn([je.lights,je.fog,{color:{value:new Ze(0)},opacity:{value:1}}]),vertexShader:Nt.shadow_vert,fragmentShader:Nt.shadow_frag}};cr.physical={uniforms:Kn([cr.standard.uniforms,{clearcoat:{value:0},clearcoatMap:{value:null},clearcoatMapTransform:{value:new Pt},clearcoatNormalMap:{value:null},clearcoatNormalMapTransform:{value:new Pt},clearcoatNormalScale:{value:new Oe(1,1)},clearcoatRoughness:{value:0},clearcoatRoughnessMap:{value:null},clearcoatRoughnessMapTransform:{value:new Pt},dispersion:{value:0},iridescence:{value:0},iridescenceMap:{value:null},iridescenceMapTransform:{value:new Pt},iridescenceIOR:{value:1.3},iridescenceThicknessMinimum:{value:100},iridescenceThicknessMaximum:{value:400},iridescenceThicknessMap:{value:null},iridescenceThicknessMapTransform:{value:new Pt},sheen:{value:0},sheenColor:{value:new Ze(0)},sheenColorMap:{value:null},sheenColorMapTransform:{value:new Pt},sheenRoughness:{value:1},sheenRoughnessMap:{value:null},sheenRoughnessMapTransform:{value:new Pt},transmission:{value:0},transmissionMap:{value:null},transmissionMapTransform:{value:new Pt},transmissionSamplerSize:{value:new Oe},transmissionSamplerMap:{value:null},thickness:{value:0},thicknessMap:{value:null},thicknessMapTransform:{value:new Pt},attenuationDistance:{value:0},attenuationColor:{value:new Ze(0)},specularColor:{value:new Ze(1,1,1)},specularColorMap:{value:null},specularColorMapTransform:{value:new Pt},specularIntensity:{value:1},specularIntensityMap:{value:null},specularIntensityMapTransform:{value:new Pt},anisotropyVector:{value:new Oe},anisotropyMap:{value:null},anisotropyMapTransform:{value:new Pt}}]),vertexShader:Nt.meshphysical_vert,fragmentShader:Nt.meshphysical_frag};var Dh={r:0,b:0,g:0},Bs=new Bn,e1=new at;function t1(r,e,t,n,i,s){let a=new Ze(0),o,h,l=i===!0?0:1,d=null,f=0,v=null;function g(_){let u=_.isScene===!0?_.background:null;if(u&&u.isTexture){let m=_.backgroundBlurriness>0;u=e.get(u,m)}return u}function M(_,u){_.getRGB(Dh,fp(r)),t.buffers.color.setClear(Dh.r,Dh.g,Dh.b,u,s)}return{getClearColor:function(){return a},setClearColor:function(_,u=1){a.set(_),l=u,M(a,l)},getClearAlpha:function(){return l},setClearAlpha:function(_){l=_,M(a,l)},render:function(_){let u=!1,m=g(_);m===null?M(a,l):m&&m.isColor&&(M(m,1),u=!0);let x=r.xr.getEnvironmentBlendMode();x==="additive"?t.buffers.color.setClear(0,0,0,1,s):x==="alpha-blend"&&t.buffers.color.setClear(0,0,0,0,s),(r.autoClear||u)&&(t.buffers.depth.setTest(!0),t.buffers.depth.setMask(!0),t.buffers.color.setMask(!0),r.clear(r.autoClearColor,r.autoClearDepth,r.autoClearStencil))},addToRenderList:function(_,u){let m=g(u);m&&(m.isCubeTexture||m.mapping===ll)?(h===void 0&&(h=new Wt(new si(1,1,1),new ai({name:"BackgroundCubeMaterial",uniforms:Os(cr.backgroundCube.uniforms),vertexShader:cr.backgroundCube.vertexShader,fragmentShader:cr.backgroundCube.fragmentShader,side:ui,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),h.geometry.deleteAttribute("normal"),h.geometry.deleteAttribute("uv"),h.onBeforeRender=function(x,S,w){this.matrixWorld.copyPosition(w.matrixWorld)},Object.defineProperty(h.material,"envMap",{get:function(){return this.uniforms.envMap.value}}),n.update(h)),Bs.copy(u.backgroundRotation),Bs.x*=-1,Bs.y*=-1,Bs.z*=-1,m.isCubeTexture&&m.isRenderTargetTexture===!1&&(Bs.y*=-1,Bs.z*=-1),h.material.uniforms.envMap.value=m,h.material.uniforms.flipEnvMap.value=m.isCubeTexture&&m.isRenderTargetTexture===!1?-1:1,h.material.uniforms.backgroundBlurriness.value=u.backgroundBlurriness,h.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,h.material.uniforms.backgroundRotation.value.setFromMatrix4(e1.makeRotationFromEuler(Bs)),h.material.toneMapped=Gt.getTransfer(m.colorSpace)!==en,d===m&&f===m.version&&v===r.toneMapping||(h.material.needsUpdate=!0,d=m,f=m.version,v=r.toneMapping),h.layers.enableAll(),_.unshift(h,h.geometry,h.material,0,0,null)):m&&m.isTexture&&(o===void 0&&(o=new Wt(new Si(2,2),new ai({name:"BackgroundMaterial",uniforms:Os(cr.background.uniforms),vertexShader:cr.background.vertexShader,fragmentShader:cr.background.fragmentShader,side:Ua,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),o.geometry.deleteAttribute("normal"),Object.defineProperty(o.material,"map",{get:function(){return this.uniforms.t2D.value}}),n.update(o)),o.material.uniforms.t2D.value=m,o.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,o.material.toneMapped=Gt.getTransfer(m.colorSpace)!==en,m.matrixAutoUpdate===!0&&m.updateMatrix(),o.material.uniforms.uvTransform.value.copy(m.matrix),d===m&&f===m.version&&v===r.toneMapping||(o.material.needsUpdate=!0,d=m,f=m.version,v=r.toneMapping),o.layers.enableAll(),_.unshift(o,o.geometry,o.material,0,0,null))},dispose:function(){h!==void 0&&(h.geometry.dispose(),h.material.dispose(),h=void 0),o!==void 0&&(o.geometry.dispose(),o.material.dispose(),o=void 0)}}}function n1(r,e){let t=r.getParameter(r.MAX_VERTEX_ATTRIBS),n={},i=l(null),s=i,a=!1;function o(m){return r.bindVertexArray(m)}function h(m){return r.deleteVertexArray(m)}function l(m){let x=[],S=[],w=[];for(let A=0;A<t;A++)x[A]=0,S[A]=0,w[A]=0;return{geometry:null,program:null,wireframe:!1,newAttributes:x,enabledAttributes:S,attributeDivisors:w,object:m,attributes:{},index:null}}function d(){let m=s.newAttributes;for(let x=0,S=m.length;x<S;x++)m[x]=0}function f(m){v(m,0)}function v(m,x){let S=s.newAttributes,w=s.enabledAttributes,A=s.attributeDivisors;S[m]=1,w[m]===0&&(r.enableVertexAttribArray(m),w[m]=1),A[m]!==x&&(r.vertexAttribDivisor(m,x),A[m]=x)}function g(){let m=s.newAttributes,x=s.enabledAttributes;for(let S=0,w=x.length;S<w;S++)x[S]!==m[S]&&(r.disableVertexAttribArray(S),x[S]=0)}function M(m,x,S,w,A,R,O){O===!0?r.vertexAttribIPointer(m,x,S,A,R):r.vertexAttribPointer(m,x,S,w,A,R)}function _(){u(),a=!0,s!==i&&(s=i,o(s.object))}function u(){i.geometry=null,i.program=null,i.wireframe=!1}return{setup:function(m,x,S,w,A){let R=!1,O=function(H,U,j,J){let Q=J.wireframe===!0,$=n[U.id];$===void 0&&($={},n[U.id]=$);let ie=H.isInstancedMesh===!0?H.id:0,ae=$[ie];ae===void 0&&(ae={},$[ie]=ae);let he=ae[j.id];he===void 0&&(he={},ae[j.id]=he);let ne=he[Q];return ne===void 0&&(ne=l(r.createVertexArray()),he[Q]=ne),ne}(m,w,S,x);s!==O&&(s=O,o(s.object)),R=function(H,U,j,J){let Q=s.attributes,$=U.attributes,ie=0,ae=j.getAttributes();for(let he in ae)if(ae[he].location>=0){let ne=Q[he],de=$[he];if(de===void 0&&(he==="instanceMatrix"&&H.instanceMatrix&&(de=H.instanceMatrix),he==="instanceColor"&&H.instanceColor&&(de=H.instanceColor)),ne===void 0||ne.attribute!==de||de&&ne.data!==de.data)return!0;ie++}return s.attributesNum!==ie||s.index!==J}(m,w,S,A),R&&function(H,U,j,J){let Q={},$=U.attributes,ie=0,ae=j.getAttributes();for(let he in ae)if(ae[he].location>=0){let ne=$[he];ne===void 0&&(he==="instanceMatrix"&&H.instanceMatrix&&(ne=H.instanceMatrix),he==="instanceColor"&&H.instanceColor&&(ne=H.instanceColor));let de={};de.attribute=ne,ne&&ne.data&&(de.data=ne.data),Q[he]=de,ie++}s.attributes=Q,s.attributesNum=ie,s.index=J}(m,w,S,A),A!==null&&e.update(A,r.ELEMENT_ARRAY_BUFFER),(R||a)&&(a=!1,function(H,U,j,J){d();let Q=J.attributes,$=j.getAttributes(),ie=U.defaultAttributeValues;for(let ae in $){let he=$[ae];if(he.location>=0){let ne=Q[ae];if(ne===void 0&&(ae==="instanceMatrix"&&H.instanceMatrix&&(ne=H.instanceMatrix),ae==="instanceColor"&&H.instanceColor&&(ne=H.instanceColor)),ne!==void 0){let de=ne.normalized,ye=ne.itemSize,ke=e.get(ne);if(ke===void 0)continue;let Ee=ke.buffer,Me=ke.type,_e=ke.bytesPerElement,Fe=Me===r.INT||Me===r.UNSIGNED_INT||ne.gpuType===Mh;if(ne.isInterleavedBufferAttribute){let Pe=ne.data,He=Pe.stride,$e=ne.offset;if(Pe.isInstancedInterleavedBuffer){for(let D=0;D<he.locationSize;D++)v(he.location+D,Pe.meshPerAttribute);H.isInstancedMesh!==!0&&J._maxInstanceCount===void 0&&(J._maxInstanceCount=Pe.meshPerAttribute*Pe.count)}else for(let D=0;D<he.locationSize;D++)f(he.location+D);r.bindBuffer(r.ARRAY_BUFFER,Ee);for(let D=0;D<he.locationSize;D++)M(he.location+D,ye/he.locationSize,Me,de,He*_e,($e+ye/he.locationSize*D)*_e,Fe)}else{if(ne.isInstancedBufferAttribute){for(let Pe=0;Pe<he.locationSize;Pe++)v(he.location+Pe,ne.meshPerAttribute);H.isInstancedMesh!==!0&&J._maxInstanceCount===void 0&&(J._maxInstanceCount=ne.meshPerAttribute*ne.count)}else for(let Pe=0;Pe<he.locationSize;Pe++)f(he.location+Pe);r.bindBuffer(r.ARRAY_BUFFER,Ee);for(let Pe=0;Pe<he.locationSize;Pe++)M(he.location+Pe,ye/he.locationSize,Me,de,ye*_e,ye/he.locationSize*Pe*_e,Fe)}}else if(ie!==void 0){let de=ie[ae];if(de!==void 0)switch(de.length){case 2:r.vertexAttrib2fv(he.location,de);break;case 3:r.vertexAttrib3fv(he.location,de);break;case 4:r.vertexAttrib4fv(he.location,de);break;default:r.vertexAttrib1fv(he.location,de)}}}}g()}(m,x,S,w),A!==null&&r.bindBuffer(r.ELEMENT_ARRAY_BUFFER,e.get(A).buffer))},reset:_,resetDefaultState:u,dispose:function(){_();for(let m in n){let x=n[m];for(let S in x){let w=x[S];for(let A in w){let R=w[A];for(let O in R)h(R[O].object),delete R[O];delete w[A]}}delete n[m]}},releaseStatesOfGeometry:function(m){if(n[m.id]===void 0)return;let x=n[m.id];for(let S in x){let w=x[S];for(let A in w){let R=w[A];for(let O in R)h(R[O].object),delete R[O];delete w[A]}}delete n[m.id]},releaseStatesOfObject:function(m){for(let x in n){let S=n[x],w=m.isInstancedMesh===!0?m.id:0,A=S[w];if(A!==void 0){for(let R in A){let O=A[R];for(let H in O)h(O[H].object),delete O[H];delete A[R]}delete S[w],Object.keys(S).length===0&&delete n[x]}}},releaseStatesOfProgram:function(m){for(let x in n){let S=n[x];for(let w in S){let A=S[w];if(A[m.id]===void 0)continue;let R=A[m.id];for(let O in R)h(R[O].object),delete R[O];delete A[m.id]}}},initAttributes:d,enableAttribute:f,disableUnusedAttributes:g}}function i1(r,e,t){let n;function i(s,a,o){o!==0&&(r.drawArraysInstanced(n,s,a,o),t.update(a,n,o))}this.setMode=function(s){n=s},this.render=function(s,a){r.drawArrays(n,s,a),t.update(a,n,1)},this.renderInstances=i,this.renderMultiDraw=function(s,a,o){if(o===0)return;e.get("WEBGL_multi_draw").multiDrawArraysWEBGL(n,s,0,a,0,o);let h=0;for(let l=0;l<o;l++)h+=a[l];t.update(h,n,1)},this.renderMultiDrawInstances=function(s,a,o,h){if(o===0)return;let l=e.get("WEBGL_multi_draw");if(l===null)for(let d=0;d<s.length;d++)i(s[d],a[d],h[d]);else{l.multiDrawArraysInstancedWEBGL(n,s,0,a,0,h,0,o);let d=0;for(let f=0;f<o;f++)d+=a[f]*h[f];t.update(d,n,1)}}}function r1(r,e,t,n){let i;function s(h){if(h==="highp"){if(r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.HIGH_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.HIGH_FLOAT).precision>0)return"highp";h="mediump"}return h==="mediump"&&r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.MEDIUM_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.MEDIUM_FLOAT).precision>0?"mediump":"lowp"}let a=t.precision!==void 0?t.precision:"highp",o=s(a);return o!==a&&(pt("WebGLRenderer:",a,"not supported, using",o,"instead."),a=o),{isWebGL2:!0,getMaxAnisotropy:function(){if(i!==void 0)return i;if(e.has("EXT_texture_filter_anisotropic")===!0){let h=e.get("EXT_texture_filter_anisotropic");i=r.getParameter(h.MAX_TEXTURE_MAX_ANISOTROPY_EXT)}else i=0;return i},getMaxPrecision:s,textureFormatReadable:function(h){return h===Yi||n.convert(h)===r.getParameter(r.IMPLEMENTATION_COLOR_READ_FORMAT)},textureTypeReadable:function(h){let l=h===Oi&&(e.has("EXT_color_buffer_half_float")||e.has("EXT_color_buffer_float"));return!(h!==Ti&&n.convert(h)!==r.getParameter(r.IMPLEMENTATION_COLOR_READ_TYPE)&&h!==Fi&&!l)},precision:a,logarithmicDepthBuffer:t.logarithmicDepthBuffer===!0,reversedDepthBuffer:t.reversedDepthBuffer===!0&&e.has("EXT_clip_control"),maxTextures:r.getParameter(r.MAX_TEXTURE_IMAGE_UNITS),maxVertexTextures:r.getParameter(r.MAX_VERTEX_TEXTURE_IMAGE_UNITS),maxTextureSize:r.getParameter(r.MAX_TEXTURE_SIZE),maxCubemapSize:r.getParameter(r.MAX_CUBE_MAP_TEXTURE_SIZE),maxAttributes:r.getParameter(r.MAX_VERTEX_ATTRIBS),maxVertexUniforms:r.getParameter(r.MAX_VERTEX_UNIFORM_VECTORS),maxVaryings:r.getParameter(r.MAX_VARYING_VECTORS),maxFragmentUniforms:r.getParameter(r.MAX_FRAGMENT_UNIFORM_VECTORS),maxSamples:r.getParameter(r.MAX_SAMPLES),samples:r.getParameter(r.SAMPLES)}}function s1(r){let e=this,t=null,n=0,i=!1,s=!1,a=new Hn,o=new Pt,h={value:null,needsUpdate:!1};function l(d,f,v,g){let M=d!==null?d.length:0,_=null;if(M!==0){if(_=h.value,g!==!0||_===null){let u=v+4*M,m=f.matrixWorldInverse;o.getNormalMatrix(m),(_===null||_.length<u)&&(_=new Float32Array(u));for(let x=0,S=v;x!==M;++x,S+=4)a.copy(d[x]).applyMatrix4(m,o),a.normal.toArray(_,S),_[S+3]=a.constant}h.value=_,h.needsUpdate=!0}return e.numPlanes=M,e.numIntersection=0,_}this.uniform=h,this.numPlanes=0,this.numIntersection=0,this.init=function(d,f){let v=d.length!==0||f||n!==0||i;return i=f,n=d.length,v},this.beginShadows=function(){s=!0,l(null)},this.endShadows=function(){s=!1},this.setGlobalState=function(d,f){t=l(d,f,0)},this.setState=function(d,f,v){let g=d.clippingPlanes,M=d.clipIntersection,_=d.clipShadows,u=r.get(d);if(!i||g===null||g.length===0||s&&!_)s?l(null):function(){h.value!==t&&(h.value=t,h.needsUpdate=n>0),e.numPlanes=n,e.numIntersection=0}();else{let m=s?0:n,x=4*m,S=u.clippingState||null;h.value=S,S=l(g,f,x,v);for(let w=0;w!==x;++w)S[w]=t[w];u.clippingState=S,this.numIntersection=M?this.numPlanes:0,this.numPlanes+=m}}}var n0=[.125,.215,.35,.446,.526,.582],hl=20,ul=new ss,i0=new Ze,vp=null,_p=0,xp=0,yp=!1,a1=new P,Nh=class{constructor(e){this._renderer=e,this._pingPongRenderTarget=null,this._lodMax=0,this._cubeSize=0,this._sizeLods=[],this._sigmas=[],this._lodMeshes=[],this._backgroundBox=null,this._cubemapMaterial=null,this._equirectMaterial=null,this._blurMaterial=null,this._ggxMaterial=null}fromScene(e,t=0,n=.1,i=100,s={}){let{size:a=256,position:o=a1}=s;vp=this._renderer.getRenderTarget(),_p=this._renderer.getActiveCubeFace(),xp=this._renderer.getActiveMipmapLevel(),yp=this._renderer.xr.enabled,this._renderer.xr.enabled=!1,this._setSize(a);let h=this._allocateTargets();return h.depthBuffer=!0,this._sceneToCubeUV(e,n,i,h,o),t>0&&this._blur(h,0,0,t),this._applyPMREM(h),this._cleanup(h),h}fromEquirectangular(e,t=null){return this._fromTexture(e,t)}fromCubemap(e,t=null){return this._fromTexture(e,t)}compileCubemapShader(){this._cubemapMaterial===null&&(this._cubemapMaterial=a0(),this._compileMaterial(this._cubemapMaterial))}compileEquirectangularShader(){this._equirectMaterial===null&&(this._equirectMaterial=s0(),this._compileMaterial(this._equirectMaterial))}dispose(){this._dispose(),this._cubemapMaterial!==null&&this._cubemapMaterial.dispose(),this._equirectMaterial!==null&&this._equirectMaterial.dispose(),this._backgroundBox!==null&&(this._backgroundBox.geometry.dispose(),this._backgroundBox.material.dispose())}_setSize(e){this._lodMax=Math.floor(Math.log2(e)),this._cubeSize=Math.pow(2,this._lodMax)}_dispose(){this._blurMaterial!==null&&this._blurMaterial.dispose(),this._ggxMaterial!==null&&this._ggxMaterial.dispose(),this._pingPongRenderTarget!==null&&this._pingPongRenderTarget.dispose();for(let e=0;e<this._lodMeshes.length;e++)this._lodMeshes[e].geometry.dispose()}_cleanup(e){this._renderer.setRenderTarget(vp,_p,xp),this._renderer.xr.enabled=yp,e.scissorTest=!1,ka(e,0,0,e.width,e.height)}_fromTexture(e,t){e.mapping===Fa||e.mapping===Ls?this._setSize(e.image.length===0?16:e.image[0].width||e.image[0].image.width):this._setSize(e.image.width/4),vp=this._renderer.getRenderTarget(),_p=this._renderer.getActiveCubeFace(),xp=this._renderer.getActiveMipmapLevel(),yp=this._renderer.xr.enabled,this._renderer.xr.enabled=!1;let n=t||this._allocateTargets();return this._textureToCubeUV(e,n),this._applyPMREM(n),this._cleanup(n),n}_allocateTargets(){let e=3*Math.max(this._cubeSize,112),t=4*this._cubeSize,n={magFilter:Jn,minFilter:Jn,generateMipmaps:!1,type:Oi,format:Yi,colorSpace:bs,depthBuffer:!1},i=r0(e,t,n);if(this._pingPongRenderTarget===null||this._pingPongRenderTarget.width!==e||this._pingPongRenderTarget.height!==t){this._pingPongRenderTarget!==null&&this._dispose(),this._pingPongRenderTarget=r0(e,t,n);let{_lodMax:s}=this;({lodMeshes:this._lodMeshes,sizeLods:this._sizeLods,sigmas:this._sigmas}=function(a){let o=[],h=[],l=[],d=a,f=a-4+1+n0.length;for(let v=0;v<f;v++){let g=Math.pow(2,d);o.push(g);let M=1/g;v>a-4?M=n0[v-a+4-1]:v===0&&(M=0),h.push(M);let _=1/(g-2),u=-_,m=1+_,x=[u,u,m,u,m,m,u,u,m,m,u,m],S=6,w=6,A=3,R=2,O=1,H=new Float32Array(A*w*S),U=new Float32Array(R*w*S),j=new Float32Array(O*w*S);for(let Q=0;Q<S;Q++){let $=Q%3*2/3-1,ie=Q>2?0:-1,ae=[$,ie,0,$+2/3,ie,0,$+2/3,ie+1,0,$,ie,0,$+2/3,ie+1,0,$,ie+1,0];H.set(ae,A*w*Q),U.set(x,R*w*Q);let he=[Q,Q,Q,Q,Q,Q];j.set(he,O*w*Q)}let J=new Lt;J.setAttribute("position",new an(H,A)),J.setAttribute("uv",new an(U,R)),J.setAttribute("faceIndex",new an(j,O)),l.push(new Wt(J,null)),d>4&&d--}return{lodMeshes:l,sizeLods:o,sigmas:h}}(s)),this._blurMaterial=function(a,o,h){let l=new Float32Array(hl),d=new P(0,1,0);return new ai({name:"SphericalGaussianBlur",defines:{n:hl,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/h,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},samples:{value:1},weights:{value:l},latitudinal:{value:!1},dTheta:{value:0},mipInt:{value:0},poleAxis:{value:d}},vertexShader:Fh(),fragmentShader:`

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
		`,blending:or,depthTest:!1,depthWrite:!1})}(s,e,t),this._ggxMaterial=function(a,o,h){return new ai({name:"PMREMGGXConvolution",defines:{GGX_SAMPLES:256,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/h,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},roughness:{value:0},mipInt:{value:0}},vertexShader:Fh(),fragmentShader:`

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
		`,blending:or,depthTest:!1,depthWrite:!1})}(s,e,t)}return i}_compileMaterial(e){let t=new Wt(new Lt,e);this._renderer.compile(t,ul)}_sceneToCubeUV(e,t,n,i,s){let a=new Rn(90,1,t,n),o=[1,-1,1,1,1,1],h=[1,1,1,-1,-1,-1],l=this._renderer,d=l.autoClear,f=l.toneMapping;l.getClearColor(i0),l.toneMapping=Xi,l.autoClear=!1,l.state.buffers.depth.getReversed()&&(l.setRenderTarget(i),l.clearDepth(),l.setRenderTarget(null)),this._backgroundBox===null&&(this._backgroundBox=new Wt(new si,new Pn({name:"PMREM.Background",side:ui,depthWrite:!1,depthTest:!1})));let v=this._backgroundBox,g=v.material,M=!1,_=e.background;_?_.isColor&&(g.color.copy(_),e.background=null,M=!0):(g.color.copy(i0),M=!0);for(let u=0;u<6;u++){let m=u%3;m===0?(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x+h[u],s.y,s.z)):m===1?(a.up.set(0,0,o[u]),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y+h[u],s.z)):(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y,s.z+h[u]));let x=this._cubeSize;ka(i,m*x,u>2?x:0,x,x),l.setRenderTarget(i),M&&l.render(v,a),l.render(e,a)}l.toneMapping=f,l.autoClear=d,e.background=_}_textureToCubeUV(e,t){let n=this._renderer,i=e.mapping===Fa||e.mapping===Ls;i?(this._cubemapMaterial===null&&(this._cubemapMaterial=a0()),this._cubemapMaterial.uniforms.flipEnvMap.value=e.isRenderTargetTexture===!1?-1:1):this._equirectMaterial===null&&(this._equirectMaterial=s0());let s=i?this._cubemapMaterial:this._equirectMaterial,a=this._lodMeshes[0];a.material=s,s.uniforms.envMap.value=e;let o=this._cubeSize;ka(t,0,0,3*o,2*o),n.setRenderTarget(t),n.render(a,ul)}_applyPMREM(e){let t=this._renderer,n=t.autoClear;t.autoClear=!1;let i=this._lodMeshes.length;for(let s=1;s<i;s++)this._applyGGXFilter(e,s-1,s);t.autoClear=n}_applyGGXFilter(e,t,n){let i=this._renderer,s=this._pingPongRenderTarget,a=this._ggxMaterial,o=this._lodMeshes[n];o.material=a;let h=a.uniforms,l=n/(this._lodMeshes.length-1),d=t/(this._lodMeshes.length-1),f=Math.sqrt(l*l-d*d)*(0+1.25*l),{_lodMax:v}=this,g=this._sizeLods[n],M=3*g*(n>v-4?n-v+4:0),_=4*(this._cubeSize-g);h.envMap.value=e.texture,h.roughness.value=f,h.mipInt.value=v-t,ka(s,M,_,3*g,2*g),i.setRenderTarget(s),i.render(o,ul),h.envMap.value=s.texture,h.roughness.value=0,h.mipInt.value=v-n,ka(e,M,_,3*g,2*g),i.setRenderTarget(e),i.render(o,ul)}_blur(e,t,n,i,s){let a=this._pingPongRenderTarget;this._halfBlur(e,a,t,n,i,"latitudinal",s),this._halfBlur(a,e,n,n,i,"longitudinal",s)}_halfBlur(e,t,n,i,s,a,o){let h=this._renderer,l=this._blurMaterial;a!=="latitudinal"&&a!=="longitudinal"&&_t("blur direction must be either latitudinal or longitudinal!");let d=this._lodMeshes[i];d.material=l;let f=l.uniforms,v=this._sizeLods[n]-1,g=isFinite(s)?Math.PI/(2*v):2*Math.PI/39,M=s/g,_=isFinite(s)?1+Math.floor(3*M):hl;_>hl&&pt(`sigmaRadians, ${s}, is too large and will clip, as it requested ${_} samples when the maximum is set to 20`);let u=[],m=0;for(let w=0;w<hl;++w){let A=w/M,R=Math.exp(-A*A/2);u.push(R),w===0?m+=R:w<_&&(m+=2*R)}for(let w=0;w<u.length;w++)u[w]=u[w]/m;f.envMap.value=e.texture,f.samples.value=_,f.weights.value=u,f.latitudinal.value=a==="latitudinal",o&&(f.poleAxis.value=o);let{_lodMax:x}=this;f.dTheta.value=g,f.mipInt.value=x-n;let S=this._sizeLods[i];ka(t,3*S*(i>x-4?i-x+4:0),4*(this._cubeSize-S),3*S,2*S),h.setRenderTarget(t),h.render(d,ul)}};function r0(r,e,t){let n=new Vn(r,e,t);return n.texture.mapping=ll,n.texture.name="PMREM.cubeUv",n.scissorTest=!0,n}function ka(r,e,t,n,i){r.viewport.set(e,t,n,i),r.scissor.set(e,t,n,i)}function s0(){return new ai({name:"EquirectangularToCubeUV",uniforms:{envMap:{value:null}},vertexShader:Fh(),fragmentShader:`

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
		`,blending:or,depthTest:!1,depthWrite:!1})}function a0(){return new ai({name:"CubemapToCubeUV",uniforms:{envMap:{value:null},flipEnvMap:{value:-1}},vertexShader:Fh(),fragmentShader:`

			precision mediump float;
			precision mediump int;

			uniform float flipEnvMap;

			varying vec3 vOutputDirection;

			uniform samplerCube envMap;

			void main() {

				gl_FragColor = textureCube( envMap, vec3( flipEnvMap * vOutputDirection.x, vOutputDirection.yz ) );

			}
		`,blending:or,depthTest:!1,depthWrite:!1})}function Fh(){return`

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
	`}var Oh=class extends Vn{constructor(e=1,t={}){super(e,e,t),this.isWebGLCubeRenderTarget=!0;let n={width:e,height:e,depth:1},i=[n,n,n,n,n,n];this.texture=new Vo(i),this._setTextureOptions(t),this.texture.isRenderTargetTexture=!0}fromEquirectangularTexture(e,t){this.texture.type=t.type,this.texture.colorSpace=t.colorSpace,this.texture.generateMipmaps=t.generateMipmaps,this.texture.minFilter=t.minFilter,this.texture.magFilter=t.magFilter;let n={uniforms:{tEquirect:{value:null}},vertexShader:`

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
			`},i=new si(5,5,5),s=new ai({name:"CubemapFromEquirect",uniforms:Os(n.uniforms),vertexShader:n.vertexShader,fragmentShader:n.fragmentShader,side:ui,blending:or});s.uniforms.tEquirect.value=t;let a=new Wt(i,s),o=t.minFilter;return t.minFilter===Ds&&(t.minFilter=Jn),new mh(1,10,this).update(e,a),t.minFilter=o,a.geometry.dispose(),a.material.dispose(),this}clear(e,t=!0,n=!0,i=!0){let s=e.getRenderTarget();for(let a=0;a<6;a++)e.setRenderTarget(this,a),e.clear(t,n,i);e.setRenderTarget(s)}};function o1(r){let e=new WeakMap,t=new WeakMap,n=null;function i(o,h){return h===_h?o.mapping=Fa:h===xh&&(o.mapping=Ls),o}function s(o){let h=o.target;h.removeEventListener("dispose",s);let l=e.get(h);l!==void 0&&(e.delete(h),l.dispose())}function a(o){let h=o.target;h.removeEventListener("dispose",a);let l=t.get(h);l!==void 0&&(t.delete(h),l.dispose())}return{get:function(o,h=!1){return o==null?null:h?function(l){if(l&&l.isTexture){let d=l.mapping,f=d===_h||d===xh,v=d===Fa||d===Ls;if(f||v){let g=t.get(l),M=g!==void 0?g.texture.pmremVersion:0;if(l.isRenderTargetTexture&&l.pmremVersion!==M)return n===null&&(n=new Nh(r)),g=f?n.fromEquirectangular(l,g):n.fromCubemap(l,g),g.texture.pmremVersion=l.pmremVersion,t.set(l,g),g.texture;if(g!==void 0)return g.texture;{let _=l.image;return f&&_&&_.height>0||v&&_&&function(u){let m=0,x=6;for(let S=0;S<x;S++)u[S]!==void 0&&m++;return m===x}(_)?(n===null&&(n=new Nh(r)),g=f?n.fromEquirectangular(l):n.fromCubemap(l),g.texture.pmremVersion=l.pmremVersion,t.set(l,g),l.addEventListener("dispose",a),g.texture):null}}}return l}(o):function(l){if(l&&l.isTexture){let d=l.mapping;if(d===_h||d===xh){if(e.has(l))return i(e.get(l).texture,l.mapping);{let f=l.image;if(f&&f.height>0){let v=new Oh(f.height);return v.fromEquirectangularTexture(r,l),e.set(l,v),l.addEventListener("dispose",s),i(v.texture,l.mapping)}return null}}}return l}(o)},dispose:function(){e=new WeakMap,t=new WeakMap,n!==null&&(n.dispose(),n=null)}}}function l1(r){let e={};function t(n){if(e[n]!==void 0)return e[n];let i=r.getExtension(n);return e[n]=i,i}return{has:function(n){return t(n)!==null},init:function(){t("EXT_color_buffer_float"),t("WEBGL_clip_cull_distance"),t("OES_texture_float_linear"),t("EXT_color_buffer_half_float"),t("WEBGL_multisampled_render_to_texture"),t("WEBGL_render_shared_exponent")},get:function(n){let i=t(n);return i===null&&Uo("WebGLRenderer: "+n+" extension not supported."),i}}}function c1(r,e,t,n){let i={},s=new WeakMap;function a(h){let l=h.target;l.index!==null&&e.remove(l.index);for(let f in l.attributes)e.remove(l.attributes[f]);l.removeEventListener("dispose",a),delete i[l.id];let d=s.get(l);d&&(e.remove(d),s.delete(l)),n.releaseStatesOfGeometry(l),l.isInstancedBufferGeometry===!0&&delete l._maxInstanceCount,t.memory.geometries--}function o(h){let l=[],d=h.index,f=h.attributes.position,v=0;if(f===void 0)return;if(d!==null){let _=d.array;v=d.version;for(let u=0,m=_.length;u<m;u+=3){let x=_[u+0],S=_[u+1],w=_[u+2];l.push(x,S,S,w,w,x)}}else{let _=f.array;v=f.version;for(let u=0,m=_.length/3-1;u<m;u+=3){let x=u+0,S=u+1,w=u+2;l.push(x,S,S,w,w,x)}}let g=new(f.count>=65535?Bo:Oo)(l,1);g.version=v;let M=s.get(h);M&&e.remove(M),s.set(h,g)}return{get:function(h,l){return i[l.id]===!0||(l.addEventListener("dispose",a),i[l.id]=!0,t.memory.geometries++),l},update:function(h){let l=h.attributes;for(let d in l)e.update(l[d],r.ARRAY_BUFFER)},getWireframeAttribute:function(h){let l=s.get(h);if(l){let d=h.index;d!==null&&l.version<d.version&&o(h)}else o(h);return s.get(h)}}}function h1(r,e,t){let n,i,s;function a(o,h,l){l!==0&&(r.drawElementsInstanced(n,h,i,o*s,l),t.update(h,n,l))}this.setMode=function(o){n=o},this.setIndex=function(o){i=o.type,s=o.bytesPerElement},this.render=function(o,h){r.drawElements(n,h,i,o*s),t.update(h,n,1)},this.renderInstances=a,this.renderMultiDraw=function(o,h,l){if(l===0)return;e.get("WEBGL_multi_draw").multiDrawElementsWEBGL(n,h,0,i,o,0,l);let d=0;for(let f=0;f<l;f++)d+=h[f];t.update(d,n,1)},this.renderMultiDrawInstances=function(o,h,l,d){if(l===0)return;let f=e.get("WEBGL_multi_draw");if(f===null)for(let v=0;v<o.length;v++)a(o[v]/s,h[v],d[v]);else{f.multiDrawElementsInstancedWEBGL(n,h,0,i,o,0,d,0,l);let v=0;for(let g=0;g<l;g++)v+=h[g]*d[g];t.update(v,n,1)}}}function u1(r){let e={frame:0,calls:0,triangles:0,points:0,lines:0};return{memory:{geometries:0,textures:0},render:e,programs:null,autoReset:!0,reset:function(){e.calls=0,e.triangles=0,e.points=0,e.lines=0},update:function(t,n,i){switch(e.calls++,n){case r.TRIANGLES:e.triangles+=i*(t/3);break;case r.LINES:e.lines+=i*(t/2);break;case r.LINE_STRIP:e.lines+=i*(t-1);break;case r.LINE_LOOP:e.lines+=i*t;break;case r.POINTS:e.points+=i*t;break;default:_t("WebGLInfo: Unknown draw mode:",n)}}}}function d1(r,e,t){let n=new WeakMap,i=new sn;return{update:function(s,a,o){let h=s.morphTargetInfluences,l=a.morphAttributes.position||a.morphAttributes.normal||a.morphAttributes.color,d=l!==void 0?l.length:0,f=n.get(a);if(f===void 0||f.count!==d){let H=function(){R.dispose(),n.delete(a),a.removeEventListener("dispose",H)};f!==void 0&&f.texture.dispose();let v=a.morphAttributes.position!==void 0,g=a.morphAttributes.normal!==void 0,M=a.morphAttributes.color!==void 0,_=a.morphAttributes.position||[],u=a.morphAttributes.normal||[],m=a.morphAttributes.color||[],x=0;v===!0&&(x=1),g===!0&&(x=2),M===!0&&(x=3);let S=a.attributes.position.count*x,w=1;S>e.maxTextureSize&&(w=Math.ceil(S/e.maxTextureSize),S=e.maxTextureSize);let A=new Float32Array(S*w*4*d),R=new No(A,S,w,d);R.type=Fi,R.needsUpdate=!0;let O=4*x;for(let U=0;U<d;U++){let j=_[U],J=u[U],Q=m[U],$=S*w*4*U;for(let ie=0;ie<j.count;ie++){let ae=ie*O;v===!0&&(i.fromBufferAttribute(j,ie),A[$+ae+0]=i.x,A[$+ae+1]=i.y,A[$+ae+2]=i.z,A[$+ae+3]=0),g===!0&&(i.fromBufferAttribute(J,ie),A[$+ae+4]=i.x,A[$+ae+5]=i.y,A[$+ae+6]=i.z,A[$+ae+7]=0),M===!0&&(i.fromBufferAttribute(Q,ie),A[$+ae+8]=i.x,A[$+ae+9]=i.y,A[$+ae+10]=i.z,A[$+ae+11]=Q.itemSize===4?i.w:1)}}f={count:d,texture:R,size:new Oe(S,w)},n.set(a,f),a.addEventListener("dispose",H)}if(s.isInstancedMesh===!0&&s.morphTexture!==null)o.getUniforms().setValue(r,"morphTexture",s.morphTexture,t);else{let v=0;for(let M=0;M<h.length;M++)v+=h[M];let g=a.morphTargetsRelative?1:1-v;o.getUniforms().setValue(r,"morphTargetBaseInfluence",g),o.getUniforms().setValue(r,"morphTargetInfluences",h)}o.getUniforms().setValue(r,"morphTargetsTexture",f.texture,t),o.getUniforms().setValue(r,"morphTargetsTextureSize",f.size)}}}function p1(r,e,t,n,i){let s=new WeakMap;function a(o){let h=o.target;h.removeEventListener("dispose",a),n.releaseStatesOfObject(h),t.remove(h.instanceMatrix),h.instanceColor!==null&&t.remove(h.instanceColor)}return{update:function(o){let h=i.render.frame,l=o.geometry,d=e.get(o,l);if(s.get(d)!==h&&(e.update(d),s.set(d,h)),o.isInstancedMesh&&(o.hasEventListener("dispose",a)===!1&&o.addEventListener("dispose",a),s.get(o)!==h&&(t.update(o.instanceMatrix,r.ARRAY_BUFFER),o.instanceColor!==null&&t.update(o.instanceColor,r.ARRAY_BUFFER),s.set(o,h))),o.isSkinnedMesh){let f=o.skeleton;s.get(f)!==h&&(f.update(),s.set(f,h))}return d},dispose:function(){s=new WeakMap}}}var f1={[yd]:"LINEAR_TONE_MAPPING",[Md]:"REINHARD_TONE_MAPPING",[bd]:"CINEON_TONE_MAPPING",[ol]:"ACES_FILMIC_TONE_MAPPING",[Ed]:"AGX_TONE_MAPPING",[Td]:"NEUTRAL_TONE_MAPPING",[Sd]:"CUSTOM_TONE_MAPPING"};function m1(r,e,t,n,i){let s=new Vn(e,t,{type:r,depthBuffer:n,stencilBuffer:i}),a=new Vn(e,t,{type:Oi,depthBuffer:!1,stencilBuffer:!1}),o=new Lt;o.setAttribute("position",new tt([-1,3,0,-1,-1,0,3,-1,0],3)),o.setAttribute("uv",new tt([0,2,0,0,2,0],2));let h=new th({uniforms:{tDiffuse:{value:null}},vertexShader:`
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
			}`,depthTest:!1,depthWrite:!1}),l=new Wt(o,h),d=new ss(-1,1,1,-1,0,1),f,v=null,g=null,M=!1,_=null,u=[],m=!1;this.setSize=function(x,S){s.setSize(x,S),a.setSize(x,S);for(let w=0;w<u.length;w++){let A=u[w];A.setSize&&A.setSize(x,S)}},this.setEffects=function(x){u=x,m=u.length>0&&u[0].isRenderPass===!0;let S=s.width,w=s.height;for(let A=0;A<u.length;A++){let R=u[A];R.setSize&&R.setSize(S,w)}},this.begin=function(x,S){if(M||x.toneMapping===Xi&&u.length===0)return!1;if(_=S,S!==null){let w=S.width,A=S.height;s.width===w&&s.height===A||this.setSize(w,A)}return m===!1&&x.setRenderTarget(s),f=x.toneMapping,x.toneMapping=Xi,!0},this.hasRenderPass=function(){return m},this.end=function(x,S){x.toneMapping=f,M=!0;let w=s,A=a;for(let R=0;R<u.length;R++){let O=u[R];if(O.enabled!==!1&&(O.render(x,A,w,S),O.needsSwap!==!1)){let H=w;w=A,A=H}}if(v!==x.outputColorSpace||g!==x.toneMapping){v=x.outputColorSpace,g=x.toneMapping,h.defines={},Gt.getTransfer(v)===en&&(h.defines.SRGB_TRANSFER="");let R=f1[g];R&&(h.defines[R]=""),h.needsUpdate=!0}h.uniforms.tDiffuse.value=w.texture,x.setRenderTarget(_),x.render(l,d),_=null,M=!1},this.isCompositing=function(){return M},this.dispose=function(){s.dispose(),a.dispose(),o.dispose(),h.dispose()}}var T0=new Zn,Sp=new ar(1,1),w0=new No,A0=new Cc,C0=new Vo,o0=[],l0=[],c0=new Float32Array(16),h0=new Float32Array(9),u0=new Float32Array(4);function Ga(r,e,t){let n=r[0];if(n<=0||n>0)return r;let i=e*t,s=o0[i];if(s===void 0&&(s=new Float32Array(i),o0[i]=s),e!==0){n.toArray(s,0);for(let a=1,o=0;a!==e;++a)o+=t,r[a].toArray(s,o)}return s}function Ln(r,e){if(r.length!==e.length)return!1;for(let t=0,n=r.length;t<n;t++)if(r[t]!==e[t])return!1;return!0}function Dn(r,e){for(let t=0,n=e.length;t<n;t++)r[t]=e[t]}function Bh(r,e){let t=l0[e];t===void 0&&(t=new Int32Array(e),l0[e]=t);for(let n=0;n!==e;++n)t[n]=r.allocateTextureUnit();return t}function g1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1f(this.addr,e),t[0]=e)}function v1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2f(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2fv(this.addr,e),Dn(t,e)}}function _1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3f(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else if(e.r!==void 0)t[0]===e.r&&t[1]===e.g&&t[2]===e.b||(r.uniform3f(this.addr,e.r,e.g,e.b),t[0]=e.r,t[1]=e.g,t[2]=e.b);else{if(Ln(t,e))return;r.uniform3fv(this.addr,e),Dn(t,e)}}function x1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4f(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4fv(this.addr,e),Dn(t,e)}}function y1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix2fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;u0.set(n),r.uniformMatrix2fv(this.addr,!1,u0),Dn(t,n)}}function M1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix3fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;h0.set(n),r.uniformMatrix3fv(this.addr,!1,h0),Dn(t,n)}}function b1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix4fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;c0.set(n),r.uniformMatrix4fv(this.addr,!1,c0),Dn(t,n)}}function S1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1i(this.addr,e),t[0]=e)}function E1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2i(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2iv(this.addr,e),Dn(t,e)}}function T1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3i(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(Ln(t,e))return;r.uniform3iv(this.addr,e),Dn(t,e)}}function w1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4i(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4iv(this.addr,e),Dn(t,e)}}function A1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1ui(this.addr,e),t[0]=e)}function C1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2ui(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2uiv(this.addr,e),Dn(t,e)}}function R1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3ui(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(Ln(t,e))return;r.uniform3uiv(this.addr,e),Dn(t,e)}}function P1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4ui(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4uiv(this.addr,e),Dn(t,e)}}function I1(r,e,t){let n=this.cache,i=t.allocateTextureUnit(),s;n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),this.type===r.SAMPLER_2D_SHADOW?(Sp.compareFunction=t.isReversedDepthBuffer()?Ih:Ph,s=Sp):s=T0,t.setTexture2D(e||s,i)}function L1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture3D(e||A0,i)}function D1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTextureCube(e||C0,i)}function U1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture2DArray(e||w0,i)}function N1(r,e){r.uniform1fv(this.addr,e)}function F1(r,e){let t=Ga(e,this.size,2);r.uniform2fv(this.addr,t)}function O1(r,e){let t=Ga(e,this.size,3);r.uniform3fv(this.addr,t)}function B1(r,e){let t=Ga(e,this.size,4);r.uniform4fv(this.addr,t)}function z1(r,e){let t=Ga(e,this.size,4);r.uniformMatrix2fv(this.addr,!1,t)}function k1(r,e){let t=Ga(e,this.size,9);r.uniformMatrix3fv(this.addr,!1,t)}function H1(r,e){let t=Ga(e,this.size,16);r.uniformMatrix4fv(this.addr,!1,t)}function V1(r,e){r.uniform1iv(this.addr,e)}function G1(r,e){r.uniform2iv(this.addr,e)}function W1(r,e){r.uniform3iv(this.addr,e)}function j1(r,e){r.uniform4iv(this.addr,e)}function X1(r,e){r.uniform1uiv(this.addr,e)}function q1(r,e){r.uniform2uiv(this.addr,e)}function Y1(r,e){r.uniform3uiv(this.addr,e)}function Z1(r,e){r.uniform4uiv(this.addr,e)}function J1(r,e,t){let n=this.cache,i=e.length,s=Bh(t,i),a;Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s)),a=this.type===r.SAMPLER_2D_SHADOW?Sp:T0;for(let o=0;o!==i;++o)t.setTexture2D(e[o]||a,s[o])}function K1(r,e,t){let n=this.cache,i=e.length,s=Bh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTexture3D(e[a]||A0,s[a])}function $1(r,e,t){let n=this.cache,i=e.length,s=Bh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTextureCube(e[a]||C0,s[a])}function Q1(r,e,t){let n=this.cache,i=e.length,s=Bh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTexture2DArray(e[a]||w0,s[a])}var Ep=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.setValue=function(i){switch(i){case 5126:return g1;case 35664:return v1;case 35665:return _1;case 35666:return x1;case 35674:return y1;case 35675:return M1;case 35676:return b1;case 5124:case 35670:return S1;case 35667:case 35671:return E1;case 35668:case 35672:return T1;case 35669:case 35673:return w1;case 5125:return A1;case 36294:return C1;case 36295:return R1;case 36296:return P1;case 35678:case 36198:case 36298:case 36306:case 35682:return I1;case 35679:case 36299:case 36307:return L1;case 35680:case 36300:case 36308:case 36293:return D1;case 36289:case 36303:case 36311:case 36292:return U1}}(t.type)}},Tp=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.size=t.size,this.setValue=function(i){switch(i){case 5126:return N1;case 35664:return F1;case 35665:return O1;case 35666:return B1;case 35674:return z1;case 35675:return k1;case 35676:return H1;case 5124:case 35670:return V1;case 35667:case 35671:return G1;case 35668:case 35672:return W1;case 35669:case 35673:return j1;case 5125:return X1;case 36294:return q1;case 36295:return Y1;case 36296:return Z1;case 35678:case 36198:case 36298:case 36306:case 35682:return J1;case 35679:case 36299:case 36307:return K1;case 35680:case 36300:case 36308:case 36293:return $1;case 36289:case 36303:case 36311:case 36292:return Q1}}(t.type)}},wp=class{constructor(e){this.id=e,this.seq=[],this.map={}}setValue(e,t,n){let i=this.seq;for(let s=0,a=i.length;s!==a;++s){let o=i[s];o.setValue(e,t[o.id],n)}}},Mp=/(\w+)(\])?(\[|\.)?/g;function d0(r,e){r.seq.push(e),r.map[e.id]=e}function ev(r,e,t){let n=r.name,i=n.length;for(Mp.lastIndex=0;;){let s=Mp.exec(n),a=Mp.lastIndex,o=s[1],h=s[2]==="]",l=s[3];if(h&&(o|=0),l===void 0||l==="["&&a+2===i){d0(t,l===void 0?new Ep(o,r,e):new Tp(o,r,e));break}{let d=t.map[o];d===void 0&&(d=new wp(o),d0(t,d)),t=d}}}var Ha=class{constructor(e,t){this.seq=[],this.map={};let n=e.getProgramParameter(t,e.ACTIVE_UNIFORMS);for(let a=0;a<n;++a){let o=e.getActiveUniform(t,a);ev(o,e.getUniformLocation(t,o.name),this)}let i=[],s=[];for(let a of this.seq)a.type===e.SAMPLER_2D_SHADOW||a.type===e.SAMPLER_CUBE_SHADOW||a.type===e.SAMPLER_2D_ARRAY_SHADOW?i.push(a):s.push(a);i.length>0&&(this.seq=i.concat(s))}setValue(e,t,n,i){let s=this.map[t];s!==void 0&&s.setValue(e,n,i)}setOptional(e,t,n){let i=t[n];i!==void 0&&this.setValue(e,n,i)}static upload(e,t,n,i){for(let s=0,a=t.length;s!==a;++s){let o=t[s],h=n[o.id];h.needsUpdate!==!1&&o.setValue(e,h.value,i)}}static seqWithValue(e,t){let n=[];for(let i=0,s=e.length;i!==s;++i){let a=e[i];a.id in t&&n.push(a)}return n}};function p0(r,e,t){let n=r.createShader(e);return r.shaderSource(n,t),r.compileShader(n),n}var tv=0,f0=new Pt;function m0(r,e,t){let n=r.getShaderParameter(e,r.COMPILE_STATUS),i=(r.getShaderInfoLog(e)||"").trim();if(n&&i==="")return"";let s=/ERROR: 0:(\d+)/.exec(i);if(s){let a=parseInt(s[1]);return t.toUpperCase()+`

`+i+`

`+function(o,h){let l=o.split(`
`),d=[],f=Math.max(h-6,0),v=Math.min(h+6,l.length);for(let g=f;g<v;g++){let M=g+1;d.push(`${M===h?">":" "} ${M}: ${l[g]}`)}return d.join(`
`)}(r.getShaderSource(e),a)}return i}function nv(r,e){let t=function(n){Gt._getMatrix(f0,Gt.workingColorSpace,n);let i=`mat3( ${f0.elements.map(s=>s.toFixed(4))} )`;switch(Gt.getTransfer(n)){case Do:return[i,"LinearTransferOETF"];case en:return[i,"sRGBTransferOETF"];default:return pt("WebGLProgram: Unsupported color space: ",n),[i,"LinearTransferOETF"]}}(e);return[`vec4 ${r}( vec4 value ) {`,`	return ${t[1]}( vec4( value.rgb * ${t[0]}, value.a ) );`,"}"].join(`
`)}var iv={[yd]:"Linear",[Md]:"Reinhard",[bd]:"Cineon",[ol]:"ACESFilmic",[Ed]:"AgX",[Td]:"Neutral",[Sd]:"Custom"};function rv(r,e){let t=iv[e];return t===void 0?(pt("WebGLProgram: Unsupported toneMapping:",e),"vec3 "+r+"( vec3 color ) { return LinearToneMapping( color ); }"):"vec3 "+r+"( vec3 color ) { return "+t+"ToneMapping( color ); }"}var Uh=new P;function sv(){return Gt.getLuminanceCoefficients(Uh),["float luminance( const in vec3 rgb ) {",`	const vec3 weights = vec3( ${Uh.x.toFixed(4)}, ${Uh.y.toFixed(4)}, ${Uh.z.toFixed(4)} );`,"	return dot( weights, rgb );","}"].join(`
`)}function dl(r){return r!==""}function g0(r,e){let t=e.numSpotLightShadows+e.numSpotLightMaps-e.numSpotLightShadowsWithMaps;return r.replace(/NUM_DIR_LIGHTS/g,e.numDirLights).replace(/NUM_SPOT_LIGHTS/g,e.numSpotLights).replace(/NUM_SPOT_LIGHT_MAPS/g,e.numSpotLightMaps).replace(/NUM_SPOT_LIGHT_COORDS/g,t).replace(/NUM_RECT_AREA_LIGHTS/g,e.numRectAreaLights).replace(/NUM_POINT_LIGHTS/g,e.numPointLights).replace(/NUM_HEMI_LIGHTS/g,e.numHemiLights).replace(/NUM_DIR_LIGHT_SHADOWS/g,e.numDirLightShadows).replace(/NUM_SPOT_LIGHT_SHADOWS_WITH_MAPS/g,e.numSpotLightShadowsWithMaps).replace(/NUM_SPOT_LIGHT_SHADOWS/g,e.numSpotLightShadows).replace(/NUM_POINT_LIGHT_SHADOWS/g,e.numPointLightShadows)}function v0(r,e){return r.replace(/NUM_CLIPPING_PLANES/g,e.numClippingPlanes).replace(/UNION_CLIPPING_PLANES/g,e.numClippingPlanes-e.numClipIntersection)}var av=/^[ \t]*#include +<([\w\d./]+)>/gm;function Ap(r){return r.replace(av,lv)}var ov=new Map;function lv(r,e){let t=Nt[e];if(t===void 0){let n=ov.get(e);if(n===void 0)throw new Error("Can not resolve #include <"+e+">");t=Nt[n],pt('WebGLRenderer: Shader chunk "%s" has been deprecated. Use "%s" instead.',e,n)}return Ap(t)}var cv=/#pragma unroll_loop_start\s+for\s*\(\s*int\s+i\s*=\s*(\d+)\s*;\s*i\s*<\s*(\d+)\s*;\s*i\s*\+\+\s*\)\s*{([\s\S]+?)}\s+#pragma unroll_loop_end/g;function _0(r){return r.replace(cv,hv)}function hv(r,e,t,n){let i="";for(let s=parseInt(e);s<parseInt(t);s++)i+=n.replace(/\[\s*i\s*\]/g,"[ "+s+" ]").replace(/UNROLLED_LOOP_INDEX/g,s);return i}function x0(r){let e=`precision ${r.precision} float;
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
#define LOW_PRECISION`),e}var uv={[Ps]:"SHADOWMAP_TYPE_PCF",[Da]:"SHADOWMAP_TYPE_VSM"},dv={[Fa]:"ENVMAP_TYPE_CUBE",[Ls]:"ENVMAP_TYPE_CUBE",[ll]:"ENVMAP_TYPE_CUBE_UV"},pv={[Ls]:"ENVMAP_MODE_REFRACTION"},fv={[Lm]:"ENVMAP_BLENDING_MULTIPLY",[Dm]:"ENVMAP_BLENDING_MIX",[Um]:"ENVMAP_BLENDING_ADD"};function mv(r,e,t,n){let i=r.getContext(),s=t.defines,a=t.vertexShader,o=t.fragmentShader,h=function(J){return uv[J.shadowMapType]||"SHADOWMAP_TYPE_BASIC"}(t),l=function(J){return J.envMap===!1?"ENVMAP_TYPE_CUBE":dv[J.envMapMode]||"ENVMAP_TYPE_CUBE"}(t),d=function(J){return J.envMap===!1?"ENVMAP_MODE_REFLECTION":pv[J.envMapMode]||"ENVMAP_MODE_REFLECTION"}(t),f=function(J){return J.envMap===!1?"ENVMAP_BLENDING_NONE":fv[J.combine]||"ENVMAP_BLENDING_NONE"}(t),v=function(J){let Q=J.envMapCubeUVHeight;if(Q===null)return null;let $=Math.log2(Q)-2,ie=1/Q;return{texelWidth:1/(3*Math.max(Math.pow(2,$),112)),texelHeight:ie,maxMip:$}}(t),g=function(J){return[J.extensionClipCullDistance?"#extension GL_ANGLE_clip_cull_distance : require":"",J.extensionMultiDraw?"#extension GL_ANGLE_multi_draw : require":""].filter(dl).join(`
`)}(t),M=function(J){let Q=[];for(let $ in J){let ie=J[$];ie!==!1&&Q.push("#define "+$+" "+ie)}return Q.join(`
`)}(s),_=i.createProgram(),u,m,x=t.glslVersion?"#version "+t.glslVersion+`
`:"";t.isRawShaderMaterial?(u=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M].filter(dl).join(`
`),u.length>0&&(u+=`
`),m=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M].filter(dl).join(`
`),m.length>0&&(m+=`
`)):(u=[x0(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M,t.extensionClipCullDistance?"#define USE_CLIP_DISTANCE":"",t.batching?"#define USE_BATCHING":"",t.batchingColor?"#define USE_BATCHING_COLOR":"",t.instancing?"#define USE_INSTANCING":"",t.instancingColor?"#define USE_INSTANCING_COLOR":"",t.instancingMorph?"#define USE_INSTANCING_MORPH":"",t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.map?"#define USE_MAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+d:"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.displacementMap?"#define USE_DISPLACEMENTMAP":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.mapUv?"#define MAP_UV "+t.mapUv:"",t.alphaMapUv?"#define ALPHAMAP_UV "+t.alphaMapUv:"",t.lightMapUv?"#define LIGHTMAP_UV "+t.lightMapUv:"",t.aoMapUv?"#define AOMAP_UV "+t.aoMapUv:"",t.emissiveMapUv?"#define EMISSIVEMAP_UV "+t.emissiveMapUv:"",t.bumpMapUv?"#define BUMPMAP_UV "+t.bumpMapUv:"",t.normalMapUv?"#define NORMALMAP_UV "+t.normalMapUv:"",t.displacementMapUv?"#define DISPLACEMENTMAP_UV "+t.displacementMapUv:"",t.metalnessMapUv?"#define METALNESSMAP_UV "+t.metalnessMapUv:"",t.roughnessMapUv?"#define ROUGHNESSMAP_UV "+t.roughnessMapUv:"",t.anisotropyMapUv?"#define ANISOTROPYMAP_UV "+t.anisotropyMapUv:"",t.clearcoatMapUv?"#define CLEARCOATMAP_UV "+t.clearcoatMapUv:"",t.clearcoatNormalMapUv?"#define CLEARCOAT_NORMALMAP_UV "+t.clearcoatNormalMapUv:"",t.clearcoatRoughnessMapUv?"#define CLEARCOAT_ROUGHNESSMAP_UV "+t.clearcoatRoughnessMapUv:"",t.iridescenceMapUv?"#define IRIDESCENCEMAP_UV "+t.iridescenceMapUv:"",t.iridescenceThicknessMapUv?"#define IRIDESCENCE_THICKNESSMAP_UV "+t.iridescenceThicknessMapUv:"",t.sheenColorMapUv?"#define SHEEN_COLORMAP_UV "+t.sheenColorMapUv:"",t.sheenRoughnessMapUv?"#define SHEEN_ROUGHNESSMAP_UV "+t.sheenRoughnessMapUv:"",t.specularMapUv?"#define SPECULARMAP_UV "+t.specularMapUv:"",t.specularColorMapUv?"#define SPECULAR_COLORMAP_UV "+t.specularColorMapUv:"",t.specularIntensityMapUv?"#define SPECULAR_INTENSITYMAP_UV "+t.specularIntensityMapUv:"",t.transmissionMapUv?"#define TRANSMISSIONMAP_UV "+t.transmissionMapUv:"",t.thicknessMapUv?"#define THICKNESSMAP_UV "+t.thicknessMapUv:"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors?"#define USE_COLOR":"",t.vertexAlphas?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.flatShading?"#define FLAT_SHADED":"",t.skinning?"#define USE_SKINNING":"",t.morphTargets?"#define USE_MORPHTARGETS":"",t.morphNormals&&t.flatShading===!1?"#define USE_MORPHNORMALS":"",t.morphColors?"#define USE_MORPHCOLORS":"",t.morphTargetsCount>0?"#define MORPHTARGETS_TEXTURE_STRIDE "+t.morphTextureStride:"",t.morphTargetsCount>0?"#define MORPHTARGETS_COUNT "+t.morphTargetsCount:"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+h:"",t.sizeAttenuation?"#define USE_SIZEATTENUATION":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 modelMatrix;","uniform mat4 modelViewMatrix;","uniform mat4 projectionMatrix;","uniform mat4 viewMatrix;","uniform mat3 normalMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;","#ifdef USE_INSTANCING","	attribute mat4 instanceMatrix;","#endif","#ifdef USE_INSTANCING_COLOR","	attribute vec3 instanceColor;","#endif","#ifdef USE_INSTANCING_MORPH","	uniform sampler2D morphTexture;","#endif","attribute vec3 position;","attribute vec3 normal;","attribute vec2 uv;","#ifdef USE_UV1","	attribute vec2 uv1;","#endif","#ifdef USE_UV2","	attribute vec2 uv2;","#endif","#ifdef USE_UV3","	attribute vec2 uv3;","#endif","#ifdef USE_TANGENT","	attribute vec4 tangent;","#endif","#if defined( USE_COLOR_ALPHA )","	attribute vec4 color;","#elif defined( USE_COLOR )","	attribute vec3 color;","#endif","#ifdef USE_SKINNING","	attribute vec4 skinIndex;","	attribute vec4 skinWeight;","#endif",`
`].filter(dl).join(`
`),m=[x0(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M,t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.alphaToCoverage?"#define ALPHA_TO_COVERAGE":"",t.map?"#define USE_MAP":"",t.matcap?"#define USE_MATCAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+l:"",t.envMap?"#define "+d:"",t.envMap?"#define "+f:"",v?"#define CUBEUV_TEXEL_WIDTH "+v.texelWidth:"",v?"#define CUBEUV_TEXEL_HEIGHT "+v.texelHeight:"",v?"#define CUBEUV_MAX_MIP "+v.maxMip+".0":"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoat?"#define USE_CLEARCOAT":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.dispersion?"#define USE_DISPERSION":"",t.iridescence?"#define USE_IRIDESCENCE":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaTest?"#define USE_ALPHATEST":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.sheen?"#define USE_SHEEN":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors||t.instancingColor?"#define USE_COLOR":"",t.vertexAlphas||t.batchingColor?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.gradientMap?"#define USE_GRADIENTMAP":"",t.flatShading?"#define FLAT_SHADED":"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+h:"",t.premultipliedAlpha?"#define PREMULTIPLIED_ALPHA":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.decodeVideoTexture?"#define DECODE_VIDEO_TEXTURE":"",t.decodeVideoTextureEmissive?"#define DECODE_VIDEO_TEXTURE_EMISSIVE":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 viewMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;",t.toneMapping!==Xi?"#define TONE_MAPPING":"",t.toneMapping!==Xi?Nt.tonemapping_pars_fragment:"",t.toneMapping!==Xi?rv("toneMapping",t.toneMapping):"",t.dithering?"#define DITHERING":"",t.opaque?"#define OPAQUE":"",Nt.colorspace_pars_fragment,nv("linearToOutputTexel",t.outputColorSpace),sv(),t.useDepthPacking?"#define DEPTH_PACKING "+t.depthPacking:"",`
`].filter(dl).join(`
`)),a=Ap(a),a=g0(a,t),a=v0(a,t),o=Ap(o),o=g0(o,t),o=v0(o,t),a=_0(a),o=_0(o),t.isRawShaderMaterial!==!0&&(x=`#version 300 es
`,u=[g,"#define attribute in","#define varying out","#define texture2D texture"].join(`
`)+`
`+u,m=["#define varying in",t.glslVersion===up?"":"layout(location = 0) out highp vec4 pc_fragColor;",t.glslVersion===up?"":"#define gl_FragColor pc_fragColor","#define gl_FragDepthEXT gl_FragDepth","#define texture2D texture","#define textureCube texture","#define texture2DProj textureProj","#define texture2DLodEXT textureLod","#define texture2DProjLodEXT textureProjLod","#define textureCubeLodEXT textureLod","#define texture2DGradEXT textureGrad","#define texture2DProjGradEXT textureProjGrad","#define textureCubeGradEXT textureGrad"].join(`
`)+`
`+m);let S=x+u+a,w=x+m+o,A=p0(i,i.VERTEX_SHADER,S),R=p0(i,i.FRAGMENT_SHADER,w);function O(J){if(r.debug.checkShaderErrors){let Q=i.getProgramInfoLog(_)||"",$=i.getShaderInfoLog(A)||"",ie=i.getShaderInfoLog(R)||"",ae=Q.trim(),he=$.trim(),ne=ie.trim(),de=!0,ye=!0;if(i.getProgramParameter(_,i.LINK_STATUS)===!1)if(de=!1,typeof r.debug.onShaderError=="function")r.debug.onShaderError(i,_,A,R);else{let ke=m0(i,A,"vertex"),Ee=m0(i,R,"fragment");_t("THREE.WebGLProgram: Shader Error "+i.getError()+" - VALIDATE_STATUS "+i.getProgramParameter(_,i.VALIDATE_STATUS)+`

Material Name: `+J.name+`
Material Type: `+J.type+`

Program Info Log: `+ae+`
`+ke+`
`+Ee)}else ae!==""?pt("WebGLProgram: Program Info Log:",ae):he!==""&&ne!==""||(ye=!1);ye&&(J.diagnostics={runnable:de,programLog:ae,vertexShader:{log:he,prefix:u},fragmentShader:{log:ne,prefix:m}})}i.deleteShader(A),i.deleteShader(R),H=new Ha(i,_),U=function(Q,$){let ie={},ae=Q.getProgramParameter($,Q.ACTIVE_ATTRIBUTES);for(let he=0;he<ae;he++){let ne=Q.getActiveAttrib($,he),de=ne.name,ye=1;ne.type===Q.FLOAT_MAT2&&(ye=2),ne.type===Q.FLOAT_MAT3&&(ye=3),ne.type===Q.FLOAT_MAT4&&(ye=4),ie[de]={type:ne.type,location:Q.getAttribLocation($,de),locationSize:ye}}return ie}(i,_)}let H,U;i.attachShader(_,A),i.attachShader(_,R),t.index0AttributeName!==void 0?i.bindAttribLocation(_,0,t.index0AttributeName):t.morphTargets===!0&&i.bindAttribLocation(_,0,"position"),i.linkProgram(_),this.getUniforms=function(){return H===void 0&&O(this),H},this.getAttributes=function(){return U===void 0&&O(this),U};let j=t.rendererExtensionParallelShaderCompile===!1;return this.isReady=function(){return j===!1&&(j=i.getProgramParameter(_,37297)),j},this.destroy=function(){n.releaseStatesOfProgram(this),i.deleteProgram(_),this.program=void 0},this.type=t.shaderType,this.name=t.shaderName,this.id=tv++,this.cacheKey=e,this.usedTimes=1,this.program=_,this.vertexShader=A,this.fragmentShader=R,this}var gv=0,Cp=class{constructor(){this.shaderCache=new Map,this.materialCache=new Map}update(e){let t=e.vertexShader,n=e.fragmentShader,i=this._getShaderStage(t),s=this._getShaderStage(n),a=this._getShaderCacheForMaterial(e);return a.has(i)===!1&&(a.add(i),i.usedTimes++),a.has(s)===!1&&(a.add(s),s.usedTimes++),this}remove(e){let t=this.materialCache.get(e);for(let n of t)n.usedTimes--,n.usedTimes===0&&this.shaderCache.delete(n.code);return this.materialCache.delete(e),this}getVertexShaderID(e){return this._getShaderStage(e.vertexShader).id}getFragmentShaderID(e){return this._getShaderStage(e.fragmentShader).id}dispose(){this.shaderCache.clear(),this.materialCache.clear()}_getShaderCacheForMaterial(e){let t=this.materialCache,n=t.get(e);return n===void 0&&(n=new Set,t.set(e,n)),n}_getShaderStage(e){let t=this.shaderCache,n=t.get(e);return n===void 0&&(n=new Rp(e),t.set(e,n)),n}},Rp=class{constructor(e){this.id=gv++,this.code=e,this.usedTimes=0}};function vv(r,e,t,n,i,s){let a=new wa,o=new Cp,h=new Set,l=[],d=new Map,f=n.logarithmicDepthBuffer,v=n.precision,g={MeshDepthMaterial:"depth",MeshDistanceMaterial:"distance",MeshNormalMaterial:"normal",MeshBasicMaterial:"basic",MeshLambertMaterial:"lambert",MeshPhongMaterial:"phong",MeshToonMaterial:"toon",MeshStandardMaterial:"physical",MeshPhysicalMaterial:"physical",MeshMatcapMaterial:"matcap",LineBasicMaterial:"basic",LineDashedMaterial:"dashed",PointsMaterial:"points",ShadowMaterial:"shadow",SpriteMaterial:"sprite"};function M(_){return h.add(_),_===0?"uv":`uv${_}`}return{getParameters:function(_,u,m,x,S){let w=x.fog,A=S.geometry,R=_.isMeshStandardMaterial||_.isMeshLambertMaterial||_.isMeshPhongMaterial?x.environment:null,O=_.isMeshStandardMaterial||_.isMeshLambertMaterial&&!_.envMap||_.isMeshPhongMaterial&&!_.envMap,H=e.get(_.envMap||R,O),U=H&&H.mapping===ll?H.image.height:null,j=g[_.type];_.precision!==null&&(v=n.getMaxPrecision(_.precision),v!==_.precision&&pt("WebGLProgram.getParameters:",_.precision,"not supported, using",v,"instead."));let J=A.morphAttributes.position||A.morphAttributes.normal||A.morphAttributes.color,Q=J!==void 0?J.length:0,$,ie,ae,he,ne=0;if(A.morphAttributes.position!==void 0&&(ne=1),A.morphAttributes.normal!==void 0&&(ne=2),A.morphAttributes.color!==void 0&&(ne=3),j){let ve=cr[j];$=ve.vertexShader,ie=ve.fragmentShader}else $=_.vertexShader,ie=_.fragmentShader,o.update(_),ae=o.getVertexShaderID(_),he=o.getFragmentShaderID(_);let de=r.getRenderTarget(),ye=r.state.buffers.depth.getReversed(),ke=S.isInstancedMesh===!0,Ee=S.isBatchedMesh===!0,Me=!!_.map,_e=!!_.matcap,Fe=!!H,Pe=!!_.aoMap,He=!!_.lightMap,$e=!!_.bumpMap,D=!!_.normalMap,L=!!_.displacementMap,re=!!_.emissiveMap,q=!!_.metalnessMap,C=!!_.roughnessMap,z=_.anisotropy>0,ee=_.clearcoat>0,te=_.dispersion>0,be=_.iridescence>0,xe=_.sheen>0,pe=_.transmission>0,Ie=z&&!!_.anisotropyMap,we=ee&&!!_.clearcoatMap,Ae=ee&&!!_.clearcoatNormalMap,Ce=ee&&!!_.clearcoatRoughnessMap,De=be&&!!_.iridescenceMap,Qe=be&&!!_.iridescenceThicknessMap,ft=xe&&!!_.sheenColorMap,Ot=xe&&!!_.sheenRoughnessMap,St=!!_.specularMap,Ye=!!_.specularColorMap,I=!!_.specularIntensityMap,fe=pe&&!!_.transmissionMap,X=pe&&!!_.thicknessMap,W=!!_.gradientMap,Y=!!_.alphaMap,Z=_.alphaTest>0,le=!!_.alphaHash,K=!!_.extensions,Ue=Xi;_.toneMapped&&(de!==null&&de.isXRRenderTarget!==!0||(Ue=r.toneMapping));let Ne={shaderID:j,shaderType:_.type,shaderName:_.name,vertexShader:$,fragmentShader:ie,defines:_.defines,customVertexShaderID:ae,customFragmentShaderID:he,isRawShaderMaterial:_.isRawShaderMaterial===!0,glslVersion:_.glslVersion,precision:v,batching:Ee,batchingColor:Ee&&S._colorsTexture!==null,instancing:ke,instancingColor:ke&&S.instanceColor!==null,instancingMorph:ke&&S.morphTexture!==null,outputColorSpace:de===null?r.outputColorSpace:de.isXRRenderTarget===!0?de.texture.colorSpace:bs,alphaToCoverage:!!_.alphaToCoverage,map:Me,matcap:_e,envMap:Fe,envMapMode:Fe&&H.mapping,envMapCubeUVHeight:U,aoMap:Pe,lightMap:He,bumpMap:$e,normalMap:D,displacementMap:L,emissiveMap:re,normalMapObjectSpace:D&&_.normalMapType===zm,normalMapTangentSpace:D&&_.normalMapType===Bm,metalnessMap:q,roughnessMap:C,anisotropy:z,anisotropyMap:Ie,clearcoat:ee,clearcoatMap:we,clearcoatNormalMap:Ae,clearcoatRoughnessMap:Ce,dispersion:te,iridescence:be,iridescenceMap:De,iridescenceThicknessMap:Qe,sheen:xe,sheenColorMap:ft,sheenRoughnessMap:Ot,specularMap:St,specularColorMap:Ye,specularIntensityMap:I,transmission:pe,transmissionMap:fe,thicknessMap:X,gradientMap:W,opaque:_.transparent===!1&&_.blending===al&&_.alphaToCoverage===!1,alphaMap:Y,alphaTest:Z,alphaHash:le,combine:_.combine,mapUv:Me&&M(_.map.channel),aoMapUv:Pe&&M(_.aoMap.channel),lightMapUv:He&&M(_.lightMap.channel),bumpMapUv:$e&&M(_.bumpMap.channel),normalMapUv:D&&M(_.normalMap.channel),displacementMapUv:L&&M(_.displacementMap.channel),emissiveMapUv:re&&M(_.emissiveMap.channel),metalnessMapUv:q&&M(_.metalnessMap.channel),roughnessMapUv:C&&M(_.roughnessMap.channel),anisotropyMapUv:Ie&&M(_.anisotropyMap.channel),clearcoatMapUv:we&&M(_.clearcoatMap.channel),clearcoatNormalMapUv:Ae&&M(_.clearcoatNormalMap.channel),clearcoatRoughnessMapUv:Ce&&M(_.clearcoatRoughnessMap.channel),iridescenceMapUv:De&&M(_.iridescenceMap.channel),iridescenceThicknessMapUv:Qe&&M(_.iridescenceThicknessMap.channel),sheenColorMapUv:ft&&M(_.sheenColorMap.channel),sheenRoughnessMapUv:Ot&&M(_.sheenRoughnessMap.channel),specularMapUv:St&&M(_.specularMap.channel),specularColorMapUv:Ye&&M(_.specularColorMap.channel),specularIntensityMapUv:I&&M(_.specularIntensityMap.channel),transmissionMapUv:fe&&M(_.transmissionMap.channel),thicknessMapUv:X&&M(_.thicknessMap.channel),alphaMapUv:Y&&M(_.alphaMap.channel),vertexTangents:!!A.attributes.tangent&&(D||z),vertexColors:_.vertexColors,vertexAlphas:_.vertexColors===!0&&!!A.attributes.color&&A.attributes.color.itemSize===4,pointsUvs:S.isPoints===!0&&!!A.attributes.uv&&(Me||Y),fog:!!w,useFog:_.fog===!0,fogExp2:!!w&&w.isFogExp2,flatShading:_.wireframe===!1&&(_.flatShading===!0||A.attributes.normal===void 0&&D===!1&&(_.isMeshLambertMaterial||_.isMeshPhongMaterial||_.isMeshStandardMaterial||_.isMeshPhysicalMaterial)),sizeAttenuation:_.sizeAttenuation===!0,logarithmicDepthBuffer:f,reversedDepthBuffer:ye,skinning:S.isSkinnedMesh===!0,morphTargets:A.morphAttributes.position!==void 0,morphNormals:A.morphAttributes.normal!==void 0,morphColors:A.morphAttributes.color!==void 0,morphTargetsCount:Q,morphTextureStride:ne,numDirLights:u.directional.length,numPointLights:u.point.length,numSpotLights:u.spot.length,numSpotLightMaps:u.spotLightMap.length,numRectAreaLights:u.rectArea.length,numHemiLights:u.hemi.length,numDirLightShadows:u.directionalShadowMap.length,numPointLightShadows:u.pointShadowMap.length,numSpotLightShadows:u.spotShadowMap.length,numSpotLightShadowsWithMaps:u.numSpotLightShadowsWithMaps,numLightProbes:u.numLightProbes,numClippingPlanes:s.numPlanes,numClipIntersection:s.numIntersection,dithering:_.dithering,shadowMapEnabled:r.shadowMap.enabled&&m.length>0,shadowMapType:r.shadowMap.type,toneMapping:Ue,decodeVideoTexture:Me&&_.map.isVideoTexture===!0&&Gt.getTransfer(_.map.colorSpace)===en,decodeVideoTextureEmissive:re&&_.emissiveMap.isVideoTexture===!0&&Gt.getTransfer(_.emissiveMap.colorSpace)===en,premultipliedAlpha:_.premultipliedAlpha,doubleSided:_.side===Ei,flipSided:_.side===ui,useDepthPacking:_.depthPacking>=0,depthPacking:_.depthPacking||0,index0AttributeName:_.index0AttributeName,extensionClipCullDistance:K&&_.extensions.clipCullDistance===!0&&t.has("WEBGL_clip_cull_distance"),extensionMultiDraw:(K&&_.extensions.multiDraw===!0||Ee)&&t.has("WEBGL_multi_draw"),rendererExtensionParallelShaderCompile:t.has("KHR_parallel_shader_compile"),customProgramCacheKey:_.customProgramCacheKey()};return Ne.vertexUv1s=h.has(1),Ne.vertexUv2s=h.has(2),Ne.vertexUv3s=h.has(3),h.clear(),Ne},getProgramCacheKey:function(_){let u=[];if(_.shaderID?u.push(_.shaderID):(u.push(_.customVertexShaderID),u.push(_.customFragmentShaderID)),_.defines!==void 0)for(let m in _.defines)u.push(m),u.push(_.defines[m]);return _.isRawShaderMaterial===!1&&(function(m,x){m.push(x.precision),m.push(x.outputColorSpace),m.push(x.envMapMode),m.push(x.envMapCubeUVHeight),m.push(x.mapUv),m.push(x.alphaMapUv),m.push(x.lightMapUv),m.push(x.aoMapUv),m.push(x.bumpMapUv),m.push(x.normalMapUv),m.push(x.displacementMapUv),m.push(x.emissiveMapUv),m.push(x.metalnessMapUv),m.push(x.roughnessMapUv),m.push(x.anisotropyMapUv),m.push(x.clearcoatMapUv),m.push(x.clearcoatNormalMapUv),m.push(x.clearcoatRoughnessMapUv),m.push(x.iridescenceMapUv),m.push(x.iridescenceThicknessMapUv),m.push(x.sheenColorMapUv),m.push(x.sheenRoughnessMapUv),m.push(x.specularMapUv),m.push(x.specularColorMapUv),m.push(x.specularIntensityMapUv),m.push(x.transmissionMapUv),m.push(x.thicknessMapUv),m.push(x.combine),m.push(x.fogExp2),m.push(x.sizeAttenuation),m.push(x.morphTargetsCount),m.push(x.morphAttributeCount),m.push(x.numDirLights),m.push(x.numPointLights),m.push(x.numSpotLights),m.push(x.numSpotLightMaps),m.push(x.numHemiLights),m.push(x.numRectAreaLights),m.push(x.numDirLightShadows),m.push(x.numPointLightShadows),m.push(x.numSpotLightShadows),m.push(x.numSpotLightShadowsWithMaps),m.push(x.numLightProbes),m.push(x.shadowMapType),m.push(x.toneMapping),m.push(x.numClippingPlanes),m.push(x.numClipIntersection),m.push(x.depthPacking)}(u,_),function(m,x){a.disableAll(),x.instancing&&a.enable(0),x.instancingColor&&a.enable(1),x.instancingMorph&&a.enable(2),x.matcap&&a.enable(3),x.envMap&&a.enable(4),x.normalMapObjectSpace&&a.enable(5),x.normalMapTangentSpace&&a.enable(6),x.clearcoat&&a.enable(7),x.iridescence&&a.enable(8),x.alphaTest&&a.enable(9),x.vertexColors&&a.enable(10),x.vertexAlphas&&a.enable(11),x.vertexUv1s&&a.enable(12),x.vertexUv2s&&a.enable(13),x.vertexUv3s&&a.enable(14),x.vertexTangents&&a.enable(15),x.anisotropy&&a.enable(16),x.alphaHash&&a.enable(17),x.batching&&a.enable(18),x.dispersion&&a.enable(19),x.batchingColor&&a.enable(20),x.gradientMap&&a.enable(21),m.push(a.mask),a.disableAll(),x.fog&&a.enable(0),x.useFog&&a.enable(1),x.flatShading&&a.enable(2),x.logarithmicDepthBuffer&&a.enable(3),x.reversedDepthBuffer&&a.enable(4),x.skinning&&a.enable(5),x.morphTargets&&a.enable(6),x.morphNormals&&a.enable(7),x.morphColors&&a.enable(8),x.premultipliedAlpha&&a.enable(9),x.shadowMapEnabled&&a.enable(10),x.doubleSided&&a.enable(11),x.flipSided&&a.enable(12),x.useDepthPacking&&a.enable(13),x.dithering&&a.enable(14),x.transmission&&a.enable(15),x.sheen&&a.enable(16),x.opaque&&a.enable(17),x.pointsUvs&&a.enable(18),x.decodeVideoTexture&&a.enable(19),x.decodeVideoTextureEmissive&&a.enable(20),x.alphaToCoverage&&a.enable(21),m.push(a.mask)}(u,_),u.push(r.outputColorSpace)),u.push(_.customProgramCacheKey),u.join()},getUniforms:function(_){let u=g[_.type],m;if(u){let x=cr[u];m=e0.clone(x.uniforms)}else m=_.uniforms;return m},acquireProgram:function(_,u){let m=d.get(u);return m!==void 0?++m.usedTimes:(m=new mv(r,u,_,i),l.push(m),d.set(u,m)),m},releaseProgram:function(_){if(--_.usedTimes===0){let u=l.indexOf(_);l[u]=l[l.length-1],l.pop(),d.delete(_.cacheKey),_.destroy()}},releaseShaderCache:function(_){o.remove(_)},programs:l,dispose:function(){o.dispose()}}}function _v(){let r=new WeakMap;return{has:function(e){return r.has(e)},get:function(e){let t=r.get(e);return t===void 0&&(t={},r.set(e,t)),t},remove:function(e){r.delete(e)},update:function(e,t,n){r.get(e)[t]=n},dispose:function(){r=new WeakMap}}}function xv(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.material.id!==e.material.id?r.material.id-e.material.id:r.materialVariant!==e.materialVariant?r.materialVariant-e.materialVariant:r.z!==e.z?r.z-e.z:r.id-e.id}function y0(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.z!==e.z?e.z-r.z:r.id-e.id}function M0(){let r=[],e=0,t=[],n=[],i=[];function s(o){let h=0;return o.isInstancedMesh&&(h+=2),o.isSkinnedMesh&&(h+=1),h}function a(o,h,l,d,f,v){let g=r[e];return g===void 0?(g={id:o.id,object:o,geometry:h,material:l,materialVariant:s(o),groupOrder:d,renderOrder:o.renderOrder,z:f,group:v},r[e]=g):(g.id=o.id,g.object=o,g.geometry=h,g.material=l,g.materialVariant=s(o),g.groupOrder=d,g.renderOrder=o.renderOrder,g.z=f,g.group=v),e++,g}return{opaque:t,transmissive:n,transparent:i,init:function(){e=0,t.length=0,n.length=0,i.length=0},push:function(o,h,l,d,f,v){let g=a(o,h,l,d,f,v);l.transmission>0?n.push(g):l.transparent===!0?i.push(g):t.push(g)},unshift:function(o,h,l,d,f,v){let g=a(o,h,l,d,f,v);l.transmission>0?n.unshift(g):l.transparent===!0?i.unshift(g):t.unshift(g)},finish:function(){for(let o=e,h=r.length;o<h;o++){let l=r[o];if(l.id===null)break;l.id=null,l.object=null,l.geometry=null,l.material=null,l.group=null}},sort:function(o,h){t.length>1&&t.sort(o||xv),n.length>1&&n.sort(h||y0),i.length>1&&i.sort(h||y0)}}}function yv(){let r=new WeakMap;return{get:function(e,t){let n=r.get(e),i;return n===void 0?(i=new M0,r.set(e,[i])):t>=n.length?(i=new M0,n.push(i)):i=n[t],i},dispose:function(){r=new WeakMap}}}function Mv(){let r={};return{get:function(e){if(r[e.id]!==void 0)return r[e.id];let t;switch(e.type){case"DirectionalLight":t={direction:new P,color:new Ze};break;case"SpotLight":t={position:new P,direction:new P,color:new Ze,distance:0,coneCos:0,penumbraCos:0,decay:0};break;case"PointLight":t={position:new P,color:new Ze,distance:0,decay:0};break;case"HemisphereLight":t={direction:new P,skyColor:new Ze,groundColor:new Ze};break;case"RectAreaLight":t={color:new Ze,position:new P,halfWidth:new P,halfHeight:new P}}return r[e.id]=t,t}}}var bv=0;function Sv(r,e){return(e.castShadow?2:0)-(r.castShadow?2:0)+(e.map?1:0)-(r.map?1:0)}function Ev(r){let e=new Mv,t=function(){let o={};return{get:function(h){if(o[h.id]!==void 0)return o[h.id];let l;switch(h.type){case"DirectionalLight":case"SpotLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Oe};break;case"PointLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Oe,shadowCameraNear:1,shadowCameraFar:1e3}}return o[h.id]=l,l}}}(),n={version:0,hash:{directionalLength:-1,pointLength:-1,spotLength:-1,rectAreaLength:-1,hemiLength:-1,numDirectionalShadows:-1,numPointShadows:-1,numSpotShadows:-1,numSpotMaps:-1,numLightProbes:-1},ambient:[0,0,0],probe:[],directional:[],directionalShadow:[],directionalShadowMap:[],directionalShadowMatrix:[],spot:[],spotLightMap:[],spotShadow:[],spotShadowMap:[],spotLightMatrix:[],rectArea:[],rectAreaLTC1:null,rectAreaLTC2:null,point:[],pointShadow:[],pointShadowMap:[],pointShadowMatrix:[],hemi:[],numSpotLightShadowsWithMaps:0,numLightProbes:0};for(let o=0;o<9;o++)n.probe.push(new P);let i=new P,s=new at,a=new at;return{setup:function(o){let h=0,l=0,d=0;for(let O=0;O<9;O++)n.probe[O].set(0,0,0);let f=0,v=0,g=0,M=0,_=0,u=0,m=0,x=0,S=0,w=0,A=0;o.sort(Sv);for(let O=0,H=o.length;O<H;O++){let U=o[O],j=U.color,J=U.intensity,Q=U.distance,$=null;if(U.shadow&&U.shadow.map&&($=U.shadow.map.texture.format===za?U.shadow.map.texture:U.shadow.map.depthTexture||U.shadow.map.texture),U.isAmbientLight)h+=j.r*J,l+=j.g*J,d+=j.b*J;else if(U.isLightProbe){for(let ie=0;ie<9;ie++)n.probe[ie].addScaledVector(U.sh.coefficients[ie],J);A++}else if(U.isDirectionalLight){let ie=e.get(U);if(ie.color.copy(U.color).multiplyScalar(U.intensity),U.castShadow){let ae=U.shadow,he=t.get(U);he.shadowIntensity=ae.intensity,he.shadowBias=ae.bias,he.shadowNormalBias=ae.normalBias,he.shadowRadius=ae.radius,he.shadowMapSize=ae.mapSize,n.directionalShadow[f]=he,n.directionalShadowMap[f]=$,n.directionalShadowMatrix[f]=U.shadow.matrix,u++}n.directional[f]=ie,f++}else if(U.isSpotLight){let ie=e.get(U);ie.position.setFromMatrixPosition(U.matrixWorld),ie.color.copy(j).multiplyScalar(J),ie.distance=Q,ie.coneCos=Math.cos(U.angle),ie.penumbraCos=Math.cos(U.angle*(1-U.penumbra)),ie.decay=U.decay,n.spot[g]=ie;let ae=U.shadow;if(U.map&&(n.spotLightMap[S]=U.map,S++,ae.updateMatrices(U),U.castShadow&&w++),n.spotLightMatrix[g]=ae.matrix,U.castShadow){let he=t.get(U);he.shadowIntensity=ae.intensity,he.shadowBias=ae.bias,he.shadowNormalBias=ae.normalBias,he.shadowRadius=ae.radius,he.shadowMapSize=ae.mapSize,n.spotShadow[g]=he,n.spotShadowMap[g]=$,x++}g++}else if(U.isRectAreaLight){let ie=e.get(U);ie.color.copy(j).multiplyScalar(J),ie.halfWidth.set(.5*U.width,0,0),ie.halfHeight.set(0,.5*U.height,0),n.rectArea[M]=ie,M++}else if(U.isPointLight){let ie=e.get(U);if(ie.color.copy(U.color).multiplyScalar(U.intensity),ie.distance=U.distance,ie.decay=U.decay,U.castShadow){let ae=U.shadow,he=t.get(U);he.shadowIntensity=ae.intensity,he.shadowBias=ae.bias,he.shadowNormalBias=ae.normalBias,he.shadowRadius=ae.radius,he.shadowMapSize=ae.mapSize,he.shadowCameraNear=ae.camera.near,he.shadowCameraFar=ae.camera.far,n.pointShadow[v]=he,n.pointShadowMap[v]=$,n.pointShadowMatrix[v]=U.shadow.matrix,m++}n.point[v]=ie,v++}else if(U.isHemisphereLight){let ie=e.get(U);ie.skyColor.copy(U.color).multiplyScalar(J),ie.groundColor.copy(U.groundColor).multiplyScalar(J),n.hemi[_]=ie,_++}}M>0&&(r.has("OES_texture_float_linear")===!0?(n.rectAreaLTC1=je.LTC_FLOAT_1,n.rectAreaLTC2=je.LTC_FLOAT_2):(n.rectAreaLTC1=je.LTC_HALF_1,n.rectAreaLTC2=je.LTC_HALF_2)),n.ambient[0]=h,n.ambient[1]=l,n.ambient[2]=d;let R=n.hash;R.directionalLength===f&&R.pointLength===v&&R.spotLength===g&&R.rectAreaLength===M&&R.hemiLength===_&&R.numDirectionalShadows===u&&R.numPointShadows===m&&R.numSpotShadows===x&&R.numSpotMaps===S&&R.numLightProbes===A||(n.directional.length=f,n.spot.length=g,n.rectArea.length=M,n.point.length=v,n.hemi.length=_,n.directionalShadow.length=u,n.directionalShadowMap.length=u,n.pointShadow.length=m,n.pointShadowMap.length=m,n.spotShadow.length=x,n.spotShadowMap.length=x,n.directionalShadowMatrix.length=u,n.pointShadowMatrix.length=m,n.spotLightMatrix.length=x+S-w,n.spotLightMap.length=S,n.numSpotLightShadowsWithMaps=w,n.numLightProbes=A,R.directionalLength=f,R.pointLength=v,R.spotLength=g,R.rectAreaLength=M,R.hemiLength=_,R.numDirectionalShadows=u,R.numPointShadows=m,R.numSpotShadows=x,R.numSpotMaps=S,R.numLightProbes=A,n.version=bv++)},setupView:function(o,h){let l=0,d=0,f=0,v=0,g=0,M=h.matrixWorldInverse;for(let _=0,u=o.length;_<u;_++){let m=o[_];if(m.isDirectionalLight){let x=n.directional[l];x.direction.setFromMatrixPosition(m.matrixWorld),i.setFromMatrixPosition(m.target.matrixWorld),x.direction.sub(i),x.direction.transformDirection(M),l++}else if(m.isSpotLight){let x=n.spot[f];x.position.setFromMatrixPosition(m.matrixWorld),x.position.applyMatrix4(M),x.direction.setFromMatrixPosition(m.matrixWorld),i.setFromMatrixPosition(m.target.matrixWorld),x.direction.sub(i),x.direction.transformDirection(M),f++}else if(m.isRectAreaLight){let x=n.rectArea[v];x.position.setFromMatrixPosition(m.matrixWorld),x.position.applyMatrix4(M),a.identity(),s.copy(m.matrixWorld),s.premultiply(M),a.extractRotation(s),x.halfWidth.set(.5*m.width,0,0),x.halfHeight.set(0,.5*m.height,0),x.halfWidth.applyMatrix4(a),x.halfHeight.applyMatrix4(a),v++}else if(m.isPointLight){let x=n.point[d];x.position.setFromMatrixPosition(m.matrixWorld),x.position.applyMatrix4(M),d++}else if(m.isHemisphereLight){let x=n.hemi[g];x.direction.setFromMatrixPosition(m.matrixWorld),x.direction.transformDirection(M),g++}}},state:n}}function b0(r){let e=new Ev(r),t=[],n=[],i={lightsArray:t,shadowsArray:n,camera:null,lights:e,transmissionRenderTarget:{}};return{init:function(s){i.camera=s,t.length=0,n.length=0},state:i,setupLights:function(){e.setup(t)},setupLightsView:function(s){e.setupView(t,s)},pushLight:function(s){t.push(s)},pushShadow:function(s){n.push(s)}}}function Tv(r){let e=new WeakMap;return{get:function(t,n=0){let i=e.get(t),s;return i===void 0?(s=new b0(r),e.set(t,[s])):n>=i.length?(s=new b0(r),i.push(s)):s=i[n],s},dispose:function(){e=new WeakMap}}}var wv=[new P(1,0,0),new P(-1,0,0),new P(0,1,0),new P(0,-1,0),new P(0,0,1),new P(0,0,-1)],Av=[new P(0,-1,0),new P(0,-1,0),new P(0,0,1),new P(0,0,-1),new P(0,-1,0),new P(0,-1,0)],S0=new at,pl=new P,bp=new P;function Cv(r,e,t){let n=new $r,i=new Oe,s=new Oe,a=new sn,o=new nh,h=new ih,l={},d=t.maxTextureSize,f={[Ua]:ui,[ui]:Ua,[Ei]:Ei},v=new ai({defines:{VSM_SAMPLES:8},uniforms:{shadow_pass:{value:null},resolution:{value:new Oe},radius:{value:4}},vertexShader:`void main() {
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
}`}),g=v.clone();g.defines.HORIZONTAL_PASS=1;let M=new Lt;M.setAttribute("position",new an(new Float32Array([-1,-1,.5,3,-1,.5,-1,3,.5]),3));let _=new Wt(M,v),u=this;this.enabled=!1,this.autoUpdate=!0,this.needsUpdate=!1,this.type=Ps;let m=this.type;function x(R,O){let H=e.update(_);v.defines.VSM_SAMPLES!==R.blurSamples&&(v.defines.VSM_SAMPLES=R.blurSamples,g.defines.VSM_SAMPLES=R.blurSamples,v.needsUpdate=!0,g.needsUpdate=!0),R.mapPass===null&&(R.mapPass=new Vn(i.x,i.y,{format:za,type:Oi})),v.uniforms.shadow_pass.value=R.map.depthTexture,v.uniforms.resolution.value=R.mapSize,v.uniforms.radius.value=R.radius,r.setRenderTarget(R.mapPass),r.clear(),r.renderBufferDirect(O,null,H,v,_,null),g.uniforms.shadow_pass.value=R.mapPass.texture,g.uniforms.resolution.value=R.mapSize,g.uniforms.radius.value=R.radius,r.setRenderTarget(R.map),r.clear(),r.renderBufferDirect(O,null,H,g,_,null)}function S(R,O,H,U){let j=null,J=H.isPointLight===!0?R.customDistanceMaterial:R.customDepthMaterial;if(J!==void 0)j=J;else if(j=H.isPointLight===!0?h:o,r.localClippingEnabled&&O.clipShadows===!0&&Array.isArray(O.clippingPlanes)&&O.clippingPlanes.length!==0||O.displacementMap&&O.displacementScale!==0||O.alphaMap&&O.alphaTest>0||O.map&&O.alphaTest>0||O.alphaToCoverage===!0){let Q=j.uuid,$=O.uuid,ie=l[Q];ie===void 0&&(ie={},l[Q]=ie);let ae=ie[$];ae===void 0&&(ae=j.clone(),ie[$]=ae,O.addEventListener("dispose",A)),j=ae}return j.visible=O.visible,j.wireframe=O.wireframe,j.side=U===Da?O.shadowSide!==null?O.shadowSide:O.side:O.shadowSide!==null?O.shadowSide:f[O.side],j.alphaMap=O.alphaMap,j.alphaTest=O.alphaToCoverage===!0?.5:O.alphaTest,j.map=O.map,j.clipShadows=O.clipShadows,j.clippingPlanes=O.clippingPlanes,j.clipIntersection=O.clipIntersection,j.displacementMap=O.displacementMap,j.displacementScale=O.displacementScale,j.displacementBias=O.displacementBias,j.wireframeLinewidth=O.wireframeLinewidth,j.linewidth=O.linewidth,H.isPointLight===!0&&j.isMeshDistanceMaterial===!0&&(r.properties.get(j).light=H),j}function w(R,O,H,U,j){if(R.visible===!1)return;if(R.layers.test(O.layers)&&(R.isMesh||R.isLine||R.isPoints)&&(R.castShadow||R.receiveShadow&&j===Da)&&(!R.frustumCulled||n.intersectsObject(R))){R.modelViewMatrix.multiplyMatrices(H.matrixWorldInverse,R.matrixWorld);let Q=e.update(R),$=R.material;if(Array.isArray($)){let ie=Q.groups;for(let ae=0,he=ie.length;ae<he;ae++){let ne=ie[ae],de=$[ne.materialIndex];if(de&&de.visible){let ye=S(R,de,U,j);R.onBeforeShadow(r,R,O,H,Q,ye,ne),r.renderBufferDirect(H,null,Q,ye,R,ne),R.onAfterShadow(r,R,O,H,Q,ye,ne)}}}else if($.visible){let ie=S(R,$,U,j);R.onBeforeShadow(r,R,O,H,Q,ie,null),r.renderBufferDirect(H,null,Q,ie,R,null),R.onAfterShadow(r,R,O,H,Q,ie,null)}}let J=R.children;for(let Q=0,$=J.length;Q<$;Q++)w(J[Q],O,H,U,j)}function A(R){R.target.removeEventListener("dispose",A);for(let O in l){let H=l[O],U=R.target.uuid;U in H&&(H[U].dispose(),delete H[U])}}this.render=function(R,O,H){if(u.enabled===!1||u.autoUpdate===!1&&u.needsUpdate===!1||R.length===0)return;this.type===um&&(pt("WebGLShadowMap: PCFSoftShadowMap has been deprecated. Using PCFShadowMap instead."),this.type=Ps);let U=r.getRenderTarget(),j=r.getActiveCubeFace(),J=r.getActiveMipmapLevel(),Q=r.state;Q.setBlending(or),Q.buffers.depth.getReversed()===!0?Q.buffers.color.setClear(0,0,0,0):Q.buffers.color.setClear(1,1,1,1),Q.buffers.depth.setTest(!0),Q.setScissorTest(!1);let $=m!==this.type;$&&O.traverse(function(ie){ie.material&&(Array.isArray(ie.material)?ie.material.forEach(ae=>ae.needsUpdate=!0):ie.material.needsUpdate=!0)});for(let ie=0,ae=R.length;ie<ae;ie++){let he=R[ie],ne=he.shadow;if(ne===void 0){pt("WebGLShadowMap:",he,"has no shadow.");continue}if(ne.autoUpdate===!1&&ne.needsUpdate===!1)continue;i.copy(ne.mapSize);let de=ne.getFrameExtents();i.multiply(de),s.copy(ne.mapSize),(i.x>d||i.y>d)&&(i.x>d&&(s.x=Math.floor(d/de.x),i.x=s.x*de.x,ne.mapSize.x=s.x),i.y>d&&(s.y=Math.floor(d/de.y),i.y=s.y*de.y,ne.mapSize.y=s.y));let ye=r.state.buffers.depth.getReversed();if(ne.camera._reversedDepth=ye,ne.map===null||$===!0){if(ne.map!==null&&(ne.map.depthTexture!==null&&(ne.map.depthTexture.dispose(),ne.map.depthTexture=null),ne.map.dispose()),this.type===Da){if(he.isPointLight){pt("WebGLShadowMap: VSM shadow maps are not supported for PointLights. Use PCF or BasicShadowMap instead.");continue}ne.map=new Vn(i.x,i.y,{format:za,type:Oi,minFilter:Jn,magFilter:Jn,generateMipmaps:!1}),ne.map.texture.name=he.name+".shadowMap",ne.map.depthTexture=new ar(i.x,i.y,Fi),ne.map.depthTexture.name=he.name+".shadowMapDepth",ne.map.depthTexture.format=ls,ne.map.depthTexture.compareFunction=null,ne.map.depthTexture.minFilter=hi,ne.map.depthTexture.magFilter=hi}else he.isPointLight?(ne.map=new Oh(i.x),ne.map.depthTexture=new Lc(i.x,qi)):(ne.map=new Vn(i.x,i.y),ne.map.depthTexture=new ar(i.x,i.y,qi)),ne.map.depthTexture.name=he.name+".shadowMap",ne.map.depthTexture.format=ls,this.type===Ps?(ne.map.depthTexture.compareFunction=ye?Ih:Ph,ne.map.depthTexture.minFilter=Jn,ne.map.depthTexture.magFilter=Jn):(ne.map.depthTexture.compareFunction=null,ne.map.depthTexture.minFilter=hi,ne.map.depthTexture.magFilter=hi);ne.camera.updateProjectionMatrix()}let ke=ne.map.isWebGLCubeRenderTarget?6:1;for(let Ee=0;Ee<ke;Ee++){if(ne.map.isWebGLCubeRenderTarget)r.setRenderTarget(ne.map,Ee),r.clear();else{Ee===0&&(r.setRenderTarget(ne.map),r.clear());let Me=ne.getViewport(Ee);a.set(s.x*Me.x,s.y*Me.y,s.x*Me.z,s.y*Me.w),Q.viewport(a)}if(he.isPointLight){let Me=ne.camera,_e=ne.matrix,Fe=he.distance||Me.far;Fe!==Me.far&&(Me.far=Fe,Me.updateProjectionMatrix()),pl.setFromMatrixPosition(he.matrixWorld),Me.position.copy(pl),bp.copy(Me.position),bp.add(wv[Ee]),Me.up.copy(Av[Ee]),Me.lookAt(bp),Me.updateMatrixWorld(),_e.makeTranslation(-pl.x,-pl.y,-pl.z),S0.multiplyMatrices(Me.projectionMatrix,Me.matrixWorldInverse),ne._frustum.setFromProjectionMatrix(S0,Me.coordinateSystem,Me.reversedDepth)}else ne.updateMatrices(he);n=ne.getFrustum(),w(O,H,ne.camera,he,this.type)}ne.isPointLightShadow!==!0&&this.type===Da&&x(ne,H),ne.needsUpdate=!1}m=this.type,u.needsUpdate=!1,r.setRenderTarget(U,j,J)}}function Rv(r,e){let t=new function(){let C=!1,z=new sn,ee=null,te=new sn(0,0,0,0);return{setMask:function(be){ee===be||C||(r.colorMask(be,be,be,be),ee=be)},setLocked:function(be){C=be},setClear:function(be,xe,pe,Ie,we){we===!0&&(be*=Ie,xe*=Ie,pe*=Ie),z.set(be,xe,pe,Ie),te.equals(z)===!1&&(r.clearColor(be,xe,pe,Ie),te.copy(z))},reset:function(){C=!1,ee=null,te.set(-1,0,0,0)}}},n=new function(){let C=!1,z=!1,ee=null,te=null,be=null;return{setReversed:function(xe){if(z!==xe){let pe=e.get("EXT_clip_control");xe?pe.clipControlEXT(pe.LOWER_LEFT_EXT,pe.ZERO_TO_ONE_EXT):pe.clipControlEXT(pe.LOWER_LEFT_EXT,pe.NEGATIVE_ONE_TO_ONE_EXT),z=xe;let Ie=be;be=null,this.setClear(Ie)}},getReversed:function(){return z},setTest:function(xe){xe?Fe(r.DEPTH_TEST):Pe(r.DEPTH_TEST)},setMask:function(xe){ee===xe||C||(r.depthMask(xe),ee=xe)},setFunc:function(xe){if(z&&(xe=Zm[xe]),te!==xe){switch(xe){case pd:r.depthFunc(r.NEVER);break;case fd:r.depthFunc(r.ALWAYS);break;case md:r.depthFunc(r.LESS);break;case vh:r.depthFunc(r.LEQUAL);break;case gd:r.depthFunc(r.EQUAL);break;case vd:r.depthFunc(r.GEQUAL);break;case _d:r.depthFunc(r.GREATER);break;case xd:r.depthFunc(r.NOTEQUAL);break;default:r.depthFunc(r.LEQUAL)}te=xe}},setLocked:function(xe){C=xe},setClear:function(xe){be!==xe&&(be=xe,z&&(xe=1-xe),r.clearDepth(xe))},reset:function(){C=!1,ee=null,te=null,be=null,z=!1}}},i=new function(){let C=!1,z=null,ee=null,te=null,be=null,xe=null,pe=null,Ie=null,we=null;return{setTest:function(Ae){C||(Ae?Fe(r.STENCIL_TEST):Pe(r.STENCIL_TEST))},setMask:function(Ae){z===Ae||C||(r.stencilMask(Ae),z=Ae)},setFunc:function(Ae,Ce,De){ee===Ae&&te===Ce&&be===De||(r.stencilFunc(Ae,Ce,De),ee=Ae,te=Ce,be=De)},setOp:function(Ae,Ce,De){xe===Ae&&pe===Ce&&Ie===De||(r.stencilOp(Ae,Ce,De),xe=Ae,pe=Ce,Ie=De)},setLocked:function(Ae){C=Ae},setClear:function(Ae){we!==Ae&&(r.clearStencil(Ae),we=Ae)},reset:function(){C=!1,z=null,ee=null,te=null,be=null,xe=null,pe=null,Ie=null,we=null}}},s=new WeakMap,a=new WeakMap,o={},h={},l=new WeakMap,d=[],f=null,v=!1,g=null,M=null,_=null,u=null,m=null,x=null,S=null,w=new Ze(0,0,0),A=0,R=!1,O=null,H=null,U=null,j=null,J=null,Q=r.getParameter(r.MAX_COMBINED_TEXTURE_IMAGE_UNITS),$=!1,ie=0,ae=r.getParameter(r.VERSION);ae.indexOf("WebGL")!==-1?(ie=parseFloat(/^WebGL (\d)/.exec(ae)[1]),$=ie>=1):ae.indexOf("OpenGL ES")!==-1&&(ie=parseFloat(/^OpenGL ES (\d)/.exec(ae)[1]),$=ie>=2);let he=null,ne={},de=r.getParameter(r.SCISSOR_BOX),ye=r.getParameter(r.VIEWPORT),ke=new sn().fromArray(de),Ee=new sn().fromArray(ye);function Me(C,z,ee,te){let be=new Uint8Array(4),xe=r.createTexture();r.bindTexture(C,xe),r.texParameteri(C,r.TEXTURE_MIN_FILTER,r.NEAREST),r.texParameteri(C,r.TEXTURE_MAG_FILTER,r.NEAREST);for(let pe=0;pe<ee;pe++)C===r.TEXTURE_3D||C===r.TEXTURE_2D_ARRAY?r.texImage3D(z,0,r.RGBA,1,1,te,0,r.RGBA,r.UNSIGNED_BYTE,be):r.texImage2D(z+pe,0,r.RGBA,1,1,0,r.RGBA,r.UNSIGNED_BYTE,be);return xe}let _e={};function Fe(C){o[C]!==!0&&(r.enable(C),o[C]=!0)}function Pe(C){o[C]!==!1&&(r.disable(C),o[C]=!1)}_e[r.TEXTURE_2D]=Me(r.TEXTURE_2D,r.TEXTURE_2D,1),_e[r.TEXTURE_CUBE_MAP]=Me(r.TEXTURE_CUBE_MAP,r.TEXTURE_CUBE_MAP_POSITIVE_X,6),_e[r.TEXTURE_2D_ARRAY]=Me(r.TEXTURE_2D_ARRAY,r.TEXTURE_2D_ARRAY,1,1),_e[r.TEXTURE_3D]=Me(r.TEXTURE_3D,r.TEXTURE_3D,1,1),t.setClear(0,0,0,1),n.setClear(1),i.setClear(0),Fe(r.DEPTH_TEST),n.setFunc(vh),L(!1),re(hd),Fe(r.CULL_FACE),D(or);let He={[Na]:r.FUNC_ADD,[pm]:r.FUNC_SUBTRACT,[fm]:r.FUNC_REVERSE_SUBTRACT};He[mm]=r.MIN,He[gm]=r.MAX;let $e={[vm]:r.ZERO,[_m]:r.ONE,[xm]:r.SRC_COLOR,[Mm]:r.SRC_ALPHA,[Am]:r.SRC_ALPHA_SATURATE,[Tm]:r.DST_COLOR,[Sm]:r.DST_ALPHA,[ym]:r.ONE_MINUS_SRC_COLOR,[bm]:r.ONE_MINUS_SRC_ALPHA,[wm]:r.ONE_MINUS_DST_COLOR,[Em]:r.ONE_MINUS_DST_ALPHA,[Cm]:r.CONSTANT_COLOR,[Rm]:r.ONE_MINUS_CONSTANT_COLOR,[Pm]:r.CONSTANT_ALPHA,[Im]:r.ONE_MINUS_CONSTANT_ALPHA};function D(C,z,ee,te,be,xe,pe,Ie,we,Ae){if(C!==or){if(v===!1&&(Fe(r.BLEND),v=!0),C===dm)be=be||z,xe=xe||ee,pe=pe||te,z===M&&be===m||(r.blendEquationSeparate(He[z],He[be]),M=z,m=be),ee===_&&te===u&&xe===x&&pe===S||(r.blendFuncSeparate($e[ee],$e[te],$e[xe],$e[pe]),_=ee,u=te,x=xe,S=pe),Ie.equals(w)!==!1&&we===A||(r.blendColor(Ie.r,Ie.g,Ie.b,we),w.copy(Ie),A=we),g=C,R=!1;else if(C!==g||Ae!==R){if(M===Na&&m===Na||(r.blendEquation(r.FUNC_ADD),M=Na,m=Na),Ae)switch(C){case al:r.blendFuncSeparate(r.ONE,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case Is:r.blendFunc(r.ONE,r.ONE);break;case ud:r.blendFuncSeparate(r.ZERO,r.ONE_MINUS_SRC_COLOR,r.ZERO,r.ONE);break;case dd:r.blendFuncSeparate(r.DST_COLOR,r.ONE_MINUS_SRC_ALPHA,r.ZERO,r.ONE);break;default:_t("WebGLState: Invalid blending: ",C)}else switch(C){case al:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case Is:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE,r.ONE,r.ONE);break;case ud:_t("WebGLState: SubtractiveBlending requires material.premultipliedAlpha = true");break;case dd:_t("WebGLState: MultiplyBlending requires material.premultipliedAlpha = true");break;default:_t("WebGLState: Invalid blending: ",C)}_=null,u=null,x=null,S=null,w.set(0,0,0),A=0,g=C,R=Ae}}else v===!0&&(Pe(r.BLEND),v=!1)}function L(C){O!==C&&(C?r.frontFace(r.CW):r.frontFace(r.CCW),O=C)}function re(C){C!==cm?(Fe(r.CULL_FACE),C!==H&&(C===hd?r.cullFace(r.BACK):C===hm?r.cullFace(r.FRONT):r.cullFace(r.FRONT_AND_BACK))):Pe(r.CULL_FACE),H=C}function q(C,z,ee){C?(Fe(r.POLYGON_OFFSET_FILL),j===z&&J===ee||(j=z,J=ee,n.getReversed()&&(z=-z),r.polygonOffset(z,ee))):Pe(r.POLYGON_OFFSET_FILL)}return{buffers:{color:t,depth:n,stencil:i},enable:Fe,disable:Pe,bindFramebuffer:function(C,z){return h[C]!==z&&(r.bindFramebuffer(C,z),h[C]=z,C===r.DRAW_FRAMEBUFFER&&(h[r.FRAMEBUFFER]=z),C===r.FRAMEBUFFER&&(h[r.DRAW_FRAMEBUFFER]=z),!0)},drawBuffers:function(C,z){let ee=d,te=!1;if(C){ee=l.get(z),ee===void 0&&(ee=[],l.set(z,ee));let be=C.textures;if(ee.length!==be.length||ee[0]!==r.COLOR_ATTACHMENT0){for(let xe=0,pe=be.length;xe<pe;xe++)ee[xe]=r.COLOR_ATTACHMENT0+xe;ee.length=be.length,te=!0}}else ee[0]!==r.BACK&&(ee[0]=r.BACK,te=!0);te&&r.drawBuffers(ee)},useProgram:function(C){return f!==C&&(r.useProgram(C),f=C,!0)},setBlending:D,setMaterial:function(C,z){C.side===Ei?Pe(r.CULL_FACE):Fe(r.CULL_FACE);let ee=C.side===ui;z&&(ee=!ee),L(ee),C.blending===al&&C.transparent===!1?D(or):D(C.blending,C.blendEquation,C.blendSrc,C.blendDst,C.blendEquationAlpha,C.blendSrcAlpha,C.blendDstAlpha,C.blendColor,C.blendAlpha,C.premultipliedAlpha),n.setFunc(C.depthFunc),n.setTest(C.depthTest),n.setMask(C.depthWrite),t.setMask(C.colorWrite);let te=C.stencilWrite;i.setTest(te),te&&(i.setMask(C.stencilWriteMask),i.setFunc(C.stencilFunc,C.stencilRef,C.stencilFuncMask),i.setOp(C.stencilFail,C.stencilZFail,C.stencilZPass)),q(C.polygonOffset,C.polygonOffsetFactor,C.polygonOffsetUnits),C.alphaToCoverage===!0?Fe(r.SAMPLE_ALPHA_TO_COVERAGE):Pe(r.SAMPLE_ALPHA_TO_COVERAGE)},setFlipSided:L,setCullFace:re,setLineWidth:function(C){C!==U&&($&&r.lineWidth(C),U=C)},setPolygonOffset:q,setScissorTest:function(C){C?Fe(r.SCISSOR_TEST):Pe(r.SCISSOR_TEST)},activeTexture:function(C){C===void 0&&(C=r.TEXTURE0+Q-1),he!==C&&(r.activeTexture(C),he=C)},bindTexture:function(C,z,ee){ee===void 0&&(ee=he===null?r.TEXTURE0+Q-1:he);let te=ne[ee];te===void 0&&(te={type:void 0,texture:void 0},ne[ee]=te),te.type===C&&te.texture===z||(he!==ee&&(r.activeTexture(ee),he=ee),r.bindTexture(C,z||_e[C]),te.type=C,te.texture=z)},unbindTexture:function(){let C=ne[he];C!==void 0&&C.type!==void 0&&(r.bindTexture(C.type,null),C.type=void 0,C.texture=void 0)},compressedTexImage2D:function(){try{r.compressedTexImage2D(...arguments)}catch(C){_t("WebGLState:",C)}},compressedTexImage3D:function(){try{r.compressedTexImage3D(...arguments)}catch(C){_t("WebGLState:",C)}},texImage2D:function(){try{r.texImage2D(...arguments)}catch(C){_t("WebGLState:",C)}},texImage3D:function(){try{r.texImage3D(...arguments)}catch(C){_t("WebGLState:",C)}},updateUBOMapping:function(C,z){let ee=a.get(z);ee===void 0&&(ee=new WeakMap,a.set(z,ee));let te=ee.get(C);te===void 0&&(te=r.getUniformBlockIndex(z,C.name),ee.set(C,te))},uniformBlockBinding:function(C,z){let ee=a.get(z).get(C);s.get(z)!==ee&&(r.uniformBlockBinding(z,ee,C.__bindingPointIndex),s.set(z,ee))},texStorage2D:function(){try{r.texStorage2D(...arguments)}catch(C){_t("WebGLState:",C)}},texStorage3D:function(){try{r.texStorage3D(...arguments)}catch(C){_t("WebGLState:",C)}},texSubImage2D:function(){try{r.texSubImage2D(...arguments)}catch(C){_t("WebGLState:",C)}},texSubImage3D:function(){try{r.texSubImage3D(...arguments)}catch(C){_t("WebGLState:",C)}},compressedTexSubImage2D:function(){try{r.compressedTexSubImage2D(...arguments)}catch(C){_t("WebGLState:",C)}},compressedTexSubImage3D:function(){try{r.compressedTexSubImage3D(...arguments)}catch(C){_t("WebGLState:",C)}},scissor:function(C){ke.equals(C)===!1&&(r.scissor(C.x,C.y,C.z,C.w),ke.copy(C))},viewport:function(C){Ee.equals(C)===!1&&(r.viewport(C.x,C.y,C.z,C.w),Ee.copy(C))},reset:function(){r.disable(r.BLEND),r.disable(r.CULL_FACE),r.disable(r.DEPTH_TEST),r.disable(r.POLYGON_OFFSET_FILL),r.disable(r.SCISSOR_TEST),r.disable(r.STENCIL_TEST),r.disable(r.SAMPLE_ALPHA_TO_COVERAGE),r.blendEquation(r.FUNC_ADD),r.blendFunc(r.ONE,r.ZERO),r.blendFuncSeparate(r.ONE,r.ZERO,r.ONE,r.ZERO),r.blendColor(0,0,0,0),r.colorMask(!0,!0,!0,!0),r.clearColor(0,0,0,0),r.depthMask(!0),r.depthFunc(r.LESS),n.setReversed(!1),r.clearDepth(1),r.stencilMask(4294967295),r.stencilFunc(r.ALWAYS,0,4294967295),r.stencilOp(r.KEEP,r.KEEP,r.KEEP),r.clearStencil(0),r.cullFace(r.BACK),r.frontFace(r.CCW),r.polygonOffset(0,0),r.activeTexture(r.TEXTURE0),r.bindFramebuffer(r.FRAMEBUFFER,null),r.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),r.bindFramebuffer(r.READ_FRAMEBUFFER,null),r.useProgram(null),r.lineWidth(1),r.scissor(0,0,r.canvas.width,r.canvas.height),r.viewport(0,0,r.canvas.width,r.canvas.height),o={},he=null,ne={},h={},l=new WeakMap,d=[],f=null,v=!1,g=null,M=null,_=null,u=null,m=null,x=null,S=null,w=new Ze(0,0,0),A=0,R=!1,O=null,H=null,U=null,j=null,J=null,ke.set(0,0,r.canvas.width,r.canvas.height),Ee.set(0,0,r.canvas.width,r.canvas.height),t.reset(),n.reset(),i.reset()}}}function Pv(r,e,t,n,i,s,a){let o=e.has("WEBGL_multisampled_render_to_texture")?e.get("WEBGL_multisampled_render_to_texture"):null,h=typeof navigator<"u"&&/OculusBrowser/g.test(navigator.userAgent),l=new Oe,d=new WeakMap,f,v=new WeakMap,g=!1;try{g=typeof OffscreenCanvas<"u"&&new OffscreenCanvas(1,1).getContext("2d")!==null}catch{}function M(D,L){return g?new OffscreenCanvas(D,L):ba("canvas")}function _(D,L,re){let q=1,C=$e(D);if((C.width>re||C.height>re)&&(q=re/Math.max(C.width,C.height)),q<1){if(typeof HTMLImageElement<"u"&&D instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&D instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&D instanceof ImageBitmap||typeof VideoFrame<"u"&&D instanceof VideoFrame){let z=Math.floor(q*C.width),ee=Math.floor(q*C.height);f===void 0&&(f=M(z,ee));let te=L?M(z,ee):f;return te.width=z,te.height=ee,te.getContext("2d").drawImage(D,0,0,z,ee),pt("WebGLRenderer: Texture has been resized from ("+C.width+"x"+C.height+") to ("+z+"x"+ee+")."),te}return"data"in D&&pt("WebGLRenderer: Image in DataTexture is too big ("+C.width+"x"+C.height+")."),D}return D}function u(D){return D.generateMipmaps}function m(D){r.generateMipmap(D)}function x(D){return D.isWebGLCubeRenderTarget?r.TEXTURE_CUBE_MAP:D.isWebGL3DRenderTarget?r.TEXTURE_3D:D.isWebGLArrayRenderTarget||D.isCompressedArrayTexture?r.TEXTURE_2D_ARRAY:r.TEXTURE_2D}function S(D,L,re,q,C=!1){if(D!==null){if(r[D]!==void 0)return r[D];pt("WebGLRenderer: Attempt to use non-existing WebGL internal format '"+D+"'")}let z=L;if(L===r.RED&&(re===r.FLOAT&&(z=r.R32F),re===r.HALF_FLOAT&&(z=r.R16F),re===r.UNSIGNED_BYTE&&(z=r.R8)),L===r.RED_INTEGER&&(re===r.UNSIGNED_BYTE&&(z=r.R8UI),re===r.UNSIGNED_SHORT&&(z=r.R16UI),re===r.UNSIGNED_INT&&(z=r.R32UI),re===r.BYTE&&(z=r.R8I),re===r.SHORT&&(z=r.R16I),re===r.INT&&(z=r.R32I)),L===r.RG&&(re===r.FLOAT&&(z=r.RG32F),re===r.HALF_FLOAT&&(z=r.RG16F),re===r.UNSIGNED_BYTE&&(z=r.RG8)),L===r.RG_INTEGER&&(re===r.UNSIGNED_BYTE&&(z=r.RG8UI),re===r.UNSIGNED_SHORT&&(z=r.RG16UI),re===r.UNSIGNED_INT&&(z=r.RG32UI),re===r.BYTE&&(z=r.RG8I),re===r.SHORT&&(z=r.RG16I),re===r.INT&&(z=r.RG32I)),L===r.RGB_INTEGER&&(re===r.UNSIGNED_BYTE&&(z=r.RGB8UI),re===r.UNSIGNED_SHORT&&(z=r.RGB16UI),re===r.UNSIGNED_INT&&(z=r.RGB32UI),re===r.BYTE&&(z=r.RGB8I),re===r.SHORT&&(z=r.RGB16I),re===r.INT&&(z=r.RGB32I)),L===r.RGBA_INTEGER&&(re===r.UNSIGNED_BYTE&&(z=r.RGBA8UI),re===r.UNSIGNED_SHORT&&(z=r.RGBA16UI),re===r.UNSIGNED_INT&&(z=r.RGBA32UI),re===r.BYTE&&(z=r.RGBA8I),re===r.SHORT&&(z=r.RGBA16I),re===r.INT&&(z=r.RGBA32I)),L===r.RGB&&(re===r.UNSIGNED_INT_5_9_9_9_REV&&(z=r.RGB9_E5),re===r.UNSIGNED_INT_10F_11F_11F_REV&&(z=r.R11F_G11F_B10F)),L===r.RGBA){let ee=C?Do:Gt.getTransfer(q);re===r.FLOAT&&(z=r.RGBA32F),re===r.HALF_FLOAT&&(z=r.RGBA16F),re===r.UNSIGNED_BYTE&&(z=ee===en?r.SRGB8_ALPHA8:r.RGBA8),re===r.UNSIGNED_SHORT_4_4_4_4&&(z=r.RGBA4),re===r.UNSIGNED_SHORT_5_5_5_1&&(z=r.RGB5_A1)}return z!==r.R16F&&z!==r.R32F&&z!==r.RG16F&&z!==r.RG32F&&z!==r.RGBA16F&&z!==r.RGBA32F||e.get("EXT_color_buffer_float"),z}function w(D,L){let re;return D?L===null||L===qi||L===Ba?re=r.DEPTH24_STENCIL8:L===Fi?re=r.DEPTH32F_STENCIL8:L===Oa&&(re=r.DEPTH24_STENCIL8,pt("DepthTexture: 16 bit depth attachment is not supported with stencil. Using 24-bit attachment.")):L===null||L===qi||L===Ba?re=r.DEPTH_COMPONENT24:L===Fi?re=r.DEPTH_COMPONENT32F:L===Oa&&(re=r.DEPTH_COMPONENT16),re}function A(D,L){return u(D)===!0||D.isFramebufferTexture&&D.minFilter!==hi&&D.minFilter!==Jn?Math.log2(Math.max(L.width,L.height))+1:D.mipmaps!==void 0&&D.mipmaps.length>0?D.mipmaps.length:D.isCompressedTexture&&Array.isArray(D.image)?L.mipmaps.length:1}function R(D){let L=D.target;L.removeEventListener("dispose",R),function(re){let q=n.get(re);if(q.__webglInit===void 0)return;let C=re.source,z=v.get(C);if(z){let ee=z[q.__cacheKey];ee.usedTimes--,ee.usedTimes===0&&H(re),Object.keys(z).length===0&&v.delete(C)}n.remove(re)}(L),L.isVideoTexture&&d.delete(L)}function O(D){let L=D.target;L.removeEventListener("dispose",O),function(re){let q=n.get(re);if(re.depthTexture&&(re.depthTexture.dispose(),n.remove(re.depthTexture)),re.isWebGLCubeRenderTarget)for(let z=0;z<6;z++){if(Array.isArray(q.__webglFramebuffer[z]))for(let ee=0;ee<q.__webglFramebuffer[z].length;ee++)r.deleteFramebuffer(q.__webglFramebuffer[z][ee]);else r.deleteFramebuffer(q.__webglFramebuffer[z]);q.__webglDepthbuffer&&r.deleteRenderbuffer(q.__webglDepthbuffer[z])}else{if(Array.isArray(q.__webglFramebuffer))for(let z=0;z<q.__webglFramebuffer.length;z++)r.deleteFramebuffer(q.__webglFramebuffer[z]);else r.deleteFramebuffer(q.__webglFramebuffer);if(q.__webglDepthbuffer&&r.deleteRenderbuffer(q.__webglDepthbuffer),q.__webglMultisampledFramebuffer&&r.deleteFramebuffer(q.__webglMultisampledFramebuffer),q.__webglColorRenderbuffer)for(let z=0;z<q.__webglColorRenderbuffer.length;z++)q.__webglColorRenderbuffer[z]&&r.deleteRenderbuffer(q.__webglColorRenderbuffer[z]);q.__webglDepthRenderbuffer&&r.deleteRenderbuffer(q.__webglDepthRenderbuffer)}let C=re.textures;for(let z=0,ee=C.length;z<ee;z++){let te=n.get(C[z]);te.__webglTexture&&(r.deleteTexture(te.__webglTexture),a.memory.textures--),n.remove(C[z])}n.remove(re)}(L)}function H(D){let L=n.get(D);r.deleteTexture(L.__webglTexture);let re=D.source;delete v.get(re)[L.__cacheKey],a.memory.textures--}let U=0;function j(D,L){let re=n.get(D);if(D.isVideoTexture&&function(q){let C=a.render.frame;d.get(q)!==C&&(d.set(q,C),q.update())}(D),D.isRenderTargetTexture===!1&&D.isExternalTexture!==!0&&D.version>0&&re.__version!==D.version){let q=D.image;if(q===null)pt("WebGLRenderer: Texture marked for update but no image data found.");else{if(q.complete!==!1)return void ne(re,D,L);pt("WebGLRenderer: Texture marked for update but image is incomplete")}}else D.isExternalTexture&&(re.__webglTexture=D.sourceTexture?D.sourceTexture:null);t.bindTexture(r.TEXTURE_2D,re.__webglTexture,r.TEXTURE0+L)}let J={[ya]:r.REPEAT,[Kr]:r.CLAMP_TO_EDGE,[Ec]:r.MIRRORED_REPEAT},Q={[hi]:r.NEAREST,[Nm]:r.NEAREST_MIPMAP_NEAREST,[cl]:r.NEAREST_MIPMAP_LINEAR,[Jn]:r.LINEAR,[yh]:r.LINEAR_MIPMAP_NEAREST,[Ds]:r.LINEAR_MIPMAP_LINEAR},$={[km]:r.NEVER,[jm]:r.ALWAYS,[Hm]:r.LESS,[Ph]:r.LEQUAL,[Vm]:r.EQUAL,[Ih]:r.GEQUAL,[Gm]:r.GREATER,[Wm]:r.NOTEQUAL};function ie(D,L){if(L.type!==Fi||e.has("OES_texture_float_linear")!==!1||L.magFilter!==Jn&&L.magFilter!==yh&&L.magFilter!==cl&&L.magFilter!==Ds&&L.minFilter!==Jn&&L.minFilter!==yh&&L.minFilter!==cl&&L.minFilter!==Ds||pt("WebGLRenderer: Unable to use linear filtering with floating point textures. OES_texture_float_linear not supported on this device."),r.texParameteri(D,r.TEXTURE_WRAP_S,J[L.wrapS]),r.texParameteri(D,r.TEXTURE_WRAP_T,J[L.wrapT]),D!==r.TEXTURE_3D&&D!==r.TEXTURE_2D_ARRAY||r.texParameteri(D,r.TEXTURE_WRAP_R,J[L.wrapR]),r.texParameteri(D,r.TEXTURE_MAG_FILTER,Q[L.magFilter]),r.texParameteri(D,r.TEXTURE_MIN_FILTER,Q[L.minFilter]),L.compareFunction&&(r.texParameteri(D,r.TEXTURE_COMPARE_MODE,r.COMPARE_REF_TO_TEXTURE),r.texParameteri(D,r.TEXTURE_COMPARE_FUNC,$[L.compareFunction])),e.has("EXT_texture_filter_anisotropic")===!0){if(L.magFilter===hi||L.minFilter!==cl&&L.minFilter!==Ds||L.type===Fi&&e.has("OES_texture_float_linear")===!1)return;if(L.anisotropy>1||n.get(L).__currentAnisotropy){let re=e.get("EXT_texture_filter_anisotropic");r.texParameterf(D,re.TEXTURE_MAX_ANISOTROPY_EXT,Math.min(L.anisotropy,i.getMaxAnisotropy())),n.get(L).__currentAnisotropy=L.anisotropy}}}function ae(D,L){let re=!1;D.__webglInit===void 0&&(D.__webglInit=!0,L.addEventListener("dispose",R));let q=L.source,C=v.get(q);C===void 0&&(C={},v.set(q,C));let z=function(ee){let te=[];return te.push(ee.wrapS),te.push(ee.wrapT),te.push(ee.wrapR||0),te.push(ee.magFilter),te.push(ee.minFilter),te.push(ee.anisotropy),te.push(ee.internalFormat),te.push(ee.format),te.push(ee.type),te.push(ee.generateMipmaps),te.push(ee.premultiplyAlpha),te.push(ee.flipY),te.push(ee.unpackAlignment),te.push(ee.colorSpace),te.join()}(L);if(z!==D.__cacheKey){C[z]===void 0&&(C[z]={texture:r.createTexture(),usedTimes:0},a.memory.textures++,re=!0),C[z].usedTimes++;let ee=C[D.__cacheKey];ee!==void 0&&(C[D.__cacheKey].usedTimes--,ee.usedTimes===0&&H(L)),D.__cacheKey=z,D.__webglTexture=C[z].texture}return re}function he(D,L,re){return Math.floor(Math.floor(D/re)/L)}function ne(D,L,re){let q=r.TEXTURE_2D;(L.isDataArrayTexture||L.isCompressedArrayTexture)&&(q=r.TEXTURE_2D_ARRAY),L.isData3DTexture&&(q=r.TEXTURE_3D);let C=ae(D,L),z=L.source;t.bindTexture(q,D.__webglTexture,r.TEXTURE0+re);let ee=n.get(z);if(z.version!==ee.__version||C===!0){t.activeTexture(r.TEXTURE0+re);let te=Gt.getPrimaries(Gt.workingColorSpace),be=L.colorSpace===Ns?null:Gt.getPrimaries(L.colorSpace),xe=L.colorSpace===Ns||te===be?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,L.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,L.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,L.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,xe);let pe=_(L.image,!1,i.maxTextureSize);pe=He(L,pe);let Ie=s.convert(L.format,L.colorSpace),we=s.convert(L.type),Ae,Ce=S(L.internalFormat,Ie,we,L.colorSpace,L.isVideoTexture);ie(q,L);let De=L.mipmaps,Qe=L.isVideoTexture!==!0,ft=ee.__version===void 0||C===!0,Ot=z.dataReady,St=A(L,pe);if(L.isDepthTexture)Ce=w(L.format===Us,L.type),ft&&(Qe?t.texStorage2D(r.TEXTURE_2D,1,Ce,pe.width,pe.height):t.texImage2D(r.TEXTURE_2D,0,Ce,pe.width,pe.height,0,Ie,we,null));else if(L.isDataTexture)if(De.length>0){Qe&&ft&&t.texStorage2D(r.TEXTURE_2D,St,Ce,De[0].width,De[0].height);for(let Ye=0,I=De.length;Ye<I;Ye++)Ae=De[Ye],Qe?Ot&&t.texSubImage2D(r.TEXTURE_2D,Ye,0,0,Ae.width,Ae.height,Ie,we,Ae.data):t.texImage2D(r.TEXTURE_2D,Ye,Ce,Ae.width,Ae.height,0,Ie,we,Ae.data);L.generateMipmaps=!1}else Qe?(ft&&t.texStorage2D(r.TEXTURE_2D,St,Ce,pe.width,pe.height),Ot&&function(Ye,I,fe,X){let W=Ye.updateRanges;if(W.length===0)t.texSubImage2D(r.TEXTURE_2D,0,0,0,I.width,I.height,fe,X,I.data);else{W.sort((Ue,Ne)=>Ue.start-Ne.start);let Y=0;for(let Ue=1;Ue<W.length;Ue++){let Ne=W[Y],ve=W[Ue],me=Ne.start+Ne.count,G=he(ve.start,I.width,4),Bt=he(Ne.start,I.width,4);ve.start<=me+1&&G===Bt&&he(ve.start+ve.count-1,I.width,4)===G?Ne.count=Math.max(Ne.count,ve.start+ve.count-Ne.start):(++Y,W[Y]=ve)}W.length=Y+1;let Z=r.getParameter(r.UNPACK_ROW_LENGTH),le=r.getParameter(r.UNPACK_SKIP_PIXELS),K=r.getParameter(r.UNPACK_SKIP_ROWS);r.pixelStorei(r.UNPACK_ROW_LENGTH,I.width);for(let Ue=0,Ne=W.length;Ue<Ne;Ue++){let ve=W[Ue],me=Math.floor(ve.start/4),G=Math.ceil(ve.count/4),Bt=me%I.width,gn=Math.floor(me/I.width),qt=G;r.pixelStorei(r.UNPACK_SKIP_PIXELS,Bt),r.pixelStorei(r.UNPACK_SKIP_ROWS,gn),t.texSubImage2D(r.TEXTURE_2D,0,Bt,gn,qt,1,fe,X,I.data)}Ye.clearUpdateRanges(),r.pixelStorei(r.UNPACK_ROW_LENGTH,Z),r.pixelStorei(r.UNPACK_SKIP_PIXELS,le),r.pixelStorei(r.UNPACK_SKIP_ROWS,K)}}(L,pe,Ie,we)):t.texImage2D(r.TEXTURE_2D,0,Ce,pe.width,pe.height,0,Ie,we,pe.data);else if(L.isCompressedTexture)if(L.isCompressedArrayTexture){Qe&&ft&&t.texStorage3D(r.TEXTURE_2D_ARRAY,St,Ce,De[0].width,De[0].height,pe.depth);for(let Ye=0,I=De.length;Ye<I;Ye++)if(Ae=De[Ye],L.format!==Yi)if(Ie!==null)if(Qe){if(Ot)if(L.layerUpdates.size>0){let fe=gp(Ae.width,Ae.height,L.format,L.type);for(let X of L.layerUpdates){let W=Ae.data.subarray(X*fe/Ae.data.BYTES_PER_ELEMENT,(X+1)*fe/Ae.data.BYTES_PER_ELEMENT);t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,Ye,0,0,X,Ae.width,Ae.height,1,Ie,W)}L.clearLayerUpdates()}else t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,Ye,0,0,0,Ae.width,Ae.height,pe.depth,Ie,Ae.data)}else t.compressedTexImage3D(r.TEXTURE_2D_ARRAY,Ye,Ce,Ae.width,Ae.height,pe.depth,0,Ae.data,0,0);else pt("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()");else Qe?Ot&&t.texSubImage3D(r.TEXTURE_2D_ARRAY,Ye,0,0,0,Ae.width,Ae.height,pe.depth,Ie,we,Ae.data):t.texImage3D(r.TEXTURE_2D_ARRAY,Ye,Ce,Ae.width,Ae.height,pe.depth,0,Ie,we,Ae.data)}else{Qe&&ft&&t.texStorage2D(r.TEXTURE_2D,St,Ce,De[0].width,De[0].height);for(let Ye=0,I=De.length;Ye<I;Ye++)Ae=De[Ye],L.format!==Yi?Ie!==null?Qe?Ot&&t.compressedTexSubImage2D(r.TEXTURE_2D,Ye,0,0,Ae.width,Ae.height,Ie,Ae.data):t.compressedTexImage2D(r.TEXTURE_2D,Ye,Ce,Ae.width,Ae.height,0,Ae.data):pt("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()"):Qe?Ot&&t.texSubImage2D(r.TEXTURE_2D,Ye,0,0,Ae.width,Ae.height,Ie,we,Ae.data):t.texImage2D(r.TEXTURE_2D,Ye,Ce,Ae.width,Ae.height,0,Ie,we,Ae.data)}else if(L.isDataArrayTexture)if(Qe){if(ft&&t.texStorage3D(r.TEXTURE_2D_ARRAY,St,Ce,pe.width,pe.height,pe.depth),Ot)if(L.layerUpdates.size>0){let Ye=gp(pe.width,pe.height,L.format,L.type);for(let I of L.layerUpdates){let fe=pe.data.subarray(I*Ye/pe.data.BYTES_PER_ELEMENT,(I+1)*Ye/pe.data.BYTES_PER_ELEMENT);t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,I,pe.width,pe.height,1,Ie,we,fe)}L.clearLayerUpdates()}else t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,0,pe.width,pe.height,pe.depth,Ie,we,pe.data)}else t.texImage3D(r.TEXTURE_2D_ARRAY,0,Ce,pe.width,pe.height,pe.depth,0,Ie,we,pe.data);else if(L.isData3DTexture)Qe?(ft&&t.texStorage3D(r.TEXTURE_3D,St,Ce,pe.width,pe.height,pe.depth),Ot&&t.texSubImage3D(r.TEXTURE_3D,0,0,0,0,pe.width,pe.height,pe.depth,Ie,we,pe.data)):t.texImage3D(r.TEXTURE_3D,0,Ce,pe.width,pe.height,pe.depth,0,Ie,we,pe.data);else if(L.isFramebufferTexture){if(ft)if(Qe)t.texStorage2D(r.TEXTURE_2D,St,Ce,pe.width,pe.height);else{let Ye=pe.width,I=pe.height;for(let fe=0;fe<St;fe++)t.texImage2D(r.TEXTURE_2D,fe,Ce,Ye,I,0,Ie,we,null),Ye>>=1,I>>=1}}else if(De.length>0){if(Qe&&ft){let Ye=$e(De[0]);t.texStorage2D(r.TEXTURE_2D,St,Ce,Ye.width,Ye.height)}for(let Ye=0,I=De.length;Ye<I;Ye++)Ae=De[Ye],Qe?Ot&&t.texSubImage2D(r.TEXTURE_2D,Ye,0,0,Ie,we,Ae):t.texImage2D(r.TEXTURE_2D,Ye,Ce,Ie,we,Ae);L.generateMipmaps=!1}else if(Qe){if(ft){let Ye=$e(pe);t.texStorage2D(r.TEXTURE_2D,St,Ce,Ye.width,Ye.height)}Ot&&t.texSubImage2D(r.TEXTURE_2D,0,0,0,Ie,we,pe)}else t.texImage2D(r.TEXTURE_2D,0,Ce,Ie,we,pe);u(L)&&m(q),ee.__version=z.version,L.onUpdate&&L.onUpdate(L)}D.__version=L.version}function de(D,L,re,q,C,z){let ee=s.convert(re.format,re.colorSpace),te=s.convert(re.type),be=S(re.internalFormat,ee,te,re.colorSpace),xe=n.get(L),pe=n.get(re);if(pe.__renderTarget=L,!xe.__hasExternalTextures){let Ie=Math.max(1,L.width>>z),we=Math.max(1,L.height>>z);C===r.TEXTURE_3D||C===r.TEXTURE_2D_ARRAY?t.texImage3D(C,z,be,Ie,we,L.depth,0,ee,te,null):t.texImage2D(C,z,be,Ie,we,0,ee,te,null)}t.bindFramebuffer(r.FRAMEBUFFER,D),Pe(L)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,q,C,pe.__webglTexture,0,Fe(L)):(C===r.TEXTURE_2D||C>=r.TEXTURE_CUBE_MAP_POSITIVE_X&&C<=r.TEXTURE_CUBE_MAP_NEGATIVE_Z)&&r.framebufferTexture2D(r.FRAMEBUFFER,q,C,pe.__webglTexture,z),t.bindFramebuffer(r.FRAMEBUFFER,null)}function ye(D,L,re){if(r.bindRenderbuffer(r.RENDERBUFFER,D),L.depthBuffer){let q=L.depthTexture,C=q&&q.isDepthTexture?q.type:null,z=w(L.stencilBuffer,C),ee=L.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;Pe(L)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Fe(L),z,L.width,L.height):re?r.renderbufferStorageMultisample(r.RENDERBUFFER,Fe(L),z,L.width,L.height):r.renderbufferStorage(r.RENDERBUFFER,z,L.width,L.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,ee,r.RENDERBUFFER,D)}else{let q=L.textures;for(let C=0;C<q.length;C++){let z=q[C],ee=s.convert(z.format,z.colorSpace),te=s.convert(z.type),be=S(z.internalFormat,ee,te,z.colorSpace);Pe(L)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Fe(L),be,L.width,L.height):re?r.renderbufferStorageMultisample(r.RENDERBUFFER,Fe(L),be,L.width,L.height):r.renderbufferStorage(r.RENDERBUFFER,be,L.width,L.height)}}r.bindRenderbuffer(r.RENDERBUFFER,null)}function ke(D,L,re){let q=L.isWebGLCubeRenderTarget===!0;if(t.bindFramebuffer(r.FRAMEBUFFER,D),!L.depthTexture||!L.depthTexture.isDepthTexture)throw new Error("renderTarget.depthTexture must be an instance of THREE.DepthTexture");let C=n.get(L.depthTexture);if(C.__renderTarget=L,C.__webglTexture&&L.depthTexture.image.width===L.width&&L.depthTexture.image.height===L.height||(L.depthTexture.image.width=L.width,L.depthTexture.image.height=L.height,L.depthTexture.needsUpdate=!0),q){if(C.__webglInit===void 0&&(C.__webglInit=!0,L.depthTexture.addEventListener("dispose",R)),C.__webglTexture===void 0){C.__webglTexture=r.createTexture(),t.bindTexture(r.TEXTURE_CUBE_MAP,C.__webglTexture),ie(r.TEXTURE_CUBE_MAP,L.depthTexture);let xe=s.convert(L.depthTexture.format),pe=s.convert(L.depthTexture.type),Ie;L.depthTexture.format===ls?Ie=r.DEPTH_COMPONENT24:L.depthTexture.format===Us&&(Ie=r.DEPTH24_STENCIL8);for(let we=0;we<6;we++)r.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+we,0,Ie,L.width,L.height,0,xe,pe,null)}}else j(L.depthTexture,0);let z=C.__webglTexture,ee=Fe(L),te=q?r.TEXTURE_CUBE_MAP_POSITIVE_X+re:r.TEXTURE_2D,be=L.depthTexture.format===Us?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;if(L.depthTexture.format===ls)Pe(L)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,be,te,z,0,ee):r.framebufferTexture2D(r.FRAMEBUFFER,be,te,z,0);else{if(L.depthTexture.format!==Us)throw new Error("Unknown depthTexture format");Pe(L)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,be,te,z,0,ee):r.framebufferTexture2D(r.FRAMEBUFFER,be,te,z,0)}}function Ee(D){let L=n.get(D),re=D.isWebGLCubeRenderTarget===!0;if(L.__boundDepthTexture!==D.depthTexture){let q=D.depthTexture;if(L.__depthDisposeCallback&&L.__depthDisposeCallback(),q){let C=()=>{delete L.__boundDepthTexture,delete L.__depthDisposeCallback,q.removeEventListener("dispose",C)};q.addEventListener("dispose",C),L.__depthDisposeCallback=C}L.__boundDepthTexture=q}if(D.depthTexture&&!L.__autoAllocateDepthBuffer)if(re)for(let q=0;q<6;q++)ke(L.__webglFramebuffer[q],D,q);else{let q=D.texture.mipmaps;q&&q.length>0?ke(L.__webglFramebuffer[0],D,0):ke(L.__webglFramebuffer,D,0)}else if(re){L.__webglDepthbuffer=[];for(let q=0;q<6;q++)if(t.bindFramebuffer(r.FRAMEBUFFER,L.__webglFramebuffer[q]),L.__webglDepthbuffer[q]===void 0)L.__webglDepthbuffer[q]=r.createRenderbuffer(),ye(L.__webglDepthbuffer[q],D,!1);else{let C=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,z=L.__webglDepthbuffer[q];r.bindRenderbuffer(r.RENDERBUFFER,z),r.framebufferRenderbuffer(r.FRAMEBUFFER,C,r.RENDERBUFFER,z)}}else{let q=D.texture.mipmaps;if(q&&q.length>0?t.bindFramebuffer(r.FRAMEBUFFER,L.__webglFramebuffer[0]):t.bindFramebuffer(r.FRAMEBUFFER,L.__webglFramebuffer),L.__webglDepthbuffer===void 0)L.__webglDepthbuffer=r.createRenderbuffer(),ye(L.__webglDepthbuffer,D,!1);else{let C=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,z=L.__webglDepthbuffer;r.bindRenderbuffer(r.RENDERBUFFER,z),r.framebufferRenderbuffer(r.FRAMEBUFFER,C,r.RENDERBUFFER,z)}}t.bindFramebuffer(r.FRAMEBUFFER,null)}let Me=[],_e=[];function Fe(D){return Math.min(i.maxSamples,D.samples)}function Pe(D){let L=n.get(D);return D.samples>0&&e.has("WEBGL_multisampled_render_to_texture")===!0&&L.__useRenderToTexture!==!1}function He(D,L){let re=D.colorSpace,q=D.format,C=D.type;return D.isCompressedTexture===!0||D.isVideoTexture===!0||re!==bs&&re!==Ns&&(Gt.getTransfer(re)===en?q===Yi&&C===Ti||pt("WebGLTextures: sRGB encoded textures have to use RGBAFormat and UnsignedByteType."):_t("WebGLTextures: Unsupported texture color space:",re)),L}function $e(D){return typeof HTMLImageElement<"u"&&D instanceof HTMLImageElement?(l.width=D.naturalWidth||D.width,l.height=D.naturalHeight||D.height):typeof VideoFrame<"u"&&D instanceof VideoFrame?(l.width=D.displayWidth,l.height=D.displayHeight):(l.width=D.width,l.height=D.height),l}this.allocateTextureUnit=function(){let D=U;return D>=i.maxTextures&&pt("WebGLTextures: Trying to use "+D+" texture units while this GPU supports only "+i.maxTextures),U+=1,D},this.resetTextureUnits=function(){U=0},this.setTexture2D=j,this.setTexture2DArray=function(D,L){let re=n.get(D);D.isRenderTargetTexture===!1&&D.version>0&&re.__version!==D.version?ne(re,D,L):(D.isExternalTexture&&(re.__webglTexture=D.sourceTexture?D.sourceTexture:null),t.bindTexture(r.TEXTURE_2D_ARRAY,re.__webglTexture,r.TEXTURE0+L))},this.setTexture3D=function(D,L){let re=n.get(D);D.isRenderTargetTexture===!1&&D.version>0&&re.__version!==D.version?ne(re,D,L):t.bindTexture(r.TEXTURE_3D,re.__webglTexture,r.TEXTURE0+L)},this.setTextureCube=function(D,L){let re=n.get(D);D.isCubeDepthTexture!==!0&&D.version>0&&re.__version!==D.version?function(q,C,z){if(C.image.length!==6)return;let ee=ae(q,C),te=C.source;t.bindTexture(r.TEXTURE_CUBE_MAP,q.__webglTexture,r.TEXTURE0+z);let be=n.get(te);if(te.version!==be.__version||ee===!0){t.activeTexture(r.TEXTURE0+z);let xe=Gt.getPrimaries(Gt.workingColorSpace),pe=C.colorSpace===Ns?null:Gt.getPrimaries(C.colorSpace),Ie=C.colorSpace===Ns||xe===pe?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,C.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,C.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,C.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,Ie);let we=C.isCompressedTexture||C.image[0].isCompressedTexture,Ae=C.image[0]&&C.image[0].isDataTexture,Ce=[];for(let W=0;W<6;W++)Ce[W]=we||Ae?Ae?C.image[W].image:C.image[W]:_(C.image[W],!0,i.maxCubemapSize),Ce[W]=He(C,Ce[W]);let De=Ce[0],Qe=s.convert(C.format,C.colorSpace),ft=s.convert(C.type),Ot=S(C.internalFormat,Qe,ft,C.colorSpace),St=C.isVideoTexture!==!0,Ye=be.__version===void 0||ee===!0,I=te.dataReady,fe,X=A(C,De);if(ie(r.TEXTURE_CUBE_MAP,C),we){St&&Ye&&t.texStorage2D(r.TEXTURE_CUBE_MAP,X,Ot,De.width,De.height);for(let W=0;W<6;W++){fe=Ce[W].mipmaps;for(let Y=0;Y<fe.length;Y++){let Z=fe[Y];C.format!==Yi?Qe!==null?St?I&&t.compressedTexSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,Y,0,0,Z.width,Z.height,Qe,Z.data):t.compressedTexImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,Y,Ot,Z.width,Z.height,0,Z.data):pt("WebGLRenderer: Attempt to load unsupported compressed texture format in .setTextureCube()"):St?I&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,Y,0,0,Z.width,Z.height,Qe,ft,Z.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,Y,Ot,Z.width,Z.height,0,Qe,ft,Z.data)}}}else{if(fe=C.mipmaps,St&&Ye){fe.length>0&&X++;let W=$e(Ce[0]);t.texStorage2D(r.TEXTURE_CUBE_MAP,X,Ot,W.width,W.height)}for(let W=0;W<6;W++)if(Ae){St?I&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,0,0,0,Ce[W].width,Ce[W].height,Qe,ft,Ce[W].data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,0,Ot,Ce[W].width,Ce[W].height,0,Qe,ft,Ce[W].data);for(let Y=0;Y<fe.length;Y++){let Z=fe[Y].image[W].image;St?I&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,Y+1,0,0,Z.width,Z.height,Qe,ft,Z.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,Y+1,Ot,Z.width,Z.height,0,Qe,ft,Z.data)}}else{St?I&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,0,0,0,Qe,ft,Ce[W]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,0,Ot,Qe,ft,Ce[W]);for(let Y=0;Y<fe.length;Y++){let Z=fe[Y];St?I&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,Y+1,0,0,Qe,ft,Z.image[W]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+W,Y+1,Ot,Qe,ft,Z.image[W])}}}u(C)&&m(r.TEXTURE_CUBE_MAP),be.__version=te.version,C.onUpdate&&C.onUpdate(C)}q.__version=C.version}(re,D,L):t.bindTexture(r.TEXTURE_CUBE_MAP,re.__webglTexture,r.TEXTURE0+L)},this.rebindTextures=function(D,L,re){let q=n.get(D);L!==void 0&&de(q.__webglFramebuffer,D,D.texture,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,0),re!==void 0&&Ee(D)},this.setupRenderTarget=function(D){let L=D.texture,re=n.get(D),q=n.get(L);D.addEventListener("dispose",O);let C=D.textures,z=D.isWebGLCubeRenderTarget===!0,ee=C.length>1;if(ee||(q.__webglTexture===void 0&&(q.__webglTexture=r.createTexture()),q.__version=L.version,a.memory.textures++),z){re.__webglFramebuffer=[];for(let te=0;te<6;te++)if(L.mipmaps&&L.mipmaps.length>0){re.__webglFramebuffer[te]=[];for(let be=0;be<L.mipmaps.length;be++)re.__webglFramebuffer[te][be]=r.createFramebuffer()}else re.__webglFramebuffer[te]=r.createFramebuffer()}else{if(L.mipmaps&&L.mipmaps.length>0){re.__webglFramebuffer=[];for(let te=0;te<L.mipmaps.length;te++)re.__webglFramebuffer[te]=r.createFramebuffer()}else re.__webglFramebuffer=r.createFramebuffer();if(ee)for(let te=0,be=C.length;te<be;te++){let xe=n.get(C[te]);xe.__webglTexture===void 0&&(xe.__webglTexture=r.createTexture(),a.memory.textures++)}if(D.samples>0&&Pe(D)===!1){re.__webglMultisampledFramebuffer=r.createFramebuffer(),re.__webglColorRenderbuffer=[],t.bindFramebuffer(r.FRAMEBUFFER,re.__webglMultisampledFramebuffer);for(let te=0;te<C.length;te++){let be=C[te];re.__webglColorRenderbuffer[te]=r.createRenderbuffer(),r.bindRenderbuffer(r.RENDERBUFFER,re.__webglColorRenderbuffer[te]);let xe=s.convert(be.format,be.colorSpace),pe=s.convert(be.type),Ie=S(be.internalFormat,xe,pe,be.colorSpace,D.isXRRenderTarget===!0),we=Fe(D);r.renderbufferStorageMultisample(r.RENDERBUFFER,we,Ie,D.width,D.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+te,r.RENDERBUFFER,re.__webglColorRenderbuffer[te])}r.bindRenderbuffer(r.RENDERBUFFER,null),D.depthBuffer&&(re.__webglDepthRenderbuffer=r.createRenderbuffer(),ye(re.__webglDepthRenderbuffer,D,!0)),t.bindFramebuffer(r.FRAMEBUFFER,null)}}if(z){t.bindTexture(r.TEXTURE_CUBE_MAP,q.__webglTexture),ie(r.TEXTURE_CUBE_MAP,L);for(let te=0;te<6;te++)if(L.mipmaps&&L.mipmaps.length>0)for(let be=0;be<L.mipmaps.length;be++)de(re.__webglFramebuffer[te][be],D,L,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+te,be);else de(re.__webglFramebuffer[te],D,L,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+te,0);u(L)&&m(r.TEXTURE_CUBE_MAP),t.unbindTexture()}else if(ee){for(let te=0,be=C.length;te<be;te++){let xe=C[te],pe=n.get(xe),Ie=r.TEXTURE_2D;(D.isWebGL3DRenderTarget||D.isWebGLArrayRenderTarget)&&(Ie=D.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(Ie,pe.__webglTexture),ie(Ie,xe),de(re.__webglFramebuffer,D,xe,r.COLOR_ATTACHMENT0+te,Ie,0),u(xe)&&m(Ie)}t.unbindTexture()}else{let te=r.TEXTURE_2D;if((D.isWebGL3DRenderTarget||D.isWebGLArrayRenderTarget)&&(te=D.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(te,q.__webglTexture),ie(te,L),L.mipmaps&&L.mipmaps.length>0)for(let be=0;be<L.mipmaps.length;be++)de(re.__webglFramebuffer[be],D,L,r.COLOR_ATTACHMENT0,te,be);else de(re.__webglFramebuffer,D,L,r.COLOR_ATTACHMENT0,te,0);u(L)&&m(te),t.unbindTexture()}D.depthBuffer&&Ee(D)},this.updateRenderTargetMipmap=function(D){let L=D.textures;for(let re=0,q=L.length;re<q;re++){let C=L[re];if(u(C)){let z=x(D),ee=n.get(C).__webglTexture;t.bindTexture(z,ee),m(z),t.unbindTexture()}}},this.updateMultisampleRenderTarget=function(D){if(D.samples>0){if(Pe(D)===!1){let L=D.textures,re=D.width,q=D.height,C=r.COLOR_BUFFER_BIT,z=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,ee=n.get(D),te=L.length>1;if(te)for(let xe=0;xe<L.length;xe++)t.bindFramebuffer(r.FRAMEBUFFER,ee.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+xe,r.RENDERBUFFER,null),t.bindFramebuffer(r.FRAMEBUFFER,ee.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+xe,r.TEXTURE_2D,null,0);t.bindFramebuffer(r.READ_FRAMEBUFFER,ee.__webglMultisampledFramebuffer);let be=D.texture.mipmaps;be&&be.length>0?t.bindFramebuffer(r.DRAW_FRAMEBUFFER,ee.__webglFramebuffer[0]):t.bindFramebuffer(r.DRAW_FRAMEBUFFER,ee.__webglFramebuffer);for(let xe=0;xe<L.length;xe++){if(D.resolveDepthBuffer&&(D.depthBuffer&&(C|=r.DEPTH_BUFFER_BIT),D.stencilBuffer&&D.resolveStencilBuffer&&(C|=r.STENCIL_BUFFER_BIT)),te){r.framebufferRenderbuffer(r.READ_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.RENDERBUFFER,ee.__webglColorRenderbuffer[xe]);let pe=n.get(L[xe]).__webglTexture;r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,pe,0)}r.blitFramebuffer(0,0,re,q,0,0,re,q,C,r.NEAREST),h===!0&&(Me.length=0,_e.length=0,Me.push(r.COLOR_ATTACHMENT0+xe),D.depthBuffer&&D.resolveDepthBuffer===!1&&(Me.push(z),_e.push(z),r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,_e)),r.invalidateFramebuffer(r.READ_FRAMEBUFFER,Me))}if(t.bindFramebuffer(r.READ_FRAMEBUFFER,null),t.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),te)for(let xe=0;xe<L.length;xe++){t.bindFramebuffer(r.FRAMEBUFFER,ee.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+xe,r.RENDERBUFFER,ee.__webglColorRenderbuffer[xe]);let pe=n.get(L[xe]).__webglTexture;t.bindFramebuffer(r.FRAMEBUFFER,ee.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+xe,r.TEXTURE_2D,pe,0)}t.bindFramebuffer(r.DRAW_FRAMEBUFFER,ee.__webglMultisampledFramebuffer)}else if(D.depthBuffer&&D.resolveDepthBuffer===!1&&h){let L=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,[L])}}},this.setupDepthRenderbuffer=Ee,this.setupFrameBufferTexture=de,this.useMultisampledRTT=Pe,this.isReversedDepthBuffer=function(){return t.buffers.depth.getReversed()}}function Iv(r,e){return{convert:function(t,n=Ns){let i,s=Gt.getTransfer(n);if(t===Ti)return r.UNSIGNED_BYTE;if(t===bh)return r.UNSIGNED_SHORT_4_4_4_4;if(t===Sh)return r.UNSIGNED_SHORT_5_5_5_1;if(t===Rd)return r.UNSIGNED_INT_5_9_9_9_REV;if(t===Pd)return r.UNSIGNED_INT_10F_11F_11F_REV;if(t===Ad)return r.BYTE;if(t===Cd)return r.SHORT;if(t===Oa)return r.UNSIGNED_SHORT;if(t===Mh)return r.INT;if(t===qi)return r.UNSIGNED_INT;if(t===Fi)return r.FLOAT;if(t===Oi)return r.HALF_FLOAT;if(t===Fm)return r.ALPHA;if(t===Om)return r.RGB;if(t===Yi)return r.RGBA;if(t===ls)return r.DEPTH_COMPONENT;if(t===Us)return r.DEPTH_STENCIL;if(t===Eh)return r.RED;if(t===Th)return r.RED_INTEGER;if(t===za)return r.RG;if(t===Id)return r.RG_INTEGER;if(t===Ld)return r.RGBA_INTEGER;if(t===wh||t===Ah||t===Ch||t===Rh)if(s===en){if(i=e.get("WEBGL_compressed_texture_s3tc_srgb"),i===null)return null;if(t===wh)return i.COMPRESSED_SRGB_S3TC_DXT1_EXT;if(t===Ah)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT;if(t===Ch)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT;if(t===Rh)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT}else{if(i=e.get("WEBGL_compressed_texture_s3tc"),i===null)return null;if(t===wh)return i.COMPRESSED_RGB_S3TC_DXT1_EXT;if(t===Ah)return i.COMPRESSED_RGBA_S3TC_DXT1_EXT;if(t===Ch)return i.COMPRESSED_RGBA_S3TC_DXT3_EXT;if(t===Rh)return i.COMPRESSED_RGBA_S3TC_DXT5_EXT}if(t===Dd||t===Ud||t===Nd||t===Fd){if(i=e.get("WEBGL_compressed_texture_pvrtc"),i===null)return null;if(t===Dd)return i.COMPRESSED_RGB_PVRTC_4BPPV1_IMG;if(t===Ud)return i.COMPRESSED_RGB_PVRTC_2BPPV1_IMG;if(t===Nd)return i.COMPRESSED_RGBA_PVRTC_4BPPV1_IMG;if(t===Fd)return i.COMPRESSED_RGBA_PVRTC_2BPPV1_IMG}if(t===Od||t===Bd||t===zd||t===kd||t===Hd||t===Vd||t===Gd){if(i=e.get("WEBGL_compressed_texture_etc"),i===null)return null;if(t===Od||t===Bd)return s===en?i.COMPRESSED_SRGB8_ETC2:i.COMPRESSED_RGB8_ETC2;if(t===zd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ETC2_EAC:i.COMPRESSED_RGBA8_ETC2_EAC;if(t===kd)return i.COMPRESSED_R11_EAC;if(t===Hd)return i.COMPRESSED_SIGNED_R11_EAC;if(t===Vd)return i.COMPRESSED_RG11_EAC;if(t===Gd)return i.COMPRESSED_SIGNED_RG11_EAC}if(t===Wd||t===jd||t===Xd||t===qd||t===Yd||t===Zd||t===Jd||t===Kd||t===$d||t===Qd||t===ep||t===tp||t===np||t===ip){if(i=e.get("WEBGL_compressed_texture_astc"),i===null)return null;if(t===Wd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_4x4_KHR:i.COMPRESSED_RGBA_ASTC_4x4_KHR;if(t===jd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x4_KHR:i.COMPRESSED_RGBA_ASTC_5x4_KHR;if(t===Xd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x5_KHR:i.COMPRESSED_RGBA_ASTC_5x5_KHR;if(t===qd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x5_KHR:i.COMPRESSED_RGBA_ASTC_6x5_KHR;if(t===Yd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x6_KHR:i.COMPRESSED_RGBA_ASTC_6x6_KHR;if(t===Zd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x5_KHR:i.COMPRESSED_RGBA_ASTC_8x5_KHR;if(t===Jd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x6_KHR:i.COMPRESSED_RGBA_ASTC_8x6_KHR;if(t===Kd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x8_KHR:i.COMPRESSED_RGBA_ASTC_8x8_KHR;if(t===$d)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x5_KHR:i.COMPRESSED_RGBA_ASTC_10x5_KHR;if(t===Qd)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x6_KHR:i.COMPRESSED_RGBA_ASTC_10x6_KHR;if(t===ep)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x8_KHR:i.COMPRESSED_RGBA_ASTC_10x8_KHR;if(t===tp)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x10_KHR:i.COMPRESSED_RGBA_ASTC_10x10_KHR;if(t===np)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x10_KHR:i.COMPRESSED_RGBA_ASTC_12x10_KHR;if(t===ip)return s===en?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x12_KHR:i.COMPRESSED_RGBA_ASTC_12x12_KHR}if(t===rp||t===sp||t===ap){if(i=e.get("EXT_texture_compression_bptc"),i===null)return null;if(t===rp)return s===en?i.COMPRESSED_SRGB_ALPHA_BPTC_UNORM_EXT:i.COMPRESSED_RGBA_BPTC_UNORM_EXT;if(t===sp)return i.COMPRESSED_RGB_BPTC_SIGNED_FLOAT_EXT;if(t===ap)return i.COMPRESSED_RGB_BPTC_UNSIGNED_FLOAT_EXT}if(t===op||t===lp||t===cp||t===hp){if(i=e.get("EXT_texture_compression_rgtc"),i===null)return null;if(t===op)return i.COMPRESSED_RED_RGTC1_EXT;if(t===lp)return i.COMPRESSED_SIGNED_RED_RGTC1_EXT;if(t===cp)return i.COMPRESSED_RED_GREEN_RGTC2_EXT;if(t===hp)return i.COMPRESSED_SIGNED_RED_GREEN_RGTC2_EXT}return t===Ba?r.UNSIGNED_INT_24_8:r[t]!==void 0?r[t]:null}}}var Pp=class{constructor(){this.texture=null,this.mesh=null,this.depthNear=0,this.depthFar=0}init(e,t){if(this.texture===null){let n=new Go(e.texture);e.depthNear===t.depthNear&&e.depthFar===t.depthFar||(this.depthNear=e.depthNear,this.depthFar=e.depthFar),this.texture=n}}getMesh(e){if(this.texture!==null&&this.mesh===null){let t=e.cameras[0].viewport,n=new ai({vertexShader:`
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

}`,uniforms:{depthColor:{value:this.texture},depthWidth:{value:t.z},depthHeight:{value:t.w}}});this.mesh=new Wt(new Si(20,20),n)}return this.mesh}reset(){this.texture=null,this.mesh=null}getDepthTexture(){return this.texture}},Ip=class extends rr{constructor(e,t){super();let n=this,i=null,s=1,a=null,o="local-floor",h=1,l=null,d=null,f=null,v=null,g=null,M=null,_=typeof XRWebGLBinding<"u",u=new Pp,m={},x=t.getContextAttributes(),S=null,w=null,A=[],R=[],O=new Oe,H=null,U=new Rn;U.viewport=new sn;let j=new Rn;j.viewport=new sn;let J=[U,j],Q=new gh,$=null,ie=null;function ae(_e){let Fe=R.indexOf(_e.inputSource);if(Fe===-1)return;let Pe=A[Fe];Pe!==void 0&&(Pe.update(_e.inputSource,_e.frame,l||a),Pe.dispatchEvent({type:_e.type,data:_e.inputSource}))}function he(){i.removeEventListener("select",ae),i.removeEventListener("selectstart",ae),i.removeEventListener("selectend",ae),i.removeEventListener("squeeze",ae),i.removeEventListener("squeezestart",ae),i.removeEventListener("squeezeend",ae),i.removeEventListener("end",he),i.removeEventListener("inputsourceschange",ne);for(let _e=0;_e<A.length;_e++){let Fe=R[_e];Fe!==null&&(R[_e]=null,A[_e].disconnect(Fe))}$=null,ie=null,u.reset();for(let _e in m)delete m[_e];e.setRenderTarget(S),g=null,v=null,f=null,i=null,w=null,Me.stop(),n.isPresenting=!1,e.setPixelRatio(H),e.setSize(O.width,O.height,!1),n.dispatchEvent({type:"sessionend"})}function ne(_e){for(let Fe=0;Fe<_e.removed.length;Fe++){let Pe=_e.removed[Fe],He=R.indexOf(Pe);He>=0&&(R[He]=null,A[He].disconnect(Pe))}for(let Fe=0;Fe<_e.added.length;Fe++){let Pe=_e.added[Fe],He=R.indexOf(Pe);if(He===-1){for(let D=0;D<A.length;D++){if(D>=R.length){R.push(Pe),He=D;break}if(R[D]===null){R[D]=Pe,He=D;break}}if(He===-1)break}let $e=A[He];$e&&$e.connect(Pe)}}this.cameraAutoUpdate=!0,this.enabled=!1,this.isPresenting=!1,this.getController=function(_e){let Fe=A[_e];return Fe===void 0&&(Fe=new Aa,A[_e]=Fe),Fe.getTargetRaySpace()},this.getControllerGrip=function(_e){let Fe=A[_e];return Fe===void 0&&(Fe=new Aa,A[_e]=Fe),Fe.getGripSpace()},this.getHand=function(_e){let Fe=A[_e];return Fe===void 0&&(Fe=new Aa,A[_e]=Fe),Fe.getHandSpace()},this.setFramebufferScaleFactor=function(_e){s=_e,n.isPresenting===!0&&pt("WebXRManager: Cannot change framebuffer scale while presenting.")},this.setReferenceSpaceType=function(_e){o=_e,n.isPresenting===!0&&pt("WebXRManager: Cannot change reference space type while presenting.")},this.getReferenceSpace=function(){return l||a},this.setReferenceSpace=function(_e){l=_e},this.getBaseLayer=function(){return v!==null?v:g},this.getBinding=function(){return f===null&&_&&(f=new XRWebGLBinding(i,t)),f},this.getFrame=function(){return M},this.getSession=function(){return i},this.setSession=async function(_e){if(i=_e,i!==null){if(S=e.getRenderTarget(),i.addEventListener("select",ae),i.addEventListener("selectstart",ae),i.addEventListener("selectend",ae),i.addEventListener("squeeze",ae),i.addEventListener("squeezestart",ae),i.addEventListener("squeezeend",ae),i.addEventListener("end",he),i.addEventListener("inputsourceschange",ne),x.xrCompatible!==!0&&await t.makeXRCompatible(),H=e.getPixelRatio(),e.getSize(O),_&&"createProjectionLayer"in XRWebGLBinding.prototype){let Fe=null,Pe=null,He=null;x.depth&&(He=x.stencil?t.DEPTH24_STENCIL8:t.DEPTH_COMPONENT24,Fe=x.stencil?Us:ls,Pe=x.stencil?Ba:qi);let $e={colorFormat:t.RGBA8,depthFormat:He,scaleFactor:s};f=this.getBinding(),v=f.createProjectionLayer($e),i.updateRenderState({layers:[v]}),e.setPixelRatio(1),e.setSize(v.textureWidth,v.textureHeight,!1),w=new Vn(v.textureWidth,v.textureHeight,{format:Yi,type:Ti,depthTexture:new ar(v.textureWidth,v.textureHeight,Pe,void 0,void 0,void 0,void 0,void 0,void 0,Fe),stencilBuffer:x.stencil,colorSpace:e.outputColorSpace,samples:x.antialias?4:0,resolveDepthBuffer:v.ignoreDepthValues===!1,resolveStencilBuffer:v.ignoreDepthValues===!1})}else{let Fe={antialias:x.antialias,alpha:!0,depth:x.depth,stencil:x.stencil,framebufferScaleFactor:s};g=new XRWebGLLayer(i,t,Fe),i.updateRenderState({baseLayer:g}),e.setPixelRatio(1),e.setSize(g.framebufferWidth,g.framebufferHeight,!1),w=new Vn(g.framebufferWidth,g.framebufferHeight,{format:Yi,type:Ti,colorSpace:e.outputColorSpace,stencilBuffer:x.stencil,resolveDepthBuffer:g.ignoreDepthValues===!1,resolveStencilBuffer:g.ignoreDepthValues===!1})}w.isXRRenderTarget=!0,this.setFoveation(h),l=null,a=await i.requestReferenceSpace(o),Me.setContext(i),Me.start(),n.isPresenting=!0,n.dispatchEvent({type:"sessionstart"})}},this.getEnvironmentBlendMode=function(){if(i!==null)return i.environmentBlendMode},this.getDepthTexture=function(){return u.getDepthTexture()};let de=new P,ye=new P;function ke(_e,Fe){Fe===null?_e.matrixWorld.copy(_e.matrix):_e.matrixWorld.multiplyMatrices(Fe.matrixWorld,_e.matrix),_e.matrixWorldInverse.copy(_e.matrixWorld).invert()}this.updateCamera=function(_e){if(i===null)return;let Fe=_e.near,Pe=_e.far;u.texture!==null&&(u.depthNear>0&&(Fe=u.depthNear),u.depthFar>0&&(Pe=u.depthFar)),Q.near=j.near=U.near=Fe,Q.far=j.far=U.far=Pe,$===Q.near&&ie===Q.far||(i.updateRenderState({depthNear:Q.near,depthFar:Q.far}),$=Q.near,ie=Q.far),Q.layers.mask=6|_e.layers.mask,U.layers.mask=-5&Q.layers.mask,j.layers.mask=-3&Q.layers.mask;let He=_e.parent,$e=Q.cameras;ke(Q,He);for(let D=0;D<$e.length;D++)ke($e[D],He);$e.length===2?function(D,L,re){de.setFromMatrixPosition(L.matrixWorld),ye.setFromMatrixPosition(re.matrixWorld);let q=de.distanceTo(ye),C=L.projectionMatrix.elements,z=re.projectionMatrix.elements,ee=C[14]/(C[10]-1),te=C[14]/(C[10]+1),be=(C[9]+1)/C[5],xe=(C[9]-1)/C[5],pe=(C[8]-1)/C[0],Ie=(z[8]+1)/z[0],we=ee*pe,Ae=ee*Ie,Ce=q/(-pe+Ie),De=Ce*-pe;if(L.matrixWorld.decompose(D.position,D.quaternion,D.scale),D.translateX(De),D.translateZ(Ce),D.matrixWorld.compose(D.position,D.quaternion,D.scale),D.matrixWorldInverse.copy(D.matrixWorld).invert(),C[10]===-1)D.projectionMatrix.copy(L.projectionMatrix),D.projectionMatrixInverse.copy(L.projectionMatrixInverse);else{let Qe=ee+Ce,ft=te+Ce,Ot=we-De,St=Ae+(q-De),Ye=be*te/ft*Qe,I=xe*te/ft*Qe;D.projectionMatrix.makePerspective(Ot,St,Ye,I,Qe,ft),D.projectionMatrixInverse.copy(D.projectionMatrix).invert()}}(Q,U,j):Q.projectionMatrix.copy(U.projectionMatrix),function(D,L,re){re===null?D.matrix.copy(L.matrixWorld):(D.matrix.copy(re.matrixWorld),D.matrix.invert(),D.matrix.multiply(L.matrixWorld)),D.matrix.decompose(D.position,D.quaternion,D.scale),D.updateMatrixWorld(!0),D.projectionMatrix.copy(L.projectionMatrix),D.projectionMatrixInverse.copy(L.projectionMatrixInverse),D.isPerspectiveCamera&&(D.fov=2*Ea*Math.atan(1/D.projectionMatrix.elements[5]),D.zoom=1)}(_e,Q,He)},this.getCamera=function(){return Q},this.getFoveation=function(){if(v!==null||g!==null)return h},this.setFoveation=function(_e){h=_e,v!==null&&(v.fixedFoveation=_e),g!==null&&g.fixedFoveation!==void 0&&(g.fixedFoveation=_e)},this.hasDepthSensing=function(){return u.texture!==null},this.getDepthSensingMesh=function(){return u.getMesh(Q)},this.getCameraTexture=function(_e){return m[_e]};let Ee=null,Me=new E0;Me.setAnimationLoop(function(_e,Fe){if(d=Fe.getViewerPose(l||a),M=Fe,d!==null){let Pe=d.views;g!==null&&(e.setRenderTargetFramebuffer(w,g.framebuffer),e.setRenderTarget(w));let He=!1;Pe.length!==Q.cameras.length&&(Q.cameras.length=0,He=!0);for(let D=0;D<Pe.length;D++){let L=Pe[D],re=null;if(g!==null)re=g.getViewport(L);else{let C=f.getViewSubImage(v,L);re=C.viewport,D===0&&(e.setRenderTargetTextures(w,C.colorTexture,C.depthStencilTexture),e.setRenderTarget(w))}let q=J[D];q===void 0&&(q=new Rn,q.layers.enable(D),q.viewport=new sn,J[D]=q),q.matrix.fromArray(L.transform.matrix),q.matrix.decompose(q.position,q.quaternion,q.scale),q.projectionMatrix.fromArray(L.projectionMatrix),q.projectionMatrixInverse.copy(q.projectionMatrix).invert(),q.viewport.set(re.x,re.y,re.width,re.height),D===0&&(Q.matrix.copy(q.matrix),Q.matrix.decompose(Q.position,Q.quaternion,Q.scale)),He===!0&&Q.cameras.push(q)}let $e=i.enabledFeatures;if($e&&$e.includes("depth-sensing")&&i.depthUsage=="gpu-optimized"&&_){f=n.getBinding();let D=f.getDepthInformation(Pe[0]);D&&D.isValid&&D.texture&&u.init(D,i.renderState)}if($e&&$e.includes("camera-access")&&_){e.state.unbindTexture(),f=n.getBinding();for(let D=0;D<Pe.length;D++){let L=Pe[D].camera;if(L){let re=m[L];re||(re=new Go,m[L]=re);let q=f.getCameraImage(L);re.sourceTexture=q}}}}for(let Pe=0;Pe<A.length;Pe++){let He=R[Pe],$e=A[Pe];He!==null&&$e!==void 0&&$e.update(He,Fe,l||a)}Ee&&Ee(_e,Fe),Fe.detectedPlanes&&n.dispatchEvent({type:"planesdetected",data:Fe}),M=null}),this.setAnimationLoop=function(_e){Ee=_e},this.dispose=function(){}}},zs=new Bn,Lv=new at;function Dv(r,e){function t(i,s){i.matrixAutoUpdate===!0&&i.updateMatrix(),s.value.copy(i.matrix)}function n(i,s){i.opacity.value=s.opacity,s.color&&i.diffuse.value.copy(s.color),s.emissive&&i.emissive.value.copy(s.emissive).multiplyScalar(s.emissiveIntensity),s.map&&(i.map.value=s.map,t(s.map,i.mapTransform)),s.alphaMap&&(i.alphaMap.value=s.alphaMap,t(s.alphaMap,i.alphaMapTransform)),s.bumpMap&&(i.bumpMap.value=s.bumpMap,t(s.bumpMap,i.bumpMapTransform),i.bumpScale.value=s.bumpScale,s.side===ui&&(i.bumpScale.value*=-1)),s.normalMap&&(i.normalMap.value=s.normalMap,t(s.normalMap,i.normalMapTransform),i.normalScale.value.copy(s.normalScale),s.side===ui&&i.normalScale.value.negate()),s.displacementMap&&(i.displacementMap.value=s.displacementMap,t(s.displacementMap,i.displacementMapTransform),i.displacementScale.value=s.displacementScale,i.displacementBias.value=s.displacementBias),s.emissiveMap&&(i.emissiveMap.value=s.emissiveMap,t(s.emissiveMap,i.emissiveMapTransform)),s.specularMap&&(i.specularMap.value=s.specularMap,t(s.specularMap,i.specularMapTransform)),s.alphaTest>0&&(i.alphaTest.value=s.alphaTest);let a=e.get(s),o=a.envMap,h=a.envMapRotation;o&&(i.envMap.value=o,zs.copy(h),zs.x*=-1,zs.y*=-1,zs.z*=-1,o.isCubeTexture&&o.isRenderTargetTexture===!1&&(zs.y*=-1,zs.z*=-1),i.envMapRotation.value.setFromMatrix4(Lv.makeRotationFromEuler(zs)),i.flipEnvMap.value=o.isCubeTexture&&o.isRenderTargetTexture===!1?-1:1,i.reflectivity.value=s.reflectivity,i.ior.value=s.ior,i.refractionRatio.value=s.refractionRatio),s.lightMap&&(i.lightMap.value=s.lightMap,i.lightMapIntensity.value=s.lightMapIntensity,t(s.lightMap,i.lightMapTransform)),s.aoMap&&(i.aoMap.value=s.aoMap,i.aoMapIntensity.value=s.aoMapIntensity,t(s.aoMap,i.aoMapTransform))}return{refreshFogUniforms:function(i,s){s.color.getRGB(i.fogColor.value,fp(r)),s.isFog?(i.fogNear.value=s.near,i.fogFar.value=s.far):s.isFogExp2&&(i.fogDensity.value=s.density)},refreshMaterialUniforms:function(i,s,a,o,h){s.isMeshBasicMaterial?n(i,s):s.isMeshLambertMaterial?(n(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshToonMaterial?(n(i,s),function(l,d){d.gradientMap&&(l.gradientMap.value=d.gradientMap)}(i,s)):s.isMeshPhongMaterial?(n(i,s),function(l,d){l.specular.value.copy(d.specular),l.shininess.value=Math.max(d.shininess,1e-4)}(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshStandardMaterial?(n(i,s),function(l,d){l.metalness.value=d.metalness,d.metalnessMap&&(l.metalnessMap.value=d.metalnessMap,t(d.metalnessMap,l.metalnessMapTransform)),l.roughness.value=d.roughness,d.roughnessMap&&(l.roughnessMap.value=d.roughnessMap,t(d.roughnessMap,l.roughnessMapTransform)),d.envMap&&(l.envMapIntensity.value=d.envMapIntensity)}(i,s),s.isMeshPhysicalMaterial&&function(l,d,f){l.ior.value=d.ior,d.sheen>0&&(l.sheenColor.value.copy(d.sheenColor).multiplyScalar(d.sheen),l.sheenRoughness.value=d.sheenRoughness,d.sheenColorMap&&(l.sheenColorMap.value=d.sheenColorMap,t(d.sheenColorMap,l.sheenColorMapTransform)),d.sheenRoughnessMap&&(l.sheenRoughnessMap.value=d.sheenRoughnessMap,t(d.sheenRoughnessMap,l.sheenRoughnessMapTransform))),d.clearcoat>0&&(l.clearcoat.value=d.clearcoat,l.clearcoatRoughness.value=d.clearcoatRoughness,d.clearcoatMap&&(l.clearcoatMap.value=d.clearcoatMap,t(d.clearcoatMap,l.clearcoatMapTransform)),d.clearcoatRoughnessMap&&(l.clearcoatRoughnessMap.value=d.clearcoatRoughnessMap,t(d.clearcoatRoughnessMap,l.clearcoatRoughnessMapTransform)),d.clearcoatNormalMap&&(l.clearcoatNormalMap.value=d.clearcoatNormalMap,t(d.clearcoatNormalMap,l.clearcoatNormalMapTransform),l.clearcoatNormalScale.value.copy(d.clearcoatNormalScale),d.side===ui&&l.clearcoatNormalScale.value.negate())),d.dispersion>0&&(l.dispersion.value=d.dispersion),d.iridescence>0&&(l.iridescence.value=d.iridescence,l.iridescenceIOR.value=d.iridescenceIOR,l.iridescenceThicknessMinimum.value=d.iridescenceThicknessRange[0],l.iridescenceThicknessMaximum.value=d.iridescenceThicknessRange[1],d.iridescenceMap&&(l.iridescenceMap.value=d.iridescenceMap,t(d.iridescenceMap,l.iridescenceMapTransform)),d.iridescenceThicknessMap&&(l.iridescenceThicknessMap.value=d.iridescenceThicknessMap,t(d.iridescenceThicknessMap,l.iridescenceThicknessMapTransform))),d.transmission>0&&(l.transmission.value=d.transmission,l.transmissionSamplerMap.value=f.texture,l.transmissionSamplerSize.value.set(f.width,f.height),d.transmissionMap&&(l.transmissionMap.value=d.transmissionMap,t(d.transmissionMap,l.transmissionMapTransform)),l.thickness.value=d.thickness,d.thicknessMap&&(l.thicknessMap.value=d.thicknessMap,t(d.thicknessMap,l.thicknessMapTransform)),l.attenuationDistance.value=d.attenuationDistance,l.attenuationColor.value.copy(d.attenuationColor)),d.anisotropy>0&&(l.anisotropyVector.value.set(d.anisotropy*Math.cos(d.anisotropyRotation),d.anisotropy*Math.sin(d.anisotropyRotation)),d.anisotropyMap&&(l.anisotropyMap.value=d.anisotropyMap,t(d.anisotropyMap,l.anisotropyMapTransform))),l.specularIntensity.value=d.specularIntensity,l.specularColor.value.copy(d.specularColor),d.specularColorMap&&(l.specularColorMap.value=d.specularColorMap,t(d.specularColorMap,l.specularColorMapTransform)),d.specularIntensityMap&&(l.specularIntensityMap.value=d.specularIntensityMap,t(d.specularIntensityMap,l.specularIntensityMapTransform))}(i,s,h)):s.isMeshMatcapMaterial?(n(i,s),function(l,d){d.matcap&&(l.matcap.value=d.matcap)}(i,s)):s.isMeshDepthMaterial?n(i,s):s.isMeshDistanceMaterial?(n(i,s),function(l,d){let f=e.get(d).light;l.referencePosition.value.setFromMatrixPosition(f.matrixWorld),l.nearDistance.value=f.shadow.camera.near,l.farDistance.value=f.shadow.camera.far}(i,s)):s.isMeshNormalMaterial?n(i,s):s.isLineBasicMaterial?(function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform))}(i,s),s.isLineDashedMaterial&&function(l,d){l.dashSize.value=d.dashSize,l.totalSize.value=d.dashSize+d.gapSize,l.scale.value=d.scale}(i,s)):s.isPointsMaterial?function(l,d,f,v){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.size.value=d.size*f,l.scale.value=.5*v,d.map&&(l.map.value=d.map,t(d.map,l.uvTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s,a,o):s.isSpriteMaterial?function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.rotation.value=d.rotation,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s):s.isShadowMaterial?(i.color.value.copy(s.color),i.opacity.value=s.opacity):s.isShaderMaterial&&(s.uniformsNeedUpdate=!1)}}}function Uv(r,e,t,n){let i={},s={},a=[],o=r.getParameter(r.MAX_UNIFORM_BUFFER_BINDINGS);function h(f,v,g,M){let _=f.value,u=v+"_"+g;if(M[u]===void 0)return M[u]=typeof _=="number"||typeof _=="boolean"?_:_.clone(),!0;{let m=M[u];if(typeof _=="number"||typeof _=="boolean"){if(m!==_)return M[u]=_,!0}else if(m.equals(_)===!1)return m.copy(_),!0}return!1}function l(f){let v={boundary:0,storage:0};return typeof f=="number"||typeof f=="boolean"?(v.boundary=4,v.storage=4):f.isVector2?(v.boundary=8,v.storage=8):f.isVector3||f.isColor?(v.boundary=16,v.storage=12):f.isVector4?(v.boundary=16,v.storage=16):f.isMatrix3?(v.boundary=48,v.storage=48):f.isMatrix4?(v.boundary=64,v.storage=64):f.isTexture?pt("WebGLRenderer: Texture samplers can not be part of an uniforms group."):pt("WebGLRenderer: Unsupported uniform value type.",f),v}function d(f){let v=f.target;v.removeEventListener("dispose",d);let g=a.indexOf(v.__bindingPointIndex);a.splice(g,1),r.deleteBuffer(i[v.id]),delete i[v.id],delete s[v.id]}return{bind:function(f,v){let g=v.program;n.uniformBlockBinding(f,g)},update:function(f,v){let g=i[f.id];g===void 0&&(function(u){let m=u.uniforms,x=0,S=16;for(let A=0,R=m.length;A<R;A++){let O=Array.isArray(m[A])?m[A]:[m[A]];for(let H=0,U=O.length;H<U;H++){let j=O[H],J=Array.isArray(j.value)?j.value:[j.value];for(let Q=0,$=J.length;Q<$;Q++){let ie=l(J[Q]),ae=x%S,he=ae%ie.boundary,ne=ae+he;x+=he,ne!==0&&S-ne<ie.storage&&(x+=S-ne),j.__data=new Float32Array(ie.storage/Float32Array.BYTES_PER_ELEMENT),j.__offset=x,x+=ie.storage}}}let w=x%S;w>0&&(x+=S-w),u.__size=x,u.__cache={}}(f),g=function(u){let m=function(){for(let A=0;A<o;A++)if(a.indexOf(A)===-1)return a.push(A),A;return _t("WebGLRenderer: Maximum number of simultaneously usable uniforms groups reached."),0}();u.__bindingPointIndex=m;let x=r.createBuffer(),S=u.__size,w=u.usage;return r.bindBuffer(r.UNIFORM_BUFFER,x),r.bufferData(r.UNIFORM_BUFFER,S,w),r.bindBuffer(r.UNIFORM_BUFFER,null),r.bindBufferBase(r.UNIFORM_BUFFER,m,x),x}(f),i[f.id]=g,f.addEventListener("dispose",d));let M=v.program;n.updateUBOMapping(f,M);let _=e.render.frame;s[f.id]!==_&&(function(u){let m=i[u.id],x=u.uniforms,S=u.__cache;r.bindBuffer(r.UNIFORM_BUFFER,m);for(let w=0,A=x.length;w<A;w++){let R=Array.isArray(x[w])?x[w]:[x[w]];for(let O=0,H=R.length;O<H;O++){let U=R[O];if(h(U,w,O,S)===!0){let j=U.__offset,J=Array.isArray(U.value)?U.value:[U.value],Q=0;for(let $=0;$<J.length;$++){let ie=J[$],ae=l(ie);typeof ie=="number"||typeof ie=="boolean"?(U.__data[0]=ie,r.bufferSubData(r.UNIFORM_BUFFER,j+Q,U.__data)):ie.isMatrix3?(U.__data[0]=ie.elements[0],U.__data[1]=ie.elements[1],U.__data[2]=ie.elements[2],U.__data[3]=0,U.__data[4]=ie.elements[3],U.__data[5]=ie.elements[4],U.__data[6]=ie.elements[5],U.__data[7]=0,U.__data[8]=ie.elements[6],U.__data[9]=ie.elements[7],U.__data[10]=ie.elements[8],U.__data[11]=0):(ie.toArray(U.__data,Q),Q+=ae.storage/Float32Array.BYTES_PER_ELEMENT)}r.bufferSubData(r.UNIFORM_BUFFER,j,U.__data)}}}r.bindBuffer(r.UNIFORM_BUFFER,null)}(f),s[f.id]=_)},dispose:function(){for(let f in i)r.deleteBuffer(i[f]);a=[],i={},s={}}}}var Nv=new Uint16Array([12469,15057,12620,14925,13266,14620,13807,14376,14323,13990,14545,13625,14713,13328,14840,12882,14931,12528,14996,12233,15039,11829,15066,11525,15080,11295,15085,10976,15082,10705,15073,10495,13880,14564,13898,14542,13977,14430,14158,14124,14393,13732,14556,13410,14702,12996,14814,12596,14891,12291,14937,11834,14957,11489,14958,11194,14943,10803,14921,10506,14893,10278,14858,9960,14484,14039,14487,14025,14499,13941,14524,13740,14574,13468,14654,13106,14743,12678,14818,12344,14867,11893,14889,11509,14893,11180,14881,10751,14852,10428,14812,10128,14765,9754,14712,9466,14764,13480,14764,13475,14766,13440,14766,13347,14769,13070,14786,12713,14816,12387,14844,11957,14860,11549,14868,11215,14855,10751,14825,10403,14782,10044,14729,9651,14666,9352,14599,9029,14967,12835,14966,12831,14963,12804,14954,12723,14936,12564,14917,12347,14900,11958,14886,11569,14878,11247,14859,10765,14828,10401,14784,10011,14727,9600,14660,9289,14586,8893,14508,8533,15111,12234,15110,12234,15104,12216,15092,12156,15067,12010,15028,11776,14981,11500,14942,11205,14902,10752,14861,10393,14812,9991,14752,9570,14682,9252,14603,8808,14519,8445,14431,8145,15209,11449,15208,11451,15202,11451,15190,11438,15163,11384,15117,11274,15055,10979,14994,10648,14932,10343,14871,9936,14803,9532,14729,9218,14645,8742,14556,8381,14461,8020,14365,7603,15273,10603,15272,10607,15267,10619,15256,10631,15231,10614,15182,10535,15118,10389,15042,10167,14963,9787,14883,9447,14800,9115,14710,8665,14615,8318,14514,7911,14411,7507,14279,7198,15314,9675,15313,9683,15309,9712,15298,9759,15277,9797,15229,9773,15166,9668,15084,9487,14995,9274,14898,8910,14800,8539,14697,8234,14590,7790,14479,7409,14367,7067,14178,6621,15337,8619,15337,8631,15333,8677,15325,8769,15305,8871,15264,8940,15202,8909,15119,8775,15022,8565,14916,8328,14804,8009,14688,7614,14569,7287,14448,6888,14321,6483,14088,6171,15350,7402,15350,7419,15347,7480,15340,7613,15322,7804,15287,7973,15229,8057,15148,8012,15046,7846,14933,7611,14810,7357,14682,7069,14552,6656,14421,6316,14251,5948,14007,5528,15356,5942,15356,5977,15353,6119,15348,6294,15332,6551,15302,6824,15249,7044,15171,7122,15070,7050,14949,6861,14818,6611,14679,6349,14538,6067,14398,5651,14189,5311,13935,4958,15359,4123,15359,4153,15356,4296,15353,4646,15338,5160,15311,5508,15263,5829,15188,6042,15088,6094,14966,6001,14826,5796,14678,5543,14527,5287,14377,4985,14133,4586,13869,4257,15360,1563,15360,1642,15358,2076,15354,2636,15341,3350,15317,4019,15273,4429,15203,4732,15105,4911,14981,4932,14836,4818,14679,4621,14517,4386,14359,4156,14083,3795,13808,3437,15360,122,15360,137,15358,285,15355,636,15344,1274,15322,2177,15281,2765,15215,3223,15120,3451,14995,3569,14846,3567,14681,3466,14511,3305,14344,3121,14037,2800,13753,2467,15360,0,15360,1,15359,21,15355,89,15346,253,15325,479,15287,796,15225,1148,15133,1492,15008,1749,14856,1882,14685,1886,14506,1783,14324,1608,13996,1398,13702,1183]),lr=null,Va=class{constructor(e={}){let{canvas:t=Xm(),context:n=null,depth:i=!0,stencil:s=!1,alpha:a=!1,antialias:o=!1,premultipliedAlpha:h=!0,preserveDrawingBuffer:l=!1,powerPreference:d="default",failIfMajorPerformanceCaveat:f=!1,reversedDepthBuffer:v=!1,outputBufferType:g=Ti}=e,M;if(this.isWebGLRenderer=!0,n!==null){if(typeof WebGLRenderingContext<"u"&&n instanceof WebGLRenderingContext)throw new Error("THREE.WebGLRenderer: WebGL 1 is not supported since r163.");M=n.getContextAttributes().alpha}else M=a;let _=g,u=new Set([Ld,Id,Th]),m=new Set([Ti,qi,Oa,Ba,bh,Sh]),x=new Uint32Array(4),S=new Int32Array(4),w=null,A=null,R=[],O=[],H=null;this.domElement=t,this.debug={checkShaderErrors:!0,onShaderError:null},this.autoClear=!0,this.autoClearColor=!0,this.autoClearDepth=!0,this.autoClearStencil=!0,this.sortObjects=!0,this.clippingPlanes=[],this.localClippingEnabled=!1,this.toneMapping=Xi,this.toneMappingExposure=1,this.transmissionResolutionScale=1;let U=this,j=!1;this._outputColorSpace=wn;let J=0,Q=0,$=null,ie=-1,ae=null,he=new sn,ne=new sn,de=null,ye=new Ze(0),ke=0,Ee=t.width,Me=t.height,_e=1,Fe=null,Pe=null,He=new sn(0,0,Ee,Me),$e=new sn(0,0,Ee,Me),D=!1,L=new $r,re=!1,q=!1,C=new at,z=new P,ee=new sn,te={background:null,fog:null,environment:null,overrideMaterial:null,isScene:!0},be=!1;function xe(){return $===null?_e:1}let pe,Ie,we,Ae,Ce,De,Qe,ft,Ot,St,Ye,I,fe,X,W,Y,Z,le,K,Ue,Ne,ve,me,G=n;function Bt(F,ce){return t.getContext(F,ce)}try{let F={alpha:!0,depth:i,stencil:s,antialias:o,premultipliedAlpha:h,preserveDrawingBuffer:l,powerPreference:d,failIfMajorPerformanceCaveat:f};if("setAttribute"in t&&t.setAttribute("data-engine",`three.js r${Sc}`),t.addEventListener("webglcontextlost",En,!1),t.addEventListener("webglcontextrestored",_n,!1),t.addEventListener("webglcontextcreationerror",Xe,!1),G===null){let ce="webgl2";if(G=Bt(ce,F),G===null)throw Bt(ce)?new Error("Error creating WebGL context with your selected attributes."):new Error("Error creating WebGL context.")}}catch(F){throw _t("WebGLRenderer: "+F.message),F}function gn(){pe=new l1(G),pe.init(),Ne=new Iv(G,pe),Ie=new r1(G,pe,e,Ne),we=new Rv(G,pe),Ie.reversedDepthBuffer&&v&&we.buffers.depth.setReversed(!0),Ae=new u1(G),Ce=new _v,De=new Pv(G,pe,we,Ce,Ie,Ne,Ae),Qe=new o1(U),ft=new Qg(G),ve=new n1(G,ft),Ot=new c1(G,ft,Ae,ve),St=new p1(G,Ot,ft,ve,Ae),le=new d1(G,Ie,De),W=new s1(Ce),Ye=new vv(U,Qe,pe,Ie,ve,W),I=new Dv(U,Ce),fe=new yv,X=new Tv(pe),Z=new t1(U,Qe,we,St,M,h),Y=new Cv(U,St,Ie),me=new Uv(G,Ae,Ie,we),K=new i1(G,pe,Ae),Ue=new h1(G,pe,Ae),Ae.programs=Ye.programs,U.capabilities=Ie,U.extensions=pe,U.properties=Ce,U.renderLists=fe,U.shadowMap=Y,U.state=we,U.info=Ae}gn(),_!==Ti&&(H=new m1(_,t.width,t.height,i,s));let qt=new Ip(U,G);function En(F){F.preventDefault(),dp("WebGLRenderer: Context Lost."),j=!0}function _n(){dp("WebGLRenderer: Context Restored."),j=!1;let F=Ae.autoReset,ce=Y.enabled,Se=Y.autoUpdate,Re=Y.needsUpdate,Te=Y.type;gn(),Ae.autoReset=F,Y.enabled=ce,Y.autoUpdate=Se,Y.needsUpdate=Re,Y.type=Te}function Xe(F){_t("WebGLRenderer: A WebGL context could not be created. Reason: ",F.statusMessage)}function Je(F){let ce=F.target;ce.removeEventListener("dispose",Je),function(Se){(function(Re){let Te=Ce.get(Re).programs;Te!==void 0&&(Te.forEach(function(ze){Ye.releaseProgram(ze)}),Re.isShaderMaterial&&Ye.releaseShaderCache(Re))})(Se),Ce.remove(Se)}(ce)}function ue(F,ce,Se){F.transparent===!0&&F.side===Ei&&F.forceSinglePass===!1?(F.side=ui,F.needsUpdate=!0,Jt(F,ce,Se),F.side=Ua,F.needsUpdate=!0,Jt(F,ce,Se),F.side=Ei):Jt(F,ce,Se)}this.xr=qt,this.getContext=function(){return G},this.getContextAttributes=function(){return G.getContextAttributes()},this.forceContextLoss=function(){let F=pe.get("WEBGL_lose_context");F&&F.loseContext()},this.forceContextRestore=function(){let F=pe.get("WEBGL_lose_context");F&&F.restoreContext()},this.getPixelRatio=function(){return _e},this.setPixelRatio=function(F){F!==void 0&&(_e=F,this.setSize(Ee,Me,!1))},this.getSize=function(F){return F.set(Ee,Me)},this.setSize=function(F,ce,Se=!0){qt.isPresenting?pt("WebGLRenderer: Can't change size while VR device is presenting."):(Ee=F,Me=ce,t.width=Math.floor(F*_e),t.height=Math.floor(ce*_e),Se===!0&&(t.style.width=F+"px",t.style.height=ce+"px"),H!==null&&H.setSize(t.width,t.height),this.setViewport(0,0,F,ce))},this.getDrawingBufferSize=function(F){return F.set(Ee*_e,Me*_e).floor()},this.setDrawingBufferSize=function(F,ce,Se){Ee=F,Me=ce,_e=Se,t.width=Math.floor(F*Se),t.height=Math.floor(ce*Se),this.setViewport(0,0,F,ce)},this.setEffects=function(F){if(_!==Ti){if(F){for(let ce=0;ce<F.length;ce++)if(F[ce].isOutputPass===!0){console.warn("THREE.WebGLRenderer: OutputPass is not needed in setEffects(). Tone mapping and color space conversion are applied automatically.");break}}H.setEffects(F||[])}else console.error("THREE.WebGLRenderer: setEffects() requires outputBufferType set to HalfFloatType or FloatType.")},this.getCurrentViewport=function(F){return F.copy(he)},this.getViewport=function(F){return F.copy(He)},this.setViewport=function(F,ce,Se,Re){F.isVector4?He.set(F.x,F.y,F.z,F.w):He.set(F,ce,Se,Re),we.viewport(he.copy(He).multiplyScalar(_e).round())},this.getScissor=function(F){return F.copy($e)},this.setScissor=function(F,ce,Se,Re){F.isVector4?$e.set(F.x,F.y,F.z,F.w):$e.set(F,ce,Se,Re),we.scissor(ne.copy($e).multiplyScalar(_e).round())},this.getScissorTest=function(){return D},this.setScissorTest=function(F){we.setScissorTest(D=F)},this.setOpaqueSort=function(F){Fe=F},this.setTransparentSort=function(F){Pe=F},this.getClearColor=function(F){return F.copy(Z.getClearColor())},this.setClearColor=function(){Z.setClearColor(...arguments)},this.getClearAlpha=function(){return Z.getClearAlpha()},this.setClearAlpha=function(){Z.setClearAlpha(...arguments)},this.clear=function(F=!0,ce=!0,Se=!0){let Re=0;if(F){let Te=!1;if($!==null){let ze=$.texture.format;Te=u.has(ze)}if(Te){let ze=$.texture.type,qe=m.has(ze),et=Z.getClearColor(),nt=Z.getClearAlpha(),ct=et.r,Tt=et.g,Rt=et.b;qe?(x[0]=ct,x[1]=Tt,x[2]=Rt,x[3]=nt,G.clearBufferuiv(G.COLOR,0,x)):(S[0]=ct,S[1]=Tt,S[2]=Rt,S[3]=nt,G.clearBufferiv(G.COLOR,0,S))}else Re|=G.COLOR_BUFFER_BIT}ce&&(Re|=G.DEPTH_BUFFER_BIT),Se&&(Re|=G.STENCIL_BUFFER_BIT,this.state.buffers.stencil.setMask(4294967295)),Re!==0&&G.clear(Re)},this.clearColor=function(){this.clear(!0,!1,!1)},this.clearDepth=function(){this.clear(!1,!0,!1)},this.clearStencil=function(){this.clear(!1,!1,!0)},this.dispose=function(){t.removeEventListener("webglcontextlost",En,!1),t.removeEventListener("webglcontextrestored",_n,!1),t.removeEventListener("webglcontextcreationerror",Xe,!1),Z.dispose(),fe.dispose(),X.dispose(),Ce.dispose(),Qe.dispose(),St.dispose(),ve.dispose(),me.dispose(),Ye.dispose(),qt.dispose(),qt.removeEventListener("sessionstart",rt),qt.removeEventListener("sessionend",mt),Le.stop()},this.renderBufferDirect=function(F,ce,Se,Re,Te,ze){ce===null&&(ce=te);let qe=Te.isMesh&&Te.matrixWorld.determinant()<0,et=function(Ut,tn,on,ht,xt){tn.isScene!==!0&&(tn=te),De.resetTextureUnits();let $t=tn.fog,Yt=ht.isMeshStandardMaterial||ht.isMeshLambertMaterial||ht.isMeshPhongMaterial?tn.environment:null,Bi=$===null?U.outputColorSpace:$.isXRRenderTarget===!0?$.texture.colorSpace:bs,cs=ht.isMeshStandardMaterial||ht.isMeshLambertMaterial&&!ht.envMap||ht.isMeshPhongMaterial&&!ht.envMap,dn=Qe.get(ht.envMap||Yt,cs),Zi=ht.vertexColors===!0&&!!on.attributes.color&&on.attributes.color.itemSize===4,Ai=!!on.attributes.tangent&&(!!ht.normalMap||ht.anisotropy>0),ks=!!on.morphAttributes.position,fn=!!on.morphAttributes.normal,qa=!!on.morphAttributes.color,Hs=Xi;ht.toneMapped&&($!==null&&$.isXRRenderTarget!==!0||(Hs=U.toneMapping));let hr=on.morphAttributes.position||on.morphAttributes.normal||on.morphAttributes.color,Fr=hr!==void 0?hr.length:0,gt=Ce.get(ht),li=A.state.lights;if(re===!0&&(q===!0||Ut!==ae)){let $n=Ut===ae&&ht.id===ie;W.setState(ht,Ut,$n)}let Gn=!1;ht.version===gt.__version?gt.needsLights&&gt.lightsStateVersion!==li.state.version||gt.outputColorSpace!==Bi||xt.isBatchedMesh&&gt.batching===!1?Gn=!0:xt.isBatchedMesh||gt.batching!==!0?xt.isBatchedMesh&&gt.batchingColor===!0&&xt.colorTexture===null||xt.isBatchedMesh&&gt.batchingColor===!1&&xt.colorTexture!==null||xt.isInstancedMesh&&gt.instancing===!1?Gn=!0:xt.isInstancedMesh||gt.instancing!==!0?xt.isSkinnedMesh&&gt.skinning===!1?Gn=!0:xt.isSkinnedMesh||gt.skinning!==!0?xt.isInstancedMesh&&gt.instancingColor===!0&&xt.instanceColor===null||xt.isInstancedMesh&&gt.instancingColor===!1&&xt.instanceColor!==null||xt.isInstancedMesh&&gt.instancingMorph===!0&&xt.morphTexture===null||xt.isInstancedMesh&&gt.instancingMorph===!1&&xt.morphTexture!==null||gt.envMap!==dn||ht.fog===!0&&gt.fog!==$t?Gn=!0:gt.numClippingPlanes===void 0||gt.numClippingPlanes===W.numPlanes&&gt.numIntersection===W.numIntersection?(gt.vertexAlphas!==Zi||gt.vertexTangents!==Ai||gt.morphTargets!==ks||gt.morphNormals!==fn||gt.morphColors!==qa||gt.toneMapping!==Hs||gt.morphTargetsCount!==Fr)&&(Gn=!0):Gn=!0:Gn=!0:Gn=!0:Gn=!0:(Gn=!0,gt.__version=ht.version);let ci=gt.currentProgram;Gn===!0&&(ci=Jt(ht,tn,xt));let Ya=!1,zi=!1,Vs=!1,ln=ci.getUniforms(),cn=gt.uniforms;if(we.useProgram(ci.program)&&(Ya=!0,zi=!0,Vs=!0),ht.id!==ie&&(ie=ht.id,zi=!0),Ya||ae!==Ut){we.buffers.depth.getReversed()&&Ut.reversedDepth!==!0&&(Ut._reversedDepth=!0,Ut.updateProjectionMatrix()),ln.setValue(G,"projectionMatrix",Ut.projectionMatrix),ln.setValue(G,"viewMatrix",Ut.matrixWorldInverse);let $n=ln.map.cameraPosition;$n!==void 0&&$n.setValue(G,z.setFromMatrixPosition(Ut.matrixWorld)),Ie.logarithmicDepthBuffer&&ln.setValue(G,"logDepthBufFC",2/(Math.log(Ut.far+1)/Math.LN2)),(ht.isMeshPhongMaterial||ht.isMeshToonMaterial||ht.isMeshLambertMaterial||ht.isMeshBasicMaterial||ht.isMeshStandardMaterial||ht.isShaderMaterial)&&ln.setValue(G,"isOrthographic",Ut.isOrthographicCamera===!0),ae!==Ut&&(ae=Ut,zi=!0,Vs=!0)}if(gt.needsLights&&(li.state.directionalShadowMap.length>0&&ln.setValue(G,"directionalShadowMap",li.state.directionalShadowMap,De),li.state.spotShadowMap.length>0&&ln.setValue(G,"spotShadowMap",li.state.spotShadowMap,De),li.state.pointShadowMap.length>0&&ln.setValue(G,"pointShadowMap",li.state.pointShadowMap,De)),xt.isSkinnedMesh){ln.setOptional(G,xt,"bindMatrix"),ln.setOptional(G,xt,"bindMatrixInverse");let $n=xt.skeleton;$n&&($n.boneTexture===null&&$n.computeBoneTexture(),ln.setValue(G,"boneTexture",$n.boneTexture,De))}xt.isBatchedMesh&&(ln.setOptional(G,xt,"batchingTexture"),ln.setValue(G,"batchingTexture",xt._matricesTexture,De),ln.setOptional(G,xt,"batchingIdTexture"),ln.setValue(G,"batchingIdTexture",xt._indirectTexture,De),ln.setOptional(G,xt,"batchingColorTexture"),xt._colorsTexture!==null&&ln.setValue(G,"batchingColorTexture",xt._colorsTexture,De));let Ci=on.morphAttributes;Ci.position===void 0&&Ci.normal===void 0&&Ci.color===void 0||le.update(xt,on,ci),(zi||gt.receiveShadow!==xt.receiveShadow)&&(gt.receiveShadow=xt.receiveShadow,ln.setValue(G,"receiveShadow",xt.receiveShadow)),(ht.isMeshStandardMaterial||ht.isMeshLambertMaterial||ht.isMeshPhongMaterial)&&ht.envMap===null&&tn.environment!==null&&(cn.envMapIntensity.value=tn.environmentIntensity),cn.dfgLUT!==void 0&&(cn.dfgLUT.value=(lr===null&&(lr=new zo(Nv,16,16,za,Oi),lr.name="DFG_LUT",lr.minFilter=Jn,lr.magFilter=Jn,lr.wrapS=Kr,lr.wrapT=Kr,lr.generateMipmaps=!1,lr.needsUpdate=!0),lr)),zi&&(ln.setValue(G,"toneMappingExposure",U.toneMappingExposure),gt.needsLights&&(pi=Vs,(Wn=cn).ambientLightColor.needsUpdate=pi,Wn.lightProbe.needsUpdate=pi,Wn.directionalLights.needsUpdate=pi,Wn.directionalLightShadows.needsUpdate=pi,Wn.pointLights.needsUpdate=pi,Wn.pointLightShadows.needsUpdate=pi,Wn.spotLights.needsUpdate=pi,Wn.spotLightShadows.needsUpdate=pi,Wn.rectAreaLights.needsUpdate=pi,Wn.hemisphereLights.needsUpdate=pi),$t&&ht.fog===!0&&I.refreshFogUniforms(cn,$t),I.refreshMaterialUniforms(cn,ht,_e,Me,A.state.transmissionRenderTarget[Ut.id]),Ha.upload(G,T(gt),cn,De));var Wn,pi;if(ht.isShaderMaterial&&ht.uniformsNeedUpdate===!0&&(Ha.upload(G,T(gt),cn,De),ht.uniformsNeedUpdate=!1),ht.isSpriteMaterial&&ln.setValue(G,"center",xt.center),ln.setValue(G,"modelViewMatrix",xt.modelViewMatrix),ln.setValue(G,"normalMatrix",xt.normalMatrix),ln.setValue(G,"modelMatrix",xt.matrixWorld),ht.isShaderMaterial||ht.isRawShaderMaterial){let $n=ht.uniformsGroups;for(let hs=0,Nn=$n.length;hs<Nn;hs++){let Za=$n[hs];me.update(Za,ci),me.bind(Za,ci)}}return ci}(F,ce,Se,Re,Te);we.setMaterial(Re,qe);let nt=Se.index,ct=1;if(Re.wireframe===!0){if(nt=Ot.getWireframeAttribute(Se),nt===void 0)return;ct=2}let Tt=Se.drawRange,Rt=Se.attributes.position,lt=Tt.start*ct,zt=(Tt.start+Tt.count)*ct;ze!==null&&(lt=Math.max(lt,ze.start*ct),zt=Math.min(zt,(ze.start+ze.count)*ct)),nt!==null?(lt=Math.max(lt,0),zt=Math.min(zt,nt.count)):Rt!=null&&(lt=Math.max(lt,0),zt=Math.min(zt,Rt.count));let pn=zt-lt;if(pn<0||pn===1/0)return;let Dt;ve.setup(Te,Re,et,Se,nt);let At=K;if(nt!==null&&(Dt=ft.get(nt),At=Ue,At.setIndex(Dt)),Te.isMesh)Re.wireframe===!0?(we.setLineWidth(Re.wireframeLinewidth*xe()),At.setMode(G.LINES)):At.setMode(G.TRIANGLES);else if(Te.isLine){let Ut=Re.linewidth;Ut===void 0&&(Ut=1),we.setLineWidth(Ut*xe()),Te.isLineSegments?At.setMode(G.LINES):Te.isLineLoop?At.setMode(G.LINE_LOOP):At.setMode(G.LINE_STRIP)}else Te.isPoints?At.setMode(G.POINTS):Te.isSprite&&At.setMode(G.TRIANGLES);if(Te.isBatchedMesh)if(Te._multiDrawInstances!==null)Uo("WebGLRenderer: renderMultiDrawInstances has been deprecated and will be removed in r184. Append to renderMultiDraw arguments and use indirection."),At.renderMultiDrawInstances(Te._multiDrawStarts,Te._multiDrawCounts,Te._multiDrawCount,Te._multiDrawInstances);else if(pe.get("WEBGL_multi_draw"))At.renderMultiDraw(Te._multiDrawStarts,Te._multiDrawCounts,Te._multiDrawCount);else{let Ut=Te._multiDrawStarts,tn=Te._multiDrawCounts,on=Te._multiDrawCount,ht=nt?ft.get(nt).bytesPerElement:1,xt=Ce.get(Re).currentProgram.getUniforms();for(let $t=0;$t<on;$t++)xt.setValue(G,"_gl_DrawID",$t),At.render(Ut[$t]/ht,tn[$t])}else if(Te.isInstancedMesh)At.renderInstances(lt,pn,Te.count);else if(Se.isInstancedBufferGeometry){let Ut=Se._maxInstanceCount!==void 0?Se._maxInstanceCount:1/0,tn=Math.min(Se.instanceCount,Ut);At.renderInstances(lt,pn,tn)}else At.render(lt,pn)},this.compile=function(F,ce,Se=null){Se===null&&(Se=F),A=X.get(Se),A.init(ce),O.push(A),Se.traverseVisible(function(Te){Te.isLight&&Te.layers.test(ce.layers)&&(A.pushLight(Te),Te.castShadow&&A.pushShadow(Te))}),F!==Se&&F.traverseVisible(function(Te){Te.isLight&&Te.layers.test(ce.layers)&&(A.pushLight(Te),Te.castShadow&&A.pushShadow(Te))}),A.setupLights();let Re=new Set;return F.traverse(function(Te){if(!(Te.isMesh||Te.isPoints||Te.isLine||Te.isSprite))return;let ze=Te.material;if(ze)if(Array.isArray(ze))for(let qe=0;qe<ze.length;qe++){let et=ze[qe];ue(et,Se,Te),Re.add(et)}else ue(ze,Se,Te),Re.add(ze)}),A=O.pop(),Re},this.compileAsync=function(F,ce,Se=null){let Re=this.compile(F,ce,Se);return new Promise(Te=>{function ze(){Re.forEach(function(qe){Ce.get(qe).currentProgram.isReady()&&Re.delete(qe)}),Re.size!==0?setTimeout(ze,10):Te(F)}pe.get("KHR_parallel_shader_compile")!==null?ze():setTimeout(ze,10)})};let Ve=null;function rt(){Le.stop()}function mt(){Le.start()}let Le=new E0;function Ke(F,ce,Se,Re){if(F.visible===!1)return;if(F.layers.test(ce.layers)){if(F.isGroup)Se=F.renderOrder;else if(F.isLOD)F.autoUpdate===!0&&F.update(ce);else if(F.isLight)A.pushLight(F),F.castShadow&&A.pushShadow(F);else if(F.isSprite){if(!F.frustumCulled||L.intersectsSprite(F)){Re&&ee.setFromMatrixPosition(F.matrixWorld).applyMatrix4(C);let ze=St.update(F),qe=F.material;qe.visible&&w.push(F,ze,qe,Se,ee.z,null)}}else if((F.isMesh||F.isLine||F.isPoints)&&(!F.frustumCulled||L.intersectsObject(F))){let ze=St.update(F),qe=F.material;if(Re&&(F.boundingSphere!==void 0?(F.boundingSphere===null&&F.computeBoundingSphere(),ee.copy(F.boundingSphere.center)):(ze.boundingSphere===null&&ze.computeBoundingSphere(),ee.copy(ze.boundingSphere.center)),ee.applyMatrix4(F.matrixWorld).applyMatrix4(C)),Array.isArray(qe)){let et=ze.groups;for(let nt=0,ct=et.length;nt<ct;nt++){let Tt=et[nt],Rt=qe[Tt.materialIndex];Rt&&Rt.visible&&w.push(F,ze,Rt,Se,ee.z,Tt)}}else qe.visible&&w.push(F,ze,qe,Se,ee.z,null)}}let Te=F.children;for(let ze=0,qe=Te.length;ze<qe;ze++)Ke(Te[ze],ce,Se,Re)}function st(F,ce,Se,Re){let{opaque:Te,transmissive:ze,transparent:qe}=F;A.setupLightsView(Se),re===!0&&W.setGlobalState(U.clippingPlanes,Se),Re&&we.viewport(he.copy(Re)),Te.length>0&&wt(Te,ce,Se),ze.length>0&&wt(ze,ce,Se),qe.length>0&&wt(qe,ce,Se),we.buffers.depth.setTest(!0),we.buffers.depth.setMask(!0),we.buffers.color.setMask(!0),we.setPolygonOffset(!1)}function jt(F,ce,Se,Re){if((Se.isScene===!0?Se.overrideMaterial:null)!==null)return;if(A.state.transmissionRenderTarget[Re.id]===void 0){let Rt=pe.has("EXT_color_buffer_half_float")||pe.has("EXT_color_buffer_float");A.state.transmissionRenderTarget[Re.id]=new Vn(1,1,{generateMipmaps:!0,type:Rt?Oi:Ti,minFilter:Ds,samples:Ie.samples,stencilBuffer:s,resolveDepthBuffer:!1,resolveStencilBuffer:!1,colorSpace:Gt.workingColorSpace})}let Te=A.state.transmissionRenderTarget[Re.id],ze=Re.viewport||he;Te.setSize(ze.z*U.transmissionResolutionScale,ze.w*U.transmissionResolutionScale);let qe=U.getRenderTarget(),et=U.getActiveCubeFace(),nt=U.getActiveMipmapLevel();U.setRenderTarget(Te),U.getClearColor(ye),ke=U.getClearAlpha(),ke<1&&U.setClearColor(16777215,.5),U.clear(),be&&Z.render(Se);let ct=U.toneMapping;U.toneMapping=Xi;let Tt=Re.viewport;if(Re.viewport!==void 0&&(Re.viewport=void 0),A.setupLightsView(Re),re===!0&&W.setGlobalState(U.clippingPlanes,Re),wt(F,Se,Re),De.updateMultisampleRenderTarget(Te),De.updateRenderTargetMipmap(Te),pe.has("WEBGL_multisampled_render_to_texture")===!1){let Rt=!1;for(let lt=0,zt=ce.length;lt<zt;lt++){let pn=ce[lt],{object:Dt,geometry:At,material:Ut,group:tn}=pn;if(Ut.side===Ei&&Dt.layers.test(Re.layers)){let on=Ut.side;Ut.side=ui,Ut.needsUpdate=!0,Ct(Dt,Se,Re,At,Ut,tn),Ut.side=on,Ut.needsUpdate=!0,Rt=!0}}Rt===!0&&(De.updateMultisampleRenderTarget(Te),De.updateRenderTargetMipmap(Te))}U.setRenderTarget(qe,et,nt),U.setClearColor(ye,ke),Tt!==void 0&&(Re.viewport=Tt),U.toneMapping=ct}function wt(F,ce,Se){let Re=ce.isScene===!0?ce.overrideMaterial:null;for(let Te=0,ze=F.length;Te<ze;Te++){let qe=F[Te],{object:et,geometry:nt,group:ct}=qe,Tt=qe.material;Tt.allowOverride===!0&&Re!==null&&(Tt=Re),et.layers.test(Se.layers)&&Ct(et,ce,Se,nt,Tt,ct)}}function Ct(F,ce,Se,Re,Te,ze){F.onBeforeRender(U,ce,Se,Re,Te,ze),F.modelViewMatrix.multiplyMatrices(Se.matrixWorldInverse,F.matrixWorld),F.normalMatrix.getNormalMatrix(F.modelViewMatrix),Te.onBeforeRender(U,ce,Se,Re,F,ze),Te.transparent===!0&&Te.side===Ei&&Te.forceSinglePass===!1?(Te.side=ui,Te.needsUpdate=!0,U.renderBufferDirect(Se,ce,Re,Te,F,ze),Te.side=Ua,Te.needsUpdate=!0,U.renderBufferDirect(Se,ce,Re,Te,F,ze),Te.side=Ei):U.renderBufferDirect(Se,ce,Re,Te,F,ze),F.onAfterRender(U,ce,Se,Re,Te,ze)}function Jt(F,ce,Se){ce.isScene!==!0&&(ce=te);let Re=Ce.get(F),Te=A.state.lights,ze=A.state.shadowsArray,qe=Te.state.version,et=Ye.getParameters(F,Te.state,ze,ce,Se),nt=Ye.getProgramCacheKey(et),ct=Re.programs;Re.environment=F.isMeshStandardMaterial||F.isMeshLambertMaterial||F.isMeshPhongMaterial?ce.environment:null,Re.fog=ce.fog;let Tt=F.isMeshStandardMaterial||F.isMeshLambertMaterial&&!F.envMap||F.isMeshPhongMaterial&&!F.envMap;Re.envMap=Qe.get(F.envMap||Re.environment,Tt),Re.envMapRotation=Re.environment!==null&&F.envMap===null?ce.environmentRotation:F.envMapRotation,ct===void 0&&(F.addEventListener("dispose",Je),ct=new Map,Re.programs=ct);let Rt=ct.get(nt);if(Rt!==void 0){if(Re.currentProgram===Rt&&Re.lightsStateVersion===qe)return ot(F,et),Rt}else et.uniforms=Ye.getUniforms(F),F.onBeforeCompile(et,U),Rt=Ye.acquireProgram(et,nt),ct.set(nt,Rt),Re.uniforms=et.uniforms;let lt=Re.uniforms;return(F.isShaderMaterial||F.isRawShaderMaterial)&&F.clipping!==!0||(lt.clippingPlanes=W.uniform),ot(F,et),Re.needsLights=function(zt){return zt.isMeshLambertMaterial||zt.isMeshToonMaterial||zt.isMeshPhongMaterial||zt.isMeshStandardMaterial||zt.isShadowMaterial||zt.isShaderMaterial&&zt.lights===!0}(F),Re.lightsStateVersion=qe,Re.needsLights&&(lt.ambientLightColor.value=Te.state.ambient,lt.lightProbe.value=Te.state.probe,lt.directionalLights.value=Te.state.directional,lt.directionalLightShadows.value=Te.state.directionalShadow,lt.spotLights.value=Te.state.spot,lt.spotLightShadows.value=Te.state.spotShadow,lt.rectAreaLights.value=Te.state.rectArea,lt.ltc_1.value=Te.state.rectAreaLTC1,lt.ltc_2.value=Te.state.rectAreaLTC2,lt.pointLights.value=Te.state.point,lt.pointLightShadows.value=Te.state.pointShadow,lt.hemisphereLights.value=Te.state.hemi,lt.directionalShadowMatrix.value=Te.state.directionalShadowMatrix,lt.spotLightMatrix.value=Te.state.spotLightMatrix,lt.spotLightMap.value=Te.state.spotLightMap,lt.pointShadowMatrix.value=Te.state.pointShadowMatrix),Re.currentProgram=Rt,Re.uniformsList=null,Rt}function T(F){if(F.uniformsList===null){let ce=F.currentProgram.getUniforms();F.uniformsList=Ha.seqWithValue(ce.seq,F.uniforms)}return F.uniformsList}function ot(F,ce){let Se=Ce.get(F);Se.outputColorSpace=ce.outputColorSpace,Se.batching=ce.batching,Se.batchingColor=ce.batchingColor,Se.instancing=ce.instancing,Se.instancingColor=ce.instancingColor,Se.instancingMorph=ce.instancingMorph,Se.skinning=ce.skinning,Se.morphTargets=ce.morphTargets,Se.morphNormals=ce.morphNormals,Se.morphColors=ce.morphColors,Se.morphTargetsCount=ce.morphTargetsCount,Se.numClippingPlanes=ce.numClippingPlanes,Se.numIntersection=ce.numClipIntersection,Se.vertexAlphas=ce.vertexAlphas,Se.vertexTangents=ce.vertexTangents,Se.toneMapping=ce.toneMapping}Le.setAnimationLoop(function(F){Ve&&Ve(F)}),typeof self<"u"&&Le.setContext(self),this.setAnimationLoop=function(F){Ve=F,qt.setAnimationLoop(F),F===null?Le.stop():Le.start()},qt.addEventListener("sessionstart",rt),qt.addEventListener("sessionend",mt),this.render=function(F,ce){if(ce!==void 0&&ce.isCamera!==!0)return void _t("WebGLRenderer.render: camera is not an instance of THREE.Camera.");if(j===!0)return;let Se=qt.enabled===!0&&qt.isPresenting===!0,Re=H!==null&&($===null||Se)&&H.begin(U,$);if(F.matrixWorldAutoUpdate===!0&&F.updateMatrixWorld(),ce.parent===null&&ce.matrixWorldAutoUpdate===!0&&ce.updateMatrixWorld(),qt.enabled!==!0||qt.isPresenting!==!0||H!==null&&H.isCompositing()!==!1||(qt.cameraAutoUpdate===!0&&qt.updateCamera(ce),ce=qt.getCamera()),F.isScene===!0&&F.onBeforeRender(U,F,ce,$),A=X.get(F,O.length),A.init(ce),O.push(A),C.multiplyMatrices(ce.projectionMatrix,ce.matrixWorldInverse),L.setFromProjectionMatrix(C,Lr,ce.reversedDepth),q=this.localClippingEnabled,re=W.init(this.clippingPlanes,q),w=fe.get(F,R.length),w.init(),R.push(w),qt.enabled===!0&&qt.isPresenting===!0){let ze=U.xr.getDepthSensingMesh();ze!==null&&Ke(ze,ce,-1/0,U.sortObjects)}Ke(F,ce,0,U.sortObjects),w.finish(),U.sortObjects===!0&&w.sort(Fe,Pe),be=qt.enabled===!1||qt.isPresenting===!1||qt.hasDepthSensing()===!1,be&&Z.addToRenderList(w,F),this.info.render.frame++,re===!0&&W.beginShadows();let Te=A.state.shadowsArray;if(Y.render(Te,F,ce),re===!0&&W.endShadows(),this.info.autoReset===!0&&this.info.reset(),(Re&&H.hasRenderPass())===!1){let ze=w.opaque,qe=w.transmissive;if(A.setupLights(),ce.isArrayCamera){let et=ce.cameras;if(qe.length>0)for(let nt=0,ct=et.length;nt<ct;nt++)jt(ze,qe,F,et[nt]);be&&Z.render(F);for(let nt=0,ct=et.length;nt<ct;nt++){let Tt=et[nt];st(w,F,Tt,Tt.viewport)}}else qe.length>0&&jt(ze,qe,F,ce),be&&Z.render(F),st(w,F,ce)}$!==null&&Q===0&&(De.updateMultisampleRenderTarget($),De.updateRenderTargetMipmap($)),Re&&H.end(U),F.isScene===!0&&F.onAfterRender(U,F,ce),ve.resetDefaultState(),ie=-1,ae=null,O.pop(),O.length>0?(A=O[O.length-1],re===!0&&W.setGlobalState(U.clippingPlanes,A.state.camera)):A=null,R.pop(),w=R.length>0?R[R.length-1]:null},this.getActiveCubeFace=function(){return J},this.getActiveMipmapLevel=function(){return Q},this.getRenderTarget=function(){return $},this.setRenderTargetTextures=function(F,ce,Se){let Re=Ce.get(F);Re.__autoAllocateDepthBuffer=F.resolveDepthBuffer===!1,Re.__autoAllocateDepthBuffer===!1&&(Re.__useRenderToTexture=!1),Ce.get(F.texture).__webglTexture=ce,Ce.get(F.depthTexture).__webglTexture=Re.__autoAllocateDepthBuffer?void 0:Se,Re.__hasExternalTextures=!0},this.setRenderTargetFramebuffer=function(F,ce){let Se=Ce.get(F);Se.__webglFramebuffer=ce,Se.__useDefaultFramebuffer=ce===void 0};let Mt=G.createFramebuffer();this.setRenderTarget=function(F,ce=0,Se=0){$=F,J=ce,Q=Se;let Re=null,Te=!1,ze=!1;if(F){let qe=Ce.get(F);if(qe.__useDefaultFramebuffer!==void 0)return we.bindFramebuffer(G.FRAMEBUFFER,qe.__webglFramebuffer),he.copy(F.viewport),ne.copy(F.scissor),de=F.scissorTest,we.viewport(he),we.scissor(ne),we.setScissorTest(de),void(ie=-1);if(qe.__webglFramebuffer===void 0)De.setupRenderTarget(F);else if(qe.__hasExternalTextures)De.rebindTextures(F,Ce.get(F.texture).__webglTexture,Ce.get(F.depthTexture).__webglTexture);else if(F.depthBuffer){let ct=F.depthTexture;if(qe.__boundDepthTexture!==ct){if(ct!==null&&Ce.has(ct)&&(F.width!==ct.image.width||F.height!==ct.image.height))throw new Error("WebGLRenderTarget: Attached DepthTexture is initialized to the incorrect size.");De.setupDepthRenderbuffer(F)}}let et=F.texture;(et.isData3DTexture||et.isDataArrayTexture||et.isCompressedArrayTexture)&&(ze=!0);let nt=Ce.get(F).__webglFramebuffer;F.isWebGLCubeRenderTarget?(Re=Array.isArray(nt[ce])?nt[ce][Se]:nt[ce],Te=!0):Re=F.samples>0&&De.useMultisampledRTT(F)===!1?Ce.get(F).__webglMultisampledFramebuffer:Array.isArray(nt)?nt[Se]:nt,he.copy(F.viewport),ne.copy(F.scissor),de=F.scissorTest}else he.copy(He).multiplyScalar(_e).floor(),ne.copy($e).multiplyScalar(_e).floor(),de=D;if(Se!==0&&(Re=Mt),we.bindFramebuffer(G.FRAMEBUFFER,Re)&&we.drawBuffers(F,Re),we.viewport(he),we.scissor(ne),we.setScissorTest(de),Te){let qe=Ce.get(F.texture);G.framebufferTexture2D(G.FRAMEBUFFER,G.COLOR_ATTACHMENT0,G.TEXTURE_CUBE_MAP_POSITIVE_X+ce,qe.__webglTexture,Se)}else if(ze){let qe=ce;for(let et=0;et<F.textures.length;et++){let nt=Ce.get(F.textures[et]);G.framebufferTextureLayer(G.FRAMEBUFFER,G.COLOR_ATTACHMENT0+et,nt.__webglTexture,Se,qe)}}else if(F!==null&&Se!==0){let qe=Ce.get(F.texture);G.framebufferTexture2D(G.FRAMEBUFFER,G.COLOR_ATTACHMENT0,G.TEXTURE_2D,qe.__webglTexture,Se)}ie=-1},this.readRenderTargetPixels=function(F,ce,Se,Re,Te,ze,qe,et=0){if(!F||!F.isWebGLRenderTarget)return void _t("WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let nt=Ce.get(F).__webglFramebuffer;if(F.isWebGLCubeRenderTarget&&qe!==void 0&&(nt=nt[qe]),nt){we.bindFramebuffer(G.FRAMEBUFFER,nt);try{let ct=F.textures[et],Tt=ct.format,Rt=ct.type;if(F.textures.length>1&&G.readBuffer(G.COLOR_ATTACHMENT0+et),!Ie.textureFormatReadable(Tt))return void _t("WebGLRenderer.readRenderTargetPixels: renderTarget is not in RGBA or implementation defined format.");if(!Ie.textureTypeReadable(Rt))return void _t("WebGLRenderer.readRenderTargetPixels: renderTarget is not in UnsignedByteType or implementation defined type.");ce>=0&&ce<=F.width-Re&&Se>=0&&Se<=F.height-Te&&G.readPixels(ce,Se,Re,Te,Ne.convert(Tt),Ne.convert(Rt),ze)}finally{let ct=$!==null?Ce.get($).__webglFramebuffer:null;we.bindFramebuffer(G.FRAMEBUFFER,ct)}}},this.readRenderTargetPixelsAsync=async function(F,ce,Se,Re,Te,ze,qe,et=0){if(!F||!F.isWebGLRenderTarget)throw new Error("THREE.WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let nt=Ce.get(F).__webglFramebuffer;if(F.isWebGLCubeRenderTarget&&qe!==void 0&&(nt=nt[qe]),nt){if(ce>=0&&ce<=F.width-Re&&Se>=0&&Se<=F.height-Te){we.bindFramebuffer(G.FRAMEBUFFER,nt);let ct=F.textures[et],Tt=ct.format,Rt=ct.type;if(F.textures.length>1&&G.readBuffer(G.COLOR_ATTACHMENT0+et),!Ie.textureFormatReadable(Tt))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in RGBA or implementation defined format.");if(!Ie.textureTypeReadable(Rt))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in UnsignedByteType or implementation defined type.");let lt=G.createBuffer();G.bindBuffer(G.PIXEL_PACK_BUFFER,lt),G.bufferData(G.PIXEL_PACK_BUFFER,ze.byteLength,G.STREAM_READ),G.readPixels(ce,Se,Re,Te,Ne.convert(Tt),Ne.convert(Rt),0);let zt=$!==null?Ce.get($).__webglFramebuffer:null;we.bindFramebuffer(G.FRAMEBUFFER,zt);let pn=G.fenceSync(G.SYNC_GPU_COMMANDS_COMPLETE,0);return G.flush(),await Ym(G,pn,4),G.bindBuffer(G.PIXEL_PACK_BUFFER,lt),G.getBufferSubData(G.PIXEL_PACK_BUFFER,0,ze),G.deleteBuffer(lt),G.deleteSync(pn),ze}throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: requested read bounds are out of range.")}},this.copyFramebufferToTexture=function(F,ce=null,Se=0){let Re=Math.pow(2,-Se),Te=Math.floor(F.image.width*Re),ze=Math.floor(F.image.height*Re),qe=ce!==null?ce.x:0,et=ce!==null?ce.y:0;De.setTexture2D(F,0),G.copyTexSubImage2D(G.TEXTURE_2D,Se,0,0,qe,et,Te,ze),we.unbindTexture()};let xn=G.createFramebuffer(),wi=G.createFramebuffer();this.copyTextureToTexture=function(F,ce,Se=null,Re=null,Te=0,ze=0){let qe,et,nt,ct,Tt,Rt,lt,zt,pn,Dt=F.isCompressedTexture?F.mipmaps[ze]:F.image;if(Se!==null)qe=Se.max.x-Se.min.x,et=Se.max.y-Se.min.y,nt=Se.isBox3?Se.max.z-Se.min.z:1,ct=Se.min.x,Tt=Se.min.y,Rt=Se.isBox3?Se.min.z:0;else{let dn=Math.pow(2,-Te);qe=Math.floor(Dt.width*dn),et=Math.floor(Dt.height*dn),nt=F.isDataArrayTexture?Dt.depth:F.isData3DTexture?Math.floor(Dt.depth*dn):1,ct=0,Tt=0,Rt=0}Re!==null?(lt=Re.x,zt=Re.y,pn=Re.z):(lt=0,zt=0,pn=0);let At=Ne.convert(ce.format),Ut=Ne.convert(ce.type),tn;ce.isData3DTexture?(De.setTexture3D(ce,0),tn=G.TEXTURE_3D):ce.isDataArrayTexture||ce.isCompressedArrayTexture?(De.setTexture2DArray(ce,0),tn=G.TEXTURE_2D_ARRAY):(De.setTexture2D(ce,0),tn=G.TEXTURE_2D),G.pixelStorei(G.UNPACK_FLIP_Y_WEBGL,ce.flipY),G.pixelStorei(G.UNPACK_PREMULTIPLY_ALPHA_WEBGL,ce.premultiplyAlpha),G.pixelStorei(G.UNPACK_ALIGNMENT,ce.unpackAlignment);let on=G.getParameter(G.UNPACK_ROW_LENGTH),ht=G.getParameter(G.UNPACK_IMAGE_HEIGHT),xt=G.getParameter(G.UNPACK_SKIP_PIXELS),$t=G.getParameter(G.UNPACK_SKIP_ROWS),Yt=G.getParameter(G.UNPACK_SKIP_IMAGES);G.pixelStorei(G.UNPACK_ROW_LENGTH,Dt.width),G.pixelStorei(G.UNPACK_IMAGE_HEIGHT,Dt.height),G.pixelStorei(G.UNPACK_SKIP_PIXELS,ct),G.pixelStorei(G.UNPACK_SKIP_ROWS,Tt),G.pixelStorei(G.UNPACK_SKIP_IMAGES,Rt);let Bi=F.isDataArrayTexture||F.isData3DTexture,cs=ce.isDataArrayTexture||ce.isData3DTexture;if(F.isDepthTexture){let dn=Ce.get(F),Zi=Ce.get(ce),Ai=Ce.get(dn.__renderTarget),ks=Ce.get(Zi.__renderTarget);we.bindFramebuffer(G.READ_FRAMEBUFFER,Ai.__webglFramebuffer),we.bindFramebuffer(G.DRAW_FRAMEBUFFER,ks.__webglFramebuffer);for(let fn=0;fn<nt;fn++)Bi&&(G.framebufferTextureLayer(G.READ_FRAMEBUFFER,G.COLOR_ATTACHMENT0,Ce.get(F).__webglTexture,Te,Rt+fn),G.framebufferTextureLayer(G.DRAW_FRAMEBUFFER,G.COLOR_ATTACHMENT0,Ce.get(ce).__webglTexture,ze,pn+fn)),G.blitFramebuffer(ct,Tt,qe,et,lt,zt,qe,et,G.DEPTH_BUFFER_BIT,G.NEAREST);we.bindFramebuffer(G.READ_FRAMEBUFFER,null),we.bindFramebuffer(G.DRAW_FRAMEBUFFER,null)}else if(Te!==0||F.isRenderTargetTexture||Ce.has(F)){let dn=Ce.get(F),Zi=Ce.get(ce);we.bindFramebuffer(G.READ_FRAMEBUFFER,xn),we.bindFramebuffer(G.DRAW_FRAMEBUFFER,wi);for(let Ai=0;Ai<nt;Ai++)Bi?G.framebufferTextureLayer(G.READ_FRAMEBUFFER,G.COLOR_ATTACHMENT0,dn.__webglTexture,Te,Rt+Ai):G.framebufferTexture2D(G.READ_FRAMEBUFFER,G.COLOR_ATTACHMENT0,G.TEXTURE_2D,dn.__webglTexture,Te),cs?G.framebufferTextureLayer(G.DRAW_FRAMEBUFFER,G.COLOR_ATTACHMENT0,Zi.__webglTexture,ze,pn+Ai):G.framebufferTexture2D(G.DRAW_FRAMEBUFFER,G.COLOR_ATTACHMENT0,G.TEXTURE_2D,Zi.__webglTexture,ze),Te!==0?G.blitFramebuffer(ct,Tt,qe,et,lt,zt,qe,et,G.COLOR_BUFFER_BIT,G.NEAREST):cs?G.copyTexSubImage3D(tn,ze,lt,zt,pn+Ai,ct,Tt,qe,et):G.copyTexSubImage2D(tn,ze,lt,zt,ct,Tt,qe,et);we.bindFramebuffer(G.READ_FRAMEBUFFER,null),we.bindFramebuffer(G.DRAW_FRAMEBUFFER,null)}else cs?F.isDataTexture||F.isData3DTexture?G.texSubImage3D(tn,ze,lt,zt,pn,qe,et,nt,At,Ut,Dt.data):ce.isCompressedArrayTexture?G.compressedTexSubImage3D(tn,ze,lt,zt,pn,qe,et,nt,At,Dt.data):G.texSubImage3D(tn,ze,lt,zt,pn,qe,et,nt,At,Ut,Dt):F.isDataTexture?G.texSubImage2D(G.TEXTURE_2D,ze,lt,zt,qe,et,At,Ut,Dt.data):F.isCompressedTexture?G.compressedTexSubImage2D(G.TEXTURE_2D,ze,lt,zt,Dt.width,Dt.height,At,Dt.data):G.texSubImage2D(G.TEXTURE_2D,ze,lt,zt,qe,et,At,Ut,Dt);G.pixelStorei(G.UNPACK_ROW_LENGTH,on),G.pixelStorei(G.UNPACK_IMAGE_HEIGHT,ht),G.pixelStorei(G.UNPACK_SKIP_PIXELS,xt),G.pixelStorei(G.UNPACK_SKIP_ROWS,$t),G.pixelStorei(G.UNPACK_SKIP_IMAGES,Yt),ze===0&&ce.generateMipmaps&&G.generateMipmap(tn),we.unbindTexture()},this.initRenderTarget=function(F){Ce.get(F).__webglFramebuffer===void 0&&De.setupRenderTarget(F)},this.initTexture=function(F){F.isCubeTexture?De.setTextureCube(F,0):F.isData3DTexture?De.setTexture3D(F,0):F.isDataArrayTexture||F.isCompressedArrayTexture?De.setTexture2DArray(F,0):De.setTexture2D(F,0),we.unbindTexture()},this.resetState=function(){J=0,Q=0,$=null,we.reset(),ve.reset()},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}get coordinateSystem(){return Lr}get outputColorSpace(){return this._outputColorSpace}set outputColorSpace(e){this._outputColorSpace=e;let t=this.getContext();t.drawingBufferColorSpace=Gt._getDrawingBufferColorSpace(e),t.unpackColorSpace=Gt._getUnpackColorSpace()}};var R0={type:"change"},Dp={type:"start"},I0={type:"end"},zh=new sr,P0=new Hn,Fv=Math.cos(70*yt.DEG2RAD),Un=new P,di=2*Math.PI,nn={NONE:-1,ROTATE:0,DOLLY:1,PAN:2,TOUCH_ROTATE:3,TOUCH_PAN:4,TOUCH_DOLLY_PAN:5,TOUCH_DOLLY_ROTATE:6},Lp=1e-6,ja=class extends sl{constructor(e,t=null){super(e,t),this.state=nn.NONE,this.target=new P,this.cursor=new P,this.minDistance=0,this.maxDistance=1/0,this.minZoom=0,this.maxZoom=1/0,this.minTargetRadius=0,this.maxTargetRadius=1/0,this.minPolarAngle=0,this.maxPolarAngle=Math.PI,this.minAzimuthAngle=-1/0,this.maxAzimuthAngle=1/0,this.enableDamping=!1,this.dampingFactor=.05,this.enableZoom=!0,this.zoomSpeed=1,this.enableRotate=!0,this.rotateSpeed=1,this.keyRotateSpeed=1,this.enablePan=!0,this.panSpeed=1,this.screenSpacePanning=!0,this.keyPanSpeed=7,this.zoomToCursor=!1,this.autoRotate=!1,this.autoRotateSpeed=2,this.keys={LEFT:"ArrowLeft",UP:"ArrowUp",RIGHT:"ArrowRight",BOTTOM:"ArrowDown"},this.mouseButtons={LEFT:as.ROTATE,MIDDLE:as.DOLLY,RIGHT:as.PAN},this.touches={ONE:os.ROTATE,TWO:os.DOLLY_PAN},this.target0=this.target.clone(),this.position0=this.object.position.clone(),this.zoom0=this.object.zoom,this._cursorStyle="auto",this._domElementKeyEvents=null,this._lastPosition=new P,this._lastQuaternion=new un,this._lastTargetPosition=new P,this._quat=new un().setFromUnitVectors(e.up,new P(0,1,0)),this._quatInverse=this._quat.clone().invert(),this._spherical=new La,this._sphericalDelta=new La,this._scale=1,this._panOffset=new P,this._rotateStart=new Oe,this._rotateEnd=new Oe,this._rotateDelta=new Oe,this._panStart=new Oe,this._panEnd=new Oe,this._panDelta=new Oe,this._dollyStart=new Oe,this._dollyEnd=new Oe,this._dollyDelta=new Oe,this._dollyDirection=new P,this._mouse=new Oe,this._performCursorZoom=!1,this._pointers=[],this._pointerPositions={},this._controlActive=!1,this._onPointerMove=Bv.bind(this),this._onPointerDown=Ov.bind(this),this._onPointerUp=zv.bind(this),this._onContextMenu=Xv.bind(this),this._onMouseWheel=Vv.bind(this),this._onKeyDown=Gv.bind(this),this._onTouchStart=Wv.bind(this),this._onTouchMove=jv.bind(this),this._onMouseDown=kv.bind(this),this._onMouseMove=Hv.bind(this),this._interceptControlDown=qv.bind(this),this._interceptControlUp=Yv.bind(this),this.domElement!==null&&this.connect(this.domElement),this.update()}set cursorStyle(e){this._cursorStyle=e,e==="grab"?this.domElement.style.cursor="grab":this.domElement.style.cursor="auto"}get cursorStyle(){return this._cursorStyle}connect(e){super.connect(e),this.domElement.addEventListener("pointerdown",this._onPointerDown),this.domElement.addEventListener("pointercancel",this._onPointerUp),this.domElement.addEventListener("contextmenu",this._onContextMenu),this.domElement.addEventListener("wheel",this._onMouseWheel,{passive:!1}),this.domElement.getRootNode().addEventListener("keydown",this._interceptControlDown,{passive:!0,capture:!0}),this.domElement.style.touchAction="none"}disconnect(){this.domElement.removeEventListener("pointerdown",this._onPointerDown),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.domElement.removeEventListener("pointercancel",this._onPointerUp),this.domElement.removeEventListener("wheel",this._onMouseWheel),this.domElement.removeEventListener("contextmenu",this._onContextMenu),this.stopListenToKeyEvents(),this.domElement.getRootNode().removeEventListener("keydown",this._interceptControlDown,{capture:!0}),this.domElement.style.touchAction="auto"}dispose(){this.disconnect()}getPolarAngle(){return this._spherical.phi}getAzimuthalAngle(){return this._spherical.theta}getDistance(){return this.object.position.distanceTo(this.target)}listenToKeyEvents(e){e.addEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=e}stopListenToKeyEvents(){this._domElementKeyEvents!==null&&(this._domElementKeyEvents.removeEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=null)}saveState(){this.target0.copy(this.target),this.position0.copy(this.object.position),this.zoom0=this.object.zoom}reset(){this.target.copy(this.target0),this.object.position.copy(this.position0),this.object.zoom=this.zoom0,this.object.updateProjectionMatrix(),this.dispatchEvent(R0),this.update(),this.state=nn.NONE}pan(e,t){this._pan(e,t),this.update()}dollyIn(e){this._dollyIn(e),this.update()}dollyOut(e){this._dollyOut(e),this.update()}rotateLeft(e){this._rotateLeft(e),this.update()}rotateUp(e){this._rotateUp(e),this.update()}update(e=null){let t=this.object.position;Un.copy(t).sub(this.target),Un.applyQuaternion(this._quat),this._spherical.setFromVector3(Un),this.autoRotate&&this.state===nn.NONE&&this._rotateLeft(this._getAutoRotationAngle(e)),this.enableDamping?(this._spherical.theta+=this._sphericalDelta.theta*this.dampingFactor,this._spherical.phi+=this._sphericalDelta.phi*this.dampingFactor):(this._spherical.theta+=this._sphericalDelta.theta,this._spherical.phi+=this._sphericalDelta.phi);let n=this.minAzimuthAngle,i=this.maxAzimuthAngle;isFinite(n)&&isFinite(i)&&(n<-Math.PI?n+=di:n>Math.PI&&(n-=di),i<-Math.PI?i+=di:i>Math.PI&&(i-=di),n<=i?this._spherical.theta=Math.max(n,Math.min(i,this._spherical.theta)):this._spherical.theta=this._spherical.theta>(n+i)/2?Math.max(n,this._spherical.theta):Math.min(i,this._spherical.theta)),this._spherical.phi=Math.max(this.minPolarAngle,Math.min(this.maxPolarAngle,this._spherical.phi)),this._spherical.makeSafe(),this.enableDamping===!0?this.target.addScaledVector(this._panOffset,this.dampingFactor):this.target.add(this._panOffset),this.target.sub(this.cursor),this.target.clampLength(this.minTargetRadius,this.maxTargetRadius),this.target.add(this.cursor);let s=!1;if(this.zoomToCursor&&this._performCursorZoom||this.object.isOrthographicCamera)this._spherical.radius=this._clampDistance(this._spherical.radius);else{let a=this._spherical.radius;this._spherical.radius=this._clampDistance(this._spherical.radius*this._scale),s=a!=this._spherical.radius}if(Un.setFromSpherical(this._spherical),Un.applyQuaternion(this._quatInverse),t.copy(this.target).add(Un),this.object.lookAt(this.target),this.enableDamping===!0?(this._sphericalDelta.theta*=1-this.dampingFactor,this._sphericalDelta.phi*=1-this.dampingFactor,this._panOffset.multiplyScalar(1-this.dampingFactor)):(this._sphericalDelta.set(0,0,0),this._panOffset.set(0,0,0)),this.zoomToCursor&&this._performCursorZoom){let a=null;if(this.object.isPerspectiveCamera){let o=Un.length();a=this._clampDistance(o*this._scale);let h=o-a;this.object.position.addScaledVector(this._dollyDirection,h),this.object.updateMatrixWorld(),s=!!h}else if(this.object.isOrthographicCamera){let o=new P(this._mouse.x,this._mouse.y,0);o.unproject(this.object);let h=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),this.object.updateProjectionMatrix(),s=h!==this.object.zoom;let l=new P(this._mouse.x,this._mouse.y,0);l.unproject(this.object),this.object.position.sub(l).add(o),this.object.updateMatrixWorld(),a=Un.length()}else console.warn("WARNING: OrbitControls.js encountered an unknown camera type - zoom to cursor disabled."),this.zoomToCursor=!1;a!==null&&(this.screenSpacePanning?this.target.set(0,0,-1).transformDirection(this.object.matrix).multiplyScalar(a).add(this.object.position):(zh.origin.copy(this.object.position),zh.direction.set(0,0,-1).transformDirection(this.object.matrix),Math.abs(this.object.up.dot(zh.direction))<Fv?this.object.lookAt(this.target):(P0.setFromNormalAndCoplanarPoint(this.object.up,this.target),zh.intersectPlane(P0,this.target))))}else if(this.object.isOrthographicCamera){let a=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),a!==this.object.zoom&&(this.object.updateProjectionMatrix(),s=!0)}return this._scale=1,this._performCursorZoom=!1,s||this._lastPosition.distanceToSquared(this.object.position)>Lp||8*(1-this._lastQuaternion.dot(this.object.quaternion))>Lp||this._lastTargetPosition.distanceToSquared(this.target)>Lp?(this.dispatchEvent(R0),this._lastPosition.copy(this.object.position),this._lastQuaternion.copy(this.object.quaternion),this._lastTargetPosition.copy(this.target),!0):!1}_getAutoRotationAngle(e){return e!==null?di/60*this.autoRotateSpeed*e:di/60/60*this.autoRotateSpeed}_getZoomScale(e){let t=Math.abs(e*.01);return Math.pow(.95,this.zoomSpeed*t)}_rotateLeft(e){this._sphericalDelta.theta-=e}_rotateUp(e){this._sphericalDelta.phi-=e}_panLeft(e,t){Un.setFromMatrixColumn(t,0),Un.multiplyScalar(-e),this._panOffset.add(Un)}_panUp(e,t){this.screenSpacePanning===!0?Un.setFromMatrixColumn(t,1):(Un.setFromMatrixColumn(t,0),Un.crossVectors(this.object.up,Un)),Un.multiplyScalar(e),this._panOffset.add(Un)}_pan(e,t){let n=this.domElement;if(this.object.isPerspectiveCamera){let i=this.object.position;Un.copy(i).sub(this.target);let s=Un.length();s*=Math.tan(this.object.fov/2*Math.PI/180),this._panLeft(2*e*s/n.clientHeight,this.object.matrix),this._panUp(2*t*s/n.clientHeight,this.object.matrix)}else this.object.isOrthographicCamera?(this._panLeft(e*(this.object.right-this.object.left)/this.object.zoom/n.clientWidth,this.object.matrix),this._panUp(t*(this.object.top-this.object.bottom)/this.object.zoom/n.clientHeight,this.object.matrix)):(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - pan disabled."),this.enablePan=!1)}_dollyOut(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale/=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_dollyIn(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale*=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_updateZoomParameters(e,t){if(!this.zoomToCursor)return;this._performCursorZoom=!0;let n=this.domElement.getBoundingClientRect(),i=e-n.left,s=t-n.top,a=n.width,o=n.height;this._mouse.x=i/a*2-1,this._mouse.y=-(s/o)*2+1,this._dollyDirection.set(this._mouse.x,this._mouse.y,1).unproject(this.object).sub(this.object.position).normalize()}_clampDistance(e){return Math.max(this.minDistance,Math.min(this.maxDistance,e))}_handleMouseDownRotate(e){this._rotateStart.set(e.clientX,e.clientY)}_handleMouseDownDolly(e){this._updateZoomParameters(e.clientX,e.clientX),this._dollyStart.set(e.clientX,e.clientY)}_handleMouseDownPan(e){this._panStart.set(e.clientX,e.clientY)}_handleMouseMoveRotate(e){this._rotateEnd.set(e.clientX,e.clientY),this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(di*this._rotateDelta.x/t.clientHeight),this._rotateUp(di*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd),this.update()}_handleMouseMoveDolly(e){this._dollyEnd.set(e.clientX,e.clientY),this._dollyDelta.subVectors(this._dollyEnd,this._dollyStart),this._dollyDelta.y>0?this._dollyOut(this._getZoomScale(this._dollyDelta.y)):this._dollyDelta.y<0&&this._dollyIn(this._getZoomScale(this._dollyDelta.y)),this._dollyStart.copy(this._dollyEnd),this.update()}_handleMouseMovePan(e){this._panEnd.set(e.clientX,e.clientY),this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd),this.update()}_handleMouseWheel(e){this._updateZoomParameters(e.clientX,e.clientY),e.deltaY<0?this._dollyIn(this._getZoomScale(e.deltaY)):e.deltaY>0&&this._dollyOut(this._getZoomScale(e.deltaY)),this.update()}_handleKeyDown(e){let t=!1;switch(e.code){case this.keys.UP:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(di*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,this.keyPanSpeed),t=!0;break;case this.keys.BOTTOM:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(-di*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,-this.keyPanSpeed),t=!0;break;case this.keys.LEFT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(di*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(this.keyPanSpeed,0),t=!0;break;case this.keys.RIGHT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(-di*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(-this.keyPanSpeed,0),t=!0;break}t&&(e.preventDefault(),this.update())}_handleTouchStartRotate(e){if(this._pointers.length===1)this._rotateStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._rotateStart.set(n,i)}}_handleTouchStartPan(e){if(this._pointers.length===1)this._panStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panStart.set(n,i)}}_handleTouchStartDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyStart.set(0,s)}_handleTouchStartDollyPan(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enablePan&&this._handleTouchStartPan(e)}_handleTouchStartDollyRotate(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enableRotate&&this._handleTouchStartRotate(e)}_handleTouchMoveRotate(e){if(this._pointers.length==1)this._rotateEnd.set(e.pageX,e.pageY);else{let n=this._getSecondPointerPosition(e),i=.5*(e.pageX+n.x),s=.5*(e.pageY+n.y);this._rotateEnd.set(i,s)}this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(di*this._rotateDelta.x/t.clientHeight),this._rotateUp(di*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd)}_handleTouchMovePan(e){if(this._pointers.length===1)this._panEnd.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panEnd.set(n,i)}this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd)}_handleTouchMoveDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyEnd.set(0,s),this._dollyDelta.set(0,Math.pow(this._dollyEnd.y/this._dollyStart.y,this.zoomSpeed)),this._dollyOut(this._dollyDelta.y),this._dollyStart.copy(this._dollyEnd);let a=(e.pageX+t.x)*.5,o=(e.pageY+t.y)*.5;this._updateZoomParameters(a,o)}_handleTouchMoveDollyPan(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enablePan&&this._handleTouchMovePan(e)}_handleTouchMoveDollyRotate(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enableRotate&&this._handleTouchMoveRotate(e)}_addPointer(e){this._pointers.push(e.pointerId)}_removePointer(e){delete this._pointerPositions[e.pointerId];for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId){this._pointers.splice(t,1);return}}_isTrackingPointer(e){for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId)return!0;return!1}_trackPointer(e){let t=this._pointerPositions[e.pointerId];t===void 0&&(t=new Oe,this._pointerPositions[e.pointerId]=t),t.set(e.pageX,e.pageY)}_getSecondPointerPosition(e){let t=e.pointerId===this._pointers[0]?this._pointers[1]:this._pointers[0];return this._pointerPositions[t]}_customWheelEvent(e){let t=e.deltaMode,n={clientX:e.clientX,clientY:e.clientY,deltaY:e.deltaY};switch(t){case 1:n.deltaY*=16;break;case 2:n.deltaY*=100;break}return e.ctrlKey&&!this._controlActive&&(n.deltaY*=10),n}};function Ov(r){this.enabled!==!1&&(this._pointers.length===0&&(this.domElement.setPointerCapture(r.pointerId),this.domElement.ownerDocument.addEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.addEventListener("pointerup",this._onPointerUp)),!this._isTrackingPointer(r)&&(this._addPointer(r),r.pointerType==="touch"?this._onTouchStart(r):this._onMouseDown(r),this._cursorStyle==="grab"&&(this.domElement.style.cursor="grabbing")))}function Bv(r){this.enabled!==!1&&(r.pointerType==="touch"?this._onTouchMove(r):this._onMouseMove(r))}function zv(r){switch(this._removePointer(r),this._pointers.length){case 0:this.domElement.releasePointerCapture(r.pointerId),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.dispatchEvent(I0),this.state=nn.NONE,this._cursorStyle==="grab"&&(this.domElement.style.cursor="grab");break;case 1:let e=this._pointers[0],t=this._pointerPositions[e];this._onTouchStart({pointerId:e,pageX:t.x,pageY:t.y});break}}function kv(r){let e;switch(r.button){case 0:e=this.mouseButtons.LEFT;break;case 1:e=this.mouseButtons.MIDDLE;break;case 2:e=this.mouseButtons.RIGHT;break;default:e=-1}switch(e){case as.DOLLY:if(this.enableZoom===!1)return;this._handleMouseDownDolly(r),this.state=nn.DOLLY;break;case as.ROTATE:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=nn.PAN}else{if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=nn.ROTATE}break;case as.PAN:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=nn.ROTATE}else{if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=nn.PAN}break;default:this.state=nn.NONE}this.state!==nn.NONE&&this.dispatchEvent(Dp)}function Hv(r){switch(this.state){case nn.ROTATE:if(this.enableRotate===!1)return;this._handleMouseMoveRotate(r);break;case nn.DOLLY:if(this.enableZoom===!1)return;this._handleMouseMoveDolly(r);break;case nn.PAN:if(this.enablePan===!1)return;this._handleMouseMovePan(r);break}}function Vv(r){this.enabled===!1||this.enableZoom===!1||this.state!==nn.NONE||(r.preventDefault(),this.dispatchEvent(Dp),this._handleMouseWheel(this._customWheelEvent(r)),this.dispatchEvent(I0))}function Gv(r){this.enabled!==!1&&this._handleKeyDown(r)}function Wv(r){switch(this._trackPointer(r),this._pointers.length){case 1:switch(this.touches.ONE){case os.ROTATE:if(this.enableRotate===!1)return;this._handleTouchStartRotate(r),this.state=nn.TOUCH_ROTATE;break;case os.PAN:if(this.enablePan===!1)return;this._handleTouchStartPan(r),this.state=nn.TOUCH_PAN;break;default:this.state=nn.NONE}break;case 2:switch(this.touches.TWO){case os.DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchStartDollyPan(r),this.state=nn.TOUCH_DOLLY_PAN;break;case os.DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchStartDollyRotate(r),this.state=nn.TOUCH_DOLLY_ROTATE;break;default:this.state=nn.NONE}break;default:this.state=nn.NONE}this.state!==nn.NONE&&this.dispatchEvent(Dp)}function jv(r){switch(this._trackPointer(r),this.state){case nn.TOUCH_ROTATE:if(this.enableRotate===!1)return;this._handleTouchMoveRotate(r),this.update();break;case nn.TOUCH_PAN:if(this.enablePan===!1)return;this._handleTouchMovePan(r),this.update();break;case nn.TOUCH_DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchMoveDollyPan(r),this.update();break;case nn.TOUCH_DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchMoveDollyRotate(r),this.update();break;default:this.state=nn.NONE}}function Xv(r){this.enabled!==!1&&r.preventDefault()}function qv(r){r.key==="Control"&&(this._controlActive=!0,this.domElement.getRootNode().addEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}function Yv(r){r.key==="Control"&&(this._controlActive=!1,this.domElement.getRootNode().removeEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}function L0([r,e,t]=[0,0,0]){return new P(r,e,-t)}function D0([r,e,t]=[0,0,0]){let n=Math.PI/180;return new Bn(r*n,-e*n,-t*n,"ZYX")}function Zv(r,e,{texture_width:t,texture_height:n}){let i=[],s=[],a=[];for(let h of r){let H=function(U,j,J,Q,$){let ie=h.uv[U];if(!ie)return;let ae=i.length/3;for(let Fe of[j,J,Q,$]){let Pe=new P(...Fe).sub(R).applyQuaternion(O).add(R).sub(e);i.push(Pe.x,Pe.y,Pe.z)}let{uv:[he,ne],uv_size:[de,ye]}=ie,ke=he/t,Ee=(he+de)/t,Me=1-ne/n,_e=1-(ne+ye)/n;s.push(ke,Me,Ee,Me,Ee,_e,ke,_e),a.push(ae,ae+2,ae+1,ae,ae+3,ae+2)},{origin:[l,d,f],size:[v,g,M],inflate:_=0}=h,u=l-_,m=l+v+_,x=d-_,S=d+g+_,w=-f+_,A=-f-M-_,R=L0(h.pivot||[l+v/2,d+g/2,f+M/2]),O=new un().setFromEuler(D0(h.rotation));H("north",[u,S,w],[m,S,w],[m,x,w],[u,x,w]),H("south",[m,S,A],[u,S,A],[u,x,A],[m,x,A]),H("east",[u,S,A],[u,S,w],[u,x,w],[u,x,A]),H("west",[m,S,w],[m,S,A],[m,x,A],[m,x,w]),H("up",[u,S,A],[m,S,A],[m,S,w],[u,S,w]),H("down",[u,x,w],[m,x,w],[m,x,A],[u,x,A])}let o=new Lt;return o.setAttribute("position",new tt(i,3)),o.setAttribute("uv",new tt(s,2)),o.setIndex(a),o.computeVertexNormals(),o}function Up(r,e,t){let n=new An,i=[],s=new Map,{bones:a,description:o}=e.geometry,h=new As({alphaTest:.45});for(let O of a){let H=new An;H.name=O.name;let U=D0(O.rotation);H.rotation.copy(U),s.set(O.name,{node:H,pivot:L0(O.pivot),rest:U})}for(let O of a){let{node:H,pivot:U}=s.get(O.name),j=s.get(O.parent);if(H.position.copy(U),j&&H.position.sub(j.pivot),(j?.node||n).add(H),!O.cubes?.length)continue;let J=new Wt(Zv(O.cubes,U,o),h);J.userData.station="resident",J.castShadow=!0,i.push(J),H.add(J)}let l=new Sn().setFromObject(n,!0),d=1.9/Math.max(.001,l.max.y-l.min.y),f=-l.min.y*d,v=s.get("Waist").node.getWorldPosition(new P),g=v.y*d+f;n.scale.setScalar(d),n.position.set(-v.x*d,f,-v.z*d),n.visible=!1,r.add(n);let M=!1,_=!1,u=!1,m=!1,x=new tl().load(e.atlas,O=>{u||(h.map=O,h.needsUpdate=!0,n.visible=M=m=!0,t?.(!0))},void 0,()=>{u||(_=!0,t?.(!1))});x.colorSpace=wn,x.minFilter=x.magFilter=hi,x.generateMipmaps=!1;let S=0,w=0;function A(O,H,U=0,j=0){let J=s.get(O);if(!J)return;let{node:Q,rest:$}=J;Q.rotation.set($.x+H,$.y+U,$.z+j,$.order)}function R(O,{distance:H=0,speed:U=0,sitting:j=0,attention:J=0,gazeYaw:Q=0,gazePitch:$=0,reduced:ie=!1,reading:ae=!1}){S+=O,w+=H*6.6;let he=ie?0:Math.min(1,U/.85)*(1-j),ne=ie?0:Math.min(1,J*2),de=Math.sin(w)*he,ye=ie?0:Math.sin(S*2)*.014,ke=ae?j:0,Ee=.54*de,Me=g*(1-Math.cos(Ee));n.position.y=f+j*(.76-g)+Math.abs(de)*.032-Me,A("Body",ke*.12+ye),A("AllHead",ke*.19+$*ne,yt.clamp(Q,-.65,.65)*ne),A("SkirtFront",-.75*j-.18*Math.abs(de)),A("SkirtRear",.21*j+.09*Math.abs(de));let _e=-2.32-(s.get("RightArm")?.rest.z||0)+Math.sin(S*7)*.21;for(let Pe of["Right","Left"]){let He=Pe==="Right"?de:-de,$e=Pe==="Right"?ne:0;A(Pe+"Leg",(Pe==="Right"?-Ee:Ee)-j*1.46),A(Pe+"Shin",.48*Math.max(0,-He)+j*1.38),A(Pe+"Arm",(.48*He-j*.92)*(1-$e)-$e*.72,0,$e*_e),A(Pe+"Hand",-.22*ke,0,$e*Math.sin(S*7)*.22)}let Fe=m||!ie;return m=!1,Fe}return{meshes:i,pose:R,get ready(){return M},get failed(){return _},dispose(){u=!0,n.removeFromParent();for(let O of i)O.geometry.dispose();h.dispose(),x.dispose()}}}function U0(r,e,t){let n=new Wi,i=new ss(-1,1,1,-1,.01,24);i.position.set(1.8,1.5,5);let s=new Ur(16774885,1.65);s.position.set(3,6,5),n.add(s,new Rs(16777215,14937577,2.15));let a=new Va({canvas:r,alpha:!0,antialias:!0});a.setPixelRatio(Math.min(window.devicePixelRatio||1,2));let o=new ja(i,r);o.target.set(0,.97,0),o.enablePan=!1,o.minZoom=.55,o.maxZoom=3,o.update();let h="idle",l=0,d=0,f=!1,v=!1,g=!1,M=!0,_=!0,u=r?.closest?.("dialog")||null;function m(){return g||typeof document<"u"&&document.hidden||r&&r.isConnected===!1||u&&!u.open?!1:M}function x(){return(typeof document<"u"?document.documentElement?.dataset?.motion:"")==="off"?!0:!!(typeof window<"u"&&window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches)}function S(){l&&(cancelAnimationFrame(l),l=0)}function w(J=!1){J&&(_=!0),!(g||l||!m())&&(l=requestAnimationFrame(j))}let A=Up(n,e,J=>{if(!g){if(!J){S(),v||(v=!0,t(!1));return}w(!0)}});function R(){m()?(d=0,w(!0)):S()}let O=new ResizeObserver(()=>{let J=Math.max(1,r.clientWidth),Q=Math.max(1,r.clientHeight),$=Math.max(1.21,Q/J);i.left=-$*J/Q,i.right=-i.left,i.top=$,i.bottom=-$,i.updateProjectionMatrix(),a.setSize(J,Q,!1),w(!0)});O.observe(r);let H=typeof IntersectionObserver=="function"?new IntersectionObserver(J=>{let Q=J[J.length-1];M=!!(!Q||Q.isIntersecting),M?(d=0,w(!0)):S()}):null;H?.observe(r);let U=()=>w(!0);o.addEventListener("change",U),typeof document<"u"&&document.addEventListener("visibilitychange",R),u?.addEventListener?.("close",S);function j(J){if(l=0,g)return;if(A.failed){v||(v=!0,t(!1));return}if(!m()||!A.ready)return;let Q=x()&&h==="idle";if(!_&&d&&J-d<32){Q||(l=requestAnimationFrame(j));return}let $=d?Math.min(.1,(J-d)/1e3):0;d=J;let ie=h==="walk"?.85:0,ae=A.pose($,{speed:ie,distance:ie*$,sitting:+(h==="sit"),attention:+(h==="wave"),reduced:Q});(ae||_||!f)&&(_=!1,a.render(n,i)),f||(f=v=!0,t(!0)),ae&&!Q&&m()&&(l=requestAnimationFrame(j))}return w(!0),{setAction(J){h=J,d=0,w(!0)},setView(J){let Q={front:[0,.97,5],side:[5,.97,0],back:[0,.97,-5],reset:[1.8,1.5,5]};i.position.set(...Q[J]),i.zoom=1,i.updateProjectionMatrix(),o.update(),w(!0)},dispose(){g=!0,S(),typeof document<"u"&&document.removeEventListener("visibilitychange",R),u?.removeEventListener?.("close",S),H?.disconnect(),o.removeEventListener("change",U),O.disconnect(),o.dispose(),A.dispose(),a.dispose(),a.forceContextLoss()}}}function Nr(r,e,t=.25,n=[]){let{minX:i,maxX:s,minZ:a,maxZ:o}=e.bounds;return r.x-t<i||r.x+t>s||r.z-t<a||r.z+t>o?!1:!e.obstacles.some(h=>{if(n.includes(h.id))return!1;let l=r.x-h.x,d=r.z-h.z,f=Math.cos(h.angle)*l-Math.sin(h.angle)*d,v=Math.sin(h.angle)*l+Math.cos(h.angle)*d,g=Math.max(0,Math.abs(f)-h.halfX),M=Math.max(0,Math.abs(v)-h.halfZ);return g*g+M*M<=t*t})}function Xa(r,e,t,n=.25,i=[]){let s=Math.max(1,Math.ceil(Math.hypot(e.x-r.x,e.z-r.z)/.08));for(let a=0;a<=s;a++){let o=a/s;if(!Nr({x:r.x+(e.x-r.x)*o,z:r.z+(e.z-r.z)*o},t,n,i))return!1}return!0}function fl(r,e,t=.25){let n=null,i=1/0;for(let s=e.bounds.minX+t;s<=e.bounds.maxX-t;s+=.28)for(let a=e.bounds.minZ+t;a<=e.bounds.maxZ-t;a+=.28){let o=(s-r.x)**2+(a-r.z)**2;o<i&&Nr({x:s,z:a},e,t)&&(n={x:s,z:a},i=o)}return n}function Np(r,e,t,n=.25){if(!Nr(r,t,n)||!Nr(e,t,n))return[];if(Xa(r,e,t,n))return[{...e}];let i=.28,s=t.bounds.minX+n,a=t.bounds.minZ+n,o=Math.floor((t.bounds.maxX-n-s)/i)+1,h=Math.floor((t.bounds.maxZ-n-a)/i)+1,l=S=>({x:s+S%o*i,z:a+Math.floor(S/o)*i}),d=Array.from({length:o*h},(S,w)=>Nr(l(w),t,n));function f(S){return d.map((A,R)=>({ok:A,key:R,distance:Math.hypot(l(R).x-S.x,l(R).z-S.z)})).filter(A=>A.ok).sort((A,R)=>A.distance-R.distance).find(A=>Xa(S,l(A.key),t,n))?.key}let v=f(r),g=f(e);if(v===void 0||g===void 0)return[];let M=[v],_=new Map([[v,null]]);for(let S=0;S<M.length&&!_.has(g);S++){let w=M[S],A=w%o,R=Math.floor(w/o),O=[A>0?w-1:-1,A+1<o?w+1:-1,R>0?w-o:-1,R+1<h?w+o:-1];for(let H of O)H>=0&&d[H]&&!_.has(H)&&Xa(l(w),l(H),t,n)&&(_.set(H,w),M.push(H))}if(!_.has(g))return[];let u=[e];for(let S=g;S!==null;S=_.get(S))u.unshift(l(S));let m=[],x=r;for(let S=0;S<u.length;){let w=S;for(;w+1<u.length&&Xa(x,u[w+1],t,n);)w++;m.push(u[w]),x=u[w],S=w+1}return m}function N0(r,e,t){let n=new An;r.add(n),n.visible=!1;let i=null,s="",a="",o=null,h="",l={x:.8,z:2},d=[],f="idle",v="idle",g=4,M=0,_=1,u=.25,m=0,x=!1,S=0,w=null,A=0,R=0,O=0,H=null,U="",j=!1,J=0,Q=0,$=0;function ie(Ee){let Me=_;i?.dispose(),_=Ee.height||1,u=.25*_,n.scale.setScalar(_),i=Up(n,o.presentation.module),_!==Me&&(h="")}function ae(){return{phase:v,goal:f,blocked:x,facing:n.rotation.y,position:{...l},target:d.at(-1)||null,visible:n.visible,label:o?x?w?.desk?"在空处等一会儿，书桌前暂时过不去":"书桌收起了，先在小屋里歇一会儿":j?"被轻轻抱起了":v==="seated"?`在书桌旁翻看${o.work?"「"+o.work.title+"」":"手账"}`:v==="walking"?f==="desk"?"走向书桌":"在屋里走走":"在小屋里歇一会儿":"当前没有入屋角色",ref:o?.work?.ref||null,appearance:s?JSON.parse(s):null,presentation:o?.presentation?.mode||null,modelReady:i?.ready??null,modelFailed:i?.failed??!1}}function he(){let Ee=ae(),Me=JSON.stringify([Ee.phase,Ee.goal,Ee.blocked,Ee.label,Ee.visible]);Me!==U&&(U=Me,t?.(Ee))}function ne(){if(!(!o||!w)){if(x=!1,d=[],!Nr(l,w,u)&&(v==="seated"&&w.desk&&h||(l=fl(l,w,u)),!l)){l={x:.8,z:2},n.visible=!1,x=!0;return}if(f==="desk"&&w.desk){let Ee=w.desk.approach,Me=w.desk.seat;if(Xa(Ee,Me,w,u,["desk"])&&(d=Np(l,Ee,w,u),d.length)){d.push({x:Me.x,z:Me.z,dock:!0}),v="walking";return}x=!0}else f==="desk"&&(x=!0);v="idle",g=12,M=0}}function de(){let Ee=e(),Me=JSON.stringify(Ee);if(Me===h)return;let _e=v==="seated";w=Ee,h=Me,_e&&(v="idle",l=fl(l,w,u)||l),ne()}function ye(Ee){Ee?.presentation?.mode!=="ysm"&&(Ee=null);let Me=o,_e=Ee?JSON.stringify(Ee.appearance):"";if(o=Ee,!Ee&&Me&&(i?.dispose(),i=null,a=""),!Ee){j=!1,J=0,Q=0,$=0,n.rotation.z=0,n.visible=!1,d=[],v="idle",f="idle",h="",R=0,O=0,H=null,M=0,he();return}let Fe=Ee.presentation.id;(_e!==s||Fe!==a)&&(s=_e,a=Fe,ie(Ee.appearance)),f=Ee.work?"desk":"idle";let Pe=f!==(Me?.work?"desk":"idle")||JSON.stringify(Me?.work?.ref)!==JSON.stringify(Ee.work?.ref);de(),Pe&&(v==="seated"&&(l=w.desk?.approach||fl(l,w,u)||l,v="idle"),ne()),n.visible=!0,he()}function ke(Ee,{paused:Me=!1,reduced:_e=!1,viewer:Fe=null}={}){if(!o)return!1;let Pe=n.visible;if(n.visible=!Me,Me)return Pe;let He=Math.min(1,Math.max(0,Ee));A-=He,Fe&&(H=Fe),R=_e?0:Math.max(0,R-He),_e&&($=0);let $e=0;if(A<=0&&(de(),A=.5),x&&!Nr(l,w,u)&&(n.visible=!1),!n.visible)return he(),Pe;if(!j&&!_e&&$>0&&($=Math.max(0,$-He),$===0&&(R=3.2)),v==="idle"&&f!=="desk"&&!_e&&!j&&(g-=He,g<=0)){let Ie=[{x:.8,z:2.5},{x:1.8,z:-.5},{x:-.6,z:.3},{x:2.6,z:3.6}],we=Ie[S++%Ie.length];d=Np(l,we,w,u),d.length?v="walking":g=8}if(v==="walking"&&!j){if(_e)l={...d.at(-1)},d=[];else{let Ie=0,we=l;for(let De of d)Ie+=Math.hypot(De.x-we.x,De.z-we.z),we=De;let Ae=R>.4?0:.85*Math.min(1,.22+Ie/.65),Ce=Ae*He+(O-Ae)*(1-Math.exp(-6*He))/6;for(O=yt.damp(O,Ae,6,He);d.length&&Ce>0;){let De=d[0],Qe=Math.hypot(De.x-l.x,De.z-l.z);m=Math.atan2(De.x-l.x,De.z-l.z),Qe<=Ce?(l={x:De.x,z:De.z},d.shift(),Ce-=Qe,$e+=Qe):(l.x+=(De.x-l.x)/Qe*Ce,l.z+=(De.z-l.z)/Qe*Ce,$e+=Ce,Ce=0)}}d.length||(v=f==="desk"&&w.desk?"seated":"idle",g=14)}let D=v==="seated",L=M;(v!=="walking"||_e)&&(O=0),M=_e?Number(D):yt.damp(M,Number(D),6,He),D&&(m=w.desk.angle);let re=H?Math.atan2(H.x-l.x,H.z-l.z):m,q=R>.4&&!D?re:m,z=Math.atan2(Math.sin(q-n.rotation.y),Math.cos(q-n.rotation.y))*(_e?1:1-Math.exp(-5*He));n.rotation.y+=z;let ee=w.desk?(w.desk.seat.y-.76*_)*M:0;_e?(J=j?.82*_:0,Q=0,n.rotation.z=j?-.11:0):(J=yt.damp(J,j?.82*_:0,j?10:11,He),Q=Math.max(0,Q-He),n.rotation.z=yt.damp(n.rotation.z,j?-.11:0,j?8:10,He));let te=Q>0?Math.sin((.46-Q)/.46*Math.PI*3)*Math.sin((.46-Q)/.46*Math.PI)*.045:0;n.scale.set(_*(1-te),_*(1+te),_*(1-te)),n.position.set(l.x,ee+J+Math.max(0,te),l.z);let be=Math.atan2(Math.sin(re-n.rotation.y),Math.cos(re-n.rotation.y)),xe=H?-Math.atan2(H.y-(n.position.y+1.55*_),Math.hypot(H.x-l.x,H.z-l.z)):0,pe=i.pose(He,{distance:$e,speed:He>0?$e/He:O,sitting:M,attention:R,gazeYaw:be,gazePitch:yt.clamp(xe,-.3,.3),turnRate:He>0?z/He:0,reduced:_e,reading:!!o.work});return he(),Pe!==n.visible||$e>0||pe||L!==M}return{setContext:ye,tick:ke,getState:ae,get meshes(){return i?.meshes||[]},canPickUp(){return!!(o&&n.visible&&!x&&!j)},pickUp(){return!o||!n.visible||x||j?!1:(j=!0,$=0,R=0,O=0,d=[],v="held",he(),!0)},moveHeld(Ee){if(!j||!Ee||!Number.isFinite(Ee.x)||!Number.isFinite(Ee.z))return!1;let Me={x:yt.clamp(Ee.x,-5.25,5.25),z:yt.clamp(Ee.z,-3.85,5.05)};return l=Nr(Me,w,u)?Me:fl(Me,w,u)||l,he(),!0},putDown(Ee){return j?(j=!1,J=Math.max(J,.36*_),Q=.46,v="idle",g=14,$=.62,Ee&&(H={x:Ee.x,y:Ee.y,z:Ee.z}),f==="desk"&&ne(),he(),!0):!1},greet(Ee){Ee&&(H={x:Ee.x,y:Ee.y,z:Ee.z}),o&&(R=3.2)},dispose(){n.removeFromParent(),i?.dispose()}}}function F0(r,e,t){let n="#354053",i="#b97548",s="#65728a";r.box(0,(-10.5+-.39)/2,.6,16.22,-.39- -10.5,14.18,"#584751"),r.box(0,-.39-.15,.6,16.6,.3,14.54,n);for(let m=0;m<26;m++){let x=(m-12.5)*.63;r.box(x,-.39+.034,.6,.615,.069,14.25,m%3?"#626074":"#716876");for(let S=0;S<4;S++){let w=-1.52-S*1.48;r.box(x,w,7.705,.53,1.04,.06,n);let A=e(m,S,6)>.48?m%4?"#c37748":"#749bb9":"#303d62";r.glowBox(x,w,7.75,.41,.76,.048,A,m%3?"#567e9d":"#7198ab")}}for(let m=0;m<19;m++){let x=(m-9)*.731+.6;for(let S=0;S<4;S++){let w=-1.52-S*1.48;r.box(8.132,w,x,.06,1.04,.618,n);let A=e(m,S,6)<.47?"#323c61":m%3?"#b47449":"#7598b2";r.glowBox(8.169,w,x,.03,.78,.49,A,"#5b799b")}}for(let m of[-.7,-2.21,-3.69,-5.17])r.box(0,m,7.8,16.38,.112,.29,s),r.box(8.16,m,.6,.27,.112,14.51,s);for(let m of[-1,1]){r.box(0,-.204,.6+m*7.08,16.4,.32,.26,"#8c5344",0,!0),r.box(m*8.06,-.204,.6,.26,.32,14.18,"#8c5344",0,!0);for(let x of[.036,.36])r.box(0,x,.6+m*7.08,16.38,.074,.101,n),r.box(m*8.06,x,.6,.101,.074,14.2,n)}function o(m,x){r.box(m,.12,x,.083,.83,.083,n),r.box(m,.542,x,.107,.068,.107,i)}for(let m=-10;m<=10;m++)for(let x of[-1,1])o(m*.806,.6+x*7.08),Math.abs(m)<10&&o(x*8.06,.6+m*.708);let h=[[-8.06,7.68],[0,7.68],[8.06,7.68],[8.06,.6],[8.06,-6.48]];for(let[m,x]of h)r.box(m,.5,x,.113,1.56,.113,n),r.box(m,1.29,x,.174,.095,.174,i);for(let m=1;m<h.length;m++){let[x,S]=h[m-1],[w,A]=h[m];for(let R=0;R<48;R++){let O=(R+.5)/48,H=x+(w-x)*O,U=S+(A-S)*O,j=1.21-1.37*O*(1-O);r.box(H,j,U,x===w?.035:.17,.034,S===A?.035:.15,"#202234"),R%8===4&&(r.box(H,j-.045,U,.069,.115,.069,i),r.glowBox(H,j-.175,U,.128,.152,.128,"#ffd382"),r.lanterns.push([H,j-.175,U]))}}for(let[m,x]of[[-7.2,.6],[-7.2,4.3],[7.04,4.7],[7.04,-2.68],[-5.72,6.74],[-3.36,6.74],[.7,6.74],[3.04,6.74],[5.4,6.74]]){r.box(m,-.052,x,1.98,.54,.75,"#8b4731");for(let S of[-.21,.2])r.box(m,S,x,2.08,.094,.81,S>0?i:n,0,!0);for(let S=-2;S<=2;S++){let w=m+.4*S,A=.53+e(m,S)*.33;if(r.shrub(w,x,A,S+5,.26,["#18343d","#296053","#388775","#90a956"]),S%2===0&&r.flowerCluster(w,x,.76,S+8,["#ffc454","#ff6a50","#eca39c"],.24+A*.28),!(x<6||S%2)){r.box(w,.27,7.39,.26,.15,.86,"#326e56");for(let R=0;R<3+e(S,m)*6;R++)r.box(w+R%2*.092,.25-R*.148,7.884,.205,.205,.185,R%3?"#44956a":"#8eb951")}}}r.windowBox(-3.6,-4.78,n,s,"#597b58","#74926c","#e49d6a","#eed29d");let l=[],d=[];function f(m,x,S,w,A,R){let O=["#51597a","#3e526d","#756378","#4f677f","#635c79"],H=O[A%O.length],U=A%2?"#2c374f":"#44506e",j=A%3===1,J=S*.86,Q=Math.floor((w- -10.5-.28)/.99);r.box(m,(w+-10.5)/2,x,S,w- -10.5,J,H),r.box(m,w,x,S+.12,.18,J+.12,U,0,!0),r.box(m,w+.115,x,S-.21,.085,J-.21,"#697690",0,!0);for(let $ of[!0,!1]){let ie=$?S:J,ae=Math.floor(ie/(j?.61:.76)),he=!$&&m>0?-1:1,ne=(de,ye,ke,Ee,Me,_e,Fe,...Pe)=>{$?de(m+ye,ke,x+he*(J/2+Ee),Me,_e,Fe,...Pe):de(m+he*(S/2+Ee),ke,x+ye,Fe,_e,Me,...Pe)};for(let de=0;de<Q;de++){let ye=w-.59-de*.99;ne(r.box,0,ye,.018,ie-.2,j?.73:.54,.055,U),R&&!j&&de%2===0&&ne(r.box,-.07,ye-.319,.115,ie*.84,.096,.34,"#8b8291");for(let ke=0;ke<ae;ke++){let Ee=e(ke+A*19,de,$?3:8);if(!R&&Ee<.4)continue;let Me=((ke+.5)/ae-.5)*(ie-.22),_e=(ie-.22)/ae*(j?.86:.68),Fe=Ee>.65?"#91bed5":Ee>.3?"#638baa":"#475d82",Pe=Ee>.9?"#ffe5a3":"#ffab64",He=Ee>.9?"#afeaf7":"#61a2cf",$e=Ee>(j?.68:.51),D=j||(A+ke+de)%5===0?He:Pe;ne(r.glowBox,Me,ye,.058,_e,j?.55:.405,.038,$e?D:"#343962",Fe)}}if(R&&j)for(let de of[-1,1])ne(r.glowBox,de*(ie/2-.1),w-2.35,.09,.04,4.62,.03,"#4fe6ff",s)}if(A%7===0||A===5){for(let $=0;$<3;$++){let ie=S*(.83-.195*$);r.box(m,w+.45+$*.58,x,ie,.61,ie*.81,U,0,!0),r.glowBox(m,w+.583+$*.58,x,ie+.04,.088,ie*.81+.04,"#73defd","#a2c8db")}r.box(m,w+2.49,x,.091,1.32,.091,s),r.glowBox(m,w+3.2,x,.172,.17,.172,"#ff475a")}else if(r.box(m-.45,w+.51,x-.13,S*.44,.74,J*.48,"#626c85",0,!0),A%3===0&&(r.glowBox(m,w-.13,x,S+.06,.085,J+.065,"#ff6389",s),R&&d.push([m,w-.13,x+J/2])),R)for(let $ of[-.58,.35])r.box(m+.77,w+.41,x+$,.63,.5,.63,"#9395a0"),r.box(m+.77,w+.674,x+$,.46,.042,.46,n)}for(let m of[-9.43,9.43]){r.box(m,-10.5+.02,0,2.4,.04,42,"#262b43");for(let x=-14;x<=14;x++){r.box(m,-10.5+.05,x*1.4,.055,.02,.7,"#f7b264");let S=x%2?1:-1;r.glowBox(m+S*.64,-10.5+.24,x*1.4,.143,.116,.44,S>0?"#ff4757":"#ffde92")}}let v=0;for(let m of[12.72,17.68,23.5]){let x=m<13;for(let S=-2;S<=2;S++){let w=S*4.9,A=x?[-1.7,-3.1,.76,-2.36,-1.6][S+2]:e(S,m,7)*8.4-2.8;f(-m,w,3.8,A,v++,x),f(x&&S===-2?-8.72:w,-m+1.55,3.51,x?[-2.7,-.5,1.29,-2.7,1.24][S+2]:A+1.5,v++,x)}}for(let m=-2;m<=2;m++)f(14,m*4.7,3.84,-3+e(m,8)*2.85,v++,!0);let g=6.98,M=-7.94;r.box(g,-5.17,M,2.46,10.66,2.06,"#435470"),r.box(g,.19,M,2.74,.27,2.39,s,0,!0);for(let m=0;m<16;m++){let x=.81-.035*m,S=.43+m*.206,w=Math.floor(m/4)%2?"#ebd1bb":"#da5e49";for(let A of[-x,x])for(let R of[-x,x])r.glowBox(g+A,S,M+R,.135,.212,.135,"#d14735",w);m%4===2&&r.box(g,S,M,2*x+.21,.093,2*x+.21,s);for(let A=0;A<4;A++){let R=x*(1-(m%4*4+A)/8),O=S-.077+A*.052;for(let H of[-1,1])r.glowBox(g+R*H,O,M+x,.115,.067,.069,"#ad4933",w),r.glowBox(g+x,O,M+R*H,.069,.067,.115,"#ad4933",w)}}r.box(g,3.94,M,1.37,.65,1.37,n);for(let m of[3.67,4.21])r.glowBox(g,m,M,1.55,.115,1.55,"#ff8768","#de5e3d");r.glowBox(g,3.94,M,1.405,.224,1.405,"#ffdf8e","#658fa2");for(let m=0;m<7;m++){let x=.5-m*.062;r.glowBox(g,4.39+m*.271,M,x,.274,x,m%2?"#ffe3c0":"#ff6145",m%2?"#ecd2c0":"#ce3637")}l.push([g,6.02,M]);let _=-12.72,u=.07;for(let m of[-.64,.64])for(let x of[-.64,.64])r.box(_+m,1.46,u+x,.143,1.34,.143,n);r.box(_,2.17,u,2.24,.175,2.24,n);for(let m=-2;m<=2;m++){let x=Math.abs(m)===2?1.06:Math.abs(m)===1?1.82:2.02;r.box(_+m*.396,3.18,u,.396,1.89,x,m%2?"#ac6a44":"#c28756");for(let S of[2.49,3.2,3.92])r.box(_+m*.396,S,u,.428,.092,x+.053,n)}for(let m=0;m<4;m++)r.box(_,4.22+m*.15,u,2.2-m*.53,.16,2.2-m*.53,s,0,!0);r.glowBox(_,4.88,u,.15,.15,.15,"#ff6c43"),l.push([_,4.88,u]),t?.(r.group,l,3.6,"#ff4460"),t?.(r.group,d,5.3,"#ff4783")}var kh=[-12.7,.1],Op=[[11.5,-11.8,1.4],[-14.2,-3.5,1.1],[15.5,9.8,1.2],[-10.5,10.5,1]];function Bp(r,e){return(Math.hypot((r-.22)/8.67,(e-.27)/7.32)-1)*7.7+.19*Math.sin(1.46*r+.31*e)+.21*Math.cos(e*1.8)}function Jv(r,e){let t=Math.min(Bp(r,e),Math.hypot(r-kh[0],e-kh[1])-1.78);for(let[n,i,s]of Op)t=Math.min(t,Math.hypot(r-n,e-i)-s);return t}var Fp=[[-24,-10],[-9,-8.6],[2,-8.1],[7.4,-6.6],[9.88,-3.04],[9.22,1.35],[9.68,4.82],[7.34,8.33],[3.2,9.28],[.5,8.34],[-2.46,8.95],[-5.55,8.16],[-8.8,9.26],[-12.71,8.8],[-17.3,12.49],[-24,12.9]];function ml(r,e){let t=1/0;for(let n=1;n<Fp.length;n++){let[i,s]=Fp[n-1],[a,o]=Fp[n],h=a-i,l=o-s,d=yt.clamp(((r-i)*h+(e-s)*l)/(h*h+l*l),0,1),f=r-i-h*d,v=e-s-l*d;t=Math.min(t,f*f+v*v)}return 1.24+.14*Math.sin(r*1.27+e)-Math.sqrt(t)}function zp(r,e){let t=2.26-Math.hypot((r+3.1)*.39,e-8.75),n=1.5-Math.hypot((r-1.84)*.34,e-8.64),i=2.64-Math.hypot((r-7.37)*.87,(e-7.37)*.8);return Math.max(t,n,i)+Math.sin(r*1.32-e*.71)*.15}function Kv(r,e,t,n){let i=[],s=[],a=[],o=Math.ceil(t/e),h=o*2+1,l=f=>n&&Math.abs(f)===o?Math.sign(f)*105:f*e;for(let f=-o;f<=o;f++)for(let v=-o;v<=o;v++){let g=l(v),M=l(f),_=r(g,M);if(i.push(g,0,M),s.push(_),v===-o||f===-o)continue;let u=s.length-1,m=u-h-1;!n&&_+s[m]+s[u-1]+s[m+1]<0||a.push(m,u-1,u,m,u,m+1)}let d=new Lt;return d.setAttribute("position",new tt(i,3)),d.setAttribute("shore",new tt(s,1)),d.setIndex(a),d.computeVertexNormals(),d}var $v=`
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
`;function Qv(r){let e=new As;return e.onBeforeCompile=t=>{Object.assign(t.uniforms,r),t.vertexShader=`attribute float shore; varying vec3 vWater; varying vec4 vMirror;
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
      `)},e}var O0={coastal:{depth:Jv,step:.48,extent:23,deep:"#034a87",shallow:"#20c9b4",kind:0,speed:.81,chop:1.2},cabin:{depth:ml,step:.32,extent:24,deep:"#114658",shallow:"#45a897",kind:1,speed:.91,chop:.83},washitsu:{depth:zp,step:.26,extent:12,deep:"#0c4346",shallow:"#398973",kind:2,speed:.48,chop:.52}};function B0(r,e){let t=new Vn(400,256),n={tide:{value:0},chop:{value:0},waterKind:{value:0},daylight:{value:1},sunset:{value:0},reflection:{value:t.texture},reflectionStrength:{value:1},deepWater:{value:new Ze},shallowWater:{value:new Ze},lamps:{value:Array.from({length:4},()=>new P)},koi:{value:Array.from({length:3},()=>new sn)},rain:{value:0}},i=Qv(n),s=new Rn,a=new at().makeScale(1,-1,1).setPosition(0,2*e,0),o=new P(-1,1,1),h=new at,l=new at,d=new Ze,f=new Ze,v=new nl("#ffffff",2.6);s.matrixAutoUpdate=!1,s.layers.set(1),v.layers.set(1),r.add(v);let g=!0,M=null,_=new Map;function u(x,S,w,A,R,O){let H=Math.sin(O),U=Math.cos(O),j=Math.hypot(A*H,R*U);n.koi.value[x].set(S+A*U,w+R*H,-A*H/j,R*U/j)}function m(x){return M?(n.tide.value=x*M.speed,M===O0.washitsu&&(u(0,-3.43,8.88,2.91,.87,x*.37+2.52),u(1,-3.05,8.41,2.7,-.72,x*.3+.13),u(2,7.19,7.33,1.43,1.74,x*.35+3.26)),!0):!1}return{setWorld(x,S,w,A,R){if(M=O0[x],!M)return;if(!_.has(x)){let U=Kv(M.depth,M.step,M.extent,x==="coastal"),j=new Wt(U,i);j.position.y=e,j.receiveShadow=!0,S.mesh.layers.enable(1),S.glowMesh?.layers.enable(1),S.snowCaps.layers.enable(1),S.group.add(j),_.set(x,j)}let O=A==="rain"||A==="storm",H={night:0,dusk:.64,day:1,dawn:.78}[w];n.waterKind.value=M.kind,m(R),n.rain.value=A==="storm"?1:O?.65:0,n.lamps.value.forEach((U,j)=>{let J=S.lanterns[j];J?U.set(J[0],J[1]-e,J[2]):U.set(0,0,-200)}),n.deepWater.value.set(M.deep),n.shallowWater.value.set(M.shallow),n.daylight.value=H*(O?.57:1),n.sunset.value=w==="dusk"||w==="dawn"?1:0,n.chop.value=M.chop*(O?1.72:1),f.set({day:"#518dc5",dusk:"#c17585",dawn:"#fcaa95",night:"#293b63"}[w]),O&&f.multiplyScalar(.51),g=!0},tick:m,capture(x,S,w=1,A=!1){if(!M||(n.reflectionStrength.value=A?0:w,!n.reflectionStrength.value)||(S.updateMatrixWorld(),!g&&h.equals(S.matrixWorld)&&l.equals(S.projectionMatrix)))return;s.matrix.copy(a).multiply(S.matrixWorld).scale(o),s.projectionMatrix.copy(S.projectionMatrix),s.matrixWorldNeedsUpdate=!0;let R=x.getRenderTarget(),O=x.getClearAlpha(),H=x.shadowMap.needsUpdate;x.getClearColor(d);try{x.shadowMap.needsUpdate=!1,x.setRenderTarget(t),x.setClearColor(f,1),x.render(r,s),h.copy(S.matrixWorld),l.copy(S.projectionMatrix),g=!1}finally{x.setRenderTarget(R),x.setClearColor(d,O),x.shadowMap.needsUpdate=H}},dispose(){t.dispose(),i.dispose();for(let x of _.values())x.geometry.dispose()}}}function k0(r,e){let t=new An;t.name="preview-courtyard",r.add(t);let n=new si(1,1,1),i=-.735,s=B0(t,i+.048),a=(I,fe,X=0)=>{let W=Math.sin(I*127.1+fe*311.7+X*73.9)*43758.5453;return W-Math.floor(W)},o=(I,fe,X=0)=>I>-6.12-X&&I<6.12+X&&fe>-4.72-X&&fe<5.92+X,h=[[7.25,1.25],[8.6,1.25],[9.15,3.6],[8.6,6.4],[9.8,9.2],[13.2,12.6],[18.5,15.2]];function l(I,fe){let X=1/0;for(let W=1;W<h.length;W++){let[Y,Z]=h[W-1],[le,K]=h[W],Ue=le-Y,Ne=K-Z,ve=Math.max(0,Math.min(1,((I-Y)*Ue+(fe-Z)*Ne)/(Ue*Ue+Ne*Ne)));X=Math.min(X,Math.hypot(I-Y-Ue*ve,fe-Z-Ne*ve))}return X}let d=new Uint8Array(new Uint32Array([287454020]).buffer)[0]===68;function f(I,fe,X){return d?(4278190080|X<<16|fe<<8|I)>>>0:(I<<24|fe<<16|X<<8|255)>>>0}function v(I,fe){let X=new Ze(I),W=new Ze(fe),Y=new Ze,Z=new Uint32Array(256);for(let le=0;le<256;le++){let K=Y.copy(X).lerp(W,le/255).getHex();Z[le]=f(K>>16&255,K>>8&255,K&255)}return Z}function g(I,fe,X,W,Y,Z,le){for(let K=0;K<Z;K++){let Ue=(W+K)*fe+X;for(let Ne=0;Ne<Y;Ne++)I[Ue+Ne]=le}}function M(I,fe,X=3){let W=document.createElement("canvas");W.width=W.height=I;let Y=W.getContext("2d"),Z=Y.createImageData(I,I);fe(new Uint32Array(Z.data.buffer),I),Y.putImageData(Z,0,0);let le=new Mi(W);return le.colorSpace=wn,le.wrapS=le.wrapT=ya,le.repeat.set(X,X),le}let _={},u={meadow:()=>M(512,(I,fe)=>{let X=v("#285d4d","#83a854");for(let W=0;W<fe;W+=4)for(let Y=0;Y<fe;Y+=4){let Z=W/fe*54,le=Y/fe*54,K=.43+Math.sin(Z*.47+le*.16)*.18+Math.cos(le*.37-Z*.29)*.13+a(Z,le)*.14,Ue=K<=0?0:K>=1?255:K*255+.5|0;g(I,fe,W,Y,4,4,X[Ue])}},6),forest:()=>M(512,(I,fe)=>{let X=v("#3b5239","#677d50");for(let W=0;W<fe;W+=4)for(let Y=0;Y<fe;Y+=4){let Z=W/fe*64,le=Y/fe*64,K=.42+Math.sin(Z*.31+le*.25)*.22+Math.cos(Z*.18-le*.27)*.16+a(Z,le,2)*.14,Ue=K<=0?0:K>=1?255:K*255+.5|0;g(I,fe,W,Y,4,4,X[Ue])}},3),alpine:()=>M(512,(I,fe)=>{let X=v("#b4c4d0","#e8eff4");for(let W=0;W<fe;W+=4)for(let Y=0;Y<fe;Y+=4){let Z=W/fe*30,le=Y/fe*30,Ue=.5+Math.sin(Z*.28+le*.19)*.28+Math.cos(le*.31-Z*.14)*.18+a(Z,le,7)*.08,Ne=Ue<=0?0:Ue>=1?255:Ue*255+.5|0;g(I,fe,W,Y,4,4,X[Ne])}},2),city:()=>M(256,(I,fe)=>{let X=v("#3b414a","#525a66");for(let W=0;W<fe;W+=4)for(let Y=0;Y<fe;Y+=4){let Z=W%32===0||Y%32===0?.18:0,le=.35+a(W,Y,5)*.35+Z,K=le<=0?0:le>=1?255:le*255+.5|0;g(I,fe,W,Y,4,4,X[K])}},6),zen:()=>M(512,(I,fe)=>{let X=v("#cfc9b7","#e3decb");for(let W=0;W<fe;W+=2)for(let Y=0;Y<fe;Y+=4){let le=(Math.sin(Y/fe*Math.PI*36+Math.sin(W/fe*Math.PI*4)*1.4)*.5+.5)*.72+a(W,Y,9)*.22,K=le<=0?0:le>=1?255:le*255+.5|0;g(I,fe,W,Y,2,4,X[K])}},4),snow:()=>M(256,(I,fe)=>{let X=v("#d8e3e8","#f6f9f7");for(let W=0;W<fe;W+=4)for(let Y=0;Y<fe;Y+=4){let Z=.4+a(W,Y)*.6,le=Z<=0?0:Z>=1?255:Z*255+.5|0;g(I,fe,W,Y,4,4,X[le])}},3)},m=new Si(210,210),x=new oi({roughness:.96}),S=new Wt(m,x);S.rotation.x=-Math.PI/2,S.position.y=i,S.receiveShadow=!0,t.add(S);let w=[n,m],A=[x],R=[],O={};function H(I){let fe=new An;fe.name=`world-${I}`,fe.visible=!1,t.add(fe);let X=[],W=[],Y=[],Z=[],le=(Xe,Je,ue,Ve,rt,mt,Le,Ke=0,st=!1)=>X.push({x:Xe,y:Je,z:ue,w:Ve,h:rt,d:mt,tint:Le,angle:Ke,snowCap:st}),K=(Xe,Je,ue,Ve,rt,mt,Le="#ffe0a1",Ke)=>Y.push({x:Xe,y:Je,z:ue,w:Ve,h:rt,d:mt,tint:Le,daylight:Ke});function Ue(Xe,Je){for(let ue=-6.3;ue<=6.35;ue+=.5)for(let Ve of[-4.88,6.06])le(ue,i+.028,Ve,.48,.095,.44,a(ue,Ve)>.5?Xe:Je);for(let ue=-4.4;ue<=5.8;ue+=.5)for(let Ve of[-6.32,6.32])Ve>0&&ue>-.3&&ue<2.75||le(Ve,i+.028,ue,.44,.095,.48,Xe);le(7.32,-.632,1.25,.64,.19,2.6,Je,0,!0)}function Ne(Xe,Je,ue="#8f7252",Ve="#6f563d",rt="#779267",mt="#8aa376",Le="#ddb2b0",Ke="#e7c7a0"){le(Xe,1.42,Je,2.46,.21,.36,ue,0,!0),le(Xe,1.54,Je,2.38,.04,.29,Ve,0,!0);for(let st of[-.88,.88])le(Xe+st,1.2,Je+.02,.11,.44,.11,Ve,0,!0);for(let st=0;st<9;st++){let jt=Xe-1.04+st*.26,wt=Je+(a(st,71)-.5)*.18,Ct=.22+a(st,72)*.24;le(jt,1.58+Ct/2,wt,.055,Ct,.055,st%2?rt:mt,0,!0),le(jt,1.62+Ct,wt,.16,.13,.16,st%3?Le:Ke,0,!0),le(jt-.07,1.56+Ct*.45,wt+.02,.1,.075,.085,st%2?mt:rt,0,!0)}le(Xe+.56,1.56,Je+.21,.24,.04,.22,Ve,0,!0),le(Xe+.56,1.65,Je+.28,.13,.15,.13,Ve,0,!0),K(Xe+.56,1.76,Je+.28,.1,.13,.1,"#ffdfa0"),le(Xe+.56,1.84,Je+.28,.19,.048,.19,Ve,0,!0)}function ve(Xe,Je,ue=1,Ve="#9d9a84",rt="#5f4a35",mt="#ffe0a1"){let Le=i;le(Xe,Le+.1*ue,Je,.49*ue,.2*ue,.49*ue,Ve,0,!0),le(Xe,Le+.4*ue,Je,.22*ue,.5*ue,.22*ue,rt);for(let Ke of[.62,1.08])le(Xe,Le+Ke*ue,Je,.5*ue,.09*ue,.5*ue,rt,0,!0);for(let Ke of[-.18,.18])for(let st of[-.18,.18])le(Xe+Ke*ue,Le+.85*ue,Je+st*ue,.055*ue,.42*ue,.055*ue,rt);K(Xe,Le+.85*ue,Je,.33*ue,.39*ue,.33*ue,mt),W.push([Xe,Le+.85*ue,Je]),le(Xe,Le+1.17*ue,Je,.36*ue,.115*ue,.36*ue,Ve,0,!0),le(Xe,Le+1.27*ue,Je,.14*ue,.11*ue,.14*ue,rt,0,!0)}let me=["#214f41","#326946","#4a8654","#79a448","#a5bc5d"];function G(Xe,Je,ue,Ve,rt,mt){let Le=mt.length-1;for(let Ke=0;Ke<3;Ke++){let st=[.73,.92,.63][Ke]*Ve,jt=Xe+(a(rt,Ke)-.5)*Ve*.34,wt=ue+(a(Ke,rt)-.5)*Ve*.26,Ct=Je+Ke*.39*Ve,Jt=mt[Math.min(Le,Ke+(rt%3===0?1:0))];le(jt,Ct,wt,st*2,Ve*.49,st*1.27,Jt,0,!0),le(jt,Ct+.014,wt,st*1.32,Ve*.47,st*2,Jt,0,!0);for(let T=0;T<6;T++){let ot=T*Math.PI/3+rt+Ke,Mt=jt+Math.cos(ot)*st,xn=wt+Math.sin(ot)*st,wi=(.29+a(rt+T,Ke)*.33)*Ve,F=Math.min(Le,Ke+Math.floor(a(rt,T,Ke)*2.8));le(Mt,Ct+Ve*(a(T,Ke,rt)-.35)*.3,xn,wi,wi*.85,wi,mt[F],0,!0)}}le(Xe,Je+Ve*1.05,ue,.86*Ve,.24*Ve,.92*Ve,mt[Le-1],0,!0)}function Bt(Xe,Je,ue,Ve,rt=me,mt="#714733"){le(Xe,i+1.47*ue,Je,.39*ue,2.94*ue,.39*ue,mt),le(Xe,i+.37*ue,Je,.53*ue,.74*ue,.53*ue,mt);for(let Le=0;Le<4;Le++){let Ke=Le*Math.PI/2+Ve,st=Math.cos(Ke)*ue,jt=Math.sin(Ke)*ue,wt=i+(1.23+Le*.26)*ue;for(let Ct=0;Ct<3;Ct++)le(Xe+st*(.15+Ct*.28),wt+Ct*.29*ue,Je+jt*(.15+Ct*.28),.39*ue,.42*ue,.39*ue,mt);G(Xe+st*.92,wt+ue*.87,Je+jt*.92,ue*(.68+a(Ve,Le)*.42),Ve+Le,rt)}G(Xe,i+3.02*ue,Je,1.14*ue,Ve+7,rt)}function gn(Xe,Je,ue,Ve,rt=["#2d4e3e","#386049","#477255","#244033","#568160"],mt="#5d4736"){le(Xe,i+1.5*ue,Je,.26*ue,3*ue,.26*ue,mt);for(let Le=0;Le<7;Le++){let Ke=(1.88-Le*.244)*ue,st=i+(1.22+Le*.64)*ue,jt=rt[Le%3];le(Xe,st,Je,1.8*Ke,.82*ue,1.18*Ke,jt,0,!0),le(Xe,st+.048,Je,1.2*Ke,.78*ue,1.85*Ke,jt,0,!0);for(let wt=0;wt<10;wt++){let Ct=wt*Math.PI/5+Ve+Le,Jt=Xe+Math.cos(Ct)*Ke*.81,T=Je+Math.sin(Ct)*Ke*.81,ot=Ke*(.32+.3*a(wt,Ve,Le));le(Jt,st-a(Ve,Le,wt)*.24,T,ot,.49*ue,ot,rt[(wt+Le)%rt.length],0,!0)}}le(Xe,i+5.65*ue,Je,.32*ue,.65*ue,.32*ue,rt[2],0,!0)}function qt(Xe,Je,ue=1,Ve=0,rt=["#fff1c7","#ff9c84","#ffc342"],mt=i){for(let Le=0;Le<3;Le++){let Ke=Xe+(a(Le,Ve,2)-.5)*.58*ue,st=Je+(a(Le,3,Ve)-.5)*.48*ue,jt=(.25+a(Le,Ve,4)*.27)*ue,wt=mt+jt;le(Ke,mt+jt/2,st,.043*ue,jt,.043*ue,"#578446"),le(Ke-.058*ue,mt+jt*.44,st,.17*ue,.08*ue,.103*ue,"#90b349",Ve+Le);let Ct=rt[(Le+Math.floor(Ve))%rt.length];le(Ke,wt,st,.23*ue,.1*ue,.1*ue,Ct,0,!0),le(Ke,wt+.009,st,.1*ue,.104*ue,.23*ue,Ct,0,!0),le(Ke,wt+.068*ue,st,.09*ue,.058*ue,.09*ue,"#f8ad2e")}}function En(Xe,Je,ue,Ve,rt=i,mt=me){let Le=rt+.11*ue;le(Xe,Le,Je,ue,.32*ue,.85*ue,mt[0],0,!0);for(let Ke=0;Ke<7;Ke++){let st=Ke*2.4+Ve,jt=Ke*ue*.082,wt=(.28+a(Ve,Ke)*.28)*ue,Ct=(1.18-Ke*.105)*wt;le(Xe+Math.sin(st)*jt,Le+Ct*.55,Je+Math.cos(st)*jt,wt,Ct,.89*wt,mt[1+Math.floor(a(Ke,Ve)*(mt.length-1))],0,!0)}}function _n(Xe){W.length&&e?.(fe,W,I==="loft"?4.25:5.6);let Je=new oi({roughness:Xe.roughness??.96,metalness:Xe.metalness??.02});A.push(Je);let ue=new In(n,Je,Math.max(1,X.length)),Ve=new at,rt=new P,mt=new un,Le=new P,Ke=new Ze;X.forEach((Mt,xn)=>{rt.set(Mt.x,Mt.y,Mt.z),Le.set(Mt.w,Mt.h,Mt.d),mt.setFromAxisAngle(bn.DEFAULT_UP,Mt.angle),ue.setMatrixAt(xn,Ve.compose(rt,mt,Le)),ue.setColorAt(xn,Ke.set(Mt.tint))}),ue.count=X.length,ue.castShadow=!0,ue.receiveShadow=!0,ue.computeBoundingSphere(),fe.add(ue),R.push(ue);let st=null,jt=null,wt=null;if(Y.length&&(jt=new Pn({color:"#ffffff",toneMapped:!1}),A.push(jt),st=new In(n,jt,Y.length),Y.forEach((Mt,xn)=>{rt.set(Mt.x,Mt.y,Mt.z),Le.set(Mt.w,Mt.h,Mt.d),mt.identity(),st.setMatrixAt(xn,Ve.compose(rt,mt,Le)),st.setColorAt(xn,Ke.set(Mt.tint))}),st.computeBoundingSphere(),fe.add(st),R.push(st),I==="loft")){let Mt=st.instanceColor,xn=Mt.array.slice();Y.forEach((ce,Se)=>{ce.daylight&&st.setColorAt(Se,Ke.set(ce.daylight))});let wi=Mt.array.slice(),F;wt=ce=>{if(F===ce)return;F=ce;let Se={day:0,dawn:.28,dusk:.73,night:1}[ce];for(let Re=0;Re<wi.length;Re++)Mt.array[Re]=yt.lerp(wi[Re],xn[Re],Se);Mt.needsUpdate=!0}}let Ct=new Map;X.filter(Mt=>Mt.snowCap).forEach(Mt=>{let xn=`${Mt.x.toFixed(1)}:${Mt.z.toFixed(1)}`;(!Ct.has(xn)||Ct.get(xn).y<Mt.y)&&Ct.set(xn,Mt)});let Jt=new oi({color:"#ffffff",roughness:.96});A.push(Jt);let T=new Ze("#edf4f6"),ot=new In(n,Jt,Math.max(1,Ct.size));Ct.size===0&&ot.setColorAt(0,T),[...Ct.values()].forEach((Mt,xn)=>{rt.set(Mt.x,Mt.y+Mt.h/2+.026,Mt.z),Le.set(Mt.w*1.01,.064,Mt.d*1.01),mt.identity(),ot.setMatrixAt(xn,Ve.compose(rt,mt,Le)),ot.setColorAt(xn,T)}),ot.count=Ct.size,ot.receiveShadow=!0,ot.computeBoundingSphere(),ot.visible=!1,fe.add(ot),R.push(ot),O[I]={group:fe,mesh:ue,material:Je,glowMesh:st,glowMat:jt,setWindows:wt,lanterns:W,snowCaps:ot,animated:Z,textureKey:Xe.textureKey,roughness:Xe.roughness??.96,lawnTint:Xe.lawnTint||"#ffffff",ambientParticleColor:Xe.ambientParticleColor||"#ffe4a2",ambientAlwaysOn:!!Xe.ambientAlwaysOn}}return{group:fe,box:le,glowBox:K,lanterns:W,animated:Z,foundationBorder:Ue,windowBox:Ne,stoneLantern:ve,broadleafTree:Bt,pineTree:gn,flowerCluster:qt,shrub:En,finalize:_n}}function U(){let I=H("classic");I.foundationBorder("#a09579","#8a836d");let fe=["#d3b998","#e5cda8","#b3aaa0","#d9c8ac"];for(let K=7.2;K<19.5;K+=.54)for(let Ue=-.2;Ue<17;Ue+=.49){let Ne=l(K,Ue);if(Ne>1.24||o(K,Ue,.1))continue;let me=Ne>.96?.15+a(K,Ue)*.21:.48+a(K,Ue)*.05,G=fe[Math.floor(a(K,Ue,1)*fe.length)];I.box(K,i+.028,Ue,me,.076,me*.91,G,(a(K,Ue,23)-.5)*.18,!0)}for(let K of[-1.25,1.25])I.box(9.2+K,i+1.35,3.3,.18,2.7,.18,"#7e5e40",0,!0),I.box(9.2+K,i+1.35,4.4,.18,2.7,.18,"#7e5e40",0,!0),I.box(9.2+K,i+2.72,3.85,.18,.18,1.5,"#8f6c49",0,!0);for(let K=0;K<5;K++)I.box(9.2,i+2.86,3.15+K*.35,3.1,.12,.14,"#9d7954",0,!0);for(let K=0;K<27;K++){let Ue=7.84+K%9*.34,Ne=3.24+Math.floor(K/9)*.54,ve=.33+a(K,78)*.29;if(I.box(Ue,i+2.94,Ne,ve,.21+ve*.23,ve,K%3?"#598342":"#87ae4b",0,!0),K%3!==0&&I.box(Ue,i+3.16,Ne,.21,.16,.21,K%2?"#db6883":"#ffa19e",0,!0),!(K<17))for(let me=0;me<2+a(K,2)*4;me++)I.box(Ue+Math.sin(me)*.056,i+2.92-me*.17,Ne+.22,.17,.21,.16,me%3?"#538044":"#d77796")}I.box(9.2,i+2.54,3.85,.05,.32,.05,"#4b3b2d"),I.glowBox(9.2,i+2.34,3.85,.21,.27,.21,"#ffe2a2"),I.lanterns.push([9.2,i+2.34,3.85]),I.box(9.2,i+2.46,3.85,.24,.05,.24,"#5d4834");let X=["#914852","#c55e77","#e78389","#f7aba1","#ffd1b2"],W=["#765a2f","#b5722b","#e9a735","#ffca49","#ffda72"],Y=["#174144","#235852","#286957","#438567","#60965e"];for(let K=0;K<16;K++){let Ue=-20+K%8*4.75,Ne=-15-a(K,91)*6;I.broadleafTree(K<8?Ue:Ne,K<8?Ne:Ue,1.35+a(K,73)*.82,K+14,Y)}for(let[K,Ue,Ne,ve,me]of[[-9.7,-4.8,1.22,1],[-5.7,-10.8,1.32,2],[-9.1,-9.2,1.55,11,Y],[.3,-10.4,1.26,8],[5.7,-10.5,1.36,3,Y],[8.9,-5.5,1.56,4],[-10.7,1.5,1.62,6,X],[-13.1,6.2,1.24,5],[13.1,-.4,1.58,9],[-8.8,4.6,.91,10],[7.8,-6.4,1.05,41,W],[-8.6,-1.1,1.06,42]])I.broadleafTree(K,Ue,Ne,ve,me);for(let K=0;K<72;K++){let Ue=-10+K%24*.91,Ne=7.72+a(K,44)*3.5,ve=K<24?Ue:K<48?-Ne:Ne,me=K<24?-Ne:Ue;l(ve,me)<1.5||ve<-6&&me>5||I.shrub(ve,me,1.1+a(K,61)*1.75,K,i,K%3?void 0:Y)}for(let K=0;K<55;K++){let Ue=K<28,Ne=Ue?-6.38+K*.47:K<42?-6.72:6.73,ve=Ue?6.59:-4.71+(K<42?K-28:K-42)*.8;if(!Ue&&Ne>0&&ve>-.9&&ve<3.23)continue;let me=.54+a(K,37)*.79,G=Ne+(a(K,6)-.5)*.36,Bt=ve+(a(K,2)-.5)*.29;I.shrub(G,Bt,me,K),I.flowerCluster(G,Bt,.84+a(K,53)*.35,K,K%4?void 0:["#8f79d9","#e3c8ff","#b38bde"],i+.28*me),Ue&&K%3===0&&I.shrub(Ne,ve+.6,.54+a(K,52)*.6,K+30,i,Y)}for(let[K,Ue,Ne]of[[-4.2,9.4,1.38],[.4,11.1,1.25],[5.3,8.68,.8],[11.56,6.4,1.48]])for(let ve=0;ve<12;ve++){let me=K+(a(ve,73)-.5)*3.7,G=Ue+(a(ve,74)-.5)*2.3;I.shrub(me,G,Ne*(.6+a(ve,47)),ve,i,ve%2?Y:void 0),I.flowerCluster(me,G,1.15,ve,void 0,i+Ne*.33)}for(let K=0;K<320;K++){let Ue=a(K,1)*26-12,Ne=a(K,2)*22-9;if(!(o(Ue,Ne,.62)||l(Ue,Ne)<1.25)){K%4===0&&I.flowerCluster(Ue,Ne,.61,K);for(let ve=0;ve<3;ve++){let me=.08+a(Ue,Ne,ve)*.15;I.box(Ue+ve*.1,i+me/2,Ne+ve%2*.09,.075,me,.088,ve%2?"#92ad58":"#577f48")}}}let Z=-7.63,le=6.94;I.box(Z,i+.025,le,2.45,.055,1.42,"#aaa58f",0,!0);for(let K=0;K<3;K++)I.box(Z,i+.5,le+(K-1)*.31,2.11,.095,.29,K%2?"#ad7550":"#cb9463",0,!0);for(let K of[-.91,.91])I.box(Z+K,i+.65,le-.41,.13,1.3,.13,"#674132"),I.box(Z+K,i+.39,le+.38,.13,.74,.13,"#674132"),I.box(Z+K,i+.79,le,.18,.09,.98,"#bd8453",0,!0);for(let K=0;K<3;K++)I.box(Z,i+.86+K*.18,le-.42,2.12,.136,.11,"#c58b5b",0,!0);I.box(Z+.45,i+.63,le,.58,.16,.61,"#cc6c4a",0,!0),I.stoneLantern(-5.64,7.24,1.24),I.stoneLantern(.05,7.16,1.04),I.stoneLantern(5.68,6.55,1.08),I.stoneLantern(7.24,-1.1,1.2),I.stoneLantern(-7.1,3.6,1.3),I.stoneLantern(-10.55,4.05,1),I.stoneLantern(8.55,2.1,.92),I.stoneLantern(11.95,11.45,.88),I.stoneLantern(-4.55,-5.35,.82),I.windowBox(-3.6,-4.78);for(let K of[-1,1]){let Ue=K<0?-5.1:-2.05;for(let Ne=0;Ne<8;Ne++){let ve=1.75+Ne*.3,me=-4.65+(a(Ne,K+80)-.5)*.05;I.box(Ue+K*.03,ve,me,.15,.11,.07,Ne%2?"#6f8b60":"#7e9a69",0,!0),Ne%3===1&&I.box(Ue+K*.02,ve+.06,me+.02,.11,.08,.06,"#d9b47e",0,!0)}}for(let K=0;K<13;K++){let Ue=-10.5+K*1.48;if(I.box(Ue,i+.54,-7.1,.11,1.08,.11,"#c2bfa6"),K<12)for(let Ne of[.36,.77])I.box(Ue+.74,i+Ne,-7.1,1.47,.095,.085,"#d2ceb5",0,Ne>.5)}I.finalize({textureKey:"meadow",roughness:.96,ambientParticleColor:"#ffe4a2"})}function j(){let I=H("cabin");I.foundationBorder("#73795e","#5b624b");for(let X=-40;X<=40;X++)for(let W=-35;W<=35;W++){let Y=X*.41,Z=W*.41,le=ml(Y,Z);if(le<-.36||le>.21||Y>6&&Math.abs(Z-1.25)<1.2)continue;let K=a(X,W,12);if(K<.18)continue;let Ue=.12+K*.32,Ne=K>.75?"#747d6c":"#515f55";I.box(Y,i+Ue/2,Z,.435,Ue,.435,Ne,0,!0),le<=0&&K>.57&&(I.box(Y,i+Ue,Z,.407,.085,.414,"#779a41",0,!0),K>.78&&I.shrub(Y,Z,.46,X,i+Ue))}for(let[X,W]of[[-5.68,8.33],[-3.91,9.54],[-1.9,8.26],[.45,9],[9.15,4.47],[9.22,-.75]])for(let Y=0;Y<3;Y++){let Z=.51-Y*.109;I.box(X+Y*.28,i+.07,W-Y*.18,Z,Z*.63,Z,Y?"#586460":"#8d968b",0,!0),I.box(X+Y*.28,i+.054,W-Y*.18+Z*.49,Z*1.1,.024,.065,"#c8f5e6")}for(let X=0;X<15;X++){let W=7.09+X*.337,Y=i+.18+Math.sin(X/14*Math.PI)*.41;I.box(W,Y,1.25,.324,.15,1.93,X%3?"#aa6a3e":"#bb8551",0,!0);for(let Z of[.35,2.15])X%2===0&&(I.box(W,Y+.236,Z,.111,.829,.116,"#633c2a"),I.box(W,Y+.67,Z,.163,.088,.171,"#cc8944",0,!0)),I.box(W,Y+.52,Z,.349,.114,.128,"#864a2c",0,!0)}for(let[X,W,Y,Z]of[[-9.5,-5.2,1.35,1],[-6.2,-9.6,1.5,2],[-3.2,-10.8,1.3,3],[.8,-9.8,1.45,4],[5.2,-9.2,1.55,5],[9.8,-8.5,1.4,6],[-12.5,-1.8,1.45,7],[-11.2,3.8,1.25,8],[-14.8,8.2,1.35,9],[14.8,-3.5,1.45,10],[16.2,2.8,1.55,11],[14.5,8.5,1.35,12],[-16.5,-11.5,2,13],[-8.5,-16.5,2.1,14],[2.5,-17.5,2.2,15],[13.5,-14.5,2,16],[-19.5,1.5,1.85,17],[19.8,-7.2,1.9,18]])I.pineTree(X,W,Y,Z);I.broadleafTree(-7.6,-7.8,1.05,21,["#658852","#88a45c","#c8a45a","#527345","#a99953"],"#d7d0be"),I.broadleafTree(7.8,-6.2,.95,22,["#587d4b","#779759","#bd9852","#47693f"],"#d7d0be");let fe=["#203d35","#2e5b40","#4a743f","#6d8e45","#8ba44d"];for(let X=0;X<38;X++){let W=-7.5+X*.41,Y=6.25+a(X,7)*.68;I.shrub(W,Y,.6+a(X,93)*.49,X,i,fe),X%3===0&&I.flowerCluster(W,Y,.76,X,["#ecc16b","#d7ddac","#ffa57b"],i+.25)}for(let X=0;X<32;X++){let W=X%2?-7.8:7.83,Y=X*.46-8;W>0&&Y>-.6&&Y<2.97||ml(W,Y)>-.33||I.shrub(W,Y,(W>0?.67:1.24)+a(X,117)*.72,X,i,fe)}for(let[X,W]of[[-7.2,3.2],[-6.8,3.6],[-4.4,6.61],[2.4,6.97],[7.4,4.4],[-7.4,-3.2]])for(let Y=0;Y<3;Y++){let Z=X+Y*.31,le=W+Y%2*.29,K=.47+a(Y,W)*.43;I.box(Z,i+K/2,le,.112,K,.12,"#e6dec8"),I.box(Z,i+K,le,.38,.16,.38,"#d33e28",0,!0),I.box(Z,i+K+.116,le,.256,.112,.256,"#ef6941",0,!0),I.box(Z+.054,i+K+.18,le+.048,.082,.045,.071,"#fff3d8")}for(let X=0;X<3;X++)for(let W=0;W<5-X;W++){let Y=-7.69+(W+X*.5)*.32,Z=i+.17+X*.32;I.box(Y,Z,5.1,.315,.31,1.41,"#774332",0,!0),I.box(Y,Z,5.817,.25,.25,.035,"#c19961"),I.box(Y,Z,5.849,.108,.12,.033,"#965933")}I.stoneLantern(-3.1,6.81,1.23,"#64513a","#322824","#ffb147"),I.stoneLantern(4.7,6.89,1.3,"#64513a","#322824","#ffb147"),I.stoneLantern(-7.4,6.2,.95,"#7d8274","#4f4030","#ffd98a"),I.stoneLantern(7.7,-.4,.9,"#7d8274","#4f4030","#ffd98a"),I.stoneLantern(12.6,2.7,.9,"#7d8274","#4f4030","#ffd98a"),I.stoneLantern(-4.4,-5.6,.85,"#7d8274","#4f4030","#ffd98a"),I.windowBox(-3.6,-4.78,"#6f5036","#4c3624","#4c7548","#6f925b","#e8c488","#d78b72");for(let X=0;X<160;X++){let W=a(X,41)*30-15,Y=a(X,42)*28-13;if(o(W,Y,.7)||ml(W,Y)>-.18)continue;let Z=.2+a(X,43)*.28;I.box(W,i+Z/2,Y,.22,Z,.22,X%3?"#4b6f47":"#648653",a(X,44),!0),X%9===0&&I.flowerCluster(W,Y,.65,X,["#f0dca8","#e5c19c","#d8e5b8"])}I.finalize({textureKey:"forest",roughness:.98,ambientParticleColor:"#c8f09c",ambientAlwaysOn:!0})}function J(){let I=H("coastal");for(let Z=-19;Z<=19;Z++)for(let le=-16;le<=16;le++){let K=Z*.49,Ue=le*.49,Ne=Bp(K,Ue),ve=o(K,Ue,.32)||K<-5&&K>-8.16&&Ue>4.18&&Ue<6.77;if(Ne>.18&&!ve)continue;let me=ve||Ne<-.95?.42:Ne<-.24?.235:.133,G=Ne<-.24?"#ebd19e":"#d3ac79";I.box(K,i+me/2,Ue,.49,me,.49,me<.4?G:a(K,Ue)>.5?"#e6e3d3":"#d6d4c3",0,!0)}I.foundationBorder("#dcdad0","#c9cfc7");for(let Z=0;Z<14;Z++){let le=7.1+Z*.62;if(I.box(le,i+.44,1.25,.52,.1,2.35,Z%2?"#cbb28c":"#bfa37a",0,!0),Z%3===0)for(let K of[-1.05,1.05])I.box(le,i+.46,1.25+K,.16,1.12,.16,"#856a4c",0,!0),I.box(le,i+1.04,1.25+K,.2,.08,.2,"#f4f2e8",0,!0)}for(let Z of[-1.05,1.05])I.box(11.1,i+.86,1.25+Z,8.2,.05,.05,"#dfd3b8");for(let Z=-4.35;Z<=4.4;Z+=1.45)I.box(Z,i+.78,-6.2,.24,.76,.24,"#f4f3ea",0,!0),Z<4.2&&I.box(Z+.72,i+1.12,-6.2,1.46,.12,.22,"#4e869c",0,!0);let[fe,X]=kh;for(let Z=-2;Z<=2;Z++)for(let le=-2;le<=2;le++){let K=Math.hypot(Z,le);if(K>2.35)continue;let Ue=.3+(2.5-K)*.34;I.box(fe+Z*.73,i+Ue/2,X+le*.73,.747,Ue,.747,(Z+le)%2?"#7f8689":"#6c757a",0,!0)}for(let Z=0;Z<7;Z++){let le=1.3-Z*.074;I.box(fe,i+1.04+Z*.526,X,le,.53,le,Z%2?"#ca3935":"#fff2d5"),(Z===2||Z===4)&&I.box(fe,i+1.04+Z*.526,X+le/2,.22,.3,.04,"#344e5c")}I.box(fe,i+4.49,X,1.46,.143,1.46,"#34536a",0,!0),I.glowBox(fe,i+4.89,X,.75,.64,.75,"#ffe898"),I.lanterns.push([fe,i+4.89,X]);for(let Z of[-1,1])for(let le of[-.39,.39])I.box(fe+Z*.39,i+4.89,X+le,.068,.68,.068,"#22455a");I.box(fe,i+5.31,X,1.21,.23,1.21,"#bd3b35",0,!0),I.box(fe,i+5.53,X,.74,.26,.74,"#d94d3b",0,!0),I.box(fe,i+5.81,X,.19,.36,.19,"#34536a",0,!0);for(let[Z,le,K]of Op)I.box(Z,i+.65*K,le,2.2*K,1.3*K,1.8*K,"#818a8e",.3,!0),I.box(Z+.4*K,i+1.2*K,le-.3*K,1.2*K,.9*K,1.2*K,"#949ca0",.2,!0);for(let[Z,le,K,Ue]of[[-6.76,-3.62,.95,31],[-7.5,4.8,.9,32],[6.6,-4.24,1,33]])I.broadleafTree(Z,le,K,Ue,["#58856d","#6e9a81","#85ab92","#476e5c"],"#9c8d74");let W=["#21535c","#328478","#54a17d","#76b092"];for(let Z=0;Z<23;Z++){let le=Z*.49-5.27,K=6.57-.018*le*le;I.box(le,i+.192,K,.49,.384,.61,"#dab988",0,!0),I.shrub(le,K,.56+.32*a(Z,74),Z,i+.426,W),I.flowerCluster(le,K,.86,Z+70,["#ee4973","#fff0dd","#ee778e"],i+.58)}for(let Z of[-3.67,3.92,6.8]){let le=Z>5?-1.42:6.37-.018*Z*Z;I.stoneLantern(Z,le,1.34,"#f3ebda","#28566a","#ffe5a2")}I.box(-7.1,i+.55,6.2,1.9,.12,.9,"#f3eee2",-.22,!0),I.box(-7.8,i+.78,6.05,.5,.42,.88,"#568fa4",-.22,!0),I.box(-6.6,i+1.45,6.36,.1,2.3,.1,"#c7ab82");for(let Z=-3;Z<=3;Z++)for(let le=-3;le<=3;le++){if(Math.hypot(Z,le)>3.3)continue;let K=Math.hypot(Z,le)*.08;I.box(-6.6+Z*.34,i+2.65-K,6.36+le*.34,.34,.1,.34,(Math.abs(Z)+Math.abs(le))%2?"#f6f2e8":"#4b8ea4",0,!0)}I.stoneLantern(7.8,-.35,.9,"#ebe8dc","#4a7f94","#ffe7a8"),I.stoneLantern(14.5,2.4,.85,"#ebe8dc","#4a7f94","#ffe7a8"),I.windowBox(-3.6,-4.78,"#5e8d9b","#3d6f84","#5c8c72","#7aa68d","#e37c8b","#f6f2e8");function Y(Z,le,K,Ue,Ne="#e7e2d5",ve="#ffffff"){let me=new An;me.position.set(Z,i+.12,le);let G=new oi({roughness:.7});A.push(G);let Bt=[[0,.12,0,1.76,.35,.71,Ne],[0,.28,0,1.99,.2,.74,"#a44332"],[0,.42,0,1.63,.1,.68,"#efd3a0"],[.035,1.5,0,.074,2.25,.074,"#8b6d4c"],[.24,2.54,0,.39,.139,.08,"#e6502c"]];for(let ue=0;ue<8;ue++){let Ve=.89-ue*.107;Bt.push([.119+Ve/2,.643+ue*.239,0,Ve,.24,.088,ve]),ue<6&&Bt.push([-.06-Ve*.44,.642+ue*.239,0,Ve*.88,.24,.088,ue===1?"#297d98":"#f3cc87"])}let gn=new In(n,G,Bt.length),qt=new at,En=new P,_n=new un,Xe=new P,Je=new Ze;Bt.forEach((ue,Ve)=>{En.set(ue[0]*K,ue[1]*K,ue[2]*K),Xe.set(ue[3]*K,ue[4]*K,ue[5]*K),gn.setMatrixAt(Ve,qt.compose(En,_n,Xe)),gn.setColorAt(Ve,Je.set(ue[6]))}),gn.castShadow=!0,me.add(gn),I.group.add(me),R.push(gn),I.animated.push({update(ue){me.position.y=i+.034+Math.sin(ue*1.4+Ue)*.043,me.rotation.z=Math.sin(ue*1.1+Ue)*.06,me.rotation.y=Math.sin(ue*.25+Ue)*.15+.27}})}Y(-18.7,-9.35,.97,.4),Y(5.46,-15.71,1.18,2.2,"#c86c5a","#faf5ea"),Y(9.5,13.8,.92,4.1),I.finalize({roughness:.72,ambientParticleColor:"#e8fbff",ambientAlwaysOn:!0})}function Q(){let I=H("french");for(let ve=-8.2;ve<=9.2;ve+=.92)for(let me=-7;me<=8.2;me+=.92){let G=Math.hypot((ve-.4)/8.8,(me-.5)/7.8)+(a(ve,me,25)-.5)*.14;if(G>1.03)continue;let Bt=G>.84?.28:.48,gn=G>.88?"#8e96a1":a(ve,me)>.5?"#d8d1c2":"#cbc4b4";I.box(ve,i+Bt/2,me,.94,Bt,.94,gn,0,!0)}I.foundationBorder("#d9d2c3","#c8c0b0");let fe=["#243858","#2e515b","#447075","#6c9895"];for(let ve of[-4.8,-3.51,-.35,.94,2.23,3.52,4.81]){let me=6.57-ve*ve*.017;I.box(ve,i+.67,me,.18,.77,.23,"#ded4ba",0,!0),I.box(ve,i+1.086,me,.289,.107,.31,"#b19568",0,!0),I.shrub(ve+.164,me+.171,.82,ve,i+.33,fe),I.flowerCluster(ve,me+.174,.867,ve+8,["#ffeaec","#cf80a3","#9898ff"],i+.56),!(ve===-3.51||ve===4.81)&&I.box(ve+.645,i+.963,me-.022*ve,1.31,.112,.169,"#eae0c8",.034*ve,!0)}for(let ve of[-2.72,3.43])I.stoneLantern(ve,6.94,1.52,"#e6dfd0","#7f684d","#ffe390");for(let ve=-7.2;ve<=7.4;ve+=1.2)I.box(ve,i+.82,-5.9,.22,.84,.22,"#eee7d8",0,!0),ve<7&&I.box(ve+.6,i+1.24,-5.9,1.22,.12,.26,"#f4ede0",0,!0);for(let ve=-5.4;ve<=6.2;ve+=1.25)I.box(-7.2,i+.82,ve,.22,.84,.22,"#eee7d8",0,!0),ve<5.6&&I.box(-7.2,i+1.24,ve+.62,.26,.12,1.26,"#f4ede0",0,!0);for(let ve=0;ve<6;ve++)I.box(7.2+ve*.55,i+.46,1.25,.5,.14,2.5,ve%2?"#ded7c7":"#d0c8b8",0,!0);I.box(9.6,i+.92,.45,.12,.95,.12,"#5c4b3c"),I.box(9.6,i+1.46,.45,.18,.18,.95,"#cfa75f",-.45),I.box(9.6,i+1.48,.9,.24,.24,.2,"#a98142",-.45);function X(ve,me,G,Bt,gn){let En=Math.floor(Bt/1.15);for(let _n=0;_n<En;_n++){let Xe=1-_n/En,Je=G*Xe,ue=i+.55+_n*1.12,Ve=_n>En*.58;for(let rt=-Je;rt<=Je;rt+=1.65)for(let mt=-Je;mt<=Je;mt+=1.65){if(Math.hypot(rt,mt)>Je*(.85+a(rt+gn,mt,_n)*.28))continue;let Ke=Ve?a(rt,mt,_n)>.35?"#edf3f7":"#dbe6ee":_n>En*.32?a(rt,mt,_n)>.5?"#7b8796":"#6a7788":a(rt,mt,_n)>.5?"#5b7167":"#4d635b";I.box(ve+rt,ue,me+mt,1.65*1.04,1.18,1.65*1.04,Ke,0,Ve)}}}X(-16.5,-18.5,8.2,7.5,1),X(-3.2,-23.5,9.8,10.4,2),X(12.8,-19.5,8.8,12.5,3),X(-19.6,-3.25,7.2,7.32,4),X(15.7,-7.2,7.6,9.47,5);for(let[ve,me,G,Bt]of[[-7.2,-4.8,1.05,51],[-7.5,4.6,.95,52],[7.2,-5.2,1.1,53],[-5.2,-8.2,.85,54]])I.pineTree(ve,me,G,Bt,["#3a5a52","#4c6d63","#608174","#2f4a44"],"#675748");I.stoneLantern(-6.8,6.2,.95,"#e6dfd0","#9c876a","#ffe6b0"),I.stoneLantern(8.6,2.4,.9,"#e6dfd0","#9c876a","#ffe6b0"),I.stoneLantern(-4.2,-5.6,.85,"#e6dfd0","#9c876a","#ffe6b0"),I.windowBox(-3.6,-4.78,"#d9c7a9","#b59b77","#678572","#84a08b","#f3e8d8","#d7a6ab");let W=new oi({color:"#f5f8fb",roughness:1,transparent:!0,opacity:.78,depthWrite:!1});A.push(W);let Y=[];for(let ve=0;ve<42;ve++){let me=ve/42*Math.PI*2,G=10.8+a(ve,101)*14;Y.push({x:Math.cos(me)*G,y:i+.08+(a(ve,102)-.37)*(Math.sin(me)>0?.94:2.2),z:Math.sin(me)*G,sx:3.4+a(ve,103)*3.8,sy:.7+a(ve,104)*.8,sz:2.2+a(ve,105)*2.6,speed:.2+a(ve,106)*.35,phase:a(ve,107)*6.28})}let Z=new In(n,W,Y.length);I.group.add(Z),R.push(Z);let le=new at,K=new P,Ue=new un,Ne=new P;I.animated.push({update(ve,me){W.color.set(me==="night"?"#5a7290":me==="dusk"?"#f4c8b6":me==="dawn"?"#f5e3d6":"#f5f8fb"),Y.forEach((G,Bt)=>{K.set(G.x+Math.sin(ve*G.speed+G.phase)*1.4,G.y+Math.cos(ve*.3+G.phase)*.18,G.z),Ne.set(G.sx,G.sy,G.sz),Z.setMatrixAt(Bt,le.compose(K,Ue,Ne))}),Z.instanceMatrix.needsUpdate=!0}}),I.finalize({textureKey:"alpine",roughness:.92,ambientParticleColor:"#fff2d2",ambientAlwaysOn:!0})}function $(){let I=H("loft");F0(I,a,e),I.finalize({textureKey:"city",roughness:.88,metalness:.06,ambientParticleColor:"#ffd892",ambientAlwaysOn:!0})}function ie(){let I=H("washitsu");I.foundationBorder("#9c9884","#8c8875");for(let X=0;X<11;X++){let W=7.4+X*.72,Y=1.25+Math.sin(X*.55)*.9;I.box(W,i+.04,Y,.58,.09,.48,X%2?"#8b8d83":"#7c7f76",X*.2,!0)}for(let X=-22;X<=26;X++)for(let W=10;W<=27;W++){let Y=X*.405,Z=W*.405,le=zp(Y,Z);if(le<-.42||le>.142||o(Y,Z,.3)||Y>.79&&Y<2.89)continue;let K=a(X,W,31),Ue=.12+K*.29;I.box(Y,i+Ue/2,Z,.401,Ue,.399,K<.48?"#757e76":"#565e59",0,!0),le<-.13&&K>.56&&I.shrub(Y,Z,.67,X,i+Ue)}for(let[X,W,Y]of[[-6.36,8.4,.97],[-5.79,8.07,.65],[-2.98,7.61,1.06],[-2.36,7.37,.62],[-1.05,9.25,.92],[3.8,8.4,.84],[7.85,6.96,1.24],[8.51,6.51,.85],[6.67,8.72,1]]){for(let Z=-1;Z<=1;Z++){let le=(Z?.37:.57)*Y;I.box(X,i+.063,W+Z*.175*Y,le,.024,.182*Y,"#619747")}if(!(Y<.9)){for(let Z of[-1,1])I.box(X+Z*.087,i+.135,W,.129,.11,.13,"#f57d91"),I.box(X,i+.152,W+Z*.09,.129,.122,.109,"#ffc0bb");I.box(X,i+.19,W,.1,.082,.096,"#ffcf5c")}}for(let X=0;X<=16;X++){let W=X/16,Y=6.31+W*4.76,Z=i+.237+2.03*W*(1-W);(X===0||X===16)&&I.box(1.82,i+.098,Y,1.84,.196,.61,"#767569",0,!0),I.box(1.82,Z,Y,1.61,.159,.287,X%3?"#ac3723":"#c64628",0,!0);for(let le of[1.06,2.58])X%4===0&&(I.box(le,Z+.255,Y,.113,.817,.118,"#982f25"),I.box(le,Z+.688,Y,.164,.126,.164,"#332e30",0,!0),I.box(le,Z+.776,Y,.078,.077,.078,"#e7b451")),I.box(le,Z+.475,Y,.127,.142,.324,"#d8502a",0,!0)}for(let X=0;X<30;X++){let W=-10.2+X%15*1.35,Y=X<15?-7.21:-10.5;I.shrub(W,Y,2.37,X)}for(let X=0;X<17;X++){let W=X*.701-6.9;(W<.5||W>3.14)&&I.shrub(W,6.14,.56+.44*a(X,29),X)}function fe(X,W,Y,Z){let le=Math.floor(Y/.65);for(let K=0;K<le;K++)if(I.box(X,i+.32+K*.65,W,.14,.61,.14,K%2?"#698a52":"#77995e"),I.box(X,i+.62+K*.65,W,.17,.05,.17,"#93ad76"),K>le-5)for(let Ue=0;Ue<4;Ue++){let Ne=Z+Ue*Math.PI/2+K;for(let ve of[.24,.52,.81])I.box(X+Math.cos(Ne)*ve,i+.52+K*.65-ve*.32,W+Math.sin(Ne)*ve,.437,.137,ve<.8?.315:.197,Ue%2?"#588044":"#96ae50",-Ne,!0)}}for(let X=0;X<42;X++){let W=X%3,Y,Z;W===0?(Y=-10.5+a(X,61)*20,Z=-7.2-a(X,62)*5.2):W===1?(Y=-8.2-a(X,63)*4.6,Z=-6+a(X,64)*13.5):(Y=8.4+a(X,65)*4.5,Z=-6.5+a(X,66)*5.2),fe(Y,Z,3.8+a(X,67)*3.4,X)}I.broadleafTree(-10.7,1.23,1.34,77,["#b84f3f","#cc664b","#d98256","#9a3f34","#e3a26b"],"#5c4738"),I.broadleafTree(8.2,-5.56,1.38,78,["#b84f3f","#cc664b","#d98256","#9a3f34"],"#5c4738");for(let[X,W,Y]of[[-3.34,6.25,.64],[-7.1,7.02,.9],[-8.2,7.2,1.15]])I.box(X,i+.36*Y,W,1.1*Y,.72*Y,.85*Y,"#777b74",.3,!0),I.box(X,i+.74*Y,W,.8*Y,.1*Y,.62*Y,"#658454",.3,!0);I.stoneLantern(-4.19,6.35,1.17,"#969688","#55564d","#ffdaa0"),I.stoneLantern(3.35,6.71,1.3,"#969688","#55564d","#ffdaa0"),I.stoneLantern(8.5,4.6,.95,"#a8a596","#7a796e","#ffdfa2"),I.stoneLantern(-7.4,5.4,1,"#a8a596","#7a796e","#ffdfa2"),I.stoneLantern(-4.5,-5.6,.88,"#a8a596","#7a796e","#ffdfa2"),I.windowBox(-3.6,-4.78,"#997b4c","#635b3e","#5d7d4b","#789862","#d96b52","#f0e2c6"),I.finalize({textureKey:"zen",roughness:.97,ambientParticleColor:"#ffdca0"})}let ae=document.createElement("canvas");ae.width=ae.height=32;let he=ae.getContext("2d"),ne=he.createRadialGradient(16,16,1,16,16,15);ne.addColorStop(0,"rgba(255,255,230,1)"),ne.addColorStop(.35,"rgba(255,232,165,0.85)"),ne.addColorStop(1,"rgba(255,210,120,0)"),he.fillStyle=ne,he.fillRect(0,0,32,32);let de=new Mi(ae),ye=42,ke=[],Ee=[],Me=new Float32Array(ye*3);for(let I=0;I<ye;I++){let fe,X,W=0;do I<18?(fe=-7+a(I,61)*16,X=6.8+a(I,62)*6.5):I<30?(fe=-14+a(I,63)*8,X=-5+a(I,64)*14):(fe=6.8+a(I,65)*8,X=-4+a(I,66)*14);while(o(fe,X,.5)&&++W<12);let Y=i+.55+a(I,67)*2.1;ke.push(fe,Y,X),Ee.push(a(I,68)*Math.PI*2),Me[I*3]=fe,Me[I*3+1]=Y,Me[I*3+2]=X}let _e=new Lt;_e.setAttribute("position",new an(Me,3).setUsage(Lh));let Fe=new Qr({map:de,color:"#ffe4a2",size:4.8,sizeAttenuation:!1,transparent:!0,opacity:.85,depthWrite:!1,blending:Is}),Pe=new es(_e,Fe);Pe.frustumCulled=!1,Pe.visible=!1,t.add(Pe),w.push(_e),A.push(Fe);function He(I){let fe=_e.attributes.position;for(let X=0;X<ye;X++){let W=Ee[X];fe.array[X*3]=ke[X*3]+Math.sin(I*.45+W)*.42,fe.array[X*3+1]=ke[X*3+1]+Math.sin(I*.62+W*1.7)*.24,fe.array[X*3+2]=ke[X*3+2]+Math.cos(I*.38+W*2.1)*.36}fe.needsUpdate=!0,Fe.opacity=.55+.3*Math.sin(I*.9)}let $e=new oi({color:"#9fbcc3",roughness:.18,metalness:.12,transparent:!0,opacity:.58});A.push($e);let D=[[8.7,6.5,.8],[10.9,10.6,1.1],[7.7,3.2,.7],[-8.2,6.9,1.2],[3.8,8.8,.7],[-4.5,9.8,.9],[11.8,-.7,1.1],[-8.7,-.9,.8],[13,7.6,.9],[5.2,-6.2,.8]],L=new In(n,$e,D.length*3),re=new at,q=new P,C=new un,z=new P;D.forEach(([I,fe,X],W)=>{for(let Y=0;Y<3;Y++)q.set(I+(Y-1)*.23*X,i+(l(I,fe)<1.1?.064:.015),fe+Y%2*.17),z.set((Y===1?1.25:.75)*X,.01,.42*X),L.setMatrixAt(W*3+Y,re.compose(q,C,z))}),L.computeBoundingSphere(),t.add(L),R.push(L);let ee=new oi({color:"#edf3ef",roughness:1,transparent:!0,opacity:.66,depthWrite:!1});A.push(ee);let te=new In(n,ee,15);[[-19,9.5,-27],[-3,12.5,-32],[19,11.2,-25]].forEach(([I,fe,X],W)=>{for(let Y=0;Y<5;Y++)q.set(I+(Y-2)*1.7,fe+Y%2*.55,X+Y%3*.35),z.set(3,.58+a(W,Y)*.55,1.6),te.setMatrixAt(W*5+Y,re.compose(q,C,z))}),te.computeBoundingSphere(),t.add(te),R.push(te);let be=new Pn({color:"#d6e7f1",transparent:!0,opacity:.6,depthWrite:!1});A.push(be);let xe=new In(n,be,640);xe.instanceMatrix.setUsage(Lh),xe.frustumCulled=!1,t.add(xe),R.push(xe);let pe=new P(0,0,1),Ie=Array.from({length:640},(I,fe)=>{let X,W,Y=0;do X=a(fe,11,Y)*40-19,W=a(fe,12,Y++)*40-17;while(o(X,W,.8));return{x:X,z:W,phase:a(fe,13),size:.72+a(fe,14)*.55}}),we={classic:U,cabin:j,coastal:J,french:Q,loft:$,washitsu:ie},Ae="clear",Ce="day",De="",Qe=0,ft=0;function Ot(I){let fe=Ae==="snow",X=fe?.072:Ae==="storm"?.94:.66;for(let W=0;W<ft;W++){let Y=Ie[W],Z=(Y.phase+I*X)%1;q.set(Y.x+(fe?Math.sin(I*.8+W)*.18:0),i+.06+(1-Z)*10.5,Y.z),fe?(z.setScalar(.066*Y.size),C.setFromAxisAngle(bn.DEFAULT_UP,I*.22+W)):(z.set(.017,(Ae==="storm"?.52:.35)*Y.size,.017),C.setFromAxisAngle(pe,-.12)),xe.setMatrixAt(W,re.compose(q,C,z))}xe.instanceMatrix.needsUpdate=!0}function St(){let I=O[De]||O.classic;for(let[ve,me]of Object.entries(O))me.group.visible=ve===De;let fe=Ae==="snow",X=["rain","storm"].includes(Ae),W=Ce==="night",Y=["cloudy","rain","storm","snow","mist"].includes(Ae),Z=De==="coastal",le=De==="loft";S.position.y=le?-10.5:i,s.setWorld(De,I,Ce,Ae,Qe),S.visible=!Z;let K=fe?"snow":I.textureKey;S.visible&&u[K]&&(_[K]??(_[K]=u[K]()),x.map||(x.needsUpdate=!0),x.map=_[K]);let Ue=fe?"#ffffff":X?"#a2b9bc":Ae==="mist"?"#d7e2db":W&&De==="french"?"#6c7f99":W&&le?"#4e5663":I.lawnTint;x.color.set(Ue),x.roughness=X?.62:.96,I.material.color.set(X?"#b5c5ca":"#ffffff"),I.material.roughness=X?Math.max(.55,I.roughness-.25):I.roughness,I.snowCaps.visible=fe,I.glowMesh&&(I.glowMesh.visible=!0,I.glowMat.color.set(W||le?"#ffffff":Ce==="dusk"?"#fff2d8":"#d8d0be"),I.setWindows?.(Ce)),L.visible=X&&!Z,L.position.y=le?-10.5-i:0,te.visible=Y||De==="french",ee.color.set(W?"#748799":Ae==="storm"?"#8c9da7":Ae==="rain"?"#becdd2":Ce==="dusk"?"#f2cfc0":"#e9f0f0"),ee.opacity=Ae==="mist"?.35:.68,ft=fe?240:Ae==="storm"?640:X?430:0,xe.visible=ft>0,xe.count=ft,be.color.set(fe?"#ffffff":W?"#b1c5df":"#d6e7f1"),be.opacity=fe?.9:Ae==="storm"?.63:.5,Fe.color.set(I.ambientParticleColor);let Ne=!["rain","storm","snow"].includes(Ae);Pe.visible=Ne&&(Ce==="night"||Ce==="dusk"||I.ambientAlwaysOn),I.animated.forEach(ve=>ve.update(Qe,Ce)),Ot(Qe)}function Ye(I,fe,X){let W=Object.hasOwn(we,I)?I:"classic";De===W&&Ae===fe&&Ce===X||(O[W]||we[W](),De=W,Ae=fe,Ce=X,St())}return{setEnvironment:Ye,captureWater:s.capture,tick(I){let fe=O[De]||O.classic,X=fe.animated.length>0,W=s.tick(I);return!ft&&!Pe.visible&&!X&&!W?!1:(Qe=I,ft&&Ot(I),Pe.visible&&He(I),X&&fe.animated.forEach(Y=>Y.update(I,Ce)),!0)},getState(){let I=O[De]||O.classic;return{worldStyle:De,condition:Ae,light:Ce,particles:ft,elapsed:Qe,snowCover:I.snowCaps.visible,wetGround:L.visible,clouds:te.visible,fireflies:Pe.visible}},dispose(){t.removeFromParent(),s.dispose(),R.forEach(I=>I.dispose()),w.forEach(I=>I.dispose()),A.forEach(I=>I.dispose()),Object.values(_).forEach(I=>I.dispose()),de.dispose()}}}function H0(r,e){let t=r.getContext();if(!r.extensions.has("EXT_color_buffer_float"))return null;let n=g=>t.getInternalformatParameter(t.RENDERBUFFER,g,t.SAMPLES)?.includes(4);if(!n(t.RGBA16F)||!n(t.DEPTH_COMPONENT24))return null;let i=new Vn(1,1,{type:Oi,samples:4,depthTexture:new ar(1,1,qi)}),s=new Lt;s.setAttribute("position",new tt([-1,-1,0,3,-1,0,-1,3,0],3));let a=new Oe,o=new ai({depthWrite:!1,depthTest:!1,uniforms:{frameColor:{value:i.texture},frameDepth:{value:i.depthTexture},pixels:{value:a},viewToWorld:{value:e.matrixWorld},invProjection:{value:e.projectionMatrixInverse},focus:{value:1},aperture:{value:1}},vertexShader:`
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
    `}),h=new Wt(s,o);h.frustumCulled=!1;let l=new Wi;l.add(h);let d=new Wi,f=new is;function v(g,M,_){r.getDrawingBufferSize(a),a.x>0&&a.y>0&&i.setSize(a.x,a.y),o.uniforms.focus.value=g;let u=["loft","coastal","cabin","washitsu"].includes(_);o.uniforms.aperture.value=M?0:u?.59:1}return{async compileAsync(g){r.getDrawingBufferSize(a),a.x>0&&a.y>0&&i.setSize(a.x,a.y);let M=r.getRenderTarget(),_=r.shadowMap.needsUpdate;r.shadowMap.needsUpdate=!1,r.setRenderTarget(i);try{r.render(d,e)}finally{r.shadowMap.needsUpdate=_,r.setRenderTarget(M)}let u=Promise.resolve();if(g){r.setRenderTarget(i);try{typeof r.compileAsync=="function"?u=r.compileAsync(g,e):r.compile(g,e)}finally{r.setRenderTarget(M)}}let m=Promise.resolve();typeof r.compileAsync=="function"?m=r.compileAsync(l,f):r.compile(l,f),await Promise.all([u,m])},prebake(g,M,_,u){v(M,_,u),r.setRenderTarget(i);try{r.render(g,e)}finally{r.setRenderTarget(null)}},render(g,M,_,u){v(M,_,u),r.setRenderTarget(i);try{r.render(g,e)}finally{r.setRenderTarget(null)}r.render(l,f)},dispose(){i.dispose(),s.dispose(),o.dispose()}}}window.PrivateCompanionHomeRoom3D=(()=>{let r=new WeakMap,e={calendar:{label:"生活日历",target:[-5.2,2.4,-2.85],position:[3.1,5.4,5.1],fov:38},desk:{label:"日记与便签",target:[-3.7,1.35,-3.25],position:[2.3,6.4,4.5],fov:36},shelf:{label:"故事书架",target:[-4.8,1.9,-.3],position:[5.2,4.8,5.8],fov:37},wardrobe:{label:"衣柜 · 房间陈设",target:[-.25,1.9,-3.2],position:[5.9,4.6,6.3],fov:35},bed:{label:"睡眠与梦境",target:[3.8,.9,-2.1],position:[9.4,6.1,6.3],fov:36},radio:{label:"见闻电台",target:[-4.8,1,3],position:[3.5,3.7,9.1],fov:36},garden:{label:"慢慢成长",target:[4.35,.9,2.95],position:[9.9,4.3,10.5],fov:34},game:{label:"游戏伴侣"},image:{label:"生图工作室"},together:{label:"在一起"},art:{label:"相框与照片"}},t={desk:"窗边书桌",shelf:"故事书架",wardrobe:"衣柜",bed:"床与床头柜",radio:"电台边柜",garden:"阶梯花架",lounge:"阅读扶手椅",readingLamp:"落地灯",stool:"茶几",rug:"编织地毯",game:"游戏伴侣摆件",image:"生图摆件",together:"在一起电话",calendar:"生活挂历",art:"植物装饰画"},n={floor:"地面","back-wall":"后墙","left-wall":"左墙"},i=["back-wall","left-wall"],s={game:{chess:{label:"双人棋桌",surfaces:["floor"]},arcade:{label:"复古街机",surfaces:["floor"]},console:{label:"游戏挂屏",surfaces:i}},image:{camera:{label:"三脚架相机",surfaces:["floor"]},instant:{label:"拍立得展台",surfaces:["floor"]},gallery:{label:"照片挂架",surfaces:i}},together:{telephone:{label:"转盘电话柜",surfaces:["floor"]},wallPhone:{label:"壁挂电话",surfaces:i}},calendar:{calendar:{label:"便签挂历",surfaces:i}},art:{botanical:{label:"植物装饰画",surfaces:i}}},a={minX:-5.62,maxX:5.7,minZ:-4.2,maxZ:5.46,wallTop:4.65,lowWallTop:1.38,lowWallStart:1.62},o={oak:"原木日常",cream:"奶油轻居",ink:"墨蓝复古",rattan:"日式藤编",walnut:"胡桃中古",loft:"工业拼搭",blossom:"樱色软装",nordic:"北欧几何"},h=["rattan","walnut","loft","blossom","nordic"],l={oak:{note:"温润木色，保留熟悉的生活细节。",models:["窗边书桌","开放书格","竖纹双门柜","木栅床头","格栅边柜","阶梯花架","木扶手阅读椅","层叠布罩灯","编织矮茶几","椭圆织毯"]},cream:{note:"浅色饰面和饱满轮廓，让角落更轻柔。",models:["浅木围板桌","错层书格","素面分格柜","三片软包床","浅色包边柜","方柱花架","宽背软椅","方筒布罩灯","奶油方茶几","奶油条纹毯"]},ink:{note:"墨蓝与暖金搭配，点缀复古细节。",models:["金属脚书桌","宽檐书架","金线双门柜","高低栅格床","金边收音柜","细脚花架","高背阅读椅","锥形层叠灯","金脚矮茶几","墨蓝织纹毯"]},rattan:{note:"藤编格纹、细木框与竹节，带一点庭院气息。",models:["藤编抽屉桌","竹格书架","藤芯双门柜","藤编屏风床","藤编唱片柜","竹梯花架","藤背休闲椅","竹编宫灯","藤篮茶几","流苏草编毯"]},walnut:{note:"深胡桃木、收分轮廓与黄铜细节。",models:["中古抽屉桌","胡桃分区书柜","雕线胡桃柜","翼形木床头","中古唱片柜","胡桃陈列架","翼背扶手椅","琥珀蘑菇灯","椭圆双层茶几","复古菱格毯"]},loft:{note:"深色钢架、铆钉和交叉撑杆，结构清晰利落。",models:["钢架工作台","桁架书架","铆钉储物柜","钢管框架床","铆钉器材柜","钢架植物台","悬臂框架椅","折臂工作灯","框架工作茶几","拼色方格毯"]},blossom:{note:"樱粉软包和花瓣轮廓，配细腻的浅色木脚。",models:["樱色梳写桌","花瓣顶书架","花窗双门柜","花瓣软包床","樱色小边柜","花瓣托盘架","花瓣靠背椅","花苞落地灯","花瓣矮茶几","花朵簇绒毯"]},nordic:{note:"白蜡木、鼠尾草绿与几何留白，轻巧通透。",models:["A 字支架桌","几何分格架","拼色平板柜","三角拼板床","拼色几何柜","A 字花架","曲折木框椅","三脚折纸灯","三脚圆茶几","山形几何毯"]}},d={rattan:{wood:"#c6a16a",edge:"#876740",accent:"#91a17a",dark:"#596d4d",light:"#d6c59c",fabric:"#cebd92",rose:"#bb8765"},walnut:{wood:"#76503a",edge:"#48392f",accent:"#986d46",dark:"#543f34",light:"#bc996e",fabric:"#ad845f",rose:"#ba754f"},loft:{wood:"#b49a79",edge:"#38474b",accent:"#72888a",dark:"#3d4e53",light:"#b9c4bf",fabric:"#879b98",rose:"#c68a50"},blossom:{wood:"#e1c6ad",edge:"#a48a7c",accent:"#d99fac",dark:"#9c6c80",light:"#f0c6ca",fabric:"#e2b1bc",rose:"#b66f89"},nordic:{wood:"#d0b589",edge:"#786e58",accent:"#91a899",dark:"#506b63",light:"#e4eadb",fabric:"#adc2b5",rose:"#c29569"}},f={classic:{label:"庭院木屋",materials:"暖木花庭 · 绿墙裙 · 拱架花园",note:"熟悉且温润的原木小屋，窗外是花架、石径与漫步的阳光。"},cabin:{label:"森林木屋",materials:"深林松杉 · 溪流木桥 · 外露木梁",note:"隐于深林松涛与林间溪畔的横木小屋，窗外萤光点点。"},coastal:{label:"海畔白屋",materials:"碧海灯塔 · 蓝白花砖 · 百叶窗",note:"坐落海角崖边的白灰小屋，木栈道伸向波光粼粼的海面。"},french:{label:"山巅云屋",materials:"雪峰云海 · 法式线板 · 拱形观景窗",note:"云海与雪峰环绕的山巅石台，晨昏时分云雾在窗沿流动。"},loft:{label:"城市天台",materials:"天际霓虹 · 红砖原木 · 钢格窗",note:"从花栏边望向街区，水塔和信号塔之间，写字楼的灯随着暮色亮起。"},washitsu:{label:"竹林和室",materials:"竹影红枫 · 枯山水 · 榻榻米纸窗",note:"细木格与柔光纸窗，窗外是竹林、锦鲤池与静谧枯山水。"}},v={washitsu:{wall:"#e4dfc9",lower:"#d2c9aa",wood:"#a88855",edge:"#635b3e",accent:"#788369",floor:["#b7b185","#c9c39a","#c1bb90"]},loft:{wall:"#ad5f47",lower:"#994d3a",wood:"#99694b",edge:"#313c4c",accent:"#ba8152",floor:["#b18a68","#be936d","#a87955"]},french:{wall:"#f2e9da",lower:"#e4d8c2",wood:"#d9c7a9",edge:"#b59b77",accent:"#b8b89e",floor:["#bf9870","#d1b18b","#c8a67f"]},coastal:{wall:"#f0f0df",lower:"#e3e9dd",wood:"#5e8d9b",edge:"#3d6f84",accent:"#74a0ad",floor:["#e5dfc7","#f0e9d6","#dcd5bd"]},cabin:{wall:"#b28b60",lower:"#ac8056",wood:"#7e5c3f",edge:"#543f30",accent:"#799079",floor:["#b88d5f","#c6a173","#ac8257"]}},g={classic:{sky:{day:"#c7d6d8",dawn:"#e0dacc",dusk:"#dcc8bb",night:"#253a49"},fog:[27,66],hemiSky:{day:"#e9f2ef",dawn:"#e9e2d9",dusk:"#f0d8cf",night:"#b6cce6"},hemiGround:{day:"#6d5c46",dawn:"#6b5a4a",dusk:"#6d5347",night:"#4d4a55"},sunColor:{day:"#ffe0b0",dawn:"#ffd9a3",dusk:"#ffb27a",night:"#a8c9ef"},sunScale:1,hemiScale:1,fillTint:"#cfe3e7",rimTint:"#c9e0e2",lampBoost:1,exposure:1.05},cabin:{sky:{day:"#9cb5a4",dawn:"#c8d0be",dusk:"#9e9888",night:"#172926"},fog:[18,50],hemiSky:{day:"#c5ded0",dawn:"#dbe2ce",dusk:"#d7c9b3",night:"#82ada2"},hemiGround:{day:"#44543c",dawn:"#4c5640",dusk:"#4d4234",night:"#29352b"},sunColor:{day:"#f3e7b8",dawn:"#ffe0a8",dusk:"#f4a86e",night:"#8ec4be"},sunScale:.78,hemiScale:.94,fillTint:"#9ec2b0",rimTint:"#a8cfba",lampBoost:1.42,exposure:1.02},coastal:{sky:{day:"#a6d4e6",dawn:"#ebd9cd",dusk:"#e6b39c",night:"#1c334b"},fog:[30,82],hemiSky:{day:"#dff4ff",dawn:"#f7e5d9",dusk:"#f7cbb6",night:"#9ec4ea"},hemiGround:{day:"#528a99",dawn:"#6d7b85",dusk:"#78696c",night:"#2c4c63"},sunColor:{day:"#fff0cb",dawn:"#ffdbad",dusk:"#ff9b6b",night:"#b4d6ff"},sunScale:1.12,hemiScale:1.08,fillTint:"#a6dce8",rimTint:"#b8e6f2",lampBoost:.95,exposure:1.08},french:{sky:{day:"#bed4e8",dawn:"#e9d7d3",dusk:"#d8b4bc",night:"#1d2942"},fog:[24,72],hemiSky:{day:"#e8f2fc",dawn:"#f7e4df",dusk:"#efd0d5",night:"#a8bee6"},hemiGround:{day:"#8e99a6",dawn:"#8f848c",dusk:"#827380",night:"#434c63"},sunColor:{day:"#fff4dc",dawn:"#ffd8c2",dusk:"#ffab8f",night:"#bfd4ff"},sunScale:1.08,hemiScale:1.04,fillTint:"#d4e3f5",rimTint:"#e2eeff",lampBoost:1.08,exposure:1.07},loft:{sky:{day:"#88b7e4",dawn:"#f2b2aa",dusk:"#875fa5",night:"#463877"},fog:[21,53],hemiSky:{day:"#d4dde6",dawn:"#e8d6d8",dusk:"#b6a9cf",night:"#7b91c4"},hemiGround:{day:"#585a64",dawn:"#625861",dusk:"#5a4d5c",night:"#33364a"},sunColor:{day:"#ffe2be",dawn:"#ffcaa6",dusk:"#ff8c66",night:"#8cb3e8"},sunScale:.95,hemiScale:1.04,fillTint:"#adc1ef",rimTint:"#f694ad",lampBoost:1.28,exposure:1.08},washitsu:{sky:{day:"#c7d4ca",dawn:"#e3dcd0",dusk:"#d5bfb2",night:"#1e2e30"},fog:[20,56],hemiSky:{day:"#e5eee6",dawn:"#eee6d8",dusk:"#ebd4c4",night:"#9ab8be"},hemiGround:{day:"#6b6e56",dawn:"#6c6554",dusk:"#67574c",night:"#3b4340"},sunColor:{day:"#ffebc4",dawn:"#ffe0b2",dusk:"#f5aa7a",night:"#a6c5cc"},sunScale:.88,hemiScale:1,fillTint:"#c8ddd2",rimTint:"#d5e4d8",lampBoost:1.25,exposure:1.03}},M={classic:"classic",courtyard:"classic",forest:"cabin",cabin:"cabin",ocean:"coastal",sea:"coastal",coastal:"coastal",mountain:"french",peak:"french",french:"french",city:"loft",urban:"loft",loft:"loft",zen:"washitsu",bamboo:"washitsu",washitsu:"washitsu"},_=[{label:"01 / 越过屋檐 · 俯冲入室",points:[[0,18,2],[8,12,10],[6,5,9],[3,2.3,6]],target:[0,1,0],fovs:[46,50,58,64],bank:-.075,seconds:8},{label:"02 / 桌沿掠影 · 推拉变焦",anchor:"desk",points:[[2.5,2.1,4.1],[1.2,1.8,2.8],[-.4,2.7,2.9],[-1,4.6,4.8]],target:[0,1.4,.1],fovs:[50,67,54,36],bank:.045,seconds:8},{label:"03 / 书脊长廊 · 横移掠过",anchor:"shelf",points:[[-2,2.5,4.3],[0,1.85,3.6],[2.3,2.7,4]],target:[0,1.8,.1],fovs:[55,62,49],bank:-.035,seconds:7},{label:"04 / 床边低语 · 半环绕升起",anchor:"bed",points:[[-.7,1.8,4.5],[-1.8,2.4,4.1],[-2.8,3.5,2.8],[-1.6,6,1.4]],target:[0,.9,0],fovs:[59,57,50,43],bank:.075,seconds:8},{label:"05 / 叶间光线 · 低位环绕",anchor:"garden",points:[[2.4,1.7,3],[0,2.1,3.1],[-2.1,1.7,2.2],[-2.4,3.8,.6]],target:[0,1,0],fovs:[55,63,58,46],bank:-.06,seconds:7},{label:"06 / 一间生活 · 螺旋拉远",points:[[0,8,7],[-1,16,9],[12.9,12.2,15.1]],target:[0,1.15,0],fovs:[48,44,38],bank:.06,seconds:7}],u={wood:"#ad6a40",edge:"#684032",oak:"#cea06b",cream:"#f6e7ca",paper:"#fff4d8",teal:"#397c79",tealLight:"#8ab6a1",tealDark:"#234c4c",rose:"#d15b42",mustard:"#eca638",navy:"#384969",green:"#458052",leaf:"#a6bf5d",dark:"#2b3036",brass:"#efb754"},m=(S,w,A)=>{let R=parseInt(S.slice(1),16),O=parseInt(w.slice(1),16),H=U=>Math.round((R>>U&255)*(1-A)+(O>>U&255)*A);return"#"+(H(16)<<16|H(8)<<8|H(0)).toString(16).padStart(6,"0")};function x(S,w={}){let A=structuredClone(e),R={...t},O=structuredClone(s),H=new Map,U=new Map,j=new Map,J={},Q=new Set,$=new Set,ie=0,ae=0,he=null,ne=new Wi,de=new Rn(38,1,.1,110),ye=new Va({antialias:!0,powerPreference:"high-performance"});ye.debug.checkShaderErrors=!!w.debug;let ke=ye.getContext();ye.setPixelRatio(Math.min(window.devicePixelRatio||1,1.65)),ye.shadowMap.enabled=!0,ye.shadowMap.type=Ps,ye.shadowMap.autoUpdate=!1,ye.shadowMap.needsUpdate=!0,ye.outputColorSpace=wn,ye.toneMapping=ol,ye.toneMappingExposure=1.05;let Ee=H0(ye,de);S.replaceChildren(ye.domElement),ye.domElement.setAttribute("aria-label","体素小屋。可拖动旋转、滚轮缩放，也可使用下方家具按钮浏览内容。");let Me=new ja(de,ye.domElement);Me.enableDamping=!0,Me.dampingFactor=.085,Me.enablePan=!1,Me.minDistance=1.5,Me.maxDistance=36,Me.minPolarAngle=.06,Me.maxPolarAngle=Math.PI*.49,Me.minAzimuthAngle=-.17,Me.maxAzimuthAngle=Math.PI*.59;let _e=new si(1,1,1),Fe=new oi({roughness:.79,metalness:.015,fog:!1}),Pe=new oi({roughness:1,emissive:"#ffad45",fog:!1}),He=new Pn({color:"#fff2be",toneMapped:!1,fog:!1}),$e=document.createElement("canvas");$e.width=$e.height=64;let D=$e.getContext("2d"),L=D.createRadialGradient(32,32,0,32,32,32);for(let[c,p]of[[0,1],[.12,.7],[.32,.28],[.65,.06],[1,0]])L.addColorStop(c,`rgba(255,255,255,${p})`);D.fillStyle=L,D.fillRect(0,0,64,64);let re=new Mi($e),q=[],C=[],z=null;function ee(){let c=new Qr({map:re,color:"#ffffff",vertexColors:!0,size:1,transparent:!0,opacity:0,blending:Is,depthWrite:!1,toneMapped:!1,fog:!1});return c.customProgramCacheKey=()=>"room-halo-vc-v1",c.onBeforeCompile=p=>{p.vertexShader=`attribute float aSize;
attribute float aHaloOffset;
`+p.vertexShader.replace("#include <project_vertex>",`
            vec4 mvPosition = modelViewMatrix * vec4(transformed, 1.0);
            mvPosition.xyz -= normalize(mvPosition.xyz) * aHaloOffset;
            gl_Position = projectionMatrix * mvPosition;
          `).replace("gl_PointSize = size;","gl_PointSize = aSize;")},c}function te(c,p,b,y="#ff9d40"){let E=new Ze(y);for(let k of p)C.push({parent:c,local:new P(k[0],k[1],k[2]),diameter:b,r:E.r,g:E.g,b:E.b})}function be(c,p,b,y="#ff9d40"){let E=p.length,k=new Lt,B=new Float32Array(E*3),N=new Float32Array(E),se=new Float32Array(E),ge=new Float32Array(E*3),V=new Ze(y);for(let Ge=0;Ge<E;Ge++)B[Ge*3]=p[Ge][0],B[Ge*3+1]=p[Ge][1],B[Ge*3+2]=p[Ge][2],N[Ge]=b,se[Ge]=b*.07,ge[Ge*3]=V.r,ge[Ge*3+1]=V.g,ge[Ge*3+2]=V.b;k.setAttribute("position",new an(B,3)),k.setAttribute("aSize",new an(N,1)),k.setAttribute("aHaloOffset",new an(se,1)),k.setAttribute("color",new an(ge,3));let oe=new es(k,ee());oe.renderOrder=4,c.add(oe),q.push(oe)}function xe(c){for(let p=c;p;p=p.parent)if(!p.visible)return!1;return!0}function pe(){if(!C.length)return;let c=C.length,p=new Lt,b=new Float32Array(c*3),y=new Float32Array(c),E=new Float32Array(c),k=new Float32Array(c*3);for(let B=0;B<c;B++){let N=C[B];y[B]=N.diameter,E[B]=N.diameter*.07,k[B*3]=N.r,k[B*3+1]=N.g,k[B*3+2]=N.b}p.setAttribute("position",new an(b,3)),p.setAttribute("aSize",new an(y,1)),p.setAttribute("aHaloOffset",new an(E,1)),p.setAttribute("color",new an(k,3)),z=new es(p,ee()),z.renderOrder=4,z.frustumCulled=!1,ne.add(z),q.push(z)}let Ie=new P;function we(){if(!z)return;let c=z.geometry.attributes.position,p=z.geometry.attributes.aSize;for(let b=0;b<C.length;b++){let y=C[b];xe(y.parent)?(Ie.copy(y.local).applyMatrix4(y.parent.matrixWorld),c.array[b*3]=Ie.x,c.array[b*3+1]=Ie.y,c.array[b*3+2]=Ie.z,p.array[b]=y.diameter):p.array[b]=0}c.needsUpdate=!0,p.needsUpdate=!0}let Ae=document.createElement("canvas");Ae.width=Ae.height=128;let Ce=Ae.getContext("2d"),De=Ce.createRadialGradient(64,64,5,64,64,64);De.addColorStop(0,"rgba(0,0,0,.97)"),De.addColorStop(.48,"rgba(0,0,0,.81)"),De.addColorStop(.75,"rgba(0,0,0,.32)"),De.addColorStop(1,"rgba(0,0,0,0)"),Ce.fillStyle=De,Ce.fillRect(0,0,128,128);let Qe=new Mi(Ae),ft=new Pn({map:Qe,color:"#2c2118",transparent:!0,depthWrite:!1,toneMapped:!1,fog:!1}),Ot=new Si(1,1),St=new In(Ot,ft,64);St.count=0,St.renderOrder=2,St.frustumCulled=!1,ne.add(St);let Ye=new Map,I=new un().setFromAxisAngle(new P(1,0,0),-Math.PI/2),fe=new at,X=new at,W=new Hn(new P(0,-1,0),1e6),Y=[...ye.clippingPlanes,W];ye.clippingPlanes=Y;let Z=1,le=!1,K=!1,Ue=!1,Ne=new Map,ve=[],me={},G=[],Bt={},gn={},qt={},En={},_n=[],Xe=new at,Je=new un,ue=new P,Ve=new P,rt=new Ze,mt=0;function Le(c,p=0,b=0,y=0,E=0,k=ne){let B=new An;return B.position.set(p,b,y),B.rotation.y=E,B.userData.station=c,k.add(B),B}function Ke(c){let p=c.userData.station,b=Le(p,0,0,0,0,c);return(gn[p]||(gn[p]=[])).push(b),b}let st=Le(""),jt=Le(""),wt=Le(""),Ct=Le(""),Jt=Le("");function T(c,p,b,y,E,k,B,N=u.oak,se=0,ge=0){Ne.has(c)||Ne.set(c,[]),Ne.get(c).push({x:p,y:b,z:y,w:E,h:k,d:B,tint:N,ry:se,rz:ge}),mt++}function ot(c,p,b,y,E,k){T(c,p,b,y,E,E,E,k)}function Mt(c,p,b,y,E=1,k=u.rose,B=null){for(let N=0;N<4;N++){let se=(.36+N*.055)*E;T(c,p,b+(.08+N*.13)*E,y,se,.13*E,se,N===3?u.cream:k)}T(c,p,b+.54*E,y,.43*E,.024*E,.43*E,u.edge);for(let N=0;N<7;N++){let se=N*2.4,ge=.72+N%3*.22,V=Math.cos(se)*.34,oe=Math.sin(se)*.34;for(let it=0;it<5;it++){let ut=it/4;T(c,p+V*ut*E,b+(.57+ge*ut*.51)*E,y+oe*ut*E,.086*E,.18*E,.088*E,u.tealDark)}let Ge=b+(.48+ge*.64)*E;for(let it=0;it<3;it++){let ut=p+V*E,bt=y+(oe+.025)*E;if(T(c,ut,Ge+it*.085*E,bt,.205*E,.13*E,.18*E,it===2?u.leaf:u.green),it===1)for(let Et of[-1,1])ot(c,p+(V+Et*.1)*E,Ge+.085*E,bt,.13*E,u.green)}!B||N%3===0||(T(c,p+V*E,Ge+.18*E,y+(oe+.025)*E,.26*E,.088*E,.177*E,B),T(c,p+V*E,Ge+.206*E,y+(oe+.025)*E,.1*E,.058*E,.1*E,u.mustard))}}function xn(c,p,b,y,E,k=.64,B=.16){T(c,p,b+k/2,y,B,k,.43,E),T(c,p,b+k/2,y+.221,B*.62,.024,.012,u.brass),T(c,p,b+k-.09,y+.221,B*.72,.022,.012,u.paper),T(c,p,b+k-.015,y,B*.7,.018,.38,u.paper)}function wi(c,p,b,y,E=1){T(c,p,b+.06*E,y,.48*E,.12*E,.48*E,u.brass),T(c,p,b+.4*E,y,.075*E,.65*E,.075*E,u.edge);let k=Le(c.userData.station,p,b,y,0,c);k.userData.material=Pe;for(let B=0;B<5;B++){let N=(.68-B*.075)*E;T(k,0,(.6+B*.085)*E,0,N,.087*E,N,B===0?"#e59342":"#ffe4a7")}T(c,p,b+.968*E,y,.26*E,.029*E,.26*E,u.brass),te(c,[[p,b+.8*E,y]],5.3*E)}function F(c,p,b=u.cream,y=u.teal,E=u.oak){T(c,0,1.48,p,3.96,.068,.075,E);for(let k of[-1,1]){ot(c,k*1.99,1.48,p,.14,u.brass);for(let B=0;B<6;B++){ot(c,k*(1.12+B*.15),1.45,p,.072,u.brass);for(let N=0;N<13;N++){let se=.34+.57*Math.pow(Math.abs(N-9)/9,1.4),ge=k*(1.91-se*(B+.5)/6),V=p+(B%2?.1:.05),oe=B%2?b:m(b,E,.24);T(c,ge,1.28-N*.212,V,se/6+.012,.215,.09,N===12?y:oe)}}T(c,k*1.73,-.59,p+.1,.44,.13,.2,y),T(c,k*1.73,-.59,p+.21,.45,.034,.025,u.brass),T(c,k*1.56,-.78,p+.18,.052,.31,.052,u.brass),ot(c,k*1.56,-.95,p+.18,.11,y)}}function ce(c,p,b,y,E){T(c,0,4.67,0,p,.16,.4,b),T(c,0,4.77,0,p+.06,.065,.49,E),T(c,0,4.86,0,p+.16,.13,.56,b);let k=Math.round(p/.36),B=p/k;for(let N=0;N<k;N++){let se=(N-(k-1)/2)*B;T(c,se,4.967,-.045,B-.009,.12,.55,N%3?y:m(y,E,.15)),T(c,se,4.88,-.38,B-.009,.11,.22,y),N%3===1&&T(c,se,4.57,.07,.13,.17,.32,b)}}function Se(c,p,b,y){let E=Le("",0,0,0,0,c),k=[];E.userData.material=He,_n.push(E);let B=p/b,N=se=>-y*4*se*(1-se);for(let se=0;se<b;se++){let ge=(se+.5)*B-p/2,V=N((se+.5)/b),oe=N((se+1)/b)-N(se/b);T(c,ge,V,0,Math.hypot(B,oe)+.012,.025,.025,u.edge,0,Math.atan2(oe,B)),T(c,ge,V-.054,0,.065,.115,.065,u.brass),T(E,ge,V-.16,0,.12,.13,.12,u.paper),k.push([ge,V-.16,0])}return te(c,k,2.55),c}function Re(c,p,b,y,E){for(let k=0;k<E;k++){let B=Math.sin(k*1.24)*.063,N=k%2?1:-1;T(c,p+B,b-k*.128,y,.071,.17,.074,"#365442"),T(c,p+B+N*.077,b-k*.128,y+.04,.162,.126,.117,["#488052","#659646","#a6b741","#377358"][k%4],0,.37*N)}}T(st,0,-.49,.6,12.05,.44,10.45,u.tealDark),T(st,0,-.23,.6,12.14,.31,10.52,u.edge),T(st,0,-.33,.6,12.19,.055,10.57,u.oak),T(st,0,-.112,.6,12.23,.086,10.61,u.wood);for(let c of[-5.88,5.88])for(let p of[-4.45,5.65])T(st,c,-.43,p,.46,.59,.46,u.edge),T(st,c,-.26,p,.48,.13,.48,u.brass);let Te=["#be8156","#cf9561","#dca675","#dfa969","#d19b69","#cf8f60","#d99d6b"];for(let c=0;c<27;c++)for(let p=0;p<7;p++){let b=-5.98+p*2.15-c*.85%2.15,y=Math.max(-5.98,b),E=Math.min(5.98,b+2.14);if(E<=y)continue;let k=-4.39+c*.378,B=E-y,N=c*37+p*11+c*p,se=Te[N%Te.length];T(jt,(y+E)/2,-.043,k,B,.065,.369,se);for(let ge=0;ge<3;ge++){let V=(N+ge*7)%19/19;T(jt,y+(.24+V*.52)*B,-.009,k+(ge-1)*.081,B*(.18+V*.27),.003,.013,m(se,ge===1?u.edge:u.cream,.18))}}T(wt,0,.79,-4.47,12,1.58,.22,"#598578"),T(wt,-5.62,3.16,-4.47,.76,3.2,.22,"#f0d6ae"),T(wt,2.02,3.16,-4.47,7.96,3.2,.22,"#f0d6ae"),T(wt,-3.6,4.49,-4.47,3.29,.53,.22,"#f0d6ae"),T(Ct,-5.9,.78,.6,.22,1.56,10.18,"#598578"),T(Ct,-5.9,3.15,-1.35,.22,3.2,6.3,"#ebcda7");for(let c=-5.5;c<5.8;c+=.52)T(wt,c,.83,-4.31,.065,1.28,.1,"#92afa0");for(let c=-4.2;c<5.7;c+=.52)T(Ct,-5.74,.83,c,.1,1.28,.065,"#92afa0");for(let[c,p]of[[.19,u.tealDark],[1.45,u.tealDark],[1.55,u.oak]])T(wt,0,c,-4.29,12,.1,.19,p),T(Ct,-5.72,c,.6,.19,.1,10.2,p);for(let c of[-5.8,-1.65,5.84])T(wt,c,2.39,-4.36,.22,4.76,.38,u.wood);for(let[c,p]of[[1.72,4.7],[5.62,1.55]])T(Ct,-5.87,p/2,c,.4,p,.21,u.wood);T(Ct,-5.85,1.59,3.72,.47,.1,4.04,u.wood);for(let c=0;c<6;c++)for(let p=0;p<12;p++){let b=-1.25+p*.59+c%2*.295;T(wt,b,1.9+c*.47,-4.353,.085,.085,.016,"#dbb688",0,Math.PI/4)}let ze=Le("",0,0,-4.46,0,wt),qe=Le("",-5.9,0,-1.27,Math.PI/2,Ct);ce(ze,12.24,u.edge,u.tealDark,u.oak),ce(qe,6.14,u.edge,u.tealDark,u.oak);let et=Se(Le("",3.59,4.58,-4.04),4.36,9,.42),nt=Se(Le("",-5.52,4.55,-1.35,Math.PI/2),5.86,11,.34);for(let[c,p]of[[5.73,9],[5.4,5],[-1.82,6],[-5.38,8]])Re(Jt,c,4.65,-4.03,p);for(let[c,p]of[[1.56,9],[1.25,5]])Re(Jt,-5.52,4.62,c,p);let ct=Le("",-3.6,2.94,-4.45),Tt=Le("",0,0,0,0,ct);for(let c of[-1.65,1.65])T(Tt,c,0,.06,.16,2.83,.32,u.wood);for(let c of[-1.39,1.39])T(Tt,0,c,.07,3.49,.14,.34,u.wood);for(let c of[-.54,.54])T(Tt,c,0,.13,.074,2.72,.14,u.cream);for(let c of[-.31,.72])T(Tt,0,c,.13,3.24,.078,.14,u.cream);T(Tt,0,-1.48,.29,3.78,.14,.68,u.oak);for(let c of[-1.08,0,1.08])T(Tt,c,1.03,.17,.35,.35,.045,u.brass,0,Math.PI/4),T(Tt,c,1.03,.197,.23,.23,.022,u.teal,0,Math.PI/4);F(Tt,.34,"#fff0d1",u.rose,u.edge),Mt(ct,-1.05,-1.4,.33,.48);let Rt=Le("",0,0,0,0,ct);T(Rt,.7,-1.38,.41,.16,.3,.12,u.brass),T(Rt,.7,-1.24,.41,.1,.06,.1,u.mustard),T(Rt,.94,-1.38,.41,.06,.22,.06,u.cream),T(Rt,1.18,-1.39,.41,.32,.035,.23,u.teal),T(Rt,1.18,-1.355,.41,.29,.03,.2,u.rose),T(Rt,1.18,-1.32,.41,.24,.03,.16,u.paper);let lt=new oi({color:"#d7e9e7",roughness:.16,metalness:0,transparent:!0,fog:!1,opacity:.13,depthWrite:!1,side:Ei,forceSinglePass:!0}),zt=new Si(3.16,2.62),pn=new Wt(zt,lt);pn.position.set(-3.6,2.93,-4.415),pn.renderOrder=0,ne.add(pn);for(let[c,p,b,y,E,k,B]of[[0,.075,-4.325,11.86,.13,.07,u.cream],[-5.755,.075,.62,.07,.13,10.02,u.cream],[0,.148,-4.325,11.86,.022,.082,u.edge],[-5.755,.148,.62,.082,.022,10.02,u.edge],[0,4.735,-4.325,11.86,.055,.06,u.cream],[-5.76,2.4,-4.33,.055,4.55,.055,u.cream],[-5.17,2.93,-4.47,.072,2.7,.22,u.cream],[-1.98,2.93,-4.47,.072,2.7,.22,u.cream],[-3.575,4.235,-4.47,3.26,.075,.22,u.cream],[-3.575,1.61,-4.47,3.26,.075,.22,u.cream],[-5.16,2.93,-4.345,.018,2.74,.028,u.edge],[-1.99,2.93,-4.345,.018,2.74,.028,u.edge],[-3.575,4.242,-4.345,3.26,.018,.028,u.edge]])T(Jt,c,p,b,y,E,k,B);let Dt={x:1.38,y:3.36,z:-4.31,cell:.071};for(let c=-3;c<=3;c++)for(let p=-3;p<=3;p++){let b=Math.hypot(p,c);b>3.22||T(Jt,Dt.x+p*Dt.cell,Dt.y+c*Dt.cell,Dt.z,Dt.cell-.006,Dt.cell-.006,.035,b>2.55?u.edge:u.paper)}T(Jt,Dt.x,Dt.y+.035,Dt.z+.022,.022,.16,.018,u.dark),T(Jt,Dt.x+.045,Dt.y,Dt.z+.022,.12,.022,.018,u.dark),ot(Jt,Dt.x,Dt.y,Dt.z+.028,.034,u.brass),T(Jt,Dt.x,Dt.y+.25,Dt.z,.026,.09,.022,u.brass);for(let[c,p,b]of[[2.12,.4,u.rose],[4.46,.57,u.teal],[5.32,.41,u.oak]])Mt(Jt,-5.77,1.63,c,p,b,c===4.46?u.cream:u.rose);for(let[c,p]of[[2.42,1.37],[5.12,1.04]]){T(Jt,c,3.005,-4.195,p,.104,.326,u.oak);for(let b of[-1,1])T(Jt,c+b*(p/2-.115),2.847,-4.25,.076,.22,.164,u.edge)}for(let c=0;c<4;c++)xn(Jt,1.943+c*.145,3.055,-4.21,[u.teal,u.rose,u.mustard,u.navy][c],.478-c*.043,.124);Mt(Jt,2.866,3.052,-4.178,.434,u.teal),Mt(Jt,4.963,3.052,-4.178,.52,u.rose,u.cream),Re(Jt,4.782,3.17,-3.974,5),T(Jt,5.385,3.221,-4.16,.156,.321,.176,u.cream),ot(Jt,5.385,3.42,-4.16,.085,u.mustard);let At=me.desk=Le("desk",-3.7,0,-3.45),Ut=Ke(At);T(At,0,1.22,0,3.3,.18,1.3,u.oak);for(let c=0;c<11;c++)T(At,-1.49+c*.298,1.318,0,.285,.017,1.27,c%3?"#d8b68b":"#c9a779");for(let c of[-1.42,1.42])for(let p of[-.46,.46])T(Ut,c,.58,p,.14,1.16,.14,u.edge);for(let c=0;c<3;c++)T(Ut,1.03,.43+c*.25,.02,.68,.235,1,u.teal),T(Ut,1.03,.43+c*.25,.55,.19,.05,.06,u.brass);for(let c of[-1,1]){T(At,c*.3-.12,1.365,.07,.59,.055,.76,u.rose,0,c*.045);for(let p=0;p<4;p++)T(At,c*.29-.12,1.397+p*.009,.07,.54,.008,.7,u.paper,0,c*.035);for(let p=0;p<6;p++)T(At,c*.29-.12,1.442,-.17+p*.073,.38,.007,.012,"#acb3a0")}T(At,.5,1.37,.28,.04,.045,.57,u.navy,-.26),wi(At,-1.13,1.32,-.24,.76),T(At,.77,1.49,-.36,.26,.34,.26,u.cream);for(let c=0;c<4;c++)T(At,.69+c*.05,1.76,-.37,.027,.41,.03,c%2?u.rose:u.navy,0,(c-1)*.1);for(let c=0;c<3;c++)T(At,.34+c*.02,1.35+c*.028,-.42,.3,.023,.23,[u.mustard,u.rose,u.tealLight][c]);T(At,-1.34,1.42,.32,.17,.22,.17,u.cream),T(At,-1.45,1.47,.32,.05,.08,.05,u.cream),T(At,-1.34,1.53,.32,.12,.02,.12,u.edge),T(At,1.34,1.38,-.5,.38,.055,.29,u.teal),T(At,1.34,1.435,-.5,.34,.045,.26,u.rose),T(At,1.34,1.49,-.5,.28,.045,.22,u.paper);let tn=Le("desk",-.4,0,1.27,-.18,At);T(tn,0,.7,0,.87,.17,.82,u.teal);for(let c of[-.34,.34])for(let p of[-.29,.29])T(tn,c,.34,p,.1,.68,.1,u.edge);for(let c=0;c<5;c++)T(tn,-.35+c*.176,1.18,.33,.12,.86,.12,u.teal);T(tn,0,1.59,.33,.9,.13,.16,u.tealDark),T(tn,0,.8,.02,.78,.065,.72,u.rose);let on=me.calendar=Le("calendar",-5.69,2.84,-2.98,Math.PI/2);T(on,0,0,0,1.9,1.72,.09,u.edge),T(on,0,0,.06,1.72,1.54,.08,"#b59265"),T(on,-.25,.11,.12,1,1.23,.07,u.paper),T(on,-.25,.63,.17,1.01,.23,.05,u.rose);for(let c=0;c<7;c++)for(let p=0;p<4;p++)T(on,-.65+c*.128,.34-p*.18,.17,.065,.064,.012,p===1&&c===3?u.rose:"#b6b5a2");for(let c=0;c<3;c++)T(on,.58,.46-c*.43,.16,.4,.32,.03,[u.mustard,u.tealLight,u.cream][c],0,(c-1)*.08),ot(on,.58,.56-c*.43,.19,.043,u.rose);let ht=me.shelf=Le("shelf",-5.19,0,-.1,Math.PI/2),xt=Ke(ht);T(xt,0,1.74,-.32,2.68,3.45,.09,u.edge);for(let c of[-1.37,1.37])T(xt,c,1.77,0,.16,3.54,.78,u.oak);for(let c=0;c<5;c++)if(T(ht,0,.18+c*.84,0,2.9,.12,.85,u.oak),c!==4){for(let p=0;p<(c===2?6:11);p++)xn(ht,-1.17+p*.228,.245+c*.84,.035,[u.teal,u.rose,u.navy,u.mustard,u.cream][(p+c*2)%5],.49+(p*7+c)%4*.065,.15+p%2*.025);if(c===2){for(let p=0;p<3;p++)T(ht,.7,1.99+p*.12,.1,.65,.1,.42,p%2?u.tealLight:u.cream);T(ht,.7,2.42,.1,.35,.13,.3,u.brass)}}Mt(ht,.87,3.6,0,.68,u.teal);for(let c of[-1,1]){for(let p of[.19,3.54])T(xt,c*1.36,p,0,.17,.18,.84,u.wood);for(let p of[.18,1.02,1.86,2.7,3.54])ot(xt,c*1.363,p,.382,.081,u.brass)}for(let c=0;c<5;c++)T(xt,0,.128+c*.84,.395,2.79,.053,.059,u.wood);for(let c=0;c<3;c++)T(ht,-.67,3.67+c*.12,0,.66,.1,.47,[u.teal,u.paper,u.rose][c]);let $t=me.wardrobe=Le("wardrobe",-.25,0,-3.63);T($t,0,1.68,-.39,2.55,3.25,.1,u.tealDark);for(let c of[-1.32,1.32])T($t,c,1.7,0,.16,3.4,1.05,u.teal);for(let c of[.2,3.4])T($t,0,c,0,2.85,.18,1.15,u.teal);T($t,0,2.83,0,2.53,.06,.06,u.brass);for(let c=0;c<6;c++){let p=-.91+c*.36;T($t,p,2.67,0,.04,.28,.04,u.brass);for(let b=0;b<9;b++)T($t,p,2.48-b*.125,.04,.21+(b<2?.1:b*.009),.122,.51,[u.rose,u.cream,u.navy,u.mustard,u.tealLight,u.paper][c])}for(let c of[-.67,.67])T($t,c,.51,0,1.15,.5,.89,u.oak),T($t,c,.54,.48,.26,.06,.06,u.brass);for(let c of[-1,1]){let p=Le("wardrobe",c*1.31,0,.56,0,$t);G.push({group:p,side:c});let b=Ke(p);T(b,-c*.647,1.84,0,1.28,2.92,.095,u.teal);let y=-c*.647;for(let E of[-.538,.538])T(b,y+E,1.84,.078,.082,2.69,.056,u.tealDark);for(let E of[.51,1.17,3.16])T(b,y,E,.078,1.12,.082,.06,u.tealDark);for(let[E,k]of[[.84,.465],[2.165,1.806]]){T(b,y,E,.065,.918,k,.06,"#498985");for(let B of[-.415,.415])T(b,y+B,E,.099,.021,k-.08,.018,u.tealLight);for(let B of[-1,1])T(b,y,E+B*(k/2-.04),.1,.85,.023,.018,u.tealLight)}T(b,y,2.42,.104,.313,.313,.022,u.tealDark,0,Math.PI/4),T(b,y,2.42,.12,.212,.212,.02,u.brass,0,Math.PI/4);for(let E=0;E<8;E++){let k=E*Math.PI/4;T(b,y+Math.cos(k)*.298,2.42+Math.sin(k)*.298,.11,E%2?.079:.112,.03,.021,u.brass,0,k)}for(let E of[1.56,1.91])T(p,-c*1.142,E,.102,.112,.091,.073,u.brass);T(p,-c*1.142,1.74,.117,.054,.37,.056,u.brass)}for(let[c,p,b]of[[-.58,1.04,u.wood],[.56,.88,u.mustard]]){T($t,c,3.69,-.05,p,.38,.73,b),T($t,c,3.88,-.05,p+.042,.073,.774,m(b,u.cream,.3));for(let y of[-.28,.28])T($t,c+y*p,3.71,-.05,.067,.439,.79,u.edge);T($t,c,3.78,.34,.14,.14,.048,u.brass)}T($t,.88,3.99,.18,.18,.16,.18,u.edge),T($t,.88,4.1,.18,.23,.045,.23,u.brass);for(let c=0;c<4;c++)T($t,.8+c*.055,4.15+c*.055,.18,.12,.1,.12,c%2?u.leaf:u.tealDark);Re($t,.89,4.09,.444,5),Re($t,1.136,3.92,.45,3);let Yt=me.bed=Le("bed",3.9,0,-2.2);for(let c of[-1.18,1.18])for(let p of[-1.64,1.64])T(Yt,c,.21,p,.17,.43,.17,u.edge);T(Yt,0,.43,0,2.81,.24,3.78,u.oak);let Bi=Ke(Yt);T(Bi,0,1.01,-1.89,2.7,1.18,.09,u.edge);for(let c=-6;c<=6;c++){let p=1.34-Math.abs(c)*.035;T(Bi,c*.198,.39+p/2,-1.82,.193,p,.15,u.teal),T(Bi,c*.198,.39+p,-1.82,.196,.07,.18,u.oak),c%2===0&&ot(Bi,c*.198,1.22,-1.739,.04,u.brass)}for(let c of[-1,1])T(Bi,c*1.317,1.06,-1.83,.15,1.37,.2,u.wood),T(Bi,c*1.317,1.74,-1.83,.17,.08,.21,u.brass);T(Yt,0,.325,0,2.72,.075,3.64,u.edge),T(Yt,0,.68,0,2.65,.28,3.59,u.paper),T(Yt,0,.645,0,2.68,.048,3.61,"#dabd98");for(let c=-11;c<=11;c++)for(let p=0;p<24;p++){let b=-.87+p*.115,y=Math.abs(c)===11,E=.995-(y?.06:0)+.019*Math.cos(c*1.19)-(p===23?.055:0),k=y||p===23?.57:.805,B=Math.abs((c+15)%6-3),N=Math.abs((p+2)%6-3),ge=p===0||p===1||p===22||B+N===3?"#a9c3ac":B+N===0?u.paper:B+N<3?"#6e9990":u.teal;T(Yt,c*.12,(k+E)/2,b,.12,E-k,.115,ge)}for(let c of[-1,1]){let p=c*.67;T(Yt,p,.93,-1.38,1.12,.17,.61,u.cream),T(Yt,p,1.03,-1.38,.98,.16,.55,u.paper),T(Yt,p,1.12,-1.38,.74,.055,.44,u.paper);for(let b of[-1,1])T(Yt,p+b*.47,1.04,-1.38,.05,.15,.58,u.tealLight)}T(Yt,.02,1.19,-1.16,.55,.5,.22,u.mustard,0,-.13),T(Yt,.02,1.2,-1.04,.22,.22,.03,u.cream,0,.68);for(let c=0;c<24;c++){let p=-1.39+c*.12,b=c%6===2,y=c===23?.115:.12,E=1.056+Math.sin(c*1.45)*.014;T(Yt,p,E,1.26,y,.106,.76,b?"#dc9b79":u.rose);for(let k of[-1,1])T(Yt,p,E+.056,1.26+k*.27,y,.016,.039,u.cream);c%2&&T(Yt,p,E-.045,1.712,.056,.045,.16,u.cream),(c===0||c===23)&&T(Yt,p,.82,1.26,y,.48,.76,u.rose)}T(Yt,.62,1.058,.28,.41,.062,.53,u.navy,-.26),T(Yt,.62,1.097,.28,.33,.036,.47,u.paper,-.26),T(Yt,.62,1.128,.28,.41,.026,.53,u.tealDark,-.26),T(Yt,.62,1.145,.24,.23,.012,.092,u.brass,-.26);for(let c of[-2.25,-1.71])for(let p of[-1.4,-.78])T(Yt,c,.12,p,.09,.24,.09,u.edge);T(Yt,-1.98,.535,-1.09,.69,.76,.76,u.wood),T(Yt,-1.98,.953,-1.09,.75,.102,.85,u.oak);for(let c of[.36,.707])T(Yt,-1.98,c,-.687,.59,.297,.076,u.cream),T(Yt,-1.98,c,-.606,.17,.052,.09,u.brass);wi(Yt,-1.98,1.01,-1.09,.79);let cs=Ke(me.rug=Le("rug",-1.65,0,1.62));for(let c=-22;c<=22;c++)for(let p=-16;p<=16;p++){let b=Math.hypot(c/23,p/17);if(b>1)continue;let y=Math.cos(Math.atan2(p,c)*10),E=Math.abs((c+27)%9-4)+Math.abs((p+18)%9-4),k="#e5d8b8";b>.951?k=u.tealDark:b>.845?k=y>.46?u.mustard:u.rose:b>.78?k=u.paper:b>.725+y*.038?k=u.teal:E===2?k="#dbcaab":E===0&&(k=u.rose),T(cs,c*.115,.025,p*.115,.112,.036,.112,k)}let dn=me.radio=Le("radio",-5.12,0,3,Math.PI/2),Zi=Ke(dn);for(let c of[-.94,.94])for(let p of[-.34,.34])T(Zi,c,.17,p,.12,.34,.12,u.edge);T(Zi,0,.64,0,2.34,.78,.95,u.oak);for(let c=0;c<16;c++)T(Zi,-.97+c*.129,.65,.495,.06,.58,.07,u.edge);T(dn,-.35,1.37,-.02,1.3,.64,.5,u.tealDark),T(dn,-.55,1.38,.25,.69,.44,.035,u.cream);for(let c=0;c<7;c++)for(let p=0;p<4;p++)ot(dn,-.81+c*.088,1.24+p*.091,.278,.027,u.edge);T(dn,.055,1.45,.253,.24,.15,.04,u.mustard);for(let c=0;c<6;c++)T(dn,-.036+c*.036,1.46,.278,.012,c%2?.042:.081,.018,u.edge);T(dn,-.35,1.667,-.02,1.3,.06,.5,u.wood);for(let c of[-.68,-.021])T(dn,c,1.767,-.039,.078,.171,.086,u.brass);T(dn,-.35,1.84,-.039,.736,.083,.103,u.edge);for(let c of[-.01,.13])ot(dn,c,1.23,.29,.09,u.brass);T(dn,-.86,1.99,-.09,.027,.72,.027,u.brass,0,-.22);for(let c=0;c<4;c++)T(dn,.73,1.09+c*.075,.04,.49,.057,.51,c%2?u.paper:u.rose);Mt(dn,.71,1.35,-.03,.47);let Ai=me.garden=Le("garden",4.4,0,3.4),ks=Ke(Ai);for(let c=0;c<3;c++){let p=.18+c*.26,b=-.62+c*.55;T(ks,b,p,-.13,.62,.09,.8,u.oak);for(let y of[-.45,.17])T(ks,b,p/2,y,.07,p,.07,u.edge);Mt(Ai,b,p+.05,-.11,[.73,.92,1.15][c],[u.teal,u.rose,u.oak][c],[u.cream,"#e9605c","#faf2cb"][c])}let fn=Ke(me.lounge=Le("lounge",-2.85,0,1.3,Math.PI/2));for(let c of[-.57,.57])for(let p of[-.5,.5])T(fn,c,.17,p,.13,.34,.13,u.edge);T(fn,0,.46,0,1.44,.25,1.5,u.oak);for(let c=0;c<10;c++)for(let p=0;p<9;p++)ot(fn,-.58+c*.13,.69+(c>0&&c<9&&p>0&&p<8?.04:0),-.48+p*.13,.132,(c+p)%4?"#c89669":"#d4a87a");for(let c=-5;c<=5;c++){let p=1.24-Math.abs(c)*.039;T(fn,c*.13,.53+p/2,-.64,.129,p,.2,c%2?u.rose:"#c97149")}for(let c of[-1,1]){let p=c*.76;T(fn,p,.8,0,.2,.75,1.45,u.wood),T(fn,p,1.2,.02,.24,.11,1.51,u.edge),T(fn,p,1.234,.02,.2,.067,1.45,u.oak),T(fn,c*.862,.823,.03,.023,.47,1.08,u.oak);for(let b=0;b<8;b++)T(fn,c*.875,.82,-.435+b*.134,.008,.37,.038,u.wood)}for(let c=-2;c<=2;c++)for(let p=-2;p<=2;p++){let b=Math.abs(c)+Math.abs(p);T(fn,c*.125,1.12+p*.125,-.397,.125,.125,b>=3?.16:.238,b===2?u.cream:u.mustard)}T(fn,0,1.668,-.64,1.304,.133,.217,u.wood),T(fn,-.36,1.811,-.6,.46,.153,.28,u.teal);for(let c=0;c<6;c++)T(fn,-.55+c*.078,1.47,-.47,.076,.55,.09,c%3?u.teal:u.tealLight),T(fn,-.55+c*.078,1.16,-.47,.035,.096,.06,u.paper);T(fn,.19,.833,.26,.42,.06,.45,u.paper,.26),T(fn,.19,.874,.26,.45,.021,.47,u.tealDark,.26);let qa=Ke(me.readingLamp=Le("readingLamp",-4.1,0,.16));wi(qa,0,1.13,0,1.08),T(qa,0,.61,0,.07,1.25,.07,u.edge),T(qa,0,.065,0,.5,.13,.5,u.brass);let Hs=Ke(me.stool=Le("stool",-.95,0,1.6));for(let c=0;c<5;c++)T(Hs,0,.16+c*.095,0,.95-Math.abs(c-2)*.09,.095,.83,c%2?"#c89963":"#d9b486");T(Hs,0,.67,0,1.25,.1,1,u.edge),T(Hs,-.14,.75,.03,.74,.045,.56,u.oak);for(let c of[-.32,.02])T(me.stool,c,.796,.02,.256,.032,.258,u.cream),T(me.stool,c,.85,.02,.17,.102,.17,u.paper),T(me.stool,c,.9,.02,.13,.015,.13,u.edge),T(me.stool,c+.104,.87,.02,.067,.066,.041,u.paper);T(me.stool,.343,.801,-.106,.244,.055,.263,u.teal);for(let c=0;c<3;c++)T(me.stool,.343,.837+c*.027,-.106,.166,.027,.185,u.mustard,c*.4);let hr=me.art=Le("art",3.92,2.99,-4.25);T(hr,0,0,0,.58,.82,.08,u.edge),T(hr,0,0,.05,.46,.68,.04,u.paper),T(hr,0,-.03,.074,.024,.41,.014,u.tealDark,0,-.13);for(let c=0;c<4;c++){let p=c%2?-1:1;T(hr,p*.067,-.136+c*.068,.084,.153,.069,.022,c%2?u.green:u.teal,0,p*.55)}T(hr,.038,.185,.097,.142,.142,.032,u.rose),T(hr,.038,.185,.118,.067,.067,.028,u.mustard);let Fr=me.entrance=Le("entrance",5.89,0,1.25,-Math.PI/2),gt=Le("entrance",0,0,0,0,Fr);for(let c of[-1,1]){T(gt,c*1.21,1.72,0,.29,3.45,.35,u.edge),T(gt,c*1.22,1.72,-.18,.17,3.42,.08,u.oak);for(let p of[.22,3.14])T(gt,c*1.21,p,0,.37,.19,.52,u.tealDark)}T(gt,0,3.33,0,2.82,.22,.52,u.edge),T(gt,0,3.43,0,3,.092,.64,u.oak);for(let c=-5;c<=5;c++)T(gt,c*.28,3.53,-.06,.273,.12,.66,u.tealDark),T(gt,c*.28,3.45,-.49,.273,.11,.24,u.tealDark);T(gt,0,.025,-.16,2.2,.05,.58,u.edge);for(let c=0;c<3;c++){let p=-.13-c*.17,b=-.54-c*.36;T(gt,0,p,b,2.48,.17,.4,"#c6cab9"),T(gt,0,p+.061,b,2.56,.06,.43,u.oak)}let li=Le("entrance",1.2,2.6,-.48,0,gt);T(li,0,.38,.14,.08,.08,.54,u.edge),T(li,0,.25,0,.045,.29,.045,u.brass);for(let c of[-.21,.21])T(li,0,c,0,.37,.065,.37,u.edge);let Gn=Le("entrance",0,0,0,0,li);Gn.userData.material=Pe,T(Gn,0,0,0,.28,.37,.28,"#ffe095"),te(li,[[0,0,0]],5.1);let ci=Le("entrance",-1.04,0,.03,0,Fr),Ya=Le("entrance",0,0,0,0,ci),zi=new Wt(zt,lt);zi.scale.set(1.65/3.16,1.86/2.62,1),zi.position.set(1.025,2.065,0),zi.userData.station="entrance",ci.add(zi);function Vs(c,p,b,y,E=3,k=2){T(c,1.025,.59,0,2.03,1.12,.13,p),T(c,1.025,3.11,0,2.03,.24,.13,p);for(let B of[.11,1.94])T(c,B,2.07,0,.2,1.86,.13,p);for(let B=1;B<E;B++)T(c,.21+B*1.63/E,2.07,0,.052,1.87,.075,y);for(let B=1;B<k;B++)T(c,1.025,1.15+B*1.84/k,0,1.65,.058,.081,y);for(let B of[-1,1]){for(let N of[.18,1.87])T(c,N,1.62,B*.08,.067,2.91,.046,b);for(let N of[.19,1.14,3.02])T(c,1.025,N,B*.08,1.76,.076,.052,b);for(let N=0;N<7;N++)T(c,.34+N*.228,.66,B*.075,.185,.77,.04,m(p,b,.19));T(c,1.85,1.54,B*.14,.105,.31,.07,u.brass),T(c,1.73,1.6,B*.19,.31,.064,.087,u.brass)}}Vs(Ya,u.tealDark,u.oak,u.tealDark),T(Fr,0,.06,.63,1.76,.045,.66,u.rose);for(let c=0;c<10;c++)T(Fr,-.76+c*.169,.086,.63,.02,.006,.54,u.cream);for(let c of Object.keys(me))R[c]&&(Bt[c]={});function ln(c,p){var B;let b=me[c],y=Le(c,0,0,0,0,b);y.visible=!1,Bt[c][p]=y;let E=p==="cream",k=E?u.cream:u.navy;if(c==="bed"){for(let N=0;N<(E?3:9);N++)T(y,E?-.84+N*.84:-1.2+N*.3,1.18,-1.73,E?.8:.2,E?1.45:1.65-Math.abs(N-4)*.1,.23,k);T(y,0,.26,0,2.64,.24,3.58,E?u.paper:u.navy)}else if(c==="lounge"){T(y,0,1.17,-.49,1.23,E?1.12:1.48,.25,k);for(let N of[-.76,.76])T(y,N,.93,.05,.25,E?.62:.34,1.48,k)}else if(c==="desk")if(T(y,0,.95,-.47,2.64,.36,.12,k),E)T(y,1.04,1.17,.02,.74,.13,1.07,u.cream);else for(let N of[-1.43,1.43])T(y,N,.32,0,.16,.07,1.14,u.brass);else if(c==="shelf"){for(let N=0;N<4;N++)T(y,(N%2?1:-1)*.27,.59+N*.84,.05,.075,.72,.72,k);T(y,0,3.64,0,E?2.9:3.12,.13,E?.87:1,k)}else if(c==="wardrobe"){T(y,0,3.51,0,E?2.86:3.06,E?.1:.18,1.2,k);for(let N of G){let se=Le(c,0,0,0,0,N.group);se.visible=!1,((B=y.userData).doorPanels||(B.doorPanels=[])).push(se);for(let ge=0;ge<3;ge++)T(se,-N.side*.65,.98+ge*.87,.077,1.08,E?.71:.025,.035,k)}}else if(c==="stool"){T(y,0,.7,0,E?1.38:1.27,.12,E?1.1:1.04,k);for(let N of[-.5,.5])T(y,N,.28,0,.09,.53,.78,E?u.cream:u.brass)}else if(c==="radio"){T(y,0,1.04,0,2.5,.12,1.06,k);for(let N of[-1.06,1.06])T(y,N,.63,.55,.07,.7,.1,E?u.cream:u.brass)}else if(c==="readingLamp")for(let N=0;N<3;N++)T(y,0,1.95+N*.1,0,E?.62:.8-N*.18,.1,E?.62:.8-N*.18,k);else if(c==="garden")for(let N=0;N<3;N++)T(y,-.62+N*.55,.1+N*.13,-.13,E?.42:.08,.18+N*.26,.56,k);else if(c==="rug")for(let N=-15;N<=15;N++)T(y,N*.14,.05,0,.06,.014,2.4*Math.sqrt(1-(N/18)**2),E?u.paper:N%3?u.navy:u.brass)}function cn(c,p,b,y,E){let k=new P(...p),B=new P(...b),N=k.distanceTo(B),se=Math.ceil(N/(y*.7));for(let ge=0;ge<=se;ge++){let V=k.clone().lerp(B,ge/se);ot(c,V.x,V.y,V.z,y,E)}}function Ci(c,p,b,y,E,k,B){for(let N=0;N<=Math.floor(E/.13);N++)T(c,p-E/2+N*.13,b,y,.035,k,.038,B);for(let N=0;N<=Math.floor(k/.13);N++)T(c,p,b-k/2+N*.13,y+.021,E,.035,.025,B)}function Wn(c,p,b,y,E,k,B,N,se=0){for(let ge=-E;ge<=E;ge+=.11)for(let V=-k;V<=k;V+=.11){let oe=Math.hypot(ge/E,V/k),Ge=se?.88+.12*Math.cos(Math.atan2(V/k,ge/E)*se):1;oe<=Ge&&T(c,p+ge,b,y+V,.113,B,.113,N)}}function pi(c,p){var ge;let b=me[c],y=d[p],E=Le(c,0,0,0,0,b);E.visible=!1,E.userData.variant=p,Bt[c][p]=E;let k=p==="rattan",B=p==="walnut",N=p==="loft",se=p==="blossom";if(c==="desk"){for(let V of[-1.39,1.39])if(N){for(let oe of[-.46,.46])T(E,V,.58,oe,.1,1.16,.1,y.edge);T(E,V,.08,0,.11,.1,1.02,y.edge),cn(E,[V,.14,-.4],[V,1.13,.4],.07,y.edge)}else if(p==="nordic"){for(let oe of[-.48,.48])cn(E,[V,.08,oe],[V,1.17,0],.11,y.wood);T(E,V,.43,0,.09,.09,.69,y.edge)}else for(let oe of[-.43,.43])cn(E,[V,.07,oe],[V*.95,1.17,oe*.85],se?.14:.11,y.edge);if(T(E,B||se?0:.99,1,.03,B||se?2.55:.81,.33,.98,y.wood),k)Ci(E,.99,1,.54,.69,.25,y.light);else for(let V=0;V<(B||se?3:1);V++){let oe=B||se?-.85+V*.85:.99;T(E,oe,1,.535,B||se?.79:.68,.27,.05,y.accent),T(E,oe,1,.58,se?.09:.2,.045,.05,se?u.cream:u.brass)}N&&cn(E,[-1.28,.18,-.47],[1.28,1.12,-.47],.065,y.edge)}else if(c==="shelf"){for(let V of[-1.36,1.36])for(let oe of[-.31,.3])T(E,V,1.77,oe,N?.085:.12,3.54,.12,y.edge);if(k)Ci(E,0,1.81,-.35,2.59,3.25,y.wood);else if(N)cn(E,[-1.27,.26,-.35],[1.27,3.5,-.35],.06,y.edge),cn(E,[1.27,.26,-.35],[-1.27,3.5,-.35],.06,y.edge);else{T(E,0,1.78,-.36,2.63,3.38,.075,B?y.dark:y.light);for(let V=0;V<4;V++)T(E,(V%2?1:-1)*.52,.6+V*.84,.04,.09,.73,.68,y.wood)}if(se)for(let V=-6;V<=6;V++)T(E,V*.21,3.5+.22*Math.sqrt(1-(V/7)**2),0,.205,.18,.79,y.accent);B&&(T(E,0,3.52,0,2.85,.15,.9,y.wood),T(E,0,.06,0,2.7,.12,.8,y.dark))}else if(c==="wardrobe"){for(let V of G){let oe=Le(c,0,0,0,0,V.group),Ge=-V.side*.647;oe.visible=!1,oe.userData.variant=p,((ge=E.userData).doorPanels||(ge.doorPanels=[])).push(oe),T(oe,Ge,1.84,-.015,1.28,2.92,.08,k?y.dark:y.accent);for(let it of[-.59,.59])T(oe,Ge+it,1.84,.045,.075,2.92,.07,y.wood);for(let it of[.43,3.25])T(oe,Ge,it,.045,1.22,.08,.07,y.wood);if(k)Ci(oe,Ge,1.84,.052,1.1,2.66,y.light);else if(B)for(let it=0;it<8;it++)T(oe,Ge-.49+it*.14,1.84,.06,.06,2.6,.04,it%2?y.wood:y.dark);else if(N){for(let it of[-.53,.53])for(let ut of[.62,1.4,2.22,3.06])ot(oe,Ge+it,ut,.087,.06,u.brass);for(let it=0;it<6;it++)T(oe,Ge,2.36+it*.11,.042,.72,.035,.026,y.dark)}else if(se){for(let it=-4;it<=4;it++)T(oe,Ge+it*.11,2.01+.12*Math.sqrt(1-(it/5)**2),.05,.105,1.84+.24*Math.sqrt(1-(it/5)**2),.04,y.light);for(let it=0;it<4;it++)ot(oe,Ge+Math.cos(it*Math.PI/2)*.1,2.66+Math.sin(it*Math.PI/2)*.1,.09,.12,u.cream)}else T(oe,Ge-V.side*.23,1.84,.045,.53,2.74,.04,y.light),T(oe,Ge,.97,.075,1.12,.06,.03,y.wood)}(B||se)&&T(E,0,3.49,0,2.92,.12,1.16,y.wood)}else if(c==="bed"){if(k){T(E,0,1.22,-1.87,2.65,1.68,.08,y.dark),Ci(E,0,1.26,-1.8,2.42,1.38,y.light);for(let V of[-1.3,1.3])T(E,V,1.14,-1.83,.11,1.94,.15,y.wood);for(let V of[.53,2.03])T(E,0,V,-1.8,2.7,.1,.13,y.wood)}else if(N){for(let V of[-1.27,1.27])T(E,V,1.05,-1.86,.1,1.91,.1,y.edge);for(let V of[.8,1.98])T(E,0,V,-1.86,2.58,.08,.1,y.edge);for(let V=-5;V<=5;V++)T(E,V*.22,1.4,-1.86,.055,1.12,.055,y.edge)}else for(let V=-7;V<=7;V++){let oe=se?1.22+.6*Math.sqrt(1-(V/8)**2):B?1.25+.35*Math.abs(V/7):1.12+.5*(1-Math.abs(V/7));T(E,V*.175,.43+oe/2,-1.84,.17,oe,se?.26:.16,se?V%3?y.accent:y.light:B?y.wood:V<0?y.accent:y.light)}if(B)for(let V of[-1.35,1.35])T(E,V,1.18,-1.68,.12,1.5,.4,y.wood)}else if(c==="radio"){T(E,0,.98,0,2.36,.12,.98,y.wood),T(E,0,.37,0,2.2,.1,.88,y.wood);for(let V of[-1.06,1.06]){T(E,V,.68,0,.11,.56,.9,y.wood);for(let oe of[-.32,.32])cn(E,[V,.03,oe],[V*.94,.38,oe*.9],.095,y.edge)}for(let V of[-.54,.54])if(k)T(E,V,.67,.39,.98,.47,.045,y.dark),Ci(E,V,.67,.43,.93,.43,y.light);else{if(T(E,V,.67,.43,.97,.47,.05,B?y.wood:V<0?y.accent:y.light),T(E,V+.32,.7,.49,.09,.055,.04,u.brass),N)for(let oe of[-.4,.4])for(let Ge of[.5,.84])ot(E,V+oe,Ge,.48,.05,y.edge);if(B)for(let oe=0;oe<7;oe++)T(E,V-.41+oe*.137,.67,.47,.025,.42,.025,y.light)}}else if(c==="garden"){for(let V=0;V<3;V++){let oe=-.62+V*.55,Ge=.18+V*.26;se?Wn(E,oe,Ge,-.13,.4,.43,.08,V%2?y.light:y.accent,5):T(E,oe,Ge,-.13,.66,.08,.79,y.wood);for(let it of[-.43,.16])p==="nordic"&&cn(E,[oe-.24,.04,it],[oe,Ge,it],.065,y.edge),T(E,oe+(p==="nordic"?.24:0),Ge/2,it,N?.06:.09,Ge,.07,y.edge)}(k||N)&&(cn(E,[-.88,.1,-.48],[.78,.94,-.48],.065,y.edge),cn(E,[-.88,.08,-.48],[-.88,.6,-.48],.07,y.edge))}else if(c==="lounge"){for(let V of[-.55,.55])for(let oe of[-.49,.49])cn(E,[V,.05,oe],[V*.9,.63,oe*.83],N?.075:.1,y.edge);if(T(E,0,.56,0,1.36,.18,1.35,y.wood),T(E,0,.71,.02,1.25,.19,1.19,y.fabric),k){Ci(E,0,1.27,-.59,1.25,1.02,y.light);for(let V of[-.66,.66])T(E,V,1.26,-.6,.09,1.2,.11,y.wood);T(E,0,1.85,-.6,1.42,.08,.13,y.wood)}else if(se||B){for(let V=-4;V<=4;V++){let oe=.83+.45*Math.sqrt(1-(V/5)**2);T(E,V*.15,.65+oe/2,-.55,.145,oe,.22,se&&V%2?y.light:y.accent)}for(let V of[-.7,.7])T(E,V,1.32,-.38,.16,.88,.48,y.accent)}else{T(E,0,1.24,-.58,1.23,.98,.16,y.accent);for(let V of[-.68,.68])cn(E,[V,.12,.6],[V,1.8,-.6],N?.08:.12,y.edge)}for(let V of[-.75,.75])T(E,V,.98,.1,.13,.47,.12,y.edge),T(E,V,1.19,0,.2,.1,1.43,B?y.wood:y.light);T(E,.12,1.01,-.31,.57,.49,.18,se?u.cream:y.light,0,-.13)}else if(c==="readingLamp"){if(p==="nordic")for(let V=0;V<3;V++){let oe=V*Math.PI*2/3;cn(E,[Math.cos(oe)*.36,.06,Math.sin(oe)*.36],[0,1.78,0],.07,y.wood)}else Wn(E,0,.07,0,.3,.3,.12,y.edge),T(E,0,.91,0,.07,1.76,.07,y.edge);if(k){for(let V of[1.7,2.31])T(E,0,V,0,.64,.08,.64,y.wood);for(let V of[-.29,.29])for(let oe=-.27;oe<.3;oe+=.09)T(E,V,2,oe,.045,.59,.045,y.wood);for(let V of[-.29,.29])for(let oe=-.27;oe<.3;oe+=.09)T(E,oe,2,V,.045,.59,.045,y.wood);T(E,0,2,0,.42,.49,.42,"#ffdfa0")}else if(N){cn(E,[0,1.7,0],[.35,2.16,0],.08,y.edge),ot(E,0,1.7,0,.15,u.brass);for(let V=0;V<4;V++)T(E,.29,1.98+V*.09,0,.56-V*.1,.095,.47-V*.075,y.accent)}else for(let V=0;V<7;V++){let oe=B?.44*Math.sqrt(1-(V/8)**2):se?.16+Math.sin(V/6*Math.PI)*.19:.43-V*.039;Wn(E,0,1.78+V*.077,0,oe,oe,.079,V===0?"#ffe2a6":se?V%2?y.light:y.accent:B?"#c58d49":y.light,se?5:0)}}else if(c==="stool")if(k){for(let V of[-.39,.39])Ci(E,0,.35,V,.91,.48,y.light);for(let V of[-.47,.47])T(E,V,.34,0,.07,.55,.8,y.wood);T(E,0,.69,0,1.25,.12,1.02,y.wood)}else{if(N){T(E,0,.69,0,1.29,.12,1.02,y.wood);for(let V of[-.52,.52]){for(let oe of[-.39,.39])T(E,V,.33,oe,.07,.59,.07,y.edge);T(E,V,.08,0,.075,.075,.86,y.edge)}}else{Wn(E,0,.69,0,B?.76:.7,.56,.11,se?y.light:y.wood,se?5:0);for(let V=0;V<3;V++){let oe=V*Math.PI*2/3;cn(E,[Math.cos(oe)*.49,.04,Math.sin(oe)*.4],[Math.cos(oe)*.31,.66,Math.sin(oe)*.3],.095,y.edge)}}B&&Wn(E,0,.23,0,.61,.43,.07,y.wood)}else if(c==="rug"){for(let V=-22;V<=22;V++)for(let oe=-16;oe<=16;oe++){let Ge=V/22,it=oe/16,ut=Math.hypot(Ge,it);if(!(se?ut<=.87+.13*Math.cos(Math.atan2(it,Ge)*6):N?!0:ut<=1))continue;let Et=k?oe%3?y.light:y.wood:B?(Math.abs(V)+Math.abs(oe))%9<3?y.accent:y.light:N?(Math.floor((V+22)/6)+Math.floor((oe+16)/6))%2?y.dark:y.fabric:se?ut<.24?u.mustard:ut>.68?y.accent:y.light:oe+16<Math.abs(V)*.8?y.light:oe%9<3?y.dark:y.fabric;T(E,V*.113,.027,oe*.113,.111,.04,.111,Et)}if(k)for(let V=-11;V<=11;V++)for(let oe of[-1,1])T(E,V*.14,.023,oe*(1.76-Math.abs(V)*.038),.045,.028,.24,y.light)}}function $n(c){let p=v[c],b=Le("");b.visible=!1,qt[c]=b;let y=Le("",0,0,0,0,ct),E=Le("entrance",0,0,0,0,ci);y.visible=!1,E.visible=!1,b.userData.parts=[y,E];let k=c==="washitsu",B=c==="loft",N=c==="french",se=c==="coastal",ge=c==="cabin",V=ge?.28:B?.23:.3,oe=B?.59:ge?1.47:.6;for(let Be=0,We=V/2;We<4.8;Be++,We+=V){for(let dt=-5.98+(B&&Be%2?-oe/2:0);dt<5.99;dt+=oe){let Ht=Math.max(-5.98,dt),Ft=Math.min(5.99,dt+oe),vn=We-V/2,kn=We+V/2>1.6&&vn<4.29?[[Ht,Math.min(Ft,-5.25)],[Math.max(Ht,-1.93),Ft]]:[[Ht,Ft]];for(let[Vr,ia]of kn)if(ia-Vr>.018){let Gl=B?[p.wall,p.lower,"#c17a56","#a95947"][Math.abs(Be+Math.round(dt*10+60))%4]:ge?[p.wall,p.lower,"#bc956e"][(Be+60+Math.round(dt))%3]:We<1.48?p.lower:p.wall;T(b,(Vr+ia)/2,We,-4.47,ia-Vr-.012,V-.012,ge?.27:.22,Gl)}}for(let dt=-4.5+(B&&Be%2?-oe/2:0);dt<5.7;dt+=oe){let Ht=Math.max(-4.5,dt),Ft=Math.min(5.7,dt+oe);if(We>1.48&&(Ht+Ft)/2>1.7)continue;let vn=B?[p.wall,p.lower,"#ba704d"][(Be+Math.round(dt*10+60))%3]:We<1.48?p.lower:p.wall;T(b,-5.9,We,(Ht+Ft)/2,ge?.27:.22,V-.012,Ft-Ht-.012,vn)}}for(let Be of[.13,4.8])T(b,0,Be,-4.29,12,ge?.2:.09,ge?.3:.14,p.edge);if(T(b,-5.72,.13,.6,.14,.09,10.2,p.edge),T(b,-5.86,4.8,-1.35,ge?.35:.2,ge?.23:.1,6.1,p.edge),k||ge||B){for(let Be of[-5.77,-1.73,5.79])T(b,Be,2.43,-4.25,ge?.22:.13,4.8,ge?.28:.14,p.edge);for(let Be of[-4.36,1.62])T(b,-5.7,2.41,Be,.16,4.7,ge?.22:.14,p.edge)}if(B){for(let Be of[-5.78,-1.73,5.78])for(let We=.35;We<4.65;We+=.52)ot(b,Be,We,-4.16,.065,"#a1a69c");T(b,0,.76,-4.47,11.96,1.52,.16,"#67433e");for(let[Be,We]of[[-5.62,.72],[2.03,7.91]])T(b,Be,3.12,-4.47,We,3.2,.16,"#67433e");T(b,-3.6,4.53,-4.47,3.32,.46,.16,"#67433e"),T(b,-5.9,.76,.59,.16,1.52,10.17,"#67433e"),T(b,-5.9,3.1,-1.4,.16,3.2,6.2,"#67433e");for(let Be of[4.44,4.65])T(b,0,Be,-4.29,11.84,.055,.18,Be>4.5?p.edge:p.accent);for(let Be of[-5.77,-1.73,5.79]){T(b,Be,2.44,-4.15,.059,4.75,.047,p.accent);for(let We of[.24,1.65,3.01,4.6])T(b,Be,We,-4.137,.118,.081,.09,p.edge)}}if(N){for(let Be of[.25,1.48,4.54,4.7])T(b,0,Be,-4.28,11.85,.07,.08,"#fff4df"),T(b,-5.71,Math.min(Be,1.48),.6,.08,.07,10.06,"#fff4df");for(let Be=-5.23;Be<5.6;Be+=1.32){for(let We of[-.5,.5])T(b,Be+We,.86,-4.23,.032,.97,.026,"#fff3db");for(let We of[.37,1.34])T(b,Be,We,-4.23,1.03,.03,.026,"#fff3db")}for(let Be of[2.35,4.68]){for(let We of[-.96,.96])T(b,Be+We,3.07,-4.26,.04,2.17,.05,"#fff5e3");for(let We of[1.97,4.17])T(b,Be,We,-4.26,1.96,.04,.05,"#fff5e3")}}if(se){T(b,0,1.5,-4.26,11.85,.075,.12,p.wood),T(b,-5.7,1.5,.6,.12,.075,10.09,p.wood);for(let Be=-5.7;Be<5.9;Be+=.36)T(b,Be,.78,-4.27,.026,1.3,.03,"#bccdc2")}if(k)for(let Be=0;Be<7;Be++)for(let We=0;We<4;We++){let dt=-4.47+We*2.98,Ht=-3.75+Be*1.455;T(b,dt,-.038,Ht,2.96,.065,1.435,p.edge),T(b,dt,-.006,Ht,2.81,.012,1.285,p.floor[(Be+We)%3]);for(let Ft=0;Ft<11;Ft++)T(b,dt,.001,Ht-.55+Ft*.11,2.76,.004,.018,"#a9a578")}else if(B){for(let Be=0;Be<21;Be++){let We=-4.47+(Be+.5)*.483;for(let dt=0;dt<=5;dt++){let Ht=-5.94+dt*2.38-Be%3*.793,Ft=Math.max(-5.94,Ht),vn=Math.min(5.94,Ht+2.364);if(vn<=Ft)continue;let vi=(Ft+vn)/2;T(b,vi,-.032,We,vn-Ft,.054,.472,p.floor[(Be*7+dt*5)%3]),T(b,vi,-.004,We+.103,(vn-Ft)*.62,.003,.017,p.wood)}}for(let Be of[-5.98,5.98])T(b,Be,-.03,.6,.138,.063,10.35,p.edge);for(let Be of[-4.51,5.72])T(b,0,-.03,Be,12.02,.063,.14,p.edge)}else if(se)for(let We=0;We<17;We++)for(let dt=0;dt<20;dt++){let Ht=-5.662+dt*.596,Ft=-4.47+.596/2+We*.596,vn=We===0||We===16||dt===0||dt===19,vi=Math.min(.596,5.68-(Ft-.596/2));T(b,Ht,-.032,Ft-(.596-vi)/2,.596-.017,.05,vi-.017,vn?p.edge:p.floor[(We*2+dt)%3]),vn&&T(b,Ht,-.004,Ft,.2,.006,.2,"#eee9d5",Math.PI/4)}else for(let Be=0;Be<23;Be++)for(let We=0;We<8;We++){let dt=-5.96+We*1.49,Ht=-4.46+Be*.442;if(N){let Ft=(Be+We)%2===0;for(let vn=0;vn<3;vn++)T(b,dt+.745+(Ft?(vn-1)*.49:0),-.032,Ht+.223+(Ft?0:(vn-1)*.145),Ft?.48:1.47,.05,Ft?.432:.139,p.floor[vn])}else{T(b,dt+.745,-.032,Ht+.223,1.474,.05,.432,p.floor[(Be+We)%3]);for(let Ft of[-.12,.12])T(b,dt+.745,-.005,Ht+.223+Ft,1.2,.004,.009,p.wood)}}for(let Be of[-1.65,1.65])T(y,Be,0,.1,ge?.2:.12,2.9,.28,p.wood);for(let Be of[-1.4,1.4])T(y,0,Be,.1,3.5,ge?.18:.12,.28,p.wood);if(T(y,0,-1.48,.24,3.7,.14,.68,p.wood),k)T(y,0,0,.014,3.19,2.67,.03,"#eee9cb"),Ci(y,0,0,.11,3.15,2.62,p.wood);else if(N){for(let Be of[-.52,.52])T(y,Be,-.22,.15,.055,2.25,.08,"#fff5df");for(let Be=-14;Be<=14;Be++){let We=Be/14,dt=.62+.72*Math.sqrt(Math.max(0,1-We*We));T(y,We*1.53,dt,.17,.117,.12,.12,"#fff6e2"),dt<1.28&&T(y,We*1.53,(dt+1.36)/2,.06,.114,1.36-dt,.1,p.wall)}T(y,0,-.24,.15,3.16,.055,.08,"#fff5df")}else{for(let Be=1;Be<(B?5:3);Be++)T(y,-1.65+Be*3.3/(B?5:3),0,.14,B?.05:.07,2.7,.09,p.edge);for(let Be of B?[-.68,0,.68]:[0])T(y,0,Be,.14,3.24,.06,.09,p.edge)}if(se)for(let Be of[-1,1]){T(y,Be*1.85,0,.25,.38,2.88,.11,p.edge);for(let We=0;We<19;We++)T(y,Be*1.85,-1.29+We*.143,.33,.34,.065,.1,p.accent)}if(ge){T(y,0,1.52,.05,3.96,.21,.45,p.edge);for(let Be of[-1.74,1.74])for(let We of[-1.32,1.32])ot(y,Be,We,.27,.09,"#343f37")}k||F(y,.34,N?"#fff6e6":se?"#f3f0dd":ge?"#d8c29f":B?"#d8cbb7":p.wall,se?p.wood:p.accent,p.wood);let Ge=k?"#e2ddbe":B?p.edge:N?p.wall:p.wood;Vs(E,Ge,p.edge,k?p.wood:p.edge,k?6:B?4:3,k?6:N?3:2);let it=B?"#485464":N?"#688080":se?"#477f98":ge?"#3c594c":"#595455",ut=Le("",0,0,-4.46,0,b),bt=Le("",-5.9,0,-1.27,Math.PI/2,b);ce(ut,12.24,p.edge,it,p.wood),ce(bt,6.14,p.edge,it,p.wood),T(b,-5.85,1.59,3.72,.47,.1,4.04,p.wood),ne.updateMatrixWorld(!0);let Et=[b,y,ut,bt],rn=0;for(let Be of Et)rn+=Ne.get(Be)?.length||0;if(rn>0){let Be=new In(_e,Fe,rn),We=0,dt=new Bn;for(let Ht of Et){let Ft=Ne.get(Ht);if(!Ft)continue;let vn=Ht.matrixWorld;for(let vi=0;vi<Ft.length;vi++){let kn=Ft[vi];ue.set(kn.x,kn.y,kn.z),Ve.set(kn.w,kn.h,kn.d),Je.setFromEuler(dt.set(0,kn.ry,kn.rz)),Xe.compose(ue,Je,Ve),Xe.premultiply(vn),Be.setMatrixAt(We,Xe),Be.setColorAt(We,rt.set(kn.tint)),We++}Ne.delete(Ht)}Be.castShadow=!0,Be.receiveShadow=!0,Be.userData.station="",Be.computeBoundingSphere(),b.add(Be),ve.push(Be)}b.userData.parts=[E],Gs()}function hs(c,p){let b=me[c],y=Le(c,0,0,0,0,b);(En[c]||(En[c]={}))[p]=y;let E=(N=1.15)=>{T(y,0,.76,0,N,.12,.8,u.oak),T(y,0,.694,0,N-.038,.045,.777,u.wood),(p==="telephone"||p==="instant")&&(T(y,0,.479,0,N-.265,.42,.61,u.wood),T(y,0,.49,.32,N-.338,.329,.05,u.cream),T(y,0,.533,.367,.168,.04,.046,u.brass));for(let se of[-1,1])for(let ge of[-1,1])T(y,se*(N/2-.12),.37,ge*.28,.12,.74,.12,u.edge)},k=(N,se,ge=1.45,V=.9)=>{T(y,0,N,se,ge+.16,V+.16,.16,u.dark),T(y,0,N,se+.09,ge,V,.035,u.tealDark);for(let oe=0;oe<8;oe++)ot(y,-.52+oe*.14,N-.25+oe%3*.15,se+.115,.1,oe%2?u.mustard:u.tealLight)},B=(N,se)=>{T(y,0,N,0,.8,se?.94:.19,se?.22:.57,u.teal),se||(T(y,0,N-.143,0,.74,.108,.52,u.tealDark),T(y,0,N+.097,.07,.41,.036,.37,u.cream),T(y,0,N+.12,.07,.17,.028,.16,u.tealDark));for(let V=0;V<10;V++){let oe=V*Math.PI/5;ot(y,Math.cos(oe)*.16,se?N-.07+Math.sin(oe)*.16:N+.13,se?.14:.07+Math.sin(oe)*.16,.065,u.brass)}let ge=se?.23:-.146;T(y,0,N+(se?.3:.23),ge,.72,.11,.125,u.rose);for(let V of[-.34,.34])T(y,V,N+(se?.25:.19),se?.25:ge,.184,.23,.225,u.rose),T(y,V,N+(se?.223:.105),se?.25:ge,.2,.042,.24,u.edge);for(let V=0;V<16;V++)ot(y,.44+V%2*.06,N-.04-V*.035,.1,.06,u.dark)};if(p==="chess"){E(1.55),T(y,0,.87,0,1.5,.12,1.3,u.edge);for(let N=0;N<8;N++)for(let se=0;se<8;se++)T(y,-.56+N*.16,.94,-.56+se*.16,.155,.025,.155,(N+se)%2?u.cream:u.tealDark);for(let N=0;N<8;N++)for(let se of[-1,1]){let ge=-.56+N*.16,V=se*.56,oe=se<0?u.cream:u.rose;T(y,ge,.978,V,.122,.049,.122,oe),T(y,ge,1.044,V,.07,.12,.07,oe),ot(y,ge,1.1+N%3*.015,V,.08,oe),T(y,ge,.982,se*.4,.093,.058,.093,oe),ot(y,ge,1.046,se*.4,.072,oe)}for(let N of[-1,1])T(y,N*.689,.933,0,.032,.018,1.27,u.brass),T(y,0,.627,N*.292,1.25,.183,.072,u.wood),T(y,0,.612,N*.358,.217,.051,.093,u.brass)}else if(p==="arcade"){T(y,0,.64,0,1.14,1.28,.95,u.teal),T(y,0,1.43,-.26,1.14,1.62,.44,u.teal),k(1.62,.005,.88,.66),T(y,0,2.25,-.06,1.2,.27,.8,u.rose),T(y,0,1.22,.31,1.2,.13,.62,u.dark),T(y,-.3,1.38,.37,.055,.22,.055,u.edge),ot(y,-.3,1.5,.37,.13,u.rose);for(let N=0;N<3;N++)ot(y,.13+N*.17,1.31,.39,.1,N%2?u.mustard:u.tealLight);for(let N=0;N<6;N++)ot(y,-.4+N*.16,2.25,.35,.08,u.cream)}else if(p==="console"){k(.1,.03),T(y,0,-.63,.16,1.62,.1,.45,u.oak),T(y,0,-.51,.19,.7,.15,.28,u.cream);for(let N of[-.22,.22])ot(y,N,-.42,.3,.1,u.rose)}else if(p==="camera"||p==="instant"){let N=p==="camera"?1.65:1.08;if(p==="instant")E();else{T(y,0,.95,0,.07,1.18,.07,u.edge);for(let[se,ge]of[[-.5,.32],[.5,.32],[0,-.5]])cn(y,[0,1.25,0],[se,.07,ge],.065,u.edge)}T(y,0,N,0,.88,.57,.37,p==="instant"?u.cream:u.teal);for(let se of[-1,1])T(y,0,N+se*.222,0,.88,.078,.38,u.oak);T(y,-.06,N,.225,.412,.412,.131,u.dark),T(y,-.06,N,.305,.352,.352,.056,u.brass),T(y,-.06,N,.356,.286,.286,.079,u.navy),T(y,-.06,N,.395,.183,.183,.035,u.tealDark),T(y,-.108,N+.053,.409,.057,.057,.007,u.paper),T(y,.286,N+.103,.203,.133,.098,.048,u.cream),p==="camera"&&(T(y,0,1.319,0,.387,.106,.295,u.brass),T(y,0,1.225,0,.192,.083,.161,u.navy)),T(y,-.21,N+.33,-.02,.28,.11,.2,u.dark),ot(y,.28,N+.3,0,.12,u.rose),p==="instant"&&(T(y,0,N-.36,.23,.6,.025,.45,u.paper),T(y,0,N-.34,.23,.45,.012,.29,u.tealLight))}else if(p==="gallery"){T(y,0,.48,0,1.75,.065,.1,u.edge);for(let N=-1;N<=1;N++)T(y,N*.57,.07-N%2*.1,.04,.49,.67,.07,u.cream),T(y,N*.57,.12-N%2*.1,.085,.37,.43,.02,N===0?u.tealLight:u.rose),ot(y,N*.57,.44,.08,.09,u.brass)}else if(p==="telephone")E(),B(1.02,!1);else if(p==="wallPhone")B(0,!0),T(y,0,0,-.15,1.08,1.44,.1,u.oak);else if(p==="monitor")E(.9),T(y,0,1.08,0,.14,.35,.15,u.navy),T(y,0,1.48,0,1.13,.73,.12,u.navy),T(y,0,1.48,.071,.97,.57,.025,u.teal),T(y,-.18,1.56,.09,.47,.04,.025,u.paper),T(y,-.25,1.44,.09,.33,.04,.025,u.tealLight),T(y,0,.955,.32,.63,.04,.2,u.cream);else if(p==="pedestal")E(.8),T(y,0,.99,0,.52,.34,.44,u.teal),T(y,0,1.18,0,.58,.045,.5,u.paper),ot(y,0,1.28,0,.16,u.brass);else if(p==="globe"){T(y,0,.78,0,.86,.08,.86,u.oak),T(y,0,.72,0,.76,.05,.76,u.wood),T(y,0,.23,0,.66,.055,.66,u.wood);for(let bt of[-.3,.3])for(let Et of[-.3,.3])T(y,bt,.38,Et,.09,.76,.09,u.edge);T(y,-.09,.29,.08,.36,.065,.075,u.paper),T(y,-.09,.295,.08,.045,.072,.082,u.brass),T(y,.17,.28,-.08,.13,.045,.13,u.brass),T(y,.17,.305,-.08,.08,.016,.08,u.tealDark),T(y,0,.85,0,.44,.06,.44,u.edge),T(y,0,.905,0,.3,.05,.3,u.wood),T(y,0,.97,0,.1,.09,.1,u.brass);let N=Le(c,0,1.42,0,0,y);N.rotation.z=yt.degToRad(-23.5);for(let bt=-7;bt<=7;bt++){let Et=bt/7*(Math.PI*.52);ot(N,Math.cos(Et)*.44,Math.sin(Et)*.44,0,.055,u.brass)}T(N,0,.41,0,.05,.12,.05,u.brass),T(N,0,-.41,0,.05,.12,.05,u.brass),ot(N,0,.48,0,.078,u.brass),ot(N,0,-.475,0,.066,u.brass);let se=Le(c,0,0,0,0,N);se.userData.variant="globe";let ge=.078,V=(bt,Et)=>bt>.14&&bt<.78&&Et>.2&&Et<2.25||bt>-.48&&bt<.24&&Et>-.22&&Et<.75||bt>.18&&bt<.76&&Et>-2.35&&Et<-1.05||bt>-.58&&bt<.14&&Et>-1.38&&Et<-.58||bt>-.52&&bt<-.18&&Et>1.85&&Et<2.65,oe=[[.55,2.08],[.69,2.03],[.39,1.99],[.84,.28],[.89,.01],[.71,-.06],[.71,-1.29],[.6,-2.06],[.34,1.27],[-.41,-.81],[-.59,2.64],[.52,.54]],Ge=[];for(let bt=-4;bt<=4;bt++)for(let Et=-4;Et<=4;Et++)for(let rn=-4;rn<=4;rn++){let Be=bt*bt+Et*Et+rn*rn;if(Be>18.2||Be<10.2)continue;let We=Math.sqrt(Be)||1,dt=bt/We,Ht=Et/We,Ft=rn/We,vn=Math.asin(Ht),vi=Math.atan2(Ft,dt),kn,Vr,ia=!1;if(Math.abs(Et)>=4||Math.abs(Et)===3&&(bt+rn&1)===0)kn="#edf4f6",Vr="#6a8198";else if(V(vn,vi)){let Gl=(bt+Et+rn&3)===0;kn=Gl?"#cfa96c":(bt^rn)&1?"#6aa063":"#87b575",Vr=Gl?"#49493f":"#274142",ia=oe.some(([gg,vg])=>Math.abs(vn-gg)<.19&&Math.abs(vi-vg)<.24)}else kn=bt+Et+rn&1?"#3b7ea4":"#2f6a8d",Vr=bt+Et+rn&1?"#193550":"#142a40";ot(se,bt*ge,Et*ge,rn*ge,ge*1.03,kn),Ge.push({nx:dt,ny:Ht,nz:Ft,dayTint:kn,nightTint:Vr,isCity:ia})}Gs();let it=se.children.find(bt=>bt.isInstancedMesh)||null,ut=new An;ut.userData.station=c,se.add(ut),U.set(c,{spinner:se,earthMesh:it,voxelMeta:Ge,overlay:ut,overlayDisposables:[],beacons:[],traveler:null,arcCurve:null,spinSpeed:.38,hoverLift:0}),Fl(c),rf(c,j.get(c)||null);return}Gs()}let Nn=null,Za=0,Ja=0,Hh=new Sn;function V0(){ne.updateMatrixWorld(!0);let c=new Bn,p=[{g:st,recolor:!0,station:""},{g:gt,recolor:!0,station:"entrance",measureEntrance:!0},{g:li,recolor:!1,station:"entrance",measureEntrance:!0},{g:Fr,recolor:!1,station:"entrance",measureEntrance:!0},{g:Jt,recolor:!1,station:""},{g:et,recolor:!1,station:""},{g:nt,recolor:!1,station:""},{g:ct,recolor:!1,station:""},{g:Rt,recolor:!1,station:""}],b=[{g:jt,recolor:!1,station:""},{g:wt,recolor:!1,station:""},{g:ze,recolor:!1,station:""},{g:Ct,recolor:!1,station:""},{g:qe,recolor:!1,station:""},{g:Tt,recolor:!1,station:""}],y=[...p,...b];if(Za=p.reduce((k,B)=>k+(Ne.get(B.g)?.length||0),0),Ja=y.reduce((k,B)=>k+(Ne.get(B.g)?.length||0),0),Ja>0){let k=new Array(Ja),B=[],N=new Sn(new P(-.5,-.5,-.5),new P(.5,.5,.5)),se=new Sn;Nn=new In(_e,Fe,Ja);let ge=0;for(let V of y){let oe=Ne.get(V.g);if(!oe)continue;let Ge=V.g.matrixWorld;for(let it=0;it<oe.length;it++){let ut=oe[it];ue.set(ut.x,ut.y,ut.z),Ve.set(ut.w,ut.h,ut.d),Je.setFromEuler(c.set(0,ut.ry,ut.rz)),Xe.compose(ue,Je,Ve),Xe.premultiply(Ge),Nn.setMatrixAt(ge,Xe),Nn.setColorAt(ge,rt.set(ut.tint)),k[ge]=V.station,V.recolor&&B.push({index:ge,base:ut.tint}),V.measureEntrance&&(se.copy(N).applyMatrix4(Xe),Hh.union(se)),ge++}Ne.delete(V.g)}Nn.castShadow=!0,Nn.receiveShadow=!0,Nn.userData={station:"",instanceStations:k,recolorIndices:B},Nn.computeBoundingSphere(),ne.add(Nn),ve.push(Nn)}let E=_n.reduce((k,B)=>k+(Ne.get(B)?.length||0),0);if(E>0){let k=new In(_e,He,E),B=0;for(let N of _n){let se=Ne.get(N);if(!se)continue;let ge=N.matrixWorld;for(let V=0;V<se.length;V++){let oe=se[V];ue.set(oe.x,oe.y,oe.z),Ve.set(oe.w,oe.h,oe.d),Je.setFromEuler(c.set(0,oe.ry,oe.rz)),Xe.compose(ue,Je,Ve),Xe.premultiply(ge),k.setMatrixAt(B,Xe),k.setColorAt(B,rt.set(oe.tint)),B++}Ne.delete(N)}k.castShadow=!1,k.receiveShadow=!1,k.userData.station="",k.computeBoundingSphere(),ne.add(k),ve.push(k)}}V0();for(let[c,p,b]of[["game",.6,3.5],["image",2.9,4.65],["together",-2.2,4.5]])me[c]=Le(c,p,0,b),Bt[c]={},hs(c,Object.keys(O[c])[0]);function Gs(){for(let[c,p]of Ne){let b=c.userData.material||Fe,y=new In(_e,b,p.length);p.forEach((k,B)=>{ue.set(k.x,k.y,k.z),Ve.set(k.w,k.h,k.d),Je.setFromEuler(new Bn(0,k.ry,k.rz)),Xe.compose(ue,Je,Ve),y.setMatrixAt(B,Xe),y.setColorAt(B,rt.set(k.tint))});let E=b===He;y.castShadow=!E,y.receiveShadow=!E,y.userData.station=c.userData.station,y.userData.baseColors=p.map(k=>k.tint),y.userData.variant=c.userData.variant||"",c.add(y),ve.push(y)}Ne.clear(),S.dataset.voxelCount=String(mt)}Gs(),pe();let gl=new Rs,Qn=new Ur;Qn.castShadow=!0,Qn.shadow.mapSize.set(2048,2048),Object.assign(Qn.shadow.camera,{left:-15,right:15,top:15,bottom:-15,near:.5,far:52}),Qn.shadow.normalBias=.023,Qn.shadow.bias=-12e-5,Qn.shadow.radius=3.5;let vl=new Ur;vl.position.set(5,6,10);let _l=new Ur;_l.position.set(-8,3,3),ne.add(gl,Qn,vl,_l);let Vh=new rs("#ffad5f",1,6,1.6);Vh.position.set(-1.98,1.78,-.97),Yt.add(Vh);let Gh=new rs("#ffb663",1,5,1.6);Gh.position.set(-1.13,2.07,-.11),At.add(Gh);let Wh=new rs("#ffb459",1,6,1.6);Wh.position.set(.15,2,.12),me.readingLamp.add(Wh);let jh=new rs("#ffb05b",1,6.75,1.7);jh.position.set(1.13,2.65,-.37),Fr.add(jh);let xl=document.createElement("canvas");xl.width=xl.height=64;let Xh=xl.getContext("2d"),qh=Xh.createLinearGradient(0,0,0,64);qh.addColorStop(0,"rgba(0,0,0,.34)"),qh.addColorStop(1,"rgba(0,0,0,0)"),Xh.fillStyle=qh,Xh.fillRect(0,0,64,64);let kp=new Mi(xl),yl=document.createElement("canvas");yl.width=yl.height=64;let Yh=yl.getContext("2d"),Zh=Yh.createLinearGradient(0,0,64,0);Zh.addColorStop(0,"rgba(0,0,0,.34)"),Zh.addColorStop(1,"rgba(0,0,0,0)"),Yh.fillStyle=Zh,Yh.fillRect(0,0,64,64);let Hp=new Mi(yl),Jh=new Si(1,1),Kh=new Pn({map:kp,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1,fog:!1}),$h=new Pn({map:Hp,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1,fog:!1}),Ka=new Wt(Jh,Kh);Ka.rotation.x=-Math.PI/2,Ka.position.set(0,.012,-3.86),Ka.scale.set(11.86,1.05,1),Ka.renderOrder=1;let $a=new Wt(Jh,$h);$a.rotation.x=-Math.PI/2,$a.position.set(-5.29,.012,.62),$a.scale.set(1.05,10.02,1),$a.renderOrder=1,ne.add(Ka,$a);let us=k0(ne,be);S.dataset.environment="courtyard";let jn=new rl(new Sn,"#dfb55d");jn.material.depthTest=!0,jn.material.transparent=!0,jn.material.opacity=.32,jn.visible=!1,jn.renderOrder=8,ne.add(jn);let Qt=document.createElement("div");Qt.className="home-room-hover-title",Qt.hidden=!0,Qt.setAttribute("role","tooltip"),S.appendChild(Qt);let ur=!1,Ri="",Qh="",Ws=0,Ml=()=>{Ws&&(clearTimeout(Ws),Ws=0)},dr=()=>{Ml(),ur=!1,Ri="",Qh="",Qt.hidden=!0,Qt.classList.remove("is-interactive")},Vp=()=>{Ws||!Ri||(Ws=setTimeout(()=>{Ws=0,!ur&&Mn!==Ri&&dr()},180))},Gp=()=>{Ri&&(ur=!0,Ml())},Wp=()=>{Ri&&!ur&&(ur=!0,Ml())},jp=()=>{ur=!1,Mn!==Ri&&Vp()},Xp=c=>{c.stopPropagation()},qp=c=>{if(!c.target?.closest?.("[data-globe-tip-action]")||!Ri)return;c.preventDefault(),c.stopPropagation();let b=Ri;dr(),w.onSelect?.(b)};Qt.addEventListener("pointerenter",Gp),Qt.addEventListener("pointermove",Wp),Qt.addEventListener("pointerleave",jp),Qt.addEventListener("pointerdown",Xp),Qt.addEventListener("click",qp),jn.material.fog=!1;let Ji=new il(12,48,"#547d71","#8ba698");Ji.material.fog=!1,Ji.position.set(0,.04,.6),Ji.scale.z=.85,Ji.visible=!1,Ji.material.transparent=!0,Ji.material.opacity=.3,ne.add(Ji);let yn=!1,ei=!1,ki=0,ti="overview",Mn="",kt=!0,pr=!0,Qa=!0,Or=null,eo=0,bl=!1,Sl=0,Pi=!1,to=-1,Vt=null,eu=0,fr=!1,Br=0,ds=0,js=0,mr=!1,zr=0,vt=!1,Xn="lounge",kr=[],Xs=[],ni=null,fi="classic",Zt=null,Ki={},gr={},mi={},$i={},vr={},qs={},Ii="",_r=!1,no=[],El=!!w.reducedMotion,zn=El||!!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,tu=window.matchMedia?.("(prefers-reduced-motion: reduce)"),io=new Ia,nu=new Ia,Tl=new Oe,wl={x:0,y:0},Kt=null,xr=null,ro={},so={photo:null,work:null},iu=0,Fn=N0(ne,()=>({bounds:a,obstacles:[{id:"door-sweep",x:4.8,z:1.365,halfX:1.18,halfZ:1.285,angle:0},...Object.keys(R).filter(c=>c!=="rug"&&me[c]?.visible&&mi[c]==="floor").map(c=>{let p=cu(c);return{id:c,x:p.center.x,z:p.center.z,halfX:p.half.x,halfZ:p.half.z,angle:me[c].rotation.y}})],desk:me.desk.visible?{approach:me.desk.localToWorld(new P(-.4,0,2.28)),seat:me.desk.localToWorld(new P(-.4,.795,1.27)),angle:me.desk.rotation.y+Math.PI-.18}:null}),c=>w.onResidentChange?.(c)),ru=0,Yp=new Hn(new P(0,1,0),0);for(let c of Object.keys(R)){let p=me[c];p.updateWorldMatrix(!0,!0);let b=p.matrixWorld.clone().invert(),y=new Sn;p.traverse(E=>{E.isInstancedMesh&&(E.computeBoundingBox(),y.union(E.boundingBox.clone().applyMatrix4(b.clone().multiply(E.matrixWorld))))}),vr[c]=y,qs[c]={legacy:y.clone()},gr[c]=O[c]?Object.keys(O[c])[0]:"default",mi[c]=c==="calendar"?"left-wall":c==="art"?"back-wall":"floor",$i[c]={x:p.position.x,y:p.position.y,z:p.position.z,rotation:p.rotation.y*180/Math.PI,style:"oak",model:gr[c],surface:mi[c]},Ki[c]="oak"}function G0(c,p){if(c==="rug")return;if(p!=="floor"){Ye.delete(c);return}let b=vr[c];if(b.isEmpty()){Ye.delete(c);return}let y=b.getCenter(ue),E=b.getSize(Ve);Ye.set(c,{cx:y.x,cz:y.z,sx:E.x*1.33+.46,sz:E.z*1.33+.46})}function Ys(){let c=0;for(let[p,b]of Ye){if(c>=64)break;let y=me[p];!y?.visible||mi[p]!=="floor"||(ue.set(b.cx,.053,b.cz),Ve.set(b.sx,b.sz,1),fe.compose(ue,I,Ve),X.multiplyMatrices(y.matrixWorld,fe),St.setMatrixAt(c++,X))}St.count=c,St.visible=c>0,c>0&&(St.instanceMatrix.needsUpdate=!0)}let W0=new Set(G.map(c=>c.group)),Al=new Set,yr=null,Mr=null,ao=!1,oo=!0;function ps(){oo=!0}function Zs(){if(ao){for(let c of Al)c.visible=!0;Al.clear(),yr&&(yr.visible=!1),Mr&&(Mr.visible=!1),ao=!1}}function Zp(c,p,b){b&&(b.removeFromParent(),b.dispose());let y=0;for(let ge of c)y+=ge.count;if(!y)return null;let E=new In(_e,p,y),k=new Array(y),B=new at,N=new Ze,se=0;for(let ge of c){let V=ge.matrixWorld,oe=ge.userData.station||"";for(let Ge=0;Ge<ge.count;Ge++)ge.getMatrixAt(Ge,B),B.premultiply(V),E.setMatrixAt(se,B),ge.instanceColor?ge.getColorAt(Ge,N):N.set("#ffffff"),E.setColorAt(se,N),k[se]=oe,se++;ge.visible=!1,Al.add(ge)}return E.castShadow=!0,E.receiveShadow=!0,E.userData={station:"",instanceStations:k},E.computeBoundingSphere(),ne.add(E),E}function su(){if(vt){Zs(),oo=!1;return}if(!oo&&ao)return;Zs(),ne.updateMatrixWorld(!0);let c=[],p=[],b=y=>{if(!(!y.visible||W0.has(y))){if(y.isInstancedMesh&&y.count>0){y.material===Fe?c.push(y):y.material===Pe&&p.push(y);return}for(let E of y.children)b(E)}};for(let y of Object.keys(R))U.has(y)||!me[y]||b(me[y]);Gn&&b(Gn),yr=Zp(c,Fe,yr),Mr=Zp(p,Pe,Mr),ao=!!(yr||Mr),oo=!1}let Jp=[];function Li(c,p,b,y,E=1){let k=new Pn({color:y,transparent:E<1,opacity:E,depthWrite:E===1,fog:!1});Jp.push(k);let B=new Wt(_e,k);return B.position.set(...p),B.scale.set(...b),c.add(B),B}let Kp=Le("",-.32,.94,.02,0,me.stool),$p=Array.from({length:7},(c,p)=>Li(Kp,[0,p*.1,0],[.08,.07,.07],"#f9eee0",.35)),lo=Le("",0,1.8,0,0,me.garden);Li(lo,[0,0,0],[.07,.2,.07],"#6b533c");let j0=[-1,1].map(c=>{let p=Le("",c*.04,0,0,0,lo);return Li(p,[c*.11,.045,0],[.22,.21,.045],"#e3b15e"),Li(p,[c*.08,-.09,0],[.15,.11,.045],"#e6d5a3"),Li(p,[c*.16,.08,.025],[.06,.07,.025],"#825f4e"),p}),Hr=Le("",.86,-1.23,.41,0,ct);Li(Hr,[0,0,0],[.3,.25,.23],"#8c9e9a"),Li(Hr,[.14,.13,0],[.19,.2,.2],"#cabca0"),Li(Hr,[.24,.11,0],[.12,.065,.1],"#cb9a4c"),Li(Hr,[.19,.17,.105],[.035,.035,.02],"#344a47"),Li(Hr,[-.18,-.01,0],[.18,.08,.14],"#607d78");for(let c of[-.07,.07])Li(Hr,[c,-.15,.01],[.045,.1,.05],"#b08b52");let Qp=Le("",0,1.4,0,0,me.garden),X0=Array.from({length:8},(c,p)=>Li(Qp,[Math.sin(p*2.4)*.6,p%3*.24,Math.cos(p*2.4)*.6],[.06,.06,.06],"#e6f4ae")),Cl={steam:Kp,butterfly:lo,bird:Hr,fireflies:Qp};Object.values(Cl).forEach(c=>{c.visible=!1});let q0={steam:"杯口升起一缕热气，慢慢散在小屋里。",butterfly:"一只小蝴蝶绕着绿植，轻轻停了一会儿。",bird:"窗沿落下一只小鸟，歪着脑袋看了看。",fireflies:"叶片间亮起几粒萤火，像藏起来的小星星。"},ii=w.light||"day",br=w.weather||"unknown",Js=!0,Ks=!0,Rl=0,$s=0,Pl=0,Cn="",au="",co=40+Math.random()*35;function ou(){return!ei||vt||Pi}function Y0(){return{condition:br,light:ii,motion:Js&&!zn,events:Ks,paused:ou(),weatherPaused:!ei||vt||!Js||zn,event:Cn||null,eventElapsed:$s,nextIn:co,elapsed:Rl,precipitation:us.getState().particles>0,courtyard:us.getState(),fog:{near:ne.fog?.near,far:ne.fog?.far}}}function ho(){Object.values(Cl).forEach(c=>{c.visible=!1}),Cn="",$s=0,Pl=0,co=90+Math.random()*150,kt=!0,w.onMoment?.(null)}function ef(c=!1){if(yn||ou()||Cn||c&&!Ks)return!1;let p=!["rain","snow","storm","mist"].includes(br),b=["steam"];ii==="night"&&p&&b.push("fireflies"),ii!=="night"&&p&&b.push("bird"),ii!=="night"&&["clear","cloudy"].includes(br)&&b.push("butterfly");let y=b.filter(E=>E!==au);return Cn=(y.length?y:b)[Math.floor(Math.random()*(y.length||b.length))],au=Cn,$s=0,Pl=12,Cl[Cn].visible=!0,Il(0),kt=!0,Xt(),w.onMoment?.({id:Cn,caption:q0[Cn]}),!0}function Il(c){Cn==="steam"&&$p.forEach((p,b)=>{let y=(b/$p.length+c*.2)%1;p.position.set(Math.sin(y*7+b)*.08,y*.72,Math.cos(y*6)*.025),p.material.opacity=Math.sin(y*Math.PI)*.46}),Cn==="butterfly"&&(lo.position.set(Math.sin(c*.7)*.52,1.85+Math.sin(c*.9)*.18,Math.cos(c*.7)*.42),lo.rotation.y=-c*.7,j0.forEach((p,b)=>{p.rotation.y=(b?1:-1)*(.4+Math.sin(c*9)*.55)})),Cn==="bird"&&(Hr.rotation.y=Math.sin(c*.6)*.25),Cn==="fireflies"&&X0.forEach((p,b)=>{p.position.set(Math.sin(b*2.4+c*.3)*.65,b%3*.24+Math.sin(c*.6+b)*.1,Math.cos(b*2.4+c*.3)*.6)})}function Ll(c,p=!1){let b=ou();for(let[E,k]of Object.entries(Cl)){let B=E===Cn&&!b;k.visible!==B&&(k.visible=B,kt=!0)}if(!ei||vt)return;let y=Math.min(c,zn?.5:.1);Cn&&!b?(Pl-=y,Pl<=0&&ho()):!b&&Ks&&!Kt&&!Vt&&(co-=y,co<=0&&ef(!0)),!(!Js||zn)&&(Rl+=y,Cn&&!b&&($s+=y),p&&(us.tick(Rl)&&(kt=!0),Cn&&!b&&(Il($s),kt=!0)))}function Z0(c={}){let p=["clear","cloudy","rain","snow","storm","mist"].includes(c.condition)?c.condition:"unknown",b=Js!==(c.motion!==!1),y=Ks!==(c.events!==!1);Js=c.motion!==!1,Ks=c.events!==!1,p!==br&&(br=p,Cn&&ho(),xo(ii,!0)),y&&!Ks&&Cn&&ho(),b&&(Js||Il(0),kt=!0,Xt()),w.onAtmosphereChange?.()}function J0(){ho(),au="",Rl=0,$s=0,co=40+Math.random()*35,br="unknown",xo(ii,!0)}let fs=c=>Math.round(c*100)/100;function gi(){return{version:1,houseStyle:Zt?.target||fi,items:{...structuredClone(J),...Object.fromEntries(Object.keys(R).map(c=>[c,{x:fs(me[c].position.x),y:fs(me[c].position.y),z:fs(me[c].position.z),rotation:fs(yt.radToDeg(me[c].rotation.y)),style:Ki[c],model:gr[c],surface:mi[c],...$.has(c)?{stored:!0}:{}}]))}}}function Dl(c){return me[c].updateWorldMatrix(!0,!0),vr[c].clone().applyMatrix4(me[c].matrixWorld)}function K0(){return Ii||($.has(Xn)?"已收纳。位置与外观仍保留，功能可以从清单打开。":mi[Xn]!=="floor"?"沿墙拖动；方向键左右移动、上下调高低。挂件会避开窗户和家具。":Xn==="rug"?"地毯可铺在家具下。拖动摆放，空白处旋转视角。":"拖动摆放，重叠时保留上一个位置。方向键微调，R 旋转，Ctrl / ⌘ Z 撤销。")}function ms(){S.dataset.placementBlocked=String(_r),w.onEditorChange?.({editing:vt,houseStyle:fi,id:Xn,label:R[Xn],item:gi().items[Xn],canUndo:kr.length>0,canRedo:Xs.length>0,hint:K0(),blocked:_r})}function Qs(c){JSON.stringify(c)!==JSON.stringify(gi())&&(kr.push(c),kr.length>60&&kr.shift(),Xs=[]),ms()}function Ul(c){if(typeof c!="string")return"classic";let p=M[c]||c;return Object.hasOwn(f,p)?p:"classic"}function uo(c){let p=Ul(c);if(S.dataset.houseStyle=p,p===fi){xo(ii,!0);return}p!=="classic"&&!qt[p]&&$n(p),fi=p,Nn&&(Nn.count=p==="classic"?Ja:Za),Ya.visible=p==="classic";for(let[E,k]of Object.entries(qt))k.visible=E===p,k.userData.parts.forEach(B=>{B.visible=k.visible});let b=v[p],y=b?{[u.tealDark]:b.edge,[u.edge]:b.edge,[u.wood]:b.wood,[u.oak]:b.wood,"#c6cab9":b.floor[1]}:{};if(Nn?.userData?.recolorIndices?.length){for(let E of Nn.userData.recolorIndices)Nn.setColorAt(E.index,rt.set(y[E.base]||E.base));Nn.instanceColor&&(Nn.instanceColor.needsUpdate=!0)}if(ne.updateMatrixWorld(!0),Mn="",kt=!0,ye.shadowMap.needsUpdate=!0,fr&&ti==="overview"&&!vt&&!Pi&&!Vt&&Qi===null){let E=mo();de.position.fromArray(E.position),Me.target.fromArray(E.target),de.fov=E.fov,de.updateProjectionMatrix()}xo(ii,!0)}function lu(c,p){let b=Ul(c);if(b===fi&&!Zt){p?.();return}if(b!=="classic"&&!qt[b]&&$n(b),zn||!ei){Zt=null,Er(1),uo(b),p?.(),Xt();return}let y=Zt?Z:1;Zt={target:b,phase:"degrade",elapsed:0,degradeDuration:Math.max(.18,.44*y),growDuration:.62,startProgress:y,onCommitted:p},Xt()}function $0(c){if(!Zt)return;Zt.elapsed+=Math.min(c,.06);let p=b=>b<.5?2*b*b:1-Math.pow(-2*b+2,2)/2;if(Zt.phase==="degrade"){let b=Math.min(1,Zt.elapsed/Zt.degradeDuration),y=yt.lerp(Zt.startProgress,0,p(b));Er(y),b>=1&&(uo(Zt.target),Zt.onCommitted?.(),Zt.onCommitted=null,Zt.phase="grow",Zt.elapsed=0,Er(0))}else{let b=Math.min(1,Zt.elapsed/Zt.growDuration),y=1-Math.pow(1-b,3);Er(y),b>=1&&(Zt=null,Er(1),ye.shadowMap.needsUpdate=!0)}kt=!0}function Q0(c){if(!vt)return;let p=gi(),b=Ul(c);b===fi&&!Zt||lu(b,()=>Qs(p))}function tf(c,p){if(Ki[c]===p)return;Zs();let b=!O[c]&&h.includes(p),y=d[p];!O[c]&&(p==="cream"||p==="ink")&&!Bt[c][p]&&(ln(c,p),Gs()),b&&!Bt[c][p]&&(pi(c,p),Gs()),Ki[c]=p;let E=p==="cream"?{[u.oak]:"#e6ddc6",[u.wood]:"#c8b696",[u.edge]:"#ab987d",[u.teal]:"#d5cdb5",[u.tealDark]:"#879287",[u.tealLight]:"#e8dcc5",[u.rose]:"#cfa796"}:p==="ink"?{[u.oak]:"#78654f",[u.wood]:"#675541",[u.edge]:"#3f464b",[u.teal]:"#3f546c",[u.tealDark]:"#293b50",[u.tealLight]:"#74899b",[u.rose]:"#bc794f"}:y?{[u.oak]:y.wood,[u.wood]:y.wood,[u.edge]:y.edge,[u.teal]:y.accent,[u.tealDark]:y.dark,[u.tealLight]:y.light,[u.rose]:y.rose,"#d8b68b":y.wood,"#c9a779":y.light,"#dc9b79":y.rose}:{};p==="oak"&&H.has(c)&&(E[u.teal]=H.get(c).accent);let k=["#6e9990","#82a89a","#a9c3ac","#c89669","#d4a87a","#bd895d","#e5d8b8","#dbcaab","#6b9890","#498985","#c97149"];me[c].traverse(B=>{!B.isInstancedMesh||B.userData.variant||(B.userData.baseColors.forEach((N,se)=>{let ge=p!=="oak"&&k.includes(N)?y?.fabric||(p==="cream"?"#e1d7c4":"#546c85"):N;B.setColorAt(se,rt.set(E[N]||ge))}),B.instanceColor.needsUpdate=!0)});for(let[B,N]of Object.entries(Bt[c])){N.visible=B===p;for(let se of N.userData.doorPanels||[])se.visible=N.visible}for(let B of gn[c]||[])B.visible=!b;ps()}function eg(c){let p=`${gr[c]}:${Ki[c]}`;if(!qs[c][p]){let b=G.map(B=>B.group.rotation.y);for(let B of G)B.group.rotation.y=0;let y=me[c];y.updateWorldMatrix(!0,!0);let E=y.matrixWorld.clone().invert(),k=new Sn;y.traverse(B=>{if(B.isInstancedMesh){for(let N=B;N!==y;N=N.parent)if(!N.visible&&!Al.has(N))return;B.boundingBox||B.computeBoundingBox(),k.union(B.boundingBox.clone().applyMatrix4(E.clone().multiply(B.matrixWorld)))}}),qs[c][p]=k,G.forEach((B,N)=>{B.group.rotation.y=b[N]})}vr[c]=qs[c][p].clone()}function tg(c){return O[c]?.[gr[c]]?.surfaces||["floor"]}function Sr(c,p={}){Zs();let b=me[c],y=$i[c],E=(oe,Ge)=>typeof oe=="number"&&Number.isFinite(oe)?oe:Ge,k=O[c]&&typeof p.model=="string"&&Object.hasOwn(O[c],p.model)?p.model:y.model;if(k!==gr[c]){(H.has(c)||["game","image","together"].includes(c))&&!En[c]?.[k]&&hs(c,k);for(let[oe,Ge]of Object.entries(En[c]||{}))Ge.visible=oe===k;gr[c]=k,Ki[c]=""}tf(c,typeof p.style=="string"&&Object.hasOwn(o,p.style)?p.style:"oak"),eg(c);let B=tg(c);mi[c]=B.includes(p.surface)?p.surface:B.includes(y.surface)?y.surface:B[0];let N=mi[c],se=N!=="floor";G0(c,N),b.rotation.y=se?N==="left-wall"?Math.PI/2:0:yt.degToRad((E(p.rotation,y.rotation)%360+360)%360);let ge=vr[c].clone().applyMatrix4(new at().makeRotationY(b.rotation.y));b.position.x=fs(yt.clamp(E(p.x,y.x),a.minX-ge.min.x,a.maxX-ge.max.x)),b.position.z=fs(yt.clamp(E(p.z,y.z),a.minZ-ge.min.z,a.maxZ-ge.max.z)),N==="back-wall"&&(b.position.z=a.minZ-ge.min.z),N==="left-wall"&&(b.position.x=a.minX-ge.min.x);let V=N==="left-wall"&&b.position.z+ge.max.z>a.lowWallStart?a.lowWallTop:a.wallTop;b.position.y=se?fs(yt.clamp(E(p.y,y.y||2.8),.22-ge.min.y,V-ge.max.y)):0,b.updateWorldMatrix(!0,!0),Ys(),we(),ps(),kt=!0,ye.shadowMap.needsUpdate=!0}function cu(c){let p=me[c],b=vr[c],y=b.getCenter(new P),E=b.getSize(new P).multiplyScalar(.5),k=p.localToWorld(y),B=p.rotation.y;return{center:k,half:E,axes:[new P(Math.cos(B),0,-Math.sin(B)),new P(Math.sin(B),0,Math.cos(B))]}}function ng(c,p){let b=p.center.clone().sub(c.center);return Math.abs(b.y)>=c.half.y+p.half.y-.025?!1:[...c.axes,...p.axes].every(y=>{let E=k=>k.half.x*Math.abs(k.axes[0].dot(y))+k.half.z*Math.abs(k.axes[1].dot(y));return Math.abs(b.dot(y))<E(c)+E(p)-.025})}function po(c,p=Object.keys(R)){let b=Dl(c),y=mi[c];if(b.min.x<a.minX-.015||b.max.x>a.maxX+.015||b.min.z<a.minZ-.015||b.max.z>a.maxZ+.015||b.min.y<-.1||b.max.y>a.wallTop+.015)return"超出房间边界";if(y==="left-wall"&&b.max.z>a.lowWallStart&&b.max.y>a.lowWallTop+.015)return"此处是矮墙，挂件需要降低或移向里侧";if(y==="back-wall"&&b.max.x>-5.55&&b.min.x<-1.55&&b.max.y>1.38&&b.min.y<4.55)return"这里是窗户，请移到窗边的实墙";if(c!=="rug"&&b.max.x>3.62&&b.max.z>.08&&b.min.z<2.65&&b.min.y<3.48)return"请给房门留出开合空间";if(c==="rug")return"";let E=cu(c),k=p.find(B=>B!==c&&B!=="rug"&&me[B]?.visible&&ng(E,cu(B)));return k?`与${R[k]}重叠`:""}function Nl(c,p,b){if(Sr(c,p),!po(c,b))return!0;let y=me[c].position.clone(),E=mi[c],k=[],B=E!=="floor";for(let N=-48;N<=48;N++)for(let se=B?-19:-40;se<=(B?19:40);se++)k.push([N,se]);k.sort((N,se)=>N[0]**2+N[1]**2-se[0]**2-se[1]**2);for(let[N,se]of k){let ge=E==="left-wall"?y.x:y.x+N*.25,V=E==="back-wall"?y.z:y.z+(B?-N:se)*.25;if(Sr(c,{...p,x:ge,z:V,y:B?y.y+se*.25:0}),!po(c,b))return!0}return!1}function hu(c,p,b=!1){let y=gi().items[c];if($.has(c))return Sr(c,p),!0;Sr(c,p);let E=po(c);return _r=!1,Ii="",E&&!(b&&Nl(c,p))?(Sr(c,y),_r=!0,Ii=`${E}，已保留原位。可先移动家具再切换外观。`,!1):(E&&(Ii="已放到附近的空位，可继续拖动微调。"),me[c].visible=!0,Q.delete(c),!0)}function ea(c){let p=c?.version===1&&c.items&&typeof c.items=="object"?c.items:$i;for(let y of Object.keys(J))delete J[y];for(let[y,E]of Object.entries(p))/^ext-[0-9a-f]{24}$/.test(y)&&!R[y]&&E&&typeof E=="object"&&(J[y]=structuredClone(E));uo(c?.version===1?c.houseStyle:"classic"),Ii="",_r=!1,no=[];let b=[];for(let y of Object.keys(R)){me[y].visible=!0,Q.delete(y),$.delete(y);let E=p[y]&&typeof p[y]=="object"?p[y]:$i[y];if(Sr(y,E),E.stored===!0){$.add(y),me[y].visible=!1;continue}if(po(y,b)&&(no.push(y),!Nl(y,E,b)&&!Nl(y,$i[y],b))){if(H.has(y)){Sr(y,E),me[y].visible=!1,Q.add(y);continue}if(p!==$i){ea(null),Ii="原布局没有足够空位，已恢复默认布置；浏览器中的原记录仍保留。",ms();return}}b.push(y)}no.length&&(Ii=`已为${no.map(y=>R[y]).join("、")}避让重叠或门窗；保存后记住新位置。`),ne.updateMatrixWorld(!0),Ys(),we(),ps(),ms(),Xt()}function uu(c){if(c){for(let p of c.overlayDisposables||[])try{p.dispose?.()}catch{}c.overlayDisposables=[],c.beacons=[],c.traveler=null,c.arcCurve=null,c.overlay&&c.overlay.clear()}}function nf(c,p,b=.355){let y=yt.degToRad(yt.clamp(Number(c)||0,-90,90)),E=yt.degToRad(yt.clamp(Number(p)||0,-180,180));return new P(b*Math.cos(y)*Math.cos(E),b*Math.sin(y),b*Math.cos(y)*Math.sin(E))}function ig(){let c=new Date,p=Date.UTC(c.getUTCFullYear(),0,0),b=Math.floor((c.getTime()-p)/864e5),y=yt.degToRad(-23.44*Math.cos(2*Math.PI*(b+10)/365)),E=c.getUTCHours()+c.getUTCMinutes()/60,k=yt.degToRad((12-E)*15);return new P(Math.cos(y)*Math.cos(k),Math.sin(y),Math.cos(y)*Math.sin(k)).normalize()}function Fl(c){let p=U.get(c);if(!p?.earthMesh||!p.voxelMeta?.length)return;let b=ig(),y=ii==="night"?1:ii==="dusk"?.72:.42,E=new Ze,k=new Ze,B=new Ze("#efb468"),N=new Ze("#f6d67a"),se=p.voxelMeta;for(let ge=0;ge<se.length;ge++){let V=se[ge],oe=V.nx*b.x+V.ny*b.y+V.nz*b.z;if(oe>.14)E.set(V.dayTint);else if(oe>=-.14){let Ge=(oe+.14)/.28;E.set(V.nightTint).lerp(k.set(V.dayTint),Ge).lerp(B,(1-Math.abs(Ge*2-1))*.34)}else V.isCity?E.set(V.nightTint).lerp(N,.55+y*.42):E.set(V.nightTint);p.earthMesh.setColorAt(ge,E)}p.earthMesh.instanceColor&&(p.earthMesh.instanceColor.needsUpdate=!0),kt=!0}function rf(c,p){let b=U.get(c);if(!b?.overlay)return;uu(b);let y=b.overlay,E=ut=>(b.overlayDisposables.push(ut),ut),k=ut=>ut&&Number.isFinite(Number(ut.lat))&&Number.isFinite(Number(ut.lon)),B=E(new si(.038,.062,.038)),N=E(new si(.056,.056,.056)),se=new P(0,1,0),ge=(ut,bt,Et,rn,Be=.355)=>{let We=nf(ut,bt,1).normalize(),dt=new An;dt.userData={station:c,baseRadius:Be,dir:We};let Ht=new Wt(B,E(new Pn({color:Et,toneMapped:!1,fog:!1})));Ht.position.y=.028,Ht.userData.station=c;let Ft=new Wt(N,E(new Pn({color:rn,toneMapped:!1,fog:!1})));return Ft.position.y=.074,Ft.userData.station=c,dt.add(Ht,Ft),dt.position.copy(We).multiplyScalar(Be),dt.quaternion.setFromUnitVectors(se,We),y.add(dt),b.beacons.push(dt),dt.position.clone()},V=p?.primary;if(!k(V)){ge(35,118,"#d97a58","#f4ca64",.345),kt=!0;return}let oe=ge(Number(V.lat),Number(V.lon),"#e06d53","#f4ca64"),Ge=Array.isArray(p?.waypoints)?p.waypoints.slice(0,6).filter(k):[];if(Ge.length){let ut=E(new si(.028,.028,.028)),bt=E(new Pn({color:"#fff6df",toneMapped:!1,fog:!1}));for(let Et of Ge){let rn=new Wt(ut,bt);rn.position.copy(nf(Number(Et.lat),Number(Et.lon),.362)),rn.userData.station=c,y.add(rn)}}let it=p?.companion_peer;if(p?.arc?.same_city||it?.co_present){let ut=oe.clone().normalize(),bt=new P().crossVectors(ut,Math.abs(ut.y)<.9?se:new P(1,0,0)).normalize(),Et=new P().crossVectors(ut,bt).normalize(),rn=Array.from({length:25},(We,dt)=>{let Ht=dt/24*Math.PI*2;return oe.clone().addScaledVector(ut,.042).addScaledVector(bt,Math.cos(Ht)*.085).addScaledVector(Et,Math.sin(Ht)*.085)}),Be=new Ss(E(new Lt().setFromPoints(rn)),E(new Dr({color:"#f6d67a",transparent:!0,opacity:.9,toneMapped:!1,fog:!1})));Be.userData.station=c,y.add(Be)}else if(k(it)){let ut=ge(Number(it.lat),Number(it.lon),"#4f9d95","#a7e6dc"),bt=oe.distanceTo(ut);if(bt>.03){let Et=oe.clone().add(ut).multiplyScalar(.5);Et.lengthSq()<1e-4&&Et.set(0,1,0),Et.normalize().multiplyScalar(.355*(1.34+Math.min(.32,bt*.35)));let rn=new Ts(oe.clone().multiplyScalar(1.06),Et,ut.clone().multiplyScalar(1.06)),Be=new Ss(E(new Lt().setFromPoints(rn.getPoints(22))),E(new Dr({color:"#f4ca64",transparent:!0,opacity:.82,toneMapped:!1,fog:!1})));Be.userData.station=c;let We=new Wt(E(new si(.036,.036,.036)),E(new Pn({color:"#fff6df",toneMapped:!1,fog:!1})));We.position.copy(rn.getPoint(0)),We.userData.station=c,y.add(Be,We),b.arcCurve=rn,b.traveler=We}}kt=!0}function rg(c,p){yn||!c||!p&&!j.get(c)||(j.set(c,p?structuredClone(p):null),U.has(c)&&(rf(c,p||null),Fl(c),Xt()))}function sf(c){Zs(),J[c]=gi().items[c],Ye.delete(c),uu(U.get(c)),me[c].traverse(p=>{if(!p.isInstancedMesh)return;let b=ve.indexOf(p);b>=0&&ve.splice(b,1),mt-=p.count,p.dispose()}),me[c].removeFromParent();for(let p of[me,R,A,O,Bt,En,Ki,gr,mi,$i,vr,qs])delete p[c];H.delete(c),U.delete(c),Q.delete(c),$.delete(c),Ys(),ps()}function af(c){if(yn||!Array.isArray(c))return;if(vt){he=structuredClone(c);return}let p=c.filter(y=>/^ext-[0-9a-f]{24}$/.test(y?.id)),b=new Set(p.map(y=>y.id));for(let y of H.keys())b.has(y)||sf(y);for(let y of p){let E=y.id,k=["pedestal","camera","telephone","chess","gallery","monitor","globe"].includes(y.model)?y.model:"pedestal",B={...y,model:k,accent:/^#[0-9a-f]{6}$/i.test(y.accent)?y.accent:u.teal},N=H.get(E);if(N&&N.model!==k&&sf(E),H.set(E,B),R[E]=String(B.label||"拓展家具"),A[E]={...A[E]||{},label:R[E],...B.richTooltip?{richTooltip:B.richTooltip}:{}},me[E]){if(N.accent!==B.accent){let oe=Ki[E];Ki[E]="",tf(E,oe)}continue}let se=k==="gallery"?i:["floor"];O[E]={[k]:{label:R[E],surfaces:se}},me[E]=Le(E),Bt[E]={},qs[E]={},gr[E]=k,Ki[E]="",mi[E]=se[0];let ge=k==="globe"?{x:2.1,z:1.2}:{x:0,z:.5};$i[E]={x:ge.x,y:k==="gallery"?3.4:0,z:k==="gallery"?-4.2:ge.z,rotation:0,style:"oak",model:k,surface:se[0]},hs(E,k);let V=J[E]||$i[E];V.stored===!0?(Sr(E,V),me[E].visible=!1,$.add(E)):Nl(E,V,Object.keys(R).filter(oe=>oe!==E))||(Sr(E,V),me[E].visible=!1,Q.add(E)),delete J[E]}R[Xn]||(Xn="lounge"),A[ti]||(ti="overview"),Mn="",xr=null,Ys(),we(),ps(),ye.shadowMap.needsUpdate=!0,kt=!0,S.dataset.voxelCount=String(mt),ms(),Xt()}function fo(c){let p=ro[c];p&&(p.removeFromParent(),p.geometry.dispose(),p.material.map?.dispose(),p.material.dispose(),delete ro[c])}function of(c,p,b){fo(c),p.colorSpace=wn;let y=c==="photo",E=new Wt(new Si(y?.47:.78,y?.69:.62),new Pn({map:p,side:Ei,fog:!1}));E.userData={station:y?"art":"desk",roomObject:structuredClone(b.ref),title:b.title},y?(E.position.set(0,0,.16),me.art.add(E)):(E.rotation.x=-Math.PI/2,E.rotation.z=-.12,E.position.set(.96,1.45,.27),me.desk.add(E)),ro[c]=E,kt=!0,Xt()}function Ol(c){let p=c?.ref;return p?[p.kind,p.id,p.revision,p.scope].join("\0"):""}function sg(c){if(!(yn||!c)){if(Object.hasOwn(c,"work")&&Ol(c.work)!==Ol(so.work)&&(so.work=c.work,fo("work"),c.work)){let p=document.createElement("canvas");p.width=520,p.height=410;let b=p.getContext("2d");b.fillStyle="#fff4d8",b.fillRect(0,0,520,410),b.fillStyle="#3e514a",b.font="bold 30px sans-serif",b.fillText(String(c.work.title||"原稿").slice(0,14),32,62),b.font="24px sans-serif";let y=[...String(c.work.summary||"")];for(let E=0;E<5;E++)b.fillText(y.slice(E*17,E*17+17).join(""),32,125+E*46);of("work",new Mi(p),c.work)}if(Object.hasOwn(c,"photo")&&(Ol(c.photo)!==Ol(so.photo)||c.photo?.image!==so.photo?.image)){let p=++ru;so.photo=c.photo,fo("photo");let b=c.photo;if(b&&/^data:image\/(jpeg|png);base64,/.test(b.image||"")){let y=new Image;y.onload=()=>{if(yn||p!==ru)return;let E=document.createElement("canvas");E.width=470,E.height=690;let k=E.getContext("2d"),B=Math.min(450/y.width,670/y.height);k.fillStyle="#fff4d8",k.fillRect(0,0,470,690),k.drawImage(y,(470-y.width*B)/2,(690-y.height*B)/2,y.width*B,y.height*B),of("photo",new Mi(E),b)},y.src=b.image}}kt=!0,Xt()}}function ag(c){if(!vt)return;let p=gi(),b={...p.items[Xn],...c};c.model&&c.model!==p.items[Xn].model&&(delete b.surface,b.y=2.8),hu(Xn,b,!!(c.model||c.surface||c.style)),Qs(p),Xt()}function og(c){if(!vt||!R[Xn])return;let p=gi(),b=Xn;_r=!1,Ii="",c?($.add(b),Q.delete(b),me[b].visible=!1):($.delete(b),hu(b,p.items[b],!0)||(p.items[b].stored&&$.add(b),me[b].visible=!1,Ii="房间暂时没有合适空位，仍保留在收纳中。可先移动或收纳其他家具。")),Mn="",Ys(),we(),ps(),ye.shadowMap.needsUpdate=!0,kt=!0,Qs(p),Xt()}function du(c){!vt||!R[c]||(Xn=c,Mn="",Ii="",_r=!1,ms(),Xt())}function lg(c){if(yo(),!c&&Zt){let p=Zt;Zt=null,Er(1),uo(p.target),p.onCommitted?.()}if(vt=!!c,Ji.visible=vt,kr=[],Xs=[],vt?Zs():ps(),ti="overview",Mn="",dr(),go("overview"),ms(),!vt&&he){let p=he;he=null,af(p)}Ll(0),w.onAtmosphereChange?.(),Xt()}function cg(c=!1){if(!vt)return;let p=c?Xs:kr,b=c?kr:Xs;p.length&&(b.push(gi()),ea(p.pop()))}function mo(){let c=Math.max(1,1.23/de.aspect),p=["coastal","washitsu","cabin"].includes(fi),b=p?17.34:15.6,y=yt.radToDeg(2*Math.atan(Math.tan(yt.degToRad(b))*c));return{position:[11.6,14.7,20.43],target:[0,.72,p?1.86:.63],fov:y,framed:!0}}let Qi=null,pu=.7;function hg(){return Zt?Z<1:Z<pu}function Er(c){if(yn)return;let p=yt.clamp(Number(c)||0,0,1),b=Zt?p:Math.min(1,p/pu);if(b>=1)W.constant=1e6,le&&(ye.shadowMap.needsUpdate=!0,le=!1);else{let E=Zt?p:b;W.constant=E<.78?yt.lerp(.06,5.05,E/.78):yt.lerp(5.05,18.5,(E-.78)/(1-.78))}Z=p,gf(),kt=!0}function fu(c){if(yn)return;let p=yt.clamp(Number(c)||0,0,1);Pi&&ta(),Qi=p<1?p:null,ti="overview",Mn="",Vt=null,mu(),fr=!0;let b=Bl(mo()),y=Z<1?.66:.38;de.position.copy(b.t).lerp(b.p,y+(1-y)*p),Me.target.copy(b.t),de.fov=b.fov,de.updateProjectionMatrix(),Xt()}function lf(c){if(c==="overview")return vt?{position:[7.8,17,12.8],target:[0,0,0],fov:40}:mo();let p=me[c];if(!p||!p.visible)return mo();let b=vr[c]?.getCenter(new P)||new P(0,1.6,0),y=p.localToWorld(b),E=new P(c==="bed"?-2.55:2.7,3.4,7.2).applyAxisAngle(new P(0,1,0),p.rotation.y);return{position:vo(y.clone().add(E)).toArray(),target:y.toArray(),fov:40,focusId:c}}function cf(){return!vt&&oo&&su(),[...ao?[yr,Mr].filter(Boolean):[],...ve,zi,...Object.values(ro),...vt?[]:Fn.meshes].filter(p=>{for(let b=p;b;b=b.parent)if(!b.visible)return!1;return!0})}function hf(c){if(!c)return"";let p=c.object?.userData;return p?.instanceStations&&Number.isInteger(c.instanceId)?p.instanceStations[c.instanceId]||"":p?.station||""}function Bl(c){let p=new P(...c.position),b=new P(...c.target);if(!c.framed&&de.aspect<1.25&&p.sub(b).multiplyScalar(1+(1.25-de.aspect)*.64).add(b),c.focusId){ne.updateMatrixWorld(!0);let y=cf(),E=p.clone().sub(b),k=[[0,0],[-.5,0],[.5,0],[-.9,1],[.9,1],[0,4]],B=Dl(c.focusId).getSize(new P).multiplyScalar(.37),N=[b,b.clone().add(new P(B.x,0,0)),b.clone().add(new P(-B.x,0,0)),b.clone().add(new P(0,0,B.z)),b.clone().add(new P(0,0,-B.z)),b.clone().add(new P(0,B.y,0))],se=-1;for(let[ge,V]of k){let oe=vo(E.clone().applyAxisAngle(new P(0,1,0),ge).add(b));oe.y+=V;let Ge=0;for(let it of N){nu.set(oe,it.clone().sub(oe).normalize()),nu.far=oe.distanceTo(it)+.1;let ut=nu.intersectObjects(y,!1)[0];(!ut||hf(ut)===c.focusId)&&Ge++}if(Ge>se&&(se=Ge,p.copy(oe)),Ge===N.length)break}}return{p,t:b,fov:c.fov||38}}function mu(){fr||(Me.enableDamping=!1,Me.update(),Me.enableDamping=!0),de.up.set(0,1,0)}function uf(c,p=1.45){let b=Bl(c);if(mu(),fr=!0,Mn="",zn||de.position.distanceToSquared(b.p)<1e-5)de.position.copy(b.p),Me.target.copy(b.t),de.fov=b.fov,de.updateProjectionMatrix(),Vt=null;else{let y=de.position.clone(),E=Me.target.clone(),k=y.clone().lerp(b.p,.5),B=y.distanceTo(b.p);k.y+=Math.min(4,B*.26),k.x+=Math.min(2.8,B*.18),Vt={curve:new Es([y,k,b.p]),start:E,end:b.t,fov:de.fov,endFov:b.fov,duration:p,time:0}}Xt()}function ta(){Pi=!1,kt=!0,w.onTourChange?.(!1),w.onShotChange?.("自由观察"),w.onAtmosphereChange?.()}function go(c,p={}){Qi=null,ta(),Mn="",ti=A[c]?c:"overview",w.onFocusChange?.(ti);let b=typeof p?.duration=="number"&&Number.isFinite(p.duration)&&p.duration>=0?p.duration:1.45;uf(lf(ti),b)}function df(c){if(c==="resident"&&!vt){Fn.greet(de.position),w.onResidentSelect?.();return}if(c==="entrance"){bf();return}if(vt){du(c);return}A[c]&&(go(c),w.onSelect?.(c==="art"?"album":c))}function vo(c){c.x=Math.max(-5.25,c.x),c.z=Math.max(-3.85,c.z),c.y=Math.max(1.35,c.y);for(let p of Object.keys(R).filter(b=>b!=="rug"&&me[b].visible)){let b=Dl(p).expandByScalar(.3);c.x>b.min.x&&c.x<b.max.x&&c.z>b.min.z&&c.z<b.max.z&&(c.y=Math.max(c.y,b.max.y+.3))}return c}function gu(){to=(to+1)%_.length;let c=_[to],p=me[c.anchor],b=new P(...c.target);p&&p.localToWorld(b);let y=c.points.map(B=>{let N=new P(...B);return p&&p.localToWorld(N),vo(N)});mu(),fr=!0;let E=de.position.clone(),k=E.clone().lerp(y[0],.5);k.y=Math.max(E.y,y[0].y)+1,Vt={curve:new Es([E,k,...y],!1,"centripetal"),start:Me.target.clone(),end:b,fov:de.fov,fovs:[de.fov,de.fov,...c.fovs],endFov:c.fovs.at(-1),duration:c.seconds,time:0,bank:c.bank,cinematic:!0},w.onShotChange?.(c.label),Ll(0),w.onAtmosphereChange?.()}function ug(){return Pi?(ta(),Vt=null,!1):vt?!1:zn?(w.onShotChange?.("已开启减少动态效果 · 可手动选择家具"),!1):(Pi=!0,Mn="",ti="overview",to=-1,w.onTourChange?.(!0),w.onFocusChange?.("overview"),gu(),!0)}function dg(c,p,b,y,E,k){let N=Math.max(1,E),se=Math.max(1,k),ge=Math.min(b,Math.max(120,N-10*2)),V=Math.min(y,Math.max(28,se-10*2)),oe=c+14,Ge=p-V-12;return(oe+ge>N-10||Ge<58&&oe+ge>N-148)&&(oe=c-ge-14),Ge<10&&(Ge=p+18),oe<248&&Ge+V>se-54&&(Ge=Math.min(Ge,se-54-V-6)),{left:Math.round(yt.clamp(oe,10,Math.max(10,N-ge-10))),top:Math.round(yt.clamp(Ge,10,Math.max(10,se-V-10)))}}function vu(){if(Pi||Kt||Vt){dr();return}let c=Mn||(ur?Ri:""),p=c==="resident"?{label:Fn.getState().label+" · 查看角色"}:c==="entrance"?{label:mr?"关上房门":"打开房门"}:vt&&R[c]?{label:R[c]}:A[c];if(!p){if(Ri&&!vt){Vp();return}dr();return}Ml();let b=!vt&&!xr?.title&&p.richTooltip&&typeof p.richTooltip=="object"?p.richTooltip:null,y=!!(b&&b.connected&&b.actionLabel);y?(Ri=c,Qt.classList.add("is-interactive")):(Ri="",ur=!1,Qt.classList.remove("is-interactive")),Qt.hidden=!1,Qt.classList.toggle("is-rich-globe",!!b);let E=b?JSON.stringify([c,b.title,b.line1,b.line2,b.weatherText,b.actionLabel,b.connected]):`p:${c}:${!vt&&xr?.title?xr.title:p.label}`;if(E!==Qh)if(Qh=E,b){let k=(N,se,ge)=>{let V=document.createElement(N);return se&&(V.className=se),ge&&(V.textContent=String(ge)),V};Qt.replaceChildren();let B=k("div","globe-tip-head");if(b.connected){let N=k("span","globe-tip-dot");N.setAttribute("aria-hidden","true"),B.appendChild(N)}if(B.appendChild(k("strong","",b.title||p.label||"")),Qt.appendChild(B),b.line1&&Qt.appendChild(k("div","globe-tip-line",b.line1)),y){let N=k("div","globe-tip-foot");b.weatherText&&N.appendChild(k("span","globe-tip-weather",b.weatherText));let se=k("button","globe-tip-action",`${b.actionLabel} ↗`);se.type="button",se.setAttribute("data-globe-tip-action","1"),N.appendChild(se),Qt.appendChild(N)}else b.line2&&Qt.appendChild(k("div","globe-tip-meta",b.line2))}else Qt.textContent=!vt&&xr?.title?xr.title:p.label;if(!ur){let k=Qt.offsetWidth||(b?236:138),B=Qt.offsetHeight||(b?74:34),N=dg(wl.x,wl.y,k,B,Br,ds);Qt.style.left=`${N.left}px`,Qt.style.top=`${N.top}px`}}function gs(){yn||Ue||!Br||ki||document.hidden||!ei&&!pr||(clearTimeout(Sl),ki=requestAnimationFrame(pf))}function Xt(){kt=!0,gs()}let zl=null;async function pg(){if(!yn)return zl||(Ue=!0,ki&&(cancelAnimationFrame(ki),ki=0),zl=(async()=>{try{if(yn||(await new Promise(E=>setTimeout(E,0)),yn))return;su(),Ys(),we(),_o(),Br>0&&ds>0&&Qa&&(ye.setSize(Br,ds,!1),Qa=!1);let c=W.constant,p=ne.fog?.near,b=ne.fog?.far;W.constant=1e6,ne.updateMatrixWorld(!0),de.updateMatrixWorld(!0);let y=de.position.distanceTo(Me.target);if(ne.fog&&(ne.fog.near=Math.max(.1,y+xu),ne.fog.far=ne.fog.near+yu),Ee?.compileAsync)await Ee.compileAsync(ne);else if(typeof ye.compileAsync=="function"){let E=ye.shadowMap.needsUpdate;ye.shadowMap.needsUpdate=!1,ye.render(new Wi,de),ye.shadowMap.needsUpdate=E,await ye.compileAsync(ne,de)}if(yn)return;ye.shadowMap.needsUpdate=!0,le=!1;try{us.captureWater(ye,de,1,!1),Ee?.prebake?Ee.prebake(ne,y,vt,fi):ye.render(ne,de),K=!0}catch(E){console.warn("小屋预热失败",E)}if(yn)return;ye.shadowMap.needsUpdate=!1,W.constant=c,ne.fog&&Number.isFinite(p)&&Number.isFinite(b)&&(ne.fog.near=p,ne.fog.far=b),kt=!0}finally{Ue=!1}yn||(_u(),ei&&gs())})(),zl)}function _u(){if(bl=!fr&&Me.enabled&&Me.update(),!bl&&!kt)return;if(Or){if(ke.clientWaitSync(Or,0,0)===ke.TIMEOUT_EXPIRED){kt=!0;return}ke.deleteSync(Or),Or=null}Qa&&(ye.setSize(Br,ds,!1),Qa=!1),su(),kt=!1;let c=vt?Xn:Mn,p=me[c];jn.visible=!!p?.visible&&!Pi&&!Vt&&(vt||!Kt),jn.material.opacity=vt?.85:.32,jn.material.color.set(_r&&vt?"#ca6859":"#dfb55d"),p&&(vr[c]?jn.box.copy(Dl(c)):c==="entrance"&&!Hh.isEmpty()?jn.box.copy(Hh):jn.box.setFromObject(p),jn.box.expandByScalar(.035)),fr&&de.lookAt(Me.target);let b=de.position.distanceTo(Me.target);ne.fog&&(ne.fog.near=Math.max(.1,b+xu),ne.fog.far=ne.fog.near+yu);let y=hg();K?y&&ye.shadowMap.needsUpdate?(le=!0,ye.shadowMap.needsUpdate=!1):!y&&le&&(le=!1,ye.shadowMap.needsUpdate=!0):ye.shadowMap.needsUpdate=!0;let E=ye.shadowMap.needsUpdate;try{us.captureWater(ye,de,Qn.shadow.intensity,y),Ee?Ee.render(ne,b,vt,fi):ye.render(ne,de),E&&(K=!0)}catch(k){console.warn("小屋绘制失败",k),pr=!1,kl(!1),w.onError?.("小屋绘制失败，请重试加载");return}Or=ke.fenceSync(ke.SYNC_GPU_COMMANDS_COMPLETE,0),pr=ei&&Qi!==null,vu()}function pf(c){if(yn||document.hidden||!ei){ki=0,!yn&&!document.hidden&&pr&&(_u(),kt&&gs());return}let p=Vt||Zt||Kt||bl||Qi!==null||Math.abs(zr-Number(mr))>.001||Math.abs(js-+(ti==="wardrobe"))>.001,b=c>=eo-.5;if(!p&&!kt&&!b){ki=requestAnimationFrame(pf);return}if(b){let B=41.666666666666664;eo=(c-eo>=B?c:eo)+B}let y=Math.max(0,(c-eu)/1e3);if(eu=c,Vt){kt=!0,Vt.time+=y;let B=Math.min(1,Vt.time/Vt.duration),N=Vt.cinematic?B:yt.clamp(B*B*B*(B*(B*6-15)+10),0,1);if(de.position.copy(Vt.curve.getPointAt(N)),Vt.cinematic&&vo(de.position),Me.target.lerpVectors(Vt.start,Vt.end,Vt.cinematic?Math.min(1,B*2.6)**.7:N),Vt.fovs){let se=B*(Vt.fovs.length-1),ge=Math.min(Vt.fovs.length-2,Math.floor(se));de.fov=yt.lerp(Vt.fovs[ge],Vt.fovs[ge+1],se-ge)}else de.fov=yt.lerp(Vt.fov,Vt.endFov,N);de.up.set(Math.sin(Math.PI*B)*(Vt.bank||0),1,0).normalize(),de.updateProjectionMatrix(),B>=1&&(Vt=null,Pi&&gu())}let E=js;js=zn?ti==="wardrobe"?1:0:yt.damp(js,ti==="wardrobe"?1:0,5,y),Math.abs(E-js)>1e-4&&(kt=!0,ye.shadowMap.needsUpdate=!0);for(let B of G)B.group.rotation.y=B.side*js*1.65;let k=zr;if(zr=zn?Number(mr):yt.damp(zr,Number(mr),4.5,y),ci.rotation.y=zr===0?0:-zr*Math.PI*.55,Math.abs(k-zr)>1e-4&&(kt=!0,ye.shadowMap.needsUpdate=!0),$0(y),Ll(y,b),iu+=y,Fn.tick(y,{paused:vt,reduced:zn,viewer:de.position})&&(kt=!0,iu>=.16&&Qn.shadow.intensity>.01&&(ye.shadowMap.needsUpdate=!0,iu=0)),!vt&&U.size){if(ie+=y,ae+=y,ae>=60){ae=0;for(let B of U.keys())Fl(B)}if(!zn){let B=!1;for(let[N,se]of U){if(!me[N]?.visible||!se.spinner?.parent?.visible)continue;let ge=Mn===N;if(se.spinSpeed=yt.damp(se.spinSpeed,ge?.105:.38,6,y),se.hoverLift=yt.damp(se.hoverLift,ge?.028:0,8,y),se.spinner.rotation.y=(se.spinner.rotation.y+y*se.spinSpeed)%(Math.PI*2),se.spinner.position.y=se.hoverLift,se.traveler&&se.arcCurve){let V=ie*.22%1;se.traveler.position.copy(se.arcCurve.getPoint(V))}if(se.beacons.length){let V=Math.sin(ie*2.6)*.009;for(let oe of se.beacons)oe.position.copy(oe.userData.dir).multiplyScalar(oe.userData.baseRadius+V)}B=!0}B&&(kt=!0)}}_u(),ki=0,!(!ei||yn)&&((zn||vt)&&!p&&!bl&&!kt?Sl=setTimeout(gs,250):gs())}function _o(){if(yn||!ei&&!pr)return;let c=Math.max(1,S.clientWidth),p=Math.max(1,S.clientHeight);if(!(c===Br&&p===ds)){if(Br=c,ds=p,Qa=!0,de.aspect=Br/ds,de.updateProjectionMatrix(),Qi!==null){fu(Qi);return}if(!Pi){let b=Bl(lf(ti));de.position.copy(b.p),Me.target.copy(b.t),de.up.set(0,1,0),de.fov=b.fov,de.updateProjectionMatrix(),fr=!0,Vt=null}Xt()}}function kl(c){let p=!!c&&!document.hidden;if(!yn){if(p===ei){!ei&&pr&&gs();return}ei=p,ei?(_o(),eu=performance.now(),eo=0,Xt()):(yo(),dr(),clearTimeout(Sl),cancelAnimationFrame(ki),ki=0,pr&&gs()),Ll(0),w.onAtmosphereChange?.()}}let xu=0,yu=24,ff={clear:{hemi:1,sun:1,fog:1,tint:"#ffffff",mix:0,lamp:0},cloudy:{hemi:1.1,sun:.54,fog:.7,tint:"#c2d8f0",mix:.3,lamp:.1},rain:{hemi:.9,sun:.32,fog:.48,tint:"#92abc8",mix:.45,lamp:.4},storm:{hemi:.66,sun:.16,fog:.38,tint:"#6577a4",mix:.55,lamp:.6},snow:{hemi:1.06,sun:.61,fog:.6,tint:"#d3e6fa",mix:.47,lamp:.24},mist:{hemi:1.05,sun:.4,fog:.29,tint:"#c0d9db",mix:.55,lamp:.28}},mf=0,Hl=0;function gf(){let c=Zt?1:Z,p=yt.smoothstep(c,pu,1),b=yt.smoothstep(c,.24,.91);Qn.shadow.intensity=p,Qn.intensity=mf*(.56+.44*p);let y=Hl*(.42+.58*b),E=y*g[fi].lampBoost;Vh.intensity=8.6*E,Gh.intensity=6.4*E,Wh.intensity=8*E,jh.intensity=8.45*E,Pe.emissiveIntensity=.23+y*2.65;for(let k of q)k.material.opacity=y*.88,k.visible=Hl>.12}function xo(c,p=!1){let b=["night","dusk","dawn"].includes(c)?c:"day";if(!p&&b===ii&&ne.background)return;b!==ii&&Cn&&ho(),ii=b;let y=b==="night",E=b==="dusk",k=b==="dawn",B=g[fi],N=ff[br]||ff.clear,se=new Ze(N.tint),ge=new Ze(B.sky[b]);ge.lerp(new Ze(y?"#1e2351":E?"#ea8475":k?"#f8beb1":"#99dbeb"),.46),ge.lerp(se,N.mix*(y?.08:E?.47:.9)),ne.background=ge,ne.fog=new Fo(ge),xu=(B.fog[0]-24)*.55-4*(1-N.fog),yu=(B.fog[1]-B.fog[0])*.63*N.fog+5,ye.toneMappingExposure=B.exposure*(y?.96:.91),gl.intensity=(y?1.32:E?1.67:k?1.82:2.04)*B.hemiScale*N.hemi,gl.color.set(B.hemiSky[b]).lerp(new Ze(y?"#7086e8":"#cadbff"),y?.83:.42),gl.groundColor.set(B.hemiGround[b]),mf=(y?1.22:E?5.3:k?4.6:5.25)*B.sunScale*N.sun,Qn.position.set(...k?[14,10,-11]:E?[-12,8,-14]:y?[12,17,-9]:[-10,16,-14]),Qn.color.set(B.sunColor[b]).lerp(se,N.mix),y&&Qn.color.set("#889aff"),vl.intensity=(y?.93:E?1.19:1.54)*N.hemi,vl.color.set(B.fillTint).lerp(new Ze(y?"#c1b5f9":E?"#ff9762":"#ffe1c7"),.8),_l.intensity=(y?.46:.62)*N.hemi,_l.color.set(B.rimTint),Hl=Math.max(N.lamp,y?1:E?.76:k?.42:.08),gf(),He.color.set(Hl>.35?"#fff2bb":"#ffdb8b"),ft.opacity=Ee?.61:.47,Kh.opacity=$h.opacity=.92,lt.opacity=y?.08:.13,us.setEnvironment(fi,br,ii);for(let V of U.keys())Fl(V);S.dataset.weather=br,S.dataset.light=ii,ye.shadowMap.needsUpdate=!0,Xt()}function na(c){let p=ye.domElement.getBoundingClientRect();Tl.set((c.clientX-p.left)/p.width*2-1,-(c.clientY-p.top)/p.height*2+1),io.setFromCamera(Tl,de),ne.updateMatrixWorld(!0);let b=io.intersectObjects(cf(),!1)[0],y=b?.object?.userData;xr=!vt&&y?.roomObject?{ref:y.roomObject,title:y.title}:null;let E=hf(b);return A[E]||E==="entrance"||!vt&&E==="resident"||vt&&R[E]?E:""}function vf(c,p){na(c);let b=mi[p],y=me[p],E=b==="back-wall"?new Hn(new P(0,0,1),-y.position.z):b==="left-wall"?new Hn(new P(1,0,0),-y.position.x):Yp;return io.ray.intersectPlane(E,new P)}function fg(c){let p=ye.domElement.getBoundingClientRect();Tl.set((c.clientX-p.left)/p.width*2-1,-(c.clientY-p.top)/p.height*2+1),io.setFromCamera(Tl,de);let b=io.ray.intersectPlane(Yp,new P);return b?{x:b.x,z:b.z}:null}function mg(c){Kt!==c||c.moved||!Fn.canPickUp()||(c.residentHeld=Fn.pickUp(),c.residentHeld&&(Me.enabled=!1,ye.domElement.style.cursor="grabbing",ye.domElement.hasPointerCapture(c.id)||ye.domElement.setPointerCapture(c.id),Xt()))}function _f(c){if(c.button!==0)return;if(vt){let y=na(c),E=R[y]?vf(c,y):null;R[y]&&E&&(c.stopImmediatePropagation(),c.preventDefault(),Vt=null,du(y),Me.enabled=!1,ni={id:y,before:gi(),offset:me[y].position.clone().sub(E),pointerId:c.pointerId},ye.domElement.setPointerCapture(c.pointerId))}let p=vt?"":na(c),b=Kt={x:c.clientX,y:c.clientY,id:c.pointerId,moved:!1,residentPress:p==="resident"&&Fn.canPickUp(),residentHeld:!1,pickupTimer:null};b.residentPress&&(ye.domElement.style.cursor="grab",b.pickupTimer=setTimeout(()=>mg(b),440)),Mn="",dr(),Xt()}function xf(c){if(Kt&&Math.hypot(c.clientX-Kt.x,c.clientY-Kt.y)>7&&(Kt.moved=!0,!Kt.residentHeld&&Kt.pickupTimer&&(clearTimeout(Kt.pickupTimer),Kt.pickupTimer=null)),Kt?.residentHeld&&c.pointerId===Kt.id){let p=fg(c);p&&Fn.moveHeld(p),Xt();return}if(ni&&c.pointerId===ni.pointerId){let p=vf(c,ni.id);p&&Kt?.moved&&(p.add(ni.offset),hu(ni.id,{...gi().items[ni.id],x:Math.round(p.x*4)/4,y:Math.round(p.y*4)/4,z:Math.round(p.z*4)/4}),ms(),Xt());return}if(!Kt&&c.pointerType!=="touch"){let p=ye.domElement.getBoundingClientRect();wl.x=c.clientX-p.left,wl.y=c.clientY-p.top;let b=na(c);Mn!==b&&Xt(),Mn=b,ye.domElement.style.cursor=Mn?"pointer":"grab",vu()}}function yf(c){if(ni&&c.pointerId===ni.pointerId){let p=ni.before;ni=null,Kt=null,Me.enabled=!0,ye.domElement.hasPointerCapture(c.pointerId)&&ye.domElement.releasePointerCapture(c.pointerId),Qs(p),Xt();return}if(Kt?.residentPress&&Kt.id===c.pointerId){let p=Kt;if(p.pickupTimer&&clearTimeout(p.pickupTimer),Kt=null,p.residentHeld){Fn.putDown(de.position),setTimeout(()=>{Me.enabled=!vt,Xt()},0),Xt();return}!p.moved&&na(c)==="resident"&&df("resident");return}if(Kt&&Kt.id===c.pointerId&&!Kt.moved){let p=na(c);!vt&&xr?w.onObjectSelect?.(structuredClone(xr.ref)):p&&df(p)}Kt=null}function yo(){if(ni){let{before:c,pointerId:p}=ni;ni=null,Me.enabled=!0,ea(c),ye.domElement.hasPointerCapture(p)&&ye.domElement.releasePointerCapture(p)}Kt=null}function Vl(c){if(!(ni&&c.type==="pointerleave")){if(Kt?.residentPress){let p=Kt;p.pickupTimer&&clearTimeout(p.pickupTimer),Kt=null,p.residentHeld&&(Fn.putDown(de.position),setTimeout(()=>{Me.enabled=!vt,Xt()},0))}yo(),Mn="",Xt(),vu()}}function Mf(){ta(),Vt=null,fr=!1,de.up.set(0,1,0),Mn="",dr(),Xt()}function bf(c,p=!0){let b=typeof c=="boolean"?c:!mr;return b===mr?mr:(mr=b,S.dataset.doorOpen=String(b),kt=!0,zn&&(zr=Number(b),ci.rotation.y=b?-Math.PI*.55:0,ye.shadowMap.needsUpdate=!0,Xt()),p&&w.onDoorChange?.(b),b)}function Mu(c){if(zn=El||c.matches,zn){if(ta(),Vt=null,Zt){let p=Zt;Zt=null,Er(1),uo(p.target),p.onCommitted?.()}go(ti),Il(0)}kt=!0,Xt(),w.onAtmosphereChange?.()}function Sf(c){c.preventDefault(),Or=null,pr=!1,kl(!1),w.onError?.("显卡连接中断，请重试加载小屋")}let Di=ye.domElement;Di.addEventListener("pointerdown",_f,!0),Di.addEventListener("pointermove",xf),Di.addEventListener("pointerup",yf),Di.addEventListener("pointercancel",Vl),Di.addEventListener("pointerleave",Vl),Di.addEventListener("webglcontextlost",Sf),Me.addEventListener("start",Mf),tu?.addEventListener?.("change",Mu);let Ef=new ResizeObserver(_o);Ef.observe(S);let Tf=Bl(mo());return de.position.copy(Tf.p),Me.target.copy(Tf.t),ea(w.layout),_o(),w.onTourChange?.(!1),w.onShotChange?.("自由观察"),S.dataset.doorOpen="false",{setTheme(c){let p=Ul(c);if(vt){let b=gi();lu(p,()=>Qs(b))}else lu(p)},focus:go,resize:_o,setActive:kl,setLight:xo,toggleTour:ug,setEntranceProgress:fu,setConstructionProgress:Er,warmup:pg,setStationLabels(c){for(let[p,b]of Object.entries(c||{}))if(R[p]){if(typeof b=="string")A[p]={...A[p],label:b,richTooltip:null};else if(b&&typeof b=="object"){let y=typeof b.label=="string"&&b.label?b.label:A[p]?.label||R[p];A[p]={...A[p],label:y,richTooltip:b.richTooltip||null}}}kt=!0,Xt()},setGlobeTelemetry:rg,setReducedMotion(c){El!==!!c&&(El=!!c,Mu({matches:!!tu?.matches}))},setAtmosphere:Z0,getAmbientState:Y0,resetAtmosphere:J0,encounter:ef,nextShot(){return vt||zn?!1:(Pi=!0,ti="overview",Mn="",w.onTourChange?.(!0),gu(),!0)},getLayout:gi,setEditing:lg,selectFurniture:du,updateFurniture:ag,setFurnitureStored:og,updateHouseStyle:Q0,undoEdit:cg,toggleDoor:bf,setFurnitureCatalog:af,setRoomTraces:sg,setResident(c){Fn.setContext(c);for(let p of Fn.meshes)p.material.fog=!1;Fn.tick(0,{paused:vt,reduced:zn}),kt=!0,ye.shadowMap.needsUpdate=!0,Xt()},getResidentState(){return Fn.getState()},focusResident(){if(vt||!Fn.getState().visible)return;let c=Fn.getState(),{x:p,z:b}=c.position,y=c.appearance?.height||1,E=c.phase==="seated"?c.facing-1.05:c.facing+.6,k=c.phase==="seated"?2.25:3,B=vo(new P(p+Math.sin(E)*k,2.2*y,b+Math.cos(E)*k));ta(),uf({position:B.toArray(),target:[p,1.35*y,b],fov:42}),Fn.greet(B)},getCatalog(){return{furniture:{...R},styles:{...o},surfaces:{...n},objectModels:structuredClone(O),houseStyles:Object.fromEntries(Object.entries(f).map(([c,p])=>[c,{...p}])),styleDetails:Object.fromEntries(Object.entries(l).map(([c,p])=>[c,{note:p.note,models:Object.fromEntries(Object.keys(R).map((b,y)=>[b,p.models[y]]))}]))}},setLayout(c){yo(),Zt=null,kr=[],Xs=[],Qi===null&&Er(1),ei||(pr=!0),ea(c),Qi!==null&&fu(Qi)},restoreDefaults(){if(!vt)return;let c=gi();ea({version:1,items:$i}),Qs(c)},reset(){yo(),go("overview")},getState(){return{editing:vt,editId:Xn,houseStyle:fi,placementBlocked:_r,placementMessage:Ii,storedFurniture:[...$,...Q],roomTraces:Object.fromEntries(Object.entries(ro).map(([c,p])=>[c,structuredClone(p.userData.roomObject)])),layoutRepairs:[...no],placementIssues:Object.fromEntries(Object.keys(R).filter(c=>me[c].visible).map(c=>[c,po(c)]).filter(([,c])=>c)),doorOpen:mr,doorAngle:ci.rotation.y,tourRunning:Pi,shotIndex:to,moving:!!Vt,constructionProgress:Z,camera:{position:de.position.toArray(),target:Me.target.toArray(),fov:de.fov,up:de.up.toArray()}}},dispose(){if(!yn){kl(!1),yn=!0,Ef.disconnect(),tu?.removeEventListener?.("change",Mu),cancelAnimationFrame(ki),clearTimeout(Sl),Or&&ke.deleteSync(Or),ru++,fo("photo"),fo("work"),Fn.dispose(),us.dispose(),Me.removeEventListener("start",Mf),Me.dispose(),Di.removeEventListener("pointerdown",_f,!0),Di.removeEventListener("pointermove",xf),Di.removeEventListener("pointerup",yf),Di.removeEventListener("pointercancel",Vl),Di.removeEventListener("pointerleave",Vl),Di.removeEventListener("webglcontextlost",Sf),dr(),Qt.removeEventListener("pointerenter",Gp),Qt.removeEventListener("pointermove",Wp),Qt.removeEventListener("pointerleave",jp),Qt.removeEventListener("pointerdown",Xp),Qt.removeEventListener("click",qp),ve.forEach(c=>c.dispose()),_e.dispose(),Fe.dispose(),yr&&(yr.removeFromParent(),yr.dispose()),Mr&&(Mr.removeFromParent(),Mr.dispose()),St.dispose(),q.forEach(c=>{c.geometry.dispose(),c.material.dispose()}),re.dispose(),He.dispose(),Pe.dispose(),Qn.shadow.dispose();for(let c of U.values())uu(c);U.clear(),j.clear(),Jp.forEach(c=>c.dispose()),Ot.dispose(),ft.dispose(),Qe.dispose(),Jh.dispose(),Kh.dispose(),$h.dispose(),kp.dispose(),Hp.dispose(),zt.dispose(),lt.dispose(),jn.geometry.dispose(),jn.material.dispose(),Ji.geometry.dispose(),Ji.material.dispose(),Ee?.dispose(),ye.dispose(),ke.isContextLost()||ye.forceContextLoss(),S.replaceChildren(),r.delete(S)}}}}return{previewYsm:U0,mount(S,w={}){if(r.has(S))return r.get(S);let A=x(S,w);return r.set(S,A),A}}})();})();
/**
 * @license
 * Copyright 2010-2026 Three.js Authors
 * SPDX-License-Identifier: MIT
 */
