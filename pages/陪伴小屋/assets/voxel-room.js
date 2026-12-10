(()=>{var El="183",wr={LEFT:0,MIDDLE:1,RIGHT:2,ROTATE:0,DOLLY:1,PAN:2},Ar={ROTATE:0,PAN:1,DOLLY_PAN:2,DOLLY_ROTATE:3},kp=0,eu=1,Hp=2;var qr=1,Gp=2,Zs=3,Js=0,Fn=1,Ln=2,Ni=0,go=1,_o=2,tu=3,nu=4,Vp=5;var Ks=100,Wp=101,jp=102,Xp=103,qp=104,Yp=200,Zp=201,Jp=202,Kp=203,$p=204,Qp=205,ef=206,tf=207,nf=208,rf=209,sf=210,af=211,of=212,lf=213,cf=214,iu=0,ru=1,su=2,yc=3,au=4,ou=5,lu=6,cu=7,hf=0,uf=1,df=2,bi=0,hu=1,uu=2,du=3,vo=4,pu=5,fu=6,mu=7;var gu=300,$s=301,Yr=302,xc=303,Mc=304,yo=306,Is=1e3,Mr=1001,wl=1002,li=1003,pf=1004;var xo=1005;var on=1006,bc=1007;var Zr=1008;var $n=1009,_u=1010,vu=1011,Qs=1012,Sc=1013,tr=1014,ui=1015,Oi=1016,Tc=1017,Ec=1018,ea=1020,yu=35902,xu=35899,ff=1021,mf=1022,Si=1023,Cr=1026,Jr=1027,wc=1028,Ac=1029,ta=1030,Mu=1031;var bu=1033,Cc=33776,Rc=33777,Pc=33778,Ic=33779,Su=35840,Tu=35841,Eu=35842,wu=35843,Au=36196,Cu=37492,Ru=37496,Pu=37488,Iu=37489,Lu=37490,Du=37491,Uu=37808,Nu=37809,Ou=37810,Fu=37811,Bu=37812,zu=37813,ku=37814,Hu=37815,Gu=37816,Vu=37817,Wu=37818,ju=37819,Xu=37820,qu=37821,Yu=36492,Zu=36494,Ju=36495,Ku=36283,$u=36284,Qu=36285,ed=36286;var za=2300,Al=2301,Sl=2302,kh=2303,Hh=2400,Gh=2401,Vh=2402;var gf=0,_f=1,Kr="",Qt="srgb",Hr="srgb-linear",ka="linear",Ct="srgb";var kr=7680;var vf=512,yf=513,xf=514,Lc=515,Mf=516,bf=517,Dc=518,Sf=519,Wh=35044,Uc=35048;var td="300 es",Qi=2e3,Ls=2001;function km(r){return ArrayBuffer.isView(r)&&!(r instanceof DataView)}function Ds(r){return document.createElementNS("http://www.w3.org/1999/xhtml",r)}function Tf(){let r=Ds("canvas");return r.style.display="block",r}var ip={},Us=null;function nd(...r){let e="THREE."+r.shift();Us?Us("log",e,...r):console.log(e,...r)}function Ef(r){let e=r[0];if(typeof e=="string"&&e.startsWith("TSL:")){let t=r[1];t&&t.isStackTrace?r[0]+=" "+t.getLocation():r[1]='Stack trace not available. Enable "THREE.Node.captureStackTrace" to capture stack traces.'}return r}function nt(...r){let e="THREE."+(r=Ef(r)).shift();if(Us)Us("warn",e,...r);else{let t=r[0];t&&t.isStackTrace?console.warn(t.getError(e)):console.warn(e,...r)}}function ot(...r){let e="THREE."+(r=Ef(r)).shift();if(Us)Us("error",e,...r);else{let t=r[0];t&&t.isStackTrace?console.error(t.getError(e)):console.error(e,...r)}}function Ha(...r){let e=r.join(" ");e in ip||(ip[e]=!0,nt(...r))}function wf(r,e,t){return new Promise(function(n,i){setTimeout(function s(){switch(r.clientWaitSync(e,r.SYNC_FLUSH_COMMANDS_BIT,0)){case r.WAIT_FAILED:i();break;case r.TIMEOUT_EXPIRED:setTimeout(s,t);break;default:n()}},t)})}var Af={[iu]:1,[su]:6,[au]:7,[yc]:5,[ru]:0,[lu]:2,[cu]:4,[ou]:3},Li=class{addEventListener(e,t){this._listeners===void 0&&(this._listeners={});let n=this._listeners;n[e]===void 0&&(n[e]=[]),n[e].indexOf(t)===-1&&n[e].push(t)}hasEventListener(e,t){let n=this._listeners;return n!==void 0&&n[e]!==void 0&&n[e].indexOf(t)!==-1}removeEventListener(e,t){let n=this._listeners;if(n===void 0)return;let i=n[e];if(i!==void 0){let s=i.indexOf(t);s!==-1&&i.splice(s,1)}}dispatchEvent(e){let t=this._listeners;if(t===void 0)return;let n=t[e.type];if(n!==void 0){e.target=this;let i=n.slice(0);for(let s=0,a=i.length;s<a;s++)i[s].call(this,e);e.target=null}}},xn=["00","01","02","03","04","05","06","07","08","09","0a","0b","0c","0d","0e","0f","10","11","12","13","14","15","16","17","18","19","1a","1b","1c","1d","1e","1f","20","21","22","23","24","25","26","27","28","29","2a","2b","2c","2d","2e","2f","30","31","32","33","34","35","36","37","38","39","3a","3b","3c","3d","3e","3f","40","41","42","43","44","45","46","47","48","49","4a","4b","4c","4d","4e","4f","50","51","52","53","54","55","56","57","58","59","5a","5b","5c","5d","5e","5f","60","61","62","63","64","65","66","67","68","69","6a","6b","6c","6d","6e","6f","70","71","72","73","74","75","76","77","78","79","7a","7b","7c","7d","7e","7f","80","81","82","83","84","85","86","87","88","89","8a","8b","8c","8d","8e","8f","90","91","92","93","94","95","96","97","98","99","9a","9b","9c","9d","9e","9f","a0","a1","a2","a3","a4","a5","a6","a7","a8","a9","aa","ab","ac","ad","ae","af","b0","b1","b2","b3","b4","b5","b6","b7","b8","b9","ba","bb","bc","bd","be","bf","c0","c1","c2","c3","c4","c5","c6","c7","c8","c9","ca","cb","cc","cd","ce","cf","d0","d1","d2","d3","d4","d5","d6","d7","d8","d9","da","db","dc","dd","de","df","e0","e1","e2","e3","e4","e5","e6","e7","e8","e9","ea","eb","ec","ed","ee","ef","f0","f1","f2","f3","f4","f5","f6","f7","f8","f9","fa","fb","fc","fd","fe","ff"],rp=1234567,Rs=Math.PI/180,Ns=180/Math.PI;function $r(){let r=4294967295*Math.random()|0,e=4294967295*Math.random()|0,t=4294967295*Math.random()|0,n=4294967295*Math.random()|0;return(xn[255&r]+xn[r>>8&255]+xn[r>>16&255]+xn[r>>24&255]+"-"+xn[255&e]+xn[e>>8&255]+"-"+xn[e>>16&15|64]+xn[e>>24&255]+"-"+xn[63&t|128]+xn[t>>8&255]+"-"+xn[t>>16&255]+xn[t>>24&255]+xn[255&n]+xn[n>>8&255]+xn[n>>16&255]+xn[n>>24&255]).toLowerCase()}function mt(r,e,t){return Math.max(e,Math.min(t,r))}function jh(r,e){return(r%e+e)%e}function Oa(r,e,t){return(1-t)*r+t*e}function Cs(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return r/4294967295;case Uint16Array:return r/65535;case Uint8Array:return r/255;case Int32Array:return Math.max(r/2147483647,-1);case Int16Array:return Math.max(r/32767,-1);case Int8Array:return Math.max(r/127,-1);default:throw new Error("Invalid component type.")}}function Pn(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return Math.round(4294967295*r);case Uint16Array:return Math.round(65535*r);case Uint8Array:return Math.round(255*r);case Int32Array:return Math.round(2147483647*r);case Int16Array:return Math.round(32767*r);case Int8Array:return Math.round(127*r);default:throw new Error("Invalid component type.")}}var ct={DEG2RAD:Rs,RAD2DEG:Ns,generateUUID:$r,clamp:mt,euclideanModulo:jh,mapLinear:function(r,e,t,n,i){return n+(r-e)*(i-n)/(t-e)},inverseLerp:function(r,e,t){return r!==e?(t-r)/(e-r):0},lerp:Oa,damp:function(r,e,t,n){return Oa(r,e,1-Math.exp(-t*n))},pingpong:function(r,e=1){return e-Math.abs(jh(r,2*e)-e)},smoothstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*(3-2*r)},smootherstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*r*(r*(6*r-15)+10)},randInt:function(r,e){return r+Math.floor(Math.random()*(e-r+1))},randFloat:function(r,e){return r+Math.random()*(e-r)},randFloatSpread:function(r){return r*(.5-Math.random())},seededRandom:function(r){r!==void 0&&(rp=r);let e=rp+=1831565813;return e=Math.imul(e^e>>>15,1|e),e^=e+Math.imul(e^e>>>7,61|e),((e^e>>>14)>>>0)/4294967296},degToRad:function(r){return r*Rs},radToDeg:function(r){return r*Ns},isPowerOfTwo:function(r){return!(r&r-1)&&r!==0},ceilPowerOfTwo:function(r){return Math.pow(2,Math.ceil(Math.log(r)/Math.LN2))},floorPowerOfTwo:function(r){return Math.pow(2,Math.floor(Math.log(r)/Math.LN2))},setQuaternionFromProperEuler:function(r,e,t,n,i){let s=Math.cos,a=Math.sin,o=s(t/2),c=a(t/2),l=s((e+n)/2),d=a((e+n)/2),p=s((e-n)/2),f=a((e-n)/2),m=s((n-e)/2),v=a((n-e)/2);switch(i){case"XYX":r.set(o*d,c*p,c*f,o*l);break;case"YZY":r.set(c*f,o*d,c*p,o*l);break;case"ZXZ":r.set(c*p,c*f,o*d,o*l);break;case"XZX":r.set(o*d,c*v,c*m,o*l);break;case"YXY":r.set(c*m,o*d,c*v,o*l);break;case"ZYZ":r.set(c*v,c*m,o*d,o*l);break;default:nt("MathUtils: .setQuaternionFromProperEuler() encountered an unknown order: "+i)}},normalize:Pn,denormalize:Cs},Re=class r{constructor(e=0,t=0){r.prototype.isVector2=!0,this.x=e,this.y=t}get width(){return this.x}set width(e){this.x=e}get height(){return this.y}set height(e){this.y=e}set(e,t){return this.x=e,this.y=t,this}setScalar(e){return this.x=e,this.y=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y)}copy(e){return this.x=e.x,this.y=e.y,this}add(e){return this.x+=e.x,this.y+=e.y,this}addScalar(e){return this.x+=e,this.y+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this}subScalar(e){return this.x-=e,this.y-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this}multiply(e){return this.x*=e.x,this.y*=e.y,this}multiplyScalar(e){return this.x*=e,this.y*=e,this}divide(e){return this.x/=e.x,this.y/=e.y,this}divideScalar(e){return this.multiplyScalar(1/e)}applyMatrix3(e){let t=this.x,n=this.y,i=e.elements;return this.x=i[0]*t+i[3]*n+i[6],this.y=i[1]*t+i[4]*n+i[7],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this}clamp(e,t){return this.x=mt(this.x,e.x,t.x),this.y=mt(this.y,e.y,t.y),this}clampScalar(e,t){return this.x=mt(this.x,e,t),this.y=mt(this.y,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(mt(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this}negate(){return this.x=-this.x,this.y=-this.y,this}dot(e){return this.x*e.x+this.y*e.y}cross(e){return this.x*e.y-this.y*e.x}lengthSq(){return this.x*this.x+this.y*this.y}length(){return Math.sqrt(this.x*this.x+this.y*this.y)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)}normalize(){return this.divideScalar(this.length()||1)}angle(){return Math.atan2(-this.y,-this.x)+Math.PI}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(mt(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y;return t*t+n*n}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this}equals(e){return e.x===this.x&&e.y===this.y}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this}rotateAround(e,t){let n=Math.cos(t),i=Math.sin(t),s=this.x-e.x,a=this.y-e.y;return this.x=s*n-a*i+e.x,this.y=s*i+a*n+e.y,this}random(){return this.x=Math.random(),this.y=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y}},Wt=class{constructor(e=0,t=0,n=0,i=1){this.isQuaternion=!0,this._x=e,this._y=t,this._z=n,this._w=i}static slerpFlat(e,t,n,i,s,a,o){let c=n[i+0],l=n[i+1],d=n[i+2],p=n[i+3],f=s[a+0],m=s[a+1],v=s[a+2],g=s[a+3];if(p!==g||c!==f||l!==m||d!==v){let u=c*f+l*m+d*v+p*g;u<0&&(f=-f,m=-m,v=-v,g=-g,u=-u);let y=1-o;if(u<.9995){let x=Math.acos(u),T=Math.sin(x);y=Math.sin(y*x)/T,c=c*y+f*(o=Math.sin(o*x)/T),l=l*y+m*o,d=d*y+v*o,p=p*y+g*o}else{c=c*y+f*o,l=l*y+m*o,d=d*y+v*o,p=p*y+g*o;let x=1/Math.sqrt(c*c+l*l+d*d+p*p);c*=x,l*=x,d*=x,p*=x}}e[t]=c,e[t+1]=l,e[t+2]=d,e[t+3]=p}static multiplyQuaternionsFlat(e,t,n,i,s,a){let o=n[i],c=n[i+1],l=n[i+2],d=n[i+3],p=s[a],f=s[a+1],m=s[a+2],v=s[a+3];return e[t]=o*v+d*p+c*m-l*f,e[t+1]=c*v+d*f+l*p-o*m,e[t+2]=l*v+d*m+o*f-c*p,e[t+3]=d*v-o*p-c*f-l*m,e}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get w(){return this._w}set w(e){this._w=e,this._onChangeCallback()}set(e,t,n,i){return this._x=e,this._y=t,this._z=n,this._w=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._w)}copy(e){return this._x=e.x,this._y=e.y,this._z=e.z,this._w=e.w,this._onChangeCallback(),this}setFromEuler(e,t=!0){let n=e._x,i=e._y,s=e._z,a=e._order,o=Math.cos,c=Math.sin,l=o(n/2),d=o(i/2),p=o(s/2),f=c(n/2),m=c(i/2),v=c(s/2);switch(a){case"XYZ":this._x=f*d*p+l*m*v,this._y=l*m*p-f*d*v,this._z=l*d*v+f*m*p,this._w=l*d*p-f*m*v;break;case"YXZ":this._x=f*d*p+l*m*v,this._y=l*m*p-f*d*v,this._z=l*d*v-f*m*p,this._w=l*d*p+f*m*v;break;case"ZXY":this._x=f*d*p-l*m*v,this._y=l*m*p+f*d*v,this._z=l*d*v+f*m*p,this._w=l*d*p-f*m*v;break;case"ZYX":this._x=f*d*p-l*m*v,this._y=l*m*p+f*d*v,this._z=l*d*v-f*m*p,this._w=l*d*p+f*m*v;break;case"YZX":this._x=f*d*p+l*m*v,this._y=l*m*p+f*d*v,this._z=l*d*v-f*m*p,this._w=l*d*p-f*m*v;break;case"XZY":this._x=f*d*p-l*m*v,this._y=l*m*p-f*d*v,this._z=l*d*v+f*m*p,this._w=l*d*p+f*m*v;break;default:nt("Quaternion: .setFromEuler() encountered an unknown order: "+a)}return t===!0&&this._onChangeCallback(),this}setFromAxisAngle(e,t){let n=t/2,i=Math.sin(n);return this._x=e.x*i,this._y=e.y*i,this._z=e.z*i,this._w=Math.cos(n),this._onChangeCallback(),this}setFromRotationMatrix(e){let t=e.elements,n=t[0],i=t[4],s=t[8],a=t[1],o=t[5],c=t[9],l=t[2],d=t[6],p=t[10],f=n+o+p;if(f>0){let m=.5/Math.sqrt(f+1);this._w=.25/m,this._x=(d-c)*m,this._y=(s-l)*m,this._z=(a-i)*m}else if(n>o&&n>p){let m=2*Math.sqrt(1+n-o-p);this._w=(d-c)/m,this._x=.25*m,this._y=(i+a)/m,this._z=(s+l)/m}else if(o>p){let m=2*Math.sqrt(1+o-n-p);this._w=(s-l)/m,this._x=(i+a)/m,this._y=.25*m,this._z=(c+d)/m}else{let m=2*Math.sqrt(1+p-n-o);this._w=(a-i)/m,this._x=(s+l)/m,this._y=(c+d)/m,this._z=.25*m}return this._onChangeCallback(),this}setFromUnitVectors(e,t){let n=e.dot(t)+1;return n<1e-8?(n=0,Math.abs(e.x)>Math.abs(e.z)?(this._x=-e.y,this._y=e.x,this._z=0,this._w=n):(this._x=0,this._y=-e.z,this._z=e.y,this._w=n)):(this._x=e.y*t.z-e.z*t.y,this._y=e.z*t.x-e.x*t.z,this._z=e.x*t.y-e.y*t.x,this._w=n),this.normalize()}angleTo(e){return 2*Math.acos(Math.abs(mt(this.dot(e),-1,1)))}rotateTowards(e,t){let n=this.angleTo(e);if(n===0)return this;let i=Math.min(1,t/n);return this.slerp(e,i),this}identity(){return this.set(0,0,0,1)}invert(){return this.conjugate()}conjugate(){return this._x*=-1,this._y*=-1,this._z*=-1,this._onChangeCallback(),this}dot(e){return this._x*e._x+this._y*e._y+this._z*e._z+this._w*e._w}lengthSq(){return this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w}length(){return Math.sqrt(this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w)}normalize(){let e=this.length();return e===0?(this._x=0,this._y=0,this._z=0,this._w=1):(e=1/e,this._x=this._x*e,this._y=this._y*e,this._z=this._z*e,this._w=this._w*e),this._onChangeCallback(),this}multiply(e){return this.multiplyQuaternions(this,e)}premultiply(e){return this.multiplyQuaternions(e,this)}multiplyQuaternions(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=t._x,c=t._y,l=t._z,d=t._w;return this._x=n*d+a*o+i*l-s*c,this._y=i*d+a*c+s*o-n*l,this._z=s*d+a*l+n*c-i*o,this._w=a*d-n*o-i*c-s*l,this._onChangeCallback(),this}slerp(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=this.dot(e);o<0&&(n=-n,i=-i,s=-s,a=-a,o=-o);let c=1-t;if(o<.9995){let l=Math.acos(o),d=Math.sin(l);c=Math.sin(c*l)/d,t=Math.sin(t*l)/d,this._x=this._x*c+n*t,this._y=this._y*c+i*t,this._z=this._z*c+s*t,this._w=this._w*c+a*t,this._onChangeCallback()}else this._x=this._x*c+n*t,this._y=this._y*c+i*t,this._z=this._z*c+s*t,this._w=this._w*c+a*t,this.normalize();return this}slerpQuaternions(e,t,n){return this.copy(e).slerp(t,n)}random(){let e=2*Math.PI*Math.random(),t=2*Math.PI*Math.random(),n=Math.random(),i=Math.sqrt(1-n),s=Math.sqrt(n);return this.set(i*Math.sin(e),i*Math.cos(e),s*Math.sin(t),s*Math.cos(t))}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._w===this._w}fromArray(e,t=0){return this._x=e[t],this._y=e[t+1],this._z=e[t+2],this._w=e[t+3],this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._w,e}fromBufferAttribute(e,t){return this._x=e.getX(t),this._y=e.getY(t),this._z=e.getZ(t),this._w=e.getW(t),this._onChangeCallback(),this}toJSON(){return this.toArray()}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._w}},U=class r{constructor(e=0,t=0,n=0){r.prototype.isVector3=!0,this.x=e,this.y=t,this.z=n}set(e,t,n){return n===void 0&&(n=this.z),this.x=e,this.y=t,this.z=n,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this}multiplyVectors(e,t){return this.x=e.x*t.x,this.y=e.y*t.y,this.z=e.z*t.z,this}applyEuler(e){return this.applyQuaternion(sp.setFromEuler(e))}applyAxisAngle(e,t){return this.applyQuaternion(sp.setFromAxisAngle(e,t))}applyMatrix3(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[3]*n+s[6]*i,this.y=s[1]*t+s[4]*n+s[7]*i,this.z=s[2]*t+s[5]*n+s[8]*i,this}applyNormalMatrix(e){return this.applyMatrix3(e).normalize()}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=e.elements,a=1/(s[3]*t+s[7]*n+s[11]*i+s[15]);return this.x=(s[0]*t+s[4]*n+s[8]*i+s[12])*a,this.y=(s[1]*t+s[5]*n+s[9]*i+s[13])*a,this.z=(s[2]*t+s[6]*n+s[10]*i+s[14])*a,this}applyQuaternion(e){let t=this.x,n=this.y,i=this.z,s=e.x,a=e.y,o=e.z,c=e.w,l=2*(a*i-o*n),d=2*(o*t-s*i),p=2*(s*n-a*t);return this.x=t+c*l+a*p-o*d,this.y=n+c*d+o*l-s*p,this.z=i+c*p+s*d-a*l,this}project(e){return this.applyMatrix4(e.matrixWorldInverse).applyMatrix4(e.projectionMatrix)}unproject(e){return this.applyMatrix4(e.projectionMatrixInverse).applyMatrix4(e.matrixWorld)}transformDirection(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[4]*n+s[8]*i,this.y=s[1]*t+s[5]*n+s[9]*i,this.z=s[2]*t+s[6]*n+s[10]*i,this.normalize()}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this}divideScalar(e){return this.multiplyScalar(1/e)}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this}clamp(e,t){return this.x=mt(this.x,e.x,t.x),this.y=mt(this.y,e.y,t.y),this.z=mt(this.z,e.z,t.z),this}clampScalar(e,t){return this.x=mt(this.x,e,t),this.y=mt(this.y,e,t),this.z=mt(this.z,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(mt(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this}cross(e){return this.crossVectors(this,e)}crossVectors(e,t){let n=e.x,i=e.y,s=e.z,a=t.x,o=t.y,c=t.z;return this.x=i*c-s*o,this.y=s*a-n*c,this.z=n*o-i*a,this}projectOnVector(e){let t=e.lengthSq();if(t===0)return this.set(0,0,0);let n=e.dot(this)/t;return this.copy(e).multiplyScalar(n)}projectOnPlane(e){return dh.copy(this).projectOnVector(e),this.sub(dh)}reflect(e){return this.sub(dh.copy(e).multiplyScalar(2*this.dot(e)))}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(mt(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y,i=this.z-e.z;return t*t+n*n+i*i}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)+Math.abs(this.z-e.z)}setFromSpherical(e){return this.setFromSphericalCoords(e.radius,e.phi,e.theta)}setFromSphericalCoords(e,t,n){let i=Math.sin(t)*e;return this.x=i*Math.sin(n),this.y=Math.cos(t)*e,this.z=i*Math.cos(n),this}setFromCylindrical(e){return this.setFromCylindricalCoords(e.radius,e.theta,e.y)}setFromCylindricalCoords(e,t,n){return this.x=e*Math.sin(t),this.y=n,this.z=e*Math.cos(t),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this}setFromMatrixScale(e){let t=this.setFromMatrixColumn(e,0).length(),n=this.setFromMatrixColumn(e,1).length(),i=this.setFromMatrixColumn(e,2).length();return this.x=t,this.y=n,this.z=i,this}setFromMatrixColumn(e,t){return this.fromArray(e.elements,4*t)}setFromMatrix3Column(e,t){return this.fromArray(e.elements,3*t)}setFromEuler(e){return this.x=e._x,this.y=e._y,this.z=e._z,this}setFromColor(e){return this.x=e.r,this.y=e.g,this.z=e.b,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this}randomDirection(){let e=Math.random()*Math.PI*2,t=2*Math.random()-1,n=Math.sqrt(1-t*t);return this.x=n*Math.cos(e),this.y=t,this.z=n*Math.sin(e),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z}},dh=new U,sp=new Wt,pt=class r{constructor(e,t,n,i,s,a,o,c,l){r.prototype.isMatrix3=!0,this.elements=[1,0,0,0,1,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,c,l)}set(e,t,n,i,s,a,o,c,l){let d=this.elements;return d[0]=e,d[1]=i,d[2]=o,d[3]=t,d[4]=s,d[5]=c,d[6]=n,d[7]=a,d[8]=l,this}identity(){return this.set(1,0,0,0,1,0,0,0,1),this}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],this}extractBasis(e,t,n){return e.setFromMatrix3Column(this,0),t.setFromMatrix3Column(this,1),n.setFromMatrix3Column(this,2),this}setFromMatrix4(e){let t=e.elements;return this.set(t[0],t[4],t[8],t[1],t[5],t[9],t[2],t[6],t[10]),this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[3],c=n[6],l=n[1],d=n[4],p=n[7],f=n[2],m=n[5],v=n[8],g=i[0],u=i[3],y=i[6],x=i[1],T=i[4],w=i[7],P=i[2],I=i[5],W=i[8];return s[0]=a*g+o*x+c*P,s[3]=a*u+o*T+c*I,s[6]=a*y+o*w+c*W,s[1]=l*g+d*x+p*P,s[4]=l*u+d*T+p*I,s[7]=l*y+d*w+p*W,s[2]=f*g+m*x+v*P,s[5]=f*u+m*T+v*I,s[8]=f*y+m*w+v*W,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[3]*=e,t[6]*=e,t[1]*=e,t[4]*=e,t[7]*=e,t[2]*=e,t[5]*=e,t[8]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8];return t*a*d-t*o*l-n*s*d+n*o*c+i*s*l-i*a*c}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8],p=d*a-o*l,f=o*c-d*s,m=l*s-a*c,v=t*p+n*f+i*m;if(v===0)return this.set(0,0,0,0,0,0,0,0,0);let g=1/v;return e[0]=p*g,e[1]=(i*l-d*n)*g,e[2]=(o*n-i*a)*g,e[3]=f*g,e[4]=(d*t-i*c)*g,e[5]=(i*s-o*t)*g,e[6]=m*g,e[7]=(n*c-l*t)*g,e[8]=(a*t-n*s)*g,this}transpose(){let e,t=this.elements;return e=t[1],t[1]=t[3],t[3]=e,e=t[2],t[2]=t[6],t[6]=e,e=t[5],t[5]=t[7],t[7]=e,this}getNormalMatrix(e){return this.setFromMatrix4(e).invert().transpose()}transposeIntoArray(e){let t=this.elements;return e[0]=t[0],e[1]=t[3],e[2]=t[6],e[3]=t[1],e[4]=t[4],e[5]=t[7],e[6]=t[2],e[7]=t[5],e[8]=t[8],this}setUvTransform(e,t,n,i,s,a,o){let c=Math.cos(s),l=Math.sin(s);return this.set(n*c,n*l,-n*(c*a+l*o)+a+e,-i*l,i*c,-i*(-l*a+c*o)+o+t,0,0,1),this}scale(e,t){return this.premultiply(ph.makeScale(e,t)),this}rotate(e){return this.premultiply(ph.makeRotation(-e)),this}translate(e,t){return this.premultiply(ph.makeTranslation(e,t)),this}makeTranslation(e,t){return e.isVector2?this.set(1,0,e.x,0,1,e.y,0,0,1):this.set(1,0,e,0,1,t,0,0,1),this}makeRotation(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,n,t,0,0,0,1),this}makeScale(e,t){return this.set(e,0,0,0,t,0,0,0,1),this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<9;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<9;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e}clone(){return new this.constructor().fromArray(this.elements)}},ph=new pt,ap=new pt().set(.4123908,.3575843,.1804808,.212639,.7151687,.0721923,.0193308,.1191948,.9505322),op=new pt().set(3.2409699,-1.5373832,-.4986108,-.9692436,1.8759675,.0415551,.0556301,-.203977,1.0569715);function Hm(){let r={enabled:!0,workingColorSpace:Hr,spaces:{},convert:function(i,s,a){return this.enabled!==!1&&s!==a&&s&&a&&(this.spaces[s].transfer===Ct&&(i.r=$i(i.r),i.g=$i(i.g),i.b=$i(i.b)),this.spaces[s].primaries!==this.spaces[a].primaries&&(i.applyMatrix3(this.spaces[s].toXYZ),i.applyMatrix3(this.spaces[a].fromXYZ)),this.spaces[a].transfer===Ct&&(i.r=Ps(i.r),i.g=Ps(i.g),i.b=Ps(i.b))),i},workingToColorSpace:function(i,s){return this.convert(i,this.workingColorSpace,s)},colorSpaceToWorking:function(i,s){return this.convert(i,s,this.workingColorSpace)},getPrimaries:function(i){return this.spaces[i].primaries},getTransfer:function(i){return i===""?ka:this.spaces[i].transfer},getToneMappingMode:function(i){return this.spaces[i].outputColorSpaceConfig.toneMappingMode||"standard"},getLuminanceCoefficients:function(i,s=this.workingColorSpace){return i.fromArray(this.spaces[s].luminanceCoefficients)},define:function(i){Object.assign(this.spaces,i)},_getMatrix:function(i,s,a){return i.copy(this.spaces[s].toXYZ).multiply(this.spaces[a].fromXYZ)},_getDrawingBufferColorSpace:function(i){return this.spaces[i].outputColorSpaceConfig.drawingBufferColorSpace},_getUnpackColorSpace:function(i=this.workingColorSpace){return this.spaces[i].workingColorSpaceConfig.unpackColorSpace},fromWorkingColorSpace:function(i,s){return Ha("ColorManagement: .fromWorkingColorSpace() has been renamed to .workingToColorSpace()."),r.workingToColorSpace(i,s)},toWorkingColorSpace:function(i,s){return Ha("ColorManagement: .toWorkingColorSpace() has been renamed to .colorSpaceToWorking()."),r.colorSpaceToWorking(i,s)}},e=[.64,.33,.3,.6,.15,.06],t=[.2126,.7152,.0722],n=[.3127,.329];return r.define({[Hr]:{primaries:e,whitePoint:n,transfer:ka,toXYZ:ap,fromXYZ:op,luminanceCoefficients:t,workingColorSpaceConfig:{unpackColorSpace:Qt},outputColorSpaceConfig:{drawingBufferColorSpace:Qt}},[Qt]:{primaries:e,whitePoint:n,transfer:Ct,toXYZ:ap,fromXYZ:op,luminanceCoefficients:t,outputColorSpaceConfig:{drawingBufferColorSpace:Qt}}}),r}var St=Hm();function $i(r){return r<.04045?.0773993808*r:Math.pow(.9478672986*r+.0521327014,2.4)}function Ps(r){return r<.0031308?12.92*r:1.055*Math.pow(r,.41666)-.055}var ms,Cl=class{static getDataURL(e,t="image/png"){if(/^data:/i.test(e.src)||typeof HTMLCanvasElement>"u")return e.src;let n;if(e instanceof HTMLCanvasElement)n=e;else{ms===void 0&&(ms=Ds("canvas")),ms.width=e.width,ms.height=e.height;let i=ms.getContext("2d");e instanceof ImageData?i.putImageData(e,0,0):i.drawImage(e,0,0,e.width,e.height),n=ms}return n.toDataURL(t)}static sRGBToLinear(e){if(typeof HTMLImageElement<"u"&&e instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&e instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&e instanceof ImageBitmap){let t=Ds("canvas");t.width=e.width,t.height=e.height;let n=t.getContext("2d");n.drawImage(e,0,0,e.width,e.height);let i=n.getImageData(0,0,e.width,e.height),s=i.data;for(let a=0;a<s.length;a++)s[a]=255*$i(s[a]/255);return n.putImageData(i,0,0),t}if(e.data){let t=e.data.slice(0);for(let n=0;n<t.length;n++)t instanceof Uint8Array||t instanceof Uint8ClampedArray?t[n]=Math.floor(255*$i(t[n]/255)):t[n]=$i(t[n]);return{data:t,width:e.width,height:e.height}}return nt("ImageUtils.sRGBToLinear(): Unsupported image type. No color space conversion applied."),e}},Gm=0,Os=class{constructor(e=null){this.isSource=!0,Object.defineProperty(this,"id",{value:Gm++}),this.uuid=$r(),this.data=e,this.dataReady=!0,this.version=0}getSize(e){let t=this.data;return typeof HTMLVideoElement<"u"&&t instanceof HTMLVideoElement?e.set(t.videoWidth,t.videoHeight,0):typeof VideoFrame<"u"&&t instanceof VideoFrame?e.set(t.displayHeight,t.displayWidth,0):t!==null?e.set(t.width,t.height,t.depth||0):e.set(0,0,0),e}set needsUpdate(e){e===!0&&this.version++}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.images[this.uuid]!==void 0)return e.images[this.uuid];let n={uuid:this.uuid,url:""},i=this.data;if(i!==null){let s;if(Array.isArray(i)){s=[];for(let a=0,o=i.length;a<o;a++)i[a].isDataTexture?s.push(fh(i[a].image)):s.push(fh(i[a]))}else s=fh(i);n.url=s}return t||(e.images[this.uuid]=n),n}};function fh(r){return typeof HTMLImageElement<"u"&&r instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&r instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&r instanceof ImageBitmap?Cl.getDataURL(r):r.data?{data:Array.from(r.data),width:r.width,height:r.height,type:r.data.constructor.name}:(nt("Texture: Unable to serialize Texture."),{})}var Vm=0,mh=new U,bn=class r extends Li{constructor(e=r.DEFAULT_IMAGE,t=r.DEFAULT_MAPPING,n=1001,i=1001,s=1006,a=1008,o=1023,c=1009,l=r.DEFAULT_ANISOTROPY,d=""){super(),this.isTexture=!0,Object.defineProperty(this,"id",{value:Vm++}),this.uuid=$r(),this.name="",this.source=new Os(e),this.mipmaps=[],this.mapping=t,this.channel=0,this.wrapS=n,this.wrapT=i,this.magFilter=s,this.minFilter=a,this.anisotropy=l,this.format=o,this.internalFormat=null,this.type=c,this.offset=new Re(0,0),this.repeat=new Re(1,1),this.center=new Re(0,0),this.rotation=0,this.matrixAutoUpdate=!0,this.matrix=new pt,this.generateMipmaps=!0,this.premultiplyAlpha=!1,this.flipY=!0,this.unpackAlignment=4,this.colorSpace=d,this.userData={},this.updateRanges=[],this.version=0,this.onUpdate=null,this.renderTarget=null,this.isRenderTargetTexture=!1,this.isArrayTexture=!!(e&&e.depth&&e.depth>1),this.pmremVersion=0}get width(){return this.source.getSize(mh).x}get height(){return this.source.getSize(mh).y}get depth(){return this.source.getSize(mh).z}get image(){return this.source.data}set image(e=null){this.source.data=e}updateMatrix(){this.matrix.setUvTransform(this.offset.x,this.offset.y,this.repeat.x,this.repeat.y,this.rotation,this.center.x,this.center.y)}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}clone(){return new this.constructor().copy(this)}copy(e){return this.name=e.name,this.source=e.source,this.mipmaps=e.mipmaps.slice(0),this.mapping=e.mapping,this.channel=e.channel,this.wrapS=e.wrapS,this.wrapT=e.wrapT,this.magFilter=e.magFilter,this.minFilter=e.minFilter,this.anisotropy=e.anisotropy,this.format=e.format,this.internalFormat=e.internalFormat,this.type=e.type,this.offset.copy(e.offset),this.repeat.copy(e.repeat),this.center.copy(e.center),this.rotation=e.rotation,this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrix.copy(e.matrix),this.generateMipmaps=e.generateMipmaps,this.premultiplyAlpha=e.premultiplyAlpha,this.flipY=e.flipY,this.unpackAlignment=e.unpackAlignment,this.colorSpace=e.colorSpace,this.renderTarget=e.renderTarget,this.isRenderTargetTexture=e.isRenderTargetTexture,this.isArrayTexture=e.isArrayTexture,this.userData=JSON.parse(JSON.stringify(e.userData)),this.needsUpdate=!0,this}setValues(e){for(let t in e){let n=e[t];if(n===void 0){nt(`Texture.setValues(): parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&n&&i.isVector2&&n.isVector2||i&&n&&i.isVector3&&n.isVector3||i&&n&&i.isMatrix3&&n.isMatrix3?i.copy(n):this[t]=n:nt(`Texture.setValues(): property '${t}' does not exist.`)}}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.textures[this.uuid]!==void 0)return e.textures[this.uuid];let n={metadata:{version:4.7,type:"Texture",generator:"Texture.toJSON"},uuid:this.uuid,name:this.name,image:this.source.toJSON(e).uuid,mapping:this.mapping,channel:this.channel,repeat:[this.repeat.x,this.repeat.y],offset:[this.offset.x,this.offset.y],center:[this.center.x,this.center.y],rotation:this.rotation,wrap:[this.wrapS,this.wrapT],format:this.format,internalFormat:this.internalFormat,type:this.type,colorSpace:this.colorSpace,minFilter:this.minFilter,magFilter:this.magFilter,anisotropy:this.anisotropy,flipY:this.flipY,generateMipmaps:this.generateMipmaps,premultiplyAlpha:this.premultiplyAlpha,unpackAlignment:this.unpackAlignment};return Object.keys(this.userData).length>0&&(n.userData=this.userData),t||(e.textures[this.uuid]=n),n}dispose(){this.dispatchEvent({type:"dispose"})}transformUv(e){if(this.mapping!==gu)return e;if(e.applyMatrix3(this.matrix),e.x<0||e.x>1)switch(this.wrapS){case Is:e.x=e.x-Math.floor(e.x);break;case Mr:e.x=e.x<0?0:1;break;case wl:Math.abs(Math.floor(e.x)%2)===1?e.x=Math.ceil(e.x)-e.x:e.x=e.x-Math.floor(e.x)}if(e.y<0||e.y>1)switch(this.wrapT){case Is:e.y=e.y-Math.floor(e.y);break;case Mr:e.y=e.y<0?0:1;break;case wl:Math.abs(Math.floor(e.y)%2)===1?e.y=Math.ceil(e.y)-e.y:e.y=e.y-Math.floor(e.y)}return this.flipY&&(e.y=1-e.y),e}set needsUpdate(e){e===!0&&(this.version++,this.source.needsUpdate=!0)}set needsPMREMUpdate(e){e===!0&&this.pmremVersion++}};bn.DEFAULT_IMAGE=null,bn.DEFAULT_MAPPING=gu,bn.DEFAULT_ANISOTROPY=1;var Ft=class r{constructor(e=0,t=0,n=0,i=1){r.prototype.isVector4=!0,this.x=e,this.y=t,this.z=n,this.w=i}get width(){return this.z}set width(e){this.z=e}get height(){return this.w}set height(e){this.w=e}set(e,t,n,i){return this.x=e,this.y=t,this.z=n,this.w=i,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this.w=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setW(e){return this.w=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;case 3:this.w=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;case 3:return this.w;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z,this.w)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this.w=e.w!==void 0?e.w:1,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this.w+=e.w,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this.w+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this.w=e.w+t.w,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this.w+=e.w*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this.w-=e.w,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this.w-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this.w=e.w-t.w,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this.w*=e.w,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this.w*=e,this}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=this.w,a=e.elements;return this.x=a[0]*t+a[4]*n+a[8]*i+a[12]*s,this.y=a[1]*t+a[5]*n+a[9]*i+a[13]*s,this.z=a[2]*t+a[6]*n+a[10]*i+a[14]*s,this.w=a[3]*t+a[7]*n+a[11]*i+a[15]*s,this}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this.w/=e.w,this}divideScalar(e){return this.multiplyScalar(1/e)}setAxisAngleFromQuaternion(e){this.w=2*Math.acos(e.w);let t=Math.sqrt(1-e.w*e.w);return t<1e-4?(this.x=1,this.y=0,this.z=0):(this.x=e.x/t,this.y=e.y/t,this.z=e.z/t),this}setAxisAngleFromRotationMatrix(e){let t,n,i,s,c=e.elements,l=c[0],d=c[4],p=c[8],f=c[1],m=c[5],v=c[9],g=c[2],u=c[6],y=c[10];if(Math.abs(d-f)<.01&&Math.abs(p-g)<.01&&Math.abs(v-u)<.01){if(Math.abs(d+f)<.1&&Math.abs(p+g)<.1&&Math.abs(v+u)<.1&&Math.abs(l+m+y-3)<.1)return this.set(1,0,0,0),this;t=Math.PI;let T=(l+1)/2,w=(m+1)/2,P=(y+1)/2,I=(d+f)/4,W=(p+g)/4,Y=(v+u)/4;return T>w&&T>P?T<.01?(n=0,i=.707106781,s=.707106781):(n=Math.sqrt(T),i=I/n,s=W/n):w>P?w<.01?(n=.707106781,i=0,s=.707106781):(i=Math.sqrt(w),n=I/i,s=Y/i):P<.01?(n=.707106781,i=.707106781,s=0):(s=Math.sqrt(P),n=W/s,i=Y/s),this.set(n,i,s,t),this}let x=Math.sqrt((u-v)*(u-v)+(p-g)*(p-g)+(f-d)*(f-d));return Math.abs(x)<.001&&(x=1),this.x=(u-v)/x,this.y=(p-g)/x,this.z=(f-d)/x,this.w=Math.acos((l+m+y-1)/2),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this.w=t[15],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this.w=Math.min(this.w,e.w),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this.w=Math.max(this.w,e.w),this}clamp(e,t){return this.x=mt(this.x,e.x,t.x),this.y=mt(this.y,e.y,t.y),this.z=mt(this.z,e.z,t.z),this.w=mt(this.w,e.w,t.w),this}clampScalar(e,t){return this.x=mt(this.x,e,t),this.y=mt(this.y,e,t),this.z=mt(this.z,e,t),this.w=mt(this.w,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(mt(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this.w=Math.floor(this.w),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this.w=Math.ceil(this.w),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this.w=Math.round(this.w),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this.w=Math.trunc(this.w),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this.w=-this.w,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z+this.w*e.w}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)+Math.abs(this.w)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this.w+=(e.w-this.w)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this.w=e.w+(t.w-e.w)*n,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z&&e.w===this.w}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this.w=e[t+3],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e[t+3]=this.w,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this.w=e.getW(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this.w=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z,yield this.w}},Rl=class extends Li{constructor(e=1,t=1,n={}){super(),n=Object.assign({generateMipmaps:!1,internalFormat:null,minFilter:on,depthBuffer:!0,stencilBuffer:!1,resolveDepthBuffer:!0,resolveStencilBuffer:!0,depthTexture:null,samples:0,count:1,depth:1,multiview:!1},n),this.isRenderTarget=!0,this.width=e,this.height=t,this.depth=n.depth,this.scissor=new Ft(0,0,e,t),this.scissorTest=!1,this.viewport=new Ft(0,0,e,t),this.textures=[];let i={width:e,height:t,depth:n.depth},s=new bn(i),a=n.count;for(let o=0;o<a;o++)this.textures[o]=s.clone(),this.textures[o].isRenderTargetTexture=!0,this.textures[o].renderTarget=this;this._setTextureOptions(n),this.depthBuffer=n.depthBuffer,this.stencilBuffer=n.stencilBuffer,this.resolveDepthBuffer=n.resolveDepthBuffer,this.resolveStencilBuffer=n.resolveStencilBuffer,this._depthTexture=null,this.depthTexture=n.depthTexture,this.samples=n.samples,this.multiview=n.multiview}_setTextureOptions(e={}){let t={minFilter:on,generateMipmaps:!1,flipY:!1,internalFormat:null};e.mapping!==void 0&&(t.mapping=e.mapping),e.wrapS!==void 0&&(t.wrapS=e.wrapS),e.wrapT!==void 0&&(t.wrapT=e.wrapT),e.wrapR!==void 0&&(t.wrapR=e.wrapR),e.magFilter!==void 0&&(t.magFilter=e.magFilter),e.minFilter!==void 0&&(t.minFilter=e.minFilter),e.format!==void 0&&(t.format=e.format),e.type!==void 0&&(t.type=e.type),e.anisotropy!==void 0&&(t.anisotropy=e.anisotropy),e.colorSpace!==void 0&&(t.colorSpace=e.colorSpace),e.flipY!==void 0&&(t.flipY=e.flipY),e.generateMipmaps!==void 0&&(t.generateMipmaps=e.generateMipmaps),e.internalFormat!==void 0&&(t.internalFormat=e.internalFormat);for(let n=0;n<this.textures.length;n++)this.textures[n].setValues(t)}get texture(){return this.textures[0]}set texture(e){this.textures[0]=e}set depthTexture(e){this._depthTexture!==null&&(this._depthTexture.renderTarget=null),e!==null&&(e.renderTarget=this),this._depthTexture=e}get depthTexture(){return this._depthTexture}setSize(e,t,n=1){if(this.width!==e||this.height!==t||this.depth!==n){this.width=e,this.height=t,this.depth=n;for(let i=0,s=this.textures.length;i<s;i++)this.textures[i].image.width=e,this.textures[i].image.height=t,this.textures[i].image.depth=n,this.textures[i].isData3DTexture!==!0&&(this.textures[i].isArrayTexture=this.textures[i].image.depth>1);this.dispose()}this.viewport.set(0,0,e,t),this.scissor.set(0,0,e,t)}clone(){return new this.constructor().copy(this)}copy(e){this.width=e.width,this.height=e.height,this.depth=e.depth,this.scissor.copy(e.scissor),this.scissorTest=e.scissorTest,this.viewport.copy(e.viewport),this.textures.length=0;for(let t=0,n=e.textures.length;t<n;t++){this.textures[t]=e.textures[t].clone(),this.textures[t].isRenderTargetTexture=!0,this.textures[t].renderTarget=this;let i=Object.assign({},e.textures[t].image);this.textures[t].source=new Os(i)}return this.depthBuffer=e.depthBuffer,this.stencilBuffer=e.stencilBuffer,this.resolveDepthBuffer=e.resolveDepthBuffer,this.resolveStencilBuffer=e.resolveStencilBuffer,e.depthTexture!==null&&(this.depthTexture=e.depthTexture.clone()),this.samples=e.samples,this}dispose(){this.dispatchEvent({type:"dispose"})}},Yn=class extends Rl{constructor(e=1,t=1,n={}){super(e,t,n),this.isWebGLRenderTarget=!0}},Ga=class extends bn{constructor(e=null,t=1,n=1,i=1){super(null),this.isDataArrayTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=li,this.minFilter=li,this.wrapR=Mr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1,this.layerUpdates=new Set}addLayerUpdate(e){this.layerUpdates.add(e)}clearLayerUpdates(){this.layerUpdates.clear()}};var Pl=class extends bn{constructor(e=null,t=1,n=1,i=1){super(null),this.isData3DTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=li,this.minFilter=li,this.wrapR=Mr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}};var lt=class r{constructor(e,t,n,i,s,a,o,c,l,d,p,f,m,v,g,u){r.prototype.isMatrix4=!0,this.elements=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,c,l,d,p,f,m,v,g,u)}set(e,t,n,i,s,a,o,c,l,d,p,f,m,v,g,u){let y=this.elements;return y[0]=e,y[4]=t,y[8]=n,y[12]=i,y[1]=s,y[5]=a,y[9]=o,y[13]=c,y[2]=l,y[6]=d,y[10]=p,y[14]=f,y[3]=m,y[7]=v,y[11]=g,y[15]=u,this}identity(){return this.set(1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1),this}clone(){return new r().fromArray(this.elements)}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],t[9]=n[9],t[10]=n[10],t[11]=n[11],t[12]=n[12],t[13]=n[13],t[14]=n[14],t[15]=n[15],this}copyPosition(e){let t=this.elements,n=e.elements;return t[12]=n[12],t[13]=n[13],t[14]=n[14],this}setFromMatrix3(e){let t=e.elements;return this.set(t[0],t[3],t[6],0,t[1],t[4],t[7],0,t[2],t[5],t[8],0,0,0,0,1),this}extractBasis(e,t,n){return this.determinant()===0?(e.set(1,0,0),t.set(0,1,0),n.set(0,0,1),this):(e.setFromMatrixColumn(this,0),t.setFromMatrixColumn(this,1),n.setFromMatrixColumn(this,2),this)}makeBasis(e,t,n){return this.set(e.x,t.x,n.x,0,e.y,t.y,n.y,0,e.z,t.z,n.z,0,0,0,0,1),this}extractRotation(e){if(e.determinant()===0)return this.identity();let t=this.elements,n=e.elements,i=1/gs.setFromMatrixColumn(e,0).length(),s=1/gs.setFromMatrixColumn(e,1).length(),a=1/gs.setFromMatrixColumn(e,2).length();return t[0]=n[0]*i,t[1]=n[1]*i,t[2]=n[2]*i,t[3]=0,t[4]=n[4]*s,t[5]=n[5]*s,t[6]=n[6]*s,t[7]=0,t[8]=n[8]*a,t[9]=n[9]*a,t[10]=n[10]*a,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromEuler(e){let t=this.elements,n=e.x,i=e.y,s=e.z,a=Math.cos(n),o=Math.sin(n),c=Math.cos(i),l=Math.sin(i),d=Math.cos(s),p=Math.sin(s);if(e.order==="XYZ"){let f=a*d,m=a*p,v=o*d,g=o*p;t[0]=c*d,t[4]=-c*p,t[8]=l,t[1]=m+v*l,t[5]=f-g*l,t[9]=-o*c,t[2]=g-f*l,t[6]=v+m*l,t[10]=a*c}else if(e.order==="YXZ"){let f=c*d,m=c*p,v=l*d,g=l*p;t[0]=f+g*o,t[4]=v*o-m,t[8]=a*l,t[1]=a*p,t[5]=a*d,t[9]=-o,t[2]=m*o-v,t[6]=g+f*o,t[10]=a*c}else if(e.order==="ZXY"){let f=c*d,m=c*p,v=l*d,g=l*p;t[0]=f-g*o,t[4]=-a*p,t[8]=v+m*o,t[1]=m+v*o,t[5]=a*d,t[9]=g-f*o,t[2]=-a*l,t[6]=o,t[10]=a*c}else if(e.order==="ZYX"){let f=a*d,m=a*p,v=o*d,g=o*p;t[0]=c*d,t[4]=v*l-m,t[8]=f*l+g,t[1]=c*p,t[5]=g*l+f,t[9]=m*l-v,t[2]=-l,t[6]=o*c,t[10]=a*c}else if(e.order==="YZX"){let f=a*c,m=a*l,v=o*c,g=o*l;t[0]=c*d,t[4]=g-f*p,t[8]=v*p+m,t[1]=p,t[5]=a*d,t[9]=-o*d,t[2]=-l*d,t[6]=m*p+v,t[10]=f-g*p}else if(e.order==="XZY"){let f=a*c,m=a*l,v=o*c,g=o*l;t[0]=c*d,t[4]=-p,t[8]=l*d,t[1]=f*p+g,t[5]=a*d,t[9]=m*p-v,t[2]=v*p-m,t[6]=o*d,t[10]=g*p+f}return t[3]=0,t[7]=0,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromQuaternion(e){return this.compose(Wm,e,jm)}lookAt(e,t,n){let i=this.elements;return jn.subVectors(e,t),jn.lengthSq()===0&&(jn.z=1),jn.normalize(),pr.crossVectors(n,jn),pr.lengthSq()===0&&(Math.abs(n.z)===1?jn.x+=1e-4:jn.z+=1e-4,jn.normalize(),pr.crossVectors(n,jn)),pr.normalize(),Xo.crossVectors(jn,pr),i[0]=pr.x,i[4]=Xo.x,i[8]=jn.x,i[1]=pr.y,i[5]=Xo.y,i[9]=jn.y,i[2]=pr.z,i[6]=Xo.z,i[10]=jn.z,this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[4],c=n[8],l=n[12],d=n[1],p=n[5],f=n[9],m=n[13],v=n[2],g=n[6],u=n[10],y=n[14],x=n[3],T=n[7],w=n[11],P=n[15],I=i[0],W=i[4],Y=i[8],z=i[12],se=i[1],ae=i[5],ee=i[9],re=i[13],ie=i[2],oe=i[6],ue=i[10],K=i[14],fe=i[3],ve=i[7],Ce=i[11],Ue=i[15];return s[0]=a*I+o*se+c*ie+l*fe,s[4]=a*W+o*ae+c*oe+l*ve,s[8]=a*Y+o*ee+c*ue+l*Ce,s[12]=a*z+o*re+c*K+l*Ue,s[1]=d*I+p*se+f*ie+m*fe,s[5]=d*W+p*ae+f*oe+m*ve,s[9]=d*Y+p*ee+f*ue+m*Ce,s[13]=d*z+p*re+f*K+m*Ue,s[2]=v*I+g*se+u*ie+y*fe,s[6]=v*W+g*ae+u*oe+y*ve,s[10]=v*Y+g*ee+u*ue+y*Ce,s[14]=v*z+g*re+u*K+y*Ue,s[3]=x*I+T*se+w*ie+P*fe,s[7]=x*W+T*ae+w*oe+P*ve,s[11]=x*Y+T*ee+w*ue+P*Ce,s[15]=x*z+T*re+w*K+P*Ue,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[4]*=e,t[8]*=e,t[12]*=e,t[1]*=e,t[5]*=e,t[9]*=e,t[13]*=e,t[2]*=e,t[6]*=e,t[10]*=e,t[14]*=e,t[3]*=e,t[7]*=e,t[11]*=e,t[15]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[4],i=e[8],s=e[12],a=e[1],o=e[5],c=e[9],l=e[13],d=e[2],p=e[6],f=e[10],m=e[14],v=e[3],g=e[7],u=e[11],y=e[15],x=c*m-l*f,T=o*m-l*p,w=o*f-c*p,P=a*m-l*d,I=a*f-c*d,W=a*p-o*d;return t*(g*x-u*T+y*w)-n*(v*x-u*P+y*I)+i*(v*T-g*P+y*W)-s*(v*w-g*I+u*W)}transpose(){let e=this.elements,t;return t=e[1],e[1]=e[4],e[4]=t,t=e[2],e[2]=e[8],e[8]=t,t=e[6],e[6]=e[9],e[9]=t,t=e[3],e[3]=e[12],e[12]=t,t=e[7],e[7]=e[13],e[13]=t,t=e[11],e[11]=e[14],e[14]=t,this}setPosition(e,t,n){let i=this.elements;return e.isVector3?(i[12]=e.x,i[13]=e.y,i[14]=e.z):(i[12]=e,i[13]=t,i[14]=n),this}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8],p=e[9],f=e[10],m=e[11],v=e[12],g=e[13],u=e[14],y=e[15],x=t*o-n*a,T=t*c-i*a,w=t*l-s*a,P=n*c-i*o,I=n*l-s*o,W=i*l-s*c,Y=d*g-p*v,z=d*u-f*v,se=d*y-m*v,ae=p*u-f*g,ee=p*y-m*g,re=f*y-m*u,ie=x*re-T*ee+w*ae+P*se-I*z+W*Y;if(ie===0)return this.set(0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0);let oe=1/ie;return e[0]=(o*re-c*ee+l*ae)*oe,e[1]=(i*ee-n*re-s*ae)*oe,e[2]=(g*W-u*I+y*P)*oe,e[3]=(f*I-p*W-m*P)*oe,e[4]=(c*se-a*re-l*z)*oe,e[5]=(t*re-i*se+s*z)*oe,e[6]=(u*w-v*W-y*T)*oe,e[7]=(d*W-f*w+m*T)*oe,e[8]=(a*ee-o*se+l*Y)*oe,e[9]=(n*se-t*ee-s*Y)*oe,e[10]=(v*I-g*w+y*x)*oe,e[11]=(p*w-d*I-m*x)*oe,e[12]=(o*z-a*ae-c*Y)*oe,e[13]=(t*ae-n*z+i*Y)*oe,e[14]=(g*T-v*P-u*x)*oe,e[15]=(d*P-p*T+f*x)*oe,this}scale(e){let t=this.elements,n=e.x,i=e.y,s=e.z;return t[0]*=n,t[4]*=i,t[8]*=s,t[1]*=n,t[5]*=i,t[9]*=s,t[2]*=n,t[6]*=i,t[10]*=s,t[3]*=n,t[7]*=i,t[11]*=s,this}getMaxScaleOnAxis(){let e=this.elements,t=e[0]*e[0]+e[1]*e[1]+e[2]*e[2],n=e[4]*e[4]+e[5]*e[5]+e[6]*e[6],i=e[8]*e[8]+e[9]*e[9]+e[10]*e[10];return Math.sqrt(Math.max(t,n,i))}makeTranslation(e,t,n){return e.isVector3?this.set(1,0,0,e.x,0,1,0,e.y,0,0,1,e.z,0,0,0,1):this.set(1,0,0,e,0,1,0,t,0,0,1,n,0,0,0,1),this}makeRotationX(e){let t=Math.cos(e),n=Math.sin(e);return this.set(1,0,0,0,0,t,-n,0,0,n,t,0,0,0,0,1),this}makeRotationY(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,0,n,0,0,1,0,0,-n,0,t,0,0,0,0,1),this}makeRotationZ(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,0,n,t,0,0,0,0,1,0,0,0,0,1),this}makeRotationAxis(e,t){let n=Math.cos(t),i=Math.sin(t),s=1-n,a=e.x,o=e.y,c=e.z,l=s*a,d=s*o;return this.set(l*a+n,l*o-i*c,l*c+i*o,0,l*o+i*c,d*o+n,d*c-i*a,0,l*c-i*o,d*c+i*a,s*c*c+n,0,0,0,0,1),this}makeScale(e,t,n){return this.set(e,0,0,0,0,t,0,0,0,0,n,0,0,0,0,1),this}makeShear(e,t,n,i,s,a){return this.set(1,n,s,0,e,1,a,0,t,i,1,0,0,0,0,1),this}compose(e,t,n){let i=this.elements,s=t._x,a=t._y,o=t._z,c=t._w,l=s+s,d=a+a,p=o+o,f=s*l,m=s*d,v=s*p,g=a*d,u=a*p,y=o*p,x=c*l,T=c*d,w=c*p,P=n.x,I=n.y,W=n.z;return i[0]=(1-(g+y))*P,i[1]=(m+w)*P,i[2]=(v-T)*P,i[3]=0,i[4]=(m-w)*I,i[5]=(1-(f+y))*I,i[6]=(u+x)*I,i[7]=0,i[8]=(v+T)*W,i[9]=(u-x)*W,i[10]=(1-(f+g))*W,i[11]=0,i[12]=e.x,i[13]=e.y,i[14]=e.z,i[15]=1,this}decompose(e,t,n){let i=this.elements;e.x=i[12],e.y=i[13],e.z=i[14];let s=this.determinant();if(s===0)return n.set(1,1,1),t.identity(),this;let a=gs.set(i[0],i[1],i[2]).length(),o=gs.set(i[4],i[5],i[6]).length(),c=gs.set(i[8],i[9],i[10]).length();s<0&&(a=-a),yi.copy(this);let l=1/a,d=1/o,p=1/c;return yi.elements[0]*=l,yi.elements[1]*=l,yi.elements[2]*=l,yi.elements[4]*=d,yi.elements[5]*=d,yi.elements[6]*=d,yi.elements[8]*=p,yi.elements[9]*=p,yi.elements[10]*=p,t.setFromRotationMatrix(yi),n.x=a,n.y=o,n.z=c,this}makePerspective(e,t,n,i,s,a,o=2e3,c=!1){let l=this.elements,d=2*s/(t-e),p=2*s/(n-i),f=(t+e)/(t-e),m=(n+i)/(n-i),v,g;if(c)v=s/(a-s),g=a*s/(a-s);else if(o===Qi)v=-(a+s)/(a-s),g=-2*a*s/(a-s);else{if(o!==Ls)throw new Error("THREE.Matrix4.makePerspective(): Invalid coordinate system: "+o);v=-a/(a-s),g=-a*s/(a-s)}return l[0]=d,l[4]=0,l[8]=f,l[12]=0,l[1]=0,l[5]=p,l[9]=m,l[13]=0,l[2]=0,l[6]=0,l[10]=v,l[14]=g,l[3]=0,l[7]=0,l[11]=-1,l[15]=0,this}makeOrthographic(e,t,n,i,s,a,o=2e3,c=!1){let l=this.elements,d=2/(t-e),p=2/(n-i),f=-(t+e)/(t-e),m=-(n+i)/(n-i),v,g;if(c)v=1/(a-s),g=a/(a-s);else if(o===Qi)v=-2/(a-s),g=-(a+s)/(a-s);else{if(o!==Ls)throw new Error("THREE.Matrix4.makeOrthographic(): Invalid coordinate system: "+o);v=-1/(a-s),g=-s/(a-s)}return l[0]=d,l[4]=0,l[8]=0,l[12]=f,l[1]=0,l[5]=p,l[9]=0,l[13]=m,l[2]=0,l[6]=0,l[10]=v,l[14]=g,l[3]=0,l[7]=0,l[11]=0,l[15]=1,this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<16;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<16;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e[t+9]=n[9],e[t+10]=n[10],e[t+11]=n[11],e[t+12]=n[12],e[t+13]=n[13],e[t+14]=n[14],e[t+15]=n[15],e}},gs=new U,yi=new lt,Wm=new U(0,0,0),jm=new U(1,1,1),pr=new U,Xo=new U,jn=new U,lp=new lt,cp=new Wt,Zn=class r{constructor(e=0,t=0,n=0,i=r.DEFAULT_ORDER){this.isEuler=!0,this._x=e,this._y=t,this._z=n,this._order=i}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get order(){return this._order}set order(e){this._order=e,this._onChangeCallback()}set(e,t,n,i=this._order){return this._x=e,this._y=t,this._z=n,this._order=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._order)}copy(e){return this._x=e._x,this._y=e._y,this._z=e._z,this._order=e._order,this._onChangeCallback(),this}setFromRotationMatrix(e,t=this._order,n=!0){let i=e.elements,s=i[0],a=i[4],o=i[8],c=i[1],l=i[5],d=i[9],p=i[2],f=i[6],m=i[10];switch(t){case"XYZ":this._y=Math.asin(mt(o,-1,1)),Math.abs(o)<.9999999?(this._x=Math.atan2(-d,m),this._z=Math.atan2(-a,s)):(this._x=Math.atan2(f,l),this._z=0);break;case"YXZ":this._x=Math.asin(-mt(d,-1,1)),Math.abs(d)<.9999999?(this._y=Math.atan2(o,m),this._z=Math.atan2(c,l)):(this._y=Math.atan2(-p,s),this._z=0);break;case"ZXY":this._x=Math.asin(mt(f,-1,1)),Math.abs(f)<.9999999?(this._y=Math.atan2(-p,m),this._z=Math.atan2(-a,l)):(this._y=0,this._z=Math.atan2(c,s));break;case"ZYX":this._y=Math.asin(-mt(p,-1,1)),Math.abs(p)<.9999999?(this._x=Math.atan2(f,m),this._z=Math.atan2(c,s)):(this._x=0,this._z=Math.atan2(-a,l));break;case"YZX":this._z=Math.asin(mt(c,-1,1)),Math.abs(c)<.9999999?(this._x=Math.atan2(-d,l),this._y=Math.atan2(-p,s)):(this._x=0,this._y=Math.atan2(o,m));break;case"XZY":this._z=Math.asin(-mt(a,-1,1)),Math.abs(a)<.9999999?(this._x=Math.atan2(f,l),this._y=Math.atan2(o,s)):(this._x=Math.atan2(-d,m),this._y=0);break;default:nt("Euler: .setFromRotationMatrix() encountered an unknown order: "+t)}return this._order=t,n===!0&&this._onChangeCallback(),this}setFromQuaternion(e,t,n){return lp.makeRotationFromQuaternion(e),this.setFromRotationMatrix(lp,t,n)}setFromVector3(e,t=this._order){return this.set(e.x,e.y,e.z,t)}reorder(e){return cp.setFromEuler(this),this.setFromQuaternion(cp,e)}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._order===this._order}fromArray(e){return this._x=e[0],this._y=e[1],this._z=e[2],e[3]!==void 0&&(this._order=e[3]),this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._order,e}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._order}};Zn.DEFAULT_ORDER="XYZ";var Fs=class{constructor(){this.mask=1}set(e){this.mask=1<<e>>>0}enable(e){this.mask|=1<<e}enableAll(){this.mask=-1}toggle(e){this.mask^=1<<e}disable(e){this.mask&=~(1<<e)}disableAll(){this.mask=0}test(e){return(this.mask&e.mask)!==0}isEnabled(e){return!!(this.mask&1<<e)}},Xm=0,hp=new U,_s=new Wt,Xi=new lt,qo=new U,Ca=new U,qm=new U,Ym=new Wt,up=new U(1,0,0),dp=new U(0,1,0),pp=new U(0,0,1),fp={type:"added"},Zm={type:"removed"},vs={type:"childadded",child:null},gh={type:"childremoved",child:null},Jt=class r extends Li{constructor(){super(),this.isObject3D=!0,Object.defineProperty(this,"id",{value:Xm++}),this.uuid=$r(),this.name="",this.type="Object3D",this.parent=null,this.children=[],this.up=r.DEFAULT_UP.clone();let e=new U,t=new Zn,n=new Wt,i=new U(1,1,1);t._onChange(function(){n.setFromEuler(t,!1)}),n._onChange(function(){t.setFromQuaternion(n,void 0,!1)}),Object.defineProperties(this,{position:{configurable:!0,enumerable:!0,value:e},rotation:{configurable:!0,enumerable:!0,value:t},quaternion:{configurable:!0,enumerable:!0,value:n},scale:{configurable:!0,enumerable:!0,value:i},modelViewMatrix:{value:new lt},normalMatrix:{value:new pt}}),this.matrix=new lt,this.matrixWorld=new lt,this.matrixAutoUpdate=r.DEFAULT_MATRIX_AUTO_UPDATE,this.matrixWorldAutoUpdate=r.DEFAULT_MATRIX_WORLD_AUTO_UPDATE,this.matrixWorldNeedsUpdate=!1,this.layers=new Fs,this.visible=!0,this.castShadow=!1,this.receiveShadow=!1,this.frustumCulled=!0,this.renderOrder=0,this.animations=[],this.customDepthMaterial=void 0,this.customDistanceMaterial=void 0,this.static=!1,this.userData={},this.pivot=null}onBeforeShadow(){}onAfterShadow(){}onBeforeRender(){}onAfterRender(){}applyMatrix4(e){this.matrixAutoUpdate&&this.updateMatrix(),this.matrix.premultiply(e),this.matrix.decompose(this.position,this.quaternion,this.scale)}applyQuaternion(e){return this.quaternion.premultiply(e),this}setRotationFromAxisAngle(e,t){this.quaternion.setFromAxisAngle(e,t)}setRotationFromEuler(e){this.quaternion.setFromEuler(e,!0)}setRotationFromMatrix(e){this.quaternion.setFromRotationMatrix(e)}setRotationFromQuaternion(e){this.quaternion.copy(e)}rotateOnAxis(e,t){return _s.setFromAxisAngle(e,t),this.quaternion.multiply(_s),this}rotateOnWorldAxis(e,t){return _s.setFromAxisAngle(e,t),this.quaternion.premultiply(_s),this}rotateX(e){return this.rotateOnAxis(up,e)}rotateY(e){return this.rotateOnAxis(dp,e)}rotateZ(e){return this.rotateOnAxis(pp,e)}translateOnAxis(e,t){return hp.copy(e).applyQuaternion(this.quaternion),this.position.add(hp.multiplyScalar(t)),this}translateX(e){return this.translateOnAxis(up,e)}translateY(e){return this.translateOnAxis(dp,e)}translateZ(e){return this.translateOnAxis(pp,e)}localToWorld(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(this.matrixWorld)}worldToLocal(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(Xi.copy(this.matrixWorld).invert())}lookAt(e,t,n){e.isVector3?qo.copy(e):qo.set(e,t,n);let i=this.parent;this.updateWorldMatrix(!0,!1),Ca.setFromMatrixPosition(this.matrixWorld),this.isCamera||this.isLight?Xi.lookAt(Ca,qo,this.up):Xi.lookAt(qo,Ca,this.up),this.quaternion.setFromRotationMatrix(Xi),i&&(Xi.extractRotation(i.matrixWorld),_s.setFromRotationMatrix(Xi),this.quaternion.premultiply(_s.invert()))}add(e){if(arguments.length>1){for(let t=0;t<arguments.length;t++)this.add(arguments[t]);return this}return e===this?(ot("Object3D.add: object can't be added as a child of itself.",e),this):(e&&e.isObject3D?(e.removeFromParent(),e.parent=this,this.children.push(e),e.dispatchEvent(fp),vs.child=e,this.dispatchEvent(vs),vs.child=null):ot("Object3D.add: object not an instance of THREE.Object3D.",e),this)}remove(e){if(arguments.length>1){for(let n=0;n<arguments.length;n++)this.remove(arguments[n]);return this}let t=this.children.indexOf(e);return t!==-1&&(e.parent=null,this.children.splice(t,1),e.dispatchEvent(Zm),gh.child=e,this.dispatchEvent(gh),gh.child=null),this}removeFromParent(){let e=this.parent;return e!==null&&e.remove(this),this}clear(){return this.remove(...this.children)}attach(e){return this.updateWorldMatrix(!0,!1),Xi.copy(this.matrixWorld).invert(),e.parent!==null&&(e.parent.updateWorldMatrix(!0,!1),Xi.multiply(e.parent.matrixWorld)),e.applyMatrix4(Xi),e.removeFromParent(),e.parent=this,this.children.push(e),e.updateWorldMatrix(!1,!0),e.dispatchEvent(fp),vs.child=e,this.dispatchEvent(vs),vs.child=null,this}getObjectById(e){return this.getObjectByProperty("id",e)}getObjectByName(e){return this.getObjectByProperty("name",e)}getObjectByProperty(e,t){if(this[e]===t)return this;for(let n=0,i=this.children.length;n<i;n++){let s=this.children[n].getObjectByProperty(e,t);if(s!==void 0)return s}}getObjectsByProperty(e,t,n=[]){this[e]===t&&n.push(this);let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].getObjectsByProperty(e,t,n);return n}getWorldPosition(e){return this.updateWorldMatrix(!0,!1),e.setFromMatrixPosition(this.matrixWorld)}getWorldQuaternion(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(Ca,e,qm),e}getWorldScale(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(Ca,Ym,e),e}getWorldDirection(e){this.updateWorldMatrix(!0,!1);let t=this.matrixWorld.elements;return e.set(t[8],t[9],t[10]).normalize()}raycast(){}traverse(e){e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverse(e)}traverseVisible(e){if(this.visible===!1)return;e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverseVisible(e)}traverseAncestors(e){let t=this.parent;t!==null&&(e(t),t.traverseAncestors(e))}updateMatrix(){this.matrix.compose(this.position,this.quaternion,this.scale);let e=this.pivot;if(e!==null){let t=e.x,n=e.y,i=e.z,s=this.matrix.elements;s[12]+=t-s[0]*t-s[4]*n-s[8]*i,s[13]+=n-s[1]*t-s[5]*n-s[9]*i,s[14]+=i-s[2]*t-s[6]*n-s[10]*i}this.matrixWorldNeedsUpdate=!0}updateMatrixWorld(e){this.matrixAutoUpdate&&this.updateMatrix(),(this.matrixWorldNeedsUpdate||e)&&(this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),this.matrixWorldNeedsUpdate=!1,e=!0);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].updateMatrixWorld(e)}updateWorldMatrix(e,t){let n=this.parent;if(e===!0&&n!==null&&n.updateWorldMatrix(!0,!1),this.matrixAutoUpdate&&this.updateMatrix(),this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),t===!0){let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].updateWorldMatrix(!1,!0)}}toJSON(e){let t=e===void 0||typeof e=="string",n={};t&&(e={geometries:{},materials:{},textures:{},images:{},shapes:{},skeletons:{},animations:{},nodes:{}},n.metadata={version:4.7,type:"Object",generator:"Object3D.toJSON"});let i={};function s(o,c){return o[c.uuid]===void 0&&(o[c.uuid]=c.toJSON(e)),c.uuid}if(i.uuid=this.uuid,i.type=this.type,this.name!==""&&(i.name=this.name),this.castShadow===!0&&(i.castShadow=!0),this.receiveShadow===!0&&(i.receiveShadow=!0),this.visible===!1&&(i.visible=!1),this.frustumCulled===!1&&(i.frustumCulled=!1),this.renderOrder!==0&&(i.renderOrder=this.renderOrder),this.static!==!1&&(i.static=this.static),Object.keys(this.userData).length>0&&(i.userData=this.userData),i.layers=this.layers.mask,i.matrix=this.matrix.toArray(),i.up=this.up.toArray(),this.pivot!==null&&(i.pivot=this.pivot.toArray()),this.matrixAutoUpdate===!1&&(i.matrixAutoUpdate=!1),this.morphTargetDictionary!==void 0&&(i.morphTargetDictionary=Object.assign({},this.morphTargetDictionary)),this.morphTargetInfluences!==void 0&&(i.morphTargetInfluences=this.morphTargetInfluences.slice()),this.isInstancedMesh&&(i.type="InstancedMesh",i.count=this.count,i.instanceMatrix=this.instanceMatrix.toJSON(),this.instanceColor!==null&&(i.instanceColor=this.instanceColor.toJSON())),this.isBatchedMesh&&(i.type="BatchedMesh",i.perObjectFrustumCulled=this.perObjectFrustumCulled,i.sortObjects=this.sortObjects,i.drawRanges=this._drawRanges,i.reservedRanges=this._reservedRanges,i.geometryInfo=this._geometryInfo.map(o=>({...o,boundingBox:o.boundingBox?o.boundingBox.toJSON():void 0,boundingSphere:o.boundingSphere?o.boundingSphere.toJSON():void 0})),i.instanceInfo=this._instanceInfo.map(o=>({...o})),i.availableInstanceIds=this._availableInstanceIds.slice(),i.availableGeometryIds=this._availableGeometryIds.slice(),i.nextIndexStart=this._nextIndexStart,i.nextVertexStart=this._nextVertexStart,i.geometryCount=this._geometryCount,i.maxInstanceCount=this._maxInstanceCount,i.maxVertexCount=this._maxVertexCount,i.maxIndexCount=this._maxIndexCount,i.geometryInitialized=this._geometryInitialized,i.matricesTexture=this._matricesTexture.toJSON(e),i.indirectTexture=this._indirectTexture.toJSON(e),this._colorsTexture!==null&&(i.colorsTexture=this._colorsTexture.toJSON(e)),this.boundingSphere!==null&&(i.boundingSphere=this.boundingSphere.toJSON()),this.boundingBox!==null&&(i.boundingBox=this.boundingBox.toJSON())),this.isScene)this.background&&(this.background.isColor?i.background=this.background.toJSON():this.background.isTexture&&(i.background=this.background.toJSON(e).uuid)),this.environment&&this.environment.isTexture&&this.environment.isRenderTargetTexture!==!0&&(i.environment=this.environment.toJSON(e).uuid);else if(this.isMesh||this.isLine||this.isPoints){i.geometry=s(e.geometries,this.geometry);let o=this.geometry.parameters;if(o!==void 0&&o.shapes!==void 0){let c=o.shapes;if(Array.isArray(c))for(let l=0,d=c.length;l<d;l++){let p=c[l];s(e.shapes,p)}else s(e.shapes,c)}}if(this.isSkinnedMesh&&(i.bindMode=this.bindMode,i.bindMatrix=this.bindMatrix.toArray(),this.skeleton!==void 0&&(s(e.skeletons,this.skeleton),i.skeleton=this.skeleton.uuid)),this.material!==void 0)if(Array.isArray(this.material)){let o=[];for(let c=0,l=this.material.length;c<l;c++)o.push(s(e.materials,this.material[c]));i.material=o}else i.material=s(e.materials,this.material);if(this.children.length>0){i.children=[];for(let o=0;o<this.children.length;o++)i.children.push(this.children[o].toJSON(e).object)}if(this.animations.length>0){i.animations=[];for(let o=0;o<this.animations.length;o++){let c=this.animations[o];i.animations.push(s(e.animations,c))}}if(t){let o=a(e.geometries),c=a(e.materials),l=a(e.textures),d=a(e.images),p=a(e.shapes),f=a(e.skeletons),m=a(e.animations),v=a(e.nodes);o.length>0&&(n.geometries=o),c.length>0&&(n.materials=c),l.length>0&&(n.textures=l),d.length>0&&(n.images=d),p.length>0&&(n.shapes=p),f.length>0&&(n.skeletons=f),m.length>0&&(n.animations=m),v.length>0&&(n.nodes=v)}return n.object=i,n;function a(o){let c=[];for(let l in o){let d=o[l];delete d.metadata,c.push(d)}return c}}clone(e){return new this.constructor().copy(this,e)}copy(e,t=!0){if(this.name=e.name,this.up.copy(e.up),this.position.copy(e.position),this.rotation.order=e.rotation.order,this.quaternion.copy(e.quaternion),this.scale.copy(e.scale),e.pivot!==null&&(this.pivot=e.pivot.clone()),this.matrix.copy(e.matrix),this.matrixWorld.copy(e.matrixWorld),this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrixWorldAutoUpdate=e.matrixWorldAutoUpdate,this.matrixWorldNeedsUpdate=e.matrixWorldNeedsUpdate,this.layers.mask=e.layers.mask,this.visible=e.visible,this.castShadow=e.castShadow,this.receiveShadow=e.receiveShadow,this.frustumCulled=e.frustumCulled,this.renderOrder=e.renderOrder,this.static=e.static,this.animations=e.animations.slice(),this.userData=JSON.parse(JSON.stringify(e.userData)),t===!0)for(let n=0;n<e.children.length;n++){let i=e.children[n];this.add(i.clone())}return this}};Jt.DEFAULT_UP=new U(0,1,0),Jt.DEFAULT_MATRIX_AUTO_UPDATE=!0,Jt.DEFAULT_MATRIX_WORLD_AUTO_UPDATE=!0;var Zt=class extends Jt{constructor(){super(),this.isGroup=!0,this.type="Group"}},Jm={type:"move"},Bs=class{constructor(){this._targetRay=null,this._grip=null,this._hand=null}getHandSpace(){return this._hand===null&&(this._hand=new Zt,this._hand.matrixAutoUpdate=!1,this._hand.visible=!1,this._hand.joints={},this._hand.inputState={pinching:!1}),this._hand}getTargetRaySpace(){return this._targetRay===null&&(this._targetRay=new Zt,this._targetRay.matrixAutoUpdate=!1,this._targetRay.visible=!1,this._targetRay.hasLinearVelocity=!1,this._targetRay.linearVelocity=new U,this._targetRay.hasAngularVelocity=!1,this._targetRay.angularVelocity=new U),this._targetRay}getGripSpace(){return this._grip===null&&(this._grip=new Zt,this._grip.matrixAutoUpdate=!1,this._grip.visible=!1,this._grip.hasLinearVelocity=!1,this._grip.linearVelocity=new U,this._grip.hasAngularVelocity=!1,this._grip.angularVelocity=new U),this._grip}dispatchEvent(e){return this._targetRay!==null&&this._targetRay.dispatchEvent(e),this._grip!==null&&this._grip.dispatchEvent(e),this._hand!==null&&this._hand.dispatchEvent(e),this}connect(e){if(e&&e.hand){let t=this._hand;if(t)for(let n of e.hand.values())this._getHandJoint(t,n)}return this.dispatchEvent({type:"connected",data:e}),this}disconnect(e){return this.dispatchEvent({type:"disconnected",data:e}),this._targetRay!==null&&(this._targetRay.visible=!1),this._grip!==null&&(this._grip.visible=!1),this._hand!==null&&(this._hand.visible=!1),this}update(e,t,n){let i=null,s=null,a=null,o=this._targetRay,c=this._grip,l=this._hand;if(e&&t.session.visibilityState!=="visible-blurred"){if(l&&e.hand){a=!0;for(let g of e.hand.values()){let u=t.getJointPose(g,n),y=this._getHandJoint(l,g);u!==null&&(y.matrix.fromArray(u.transform.matrix),y.matrix.decompose(y.position,y.rotation,y.scale),y.matrixWorldNeedsUpdate=!0,y.jointRadius=u.radius),y.visible=u!==null}let d=l.joints["index-finger-tip"],p=l.joints["thumb-tip"],f=d.position.distanceTo(p.position),m=.02,v=.005;l.inputState.pinching&&f>m+v?(l.inputState.pinching=!1,this.dispatchEvent({type:"pinchend",handedness:e.handedness,target:this})):!l.inputState.pinching&&f<=m-v&&(l.inputState.pinching=!0,this.dispatchEvent({type:"pinchstart",handedness:e.handedness,target:this}))}else c!==null&&e.gripSpace&&(s=t.getPose(e.gripSpace,n),s!==null&&(c.matrix.fromArray(s.transform.matrix),c.matrix.decompose(c.position,c.rotation,c.scale),c.matrixWorldNeedsUpdate=!0,s.linearVelocity?(c.hasLinearVelocity=!0,c.linearVelocity.copy(s.linearVelocity)):c.hasLinearVelocity=!1,s.angularVelocity?(c.hasAngularVelocity=!0,c.angularVelocity.copy(s.angularVelocity)):c.hasAngularVelocity=!1));o!==null&&(i=t.getPose(e.targetRaySpace,n),i===null&&s!==null&&(i=s),i!==null&&(o.matrix.fromArray(i.transform.matrix),o.matrix.decompose(o.position,o.rotation,o.scale),o.matrixWorldNeedsUpdate=!0,i.linearVelocity?(o.hasLinearVelocity=!0,o.linearVelocity.copy(i.linearVelocity)):o.hasLinearVelocity=!1,i.angularVelocity?(o.hasAngularVelocity=!0,o.angularVelocity.copy(i.angularVelocity)):o.hasAngularVelocity=!1,this.dispatchEvent(Jm)))}return o!==null&&(o.visible=i!==null),c!==null&&(c.visible=s!==null),l!==null&&(l.visible=a!==null),this}_getHandJoint(e,t){if(e.joints[t.jointName]===void 0){let n=new Zt;n.matrixAutoUpdate=!1,n.visible=!1,e.joints[t.jointName]=n,e.add(n)}return e.joints[t.jointName]}},Cf={aliceblue:15792383,antiquewhite:16444375,aqua:65535,aquamarine:8388564,azure:15794175,beige:16119260,bisque:16770244,black:0,blanchedalmond:16772045,blue:255,blueviolet:9055202,brown:10824234,burlywood:14596231,cadetblue:6266528,chartreuse:8388352,chocolate:13789470,coral:16744272,cornflowerblue:6591981,cornsilk:16775388,crimson:14423100,cyan:65535,darkblue:139,darkcyan:35723,darkgoldenrod:12092939,darkgray:11119017,darkgreen:25600,darkgrey:11119017,darkkhaki:12433259,darkmagenta:9109643,darkolivegreen:5597999,darkorange:16747520,darkorchid:10040012,darkred:9109504,darksalmon:15308410,darkseagreen:9419919,darkslateblue:4734347,darkslategray:3100495,darkslategrey:3100495,darkturquoise:52945,darkviolet:9699539,deeppink:16716947,deepskyblue:49151,dimgray:6908265,dimgrey:6908265,dodgerblue:2003199,firebrick:11674146,floralwhite:16775920,forestgreen:2263842,fuchsia:16711935,gainsboro:14474460,ghostwhite:16316671,gold:16766720,goldenrod:14329120,gray:8421504,green:32768,greenyellow:11403055,grey:8421504,honeydew:15794160,hotpink:16738740,indianred:13458524,indigo:4915330,ivory:16777200,khaki:15787660,lavender:15132410,lavenderblush:16773365,lawngreen:8190976,lemonchiffon:16775885,lightblue:11393254,lightcoral:15761536,lightcyan:14745599,lightgoldenrodyellow:16448210,lightgray:13882323,lightgreen:9498256,lightgrey:13882323,lightpink:16758465,lightsalmon:16752762,lightseagreen:2142890,lightskyblue:8900346,lightslategray:7833753,lightslategrey:7833753,lightsteelblue:11584734,lightyellow:16777184,lime:65280,limegreen:3329330,linen:16445670,magenta:16711935,maroon:8388608,mediumaquamarine:6737322,mediumblue:205,mediumorchid:12211667,mediumpurple:9662683,mediumseagreen:3978097,mediumslateblue:8087790,mediumspringgreen:64154,mediumturquoise:4772300,mediumvioletred:13047173,midnightblue:1644912,mintcream:16121850,mistyrose:16770273,moccasin:16770229,navajowhite:16768685,navy:128,oldlace:16643558,olive:8421376,olivedrab:7048739,orange:16753920,orangered:16729344,orchid:14315734,palegoldenrod:15657130,palegreen:10025880,paleturquoise:11529966,palevioletred:14381203,papayawhip:16773077,peachpuff:16767673,peru:13468991,pink:16761035,plum:14524637,powderblue:11591910,purple:8388736,rebeccapurple:6697881,red:16711680,rosybrown:12357519,royalblue:4286945,saddlebrown:9127187,salmon:16416882,sandybrown:16032864,seagreen:3050327,seashell:16774638,sienna:10506797,silver:12632256,skyblue:8900331,slateblue:6970061,slategray:7372944,slategrey:7372944,snow:16775930,springgreen:65407,steelblue:4620980,tan:13808780,teal:32896,thistle:14204888,tomato:16737095,turquoise:4251856,violet:15631086,wheat:16113331,white:16777215,whitesmoke:16119285,yellow:16776960,yellowgreen:10145074},fr={h:0,s:0,l:0},Yo={h:0,s:0,l:0};function _h(r,e,t){return t<0&&(t+=1),t>1&&(t-=1),t<1/6?r+6*(e-r)*t:t<.5?e:t<2/3?r+6*(e-r)*(2/3-t):r}var ke=class{constructor(e,t,n){return this.isColor=!0,this.r=1,this.g=1,this.b=1,this.set(e,t,n)}set(e,t,n){if(t===void 0&&n===void 0){let i=e;i&&i.isColor?this.copy(i):typeof i=="number"?this.setHex(i):typeof i=="string"&&this.setStyle(i)}else this.setRGB(e,t,n);return this}setScalar(e){return this.r=e,this.g=e,this.b=e,this}setHex(e,t=Qt){return e=Math.floor(e),this.r=(e>>16&255)/255,this.g=(e>>8&255)/255,this.b=(255&e)/255,St.colorSpaceToWorking(this,t),this}setRGB(e,t,n,i=St.workingColorSpace){return this.r=e,this.g=t,this.b=n,St.colorSpaceToWorking(this,i),this}setHSL(e,t,n,i=St.workingColorSpace){if(e=jh(e,1),t=mt(t,0,1),n=mt(n,0,1),t===0)this.r=this.g=this.b=n;else{let s=n<=.5?n*(1+t):n+t-n*t,a=2*n-s;this.r=_h(a,s,e+1/3),this.g=_h(a,s,e),this.b=_h(a,s,e-1/3)}return St.colorSpaceToWorking(this,i),this}setStyle(e,t=Qt){function n(s){s!==void 0&&parseFloat(s)<1&&nt("Color: Alpha component of "+e+" will be ignored.")}let i;if(i=/^(\w+)\(([^\)]*)\)/.exec(e)){let s,a=i[1],o=i[2];switch(a){case"rgb":case"rgba":if(s=/^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(255,parseInt(s[1],10))/255,Math.min(255,parseInt(s[2],10))/255,Math.min(255,parseInt(s[3],10))/255,t);if(s=/^\s*(\d+)\%\s*,\s*(\d+)\%\s*,\s*(\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(100,parseInt(s[1],10))/100,Math.min(100,parseInt(s[2],10))/100,Math.min(100,parseInt(s[3],10))/100,t);break;case"hsl":case"hsla":if(s=/^\s*(\d*\.?\d+)\s*,\s*(\d*\.?\d+)\%\s*,\s*(\d*\.?\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setHSL(parseFloat(s[1])/360,parseFloat(s[2])/100,parseFloat(s[3])/100,t);break;default:nt("Color: Unknown color model "+e)}}else if(i=/^\#([A-Fa-f\d]+)$/.exec(e)){let s=i[1],a=s.length;if(a===3)return this.setRGB(parseInt(s.charAt(0),16)/15,parseInt(s.charAt(1),16)/15,parseInt(s.charAt(2),16)/15,t);if(a===6)return this.setHex(parseInt(s,16),t);nt("Color: Invalid hex color "+e)}else if(e&&e.length>0)return this.setColorName(e,t);return this}setColorName(e,t=Qt){let n=Cf[e.toLowerCase()];return n!==void 0?this.setHex(n,t):nt("Color: Unknown color "+e),this}clone(){return new this.constructor(this.r,this.g,this.b)}copy(e){return this.r=e.r,this.g=e.g,this.b=e.b,this}copySRGBToLinear(e){return this.r=$i(e.r),this.g=$i(e.g),this.b=$i(e.b),this}copyLinearToSRGB(e){return this.r=Ps(e.r),this.g=Ps(e.g),this.b=Ps(e.b),this}convertSRGBToLinear(){return this.copySRGBToLinear(this),this}convertLinearToSRGB(){return this.copyLinearToSRGB(this),this}getHex(e=Qt){return St.workingToColorSpace(Mn.copy(this),e),65536*Math.round(mt(255*Mn.r,0,255))+256*Math.round(mt(255*Mn.g,0,255))+Math.round(mt(255*Mn.b,0,255))}getHexString(e=Qt){return("000000"+this.getHex(e).toString(16)).slice(-6)}getHSL(e,t=St.workingColorSpace){St.workingToColorSpace(Mn.copy(this),t);let n=Mn.r,i=Mn.g,s=Mn.b,a=Math.max(n,i,s),o=Math.min(n,i,s),c,l,d=(o+a)/2;if(o===a)c=0,l=0;else{let p=a-o;switch(l=d<=.5?p/(a+o):p/(2-a-o),a){case n:c=(i-s)/p+(i<s?6:0);break;case i:c=(s-n)/p+2;break;case s:c=(n-i)/p+4}c/=6}return e.h=c,e.s=l,e.l=d,e}getRGB(e,t=St.workingColorSpace){return St.workingToColorSpace(Mn.copy(this),t),e.r=Mn.r,e.g=Mn.g,e.b=Mn.b,e}getStyle(e=Qt){St.workingToColorSpace(Mn.copy(this),e);let t=Mn.r,n=Mn.g,i=Mn.b;return e!==Qt?`color(${e} ${t.toFixed(3)} ${n.toFixed(3)} ${i.toFixed(3)})`:`rgb(${Math.round(255*t)},${Math.round(255*n)},${Math.round(255*i)})`}offsetHSL(e,t,n){return this.getHSL(fr),this.setHSL(fr.h+e,fr.s+t,fr.l+n)}add(e){return this.r+=e.r,this.g+=e.g,this.b+=e.b,this}addColors(e,t){return this.r=e.r+t.r,this.g=e.g+t.g,this.b=e.b+t.b,this}addScalar(e){return this.r+=e,this.g+=e,this.b+=e,this}sub(e){return this.r=Math.max(0,this.r-e.r),this.g=Math.max(0,this.g-e.g),this.b=Math.max(0,this.b-e.b),this}multiply(e){return this.r*=e.r,this.g*=e.g,this.b*=e.b,this}multiplyScalar(e){return this.r*=e,this.g*=e,this.b*=e,this}lerp(e,t){return this.r+=(e.r-this.r)*t,this.g+=(e.g-this.g)*t,this.b+=(e.b-this.b)*t,this}lerpColors(e,t,n){return this.r=e.r+(t.r-e.r)*n,this.g=e.g+(t.g-e.g)*n,this.b=e.b+(t.b-e.b)*n,this}lerpHSL(e,t){this.getHSL(fr),e.getHSL(Yo);let n=Oa(fr.h,Yo.h,t),i=Oa(fr.s,Yo.s,t),s=Oa(fr.l,Yo.l,t);return this.setHSL(n,i,s),this}setFromVector3(e){return this.r=e.x,this.g=e.y,this.b=e.z,this}applyMatrix3(e){let t=this.r,n=this.g,i=this.b,s=e.elements;return this.r=s[0]*t+s[3]*n+s[6]*i,this.g=s[1]*t+s[4]*n+s[7]*i,this.b=s[2]*t+s[5]*n+s[8]*i,this}equals(e){return e.r===this.r&&e.g===this.g&&e.b===this.b}fromArray(e,t=0){return this.r=e[t],this.g=e[t+1],this.b=e[t+2],this}toArray(e=[],t=0){return e[t]=this.r,e[t+1]=this.g,e[t+2]=this.b,e}fromBufferAttribute(e,t){return this.r=e.getX(t),this.g=e.getY(t),this.b=e.getZ(t),this}toJSON(){return this.getHex()}*[Symbol.iterator](){yield this.r,yield this.g,yield this.b}},Mn=new ke;ke.NAMES=Cf;var Va=class r{constructor(e,t=1,n=1e3){this.isFog=!0,this.name="",this.color=new ke(e),this.near=t,this.far=n}clone(){return new r(this.color,this.near,this.far)}toJSON(){return{type:"Fog",name:this.name,color:this.color.getHex(),near:this.near,far:this.far}}},Wa=class extends Jt{constructor(){super(),this.isScene=!0,this.type="Scene",this.background=null,this.environment=null,this.fog=null,this.backgroundBlurriness=0,this.backgroundIntensity=1,this.backgroundRotation=new Zn,this.environmentIntensity=1,this.environmentRotation=new Zn,this.overrideMaterial=null,typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}copy(e,t){return super.copy(e,t),e.background!==null&&(this.background=e.background.clone()),e.environment!==null&&(this.environment=e.environment.clone()),e.fog!==null&&(this.fog=e.fog.clone()),this.backgroundBlurriness=e.backgroundBlurriness,this.backgroundIntensity=e.backgroundIntensity,this.backgroundRotation.copy(e.backgroundRotation),this.environmentIntensity=e.environmentIntensity,this.environmentRotation.copy(e.environmentRotation),e.overrideMaterial!==null&&(this.overrideMaterial=e.overrideMaterial.clone()),this.matrixAutoUpdate=e.matrixAutoUpdate,this}toJSON(e){let t=super.toJSON(e);return this.fog!==null&&(t.object.fog=this.fog.toJSON()),this.backgroundBlurriness>0&&(t.object.backgroundBlurriness=this.backgroundBlurriness),this.backgroundIntensity!==1&&(t.object.backgroundIntensity=this.backgroundIntensity),t.object.backgroundRotation=this.backgroundRotation.toArray(),this.environmentIntensity!==1&&(t.object.environmentIntensity=this.environmentIntensity),t.object.environmentRotation=this.environmentRotation.toArray(),t}},xi=new U,qi=new U,vh=new U,Yi=new U,ys=new U,xs=new U,mp=new U,yh=new U,xh=new U,Mh=new U,bh=new Ft,Sh=new Ft,Th=new Ft,Ki=class r{constructor(e=new U,t=new U,n=new U){this.a=e,this.b=t,this.c=n}static getNormal(e,t,n,i){i.subVectors(n,t),xi.subVectors(e,t),i.cross(xi);let s=i.lengthSq();return s>0?i.multiplyScalar(1/Math.sqrt(s)):i.set(0,0,0)}static getBarycoord(e,t,n,i,s){xi.subVectors(i,t),qi.subVectors(n,t),vh.subVectors(e,t);let a=xi.dot(xi),o=xi.dot(qi),c=xi.dot(vh),l=qi.dot(qi),d=qi.dot(vh),p=a*l-o*o;if(p===0)return s.set(0,0,0),null;let f=1/p,m=(l*c-o*d)*f,v=(a*d-o*c)*f;return s.set(1-m-v,v,m)}static containsPoint(e,t,n,i){return this.getBarycoord(e,t,n,i,Yi)!==null&&Yi.x>=0&&Yi.y>=0&&Yi.x+Yi.y<=1}static getInterpolation(e,t,n,i,s,a,o,c){return this.getBarycoord(e,t,n,i,Yi)===null?(c.x=0,c.y=0,"z"in c&&(c.z=0),"w"in c&&(c.w=0),null):(c.setScalar(0),c.addScaledVector(s,Yi.x),c.addScaledVector(a,Yi.y),c.addScaledVector(o,Yi.z),c)}static getInterpolatedAttribute(e,t,n,i,s,a){return bh.setScalar(0),Sh.setScalar(0),Th.setScalar(0),bh.fromBufferAttribute(e,t),Sh.fromBufferAttribute(e,n),Th.fromBufferAttribute(e,i),a.setScalar(0),a.addScaledVector(bh,s.x),a.addScaledVector(Sh,s.y),a.addScaledVector(Th,s.z),a}static isFrontFacing(e,t,n,i){return xi.subVectors(n,t),qi.subVectors(e,t),xi.cross(qi).dot(i)<0}set(e,t,n){return this.a.copy(e),this.b.copy(t),this.c.copy(n),this}setFromPointsAndIndices(e,t,n,i){return this.a.copy(e[t]),this.b.copy(e[n]),this.c.copy(e[i]),this}setFromAttributeAndIndices(e,t,n,i){return this.a.fromBufferAttribute(e,t),this.b.fromBufferAttribute(e,n),this.c.fromBufferAttribute(e,i),this}clone(){return new this.constructor().copy(this)}copy(e){return this.a.copy(e.a),this.b.copy(e.b),this.c.copy(e.c),this}getArea(){return xi.subVectors(this.c,this.b),qi.subVectors(this.a,this.b),.5*xi.cross(qi).length()}getMidpoint(e){return e.addVectors(this.a,this.b).add(this.c).multiplyScalar(1/3)}getNormal(e){return r.getNormal(this.a,this.b,this.c,e)}getPlane(e){return e.setFromCoplanarPoints(this.a,this.b,this.c)}getBarycoord(e,t){return r.getBarycoord(e,this.a,this.b,this.c,t)}getInterpolation(e,t,n,i,s){return r.getInterpolation(e,this.a,this.b,this.c,t,n,i,s)}containsPoint(e){return r.containsPoint(e,this.a,this.b,this.c)}isFrontFacing(e){return r.isFrontFacing(this.a,this.b,this.c,e)}intersectsBox(e){return e.intersectsTriangle(this)}closestPointToPoint(e,t){let n=this.a,i=this.b,s=this.c,a,o;ys.subVectors(i,n),xs.subVectors(s,n),yh.subVectors(e,n);let c=ys.dot(yh),l=xs.dot(yh);if(c<=0&&l<=0)return t.copy(n);xh.subVectors(e,i);let d=ys.dot(xh),p=xs.dot(xh);if(d>=0&&p<=d)return t.copy(i);let f=c*p-d*l;if(f<=0&&c>=0&&d<=0)return a=c/(c-d),t.copy(n).addScaledVector(ys,a);Mh.subVectors(e,s);let m=ys.dot(Mh),v=xs.dot(Mh);if(v>=0&&m<=v)return t.copy(s);let g=m*l-c*v;if(g<=0&&l>=0&&v<=0)return o=l/(l-v),t.copy(n).addScaledVector(xs,o);let u=d*v-m*p;if(u<=0&&p-d>=0&&m-v>=0)return mp.subVectors(s,i),o=(p-d)/(p-d+(m-v)),t.copy(i).addScaledVector(mp,o);let y=1/(u+g+f);return a=g*y,o=f*y,t.copy(n).addScaledVector(ys,a).addScaledVector(xs,o)}equals(e){return e.a.equals(this.a)&&e.b.equals(this.b)&&e.c.equals(this.c)}},un=class{constructor(e=new U(1/0,1/0,1/0),t=new U(-1/0,-1/0,-1/0)){this.isBox3=!0,this.min=e,this.max=t}set(e,t){return this.min.copy(e),this.max.copy(t),this}setFromArray(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t+=3)this.expandByPoint(Mi.fromArray(e,t));return this}setFromBufferAttribute(e){this.makeEmpty();for(let t=0,n=e.count;t<n;t++)this.expandByPoint(Mi.fromBufferAttribute(e,t));return this}setFromPoints(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t++)this.expandByPoint(e[t]);return this}setFromCenterAndSize(e,t){let n=Mi.copy(t).multiplyScalar(.5);return this.min.copy(e).sub(n),this.max.copy(e).add(n),this}setFromObject(e,t=!1){return this.makeEmpty(),this.expandByObject(e,t)}clone(){return new this.constructor().copy(this)}copy(e){return this.min.copy(e.min),this.max.copy(e.max),this}makeEmpty(){return this.min.x=this.min.y=this.min.z=1/0,this.max.x=this.max.y=this.max.z=-1/0,this}isEmpty(){return this.max.x<this.min.x||this.max.y<this.min.y||this.max.z<this.min.z}getCenter(e){return this.isEmpty()?e.set(0,0,0):e.addVectors(this.min,this.max).multiplyScalar(.5)}getSize(e){return this.isEmpty()?e.set(0,0,0):e.subVectors(this.max,this.min)}expandByPoint(e){return this.min.min(e),this.max.max(e),this}expandByVector(e){return this.min.sub(e),this.max.add(e),this}expandByScalar(e){return this.min.addScalar(-e),this.max.addScalar(e),this}expandByObject(e,t=!1){e.updateWorldMatrix(!1,!1);let n=e.geometry;if(n!==void 0){let s=n.getAttribute("position");if(t===!0&&s!==void 0&&e.isInstancedMesh!==!0)for(let a=0,o=s.count;a<o;a++)e.isMesh===!0?e.getVertexPosition(a,Mi):Mi.fromBufferAttribute(s,a),Mi.applyMatrix4(e.matrixWorld),this.expandByPoint(Mi);else e.boundingBox!==void 0?(e.boundingBox===null&&e.computeBoundingBox(),Zo.copy(e.boundingBox)):(n.boundingBox===null&&n.computeBoundingBox(),Zo.copy(n.boundingBox)),Zo.applyMatrix4(e.matrixWorld),this.union(Zo)}let i=e.children;for(let s=0,a=i.length;s<a;s++)this.expandByObject(i[s],t);return this}containsPoint(e){return e.x>=this.min.x&&e.x<=this.max.x&&e.y>=this.min.y&&e.y<=this.max.y&&e.z>=this.min.z&&e.z<=this.max.z}containsBox(e){return this.min.x<=e.min.x&&e.max.x<=this.max.x&&this.min.y<=e.min.y&&e.max.y<=this.max.y&&this.min.z<=e.min.z&&e.max.z<=this.max.z}getParameter(e,t){return t.set((e.x-this.min.x)/(this.max.x-this.min.x),(e.y-this.min.y)/(this.max.y-this.min.y),(e.z-this.min.z)/(this.max.z-this.min.z))}intersectsBox(e){return e.max.x>=this.min.x&&e.min.x<=this.max.x&&e.max.y>=this.min.y&&e.min.y<=this.max.y&&e.max.z>=this.min.z&&e.min.z<=this.max.z}intersectsSphere(e){return this.clampPoint(e.center,Mi),Mi.distanceToSquared(e.center)<=e.radius*e.radius}intersectsPlane(e){let t,n;return e.normal.x>0?(t=e.normal.x*this.min.x,n=e.normal.x*this.max.x):(t=e.normal.x*this.max.x,n=e.normal.x*this.min.x),e.normal.y>0?(t+=e.normal.y*this.min.y,n+=e.normal.y*this.max.y):(t+=e.normal.y*this.max.y,n+=e.normal.y*this.min.y),e.normal.z>0?(t+=e.normal.z*this.min.z,n+=e.normal.z*this.max.z):(t+=e.normal.z*this.max.z,n+=e.normal.z*this.min.z),t<=-e.constant&&n>=-e.constant}intersectsTriangle(e){if(this.isEmpty())return!1;this.getCenter(Ra),Jo.subVectors(this.max,Ra),Ms.subVectors(e.a,Ra),bs.subVectors(e.b,Ra),Ss.subVectors(e.c,Ra),mr.subVectors(bs,Ms),gr.subVectors(Ss,bs),Or.subVectors(Ms,Ss);let t=[0,-mr.z,mr.y,0,-gr.z,gr.y,0,-Or.z,Or.y,mr.z,0,-mr.x,gr.z,0,-gr.x,Or.z,0,-Or.x,-mr.y,mr.x,0,-gr.y,gr.x,0,-Or.y,Or.x,0];return!!Eh(t,Ms,bs,Ss,Jo)&&(t=[1,0,0,0,1,0,0,0,1],!!Eh(t,Ms,bs,Ss,Jo)&&(Ko.crossVectors(mr,gr),t=[Ko.x,Ko.y,Ko.z],Eh(t,Ms,bs,Ss,Jo)))}clampPoint(e,t){return t.copy(e).clamp(this.min,this.max)}distanceToPoint(e){return this.clampPoint(e,Mi).distanceTo(e)}getBoundingSphere(e){return this.isEmpty()?e.makeEmpty():(this.getCenter(e.center),e.radius=.5*this.getSize(Mi).length()),e}intersect(e){return this.min.max(e.min),this.max.min(e.max),this.isEmpty()&&this.makeEmpty(),this}union(e){return this.min.min(e.min),this.max.max(e.max),this}applyMatrix4(e){return this.isEmpty()||(Zi[0].set(this.min.x,this.min.y,this.min.z).applyMatrix4(e),Zi[1].set(this.min.x,this.min.y,this.max.z).applyMatrix4(e),Zi[2].set(this.min.x,this.max.y,this.min.z).applyMatrix4(e),Zi[3].set(this.min.x,this.max.y,this.max.z).applyMatrix4(e),Zi[4].set(this.max.x,this.min.y,this.min.z).applyMatrix4(e),Zi[5].set(this.max.x,this.min.y,this.max.z).applyMatrix4(e),Zi[6].set(this.max.x,this.max.y,this.min.z).applyMatrix4(e),Zi[7].set(this.max.x,this.max.y,this.max.z).applyMatrix4(e),this.setFromPoints(Zi)),this}translate(e){return this.min.add(e),this.max.add(e),this}equals(e){return e.min.equals(this.min)&&e.max.equals(this.max)}toJSON(){return{min:this.min.toArray(),max:this.max.toArray()}}fromJSON(e){return this.min.fromArray(e.min),this.max.fromArray(e.max),this}},Zi=[new U,new U,new U,new U,new U,new U,new U,new U],Mi=new U,Zo=new un,Ms=new U,bs=new U,Ss=new U,mr=new U,gr=new U,Or=new U,Ra=new U,Jo=new U,Ko=new U,Fr=new U;function Eh(r,e,t,n,i){for(let s=0,a=r.length-3;s<=a;s+=3){Fr.fromArray(r,s);let o=i.x*Math.abs(Fr.x)+i.y*Math.abs(Fr.y)+i.z*Math.abs(Fr.z),c=e.dot(Fr),l=t.dot(Fr),d=n.dot(Fr);if(Math.max(-Math.max(c,l,d),Math.min(c,l,d))>o)return!1}return!0}var v1=Km();function Km(){let r=new ArrayBuffer(4),e=new Float32Array(r),t=new Uint32Array(r),n=new Uint32Array(512),i=new Uint32Array(512);for(let c=0;c<256;++c){let l=c-127;l<-27?(n[c]=0,n[256|c]=32768,i[c]=24,i[256|c]=24):l<-14?(n[c]=1024>>-l-14,n[256|c]=1024>>-l-14|32768,i[c]=-l-1,i[256|c]=-l-1):l<=15?(n[c]=l+15<<10,n[256|c]=l+15<<10|32768,i[c]=13,i[256|c]=13):l<128?(n[c]=31744,n[256|c]=64512,i[c]=24,i[256|c]=24):(n[c]=31744,n[256|c]=64512,i[c]=13,i[256|c]=13)}let s=new Uint32Array(2048),a=new Uint32Array(64),o=new Uint32Array(64);for(let c=1;c<1024;++c){let l=c<<13,d=0;for(;!(8388608&l);)l<<=1,d-=8388608;l&=-8388609,d+=947912704,s[c]=l|d}for(let c=1024;c<2048;++c)s[c]=939524096+(c-1024<<13);for(let c=1;c<31;++c)a[c]=c<<23;a[31]=1199570944,a[32]=2147483648;for(let c=33;c<63;++c)a[c]=2147483648+(c-32<<23);a[63]=3347054592;for(let c=1;c<64;++c)c!==32&&(o[c]=1024);return{floatView:e,uint32View:t,baseTable:n,shiftTable:i,mantissaTable:s,exponentTable:a,offsetTable:o}}var $t=new U,$o=new Re,$m=0,hn=class{constructor(e,t,n=!1){if(Array.isArray(e))throw new TypeError("THREE.BufferAttribute: array should be a Typed Array.");this.isBufferAttribute=!0,Object.defineProperty(this,"id",{value:$m++}),this.name="",this.array=e,this.itemSize=t,this.count=e!==void 0?e.length/t:0,this.normalized=n,this.usage=Wh,this.updateRanges=[],this.gpuType=ui,this.version=0}onUploadCallback(){}set needsUpdate(e){e===!0&&this.version++}setUsage(e){return this.usage=e,this}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}copy(e){return this.name=e.name,this.array=new e.array.constructor(e.array),this.itemSize=e.itemSize,this.count=e.count,this.normalized=e.normalized,this.usage=e.usage,this.gpuType=e.gpuType,this}copyAt(e,t,n){e*=this.itemSize,n*=t.itemSize;for(let i=0,s=this.itemSize;i<s;i++)this.array[e+i]=t.array[n+i];return this}copyArray(e){return this.array.set(e),this}applyMatrix3(e){if(this.itemSize===2)for(let t=0,n=this.count;t<n;t++)$o.fromBufferAttribute(this,t),$o.applyMatrix3(e),this.setXY(t,$o.x,$o.y);else if(this.itemSize===3)for(let t=0,n=this.count;t<n;t++)$t.fromBufferAttribute(this,t),$t.applyMatrix3(e),this.setXYZ(t,$t.x,$t.y,$t.z);return this}applyMatrix4(e){for(let t=0,n=this.count;t<n;t++)$t.fromBufferAttribute(this,t),$t.applyMatrix4(e),this.setXYZ(t,$t.x,$t.y,$t.z);return this}applyNormalMatrix(e){for(let t=0,n=this.count;t<n;t++)$t.fromBufferAttribute(this,t),$t.applyNormalMatrix(e),this.setXYZ(t,$t.x,$t.y,$t.z);return this}transformDirection(e){for(let t=0,n=this.count;t<n;t++)$t.fromBufferAttribute(this,t),$t.transformDirection(e),this.setXYZ(t,$t.x,$t.y,$t.z);return this}set(e,t=0){return this.array.set(e,t),this}getComponent(e,t){let n=this.array[e*this.itemSize+t];return this.normalized&&(n=Cs(n,this.array)),n}setComponent(e,t,n){return this.normalized&&(n=Pn(n,this.array)),this.array[e*this.itemSize+t]=n,this}getX(e){let t=this.array[e*this.itemSize];return this.normalized&&(t=Cs(t,this.array)),t}setX(e,t){return this.normalized&&(t=Pn(t,this.array)),this.array[e*this.itemSize]=t,this}getY(e){let t=this.array[e*this.itemSize+1];return this.normalized&&(t=Cs(t,this.array)),t}setY(e,t){return this.normalized&&(t=Pn(t,this.array)),this.array[e*this.itemSize+1]=t,this}getZ(e){let t=this.array[e*this.itemSize+2];return this.normalized&&(t=Cs(t,this.array)),t}setZ(e,t){return this.normalized&&(t=Pn(t,this.array)),this.array[e*this.itemSize+2]=t,this}getW(e){let t=this.array[e*this.itemSize+3];return this.normalized&&(t=Cs(t,this.array)),t}setW(e,t){return this.normalized&&(t=Pn(t,this.array)),this.array[e*this.itemSize+3]=t,this}setXY(e,t,n){return e*=this.itemSize,this.normalized&&(t=Pn(t,this.array),n=Pn(n,this.array)),this.array[e+0]=t,this.array[e+1]=n,this}setXYZ(e,t,n,i){return e*=this.itemSize,this.normalized&&(t=Pn(t,this.array),n=Pn(n,this.array),i=Pn(i,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this}setXYZW(e,t,n,i,s){return e*=this.itemSize,this.normalized&&(t=Pn(t,this.array),n=Pn(n,this.array),i=Pn(i,this.array),s=Pn(s,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this.array[e+3]=s,this}onUpload(e){return this.onUploadCallback=e,this}clone(){return new this.constructor(this.array,this.itemSize).copy(this)}toJSON(){let e={itemSize:this.itemSize,type:this.array.constructor.name,array:Array.from(this.array),normalized:this.normalized};return this.name!==""&&(e.name=this.name),this.usage!==Wh&&(e.usage=this.usage),e}};var ja=class extends hn{constructor(e,t,n){super(new Uint16Array(e),t,n)}};var Xa=class extends hn{constructor(e,t,n){super(new Uint32Array(e),t,n)}};var et=class extends hn{constructor(e,t,n){super(new Float32Array(e),t,n)}},Qm=new un,Pa=new U,wh=new U,ci=class{constructor(e=new U,t=-1){this.isSphere=!0,this.center=e,this.radius=t}set(e,t){return this.center.copy(e),this.radius=t,this}setFromPoints(e,t){let n=this.center;t!==void 0?n.copy(t):Qm.setFromPoints(e).getCenter(n);let i=0;for(let s=0,a=e.length;s<a;s++)i=Math.max(i,n.distanceToSquared(e[s]));return this.radius=Math.sqrt(i),this}copy(e){return this.center.copy(e.center),this.radius=e.radius,this}isEmpty(){return this.radius<0}makeEmpty(){return this.center.set(0,0,0),this.radius=-1,this}containsPoint(e){return e.distanceToSquared(this.center)<=this.radius*this.radius}distanceToPoint(e){return e.distanceTo(this.center)-this.radius}intersectsSphere(e){let t=this.radius+e.radius;return e.center.distanceToSquared(this.center)<=t*t}intersectsBox(e){return e.intersectsSphere(this)}intersectsPlane(e){return Math.abs(e.distanceToPoint(this.center))<=this.radius}clampPoint(e,t){let n=this.center.distanceToSquared(e);return t.copy(e),n>this.radius*this.radius&&(t.sub(this.center).normalize(),t.multiplyScalar(this.radius).add(this.center)),t}getBoundingBox(e){return this.isEmpty()?(e.makeEmpty(),e):(e.set(this.center,this.center),e.expandByScalar(this.radius),e)}applyMatrix4(e){return this.center.applyMatrix4(e),this.radius=this.radius*e.getMaxScaleOnAxis(),this}translate(e){return this.center.add(e),this}expandByPoint(e){if(this.isEmpty())return this.center.copy(e),this.radius=0,this;Pa.subVectors(e,this.center);let t=Pa.lengthSq();if(t>this.radius*this.radius){let n=Math.sqrt(t),i=.5*(n-this.radius);this.center.addScaledVector(Pa,i/n),this.radius+=i}return this}union(e){return e.isEmpty()?this:this.isEmpty()?(this.copy(e),this):(this.center.equals(e.center)===!0?this.radius=Math.max(this.radius,e.radius):(wh.subVectors(e.center,this.center).setLength(e.radius),this.expandByPoint(Pa.copy(e.center).add(wh)),this.expandByPoint(Pa.copy(e.center).sub(wh))),this)}equals(e){return e.center.equals(this.center)&&e.radius===this.radius}clone(){return new this.constructor().copy(this)}toJSON(){return{radius:this.radius,center:this.center.toArray()}}fromJSON(e){return this.radius=e.radius,this.center.fromArray(e.center),this}},e0=0,oi=new lt,Ah=new Jt,Ts=new U,Xn=new un,Ia=new un,an=new U,Et=class r extends Li{constructor(){super(),this.isBufferGeometry=!0,Object.defineProperty(this,"id",{value:e0++}),this.uuid=$r(),this.name="",this.type="BufferGeometry",this.index=null,this.indirect=null,this.indirectOffset=0,this.attributes={},this.morphAttributes={},this.morphTargetsRelative=!1,this.groups=[],this.boundingBox=null,this.boundingSphere=null,this.drawRange={start:0,count:1/0},this.userData={}}getIndex(){return this.index}setIndex(e){return Array.isArray(e)?this.index=new(function(t){for(let n=t.length-1;n>=0;--n)if(t[n]>=65535)return!0;return!1}(e)?Xa:ja)(e,1):this.index=e,this}setIndirect(e,t=0){return this.indirect=e,this.indirectOffset=t,this}getIndirect(){return this.indirect}getAttribute(e){return this.attributes[e]}setAttribute(e,t){return this.attributes[e]=t,this}deleteAttribute(e){return delete this.attributes[e],this}hasAttribute(e){return this.attributes[e]!==void 0}addGroup(e,t,n=0){this.groups.push({start:e,count:t,materialIndex:n})}clearGroups(){this.groups=[]}setDrawRange(e,t){this.drawRange.start=e,this.drawRange.count=t}applyMatrix4(e){let t=this.attributes.position;t!==void 0&&(t.applyMatrix4(e),t.needsUpdate=!0);let n=this.attributes.normal;if(n!==void 0){let s=new pt().getNormalMatrix(e);n.applyNormalMatrix(s),n.needsUpdate=!0}let i=this.attributes.tangent;return i!==void 0&&(i.transformDirection(e),i.needsUpdate=!0),this.boundingBox!==null&&this.computeBoundingBox(),this.boundingSphere!==null&&this.computeBoundingSphere(),this}applyQuaternion(e){return oi.makeRotationFromQuaternion(e),this.applyMatrix4(oi),this}rotateX(e){return oi.makeRotationX(e),this.applyMatrix4(oi),this}rotateY(e){return oi.makeRotationY(e),this.applyMatrix4(oi),this}rotateZ(e){return oi.makeRotationZ(e),this.applyMatrix4(oi),this}translate(e,t,n){return oi.makeTranslation(e,t,n),this.applyMatrix4(oi),this}scale(e,t,n){return oi.makeScale(e,t,n),this.applyMatrix4(oi),this}lookAt(e){return Ah.lookAt(e),Ah.updateMatrix(),this.applyMatrix4(Ah.matrix),this}center(){return this.computeBoundingBox(),this.boundingBox.getCenter(Ts).negate(),this.translate(Ts.x,Ts.y,Ts.z),this}setFromPoints(e){let t=this.getAttribute("position");if(t===void 0){let n=[];for(let i=0,s=e.length;i<s;i++){let a=e[i];n.push(a.x,a.y,a.z||0)}this.setAttribute("position",new et(n,3))}else{let n=Math.min(e.length,t.count);for(let i=0;i<n;i++){let s=e[i];t.setXYZ(i,s.x,s.y,s.z||0)}e.length>t.count&&nt("BufferGeometry: Buffer size too small for points data. Use .dispose() and create a new geometry."),t.needsUpdate=!0}return this}computeBoundingBox(){this.boundingBox===null&&(this.boundingBox=new un);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return ot("BufferGeometry.computeBoundingBox(): GLBufferAttribute requires a manual bounding box.",this),void this.boundingBox.set(new U(-1/0,-1/0,-1/0),new U(1/0,1/0,1/0));if(e!==void 0){if(this.boundingBox.setFromBufferAttribute(e),t)for(let n=0,i=t.length;n<i;n++){let s=t[n];Xn.setFromBufferAttribute(s),this.morphTargetsRelative?(an.addVectors(this.boundingBox.min,Xn.min),this.boundingBox.expandByPoint(an),an.addVectors(this.boundingBox.max,Xn.max),this.boundingBox.expandByPoint(an)):(this.boundingBox.expandByPoint(Xn.min),this.boundingBox.expandByPoint(Xn.max))}}else this.boundingBox.makeEmpty();(isNaN(this.boundingBox.min.x)||isNaN(this.boundingBox.min.y)||isNaN(this.boundingBox.min.z))&&ot('BufferGeometry.computeBoundingBox(): Computed min/max have NaN values. The "position" attribute is likely to have NaN values.',this)}computeBoundingSphere(){this.boundingSphere===null&&(this.boundingSphere=new ci);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return ot("BufferGeometry.computeBoundingSphere(): GLBufferAttribute requires a manual bounding sphere.",this),void this.boundingSphere.set(new U,1/0);if(e){let n=this.boundingSphere.center;if(Xn.setFromBufferAttribute(e),t)for(let s=0,a=t.length;s<a;s++){let o=t[s];Ia.setFromBufferAttribute(o),this.morphTargetsRelative?(an.addVectors(Xn.min,Ia.min),Xn.expandByPoint(an),an.addVectors(Xn.max,Ia.max),Xn.expandByPoint(an)):(Xn.expandByPoint(Ia.min),Xn.expandByPoint(Ia.max))}Xn.getCenter(n);let i=0;for(let s=0,a=e.count;s<a;s++)an.fromBufferAttribute(e,s),i=Math.max(i,n.distanceToSquared(an));if(t)for(let s=0,a=t.length;s<a;s++){let o=t[s],c=this.morphTargetsRelative;for(let l=0,d=o.count;l<d;l++)an.fromBufferAttribute(o,l),c&&(Ts.fromBufferAttribute(e,l),an.add(Ts)),i=Math.max(i,n.distanceToSquared(an))}this.boundingSphere.radius=Math.sqrt(i),isNaN(this.boundingSphere.radius)&&ot('BufferGeometry.computeBoundingSphere(): Computed radius is NaN. The "position" attribute is likely to have NaN values.',this)}}computeTangents(){let e=this.index,t=this.attributes;if(e===null||t.position===void 0||t.normal===void 0||t.uv===void 0)return void ot("BufferGeometry: .computeTangents() failed. Missing required attributes (index, position, normal or uv)");let n=t.position,i=t.normal,s=t.uv;this.hasAttribute("tangent")===!1&&this.setAttribute("tangent",new hn(new Float32Array(4*n.count),4));let a=this.getAttribute("tangent"),o=[],c=[];for(let Y=0;Y<n.count;Y++)o[Y]=new U,c[Y]=new U;let l=new U,d=new U,p=new U,f=new Re,m=new Re,v=new Re,g=new U,u=new U;function y(Y,z,se){l.fromBufferAttribute(n,Y),d.fromBufferAttribute(n,z),p.fromBufferAttribute(n,se),f.fromBufferAttribute(s,Y),m.fromBufferAttribute(s,z),v.fromBufferAttribute(s,se),d.sub(l),p.sub(l),m.sub(f),v.sub(f);let ae=1/(m.x*v.y-v.x*m.y);isFinite(ae)&&(g.copy(d).multiplyScalar(v.y).addScaledVector(p,-m.y).multiplyScalar(ae),u.copy(p).multiplyScalar(m.x).addScaledVector(d,-v.x).multiplyScalar(ae),o[Y].add(g),o[z].add(g),o[se].add(g),c[Y].add(u),c[z].add(u),c[se].add(u))}let x=this.groups;x.length===0&&(x=[{start:0,count:e.count}]);for(let Y=0,z=x.length;Y<z;++Y){let se=x[Y],ae=se.start;for(let ee=ae,re=ae+se.count;ee<re;ee+=3)y(e.getX(ee+0),e.getX(ee+1),e.getX(ee+2))}let T=new U,w=new U,P=new U,I=new U;function W(Y){P.fromBufferAttribute(i,Y),I.copy(P);let z=o[Y];T.copy(z),T.sub(P.multiplyScalar(P.dot(z))).normalize(),w.crossVectors(I,z);let se=w.dot(c[Y])<0?-1:1;a.setXYZW(Y,T.x,T.y,T.z,se)}for(let Y=0,z=x.length;Y<z;++Y){let se=x[Y],ae=se.start;for(let ee=ae,re=ae+se.count;ee<re;ee+=3)W(e.getX(ee+0)),W(e.getX(ee+1)),W(e.getX(ee+2))}}computeVertexNormals(){let e=this.index,t=this.getAttribute("position");if(t!==void 0){let n=this.getAttribute("normal");if(n===void 0)n=new hn(new Float32Array(3*t.count),3),this.setAttribute("normal",n);else for(let f=0,m=n.count;f<m;f++)n.setXYZ(f,0,0,0);let i=new U,s=new U,a=new U,o=new U,c=new U,l=new U,d=new U,p=new U;if(e)for(let f=0,m=e.count;f<m;f+=3){let v=e.getX(f+0),g=e.getX(f+1),u=e.getX(f+2);i.fromBufferAttribute(t,v),s.fromBufferAttribute(t,g),a.fromBufferAttribute(t,u),d.subVectors(a,s),p.subVectors(i,s),d.cross(p),o.fromBufferAttribute(n,v),c.fromBufferAttribute(n,g),l.fromBufferAttribute(n,u),o.add(d),c.add(d),l.add(d),n.setXYZ(v,o.x,o.y,o.z),n.setXYZ(g,c.x,c.y,c.z),n.setXYZ(u,l.x,l.y,l.z)}else for(let f=0,m=t.count;f<m;f+=3)i.fromBufferAttribute(t,f+0),s.fromBufferAttribute(t,f+1),a.fromBufferAttribute(t,f+2),d.subVectors(a,s),p.subVectors(i,s),d.cross(p),n.setXYZ(f+0,d.x,d.y,d.z),n.setXYZ(f+1,d.x,d.y,d.z),n.setXYZ(f+2,d.x,d.y,d.z);this.normalizeNormals(),n.needsUpdate=!0}}normalizeNormals(){let e=this.attributes.normal;for(let t=0,n=e.count;t<n;t++)an.fromBufferAttribute(e,t),an.normalize(),e.setXYZ(t,an.x,an.y,an.z)}toNonIndexed(){function e(o,c){let l=o.array,d=o.itemSize,p=o.normalized,f=new l.constructor(c.length*d),m=0,v=0;for(let g=0,u=c.length;g<u;g++){m=o.isInterleavedBufferAttribute?c[g]*o.data.stride+o.offset:c[g]*d;for(let y=0;y<d;y++)f[v++]=l[m++]}return new hn(f,d,p)}if(this.index===null)return nt("BufferGeometry.toNonIndexed(): BufferGeometry is already non-indexed."),this;let t=new r,n=this.index.array,i=this.attributes;for(let o in i){let c=e(i[o],n);t.setAttribute(o,c)}let s=this.morphAttributes;for(let o in s){let c=[],l=s[o];for(let d=0,p=l.length;d<p;d++){let f=e(l[d],n);c.push(f)}t.morphAttributes[o]=c}t.morphTargetsRelative=this.morphTargetsRelative;let a=this.groups;for(let o=0,c=a.length;o<c;o++){let l=a[o];t.addGroup(l.start,l.count,l.materialIndex)}return t}toJSON(){let e={metadata:{version:4.7,type:"BufferGeometry",generator:"BufferGeometry.toJSON"}};if(e.uuid=this.uuid,e.type=this.type,this.name!==""&&(e.name=this.name),Object.keys(this.userData).length>0&&(e.userData=this.userData),this.parameters!==void 0){let c=this.parameters;for(let l in c)c[l]!==void 0&&(e[l]=c[l]);return e}e.data={attributes:{}};let t=this.index;t!==null&&(e.data.index={type:t.array.constructor.name,array:Array.prototype.slice.call(t.array)});let n=this.attributes;for(let c in n){let l=n[c];e.data.attributes[c]=l.toJSON(e.data)}let i={},s=!1;for(let c in this.morphAttributes){let l=this.morphAttributes[c],d=[];for(let p=0,f=l.length;p<f;p++){let m=l[p];d.push(m.toJSON(e.data))}d.length>0&&(i[c]=d,s=!0)}s&&(e.data.morphAttributes=i,e.data.morphTargetsRelative=this.morphTargetsRelative);let a=this.groups;a.length>0&&(e.data.groups=JSON.parse(JSON.stringify(a)));let o=this.boundingSphere;return o!==null&&(e.data.boundingSphere=o.toJSON()),e}clone(){return new this.constructor().copy(this)}copy(e){this.index=null,this.attributes={},this.morphAttributes={},this.groups=[],this.boundingBox=null,this.boundingSphere=null;let t={};this.name=e.name;let n=e.index;n!==null&&this.setIndex(n.clone());let i=e.attributes;for(let l in i){let d=i[l];this.setAttribute(l,d.clone(t))}let s=e.morphAttributes;for(let l in s){let d=[],p=s[l];for(let f=0,m=p.length;f<m;f++)d.push(p[f].clone(t));this.morphAttributes[l]=d}this.morphTargetsRelative=e.morphTargetsRelative;let a=e.groups;for(let l=0,d=a.length;l<d;l++){let p=a[l];this.addGroup(p.start,p.count,p.materialIndex)}let o=e.boundingBox;o!==null&&(this.boundingBox=o.clone());let c=e.boundingSphere;return c!==null&&(this.boundingSphere=c.clone()),this.drawRange.start=e.drawRange.start,this.drawRange.count=e.drawRange.count,this.userData=e.userData,this}dispose(){this.dispatchEvent({type:"dispose"})}};var y1=new U;var t0=0,Di=class extends Li{constructor(){super(),this.isMaterial=!0,Object.defineProperty(this,"id",{value:t0++}),this.uuid=$r(),this.name="",this.type="Material",this.blending=1,this.side=0,this.vertexColors=!1,this.opacity=1,this.transparent=!1,this.alphaHash=!1,this.blendSrc=204,this.blendDst=205,this.blendEquation=100,this.blendSrcAlpha=null,this.blendDstAlpha=null,this.blendEquationAlpha=null,this.blendColor=new ke(0,0,0),this.blendAlpha=0,this.depthFunc=3,this.depthTest=!0,this.depthWrite=!0,this.stencilWriteMask=255,this.stencilFunc=519,this.stencilRef=0,this.stencilFuncMask=255,this.stencilFail=kr,this.stencilZFail=kr,this.stencilZPass=kr,this.stencilWrite=!1,this.clippingPlanes=null,this.clipIntersection=!1,this.clipShadows=!1,this.shadowSide=null,this.colorWrite=!0,this.precision=null,this.polygonOffset=!1,this.polygonOffsetFactor=0,this.polygonOffsetUnits=0,this.dithering=!1,this.alphaToCoverage=!1,this.premultipliedAlpha=!1,this.forceSinglePass=!1,this.allowOverride=!0,this.visible=!0,this.toneMapped=!0,this.userData={},this.version=0,this._alphaTest=0}get alphaTest(){return this._alphaTest}set alphaTest(e){this._alphaTest>0!=e>0&&this.version++,this._alphaTest=e}onBeforeRender(){}onBeforeCompile(){}customProgramCacheKey(){return this.onBeforeCompile.toString()}setValues(e){if(e!==void 0)for(let t in e){let n=e[t];if(n===void 0){nt(`Material: parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&i.isColor?i.set(n):i&&i.isVector3&&n&&n.isVector3?i.copy(n):this[t]=n:nt(`Material: '${t}' is not a property of THREE.${this.type}.`)}}toJSON(e){let t=e===void 0||typeof e=="string";t&&(e={textures:{},images:{}});let n={metadata:{version:4.7,type:"Material",generator:"Material.toJSON"}};function i(s){let a=[];for(let o in s){let c=s[o];delete c.metadata,a.push(c)}return a}if(n.uuid=this.uuid,n.type=this.type,this.name!==""&&(n.name=this.name),this.color&&this.color.isColor&&(n.color=this.color.getHex()),this.roughness!==void 0&&(n.roughness=this.roughness),this.metalness!==void 0&&(n.metalness=this.metalness),this.sheen!==void 0&&(n.sheen=this.sheen),this.sheenColor&&this.sheenColor.isColor&&(n.sheenColor=this.sheenColor.getHex()),this.sheenRoughness!==void 0&&(n.sheenRoughness=this.sheenRoughness),this.emissive&&this.emissive.isColor&&(n.emissive=this.emissive.getHex()),this.emissiveIntensity!==void 0&&this.emissiveIntensity!==1&&(n.emissiveIntensity=this.emissiveIntensity),this.specular&&this.specular.isColor&&(n.specular=this.specular.getHex()),this.specularIntensity!==void 0&&(n.specularIntensity=this.specularIntensity),this.specularColor&&this.specularColor.isColor&&(n.specularColor=this.specularColor.getHex()),this.shininess!==void 0&&(n.shininess=this.shininess),this.clearcoat!==void 0&&(n.clearcoat=this.clearcoat),this.clearcoatRoughness!==void 0&&(n.clearcoatRoughness=this.clearcoatRoughness),this.clearcoatMap&&this.clearcoatMap.isTexture&&(n.clearcoatMap=this.clearcoatMap.toJSON(e).uuid),this.clearcoatRoughnessMap&&this.clearcoatRoughnessMap.isTexture&&(n.clearcoatRoughnessMap=this.clearcoatRoughnessMap.toJSON(e).uuid),this.clearcoatNormalMap&&this.clearcoatNormalMap.isTexture&&(n.clearcoatNormalMap=this.clearcoatNormalMap.toJSON(e).uuid,n.clearcoatNormalScale=this.clearcoatNormalScale.toArray()),this.sheenColorMap&&this.sheenColorMap.isTexture&&(n.sheenColorMap=this.sheenColorMap.toJSON(e).uuid),this.sheenRoughnessMap&&this.sheenRoughnessMap.isTexture&&(n.sheenRoughnessMap=this.sheenRoughnessMap.toJSON(e).uuid),this.dispersion!==void 0&&(n.dispersion=this.dispersion),this.iridescence!==void 0&&(n.iridescence=this.iridescence),this.iridescenceIOR!==void 0&&(n.iridescenceIOR=this.iridescenceIOR),this.iridescenceThicknessRange!==void 0&&(n.iridescenceThicknessRange=this.iridescenceThicknessRange),this.iridescenceMap&&this.iridescenceMap.isTexture&&(n.iridescenceMap=this.iridescenceMap.toJSON(e).uuid),this.iridescenceThicknessMap&&this.iridescenceThicknessMap.isTexture&&(n.iridescenceThicknessMap=this.iridescenceThicknessMap.toJSON(e).uuid),this.anisotropy!==void 0&&(n.anisotropy=this.anisotropy),this.anisotropyRotation!==void 0&&(n.anisotropyRotation=this.anisotropyRotation),this.anisotropyMap&&this.anisotropyMap.isTexture&&(n.anisotropyMap=this.anisotropyMap.toJSON(e).uuid),this.map&&this.map.isTexture&&(n.map=this.map.toJSON(e).uuid),this.matcap&&this.matcap.isTexture&&(n.matcap=this.matcap.toJSON(e).uuid),this.alphaMap&&this.alphaMap.isTexture&&(n.alphaMap=this.alphaMap.toJSON(e).uuid),this.lightMap&&this.lightMap.isTexture&&(n.lightMap=this.lightMap.toJSON(e).uuid,n.lightMapIntensity=this.lightMapIntensity),this.aoMap&&this.aoMap.isTexture&&(n.aoMap=this.aoMap.toJSON(e).uuid,n.aoMapIntensity=this.aoMapIntensity),this.bumpMap&&this.bumpMap.isTexture&&(n.bumpMap=this.bumpMap.toJSON(e).uuid,n.bumpScale=this.bumpScale),this.normalMap&&this.normalMap.isTexture&&(n.normalMap=this.normalMap.toJSON(e).uuid,n.normalMapType=this.normalMapType,n.normalScale=this.normalScale.toArray()),this.displacementMap&&this.displacementMap.isTexture&&(n.displacementMap=this.displacementMap.toJSON(e).uuid,n.displacementScale=this.displacementScale,n.displacementBias=this.displacementBias),this.roughnessMap&&this.roughnessMap.isTexture&&(n.roughnessMap=this.roughnessMap.toJSON(e).uuid),this.metalnessMap&&this.metalnessMap.isTexture&&(n.metalnessMap=this.metalnessMap.toJSON(e).uuid),this.emissiveMap&&this.emissiveMap.isTexture&&(n.emissiveMap=this.emissiveMap.toJSON(e).uuid),this.specularMap&&this.specularMap.isTexture&&(n.specularMap=this.specularMap.toJSON(e).uuid),this.specularIntensityMap&&this.specularIntensityMap.isTexture&&(n.specularIntensityMap=this.specularIntensityMap.toJSON(e).uuid),this.specularColorMap&&this.specularColorMap.isTexture&&(n.specularColorMap=this.specularColorMap.toJSON(e).uuid),this.envMap&&this.envMap.isTexture&&(n.envMap=this.envMap.toJSON(e).uuid,this.combine!==void 0&&(n.combine=this.combine)),this.envMapRotation!==void 0&&(n.envMapRotation=this.envMapRotation.toArray()),this.envMapIntensity!==void 0&&(n.envMapIntensity=this.envMapIntensity),this.reflectivity!==void 0&&(n.reflectivity=this.reflectivity),this.refractionRatio!==void 0&&(n.refractionRatio=this.refractionRatio),this.gradientMap&&this.gradientMap.isTexture&&(n.gradientMap=this.gradientMap.toJSON(e).uuid),this.transmission!==void 0&&(n.transmission=this.transmission),this.transmissionMap&&this.transmissionMap.isTexture&&(n.transmissionMap=this.transmissionMap.toJSON(e).uuid),this.thickness!==void 0&&(n.thickness=this.thickness),this.thicknessMap&&this.thicknessMap.isTexture&&(n.thicknessMap=this.thicknessMap.toJSON(e).uuid),this.attenuationDistance!==void 0&&this.attenuationDistance!==1/0&&(n.attenuationDistance=this.attenuationDistance),this.attenuationColor!==void 0&&(n.attenuationColor=this.attenuationColor.getHex()),this.size!==void 0&&(n.size=this.size),this.shadowSide!==null&&(n.shadowSide=this.shadowSide),this.sizeAttenuation!==void 0&&(n.sizeAttenuation=this.sizeAttenuation),this.blending!==1&&(n.blending=this.blending),this.side!==0&&(n.side=this.side),this.vertexColors===!0&&(n.vertexColors=!0),this.opacity<1&&(n.opacity=this.opacity),this.transparent===!0&&(n.transparent=!0),this.blendSrc!==204&&(n.blendSrc=this.blendSrc),this.blendDst!==205&&(n.blendDst=this.blendDst),this.blendEquation!==100&&(n.blendEquation=this.blendEquation),this.blendSrcAlpha!==null&&(n.blendSrcAlpha=this.blendSrcAlpha),this.blendDstAlpha!==null&&(n.blendDstAlpha=this.blendDstAlpha),this.blendEquationAlpha!==null&&(n.blendEquationAlpha=this.blendEquationAlpha),this.blendColor&&this.blendColor.isColor&&(n.blendColor=this.blendColor.getHex()),this.blendAlpha!==0&&(n.blendAlpha=this.blendAlpha),this.depthFunc!==3&&(n.depthFunc=this.depthFunc),this.depthTest===!1&&(n.depthTest=this.depthTest),this.depthWrite===!1&&(n.depthWrite=this.depthWrite),this.colorWrite===!1&&(n.colorWrite=this.colorWrite),this.stencilWriteMask!==255&&(n.stencilWriteMask=this.stencilWriteMask),this.stencilFunc!==519&&(n.stencilFunc=this.stencilFunc),this.stencilRef!==0&&(n.stencilRef=this.stencilRef),this.stencilFuncMask!==255&&(n.stencilFuncMask=this.stencilFuncMask),this.stencilFail!==kr&&(n.stencilFail=this.stencilFail),this.stencilZFail!==kr&&(n.stencilZFail=this.stencilZFail),this.stencilZPass!==kr&&(n.stencilZPass=this.stencilZPass),this.stencilWrite===!0&&(n.stencilWrite=this.stencilWrite),this.rotation!==void 0&&this.rotation!==0&&(n.rotation=this.rotation),this.polygonOffset===!0&&(n.polygonOffset=!0),this.polygonOffsetFactor!==0&&(n.polygonOffsetFactor=this.polygonOffsetFactor),this.polygonOffsetUnits!==0&&(n.polygonOffsetUnits=this.polygonOffsetUnits),this.linewidth!==void 0&&this.linewidth!==1&&(n.linewidth=this.linewidth),this.dashSize!==void 0&&(n.dashSize=this.dashSize),this.gapSize!==void 0&&(n.gapSize=this.gapSize),this.scale!==void 0&&(n.scale=this.scale),this.dithering===!0&&(n.dithering=!0),this.alphaTest>0&&(n.alphaTest=this.alphaTest),this.alphaHash===!0&&(n.alphaHash=!0),this.alphaToCoverage===!0&&(n.alphaToCoverage=!0),this.premultipliedAlpha===!0&&(n.premultipliedAlpha=!0),this.forceSinglePass===!0&&(n.forceSinglePass=!0),this.allowOverride===!1&&(n.allowOverride=!1),this.wireframe===!0&&(n.wireframe=!0),this.wireframeLinewidth>1&&(n.wireframeLinewidth=this.wireframeLinewidth),this.wireframeLinecap!=="round"&&(n.wireframeLinecap=this.wireframeLinecap),this.wireframeLinejoin!=="round"&&(n.wireframeLinejoin=this.wireframeLinejoin),this.flatShading===!0&&(n.flatShading=!0),this.visible===!1&&(n.visible=!1),this.toneMapped===!1&&(n.toneMapped=!1),this.fog===!1&&(n.fog=!1),Object.keys(this.userData).length>0&&(n.userData=this.userData),t){let s=i(e.textures),a=i(e.images);s.length>0&&(n.textures=s),a.length>0&&(n.images=a)}return n}clone(){return new this.constructor().copy(this)}copy(e){this.name=e.name,this.blending=e.blending,this.side=e.side,this.vertexColors=e.vertexColors,this.opacity=e.opacity,this.transparent=e.transparent,this.blendSrc=e.blendSrc,this.blendDst=e.blendDst,this.blendEquation=e.blendEquation,this.blendSrcAlpha=e.blendSrcAlpha,this.blendDstAlpha=e.blendDstAlpha,this.blendEquationAlpha=e.blendEquationAlpha,this.blendColor.copy(e.blendColor),this.blendAlpha=e.blendAlpha,this.depthFunc=e.depthFunc,this.depthTest=e.depthTest,this.depthWrite=e.depthWrite,this.stencilWriteMask=e.stencilWriteMask,this.stencilFunc=e.stencilFunc,this.stencilRef=e.stencilRef,this.stencilFuncMask=e.stencilFuncMask,this.stencilFail=e.stencilFail,this.stencilZFail=e.stencilZFail,this.stencilZPass=e.stencilZPass,this.stencilWrite=e.stencilWrite;let t=e.clippingPlanes,n=null;if(t!==null){let i=t.length;n=new Array(i);for(let s=0;s!==i;++s)n[s]=t[s].clone()}return this.clippingPlanes=n,this.clipIntersection=e.clipIntersection,this.clipShadows=e.clipShadows,this.shadowSide=e.shadowSide,this.colorWrite=e.colorWrite,this.precision=e.precision,this.polygonOffset=e.polygonOffset,this.polygonOffsetFactor=e.polygonOffsetFactor,this.polygonOffsetUnits=e.polygonOffsetUnits,this.dithering=e.dithering,this.alphaTest=e.alphaTest,this.alphaHash=e.alphaHash,this.alphaToCoverage=e.alphaToCoverage,this.premultipliedAlpha=e.premultipliedAlpha,this.forceSinglePass=e.forceSinglePass,this.allowOverride=e.allowOverride,this.visible=e.visible,this.toneMapped=e.toneMapped,this.userData=JSON.parse(JSON.stringify(e.userData)),this}dispose(){this.dispatchEvent({type:"dispose"})}set needsUpdate(e){e===!0&&this.version++}};var x1=new U,M1=new U,b1=new U,S1=new Re,T1=new Re,E1=new lt,w1=new U,A1=new U,C1=new U,R1=new Re,P1=new Re,I1=new Re;var L1=new U,D1=new U;var Ji=new U,Ch=new U,Qo=new U,_r=new U,Rh=new U,el=new U,Ph=new U,Ui=class{constructor(e=new U,t=new U(0,0,-1)){this.origin=e,this.direction=t}set(e,t){return this.origin.copy(e),this.direction.copy(t),this}copy(e){return this.origin.copy(e.origin),this.direction.copy(e.direction),this}at(e,t){return t.copy(this.origin).addScaledVector(this.direction,e)}lookAt(e){return this.direction.copy(e).sub(this.origin).normalize(),this}recast(e){return this.origin.copy(this.at(e,Ji)),this}closestPointToPoint(e,t){t.subVectors(e,this.origin);let n=t.dot(this.direction);return n<0?t.copy(this.origin):t.copy(this.origin).addScaledVector(this.direction,n)}distanceToPoint(e){return Math.sqrt(this.distanceSqToPoint(e))}distanceSqToPoint(e){let t=Ji.subVectors(e,this.origin).dot(this.direction);return t<0?this.origin.distanceToSquared(e):(Ji.copy(this.origin).addScaledVector(this.direction,t),Ji.distanceToSquared(e))}distanceSqToSegment(e,t,n,i){Ch.copy(e).add(t).multiplyScalar(.5),Qo.copy(t).sub(e).normalize(),_r.copy(this.origin).sub(Ch);let s=.5*e.distanceTo(t),a=-this.direction.dot(Qo),o=_r.dot(this.direction),c=-_r.dot(Qo),l=_r.lengthSq(),d=Math.abs(1-a*a),p,f,m,v;if(d>0)if(p=a*c-o,f=a*o-c,v=s*d,p>=0)if(f>=-v)if(f<=v){let g=1/d;p*=g,f*=g,m=p*(p+a*f+2*o)+f*(a*p+f+2*c)+l}else f=s,p=Math.max(0,-(a*f+o)),m=-p*p+f*(f+2*c)+l;else f=-s,p=Math.max(0,-(a*f+o)),m=-p*p+f*(f+2*c)+l;else f<=-v?(p=Math.max(0,-(-a*s+o)),f=p>0?-s:Math.min(Math.max(-s,-c),s),m=-p*p+f*(f+2*c)+l):f<=v?(p=0,f=Math.min(Math.max(-s,-c),s),m=f*(f+2*c)+l):(p=Math.max(0,-(a*s+o)),f=p>0?s:Math.min(Math.max(-s,-c),s),m=-p*p+f*(f+2*c)+l);else f=a>0?-s:s,p=Math.max(0,-(a*f+o)),m=-p*p+f*(f+2*c)+l;return n&&n.copy(this.origin).addScaledVector(this.direction,p),i&&i.copy(Ch).addScaledVector(Qo,f),m}intersectSphere(e,t){Ji.subVectors(e.center,this.origin);let n=Ji.dot(this.direction),i=Ji.dot(Ji)-n*n,s=e.radius*e.radius;if(i>s)return null;let a=Math.sqrt(s-i),o=n-a,c=n+a;return c<0?null:o<0?this.at(c,t):this.at(o,t)}intersectsSphere(e){return!(e.radius<0)&&this.distanceSqToPoint(e.center)<=e.radius*e.radius}distanceToPlane(e){let t=e.normal.dot(this.direction);if(t===0)return e.distanceToPoint(this.origin)===0?0:null;let n=-(this.origin.dot(e.normal)+e.constant)/t;return n>=0?n:null}intersectPlane(e,t){let n=this.distanceToPlane(e);return n===null?null:this.at(n,t)}intersectsPlane(e){let t=e.distanceToPoint(this.origin);return t===0?!0:e.normal.dot(this.direction)*t<0}intersectBox(e,t){let n,i,s,a,o,c,l=1/this.direction.x,d=1/this.direction.y,p=1/this.direction.z,f=this.origin;return l>=0?(n=(e.min.x-f.x)*l,i=(e.max.x-f.x)*l):(n=(e.max.x-f.x)*l,i=(e.min.x-f.x)*l),d>=0?(s=(e.min.y-f.y)*d,a=(e.max.y-f.y)*d):(s=(e.max.y-f.y)*d,a=(e.min.y-f.y)*d),n>a||s>i?null:((s>n||isNaN(n))&&(n=s),(a<i||isNaN(i))&&(i=a),p>=0?(o=(e.min.z-f.z)*p,c=(e.max.z-f.z)*p):(o=(e.max.z-f.z)*p,c=(e.min.z-f.z)*p),n>c||o>i?null:((o>n||n!=n)&&(n=o),(c<i||i!=i)&&(i=c),i<0?null:this.at(n>=0?n:i,t)))}intersectsBox(e){return this.intersectBox(e,Ji)!==null}intersectTriangle(e,t,n,i,s){Rh.subVectors(t,e),el.subVectors(n,e),Ph.crossVectors(Rh,el);let a,o=this.direction.dot(Ph);if(o>0){if(i)return null;a=1}else{if(!(o<0))return null;a=-1,o=-o}_r.subVectors(this.origin,e);let c=a*this.direction.dot(el.crossVectors(_r,el));if(c<0)return null;let l=a*this.direction.dot(Rh.cross(_r));if(l<0||c+l>o)return null;let d=-a*_r.dot(Ph);return d<0?null:this.at(d/o,s)}applyMatrix4(e){return this.origin.applyMatrix4(e),this.direction.transformDirection(e),this}equals(e){return e.origin.equals(this.origin)&&e.direction.equals(this.direction)}clone(){return new this.constructor().copy(this)}},Kt=class extends Di{constructor(e){super(),this.isMeshBasicMaterial=!0,this.type="MeshBasicMaterial",this.color=new ke(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Zn,this.combine=0,this.reflectivity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.fog=e.fog,this}},gp=new lt,Br=new Ui,tl=new ci,_p=new U,nl=new U,il=new U,rl=new U,Ih=new U,sl=new U,vp=new U,al=new U,wt=class extends Jt{constructor(e=new Et,t=new Kt){super(),this.isMesh=!0,this.type="Mesh",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.count=1,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),e.morphTargetInfluences!==void 0&&(this.morphTargetInfluences=e.morphTargetInfluences.slice()),e.morphTargetDictionary!==void 0&&(this.morphTargetDictionary=Object.assign({},e.morphTargetDictionary)),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}getVertexPosition(e,t){let n=this.geometry,i=n.attributes.position,s=n.morphAttributes.position,a=n.morphTargetsRelative;t.fromBufferAttribute(i,e);let o=this.morphTargetInfluences;if(s&&o){sl.set(0,0,0);for(let c=0,l=s.length;c<l;c++){let d=o[c],p=s[c];d!==0&&(Ih.fromBufferAttribute(p,e),a?sl.addScaledVector(Ih,d):sl.addScaledVector(Ih.sub(t),d))}t.add(sl)}return t}raycast(e,t){let n=this.geometry,i=this.material,s=this.matrixWorld;if(i!==void 0){if(n.boundingSphere===null&&n.computeBoundingSphere(),tl.copy(n.boundingSphere),tl.applyMatrix4(s),Br.copy(e.ray).recast(e.near),tl.containsPoint(Br.origin)===!1&&(Br.intersectSphere(tl,_p)===null||Br.origin.distanceToSquared(_p)>(e.far-e.near)**2))return;gp.copy(s).invert(),Br.copy(e.ray).applyMatrix4(gp),n.boundingBox!==null&&Br.intersectsBox(n.boundingBox)===!1||this._computeIntersections(e,t,Br)}}_computeIntersections(e,t,n){let i,s=this.geometry,a=this.material,o=s.index,c=s.attributes.position,l=s.attributes.uv,d=s.attributes.uv1,p=s.attributes.normal,f=s.groups,m=s.drawRange;if(o!==null)if(Array.isArray(a))for(let v=0,g=f.length;v<g;v++){let u=f[v],y=a[u.materialIndex];for(let x=Math.max(u.start,m.start),T=Math.min(o.count,Math.min(u.start+u.count,m.start+m.count));x<T;x+=3)i=ol(this,y,e,n,l,d,p,o.getX(x),o.getX(x+1),o.getX(x+2)),i&&(i.faceIndex=Math.floor(x/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let v=Math.max(0,m.start),g=Math.min(o.count,m.start+m.count);v<g;v+=3)i=ol(this,a,e,n,l,d,p,o.getX(v),o.getX(v+1),o.getX(v+2)),i&&(i.faceIndex=Math.floor(v/3),t.push(i));else if(c!==void 0)if(Array.isArray(a))for(let v=0,g=f.length;v<g;v++){let u=f[v],y=a[u.materialIndex];for(let x=Math.max(u.start,m.start),T=Math.min(c.count,Math.min(u.start+u.count,m.start+m.count));x<T;x+=3)i=ol(this,y,e,n,l,d,p,x,x+1,x+2),i&&(i.faceIndex=Math.floor(x/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let v=Math.max(0,m.start),g=Math.min(c.count,m.start+m.count);v<g;v+=3)i=ol(this,a,e,n,l,d,p,v,v+1,v+2),i&&(i.faceIndex=Math.floor(v/3),t.push(i))}};function ol(r,e,t,n,i,s,a,o,c,l){r.getVertexPosition(o,nl),r.getVertexPosition(c,il),r.getVertexPosition(l,rl);let d=function(p,f,m,v,g,u,y,x){let T;if(T=f.side===1?v.intersectTriangle(y,u,g,!0,x):v.intersectTriangle(g,u,y,f.side===0,x),T===null)return null;al.copy(x),al.applyMatrix4(p.matrixWorld);let w=m.ray.origin.distanceTo(al);return w<m.near||w>m.far?null:{distance:w,point:al.clone(),object:p}}(r,e,t,n,nl,il,rl,vp);if(d){let p=new U;Ki.getBarycoord(vp,nl,il,rl,p),i&&(d.uv=Ki.getInterpolatedAttribute(i,o,c,l,p,new Re)),s&&(d.uv1=Ki.getInterpolatedAttribute(s,o,c,l,p,new Re)),a&&(d.normal=Ki.getInterpolatedAttribute(a,o,c,l,p,new U),d.normal.dot(n.direction)>0&&d.normal.multiplyScalar(-1));let f={a:o,b:c,c:l,normal:new U,materialIndex:0};Ki.getNormal(nl,il,rl,f.normal),d.face=f,d.barycoord=p}return d}var U1=new U,N1=new Ft,O1=new Ft,F1=new U,B1=new lt,z1=new U,k1=new ci,H1=new lt,G1=new Ui;var qa=class extends bn{constructor(e=null,t=1,n=1,i,s,a,o,c,l=1003,d=1003,p,f){super(null,a,o,c,l,d,i,s,p,f),this.isDataTexture=!0,this.image={data:e,width:t,height:n},this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}},V1=new lt,W1=new lt;var Ya=class extends hn{constructor(e,t,n,i=1){super(e,t,n),this.isInstancedBufferAttribute=!0,this.meshPerAttribute=i}copy(e){return super.copy(e),this.meshPerAttribute=e.meshPerAttribute,this}toJSON(){let e=super.toJSON();return e.meshPerAttribute=this.meshPerAttribute,e.isInstancedBufferAttribute=!0,e}},Es=new lt,yp=new lt,ll=[],xp=new un,n0=new lt,La=new wt,Da=new ci,In=class extends wt{constructor(e,t,n){super(e,t),this.isInstancedMesh=!0,this.instanceMatrix=new Ya(new Float32Array(16*n),16),this.previousInstanceMatrix=null,this.instanceColor=null,this.morphTexture=null,this.count=n,this.boundingBox=null,this.boundingSphere=null;for(let i=0;i<n;i++)this.setMatrixAt(i,n0)}computeBoundingBox(){let e=this.geometry,t=this.count;this.boundingBox===null&&(this.boundingBox=new un),e.boundingBox===null&&e.computeBoundingBox(),this.boundingBox.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,Es),xp.copy(e.boundingBox).applyMatrix4(Es),this.boundingBox.union(xp)}computeBoundingSphere(){let e=this.geometry,t=this.count;this.boundingSphere===null&&(this.boundingSphere=new ci),e.boundingSphere===null&&e.computeBoundingSphere(),this.boundingSphere.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,Es),Da.copy(e.boundingSphere).applyMatrix4(Es),this.boundingSphere.union(Da)}copy(e,t){return super.copy(e,t),this.instanceMatrix.copy(e.instanceMatrix),e.previousInstanceMatrix!==null&&(this.previousInstanceMatrix=e.previousInstanceMatrix.clone()),e.morphTexture!==null&&(this.morphTexture=e.morphTexture.clone()),e.instanceColor!==null&&(this.instanceColor=e.instanceColor.clone()),this.count=e.count,e.boundingBox!==null&&(this.boundingBox=e.boundingBox.clone()),e.boundingSphere!==null&&(this.boundingSphere=e.boundingSphere.clone()),this}getColorAt(e,t){t.fromArray(this.instanceColor.array,3*e)}getMatrixAt(e,t){t.fromArray(this.instanceMatrix.array,16*e)}getMorphAt(e,t){let n=t.morphTargetInfluences,i=this.morphTexture.source.data.data,s=e*(n.length+1)+1;for(let a=0;a<n.length;a++)n[a]=i[s+a]}raycast(e,t){let n=this.matrixWorld,i=this.count;if(La.geometry=this.geometry,La.material=this.material,La.material!==void 0&&(this.boundingSphere===null&&this.computeBoundingSphere(),Da.copy(this.boundingSphere),Da.applyMatrix4(n),e.ray.intersectsSphere(Da)!==!1))for(let s=0;s<i;s++){this.getMatrixAt(s,Es),yp.multiplyMatrices(n,Es),La.matrixWorld=yp,La.raycast(e,ll);for(let a=0,o=ll.length;a<o;a++){let c=ll[a];c.instanceId=s,c.object=this,t.push(c)}ll.length=0}}setColorAt(e,t){this.instanceColor===null&&(this.instanceColor=new Ya(new Float32Array(3*this.instanceMatrix.count).fill(1),3)),t.toArray(this.instanceColor.array,3*e)}setMatrixAt(e,t){t.toArray(this.instanceMatrix.array,16*e)}setMorphAt(e,t){let n=t.morphTargetInfluences,i=n.length+1;this.morphTexture===null&&(this.morphTexture=new qa(new Float32Array(i*this.count),i,this.count,wc,ui));let s=this.morphTexture.source.data.data,a=0;for(let l=0;l<n.length;l++)a+=n[l];let o=this.geometry.morphTargetsRelative?1:1-a,c=i*e;s[c]=o,s.set(n,c+1)}updateMorphTargets(){}dispose(){this.dispatchEvent({type:"dispose"}),this.morphTexture!==null&&(this.morphTexture.dispose(),this.morphTexture=null)}},Lh=new U,i0=new U,r0=new pt,ln=class{constructor(e=new U(1,0,0),t=0){this.isPlane=!0,this.normal=e,this.constant=t}set(e,t){return this.normal.copy(e),this.constant=t,this}setComponents(e,t,n,i){return this.normal.set(e,t,n),this.constant=i,this}setFromNormalAndCoplanarPoint(e,t){return this.normal.copy(e),this.constant=-t.dot(this.normal),this}setFromCoplanarPoints(e,t,n){let i=Lh.subVectors(n,t).cross(i0.subVectors(e,t)).normalize();return this.setFromNormalAndCoplanarPoint(i,e),this}copy(e){return this.normal.copy(e.normal),this.constant=e.constant,this}normalize(){let e=1/this.normal.length();return this.normal.multiplyScalar(e),this.constant*=e,this}negate(){return this.constant*=-1,this.normal.negate(),this}distanceToPoint(e){return this.normal.dot(e)+this.constant}distanceToSphere(e){return this.distanceToPoint(e.center)-e.radius}projectPoint(e,t){return t.copy(e).addScaledVector(this.normal,-this.distanceToPoint(e))}intersectLine(e,t){let n=e.delta(Lh),i=this.normal.dot(n);if(i===0)return this.distanceToPoint(e.start)===0?t.copy(e.start):null;let s=-(e.start.dot(this.normal)+this.constant)/i;return s<0||s>1?null:t.copy(e.start).addScaledVector(n,s)}intersectsLine(e){let t=this.distanceToPoint(e.start),n=this.distanceToPoint(e.end);return t<0&&n>0||n<0&&t>0}intersectsBox(e){return e.intersectsPlane(this)}intersectsSphere(e){return e.intersectsPlane(this)}coplanarPoint(e){return e.copy(this.normal).multiplyScalar(-this.constant)}applyMatrix4(e,t){let n=t||r0.getNormalMatrix(e),i=this.coplanarPoint(Lh).applyMatrix4(e),s=this.normal.applyMatrix3(n).normalize();return this.constant=-i.dot(s),this}translate(e){return this.constant-=e.dot(this.normal),this}equals(e){return e.normal.equals(this.normal)&&e.constant===this.constant}clone(){return new this.constructor().copy(this)}},zr=new ci,s0=new Re(.5,.5),cl=new U,br=class{constructor(e=new ln,t=new ln,n=new ln,i=new ln,s=new ln,a=new ln){this.planes=[e,t,n,i,s,a]}set(e,t,n,i,s,a){let o=this.planes;return o[0].copy(e),o[1].copy(t),o[2].copy(n),o[3].copy(i),o[4].copy(s),o[5].copy(a),this}copy(e){let t=this.planes;for(let n=0;n<6;n++)t[n].copy(e.planes[n]);return this}setFromProjectionMatrix(e,t=2e3,n=!1){let i=this.planes,s=e.elements,a=s[0],o=s[1],c=s[2],l=s[3],d=s[4],p=s[5],f=s[6],m=s[7],v=s[8],g=s[9],u=s[10],y=s[11],x=s[12],T=s[13],w=s[14],P=s[15];if(i[0].setComponents(l-a,m-d,y-v,P-x).normalize(),i[1].setComponents(l+a,m+d,y+v,P+x).normalize(),i[2].setComponents(l+o,m+p,y+g,P+T).normalize(),i[3].setComponents(l-o,m-p,y-g,P-T).normalize(),n)i[4].setComponents(c,f,u,w).normalize(),i[5].setComponents(l-c,m-f,y-u,P-w).normalize();else if(i[4].setComponents(l-c,m-f,y-u,P-w).normalize(),t===Qi)i[5].setComponents(l+c,m+f,y+u,P+w).normalize();else{if(t!==Ls)throw new Error("THREE.Frustum.setFromProjectionMatrix(): Invalid coordinate system: "+t);i[5].setComponents(c,f,u,w).normalize()}return this}intersectsObject(e){if(e.boundingSphere!==void 0)e.boundingSphere===null&&e.computeBoundingSphere(),zr.copy(e.boundingSphere).applyMatrix4(e.matrixWorld);else{let t=e.geometry;t.boundingSphere===null&&t.computeBoundingSphere(),zr.copy(t.boundingSphere).applyMatrix4(e.matrixWorld)}return this.intersectsSphere(zr)}intersectsSprite(e){zr.center.set(0,0,0);let t=s0.distanceTo(e.center);return zr.radius=.7071067811865476+t,zr.applyMatrix4(e.matrixWorld),this.intersectsSphere(zr)}intersectsSphere(e){let t=this.planes,n=e.center,i=-e.radius;for(let s=0;s<6;s++)if(t[s].distanceToPoint(n)<i)return!1;return!0}intersectsBox(e){let t=this.planes;for(let n=0;n<6;n++){let i=t[n];if(cl.x=i.normal.x>0?e.max.x:e.min.x,cl.y=i.normal.y>0?e.max.y:e.min.y,cl.z=i.normal.z>0?e.max.z:e.min.z,i.distanceToPoint(cl)<0)return!1}return!0}containsPoint(e){let t=this.planes;for(let n=0;n<6;n++)if(t[n].distanceToPoint(e)<0)return!1;return!0}clone(){return new this.constructor().copy(this)}},Ci=new lt,Ri=new br,Il=class r{constructor(){this.coordinateSystem=Qi}intersectsObject(e,t){if(!t.isArrayCamera||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Ci.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Ri.setFromProjectionMatrix(Ci,i.coordinateSystem,i.reversedDepth),Ri.intersectsObject(e))return!0}return!1}intersectsSprite(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Ci.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Ri.setFromProjectionMatrix(Ci,i.coordinateSystem,i.reversedDepth),Ri.intersectsSprite(e))return!0}return!1}intersectsSphere(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Ci.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Ri.setFromProjectionMatrix(Ci,i.coordinateSystem,i.reversedDepth),Ri.intersectsSphere(e))return!0}return!1}intersectsBox(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Ci.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Ri.setFromProjectionMatrix(Ci,i.coordinateSystem,i.reversedDepth),Ri.intersectsBox(e))return!0}return!1}containsPoint(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Ci.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Ri.setFromProjectionMatrix(Ci,i.coordinateSystem,i.reversedDepth),Ri.containsPoint(e))return!0}return!1}clone(){return new r}};var Xh=class{constructor(){this.index=0,this.pool=[],this.list=[]}push(e,t,n,i){let s=this.pool,a=this.list;this.index>=s.length&&s.push({start:-1,count:-1,z:-1,index:-1});let o=s[this.index];a.push(o),this.index++,o.start=e,o.count=t,o.z=n,o.index=i}reset(){this.list.length=0,this.index=0}},j1=new lt,X1=new ke(1,1,1),q1=new br,Y1=new Il,Z1=new un,J1=new ci,K1=new U,$1=new U,Q1=new U,e_=new Xh,t_=new wt;var er=class extends Di{constructor(e){super(),this.isLineBasicMaterial=!0,this.type="LineBasicMaterial",this.color=new ke(16777215),this.map=null,this.linewidth=1,this.linecap="round",this.linejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.linewidth=e.linewidth,this.linecap=e.linecap,this.linejoin=e.linejoin,this.fog=e.fog,this}},Ll=new U,Dl=new U,Mp=new lt,Ua=new Ui,hl=new ci,Dh=new U,bp=new U,Gr=class extends Jt{constructor(e=new Et,t=new er){super(),this.isLine=!0,this.type="Line",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[0];for(let i=1,s=t.count;i<s;i++)Ll.fromBufferAttribute(t,i-1),Dl.fromBufferAttribute(t,i),n[i]=n[i-1],n[i]+=Ll.distanceTo(Dl);e.setAttribute("lineDistance",new et(n,1))}else nt("Line.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Line.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),hl.copy(n.boundingSphere),hl.applyMatrix4(i),hl.radius+=s,e.ray.intersectsSphere(hl)===!1)return;Mp.copy(i).invert(),Ua.copy(e.ray).applyMatrix4(Mp);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),c=o*o,l=this.isLineSegments?2:1,d=n.index,p=n.attributes.position;if(d!==null){let f=Math.max(0,a.start),m=Math.min(d.count,a.start+a.count);for(let v=f,g=m-1;v<g;v+=l){let u=d.getX(v),y=d.getX(v+1),x=ul(this,e,Ua,c,u,y,v);x&&t.push(x)}if(this.isLineLoop){let v=d.getX(m-1),g=d.getX(f),u=ul(this,e,Ua,c,v,g,m-1);u&&t.push(u)}}else{let f=Math.max(0,a.start),m=Math.min(p.count,a.start+a.count);for(let v=f,g=m-1;v<g;v+=l){let u=ul(this,e,Ua,c,v,v+1,v);u&&t.push(u)}if(this.isLineLoop){let v=ul(this,e,Ua,c,m-1,f,m-1);v&&t.push(v)}}}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function ul(r,e,t,n,i,s,a){let o=r.geometry.attributes.position;if(Ll.fromBufferAttribute(o,i),Dl.fromBufferAttribute(o,s),t.distanceSqToSegment(Ll,Dl,Dh,bp)>n)return;Dh.applyMatrix4(r.matrixWorld);let c=e.ray.origin.distanceTo(Dh);return c<e.near||c>e.far?void 0:{distance:c,point:bp.clone().applyMatrix4(r.matrixWorld),index:a,face:null,faceIndex:null,barycoord:null,object:r}}var Sp=new U,Tp=new U,Za=class extends Gr{constructor(e,t){super(e,t),this.isLineSegments=!0,this.type="LineSegments"}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[];for(let i=0,s=t.count;i<s;i+=2)Sp.fromBufferAttribute(t,i),Tp.fromBufferAttribute(t,i+1),n[i]=i===0?0:n[i-1],n[i+1]=n[i]+Sp.distanceTo(Tp);e.setAttribute("lineDistance",new et(n,1))}else nt("LineSegments.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}};var zs=class extends Di{constructor(e){super(),this.isPointsMaterial=!0,this.type="PointsMaterial",this.color=new ke(16777215),this.map=null,this.alphaMap=null,this.size=1,this.sizeAttenuation=!0,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.alphaMap=e.alphaMap,this.size=e.size,this.sizeAttenuation=e.sizeAttenuation,this.fog=e.fog,this}},Ep=new lt,qh=new Ui,dl=new ci,pl=new U,Ja=class extends Jt{constructor(e=new Et,t=new zs){super(),this.isPoints=!0,this.type="Points",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Points.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),dl.copy(n.boundingSphere),dl.applyMatrix4(i),dl.radius+=s,e.ray.intersectsSphere(dl)===!1)return;Ep.copy(i).invert(),qh.copy(e.ray).applyMatrix4(Ep);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),c=o*o,l=n.index,d=n.attributes.position;if(l!==null)for(let p=Math.max(0,a.start),f=Math.min(l.count,a.start+a.count);p<f;p++){let m=l.getX(p);pl.fromBufferAttribute(d,m),wp(pl,m,c,i,e,t,this)}else for(let p=Math.max(0,a.start),f=Math.min(d.count,a.start+a.count);p<f;p++)pl.fromBufferAttribute(d,p),wp(pl,p,c,i,e,t,this)}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function wp(r,e,t,n,i,s,a){let o=qh.distanceSqToPoint(r);if(o<t){let c=new U;qh.closestPointToPoint(r,c),c.applyMatrix4(n);let l=i.ray.origin.distanceTo(c);if(l<i.near||l>i.far)return;s.push({distance:l,distanceToRay:Math.sqrt(o),point:c,index:e,face:null,faceIndex:null,barycoord:null,object:a})}}var Ka=class extends bn{constructor(e=[],t=301,n,i,s,a,o,c,l,d){super(e,t,n,i,s,a,o,c,l,d),this.isCubeTexture=!0,this.flipY=!1}get images(){return this.image}set images(e){this.image=e}},hi=class extends bn{constructor(e,t,n,i,s,a,o,c,l){super(e,t,n,i,s,a,o,c,l),this.isCanvasTexture=!0,this.needsUpdate=!0}},Sr=class extends bn{constructor(e,t,n=1014,i,s,a,o=1003,c=1003,l,d=1026,p=1){if(d!==Cr&&d!==1027)throw new Error("DepthTexture format must be either THREE.DepthFormat or THREE.DepthStencilFormat");super({width:e,height:t,depth:p},i,s,a,o,c,d,n,l),this.isDepthTexture=!0,this.flipY=!1,this.generateMipmaps=!1,this.compareFunction=null}copy(e){return super.copy(e),this.source=new Os(Object.assign({},e.image)),this.compareFunction=e.compareFunction,this}toJSON(e){let t=super.toJSON(e);return this.compareFunction!==null&&(t.compareFunction=this.compareFunction),t}},Ul=class extends Sr{constructor(e,t=1014,n=301,i,s,a=1003,o=1003,c,l=1026){let d={width:e,height:e,depth:1},p=[d,d,d,d,d,d];super(e,e,t,n,i,s,a,o,c,l),this.image=p,this.isCubeDepthTexture=!0,this.isCubeTexture=!0}get images(){return this.image}set images(e){this.image=e}},$a=class extends bn{constructor(e=null){super(),this.sourceTexture=e,this.isExternalTexture=!0}copy(e){return super.copy(e),this.sourceTexture=e.sourceTexture,this}},dn=class r extends Et{constructor(e=1,t=1,n=1,i=1,s=1,a=1){super(),this.type="BoxGeometry",this.parameters={width:e,height:t,depth:n,widthSegments:i,heightSegments:s,depthSegments:a};let o=this;i=Math.floor(i),s=Math.floor(s),a=Math.floor(a);let c=[],l=[],d=[],p=[],f=0,m=0;function v(g,u,y,x,T,w,P,I,W,Y,z){let se=w/W,ae=P/Y,ee=w/2,re=P/2,ie=I/2,oe=W+1,ue=Y+1,K=0,fe=0,ve=new U;for(let Ce=0;Ce<ue;Ce++){let Ue=Ce*ae-re;for(let Be=0;Be<oe;Be++){let be=Be*se-ee;ve[g]=be*x,ve[u]=Ue*T,ve[y]=ie,l.push(ve.x,ve.y,ve.z),ve[g]=0,ve[u]=0,ve[y]=I>0?1:-1,d.push(ve.x,ve.y,ve.z),p.push(Be/W),p.push(1-Ce/Y),K+=1}}for(let Ce=0;Ce<Y;Ce++)for(let Ue=0;Ue<W;Ue++){let Be=f+Ue+oe*Ce,be=f+Ue+oe*(Ce+1),Pe=f+(Ue+1)+oe*(Ce+1),Ne=f+(Ue+1)+oe*Ce;c.push(Be,be,Ne),c.push(be,Pe,Ne),fe+=6}o.addGroup(m,fe,z),m+=fe,f+=K}v("z","y","x",-1,-1,n,t,e,a,s,0),v("z","y","x",1,-1,n,t,-e,a,s,1),v("x","z","y",1,1,e,n,t,i,a,2),v("x","z","y",1,-1,e,n,-t,i,a,3),v("x","y","z",1,-1,e,t,n,i,s,4),v("x","y","z",-1,-1,e,t,-n,i,s,5),this.setIndex(c),this.setAttribute("position",new et(l,3)),this.setAttribute("normal",new et(d,3)),this.setAttribute("uv",new et(p,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.depth,e.widthSegments,e.heightSegments,e.depthSegments)}},Nl=class r extends Et{constructor(e=1,t=1,n=4,i=8,s=1){super(),this.type="CapsuleGeometry",this.parameters={radius:e,height:t,capSegments:n,radialSegments:i,heightSegments:s},t=Math.max(0,t),n=Math.max(1,Math.floor(n)),i=Math.max(3,Math.floor(i)),s=Math.max(1,Math.floor(s));let a=[],o=[],c=[],l=[],d=t/2,p=Math.PI/2*e,f=t,m=2*p+f,v=2*n+s,g=i+1,u=new U,y=new U;for(let x=0;x<=v;x++){let T=0,w=0,P=0,I=0;if(x<=n){let z=x/n,se=z*Math.PI/2;w=-d-e*Math.cos(se),P=e*Math.sin(se),I=-e*Math.cos(se),T=z*p}else if(x<=n+s){let z=(x-n)/s;w=z*t-d,P=e,I=0,T=p+z*f}else{let z=(x-n-s)/n,se=z*Math.PI/2;w=d+e*Math.sin(se),P=e*Math.cos(se),I=e*Math.sin(se),T=p+f+z*p}let W=Math.max(0,Math.min(1,T/m)),Y=0;x===0?Y=.5/i:x===v&&(Y=-.5/i);for(let z=0;z<=i;z++){let se=z/i,ae=se*Math.PI*2,ee=Math.sin(ae),re=Math.cos(ae);y.x=-P*re,y.y=w,y.z=P*ee,o.push(y.x,y.y,y.z),u.set(-P*re,I,P*ee),u.normalize(),c.push(u.x,u.y,u.z),l.push(se+Y,W)}if(x>0){let z=(x-1)*g;for(let se=0;se<i;se++){let ae=z+se,ee=z+se+1,re=x*g+se,ie=x*g+se+1;a.push(ae,ee,re),a.push(ee,ie,re)}}}this.setIndex(a),this.setAttribute("position",new et(o,3)),this.setAttribute("normal",new et(c,3)),this.setAttribute("uv",new et(l,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.height,e.capSegments,e.radialSegments,e.heightSegments)}},Ol=class r extends Et{constructor(e=1,t=32,n=0,i=2*Math.PI){super(),this.type="CircleGeometry",this.parameters={radius:e,segments:t,thetaStart:n,thetaLength:i},t=Math.max(3,t);let s=[],a=[],o=[],c=[],l=new U,d=new Re;a.push(0,0,0),o.push(0,0,1),c.push(.5,.5);for(let p=0,f=3;p<=t;p++,f+=3){let m=n+p/t*i;l.x=e*Math.cos(m),l.y=e*Math.sin(m),a.push(l.x,l.y,l.z),o.push(0,0,1),d.x=(a[f]/e+1)/2,d.y=(a[f+1]/e+1)/2,c.push(d.x,d.y)}for(let p=1;p<=t;p++)s.push(p,p+1,0);this.setIndex(s),this.setAttribute("position",new et(a,3)),this.setAttribute("normal",new et(o,3)),this.setAttribute("uv",new et(c,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.segments,e.thetaStart,e.thetaLength)}},Qa=class r extends Et{constructor(e=1,t=1,n=1,i=32,s=1,a=!1,o=0,c=2*Math.PI){super(),this.type="CylinderGeometry",this.parameters={radiusTop:e,radiusBottom:t,height:n,radialSegments:i,heightSegments:s,openEnded:a,thetaStart:o,thetaLength:c};let l=this;i=Math.floor(i),s=Math.floor(s);let d=[],p=[],f=[],m=[],v=0,g=[],u=n/2,y=0;function x(T){let w=v,P=new Re,I=new U,W=0,Y=T===!0?e:t,z=T===!0?1:-1;for(let ae=1;ae<=i;ae++)p.push(0,u*z,0),f.push(0,z,0),m.push(.5,.5),v++;let se=v;for(let ae=0;ae<=i;ae++){let ee=ae/i*c+o,re=Math.cos(ee),ie=Math.sin(ee);I.x=Y*ie,I.y=u*z,I.z=Y*re,p.push(I.x,I.y,I.z),f.push(0,z,0),P.x=.5*re+.5,P.y=.5*ie*z+.5,m.push(P.x,P.y),v++}for(let ae=0;ae<i;ae++){let ee=w+ae,re=se+ae;T===!0?d.push(re,re+1,ee):d.push(re+1,re,ee),W+=3}l.addGroup(y,W,T===!0?1:2),y+=W}(function(){let T=new U,w=new U,P=0,I=(t-e)/n;for(let W=0;W<=s;W++){let Y=[],z=W/s,se=z*(t-e)+e;for(let ae=0;ae<=i;ae++){let ee=ae/i,re=ee*c+o,ie=Math.sin(re),oe=Math.cos(re);w.x=se*ie,w.y=-z*n+u,w.z=se*oe,p.push(w.x,w.y,w.z),T.set(ie,I,oe).normalize(),f.push(T.x,T.y,T.z),m.push(ee,1-z),Y.push(v++)}g.push(Y)}for(let W=0;W<i;W++)for(let Y=0;Y<s;Y++){let z=g[Y][W],se=g[Y+1][W],ae=g[Y+1][W+1],ee=g[Y][W+1];(e>0||Y!==0)&&(d.push(z,se,ee),P+=3),(t>0||Y!==s-1)&&(d.push(se,ae,ee),P+=3)}l.addGroup(y,P,0),y+=P})(),a===!1&&(e>0&&x(!0),t>0&&x(!1)),this.setIndex(d),this.setAttribute("position",new et(p,3)),this.setAttribute("normal",new et(f,3)),this.setAttribute("uv",new et(m,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radiusTop,e.radiusBottom,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},Fl=class r extends Qa{constructor(e=1,t=1,n=32,i=1,s=!1,a=0,o=2*Math.PI){super(0,e,t,n,i,s,a,o),this.type="ConeGeometry",this.parameters={radius:e,height:t,radialSegments:n,heightSegments:i,openEnded:s,thetaStart:a,thetaLength:o}}static fromJSON(e){return new r(e.radius,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},Tr=class r extends Et{constructor(e=[],t=[],n=1,i=0){super(),this.type="PolyhedronGeometry",this.parameters={vertices:e,indices:t,radius:n,detail:i};let s=[],a=[];function o(m,v,g,u){let y=u+1,x=[];for(let T=0;T<=y;T++){x[T]=[];let w=m.clone().lerp(g,T/y),P=v.clone().lerp(g,T/y),I=y-T;for(let W=0;W<=I;W++)x[T][W]=W===0&&T===y?w:w.clone().lerp(P,W/I)}for(let T=0;T<y;T++)for(let w=0;w<2*(y-T)-1;w++){let P=Math.floor(w/2);w%2==0?(c(x[T][P+1]),c(x[T+1][P]),c(x[T][P])):(c(x[T][P+1]),c(x[T+1][P+1]),c(x[T+1][P]))}}function c(m){s.push(m.x,m.y,m.z)}function l(m,v){let g=3*m;v.x=e[g+0],v.y=e[g+1],v.z=e[g+2]}function d(m,v,g,u){u<0&&m.x===1&&(a[v]=m.x-1),g.x===0&&g.z===0&&(a[v]=u/2/Math.PI+.5)}function p(m){return Math.atan2(m.z,-m.x)}function f(m){return Math.atan2(-m.y,Math.sqrt(m.x*m.x+m.z*m.z))}(function(m){let v=new U,g=new U,u=new U;for(let y=0;y<t.length;y+=3)l(t[y+0],v),l(t[y+1],g),l(t[y+2],u),o(v,g,u,m)})(i),function(m){let v=new U;for(let g=0;g<s.length;g+=3)v.x=s[g+0],v.y=s[g+1],v.z=s[g+2],v.normalize().multiplyScalar(m),s[g+0]=v.x,s[g+1]=v.y,s[g+2]=v.z}(n),function(){let m=new U;for(let v=0;v<s.length;v+=3){m.x=s[v+0],m.y=s[v+1],m.z=s[v+2];let g=p(m)/2/Math.PI+.5,u=f(m)/Math.PI+.5;a.push(g,1-u)}(function(){let v=new U,g=new U,u=new U,y=new U,x=new Re,T=new Re,w=new Re;for(let P=0,I=0;P<s.length;P+=9,I+=6){v.set(s[P+0],s[P+1],s[P+2]),g.set(s[P+3],s[P+4],s[P+5]),u.set(s[P+6],s[P+7],s[P+8]),x.set(a[I+0],a[I+1]),T.set(a[I+2],a[I+3]),w.set(a[I+4],a[I+5]),y.copy(v).add(g).add(u).divideScalar(3);let W=p(y);d(x,I+0,v,W),d(T,I+2,g,W),d(w,I+4,u,W)}})(),function(){for(let v=0;v<a.length;v+=6){let g=a[v+0],u=a[v+2],y=a[v+4],x=Math.max(g,u,y),T=Math.min(g,u,y);x>.9&&T<.1&&(g<.2&&(a[v+0]+=1),u<.2&&(a[v+2]+=1),y<.2&&(a[v+4]+=1))}}()}(),this.setAttribute("position",new et(s,3)),this.setAttribute("normal",new et(s.slice(),3)),this.setAttribute("uv",new et(a,2)),i===0?this.computeVertexNormals():this.normalizeNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.vertices,e.indices,e.radius,e.detail)}},Bl=class r extends Tr{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2,i=1/n;super([-1,-1,-1,-1,-1,1,-1,1,-1,-1,1,1,1,-1,-1,1,-1,1,1,1,-1,1,1,1,0,-i,-n,0,-i,n,0,i,-n,0,i,n,-i,-n,0,-i,n,0,i,-n,0,i,n,0,-n,0,-i,n,0,-i,-n,0,i,n,0,i],[3,11,7,3,7,15,3,15,13,7,19,17,7,17,6,7,6,15,17,4,8,17,8,10,17,10,6,8,0,16,8,16,2,8,2,10,0,12,1,0,1,18,0,18,16,6,10,2,6,2,13,6,13,15,2,16,18,2,18,3,2,3,13,18,1,9,18,9,11,18,11,3,4,14,12,4,12,0,4,0,8,11,9,5,11,5,19,11,19,7,19,5,14,19,14,4,19,4,17,1,12,14,1,14,5,1,5,9],e,t),this.type="DodecahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},fl=new U,ml=new U,Uh=new U,gl=new Ki,zl=class extends Et{constructor(e=null,t=1){if(super(),this.type="EdgesGeometry",this.parameters={geometry:e,thresholdAngle:t},e!==null){let i=Math.pow(10,4),s=Math.cos(Rs*t),a=e.getIndex(),o=e.getAttribute("position"),c=a?a.count:o.count,l=[0,0,0],d=["a","b","c"],p=new Array(3),f={},m=[];for(let v=0;v<c;v+=3){a?(l[0]=a.getX(v),l[1]=a.getX(v+1),l[2]=a.getX(v+2)):(l[0]=v,l[1]=v+1,l[2]=v+2);let{a:g,b:u,c:y}=gl;if(g.fromBufferAttribute(o,l[0]),u.fromBufferAttribute(o,l[1]),y.fromBufferAttribute(o,l[2]),gl.getNormal(Uh),p[0]=`${Math.round(g.x*i)},${Math.round(g.y*i)},${Math.round(g.z*i)}`,p[1]=`${Math.round(u.x*i)},${Math.round(u.y*i)},${Math.round(u.z*i)}`,p[2]=`${Math.round(y.x*i)},${Math.round(y.y*i)},${Math.round(y.z*i)}`,p[0]!==p[1]&&p[1]!==p[2]&&p[2]!==p[0])for(let x=0;x<3;x++){let T=(x+1)%3,w=p[x],P=p[T],I=gl[d[x]],W=gl[d[T]],Y=`${w}_${P}`,z=`${P}_${w}`;z in f&&f[z]?(Uh.dot(f[z].normal)<=s&&(m.push(I.x,I.y,I.z),m.push(W.x,W.y,W.z)),f[z]=null):Y in f||(f[Y]={index0:l[x],index1:l[T],normal:Uh.clone()})}}for(let v in f)if(f[v]){let{index0:g,index1:u}=f[v];fl.fromBufferAttribute(o,g),ml.fromBufferAttribute(o,u),m.push(fl.x,fl.y,fl.z),m.push(ml.x,ml.y,ml.z)}this.setAttribute("position",new et(m,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}},Jn=class{constructor(){this.type="Curve",this.arcLengthDivisions=200,this.needsUpdate=!1,this.cacheArcLengths=null}getPoint(){nt("Curve: .getPoint() not implemented.")}getPointAt(e,t){let n=this.getUtoTmapping(e);return this.getPoint(n,t)}getPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return t}getSpacedPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPointAt(n/e));return t}getLength(){let e=this.getLengths();return e[e.length-1]}getLengths(e=this.arcLengthDivisions){if(this.cacheArcLengths&&this.cacheArcLengths.length===e+1&&!this.needsUpdate)return this.cacheArcLengths;this.needsUpdate=!1;let t=[],n,i=this.getPoint(0),s=0;t.push(0);for(let a=1;a<=e;a++)n=this.getPoint(a/e),s+=n.distanceTo(i),t.push(s),i=n;return this.cacheArcLengths=t,t}updateArcLengths(){this.needsUpdate=!0,this.getLengths()}getUtoTmapping(e,t=null){let n=this.getLengths(),i=0,s=n.length,a;a=t||e*n[s-1];let o,c=0,l=s-1;for(;c<=l;)if(i=Math.floor(c+(l-c)/2),o=n[i]-a,o<0)c=i+1;else{if(!(o>0)){l=i;break}l=i-1}if(i=l,n[i]===a)return i/(s-1);let d=n[i];return(i+(a-d)/(n[i+1]-d))/(s-1)}getTangent(e,t){let i=e-1e-4,s=e+1e-4;i<0&&(i=0),s>1&&(s=1);let a=this.getPoint(i),o=this.getPoint(s),c=t||(a.isVector2?new Re:new U);return c.copy(o).sub(a).normalize(),c}getTangentAt(e,t){let n=this.getUtoTmapping(e);return this.getTangent(n,t)}computeFrenetFrames(e,t=!1){let n=new U,i=[],s=[],a=[],o=new U,c=new lt;for(let m=0;m<=e;m++){let v=m/e;i[m]=this.getTangentAt(v,new U)}s[0]=new U,a[0]=new U;let l=Number.MAX_VALUE,d=Math.abs(i[0].x),p=Math.abs(i[0].y),f=Math.abs(i[0].z);d<=l&&(l=d,n.set(1,0,0)),p<=l&&(l=p,n.set(0,1,0)),f<=l&&n.set(0,0,1),o.crossVectors(i[0],n).normalize(),s[0].crossVectors(i[0],o),a[0].crossVectors(i[0],s[0]);for(let m=1;m<=e;m++){if(s[m]=s[m-1].clone(),a[m]=a[m-1].clone(),o.crossVectors(i[m-1],i[m]),o.length()>Number.EPSILON){o.normalize();let v=Math.acos(mt(i[m-1].dot(i[m]),-1,1));s[m].applyMatrix4(c.makeRotationAxis(o,v))}a[m].crossVectors(i[m],s[m])}if(t===!0){let m=Math.acos(mt(s[0].dot(s[e]),-1,1));m/=e,i[0].dot(o.crossVectors(s[0],s[e]))>0&&(m=-m);for(let v=1;v<=e;v++)s[v].applyMatrix4(c.makeRotationAxis(i[v],m*v)),a[v].crossVectors(i[v],s[v])}return{tangents:i,normals:s,binormals:a}}clone(){return new this.constructor().copy(this)}copy(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}toJSON(){let e={metadata:{version:4.7,type:"Curve",generator:"Curve.toJSON"}};return e.arcLengthDivisions=this.arcLengthDivisions,e.type=this.type,e}fromJSON(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}},ks=class extends Jn{constructor(e=0,t=0,n=1,i=1,s=0,a=2*Math.PI,o=!1,c=0){super(),this.isEllipseCurve=!0,this.type="EllipseCurve",this.aX=e,this.aY=t,this.xRadius=n,this.yRadius=i,this.aStartAngle=s,this.aEndAngle=a,this.aClockwise=o,this.aRotation=c}getPoint(e,t=new Re){let n=t,i=2*Math.PI,s=this.aEndAngle-this.aStartAngle,a=Math.abs(s)<Number.EPSILON;for(;s<0;)s+=i;for(;s>i;)s-=i;s<Number.EPSILON&&(s=a?0:i),this.aClockwise!==!0||a||(s===i?s=-i:s-=i);let o=this.aStartAngle+e*s,c=this.aX+this.xRadius*Math.cos(o),l=this.aY+this.yRadius*Math.sin(o);if(this.aRotation!==0){let d=Math.cos(this.aRotation),p=Math.sin(this.aRotation),f=c-this.aX,m=l-this.aY;c=f*d-m*p+this.aX,l=f*p+m*d+this.aY}return n.set(c,l)}copy(e){return super.copy(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}toJSON(){let e=super.toJSON();return e.aX=this.aX,e.aY=this.aY,e.xRadius=this.xRadius,e.yRadius=this.yRadius,e.aStartAngle=this.aStartAngle,e.aEndAngle=this.aEndAngle,e.aClockwise=this.aClockwise,e.aRotation=this.aRotation,e}fromJSON(e){return super.fromJSON(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}},kl=class extends ks{constructor(e,t,n,i,s,a){super(e,t,n,n,i,s,a),this.isArcCurve=!0,this.type="ArcCurve"}};function id(){let r=0,e=0,t=0,n=0;function i(s,a,o,c){r=s,e=o,t=-3*s+3*a-2*o-c,n=2*s-2*a+o+c}return{initCatmullRom:function(s,a,o,c,l){i(a,o,l*(o-s),l*(c-a))},initNonuniformCatmullRom:function(s,a,o,c,l,d,p){let f=(a-s)/l-(o-s)/(l+d)+(o-a)/d,m=(o-a)/d-(c-a)/(d+p)+(c-o)/p;f*=d,m*=d,i(a,o,f,m)},calc:function(s){let a=s*s;return r+e*s+t*a+n*(a*s)}}}var _l=new U,Nh=new id,Oh=new id,Fh=new id,Vr=class extends Jn{constructor(e=[],t=!1,n="centripetal",i=.5){super(),this.isCatmullRomCurve3=!0,this.type="CatmullRomCurve3",this.points=e,this.closed=t,this.curveType=n,this.tension=i}getPoint(e,t=new U){let n=t,i=this.points,s=i.length,a=(s-(this.closed?0:1))*e,o,c,l=Math.floor(a),d=a-l;this.closed?l+=l>0?0:(Math.floor(Math.abs(l)/s)+1)*s:d===0&&l===s-1&&(l=s-2,d=1),this.closed||l>0?o=i[(l-1)%s]:(_l.subVectors(i[0],i[1]).add(i[0]),o=_l);let p=i[l%s],f=i[(l+1)%s];if(this.closed||l+2<s?c=i[(l+2)%s]:(_l.subVectors(i[s-1],i[s-2]).add(i[s-1]),c=_l),this.curveType==="centripetal"||this.curveType==="chordal"){let m=this.curveType==="chordal"?.5:.25,v=Math.pow(o.distanceToSquared(p),m),g=Math.pow(p.distanceToSquared(f),m),u=Math.pow(f.distanceToSquared(c),m);g<1e-4&&(g=1),v<1e-4&&(v=g),u<1e-4&&(u=g),Nh.initNonuniformCatmullRom(o.x,p.x,f.x,c.x,v,g,u),Oh.initNonuniformCatmullRom(o.y,p.y,f.y,c.y,v,g,u),Fh.initNonuniformCatmullRom(o.z,p.z,f.z,c.z,v,g,u)}else this.curveType==="catmullrom"&&(Nh.initCatmullRom(o.x,p.x,f.x,c.x,this.tension),Oh.initCatmullRom(o.y,p.y,f.y,c.y,this.tension),Fh.initCatmullRom(o.z,p.z,f.z,c.z,this.tension));return n.set(Nh.calc(d),Oh.calc(d),Fh.calc(d)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e.closed=this.closed,e.curveType=this.curveType,e.tension=this.tension,e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new U().fromArray(i))}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}};function Ap(r,e,t,n,i){let s=.5*(n-e),a=.5*(i-t),o=r*r;return(2*t-2*n+s+a)*(r*o)+(-3*t+3*n-2*s-a)*o+s*r+t}function Fa(r,e,t,n){return function(i,s){let a=1-i;return a*a*s}(r,e)+function(i,s){return 2*(1-i)*i*s}(r,t)+function(i,s){return i*i*s}(r,n)}function Ba(r,e,t,n,i){return function(s,a){let o=1-s;return o*o*o*a}(r,e)+function(s,a){let o=1-s;return 3*o*o*s*a}(r,t)+function(s,a){return 3*(1-s)*s*s*a}(r,n)+function(s,a){return s*s*s*a}(r,i)}var eo=class extends Jn{constructor(e=new Re,t=new Re,n=new Re,i=new Re){super(),this.isCubicBezierCurve=!0,this.type="CubicBezierCurve",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new Re){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(Ba(e,i.x,s.x,a.x,o.x),Ba(e,i.y,s.y,a.y,o.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},Hl=class extends Jn{constructor(e=new U,t=new U,n=new U,i=new U){super(),this.isCubicBezierCurve3=!0,this.type="CubicBezierCurve3",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new U){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(Ba(e,i.x,s.x,a.x,o.x),Ba(e,i.y,s.y,a.y,o.y),Ba(e,i.z,s.z,a.z,o.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},to=class extends Jn{constructor(e=new Re,t=new Re){super(),this.isLineCurve=!0,this.type="LineCurve",this.v1=e,this.v2=t}getPoint(e,t=new Re){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new Re){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Gl=class extends Jn{constructor(e=new U,t=new U){super(),this.isLineCurve3=!0,this.type="LineCurve3",this.v1=e,this.v2=t}getPoint(e,t=new U){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new U){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},no=class extends Jn{constructor(e=new Re,t=new Re,n=new Re){super(),this.isQuadraticBezierCurve=!0,this.type="QuadraticBezierCurve",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new Re){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Fa(e,i.x,s.x,a.x),Fa(e,i.y,s.y,a.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Wr=class extends Jn{constructor(e=new U,t=new U,n=new U){super(),this.isQuadraticBezierCurve3=!0,this.type="QuadraticBezierCurve3",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new U){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Fa(e,i.x,s.x,a.x),Fa(e,i.y,s.y,a.y),Fa(e,i.z,s.z,a.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},io=class extends Jn{constructor(e=[]){super(),this.isSplineCurve=!0,this.type="SplineCurve",this.points=e}getPoint(e,t=new Re){let n=t,i=this.points,s=(i.length-1)*e,a=Math.floor(s),o=s-a,c=i[a===0?a:a-1],l=i[a],d=i[a>i.length-2?i.length-1:a+1],p=i[a>i.length-3?i.length-1:a+2];return n.set(Ap(o,c.x,l.x,d.x,p.x),Ap(o,c.y,l.y,d.y,p.y)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new Re().fromArray(i))}return this}},Vl=Object.freeze({__proto__:null,ArcCurve:kl,CatmullRomCurve3:Vr,CubicBezierCurve:eo,CubicBezierCurve3:Hl,EllipseCurve:ks,LineCurve:to,LineCurve3:Gl,QuadraticBezierCurve:no,QuadraticBezierCurve3:Wr,SplineCurve:io}),Wl=class extends Jn{constructor(){super(),this.type="CurvePath",this.curves=[],this.autoClose=!1}add(e){this.curves.push(e)}closePath(){let e=this.curves[0].getPoint(0),t=this.curves[this.curves.length-1].getPoint(1);if(!e.equals(t)){let n=e.isVector2===!0?"LineCurve":"LineCurve3";this.curves.push(new Vl[n](t,e))}return this}getPoint(e,t){let n=e*this.getLength(),i=this.getCurveLengths(),s=0;for(;s<i.length;){if(i[s]>=n){let a=i[s]-n,o=this.curves[s],c=o.getLength(),l=c===0?0:1-a/c;return o.getPointAt(l,t)}s++}return null}getLength(){let e=this.getCurveLengths();return e[e.length-1]}updateArcLengths(){this.needsUpdate=!0,this.cacheLengths=null,this.getCurveLengths()}getCurveLengths(){if(this.cacheLengths&&this.cacheLengths.length===this.curves.length)return this.cacheLengths;let e=[],t=0;for(let n=0,i=this.curves.length;n<i;n++)t+=this.curves[n].getLength(),e.push(t);return this.cacheLengths=e,e}getSpacedPoints(e=40){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return this.autoClose&&t.push(t[0]),t}getPoints(e=12){let t=[],n;for(let i=0,s=this.curves;i<s.length;i++){let a=s[i],o=a.isEllipseCurve?2*e:a.isLineCurve||a.isLineCurve3?1:a.isSplineCurve?e*a.points.length:e,c=a.getPoints(o);for(let l=0;l<c.length;l++){let d=c[l];n&&n.equals(d)||(t.push(d),n=d)}}return this.autoClose&&t.length>1&&!t[t.length-1].equals(t[0])&&t.push(t[0]),t}copy(e){super.copy(e),this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(i.clone())}return this.autoClose=e.autoClose,this}toJSON(){let e=super.toJSON();e.autoClose=this.autoClose,e.curves=[];for(let t=0,n=this.curves.length;t<n;t++){let i=this.curves[t];e.curves.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.autoClose=e.autoClose,this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(new Vl[i.type]().fromJSON(i))}return this}},ro=class extends Wl{constructor(e){super(),this.type="Path",this.currentPoint=new Re,e&&this.setFromPoints(e)}setFromPoints(e){this.moveTo(e[0].x,e[0].y);for(let t=1,n=e.length;t<n;t++)this.lineTo(e[t].x,e[t].y);return this}moveTo(e,t){return this.currentPoint.set(e,t),this}lineTo(e,t){let n=new to(this.currentPoint.clone(),new Re(e,t));return this.curves.push(n),this.currentPoint.set(e,t),this}quadraticCurveTo(e,t,n,i){let s=new no(this.currentPoint.clone(),new Re(e,t),new Re(n,i));return this.curves.push(s),this.currentPoint.set(n,i),this}bezierCurveTo(e,t,n,i,s,a){let o=new eo(this.currentPoint.clone(),new Re(e,t),new Re(n,i),new Re(s,a));return this.curves.push(o),this.currentPoint.set(s,a),this}splineThru(e){let t=[this.currentPoint.clone()].concat(e),n=new io(t);return this.curves.push(n),this.currentPoint.copy(e[e.length-1]),this}arc(e,t,n,i,s,a){let o=this.currentPoint.x,c=this.currentPoint.y;return this.absarc(e+o,t+c,n,i,s,a),this}absarc(e,t,n,i,s,a){return this.absellipse(e,t,n,n,i,s,a),this}ellipse(e,t,n,i,s,a,o,c){let l=this.currentPoint.x,d=this.currentPoint.y;return this.absellipse(e+l,t+d,n,i,s,a,o,c),this}absellipse(e,t,n,i,s,a,o,c){let l=new ks(e,t,n,i,s,a,o,c);if(this.curves.length>0){let p=l.getPoint(0);p.equals(this.currentPoint)||this.lineTo(p.x,p.y)}this.curves.push(l);let d=l.getPoint(1);return this.currentPoint.copy(d),this}copy(e){return super.copy(e),this.currentPoint.copy(e.currentPoint),this}toJSON(){let e=super.toJSON();return e.currentPoint=this.currentPoint.toArray(),e}fromJSON(e){return super.fromJSON(e),this.currentPoint.fromArray(e.currentPoint),this}},so=class extends ro{constructor(e){super(e),this.uuid=$r(),this.type="Shape",this.holes=[]}getPointsHoles(e){let t=[];for(let n=0,i=this.holes.length;n<i;n++)t[n]=this.holes[n].getPoints(e);return t}extractPoints(e){return{shape:this.getPoints(e),holes:this.getPointsHoles(e)}}copy(e){super.copy(e),this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.uuid=this.uuid,e.holes=[];for(let t=0,n=this.holes.length;t<n;t++){let i=this.holes[t];e.holes.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.uuid=e.uuid,this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(new ro().fromJSON(i))}return this}};function a0(r,e,t=2){let n=e&&e.length,i=n?e[0]*t:r.length,s=Cp(r,0,i,t,!0),a=[];if(!s||s.next===s.prev)return a;let o,c,l;if(n&&(s=function(d,p,f,m){let v=[];for(let g=0,u=p.length;g<u;g++){let y=Cp(d,p[g]*m,g<u-1?p[g+1]*m:d.length,m,!1);y===y.next&&(y.steiner=!0),v.push(f0(y))}v.sort(u0);for(let g=0;g<v.length;g++)f=d0(v[g],f);return f}(r,e,s,t)),r.length>80*t){o=r[0],c=r[1];let d=o,p=c;for(let f=t;f<i;f+=t){let m=r[f],v=r[f+1];m<o&&(o=m),v<c&&(c=v),m>d&&(d=m),v>p&&(p=v)}l=Math.max(d-o,p-c),l=l!==0?32767/l:0}return ao(s,a,t,o,c,l,0),a}function Cp(r,e,t,n,i){let s;if(i===function(a,o,c,l){let d=0;for(let p=o,f=c-l;p<c;p+=l)d+=(a[f]-a[p])*(a[p+1]+a[f+1]),f=p;return d}(r,e,t,n)>0)for(let a=e;a<t;a+=n)s=Rp(a/n|0,r[a],r[a+1],s);else for(let a=t-n;a>=e;a-=n)s=Rp(a/n|0,r[a],r[a+1],s);return s&&Hs(s,s.next)&&(lo(s),s=s.next),s}function jr(r,e){if(!r)return r;e||(e=r);let t,n=r;do if(t=!1,n.steiner||!Hs(n,n.next)&&Vt(n.prev,n,n.next)!==0)n=n.next;else{if(lo(n),n=e=n.prev,n===n.next)break;t=!0}while(t||n!==e);return e}function ao(r,e,t,n,i,s,a){if(!r)return;!a&&s&&function(c,l,d,p){let f=c;do f.z===0&&(f.z=Yh(f.x,f.y,l,d,p)),f.prevZ=f.prev,f.nextZ=f.next,f=f.next;while(f!==c);f.prevZ.nextZ=null,f.prevZ=null,function(m){let v,g=1;do{let u,y=m;m=null;let x=null;for(v=0;y;){v++;let T=y,w=0;for(let I=0;I<g&&(w++,T=T.nextZ,T);I++);let P=g;for(;w>0||P>0&&T;)w!==0&&(P===0||!T||y.z<=T.z)?(u=y,y=y.nextZ,w--):(u=T,T=T.nextZ,P--),x?x.nextZ=u:m=u,u.prevZ=x,x=u;y=T}x.nextZ=null,g*=2}while(v>1)}(f)}(r,n,i,s);let o=r;for(;r.prev!==r.next;){let c=r.prev,l=r.next;if(s?l0(r,n,i,s):o0(r))e.push(c.i,r.i,l.i),lo(r),r=l.next,o=l.next;else if((r=l)===o){a?a===1?ao(r=c0(jr(r),e),e,t,n,i,s,2):a===2&&h0(r,e,t,n,i,s):ao(jr(r),e,t,n,i,s,1);break}}}function o0(r){let e=r.prev,t=r,n=r.next;if(Vt(e,t,n)>=0)return!1;let i=e.x,s=t.x,a=n.x,o=e.y,c=t.y,l=n.y,d=Math.min(i,s,a),p=Math.min(o,c,l),f=Math.max(i,s,a),m=Math.max(o,c,l),v=n.next;for(;v!==e;){if(v.x>=d&&v.x<=f&&v.y>=p&&v.y<=m&&Na(i,o,s,c,a,l,v.x,v.y)&&Vt(v.prev,v,v.next)>=0)return!1;v=v.next}return!0}function l0(r,e,t,n){let i=r.prev,s=r,a=r.next;if(Vt(i,s,a)>=0)return!1;let o=i.x,c=s.x,l=a.x,d=i.y,p=s.y,f=a.y,m=Math.min(o,c,l),v=Math.min(d,p,f),g=Math.max(o,c,l),u=Math.max(d,p,f),y=Yh(m,v,e,t,n),x=Yh(g,u,e,t,n),T=r.prevZ,w=r.nextZ;for(;T&&T.z>=y&&w&&w.z<=x;){if(T.x>=m&&T.x<=g&&T.y>=v&&T.y<=u&&T!==i&&T!==a&&Na(o,d,c,p,l,f,T.x,T.y)&&Vt(T.prev,T,T.next)>=0||(T=T.prevZ,w.x>=m&&w.x<=g&&w.y>=v&&w.y<=u&&w!==i&&w!==a&&Na(o,d,c,p,l,f,w.x,w.y)&&Vt(w.prev,w,w.next)>=0))return!1;w=w.nextZ}for(;T&&T.z>=y;){if(T.x>=m&&T.x<=g&&T.y>=v&&T.y<=u&&T!==i&&T!==a&&Na(o,d,c,p,l,f,T.x,T.y)&&Vt(T.prev,T,T.next)>=0)return!1;T=T.prevZ}for(;w&&w.z<=x;){if(w.x>=m&&w.x<=g&&w.y>=v&&w.y<=u&&w!==i&&w!==a&&Na(o,d,c,p,l,f,w.x,w.y)&&Vt(w.prev,w,w.next)>=0)return!1;w=w.nextZ}return!0}function c0(r,e){let t=r;do{let n=t.prev,i=t.next.next;!Hs(n,i)&&Pf(n,t,t.next,i)&&oo(n,i)&&oo(i,n)&&(e.push(n.i,t.i,i.i),lo(t),lo(t.next),t=r=i),t=t.next}while(t!==r);return jr(t)}function h0(r,e,t,n,i,s){let a=r;do{let o=a.next.next;for(;o!==a.prev;){if(a.i!==o.i&&m0(a,o)){let c=If(a,o);return a=jr(a,a.next),c=jr(c,c.next),ao(a,e,t,n,i,s,0),void ao(c,e,t,n,i,s,0)}o=o.next}a=a.next}while(a!==r)}function u0(r,e){let t=r.x-e.x;return t===0&&(t=r.y-e.y,t===0)&&(t=(r.next.y-r.y)/(r.next.x-r.x)-(e.next.y-e.y)/(e.next.x-e.x)),t}function d0(r,e){let t=function(i,s){let a=s,o=i.x,c=i.y,l,d=-1/0;if(Hs(i,a))return a;do{if(Hs(i,a.next))return a.next;if(c<=a.y&&c>=a.next.y&&a.next.y!==a.y){let g=a.x+(c-a.y)*(a.next.x-a.x)/(a.next.y-a.y);if(g<=o&&g>d&&(d=g,l=a.x<a.next.x?a:a.next,g===o))return l}a=a.next}while(a!==s);if(!l)return null;let p=l,f=l.x,m=l.y,v=1/0;a=l;do{if(o>=a.x&&a.x>=f&&o!==a.x&&Rf(c<m?o:d,c,f,m,c<m?d:o,c,a.x,a.y)){let g=Math.abs(c-a.y)/(o-a.x);oo(a,i)&&(g<v||g===v&&(a.x>l.x||a.x===l.x&&p0(l,a)))&&(l=a,v=g)}a=a.next}while(a!==p);return l}(r,e);if(!t)return e;let n=If(t,r);return jr(n,n.next),jr(t,t.next)}function p0(r,e){return Vt(r.prev,r,e.prev)<0&&Vt(e.next,r,r.next)<0}function Yh(r,e,t,n,i){return(r=1431655765&((r=858993459&((r=252645135&((r=16711935&((r=(r-t)*i|0)|r<<8))|r<<4))|r<<2))|r<<1))|(e=1431655765&((e=858993459&((e=252645135&((e=16711935&((e=(e-n)*i|0)|e<<8))|e<<4))|e<<2))|e<<1))<<1}function f0(r){let e=r,t=r;do(e.x<t.x||e.x===t.x&&e.y<t.y)&&(t=e),e=e.next;while(e!==r);return t}function Rf(r,e,t,n,i,s,a,o){return(i-a)*(e-o)>=(r-a)*(s-o)&&(r-a)*(n-o)>=(t-a)*(e-o)&&(t-a)*(s-o)>=(i-a)*(n-o)}function Na(r,e,t,n,i,s,a,o){return!(r===a&&e===o)&&Rf(r,e,t,n,i,s,a,o)}function m0(r,e){return r.next.i!==e.i&&r.prev.i!==e.i&&!function(t,n){let i=t;do{if(i.i!==t.i&&i.next.i!==t.i&&i.i!==n.i&&i.next.i!==n.i&&Pf(i,i.next,t,n))return!0;i=i.next}while(i!==t);return!1}(r,e)&&(oo(r,e)&&oo(e,r)&&function(t,n){let i=t,s=!1,a=(t.x+n.x)/2,o=(t.y+n.y)/2;do i.y>o!=i.next.y>o&&i.next.y!==i.y&&a<(i.next.x-i.x)*(o-i.y)/(i.next.y-i.y)+i.x&&(s=!s),i=i.next;while(i!==t);return s}(r,e)&&(Vt(r.prev,r,e.prev)||Vt(r,e.prev,e))||Hs(r,e)&&Vt(r.prev,r,r.next)>0&&Vt(e.prev,e,e.next)>0)}function Vt(r,e,t){return(e.y-r.y)*(t.x-e.x)-(e.x-r.x)*(t.y-e.y)}function Hs(r,e){return r.x===e.x&&r.y===e.y}function Pf(r,e,t,n){let i=yl(Vt(r,e,t)),s=yl(Vt(r,e,n)),a=yl(Vt(t,n,r)),o=yl(Vt(t,n,e));return i!==s&&a!==o||!(i!==0||!vl(r,t,e))||!(s!==0||!vl(r,n,e))||!(a!==0||!vl(t,r,n))||!(o!==0||!vl(t,e,n))}function vl(r,e,t){return e.x<=Math.max(r.x,t.x)&&e.x>=Math.min(r.x,t.x)&&e.y<=Math.max(r.y,t.y)&&e.y>=Math.min(r.y,t.y)}function yl(r){return r>0?1:r<0?-1:0}function oo(r,e){return Vt(r.prev,r,r.next)<0?Vt(r,e,r.next)>=0&&Vt(r,r.prev,e)>=0:Vt(r,e,r.prev)<0||Vt(r,r.next,e)<0}function If(r,e){let t=Zh(r.i,r.x,r.y),n=Zh(e.i,e.x,e.y),i=r.next,s=e.prev;return r.next=e,e.prev=r,t.next=i,i.prev=t,n.next=t,t.prev=n,s.next=n,n.prev=s,n}function Rp(r,e,t,n){let i=Zh(r,e,t);return n?(i.next=n.next,i.prev=n,n.next.prev=i,n.next=i):(i.prev=i,i.next=i),i}function lo(r){r.next.prev=r.prev,r.prev.next=r.next,r.prevZ&&(r.prevZ.nextZ=r.nextZ),r.nextZ&&(r.nextZ.prevZ=r.prevZ)}function Zh(r,e,t){return{i:r,x:e,y:t,prev:null,next:null,z:0,prevZ:null,nextZ:null,steiner:!1}}var Jh=class{static triangulate(e,t,n=2){return a0(e,t,n)}},Ii=class r{static area(e){let t=e.length,n=0;for(let i=t-1,s=0;s<t;i=s++)n+=e[i].x*e[s].y-e[s].x*e[i].y;return .5*n}static isClockWise(e){return r.area(e)<0}static triangulateShape(e,t){let n=[],i=[],s=[];Pp(e),Ip(n,e);let a=e.length;t.forEach(Pp);for(let c=0;c<t.length;c++)i.push(a),a+=t[c].length,Ip(n,t[c]);let o=Jh.triangulate(n,i);for(let c=0;c<o.length;c+=3)s.push(o.slice(c,c+3));return s}};function Pp(r){let e=r.length;e>2&&r[e-1].equals(r[0])&&r.pop()}function Ip(r,e){for(let t=0;t<e.length;t++)r.push(e[t].x),r.push(e[t].y)}var jl=class r extends Et{constructor(e=new so([new Re(.5,.5),new Re(-.5,.5),new Re(-.5,-.5),new Re(.5,-.5)]),t={}){super(),this.type="ExtrudeGeometry",this.parameters={shapes:e,options:t},e=Array.isArray(e)?e:[e];let n=this,i=[],s=[];for(let o=0,c=e.length;o<c;o++)a(e[o]);function a(o){let c=[],l=t.curveSegments!==void 0?t.curveSegments:12,d=t.steps!==void 0?t.steps:1,p=t.depth!==void 0?t.depth:1,f=t.bevelEnabled===void 0||t.bevelEnabled,m=t.bevelThickness!==void 0?t.bevelThickness:.2,v=t.bevelSize!==void 0?t.bevelSize:m-.1,g=t.bevelOffset!==void 0?t.bevelOffset:0,u=t.bevelSegments!==void 0?t.bevelSegments:3,y=t.extrudePath,x=t.UVGenerator!==void 0?t.UVGenerator:g0,T,w,P,I,W,Y=!1;if(y){T=y.getSpacedPoints(d),Y=!0,f=!1;let X=!!y.isCatmullRomCurve3&&y.closed;w=y.computeFrenetFrames(d,X),P=new U,I=new U,W=new U}f||(u=0,m=0,v=0,g=0);let z=o.extractPoints(l),se=z.shape,ae=z.holes;if(!Ii.isClockWise(se)){se=se.reverse();for(let X=0,C=ae.length;X<C;X++){let k=ae[X];Ii.isClockWise(k)&&(ae[X]=k.reverse())}}function ee(X){let C=10000000000000001e-36,k=X[0];for(let Z=1;Z<=X.length;Z++){let G=Z%X.length,E=X[G],H=E.x-k.x,L=E.y-k.y,R=H*H+L*L,B=Math.max(Math.abs(E.x),Math.abs(E.y),Math.abs(k.x),Math.abs(k.y));R<=C*B*B?(X.splice(G,1),Z--):k=E}}ee(se),ae.forEach(ee);let re=ae.length,ie=se;for(let X=0;X<re;X++){let C=ae[X];se=se.concat(C)}function oe(X,C,k){return C||ot("ExtrudeGeometry: vec does not exist"),X.clone().addScaledVector(C,k)}let ue=se.length;function K(X,C,k){let Z,G,E,H=X.x-C.x,L=X.y-C.y,R=k.x-X.x,B=k.y-X.y,O=H*H+L*L,j=H*B-L*R;if(Math.abs(j)>Number.EPSILON){let he=Math.sqrt(O),we=Math.sqrt(R*R+B*B),ye=C.x-L/he,De=C.y+H/he,xe=((k.x-B/we-ye)*B-(k.y+R/we-De)*R)/(H*B-L*R);Z=ye+H*xe-X.x,G=De+L*xe-X.y;let ce=Z*Z+G*G;if(ce<=2)return new Re(Z,G);E=Math.sqrt(ce/2)}else{let he=!1;H>Number.EPSILON?R>Number.EPSILON&&(he=!0):H<-Number.EPSILON?R<-Number.EPSILON&&(he=!0):Math.sign(L)===Math.sign(B)&&(he=!0),he?(Z=-L,G=H,E=Math.sqrt(O)):(Z=H,G=L,E=Math.sqrt(O/2))}return new Re(Z/E,G/E)}let fe=[];for(let X=0,C=ie.length,k=C-1,Z=X+1;X<C;X++,k++,Z++)k===C&&(k=0),Z===C&&(Z=0),fe[X]=K(ie[X],ie[k],ie[Z]);let ve=[],Ce,Ue,Be=fe.concat();for(let X=0,C=re;X<C;X++){let k=ae[X];Ce=[];for(let Z=0,G=k.length,E=G-1,H=Z+1;Z<G;Z++,E++,H++)E===G&&(E=0),H===G&&(H=0),Ce[Z]=K(k[Z],k[E],k[H]);ve.push(Ce),Be=Be.concat(Ce)}if(u===0)Ue=Ii.triangulateShape(ie,ae);else{let X=[],C=[];for(let k=0;k<u;k++){let Z=k/u,G=m*Math.cos(Z*Math.PI/2),E=v*Math.sin(Z*Math.PI/2)+g;for(let H=0,L=ie.length;H<L;H++){let R=oe(ie[H],fe[H],E);Xe(R.x,R.y,-G),Z===0&&X.push(R)}for(let H=0,L=re;H<L;H++){let R=ae[H];Ce=ve[H];let B=[];for(let O=0,j=R.length;O<j;O++){let he=oe(R[O],Ce[O],E);Xe(he.x,he.y,-G),Z===0&&B.push(he)}Z===0&&C.push(B)}}Ue=Ii.triangulateShape(X,C)}let be=Ue.length,Pe=v+g;for(let X=0;X<ue;X++){let C=f?oe(se[X],Be[X],Pe):se[X];Y?(I.copy(w.normals[0]).multiplyScalar(C.x),P.copy(w.binormals[0]).multiplyScalar(C.y),W.copy(T[0]).add(I).add(P),Xe(W.x,W.y,W.z)):Xe(C.x,C.y,0)}for(let X=1;X<=d;X++)for(let C=0;C<ue;C++){let k=f?oe(se[C],Be[C],Pe):se[C];Y?(I.copy(w.normals[X]).multiplyScalar(k.x),P.copy(w.binormals[X]).multiplyScalar(k.y),W.copy(T[X]).add(I).add(P),Xe(W.x,W.y,W.z)):Xe(k.x,k.y,p/d*X)}for(let X=u-1;X>=0;X--){let C=X/u,k=m*Math.cos(C*Math.PI/2),Z=v*Math.sin(C*Math.PI/2)+g;for(let G=0,E=ie.length;G<E;G++){let H=oe(ie[G],fe[G],Z);Xe(H.x,H.y,p+k)}for(let G=0,E=ae.length;G<E;G++){let H=ae[G];Ce=ve[G];for(let L=0,R=H.length;L<R;L++){let B=oe(H[L],Ce[L],Z);Y?Xe(B.x,B.y+T[d-1].y,T[d-1].x+k):Xe(B.x,B.y,p+k)}}}function Ne(X,C){let k=X.length;for(;--k>=0;){let Z=k,G=k-1;G<0&&(G=X.length-1);for(let E=0,H=d+2*u;E<H;E++){let L=ue*E,R=ue*(E+1);N(C+Z+L,C+G+L,C+G+R,C+Z+R)}}}function Xe(X,C,k){c.push(X),c.push(C),c.push(k)}function Ve(X,C,k){D(X),D(C),D(k);let Z=i.length/3,G=x.generateTopUV(n,i,Z-3,Z-2,Z-1);Q(G[0]),Q(G[1]),Q(G[2])}function N(X,C,k,Z){D(X),D(C),D(Z),D(C),D(k),D(Z);let G=i.length/3,E=x.generateSideWallUV(n,i,G-6,G-3,G-2,G-1);Q(E[0]),Q(E[1]),Q(E[3]),Q(E[1]),Q(E[2]),Q(E[3])}function D(X){i.push(c[3*X+0]),i.push(c[3*X+1]),i.push(c[3*X+2])}function Q(X){s.push(X.x),s.push(X.y)}(function(){let X=i.length/3;if(f){let C=0,k=ue*C;for(let Z=0;Z<be;Z++){let G=Ue[Z];Ve(G[2]+k,G[1]+k,G[0]+k)}C=d+2*u,k=ue*C;for(let Z=0;Z<be;Z++){let G=Ue[Z];Ve(G[0]+k,G[1]+k,G[2]+k)}}else{for(let C=0;C<be;C++){let k=Ue[C];Ve(k[2],k[1],k[0])}for(let C=0;C<be;C++){let k=Ue[C];Ve(k[0]+ue*d,k[1]+ue*d,k[2]+ue*d)}}n.addGroup(X,i.length/3-X,0)})(),function(){let X=i.length/3,C=0;Ne(ie,C),C+=ie.length;for(let k=0,Z=ae.length;k<Z;k++){let G=ae[k];Ne(G,C),C+=G.length}n.addGroup(X,i.length/3-X,1)}()}this.setAttribute("position",new et(i,3)),this.setAttribute("uv",new et(s,2)),this.computeVertexNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n,i){if(i.shapes=[],Array.isArray(t))for(let s=0,a=t.length;s<a;s++){let o=t[s];i.shapes.push(o.uuid)}else i.shapes.push(t.uuid);return i.options=Object.assign({},n),n.extrudePath!==void 0&&(i.options.extrudePath=n.extrudePath.toJSON()),i}(this.parameters.shapes,this.parameters.options,e)}static fromJSON(e,t){let n=[];for(let s=0,a=e.shapes.length;s<a;s++){let o=t[e.shapes[s]];n.push(o)}let i=e.options.extrudePath;return i!==void 0&&(e.options.extrudePath=new Vl[i.type]().fromJSON(i)),new r(n,e.options)}},g0={generateTopUV:function(r,e,t,n,i){let s=e[3*t],a=e[3*t+1],o=e[3*n],c=e[3*n+1],l=e[3*i],d=e[3*i+1];return[new Re(s,a),new Re(o,c),new Re(l,d)]},generateSideWallUV:function(r,e,t,n,i,s){let a=e[3*t],o=e[3*t+1],c=e[3*t+2],l=e[3*n],d=e[3*n+1],p=e[3*n+2],f=e[3*i],m=e[3*i+1],v=e[3*i+2],g=e[3*s],u=e[3*s+1],y=e[3*s+2];return Math.abs(o-d)<Math.abs(a-l)?[new Re(a,1-c),new Re(l,1-p),new Re(f,1-v),new Re(g,1-y)]:[new Re(o,1-c),new Re(d,1-p),new Re(m,1-v),new Re(u,1-y)]}},Xl=class r extends Tr{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2;super([-1,n,0,1,n,0,-1,-n,0,1,-n,0,0,-1,n,0,1,n,0,-1,-n,0,1,-n,n,0,-1,n,0,1,-n,0,-1,-n,0,1],[0,11,5,0,5,1,0,1,7,0,7,10,0,10,11,1,5,9,5,11,4,11,10,2,10,7,6,7,1,8,3,9,4,3,4,2,3,2,6,3,6,8,3,8,9,4,9,5,2,4,11,6,2,10,8,6,7,9,8,1],e,t),this.type="IcosahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},ql=class r extends Et{constructor(e=[new Re(0,-.5),new Re(.5,0),new Re(0,.5)],t=12,n=0,i=2*Math.PI){super(),this.type="LatheGeometry",this.parameters={points:e,segments:t,phiStart:n,phiLength:i},t=Math.floor(t),i=mt(i,0,2*Math.PI);let s=[],a=[],o=[],c=[],l=[],d=1/t,p=new U,f=new Re,m=new U,v=new U,g=new U,u=0,y=0;for(let x=0;x<=e.length-1;x++)switch(x){case 0:u=e[x+1].x-e[x].x,y=e[x+1].y-e[x].y,m.x=1*y,m.y=-u,m.z=0*y,g.copy(m),m.normalize(),c.push(m.x,m.y,m.z);break;case e.length-1:c.push(g.x,g.y,g.z);break;default:u=e[x+1].x-e[x].x,y=e[x+1].y-e[x].y,m.x=1*y,m.y=-u,m.z=0*y,v.copy(m),m.x+=g.x,m.y+=g.y,m.z+=g.z,m.normalize(),c.push(m.x,m.y,m.z),g.copy(v)}for(let x=0;x<=t;x++){let T=n+x*d*i,w=Math.sin(T),P=Math.cos(T);for(let I=0;I<=e.length-1;I++){p.x=e[I].x*w,p.y=e[I].y,p.z=e[I].x*P,a.push(p.x,p.y,p.z),f.x=x/t,f.y=I/(e.length-1),o.push(f.x,f.y);let W=c[3*I+0]*w,Y=c[3*I+1],z=c[3*I+0]*P;l.push(W,Y,z)}}for(let x=0;x<t;x++)for(let T=0;T<e.length-1;T++){let w=T+x*e.length,P=w,I=w+e.length,W=w+e.length+1,Y=w+1;s.push(P,I,Y),s.push(W,Y,I)}this.setIndex(s),this.setAttribute("position",new et(a,3)),this.setAttribute("uv",new et(o,2)),this.setAttribute("normal",new et(l,3))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.points,e.segments,e.phiStart,e.phiLength)}},Yl=class r extends Tr{constructor(e=1,t=0){super([1,0,0,-1,0,0,0,1,0,0,-1,0,0,0,1,0,0,-1],[0,2,4,0,4,3,0,3,5,0,5,2,1,2,5,1,5,3,1,3,4,1,4,2],e,t),this.type="OctahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Sn=class r extends Et{constructor(e=1,t=1,n=1,i=1){super(),this.type="PlaneGeometry",this.parameters={width:e,height:t,widthSegments:n,heightSegments:i};let s=e/2,a=t/2,o=Math.floor(n),c=Math.floor(i),l=o+1,d=c+1,p=e/o,f=t/c,m=[],v=[],g=[],u=[];for(let y=0;y<d;y++){let x=y*f-a;for(let T=0;T<l;T++){let w=T*p-s;v.push(w,-x,0),g.push(0,0,1),u.push(T/o),u.push(1-y/c)}}for(let y=0;y<c;y++)for(let x=0;x<o;x++){let T=x+l*y,w=x+l*(y+1),P=x+1+l*(y+1),I=x+1+l*y;m.push(T,w,I),m.push(w,P,I)}this.setIndex(m),this.setAttribute("position",new et(v,3)),this.setAttribute("normal",new et(g,3)),this.setAttribute("uv",new et(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.widthSegments,e.heightSegments)}},Zl=class r extends Et{constructor(e=.5,t=1,n=32,i=1,s=0,a=2*Math.PI){super(),this.type="RingGeometry",this.parameters={innerRadius:e,outerRadius:t,thetaSegments:n,phiSegments:i,thetaStart:s,thetaLength:a},n=Math.max(3,n);let o=[],c=[],l=[],d=[],p=e,f=(t-e)/(i=Math.max(1,i)),m=new U,v=new Re;for(let g=0;g<=i;g++){for(let u=0;u<=n;u++){let y=s+u/n*a;m.x=p*Math.cos(y),m.y=p*Math.sin(y),c.push(m.x,m.y,m.z),l.push(0,0,1),v.x=(m.x/t+1)/2,v.y=(m.y/t+1)/2,d.push(v.x,v.y)}p+=f}for(let g=0;g<i;g++){let u=g*(n+1);for(let y=0;y<n;y++){let x=y+u,T=x,w=x+n+1,P=x+n+2,I=x+1;o.push(T,w,I),o.push(w,P,I)}}this.setIndex(o),this.setAttribute("position",new et(c,3)),this.setAttribute("normal",new et(l,3)),this.setAttribute("uv",new et(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.innerRadius,e.outerRadius,e.thetaSegments,e.phiSegments,e.thetaStart,e.thetaLength)}},Jl=class r extends Et{constructor(e=new so([new Re(0,.5),new Re(-.5,-.5),new Re(.5,-.5)]),t=12){super(),this.type="ShapeGeometry",this.parameters={shapes:e,curveSegments:t};let n=[],i=[],s=[],a=[],o=0,c=0;if(Array.isArray(e)===!1)l(e);else for(let d=0;d<e.length;d++)l(e[d]),this.addGroup(o,c,d),o+=c,c=0;function l(d){let p=i.length/3,f=d.extractPoints(t),m=f.shape,v=f.holes;Ii.isClockWise(m)===!1&&(m=m.reverse());for(let u=0,y=v.length;u<y;u++){let x=v[u];Ii.isClockWise(x)===!0&&(v[u]=x.reverse())}let g=Ii.triangulateShape(m,v);for(let u=0,y=v.length;u<y;u++){let x=v[u];m=m.concat(x)}for(let u=0,y=m.length;u<y;u++){let x=m[u];i.push(x.x,x.y,0),s.push(0,0,1),a.push(x.x,x.y)}for(let u=0,y=g.length;u<y;u++){let x=g[u],T=x[0]+p,w=x[1]+p,P=x[2]+p;n.push(T,w,P),c+=3}}this.setIndex(n),this.setAttribute("position",new et(i,3)),this.setAttribute("normal",new et(s,3)),this.setAttribute("uv",new et(a,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n){if(n.shapes=[],Array.isArray(t))for(let i=0,s=t.length;i<s;i++){let a=t[i];n.shapes.push(a.uuid)}else n.shapes.push(t.uuid);return n}(this.parameters.shapes,e)}static fromJSON(e,t){let n=[];for(let i=0,s=e.shapes.length;i<s;i++){let a=t[e.shapes[i]];n.push(a)}return new r(n,e.curveSegments)}},Kl=class r extends Et{constructor(e=1,t=32,n=16,i=0,s=2*Math.PI,a=0,o=Math.PI){super(),this.type="SphereGeometry",this.parameters={radius:e,widthSegments:t,heightSegments:n,phiStart:i,phiLength:s,thetaStart:a,thetaLength:o},t=Math.max(3,Math.floor(t)),n=Math.max(2,Math.floor(n));let c=Math.min(a+o,Math.PI),l=0,d=[],p=new U,f=new U,m=[],v=[],g=[],u=[];for(let y=0;y<=n;y++){let x=[],T=y/n,w=0;y===0&&a===0?w=.5/t:y===n&&c===Math.PI&&(w=-.5/t);for(let P=0;P<=t;P++){let I=P/t;p.x=-e*Math.cos(i+I*s)*Math.sin(a+T*o),p.y=e*Math.cos(a+T*o),p.z=e*Math.sin(i+I*s)*Math.sin(a+T*o),v.push(p.x,p.y,p.z),f.copy(p).normalize(),g.push(f.x,f.y,f.z),u.push(I+w,1-T),x.push(l++)}d.push(x)}for(let y=0;y<n;y++)for(let x=0;x<t;x++){let T=d[y][x+1],w=d[y][x],P=d[y+1][x],I=d[y+1][x+1];(y!==0||a>0)&&m.push(T,w,I),(y!==n-1||c<Math.PI)&&m.push(w,P,I)}this.setIndex(m),this.setAttribute("position",new et(v,3)),this.setAttribute("normal",new et(g,3)),this.setAttribute("uv",new et(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.widthSegments,e.heightSegments,e.phiStart,e.phiLength,e.thetaStart,e.thetaLength)}},$l=class r extends Tr{constructor(e=1,t=0){super([1,1,1,-1,-1,1,-1,1,-1,1,-1,-1],[2,1,0,0,3,2,1,3,0,2,3,1],e,t),this.type="TetrahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Ql=class r extends Et{constructor(e=1,t=.4,n=12,i=48,s=2*Math.PI,a=0,o=2*Math.PI){super(),this.type="TorusGeometry",this.parameters={radius:e,tube:t,radialSegments:n,tubularSegments:i,arc:s,thetaStart:a,thetaLength:o},n=Math.floor(n),i=Math.floor(i);let c=[],l=[],d=[],p=[],f=new U,m=new U,v=new U;for(let g=0;g<=n;g++){let u=a+g/n*o;for(let y=0;y<=i;y++){let x=y/i*s;m.x=(e+t*Math.cos(u))*Math.cos(x),m.y=(e+t*Math.cos(u))*Math.sin(x),m.z=t*Math.sin(u),l.push(m.x,m.y,m.z),f.x=e*Math.cos(x),f.y=e*Math.sin(x),v.subVectors(m,f).normalize(),d.push(v.x,v.y,v.z),p.push(y/i),p.push(g/n)}}for(let g=1;g<=n;g++)for(let u=1;u<=i;u++){let y=(i+1)*g+u-1,x=(i+1)*(g-1)+u-1,T=(i+1)*(g-1)+u,w=(i+1)*g+u;c.push(y,x,w),c.push(x,T,w)}this.setIndex(c),this.setAttribute("position",new et(l,3)),this.setAttribute("normal",new et(d,3)),this.setAttribute("uv",new et(p,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.radialSegments,e.tubularSegments,e.arc)}},ec=class r extends Et{constructor(e=1,t=.4,n=64,i=8,s=2,a=3){super(),this.type="TorusKnotGeometry",this.parameters={radius:e,tube:t,tubularSegments:n,radialSegments:i,p:s,q:a},n=Math.floor(n),i=Math.floor(i);let o=[],c=[],l=[],d=[],p=new U,f=new U,m=new U,v=new U,g=new U,u=new U,y=new U;for(let T=0;T<=n;++T){let w=T/n*s*Math.PI*2;x(w,s,a,e,m),x(w+.01,s,a,e,v),u.subVectors(v,m),y.addVectors(v,m),g.crossVectors(u,y),y.crossVectors(g,u),g.normalize(),y.normalize();for(let P=0;P<=i;++P){let I=P/i*Math.PI*2,W=-t*Math.cos(I),Y=t*Math.sin(I);p.x=m.x+(W*y.x+Y*g.x),p.y=m.y+(W*y.y+Y*g.y),p.z=m.z+(W*y.z+Y*g.z),c.push(p.x,p.y,p.z),f.subVectors(p,m).normalize(),l.push(f.x,f.y,f.z),d.push(T/n),d.push(P/i)}}for(let T=1;T<=n;T++)for(let w=1;w<=i;w++){let P=(i+1)*(T-1)+(w-1),I=(i+1)*T+(w-1),W=(i+1)*T+w,Y=(i+1)*(T-1)+w;o.push(P,I,Y),o.push(I,W,Y)}function x(T,w,P,I,W){let Y=Math.cos(T),z=Math.sin(T),se=P/w*T,ae=Math.cos(se);W.x=I*(2+ae)*.5*Y,W.y=I*(2+ae)*z*.5,W.z=I*Math.sin(se)*.5}this.setIndex(o),this.setAttribute("position",new et(c,3)),this.setAttribute("normal",new et(l,3)),this.setAttribute("uv",new et(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.tubularSegments,e.radialSegments,e.p,e.q)}},tc=class r extends Et{constructor(e=new Wr(new U(-1,-1,0),new U(-1,1,0),new U(1,1,0)),t=64,n=1,i=8,s=!1){super(),this.type="TubeGeometry",this.parameters={path:e,tubularSegments:t,radius:n,radialSegments:i,closed:s};let a=e.computeFrenetFrames(t,s);this.tangents=a.tangents,this.normals=a.normals,this.binormals=a.binormals;let o=new U,c=new U,l=new Re,d=new U,p=[],f=[],m=[],v=[];function g(u){d=e.getPointAt(u/t,d);let y=a.normals[u],x=a.binormals[u];for(let T=0;T<=i;T++){let w=T/i*Math.PI*2,P=Math.sin(w),I=-Math.cos(w);c.x=I*y.x+P*x.x,c.y=I*y.y+P*x.y,c.z=I*y.z+P*x.z,c.normalize(),f.push(c.x,c.y,c.z),o.x=d.x+n*c.x,o.y=d.y+n*c.y,o.z=d.z+n*c.z,p.push(o.x,o.y,o.z)}}(function(){for(let u=0;u<t;u++)g(u);g(s===!1?t:0),function(){for(let u=0;u<=t;u++)for(let y=0;y<=i;y++)l.x=u/t,l.y=y/i,m.push(l.x,l.y)}(),function(){for(let u=1;u<=t;u++)for(let y=1;y<=i;y++){let x=(i+1)*(u-1)+(y-1),T=(i+1)*u+(y-1),w=(i+1)*u+y,P=(i+1)*(u-1)+y;v.push(x,T,P),v.push(T,w,P)}}()})(),this.setIndex(v),this.setAttribute("position",new et(p,3)),this.setAttribute("normal",new et(f,3)),this.setAttribute("uv",new et(m,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return e.path=this.parameters.path.toJSON(),e}static fromJSON(e){return new r(new Vl[e.path.type]().fromJSON(e.path),e.tubularSegments,e.radius,e.radialSegments,e.closed)}},nc=class extends Et{constructor(e=null){if(super(),this.type="WireframeGeometry",this.parameters={geometry:e},e!==null){let t=[],n=new Set,i=new U,s=new U;if(e.index!==null){let a=e.attributes.position,o=e.index,c=e.groups;c.length===0&&(c=[{start:0,count:o.count,materialIndex:0}]);for(let l=0,d=c.length;l<d;++l){let p=c[l],f=p.start;for(let m=f,v=f+p.count;m<v;m+=3)for(let g=0;g<3;g++){let u=o.getX(m+g),y=o.getX(m+(g+1)%3);i.fromBufferAttribute(a,u),s.fromBufferAttribute(a,y),Lp(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}}else{let a=e.attributes.position;for(let o=0,c=a.count/3;o<c;o++)for(let l=0;l<3;l++){let d=3*o+l,p=3*o+(l+1)%3;i.fromBufferAttribute(a,d),s.fromBufferAttribute(a,p),Lp(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}this.setAttribute("position",new et(t,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}};function Lp(r,e,t){let n=`${r.x},${r.y},${r.z}-${e.x},${e.y},${e.z}`,i=`${e.x},${e.y},${e.z}-${r.x},${r.y},${r.z}`;return t.has(n)!==!0&&t.has(i)!==!0&&(t.add(n),t.add(i),!0)}var n_=Object.freeze({__proto__:null,BoxGeometry:dn,CapsuleGeometry:Nl,CircleGeometry:Ol,ConeGeometry:Fl,CylinderGeometry:Qa,DodecahedronGeometry:Bl,EdgesGeometry:zl,ExtrudeGeometry:jl,IcosahedronGeometry:Xl,LatheGeometry:ql,OctahedronGeometry:Yl,PlaneGeometry:Sn,PolyhedronGeometry:Tr,RingGeometry:Zl,ShapeGeometry:Jl,SphereGeometry:Kl,TetrahedronGeometry:$l,TorusGeometry:Ql,TorusKnotGeometry:ec,TubeGeometry:tc,WireframeGeometry:nc});function Qr(r){let e={};for(let t in r){e[t]={};for(let n in r[t]){let i=r[t][n];i&&(i.isColor||i.isMatrix3||i.isMatrix4||i.isVector2||i.isVector3||i.isVector4||i.isTexture||i.isQuaternion)?i.isRenderTargetTexture?(nt("UniformsUtils: Textures of render targets cannot be cloned via cloneUniforms() or mergeUniforms()."),e[t][n]=null):e[t][n]=i.clone():Array.isArray(i)?e[t][n]=i.slice():e[t][n]=i}}return e}function Tn(r){let e={};for(let t=0;t<r.length;t++){let n=Qr(r[t]);for(let i in n)e[i]=n[i]}return e}function rd(r){let e=r.getRenderTarget();return e===null?r.outputColorSpace:e.isXRRenderTarget===!0?e.texture.colorSpace:St.workingColorSpace}var Lf={clone:Qr,merge:Tn},Kn=class extends Di{constructor(e){super(),this.isShaderMaterial=!0,this.type="ShaderMaterial",this.defines={},this.uniforms={},this.uniformsGroups=[],this.vertexShader=`void main() {
	gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
}`,this.fragmentShader=`void main() {
	gl_FragColor = vec4( 1.0, 0.0, 0.0, 1.0 );
}`,this.linewidth=1,this.wireframe=!1,this.wireframeLinewidth=1,this.fog=!1,this.lights=!1,this.clipping=!1,this.forceSinglePass=!0,this.extensions={clipCullDistance:!1,multiDraw:!1},this.defaultAttributeValues={color:[1,1,1],uv:[0,0],uv1:[0,0]},this.index0AttributeName=void 0,this.uniformsNeedUpdate=!1,this.glslVersion=null,e!==void 0&&this.setValues(e)}copy(e){return super.copy(e),this.fragmentShader=e.fragmentShader,this.vertexShader=e.vertexShader,this.uniforms=Qr(e.uniforms),this.uniformsGroups=function(t){let n=[];for(let i=0;i<t.length;i++)n.push(t[i].clone());return n}(e.uniformsGroups),this.defines=Object.assign({},e.defines),this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.fog=e.fog,this.lights=e.lights,this.clipping=e.clipping,this.extensions=Object.assign({},e.extensions),this.glslVersion=e.glslVersion,this.defaultAttributeValues=Object.assign({},e.defaultAttributeValues),this.index0AttributeName=e.index0AttributeName,this.uniformsNeedUpdate=e.uniformsNeedUpdate,this}toJSON(e){let t=super.toJSON(e);t.glslVersion=this.glslVersion,t.uniforms={};for(let i in this.uniforms){let s=this.uniforms[i].value;s&&s.isTexture?t.uniforms[i]={type:"t",value:s.toJSON(e).uuid}:s&&s.isColor?t.uniforms[i]={type:"c",value:s.getHex()}:s&&s.isVector2?t.uniforms[i]={type:"v2",value:s.toArray()}:s&&s.isVector3?t.uniforms[i]={type:"v3",value:s.toArray()}:s&&s.isVector4?t.uniforms[i]={type:"v4",value:s.toArray()}:s&&s.isMatrix3?t.uniforms[i]={type:"m3",value:s.toArray()}:s&&s.isMatrix4?t.uniforms[i]={type:"m4",value:s.toArray()}:t.uniforms[i]={value:s}}Object.keys(this.defines).length>0&&(t.defines=this.defines),t.vertexShader=this.vertexShader,t.fragmentShader=this.fragmentShader,t.lights=this.lights,t.clipping=this.clipping;let n={};for(let i in this.extensions)this.extensions[i]===!0&&(n[i]=!0);return Object.keys(n).length>0&&(t.extensions=n),t}},ic=class extends Kn{constructor(e){super(e),this.isRawShaderMaterial=!0,this.type="RawShaderMaterial"}},pn=class extends Di{constructor(e){super(),this.isMeshStandardMaterial=!0,this.type="MeshStandardMaterial",this.defines={STANDARD:""},this.color=new ke(16777215),this.roughness=1,this.metalness=0,this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new ke(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Re(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.roughnessMap=null,this.metalnessMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Zn,this.envMapIntensity=1,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.defines={STANDARD:""},this.color.copy(e.color),this.roughness=e.roughness,this.metalness=e.metalness,this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.roughnessMap=e.roughnessMap,this.metalnessMap=e.metalnessMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.envMapIntensity=e.envMapIntensity,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}};var rc=class extends Di{constructor(e){super(),this.isMeshDepthMaterial=!0,this.type="MeshDepthMaterial",this.depthPacking=3200,this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.wireframe=!1,this.wireframeLinewidth=1,this.setValues(e)}copy(e){return super.copy(e),this.depthPacking=e.depthPacking,this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this}},sc=class extends Di{constructor(e){super(),this.isMeshDistanceMaterial=!0,this.type="MeshDistanceMaterial",this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.setValues(e)}copy(e){return super.copy(e),this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this}};function xl(r,e){return r&&r.constructor!==e?typeof e.BYTES_PER_ELEMENT=="number"?new e(r):Array.prototype.slice.call(r):r}var Er=class{constructor(e,t,n,i){this.parameterPositions=e,this._cachedIndex=0,this.resultBuffer=i!==void 0?i:new t.constructor(n),this.sampleValues=t,this.valueSize=n,this.settings=null,this.DefaultSettings_={}}evaluate(e){let t=this.parameterPositions,n=this._cachedIndex,i=t[n],s=t[n-1];n:{e:{let a;t:{i:if(!(e<i)){for(let o=n+2;;){if(i===void 0){if(e<s)break i;return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}if(n===o)break;if(s=i,i=t[++n],e<i)break e}a=t.length;break t}if(!(e>=s)){let o=t[1];e<o&&(n=2,s=o);for(let c=n-2;;){if(s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(n===c)break;if(i=s,s=t[--n-1],e>=s)break e}a=n,n=0;break t}break n}for(;n<a;){let o=n+a>>>1;e<t[o]?a=o:n=o+1}if(i=t[n],s=t[n-1],s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(i===void 0)return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}this._cachedIndex=n,this.intervalChanged_(n,s,i)}return this.interpolate_(n,s,e,i)}getSettings_(){return this.settings||this.DefaultSettings_}copySampleValue_(e){let t=this.resultBuffer,n=this.sampleValues,i=this.valueSize,s=e*i;for(let a=0;a!==i;++a)t[a]=n[s+a];return t}interpolate_(){throw new Error("call to abstract method")}intervalChanged_(){}},ac=class extends Er{constructor(e,t,n,i){super(e,t,n,i),this._weightPrev=-0,this._offsetPrev=-0,this._weightNext=-0,this._offsetNext=-0,this.DefaultSettings_={endingStart:Hh,endingEnd:Hh}}intervalChanged_(e,t,n){let i=this.parameterPositions,s=e-2,a=e+1,o=i[s],c=i[a];if(o===void 0)switch(this.getSettings_().endingStart){case Gh:s=e,o=2*t-n;break;case Vh:s=i.length-2,o=t+i[s]-i[s+1];break;default:s=e,o=n}if(c===void 0)switch(this.getSettings_().endingEnd){case Gh:a=e,c=2*n-t;break;case Vh:a=1,c=n+i[1]-i[0];break;default:a=e-1,c=t}let l=.5*(n-t),d=this.valueSize;this._weightPrev=l/(t-o),this._weightNext=l/(c-n),this._offsetPrev=s*d,this._offsetNext=a*d}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=this._offsetPrev,p=this._offsetNext,f=this._weightPrev,m=this._weightNext,v=(n-t)/(i-t),g=v*v,u=g*v,y=-f*u+2*f*g-f*v,x=(1+f)*u+(-1.5-2*f)*g+(-.5+f)*v+1,T=(-1-m)*u+(1.5+m)*g+.5*v,w=m*u-m*g;for(let P=0;P!==o;++P)s[P]=y*a[d+P]+x*a[l+P]+T*a[c+P]+w*a[p+P];return s}},oc=class extends Er{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=(n-t)/(i-t),p=1-d;for(let f=0;f!==o;++f)s[f]=a[l+f]*p+a[c+f]*d;return s}},lc=class extends Er{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e){return this.copySampleValue_(e-1)}},cc=class extends Er{interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=this.settings||this.DefaultSettings_,p=d.inTangents,f=d.outTangents;if(!p||!f){let g=(n-t)/(i-t),u=1-g;for(let y=0;y!==o;++y)s[y]=a[l+y]*u+a[c+y]*g;return s}let m=2*o,v=e-1;for(let g=0;g!==o;++g){let u=a[l+g],y=a[c+g],x=v*m+2*g,T=f[x],w=f[x+1],P=e*m+2*g,I=p[P],W=p[P+1],Y,z,se,ae,ee,re=(n-t)/(i-t);for(let ie=0;ie<8;ie++){Y=re*re,z=Y*re,se=1-re,ae=se*se,ee=ae*se;let oe=ee*t+3*ae*re*T+3*se*Y*I+z*i-n;if(Math.abs(oe)<1e-10)break;let ue=3*ae*(T-t)+6*se*re*(I-T)+3*Y*(i-I);if(Math.abs(ue)<1e-10)break;re-=oe/ue,re=Math.max(0,Math.min(1,re))}s[g]=ee*u+3*ae*re*w+3*se*Y*W+z*y}return s}},qn=class{constructor(e,t,n,i){if(e===void 0)throw new Error("THREE.KeyframeTrack: track name is undefined");if(t===void 0||t.length===0)throw new Error("THREE.KeyframeTrack: no keyframes in track named "+e);this.name=e,this.times=xl(t,this.TimeBufferType),this.values=xl(n,this.ValueBufferType),this.setInterpolation(i||this.DefaultInterpolation)}static toJSON(e){let t=e.constructor,n;if(t.toJSON!==this.toJSON)n=t.toJSON(e);else{n={name:e.name,times:xl(e.times,Array),values:xl(e.values,Array)};let i=e.getInterpolation();i!==e.DefaultInterpolation&&(n.interpolation=i)}return n.type=e.ValueTypeName,n}InterpolantFactoryMethodDiscrete(e){return new lc(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodLinear(e){return new oc(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodSmooth(e){return new ac(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodBezier(e){let t=new cc(this.times,this.values,this.getValueSize(),e);return this.settings&&(t.settings=this.settings),t}setInterpolation(e){let t;switch(e){case za:t=this.InterpolantFactoryMethodDiscrete;break;case Al:t=this.InterpolantFactoryMethodLinear;break;case Sl:t=this.InterpolantFactoryMethodSmooth;break;case kh:t=this.InterpolantFactoryMethodBezier}if(t===void 0){let n="unsupported interpolation for "+this.ValueTypeName+" keyframe track named "+this.name;if(this.createInterpolant===void 0){if(e===this.DefaultInterpolation)throw new Error(n);this.setInterpolation(this.DefaultInterpolation)}return nt("KeyframeTrack:",n),this}return this.createInterpolant=t,this}getInterpolation(){switch(this.createInterpolant){case this.InterpolantFactoryMethodDiscrete:return za;case this.InterpolantFactoryMethodLinear:return Al;case this.InterpolantFactoryMethodSmooth:return Sl;case this.InterpolantFactoryMethodBezier:return kh}}getValueSize(){return this.values.length/this.times.length}shift(e){if(e!==0){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]+=e}return this}scale(e){if(e!==1){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]*=e}return this}trim(e,t){let n=this.times,i=n.length,s=0,a=i-1;for(;s!==i&&n[s]<e;)++s;for(;a!==-1&&n[a]>t;)--a;if(++a,s!==0||a!==i){s>=a&&(a=Math.max(a,1),s=a-1);let o=this.getValueSize();this.times=n.slice(s,a),this.values=this.values.slice(s*o,a*o)}return this}validate(){let e=!0,t=this.getValueSize();t-Math.floor(t)!==0&&(ot("KeyframeTrack: Invalid value size in track.",this),e=!1);let n=this.times,i=this.values,s=n.length;s===0&&(ot("KeyframeTrack: Track is empty.",this),e=!1);let a=null;for(let o=0;o!==s;o++){let c=n[o];if(typeof c=="number"&&isNaN(c)){ot("KeyframeTrack: Time is not a valid number.",this,o,c),e=!1;break}if(a!==null&&a>c){ot("KeyframeTrack: Out of order keys.",this,o,c,a),e=!1;break}a=c}if(i!==void 0&&km(i))for(let o=0,c=i.length;o!==c;++o){let l=i[o];if(isNaN(l)){ot("KeyframeTrack: Value is not a valid number.",this,o,l),e=!1;break}}return e}optimize(){let e=this.times.slice(),t=this.values.slice(),n=this.getValueSize(),i=this.getInterpolation()===Sl,s=e.length-1,a=1;for(let o=1;o<s;++o){let c=!1,l=e[o];if(l!==e[o+1]&&(o!==1||l!==e[0]))if(i)c=!0;else{let d=o*n,p=d-n,f=d+n;for(let m=0;m!==n;++m){let v=t[d+m];if(v!==t[p+m]||v!==t[f+m]){c=!0;break}}}if(c){if(o!==a){e[a]=e[o];let d=o*n,p=a*n;for(let f=0;f!==n;++f)t[p+f]=t[d+f]}++a}}if(s>0){e[a]=e[s];for(let o=s*n,c=a*n,l=0;l!==n;++l)t[c+l]=t[o+l];++a}return a!==e.length?(this.times=e.slice(0,a),this.values=t.slice(0,a*n)):(this.times=e,this.values=t),this}clone(){let e=this.times.slice(),t=this.values.slice(),n=new this.constructor(this.name,e,t);return n.createInterpolant=this.createInterpolant,n}};qn.prototype.ValueTypeName="",qn.prototype.TimeBufferType=Float32Array,qn.prototype.ValueBufferType=Float32Array,qn.prototype.DefaultInterpolation=Al;var yr=class extends qn{constructor(e,t,n){super(e,t,n)}};yr.prototype.ValueTypeName="bool",yr.prototype.ValueBufferType=Array,yr.prototype.DefaultInterpolation=za,yr.prototype.InterpolantFactoryMethodLinear=void 0,yr.prototype.InterpolantFactoryMethodSmooth=void 0;var hc=class extends qn{constructor(e,t,n,i){super(e,t,n,i)}};hc.prototype.ValueTypeName="color";var uc=class extends qn{constructor(e,t,n,i){super(e,t,n,i)}};uc.prototype.ValueTypeName="number";var dc=class extends Er{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=(n-t)/(i-t),l=e*o;for(let d=l+o;l!==d;l+=4)Wt.slerpFlat(s,0,a,l-o,a,l,c);return s}},co=class extends qn{constructor(e,t,n,i){super(e,t,n,i)}InterpolantFactoryMethodLinear(e){return new dc(this.times,this.values,this.getValueSize(),e)}};co.prototype.ValueTypeName="quaternion",co.prototype.InterpolantFactoryMethodSmooth=void 0;var xr=class extends qn{constructor(e,t,n){super(e,t,n)}};xr.prototype.ValueTypeName="string",xr.prototype.ValueBufferType=Array,xr.prototype.DefaultInterpolation=za,xr.prototype.InterpolantFactoryMethodLinear=void 0,xr.prototype.InterpolantFactoryMethodSmooth=void 0;var pc=class extends qn{constructor(e,t,n,i){super(e,t,n,i)}};pc.prototype.ValueTypeName="vector";var Tl={enabled:!1,files:{},add:function(r,e){this.enabled!==!1&&(Dp(r)||(this.files[r]=e))},get:function(r){if(this.enabled!==!1&&!Dp(r))return this.files[r]},remove:function(r){delete this.files[r]},clear:function(){this.files={}}};function Dp(r){try{let e=r.slice(r.indexOf(":")+1);return new URL(e).protocol==="blob:"}catch{return!1}}var fc=class{constructor(e,t,n){let i=this,s,a=!1,o=0,c=0,l=[];this.onStart=void 0,this.onLoad=e,this.onProgress=t,this.onError=n,this._abortController=null,this.itemStart=function(d){c++,a===!1&&i.onStart!==void 0&&i.onStart(d,o,c),a=!0},this.itemEnd=function(d){o++,i.onProgress!==void 0&&i.onProgress(d,o,c),o===c&&(a=!1,i.onLoad!==void 0&&i.onLoad())},this.itemError=function(d){i.onError!==void 0&&i.onError(d)},this.resolveURL=function(d){return s?s(d):d},this.setURLModifier=function(d){return s=d,this},this.addHandler=function(d,p){return l.push(d,p),this},this.removeHandler=function(d){let p=l.indexOf(d);return p!==-1&&l.splice(p,2),this},this.getHandler=function(d){for(let p=0,f=l.length;p<f;p+=2){let m=l[p],v=l[p+1];if(m.global&&(m.lastIndex=0),m.test(d))return v}return null},this.abort=function(){return this.abortController.abort(),this._abortController=null,this}}get abortController(){return this._abortController||(this._abortController=new AbortController),this._abortController}},Df=new fc,Gs=class{constructor(e){this.manager=e!==void 0?e:Df,this.crossOrigin="anonymous",this.withCredentials=!1,this.path="",this.resourcePath="",this.requestHeader={},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}load(){}loadAsync(e,t){let n=this;return new Promise(function(i,s){n.load(e,i,t,s)})}parse(){}setCrossOrigin(e){return this.crossOrigin=e,this}setWithCredentials(e){return this.withCredentials=e,this}setPath(e){return this.path=e,this}setResourcePath(e){return this.resourcePath=e,this}setRequestHeader(e){return this.requestHeader=e,this}abort(){return this}};Gs.DEFAULT_MATERIAL_NAME="__DEFAULT";var ws=new WeakMap,mc=class extends Gs{constructor(e){super(e)}load(e,t,n,i){this.path!==void 0&&(e=this.path+e),e=this.manager.resolveURL(e);let s=this,a=Tl.get(`image:${e}`);if(a!==void 0){if(a.complete===!0)s.manager.itemStart(e),setTimeout(function(){t&&t(a),s.manager.itemEnd(e)},0);else{let p=ws.get(a);p===void 0&&(p=[],ws.set(a,p)),p.push({onLoad:t,onError:i})}return a}let o=Ds("img");function c(){d(),t&&t(this);let p=ws.get(this)||[];for(let f=0;f<p.length;f++){let m=p[f];m.onLoad&&m.onLoad(this)}ws.delete(this),s.manager.itemEnd(e)}function l(p){d(),i&&i(p),Tl.remove(`image:${e}`);let f=ws.get(this)||[];for(let m=0;m<f.length;m++){let v=f[m];v.onError&&v.onError(p)}ws.delete(this),s.manager.itemError(e),s.manager.itemEnd(e)}function d(){o.removeEventListener("load",c,!1),o.removeEventListener("error",l,!1)}return o.addEventListener("load",c,!1),o.addEventListener("error",l,!1),e.slice(0,5)!=="data:"&&this.crossOrigin!==void 0&&(o.crossOrigin=this.crossOrigin),Tl.add(`image:${e}`,o),s.manager.itemStart(e),o.src=e,o}};var ho=class extends Gs{constructor(e){super(e)}load(e,t,n,i){let s=new bn,a=new mc(this.manager);return a.setCrossOrigin(this.crossOrigin),a.setPath(this.path),a.load(e,function(o){s.image=o,s.needsUpdate=!0,t!==void 0&&t(s)},n,i),s}},Vs=class extends Jt{constructor(e,t=1){super(),this.isLight=!0,this.type="Light",this.color=new ke(e),this.intensity=t}dispose(){this.dispatchEvent({type:"dispose"})}copy(e,t){return super.copy(e,t),this.color.copy(e.color),this.intensity=e.intensity,this}toJSON(e){let t=super.toJSON(e);return t.object.color=this.color.getHex(),t.object.intensity=this.intensity,t}},uo=class extends Vs{constructor(e,t,n){super(e,n),this.isHemisphereLight=!0,this.type="HemisphereLight",this.position.copy(Jt.DEFAULT_UP),this.updateMatrix(),this.groundColor=new ke(t)}copy(e,t){return super.copy(e,t),this.groundColor.copy(e.groundColor),this}toJSON(e){let t=super.toJSON(e);return t.object.groundColor=this.groundColor.getHex(),t}},Bh=new lt,Up=new U,Np=new U,gc=class{constructor(e){this.camera=e,this.intensity=1,this.bias=0,this.biasNode=null,this.normalBias=0,this.radius=1,this.blurSamples=8,this.mapSize=new Re(512,512),this.mapType=$n,this.map=null,this.mapPass=null,this.matrix=new lt,this.autoUpdate=!0,this.needsUpdate=!1,this._frustum=new br,this._frameExtents=new Re(1,1),this._viewportCount=1,this._viewports=[new Ft(0,0,1,1)]}getViewportCount(){return this._viewportCount}getFrustum(){return this._frustum}updateMatrices(e){let t=this.camera,n=this.matrix;Up.setFromMatrixPosition(e.matrixWorld),t.position.copy(Up),Np.setFromMatrixPosition(e.target.matrixWorld),t.lookAt(Np),t.updateMatrixWorld(),Bh.multiplyMatrices(t.projectionMatrix,t.matrixWorldInverse),this._frustum.setFromProjectionMatrix(Bh,t.coordinateSystem,t.reversedDepth),t.coordinateSystem===Ls||t.reversedDepth?n.set(.5,0,0,.5,0,.5,0,.5,0,0,1,0,0,0,0,1):n.set(.5,0,0,.5,0,.5,0,.5,0,0,.5,.5,0,0,0,1),n.multiply(Bh)}getViewport(e){return this._viewports[e]}getFrameExtents(){return this._frameExtents}dispose(){this.map&&this.map.dispose(),this.mapPass&&this.mapPass.dispose()}copy(e){return this.camera=e.camera.clone(),this.intensity=e.intensity,this.bias=e.bias,this.radius=e.radius,this.autoUpdate=e.autoUpdate,this.needsUpdate=e.needsUpdate,this.normalBias=e.normalBias,this.blurSamples=e.blurSamples,this.mapSize.copy(e.mapSize),this.biasNode=e.biasNode,this}clone(){return new this.constructor().copy(this)}toJSON(){let e={};return this.intensity!==1&&(e.intensity=this.intensity),this.bias!==0&&(e.bias=this.bias),this.normalBias!==0&&(e.normalBias=this.normalBias),this.radius!==1&&(e.radius=this.radius),this.mapSize.x===512&&this.mapSize.y===512||(e.mapSize=this.mapSize.toArray()),e.camera=this.camera.toJSON(!1).object,delete e.camera.matrix,e}},Ml=new U,bl=new Wt,Pi=new U,Ws=class extends Jt{constructor(){super(),this.isCamera=!0,this.type="Camera",this.matrixWorldInverse=new lt,this.projectionMatrix=new lt,this.projectionMatrixInverse=new lt,this.coordinateSystem=Qi,this._reversedDepth=!1}get reversedDepth(){return this._reversedDepth}copy(e,t){return super.copy(e,t),this.matrixWorldInverse.copy(e.matrixWorldInverse),this.projectionMatrix.copy(e.projectionMatrix),this.projectionMatrixInverse.copy(e.projectionMatrixInverse),this.coordinateSystem=e.coordinateSystem,this}getWorldDirection(e){return super.getWorldDirection(e).negate()}updateMatrixWorld(e){super.updateMatrixWorld(e),this.matrixWorld.decompose(Ml,bl,Pi),Pi.x===1&&Pi.y===1&&Pi.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(Ml,bl,Pi.set(1,1,1)).invert()}updateWorldMatrix(e,t){super.updateWorldMatrix(e,t),this.matrixWorld.decompose(Ml,bl,Pi),Pi.x===1&&Pi.y===1&&Pi.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(Ml,bl,Pi.set(1,1,1)).invert()}clone(){return new this.constructor().copy(this)}},vr=new U,Op=new Re,Fp=new Re,cn=class extends Ws{constructor(e=50,t=1,n=.1,i=2e3){super(),this.isPerspectiveCamera=!0,this.type="PerspectiveCamera",this.fov=e,this.zoom=1,this.near=n,this.far=i,this.focus=10,this.aspect=t,this.view=null,this.filmGauge=35,this.filmOffset=0,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.fov=e.fov,this.zoom=e.zoom,this.near=e.near,this.far=e.far,this.focus=e.focus,this.aspect=e.aspect,this.view=e.view===null?null:Object.assign({},e.view),this.filmGauge=e.filmGauge,this.filmOffset=e.filmOffset,this}setFocalLength(e){let t=.5*this.getFilmHeight()/e;this.fov=2*Ns*Math.atan(t),this.updateProjectionMatrix()}getFocalLength(){let e=Math.tan(.5*Rs*this.fov);return .5*this.getFilmHeight()/e}getEffectiveFOV(){return 2*Ns*Math.atan(Math.tan(.5*Rs*this.fov)/this.zoom)}getFilmWidth(){return this.filmGauge*Math.min(this.aspect,1)}getFilmHeight(){return this.filmGauge/Math.max(this.aspect,1)}getViewBounds(e,t,n){vr.set(-1,-1,.5).applyMatrix4(this.projectionMatrixInverse),t.set(vr.x,vr.y).multiplyScalar(-e/vr.z),vr.set(1,1,.5).applyMatrix4(this.projectionMatrixInverse),n.set(vr.x,vr.y).multiplyScalar(-e/vr.z)}getViewSize(e,t){return this.getViewBounds(e,Op,Fp),t.subVectors(Fp,Op)}setViewOffset(e,t,n,i,s,a){this.aspect=e/t,this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=this.near,t=e*Math.tan(.5*Rs*this.fov)/this.zoom,n=2*t,i=this.aspect*n,s=-.5*i,a=this.view;if(this.view!==null&&this.view.enabled){let c=a.fullWidth,l=a.fullHeight;s+=a.offsetX*i/c,t-=a.offsetY*n/l,i*=a.width/c,n*=a.height/l}let o=this.filmOffset;o!==0&&(s+=e*o/this.getFilmWidth()),this.projectionMatrix.makePerspective(s,s+i,t,t-n,e,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.fov=this.fov,t.object.zoom=this.zoom,t.object.near=this.near,t.object.far=this.far,t.object.focus=this.focus,t.object.aspect=this.aspect,this.view!==null&&(t.object.view=Object.assign({},this.view)),t.object.filmGauge=this.filmGauge,t.object.filmOffset=this.filmOffset,t}};var Kh=class extends gc{constructor(){super(new cn(90,1,.5,500)),this.isPointLightShadow=!0}},js=class extends Vs{constructor(e,t,n=0,i=2){super(e,t),this.isPointLight=!0,this.type="PointLight",this.distance=n,this.decay=i,this.shadow=new Kh}get power(){return 4*this.intensity*Math.PI}set power(e){this.intensity=e/(4*Math.PI)}dispose(){super.dispose(),this.shadow.dispose()}copy(e,t){return super.copy(e,t),this.distance=e.distance,this.decay=e.decay,this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.distance=this.distance,t.object.decay=this.decay,t.object.shadow=this.shadow.toJSON(),t}},Xs=class extends Ws{constructor(e=-1,t=1,n=1,i=-1,s=.1,a=2e3){super(),this.isOrthographicCamera=!0,this.type="OrthographicCamera",this.zoom=1,this.view=null,this.left=e,this.right=t,this.top=n,this.bottom=i,this.near=s,this.far=a,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.left=e.left,this.right=e.right,this.top=e.top,this.bottom=e.bottom,this.near=e.near,this.far=e.far,this.zoom=e.zoom,this.view=e.view===null?null:Object.assign({},e.view),this}setViewOffset(e,t,n,i,s,a){this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=(this.right-this.left)/(2*this.zoom),t=(this.top-this.bottom)/(2*this.zoom),n=(this.right+this.left)/2,i=(this.top+this.bottom)/2,s=n-e,a=n+e,o=i+t,c=i-t;if(this.view!==null&&this.view.enabled){let l=(this.right-this.left)/this.view.fullWidth/this.zoom,d=(this.top-this.bottom)/this.view.fullHeight/this.zoom;s+=l*this.view.offsetX,a=s+l*this.view.width,o-=d*this.view.offsetY,c=o-d*this.view.height}this.projectionMatrix.makeOrthographic(s,a,o,c,this.near,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.zoom=this.zoom,t.object.left=this.left,t.object.right=this.right,t.object.top=this.top,t.object.bottom=this.bottom,t.object.near=this.near,t.object.far=this.far,this.view!==null&&(t.object.view=Object.assign({},this.view)),t}},$h=class extends gc{constructor(){super(new Xs(-5,5,5,-5,.5,500)),this.isDirectionalLightShadow=!0}},Xr=class extends Vs{constructor(e,t){super(e,t),this.isDirectionalLight=!0,this.type="DirectionalLight",this.position.copy(Jt.DEFAULT_UP),this.updateMatrix(),this.target=new Jt,this.shadow=new $h}dispose(){super.dispose(),this.shadow.dispose()}copy(e){return super.copy(e),this.target=e.target.clone(),this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.shadow=this.shadow.toJSON(),t.object.target=this.target.uuid,t}};var i_=new lt,r_=new lt,s_=new lt;var As=-90,_c=class extends Jt{constructor(e,t,n){super(),this.type="CubeCamera",this.renderTarget=n,this.coordinateSystem=null,this.activeMipmapLevel=0;let i=new cn(As,1,e,t);i.layers=this.layers,this.add(i);let s=new cn(As,1,e,t);s.layers=this.layers,this.add(s);let a=new cn(As,1,e,t);a.layers=this.layers,this.add(a);let o=new cn(As,1,e,t);o.layers=this.layers,this.add(o);let c=new cn(As,1,e,t);c.layers=this.layers,this.add(c);let l=new cn(As,1,e,t);l.layers=this.layers,this.add(l)}updateCoordinateSystem(){let e=this.coordinateSystem,t=this.children.concat(),[n,i,s,a,o,c]=t;for(let l of t)this.remove(l);if(e===Qi)n.up.set(0,1,0),n.lookAt(1,0,0),i.up.set(0,1,0),i.lookAt(-1,0,0),s.up.set(0,0,-1),s.lookAt(0,1,0),a.up.set(0,0,1),a.lookAt(0,-1,0),o.up.set(0,1,0),o.lookAt(0,0,1),c.up.set(0,1,0),c.lookAt(0,0,-1);else{if(e!==Ls)throw new Error("THREE.CubeCamera.updateCoordinateSystem(): Invalid coordinate system: "+e);n.up.set(0,-1,0),n.lookAt(-1,0,0),i.up.set(0,-1,0),i.lookAt(1,0,0),s.up.set(0,0,1),s.lookAt(0,1,0),a.up.set(0,0,-1),a.lookAt(0,-1,0),o.up.set(0,-1,0),o.lookAt(0,0,1),c.up.set(0,-1,0),c.lookAt(0,0,-1)}for(let l of t)this.add(l),l.updateMatrixWorld()}update(e,t){this.parent===null&&this.updateMatrixWorld();let{renderTarget:n,activeMipmapLevel:i}=this;this.coordinateSystem!==e.coordinateSystem&&(this.coordinateSystem=e.coordinateSystem,this.updateCoordinateSystem());let[s,a,o,c,l,d]=this.children,p=e.getRenderTarget(),f=e.getActiveCubeFace(),m=e.getActiveMipmapLevel(),v=e.xr.enabled;e.xr.enabled=!1;let g=n.texture.generateMipmaps;n.texture.generateMipmaps=!1;let u=!1;u=e.isWebGLRenderer===!0?e.state.buffers.depth.getReversed():e.reversedDepthBuffer,e.setRenderTarget(n,0,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,s),e.setRenderTarget(n,1,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,a),e.setRenderTarget(n,2,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,o),e.setRenderTarget(n,3,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,c),e.setRenderTarget(n,4,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,l),n.texture.generateMipmaps=g,e.setRenderTarget(n,5,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,d),e.setRenderTarget(p,f,m),e.xr.enabled=v,n.texture.needsPMREMUpdate=!0}},vc=class extends cn{constructor(e=[]){super(),this.isArrayCamera=!0,this.isMultiViewCamera=!1,this.cameras=e}};var a_=new U,o_=new Wt,l_=new U,c_=new U,h_=new U;var u_=new U,d_=new Wt,p_=new U,f_=new U;var sd="\\[\\]\\.:\\/",_0=new RegExp("["+sd+"]","g"),zh="[^"+sd+"]",v0="[^"+sd.replace("\\.","")+"]",y0=new RegExp("^"+/((?:WC+[\/:])*)/.source.replace("WC",zh)+/(WCOD+)?/.source.replace("WCOD",v0)+/(?:\.(WC+)(?:\[(.+)\])?)?/.source.replace("WC",zh)+/\.(WC+)(?:\[(.+)\])?/.source.replace("WC",zh)+"$"),x0=["material","materials","bones","map"],Ot=class r{constructor(e,t,n){this.path=t,this.parsedPath=n||r.parseTrackName(t),this.node=r.findNode(e,this.parsedPath.nodeName),this.rootNode=e,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}static create(e,t,n){return e&&e.isAnimationObjectGroup?new r.Composite(e,t,n):new r(e,t,n)}static sanitizeNodeName(e){return e.replace(/\s/g,"_").replace(_0,"")}static parseTrackName(e){let t=y0.exec(e);if(t===null)throw new Error("PropertyBinding: Cannot parse trackName: "+e);let n={nodeName:t[2],objectName:t[3],objectIndex:t[4],propertyName:t[5],propertyIndex:t[6]},i=n.nodeName&&n.nodeName.lastIndexOf(".");if(i!==void 0&&i!==-1){let s=n.nodeName.substring(i+1);x0.indexOf(s)!==-1&&(n.nodeName=n.nodeName.substring(0,i),n.objectName=s)}if(n.propertyName===null||n.propertyName.length===0)throw new Error("PropertyBinding: can not parse propertyName from trackName: "+e);return n}static findNode(e,t){if(t===void 0||t===""||t==="."||t===-1||t===e.name||t===e.uuid)return e;if(e.skeleton){let n=e.skeleton.getBoneByName(t);if(n!==void 0)return n}if(e.children){let n=function(s){for(let a=0;a<s.length;a++){let o=s[a];if(o.name===t||o.uuid===t)return o;let c=n(o.children);if(c)return c}return null},i=n(e.children);if(i)return i}return null}_getValue_unavailable(){}_setValue_unavailable(){}_getValue_direct(e,t){e[t]=this.targetObject[this.propertyName]}_getValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)e[t++]=n[i]}_getValue_arrayElement(e,t){e[t]=this.resolvedProperty[this.propertyIndex]}_getValue_toArray(e,t){this.resolvedProperty.toArray(e,t)}_setValue_direct(e,t){this.targetObject[this.propertyName]=e[t]}_setValue_direct_setNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.needsUpdate=!0}_setValue_direct_setMatrixWorldNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++]}_setValue_array_setNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.needsUpdate=!0}_setValue_array_setMatrixWorldNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_arrayElement(e,t){this.resolvedProperty[this.propertyIndex]=e[t]}_setValue_arrayElement_setNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.needsUpdate=!0}_setValue_arrayElement_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_fromArray(e,t){this.resolvedProperty.fromArray(e,t)}_setValue_fromArray_setNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.needsUpdate=!0}_setValue_fromArray_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.matrixWorldNeedsUpdate=!0}_getValue_unbound(e,t){this.bind(),this.getValue(e,t)}_setValue_unbound(e,t){this.bind(),this.setValue(e,t)}bind(){let e=this.node,t=this.parsedPath,n=t.objectName,i=t.propertyName,s=t.propertyIndex;if(e||(e=r.findNode(this.rootNode,t.nodeName),this.node=e),this.getValue=this._getValue_unavailable,this.setValue=this._setValue_unavailable,!e)return void nt("PropertyBinding: No target node found for track: "+this.path+".");if(n){let l=t.objectIndex;switch(n){case"materials":if(!e.material)return void ot("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.materials)return void ot("PropertyBinding: Can not bind to material.materials as node.material does not have a materials array.",this);e=e.material.materials;break;case"bones":if(!e.skeleton)return void ot("PropertyBinding: Can not bind to bones as node does not have a skeleton.",this);e=e.skeleton.bones;for(let d=0;d<e.length;d++)if(e[d].name===l){l=d;break}break;case"map":if("map"in e){e=e.map;break}if(!e.material)return void ot("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.map)return void ot("PropertyBinding: Can not bind to material.map as node.material does not have a map.",this);e=e.material.map;break;default:if(e[n]===void 0)return void ot("PropertyBinding: Can not bind to objectName of node undefined.",this);e=e[n]}if(l!==void 0){if(e[l]===void 0)return void ot("PropertyBinding: Trying to bind to objectIndex of objectName, but is undefined.",this,e);e=e[l]}}let a=e[i];if(a===void 0)return void ot("PropertyBinding: Trying to update property for track: "+t.nodeName+"."+i+" but it wasn't found.",e);let o=this.Versioning.None;this.targetObject=e,e.isMaterial===!0?o=this.Versioning.NeedsUpdate:e.isObject3D===!0&&(o=this.Versioning.MatrixWorldNeedsUpdate);let c=this.BindingType.Direct;if(s!==void 0){if(i==="morphTargetInfluences"){if(!e.geometry)return void ot("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.",this);if(!e.geometry.morphAttributes)return void ot("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.morphAttributes.",this);e.morphTargetDictionary[s]!==void 0&&(s=e.morphTargetDictionary[s])}c=this.BindingType.ArrayElement,this.resolvedProperty=a,this.propertyIndex=s}else a.fromArray!==void 0&&a.toArray!==void 0?(c=this.BindingType.HasFromToArray,this.resolvedProperty=a):Array.isArray(a)?(c=this.BindingType.EntireArray,this.resolvedProperty=a):this.propertyName=i;this.getValue=this.GetterByBindingType[c],this.setValue=this.SetterByBindingTypeAndVersioning[c][o]}unbind(){this.node=null,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}};Ot.Composite=class{constructor(r,e,t){let n=t||Ot.parseTrackName(e);this._targetGroup=r,this._bindings=r.subscribe_(e,n)}getValue(r,e){this.bind();let t=this._targetGroup.nCachedObjects_,n=this._bindings[t];n!==void 0&&n.getValue(r,e)}setValue(r,e){let t=this._bindings;for(let n=this._targetGroup.nCachedObjects_,i=t.length;n!==i;++n)t[n].setValue(r,e)}bind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].bind()}unbind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].unbind()}},Ot.prototype.BindingType={Direct:0,EntireArray:1,ArrayElement:2,HasFromToArray:3},Ot.prototype.Versioning={None:0,NeedsUpdate:1,MatrixWorldNeedsUpdate:2},Ot.prototype.GetterByBindingType=[Ot.prototype._getValue_direct,Ot.prototype._getValue_array,Ot.prototype._getValue_arrayElement,Ot.prototype._getValue_toArray],Ot.prototype.SetterByBindingTypeAndVersioning=[[Ot.prototype._setValue_direct,Ot.prototype._setValue_direct_setNeedsUpdate,Ot.prototype._setValue_direct_setMatrixWorldNeedsUpdate],[Ot.prototype._setValue_array,Ot.prototype._setValue_array_setNeedsUpdate,Ot.prototype._setValue_array_setMatrixWorldNeedsUpdate],[Ot.prototype._setValue_arrayElement,Ot.prototype._setValue_arrayElement_setNeedsUpdate,Ot.prototype._setValue_arrayElement_setMatrixWorldNeedsUpdate],[Ot.prototype._setValue_fromArray,Ot.prototype._setValue_fromArray_setNeedsUpdate,Ot.prototype._setValue_fromArray_setMatrixWorldNeedsUpdate]];var m_=new Float32Array(1);var Bp=new lt,qs=class{constructor(e,t,n=0,i=1/0){this.ray=new Ui(e,t),this.near=n,this.far=i,this.camera=null,this.layers=new Fs,this.params={Mesh:{},Line:{threshold:1},LOD:{},Points:{threshold:1},Sprite:{}}}set(e,t){this.ray.set(e,t)}setFromCamera(e,t){t.isPerspectiveCamera?(this.ray.origin.setFromMatrixPosition(t.matrixWorld),this.ray.direction.set(e.x,e.y,.5).unproject(t).sub(this.ray.origin).normalize(),this.camera=t):t.isOrthographicCamera?(this.ray.origin.set(e.x,e.y,(t.near+t.far)/(t.near-t.far)).unproject(t),this.ray.direction.set(0,0,-1).transformDirection(t.matrixWorld),this.camera=t):ot("Raycaster: Unsupported camera type: "+t.type)}setFromXRController(e){return Bp.identity().extractRotation(e.matrixWorld),this.ray.origin.setFromMatrixPosition(e.matrixWorld),this.ray.direction.set(0,0,-1).applyMatrix4(Bp),this}intersectObject(e,t=!0,n=[]){return Qh(e,this,n,t),n.sort(zp),n}intersectObjects(e,t=!0,n=[]){for(let i=0,s=e.length;i<s;i++)Qh(e[i],this,n,t);return n.sort(zp),n}};function zp(r,e){return r.distance-e.distance}function Qh(r,e,t,n){let i=!0;if(r.layers.test(e.layers)&&r.raycast(e,t)===!1&&(i=!1),i===!0&&n===!0){let s=r.children;for(let a=0,o=s.length;a<o;a++)Qh(s[a],e,t,!0)}}var Ys=class{constructor(e=1,t=0,n=0){this.radius=e,this.phi=t,this.theta=n}set(e,t,n){return this.radius=e,this.phi=t,this.theta=n,this}copy(e){return this.radius=e.radius,this.phi=e.phi,this.theta=e.theta,this}makeSafe(){return this.phi=mt(this.phi,1e-6,Math.PI-1e-6),this}setFromVector3(e){return this.setFromCartesianCoords(e.x,e.y,e.z)}setFromCartesianCoords(e,t,n){return this.radius=Math.sqrt(e*e+t*t+n*n),this.radius===0?(this.theta=0,this.phi=0):(this.theta=Math.atan2(e,n),this.phi=Math.acos(mt(t/this.radius,-1,1))),this}clone(){return new this.constructor().copy(this)}};var g_=new Re;var __=new U,v_=new U,y_=new U,x_=new U,M_=new U,b_=new U,S_=new U;var T_=new U;var E_=new U,w_=new lt,A_=new lt;var C_=new U,R_=new ke,P_=new ke;var po=class extends Za{constructor(e=10,t=10,n=4473924,i=8947848){n=new ke(n),i=new ke(i);let s=t/2,a=e/t,o=e/2,c=[],l=[];for(let p=0,f=0,m=-o;p<=t;p++,m+=a){c.push(-o,0,m,o,0,m),c.push(m,0,-o,m,0,o);let v=p===s?n:i;v.toArray(l,f),f+=3,v.toArray(l,f),f+=3,v.toArray(l,f),f+=3,v.toArray(l,f),f+=3}let d=new Et;d.setAttribute("position",new et(c,3)),d.setAttribute("color",new et(l,3)),super(d,new er({vertexColors:!0,toneMapped:!1})),this.type="GridHelper"}dispose(){this.geometry.dispose(),this.material.dispose()}};var I_=new U,L_=new U,D_=new U;var U_=new U,N_=new Ws;var O_=new un;var fo=class extends Za{constructor(e,t=16776960){let n=new Uint16Array([0,1,1,2,2,3,3,0,4,5,5,6,6,7,7,4,0,4,1,5,2,6,3,7]),i=new Et;i.setIndex(new hn(n,1)),i.setAttribute("position",new et([1,1,1,-1,1,1,-1,-1,1,1,-1,1,1,1,-1,-1,1,-1,-1,-1,-1,1,-1,-1],3)),super(i,new er({color:t,toneMapped:!1})),this.box=e,this.type="Box3Helper",this.geometry.computeBoundingSphere()}updateMatrixWorld(e){let t=this.box;t.isEmpty()||(t.getCenter(this.position),t.getSize(this.scale),this.scale.multiplyScalar(.5),super.updateMatrixWorld(e))}dispose(){this.geometry.dispose(),this.material.dispose()}};var F_=new U;var mo=class extends Li{constructor(e,t=null){super(),this.object=e,this.domElement=t,this.enabled=!0,this.state=-1,this.keys={},this.mouseButtons={LEFT:null,MIDDLE:null,RIGHT:null},this.touches={ONE:null,TWO:null}}connect(e){e!==void 0?(this.domElement!==null&&this.disconnect(),this.domElement=e):nt("Controls: connect() now requires an element.")}disconnect(){}dispose(){}update(){}};function ad(r,e,t,n){let i=function(s){switch(s){case $n:case _u:return{byteLength:1,components:1};case Qs:case vu:case Oi:return{byteLength:2,components:1};case Tc:case Ec:return{byteLength:2,components:4};case tr:case Sc:case ui:return{byteLength:4,components:1};case yu:case xu:return{byteLength:4,components:3}}throw new Error(`Unknown texture type ${s}.`)}(n);switch(t){case 1021:return r*e;case wc:case Ac:return r*e/i.components*i.byteLength;case 1030:case 1031:return r*e*2/i.components*i.byteLength;case 1022:return r*e*3/i.components*i.byteLength;case Si:case 1033:return r*e*4/i.components*i.byteLength;case 33776:case 33777:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 33778:case 33779:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 35841:case 35843:return Math.max(r,16)*Math.max(e,8)/4;case 35840:case 35842:return Math.max(r,8)*Math.max(e,8)/2;case 36196:case 37492:case 37488:case 37489:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 37496:case 37490:case 37491:case 37808:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 37809:return Math.floor((r+4)/5)*Math.floor((e+3)/4)*16;case 37810:return Math.floor((r+4)/5)*Math.floor((e+4)/5)*16;case 37811:return Math.floor((r+5)/6)*Math.floor((e+4)/5)*16;case 37812:return Math.floor((r+5)/6)*Math.floor((e+5)/6)*16;case 37813:return Math.floor((r+7)/8)*Math.floor((e+4)/5)*16;case 37814:return Math.floor((r+7)/8)*Math.floor((e+5)/6)*16;case 37815:return Math.floor((r+7)/8)*Math.floor((e+7)/8)*16;case 37816:return Math.floor((r+9)/10)*Math.floor((e+4)/5)*16;case 37817:return Math.floor((r+9)/10)*Math.floor((e+5)/6)*16;case 37818:return Math.floor((r+9)/10)*Math.floor((e+7)/8)*16;case 37819:return Math.floor((r+9)/10)*Math.floor((e+9)/10)*16;case 37820:return Math.floor((r+11)/12)*Math.floor((e+9)/10)*16;case 37821:return Math.floor((r+11)/12)*Math.floor((e+11)/12)*16;case 36492:case 36494:case 36495:return Math.ceil(r/4)*Math.ceil(e/4)*16;case 36283:case 36284:return Math.ceil(r/4)*Math.ceil(e/4)*8;case 36285:case 36286:return Math.ceil(r/4)*Math.ceil(e/4)*16}throw new Error(`Unable to determine texture byte length for ${t} format.`)}typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("register",{detail:{revision:El}})),typeof window<"u"&&(window.__THREE__?nt("WARNING: Multiple instances of Three.js being imported."):window.__THREE__=El);function nm(){let r=null,e=!1,t=null,n=null;function i(s,a){t(s,a),n=r.requestAnimationFrame(i)}return{start:function(){e!==!0&&t!==null&&(n=r.requestAnimationFrame(i),e=!0)},stop:function(){r.cancelAnimationFrame(n),e=!1},setAnimationLoop:function(s){t=s},setContext:function(s){r=s}}}function M0(r){let e=new WeakMap;return{get:function(t){return t.isInterleavedBufferAttribute&&(t=t.data),e.get(t)},remove:function(t){t.isInterleavedBufferAttribute&&(t=t.data);let n=e.get(t);n&&(r.deleteBuffer(n.buffer),e.delete(t))},update:function(t,n){if(t.isInterleavedBufferAttribute&&(t=t.data),t.isGLBufferAttribute){let s=e.get(t);return void((!s||s.version<t.version)&&e.set(t,{buffer:t.buffer,type:t.type,bytesPerElement:t.elementSize,version:t.version}))}let i=e.get(t);if(i===void 0)e.set(t,function(s,a){let o=s.array,c=s.usage,l=o.byteLength,d=r.createBuffer(),p;if(r.bindBuffer(a,d),r.bufferData(a,o,c),s.onUploadCallback(),o instanceof Float32Array)p=r.FLOAT;else if(typeof Float16Array<"u"&&o instanceof Float16Array)p=r.HALF_FLOAT;else if(o instanceof Uint16Array)p=s.isFloat16BufferAttribute?r.HALF_FLOAT:r.UNSIGNED_SHORT;else if(o instanceof Int16Array)p=r.SHORT;else if(o instanceof Uint32Array)p=r.UNSIGNED_INT;else if(o instanceof Int32Array)p=r.INT;else if(o instanceof Int8Array)p=r.BYTE;else if(o instanceof Uint8Array)p=r.UNSIGNED_BYTE;else{if(!(o instanceof Uint8ClampedArray))throw new Error("THREE.WebGLAttributes: Unsupported buffer data format: "+o);p=r.UNSIGNED_BYTE}return{buffer:d,type:p,bytesPerElement:o.BYTES_PER_ELEMENT,version:s.version,size:l}}(t,n));else if(i.version<t.version){if(i.size!==t.array.byteLength)throw new Error("THREE.WebGLAttributes: The size of the buffer attribute's array buffer does not match the original size. Resizing buffer attributes is not supported.");(function(s,a,o){let c=a.array,l=a.updateRanges;if(r.bindBuffer(o,s),l.length===0)r.bufferSubData(o,0,c);else{l.sort((p,f)=>p.start-f.start);let d=0;for(let p=1;p<l.length;p++){let f=l[d],m=l[p];m.start<=f.start+f.count+1?f.count=Math.max(f.count,m.start+m.count-f.start):(++d,l[d]=m)}l.length=d+1;for(let p=0,f=l.length;p<f;p++){let m=l[p];r.bufferSubData(o,m.start*c.BYTES_PER_ELEMENT,c,m.start,m.count)}a.clearUpdateRanges()}a.onUploadCallback()})(i.buffer,t,n),i.version=t.version}}}}var _t={alphahash_fragment:`#ifdef USE_ALPHAHASH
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
}`},Ge={common:{diffuse:{value:new ke(16777215)},opacity:{value:1},map:{value:null},mapTransform:{value:new pt},alphaMap:{value:null},alphaMapTransform:{value:new pt},alphaTest:{value:0}},specularmap:{specularMap:{value:null},specularMapTransform:{value:new pt}},envmap:{envMap:{value:null},envMapRotation:{value:new pt},flipEnvMap:{value:-1},reflectivity:{value:1},ior:{value:1.5},refractionRatio:{value:.98},dfgLUT:{value:null}},aomap:{aoMap:{value:null},aoMapIntensity:{value:1},aoMapTransform:{value:new pt}},lightmap:{lightMap:{value:null},lightMapIntensity:{value:1},lightMapTransform:{value:new pt}},bumpmap:{bumpMap:{value:null},bumpMapTransform:{value:new pt},bumpScale:{value:1}},normalmap:{normalMap:{value:null},normalMapTransform:{value:new pt},normalScale:{value:new Re(1,1)}},displacementmap:{displacementMap:{value:null},displacementMapTransform:{value:new pt},displacementScale:{value:1},displacementBias:{value:0}},emissivemap:{emissiveMap:{value:null},emissiveMapTransform:{value:new pt}},metalnessmap:{metalnessMap:{value:null},metalnessMapTransform:{value:new pt}},roughnessmap:{roughnessMap:{value:null},roughnessMapTransform:{value:new pt}},gradientmap:{gradientMap:{value:null}},fog:{fogDensity:{value:25e-5},fogNear:{value:1},fogFar:{value:2e3},fogColor:{value:new ke(16777215)}},lights:{ambientLightColor:{value:[]},lightProbe:{value:[]},directionalLights:{value:[],properties:{direction:{},color:{}}},directionalLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},directionalShadowMatrix:{value:[]},spotLights:{value:[],properties:{color:{},position:{},direction:{},distance:{},coneCos:{},penumbraCos:{},decay:{}}},spotLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},spotLightMap:{value:[]},spotLightMatrix:{value:[]},pointLights:{value:[],properties:{color:{},position:{},decay:{},distance:{}}},pointLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{},shadowCameraNear:{},shadowCameraFar:{}}},pointShadowMatrix:{value:[]},hemisphereLights:{value:[],properties:{direction:{},skyColor:{},groundColor:{}}},rectAreaLights:{value:[],properties:{color:{},position:{},width:{},height:{}}},ltc_1:{value:null},ltc_2:{value:null}},points:{diffuse:{value:new ke(16777215)},opacity:{value:1},size:{value:1},scale:{value:1},map:{value:null},alphaMap:{value:null},alphaMapTransform:{value:new pt},alphaTest:{value:0},uvTransform:{value:new pt}},sprite:{diffuse:{value:new ke(16777215)},opacity:{value:1},center:{value:new Re(.5,.5)},rotation:{value:0},map:{value:null},mapTransform:{value:new pt},alphaMap:{value:null},alphaMapTransform:{value:new pt},alphaTest:{value:0}}},Bi={basic:{uniforms:Tn([Ge.common,Ge.specularmap,Ge.envmap,Ge.aomap,Ge.lightmap,Ge.fog]),vertexShader:_t.meshbasic_vert,fragmentShader:_t.meshbasic_frag},lambert:{uniforms:Tn([Ge.common,Ge.specularmap,Ge.envmap,Ge.aomap,Ge.lightmap,Ge.emissivemap,Ge.bumpmap,Ge.normalmap,Ge.displacementmap,Ge.fog,Ge.lights,{emissive:{value:new ke(0)},envMapIntensity:{value:1}}]),vertexShader:_t.meshlambert_vert,fragmentShader:_t.meshlambert_frag},phong:{uniforms:Tn([Ge.common,Ge.specularmap,Ge.envmap,Ge.aomap,Ge.lightmap,Ge.emissivemap,Ge.bumpmap,Ge.normalmap,Ge.displacementmap,Ge.fog,Ge.lights,{emissive:{value:new ke(0)},specular:{value:new ke(1118481)},shininess:{value:30},envMapIntensity:{value:1}}]),vertexShader:_t.meshphong_vert,fragmentShader:_t.meshphong_frag},standard:{uniforms:Tn([Ge.common,Ge.envmap,Ge.aomap,Ge.lightmap,Ge.emissivemap,Ge.bumpmap,Ge.normalmap,Ge.displacementmap,Ge.roughnessmap,Ge.metalnessmap,Ge.fog,Ge.lights,{emissive:{value:new ke(0)},roughness:{value:1},metalness:{value:0},envMapIntensity:{value:1}}]),vertexShader:_t.meshphysical_vert,fragmentShader:_t.meshphysical_frag},toon:{uniforms:Tn([Ge.common,Ge.aomap,Ge.lightmap,Ge.emissivemap,Ge.bumpmap,Ge.normalmap,Ge.displacementmap,Ge.gradientmap,Ge.fog,Ge.lights,{emissive:{value:new ke(0)}}]),vertexShader:_t.meshtoon_vert,fragmentShader:_t.meshtoon_frag},matcap:{uniforms:Tn([Ge.common,Ge.bumpmap,Ge.normalmap,Ge.displacementmap,Ge.fog,{matcap:{value:null}}]),vertexShader:_t.meshmatcap_vert,fragmentShader:_t.meshmatcap_frag},points:{uniforms:Tn([Ge.points,Ge.fog]),vertexShader:_t.points_vert,fragmentShader:_t.points_frag},dashed:{uniforms:Tn([Ge.common,Ge.fog,{scale:{value:1},dashSize:{value:1},totalSize:{value:2}}]),vertexShader:_t.linedashed_vert,fragmentShader:_t.linedashed_frag},depth:{uniforms:Tn([Ge.common,Ge.displacementmap]),vertexShader:_t.depth_vert,fragmentShader:_t.depth_frag},normal:{uniforms:Tn([Ge.common,Ge.bumpmap,Ge.normalmap,Ge.displacementmap,{opacity:{value:1}}]),vertexShader:_t.meshnormal_vert,fragmentShader:_t.meshnormal_frag},sprite:{uniforms:Tn([Ge.sprite,Ge.fog]),vertexShader:_t.sprite_vert,fragmentShader:_t.sprite_frag},background:{uniforms:{uvTransform:{value:new pt},t2D:{value:null},backgroundIntensity:{value:1}},vertexShader:_t.background_vert,fragmentShader:_t.background_frag},backgroundCube:{uniforms:{envMap:{value:null},flipEnvMap:{value:-1},backgroundBlurriness:{value:0},backgroundIntensity:{value:1},backgroundRotation:{value:new pt}},vertexShader:_t.backgroundCube_vert,fragmentShader:_t.backgroundCube_frag},cube:{uniforms:{tCube:{value:null},tFlip:{value:-1},opacity:{value:1}},vertexShader:_t.cube_vert,fragmentShader:_t.cube_frag},equirect:{uniforms:{tEquirect:{value:null}},vertexShader:_t.equirect_vert,fragmentShader:_t.equirect_frag},distance:{uniforms:Tn([Ge.common,Ge.displacementmap,{referencePosition:{value:new U},nearDistance:{value:1},farDistance:{value:1e3}}]),vertexShader:_t.distance_vert,fragmentShader:_t.distance_frag},shadow:{uniforms:Tn([Ge.lights,Ge.fog,{color:{value:new ke(0)},opacity:{value:1}}]),vertexShader:_t.shadow_vert,fragmentShader:_t.shadow_frag}};Bi.physical={uniforms:Tn([Bi.standard.uniforms,{clearcoat:{value:0},clearcoatMap:{value:null},clearcoatMapTransform:{value:new pt},clearcoatNormalMap:{value:null},clearcoatNormalMapTransform:{value:new pt},clearcoatNormalScale:{value:new Re(1,1)},clearcoatRoughness:{value:0},clearcoatRoughnessMap:{value:null},clearcoatRoughnessMapTransform:{value:new pt},dispersion:{value:0},iridescence:{value:0},iridescenceMap:{value:null},iridescenceMapTransform:{value:new pt},iridescenceIOR:{value:1.3},iridescenceThicknessMinimum:{value:100},iridescenceThicknessMaximum:{value:400},iridescenceThicknessMap:{value:null},iridescenceThicknessMapTransform:{value:new pt},sheen:{value:0},sheenColor:{value:new ke(0)},sheenColorMap:{value:null},sheenColorMapTransform:{value:new pt},sheenRoughness:{value:1},sheenRoughnessMap:{value:null},sheenRoughnessMapTransform:{value:new pt},transmission:{value:0},transmissionMap:{value:null},transmissionMapTransform:{value:new pt},transmissionSamplerSize:{value:new Re},transmissionSamplerMap:{value:null},thickness:{value:0},thicknessMap:{value:null},thicknessMapTransform:{value:new pt},attenuationDistance:{value:0},attenuationColor:{value:new ke(0)},specularColor:{value:new ke(1,1,1)},specularColorMap:{value:null},specularColorMapTransform:{value:new pt},specularIntensity:{value:1},specularIntensityMap:{value:null},specularIntensityMapTransform:{value:new pt},anisotropyVector:{value:new Re},anisotropyMap:{value:null},anisotropyMapTransform:{value:new pt}}]),vertexShader:_t.meshphysical_vert,fragmentShader:_t.meshphysical_frag};var Nc={r:0,b:0,g:0},es=new Zn,b0=new lt;function S0(r,e,t,n,i,s){let a=new ke(0),o,c,l=i===!0?0:1,d=null,p=0,f=null;function m(g){let u=g.isScene===!0?g.background:null;if(u&&u.isTexture){let y=g.backgroundBlurriness>0;u=e.get(u,y)}return u}function v(g,u){g.getRGB(Nc,rd(r)),t.buffers.color.setClear(Nc.r,Nc.g,Nc.b,u,s)}return{getClearColor:function(){return a},setClearColor:function(g,u=1){a.set(g),l=u,v(a,l)},getClearAlpha:function(){return l},setClearAlpha:function(g){l=g,v(a,l)},render:function(g){let u=!1,y=m(g);y===null?v(a,l):y&&y.isColor&&(v(y,1),u=!0);let x=r.xr.getEnvironmentBlendMode();x==="additive"?t.buffers.color.setClear(0,0,0,1,s):x==="alpha-blend"&&t.buffers.color.setClear(0,0,0,0,s),(r.autoClear||u)&&(t.buffers.depth.setTest(!0),t.buffers.depth.setMask(!0),t.buffers.color.setMask(!0),r.clear(r.autoClearColor,r.autoClearDepth,r.autoClearStencil))},addToRenderList:function(g,u){let y=m(u);y&&(y.isCubeTexture||y.mapping===yo)?(c===void 0&&(c=new wt(new dn(1,1,1),new Kn({name:"BackgroundCubeMaterial",uniforms:Qr(Bi.backgroundCube.uniforms),vertexShader:Bi.backgroundCube.vertexShader,fragmentShader:Bi.backgroundCube.fragmentShader,side:Fn,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),c.geometry.deleteAttribute("normal"),c.geometry.deleteAttribute("uv"),c.onBeforeRender=function(x,T,w){this.matrixWorld.copyPosition(w.matrixWorld)},Object.defineProperty(c.material,"envMap",{get:function(){return this.uniforms.envMap.value}}),n.update(c)),es.copy(u.backgroundRotation),es.x*=-1,es.y*=-1,es.z*=-1,y.isCubeTexture&&y.isRenderTargetTexture===!1&&(es.y*=-1,es.z*=-1),c.material.uniforms.envMap.value=y,c.material.uniforms.flipEnvMap.value=y.isCubeTexture&&y.isRenderTargetTexture===!1?-1:1,c.material.uniforms.backgroundBlurriness.value=u.backgroundBlurriness,c.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,c.material.uniforms.backgroundRotation.value.setFromMatrix4(b0.makeRotationFromEuler(es)),c.material.toneMapped=St.getTransfer(y.colorSpace)!==Ct,d===y&&p===y.version&&f===r.toneMapping||(c.material.needsUpdate=!0,d=y,p=y.version,f=r.toneMapping),c.layers.enableAll(),g.unshift(c,c.geometry,c.material,0,0,null)):y&&y.isTexture&&(o===void 0&&(o=new wt(new Sn(2,2),new Kn({name:"BackgroundMaterial",uniforms:Qr(Bi.background.uniforms),vertexShader:Bi.background.vertexShader,fragmentShader:Bi.background.fragmentShader,side:Js,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),o.geometry.deleteAttribute("normal"),Object.defineProperty(o.material,"map",{get:function(){return this.uniforms.t2D.value}}),n.update(o)),o.material.uniforms.t2D.value=y,o.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,o.material.toneMapped=St.getTransfer(y.colorSpace)!==Ct,y.matrixAutoUpdate===!0&&y.updateMatrix(),o.material.uniforms.uvTransform.value.copy(y.matrix),d===y&&p===y.version&&f===r.toneMapping||(o.material.needsUpdate=!0,d=y,p=y.version,f=r.toneMapping),o.layers.enableAll(),g.unshift(o,o.geometry,o.material,0,0,null))},dispose:function(){c!==void 0&&(c.geometry.dispose(),c.material.dispose(),c=void 0),o!==void 0&&(o.geometry.dispose(),o.material.dispose(),o=void 0)}}}function T0(r,e){let t=r.getParameter(r.MAX_VERTEX_ATTRIBS),n={},i=l(null),s=i,a=!1;function o(y){return r.bindVertexArray(y)}function c(y){return r.deleteVertexArray(y)}function l(y){let x=[],T=[],w=[];for(let P=0;P<t;P++)x[P]=0,T[P]=0,w[P]=0;return{geometry:null,program:null,wireframe:!1,newAttributes:x,enabledAttributes:T,attributeDivisors:w,object:y,attributes:{},index:null}}function d(){let y=s.newAttributes;for(let x=0,T=y.length;x<T;x++)y[x]=0}function p(y){f(y,0)}function f(y,x){let T=s.newAttributes,w=s.enabledAttributes,P=s.attributeDivisors;T[y]=1,w[y]===0&&(r.enableVertexAttribArray(y),w[y]=1),P[y]!==x&&(r.vertexAttribDivisor(y,x),P[y]=x)}function m(){let y=s.newAttributes,x=s.enabledAttributes;for(let T=0,w=x.length;T<w;T++)x[T]!==y[T]&&(r.disableVertexAttribArray(T),x[T]=0)}function v(y,x,T,w,P,I,W){W===!0?r.vertexAttribIPointer(y,x,T,P,I):r.vertexAttribPointer(y,x,T,w,P,I)}function g(){u(),a=!0,s!==i&&(s=i,o(s.object))}function u(){i.geometry=null,i.program=null,i.wireframe=!1}return{setup:function(y,x,T,w,P){let I=!1,W=function(Y,z,se,ae){let ee=ae.wireframe===!0,re=n[z.id];re===void 0&&(re={},n[z.id]=re);let ie=Y.isInstancedMesh===!0?Y.id:0,oe=re[ie];oe===void 0&&(oe={},re[ie]=oe);let ue=oe[se.id];ue===void 0&&(ue={},oe[se.id]=ue);let K=ue[ee];return K===void 0&&(K=l(r.createVertexArray()),ue[ee]=K),K}(y,w,T,x);s!==W&&(s=W,o(s.object)),I=function(Y,z,se,ae){let ee=s.attributes,re=z.attributes,ie=0,oe=se.getAttributes();for(let ue in oe)if(oe[ue].location>=0){let K=ee[ue],fe=re[ue];if(fe===void 0&&(ue==="instanceMatrix"&&Y.instanceMatrix&&(fe=Y.instanceMatrix),ue==="instanceColor"&&Y.instanceColor&&(fe=Y.instanceColor)),K===void 0||K.attribute!==fe||fe&&K.data!==fe.data)return!0;ie++}return s.attributesNum!==ie||s.index!==ae}(y,w,T,P),I&&function(Y,z,se,ae){let ee={},re=z.attributes,ie=0,oe=se.getAttributes();for(let ue in oe)if(oe[ue].location>=0){let K=re[ue];K===void 0&&(ue==="instanceMatrix"&&Y.instanceMatrix&&(K=Y.instanceMatrix),ue==="instanceColor"&&Y.instanceColor&&(K=Y.instanceColor));let fe={};fe.attribute=K,K&&K.data&&(fe.data=K.data),ee[ue]=fe,ie++}s.attributes=ee,s.attributesNum=ie,s.index=ae}(y,w,T,P),P!==null&&e.update(P,r.ELEMENT_ARRAY_BUFFER),(I||a)&&(a=!1,function(Y,z,se,ae){d();let ee=ae.attributes,re=se.getAttributes(),ie=z.defaultAttributeValues;for(let oe in re){let ue=re[oe];if(ue.location>=0){let K=ee[oe];if(K===void 0&&(oe==="instanceMatrix"&&Y.instanceMatrix&&(K=Y.instanceMatrix),oe==="instanceColor"&&Y.instanceColor&&(K=Y.instanceColor)),K!==void 0){let fe=K.normalized,ve=K.itemSize,Ce=e.get(K);if(Ce===void 0)continue;let Ue=Ce.buffer,Be=Ce.type,be=Ce.bytesPerElement,Pe=Be===r.INT||Be===r.UNSIGNED_INT||K.gpuType===Sc;if(K.isInterleavedBufferAttribute){let Ne=K.data,Xe=Ne.stride,Ve=K.offset;if(Ne.isInstancedInterleavedBuffer){for(let N=0;N<ue.locationSize;N++)f(ue.location+N,Ne.meshPerAttribute);Y.isInstancedMesh!==!0&&ae._maxInstanceCount===void 0&&(ae._maxInstanceCount=Ne.meshPerAttribute*Ne.count)}else for(let N=0;N<ue.locationSize;N++)p(ue.location+N);r.bindBuffer(r.ARRAY_BUFFER,Ue);for(let N=0;N<ue.locationSize;N++)v(ue.location+N,ve/ue.locationSize,Be,fe,Xe*be,(Ve+ve/ue.locationSize*N)*be,Pe)}else{if(K.isInstancedBufferAttribute){for(let Ne=0;Ne<ue.locationSize;Ne++)f(ue.location+Ne,K.meshPerAttribute);Y.isInstancedMesh!==!0&&ae._maxInstanceCount===void 0&&(ae._maxInstanceCount=K.meshPerAttribute*K.count)}else for(let Ne=0;Ne<ue.locationSize;Ne++)p(ue.location+Ne);r.bindBuffer(r.ARRAY_BUFFER,Ue);for(let Ne=0;Ne<ue.locationSize;Ne++)v(ue.location+Ne,ve/ue.locationSize,Be,fe,ve*be,ve/ue.locationSize*Ne*be,Pe)}}else if(ie!==void 0){let fe=ie[oe];if(fe!==void 0)switch(fe.length){case 2:r.vertexAttrib2fv(ue.location,fe);break;case 3:r.vertexAttrib3fv(ue.location,fe);break;case 4:r.vertexAttrib4fv(ue.location,fe);break;default:r.vertexAttrib1fv(ue.location,fe)}}}}m()}(y,x,T,w),P!==null&&r.bindBuffer(r.ELEMENT_ARRAY_BUFFER,e.get(P).buffer))},reset:g,resetDefaultState:u,dispose:function(){g();for(let y in n){let x=n[y];for(let T in x){let w=x[T];for(let P in w){let I=w[P];for(let W in I)c(I[W].object),delete I[W];delete w[P]}}delete n[y]}},releaseStatesOfGeometry:function(y){if(n[y.id]===void 0)return;let x=n[y.id];for(let T in x){let w=x[T];for(let P in w){let I=w[P];for(let W in I)c(I[W].object),delete I[W];delete w[P]}}delete n[y.id]},releaseStatesOfObject:function(y){for(let x in n){let T=n[x],w=y.isInstancedMesh===!0?y.id:0,P=T[w];if(P!==void 0){for(let I in P){let W=P[I];for(let Y in W)c(W[Y].object),delete W[Y];delete P[I]}delete T[w],Object.keys(T).length===0&&delete n[x]}}},releaseStatesOfProgram:function(y){for(let x in n){let T=n[x];for(let w in T){let P=T[w];if(P[y.id]===void 0)continue;let I=P[y.id];for(let W in I)c(I[W].object),delete I[W];delete P[y.id]}}},initAttributes:d,enableAttribute:p,disableUnusedAttributes:m}}function E0(r,e,t){let n;function i(s,a,o){o!==0&&(r.drawArraysInstanced(n,s,a,o),t.update(a,n,o))}this.setMode=function(s){n=s},this.render=function(s,a){r.drawArrays(n,s,a),t.update(a,n,1)},this.renderInstances=i,this.renderMultiDraw=function(s,a,o){if(o===0)return;e.get("WEBGL_multi_draw").multiDrawArraysWEBGL(n,s,0,a,0,o);let c=0;for(let l=0;l<o;l++)c+=a[l];t.update(c,n,1)},this.renderMultiDrawInstances=function(s,a,o,c){if(o===0)return;let l=e.get("WEBGL_multi_draw");if(l===null)for(let d=0;d<s.length;d++)i(s[d],a[d],c[d]);else{l.multiDrawArraysInstancedWEBGL(n,s,0,a,0,c,0,o);let d=0;for(let p=0;p<o;p++)d+=a[p]*c[p];t.update(d,n,1)}}}function w0(r,e,t,n){let i;function s(c){if(c==="highp"){if(r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.HIGH_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.HIGH_FLOAT).precision>0)return"highp";c="mediump"}return c==="mediump"&&r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.MEDIUM_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.MEDIUM_FLOAT).precision>0?"mediump":"lowp"}let a=t.precision!==void 0?t.precision:"highp",o=s(a);return o!==a&&(nt("WebGLRenderer:",a,"not supported, using",o,"instead."),a=o),{isWebGL2:!0,getMaxAnisotropy:function(){if(i!==void 0)return i;if(e.has("EXT_texture_filter_anisotropic")===!0){let c=e.get("EXT_texture_filter_anisotropic");i=r.getParameter(c.MAX_TEXTURE_MAX_ANISOTROPY_EXT)}else i=0;return i},getMaxPrecision:s,textureFormatReadable:function(c){return c===Si||n.convert(c)===r.getParameter(r.IMPLEMENTATION_COLOR_READ_FORMAT)},textureTypeReadable:function(c){let l=c===Oi&&(e.has("EXT_color_buffer_half_float")||e.has("EXT_color_buffer_float"));return!(c!==$n&&n.convert(c)!==r.getParameter(r.IMPLEMENTATION_COLOR_READ_TYPE)&&c!==ui&&!l)},precision:a,logarithmicDepthBuffer:t.logarithmicDepthBuffer===!0,reversedDepthBuffer:t.reversedDepthBuffer===!0&&e.has("EXT_clip_control"),maxTextures:r.getParameter(r.MAX_TEXTURE_IMAGE_UNITS),maxVertexTextures:r.getParameter(r.MAX_VERTEX_TEXTURE_IMAGE_UNITS),maxTextureSize:r.getParameter(r.MAX_TEXTURE_SIZE),maxCubemapSize:r.getParameter(r.MAX_CUBE_MAP_TEXTURE_SIZE),maxAttributes:r.getParameter(r.MAX_VERTEX_ATTRIBS),maxVertexUniforms:r.getParameter(r.MAX_VERTEX_UNIFORM_VECTORS),maxVaryings:r.getParameter(r.MAX_VARYING_VECTORS),maxFragmentUniforms:r.getParameter(r.MAX_FRAGMENT_UNIFORM_VECTORS),maxSamples:r.getParameter(r.MAX_SAMPLES),samples:r.getParameter(r.SAMPLES)}}function A0(r){let e=this,t=null,n=0,i=!1,s=!1,a=new ln,o=new pt,c={value:null,needsUpdate:!1};function l(d,p,f,m){let v=d!==null?d.length:0,g=null;if(v!==0){if(g=c.value,m!==!0||g===null){let u=f+4*v,y=p.matrixWorldInverse;o.getNormalMatrix(y),(g===null||g.length<u)&&(g=new Float32Array(u));for(let x=0,T=f;x!==v;++x,T+=4)a.copy(d[x]).applyMatrix4(y,o),a.normal.toArray(g,T),g[T+3]=a.constant}c.value=g,c.needsUpdate=!0}return e.numPlanes=v,e.numIntersection=0,g}this.uniform=c,this.numPlanes=0,this.numIntersection=0,this.init=function(d,p){let f=d.length!==0||p||n!==0||i;return i=p,n=d.length,f},this.beginShadows=function(){s=!0,l(null)},this.endShadows=function(){s=!1},this.setGlobalState=function(d,p){t=l(d,p,0)},this.setState=function(d,p,f){let m=d.clippingPlanes,v=d.clipIntersection,g=d.clipShadows,u=r.get(d);if(!i||m===null||m.length===0||s&&!g)s?l(null):function(){c.value!==t&&(c.value=t,c.needsUpdate=n>0),e.numPlanes=n,e.numIntersection=0}();else{let y=s?0:n,x=4*y,T=u.clippingState||null;c.value=T,T=l(m,p,x,f);for(let w=0;w!==x;++w)T[w]=t[w];u.clippingState=T,this.numIntersection=v?this.numPlanes:0,this.numPlanes+=y}}}var Uf=[.125,.215,.35,.446,.526,.582],Mo=20,bo=new Xs,Nf=new ke,od=null,ld=0,cd=0,hd=!1,C0=new U,Fc=class{constructor(e){this._renderer=e,this._pingPongRenderTarget=null,this._lodMax=0,this._cubeSize=0,this._sizeLods=[],this._sigmas=[],this._lodMeshes=[],this._backgroundBox=null,this._cubemapMaterial=null,this._equirectMaterial=null,this._blurMaterial=null,this._ggxMaterial=null}fromScene(e,t=0,n=.1,i=100,s={}){let{size:a=256,position:o=C0}=s;od=this._renderer.getRenderTarget(),ld=this._renderer.getActiveCubeFace(),cd=this._renderer.getActiveMipmapLevel(),hd=this._renderer.xr.enabled,this._renderer.xr.enabled=!1,this._setSize(a);let c=this._allocateTargets();return c.depthBuffer=!0,this._sceneToCubeUV(e,n,i,c,o),t>0&&this._blur(c,0,0,t),this._applyPMREM(c),this._cleanup(c),c}fromEquirectangular(e,t=null){return this._fromTexture(e,t)}fromCubemap(e,t=null){return this._fromTexture(e,t)}compileCubemapShader(){this._cubemapMaterial===null&&(this._cubemapMaterial=Bf(),this._compileMaterial(this._cubemapMaterial))}compileEquirectangularShader(){this._equirectMaterial===null&&(this._equirectMaterial=Ff(),this._compileMaterial(this._equirectMaterial))}dispose(){this._dispose(),this._cubemapMaterial!==null&&this._cubemapMaterial.dispose(),this._equirectMaterial!==null&&this._equirectMaterial.dispose(),this._backgroundBox!==null&&(this._backgroundBox.geometry.dispose(),this._backgroundBox.material.dispose())}_setSize(e){this._lodMax=Math.floor(Math.log2(e)),this._cubeSize=Math.pow(2,this._lodMax)}_dispose(){this._blurMaterial!==null&&this._blurMaterial.dispose(),this._ggxMaterial!==null&&this._ggxMaterial.dispose(),this._pingPongRenderTarget!==null&&this._pingPongRenderTarget.dispose();for(let e=0;e<this._lodMeshes.length;e++)this._lodMeshes[e].geometry.dispose()}_cleanup(e){this._renderer.setRenderTarget(od,ld,cd),this._renderer.xr.enabled=hd,e.scissorTest=!1,na(e,0,0,e.width,e.height)}_fromTexture(e,t){e.mapping===$s||e.mapping===Yr?this._setSize(e.image.length===0?16:e.image[0].width||e.image[0].image.width):this._setSize(e.image.width/4),od=this._renderer.getRenderTarget(),ld=this._renderer.getActiveCubeFace(),cd=this._renderer.getActiveMipmapLevel(),hd=this._renderer.xr.enabled,this._renderer.xr.enabled=!1;let n=t||this._allocateTargets();return this._textureToCubeUV(e,n),this._applyPMREM(n),this._cleanup(n),n}_allocateTargets(){let e=3*Math.max(this._cubeSize,112),t=4*this._cubeSize,n={magFilter:on,minFilter:on,generateMipmaps:!1,type:Oi,format:Si,colorSpace:Hr,depthBuffer:!1},i=Of(e,t,n);if(this._pingPongRenderTarget===null||this._pingPongRenderTarget.width!==e||this._pingPongRenderTarget.height!==t){this._pingPongRenderTarget!==null&&this._dispose(),this._pingPongRenderTarget=Of(e,t,n);let{_lodMax:s}=this;({lodMeshes:this._lodMeshes,sizeLods:this._sizeLods,sigmas:this._sigmas}=function(a){let o=[],c=[],l=[],d=a,p=a-4+1+Uf.length;for(let f=0;f<p;f++){let m=Math.pow(2,d);o.push(m);let v=1/m;f>a-4?v=Uf[f-a+4-1]:f===0&&(v=0),c.push(v);let g=1/(m-2),u=-g,y=1+g,x=[u,u,y,u,y,y,u,u,y,y,u,y],T=6,w=6,P=3,I=2,W=1,Y=new Float32Array(P*w*T),z=new Float32Array(I*w*T),se=new Float32Array(W*w*T);for(let ee=0;ee<T;ee++){let re=ee%3*2/3-1,ie=ee>2?0:-1,oe=[re,ie,0,re+2/3,ie,0,re+2/3,ie+1,0,re,ie,0,re+2/3,ie+1,0,re,ie+1,0];Y.set(oe,P*w*ee),z.set(x,I*w*ee);let ue=[ee,ee,ee,ee,ee,ee];se.set(ue,W*w*ee)}let ae=new Et;ae.setAttribute("position",new hn(Y,P)),ae.setAttribute("uv",new hn(z,I)),ae.setAttribute("faceIndex",new hn(se,W)),l.push(new wt(ae,null)),d>4&&d--}return{lodMeshes:l,sizeLods:o,sigmas:c}}(s)),this._blurMaterial=function(a,o,c){let l=new Float32Array(Mo),d=new U(0,1,0);return new Kn({name:"SphericalGaussianBlur",defines:{n:Mo,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/c,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},samples:{value:1},weights:{value:l},latitudinal:{value:!1},dTheta:{value:0},mipInt:{value:0},poleAxis:{value:d}},vertexShader:Bc(),fragmentShader:`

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
		`,blending:Ni,depthTest:!1,depthWrite:!1})}(s,e,t),this._ggxMaterial=function(a,o,c){return new Kn({name:"PMREMGGXConvolution",defines:{GGX_SAMPLES:256,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/c,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},roughness:{value:0},mipInt:{value:0}},vertexShader:Bc(),fragmentShader:`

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
		`,blending:Ni,depthTest:!1,depthWrite:!1})}(s,e,t)}return i}_compileMaterial(e){let t=new wt(new Et,e);this._renderer.compile(t,bo)}_sceneToCubeUV(e,t,n,i,s){let a=new cn(90,1,t,n),o=[1,-1,1,1,1,1],c=[1,1,1,-1,-1,-1],l=this._renderer,d=l.autoClear,p=l.toneMapping;l.getClearColor(Nf),l.toneMapping=bi,l.autoClear=!1,l.state.buffers.depth.getReversed()&&(l.setRenderTarget(i),l.clearDepth(),l.setRenderTarget(null)),this._backgroundBox===null&&(this._backgroundBox=new wt(new dn,new Kt({name:"PMREM.Background",side:Fn,depthWrite:!1,depthTest:!1})));let f=this._backgroundBox,m=f.material,v=!1,g=e.background;g?g.isColor&&(m.color.copy(g),e.background=null,v=!0):(m.color.copy(Nf),v=!0);for(let u=0;u<6;u++){let y=u%3;y===0?(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x+c[u],s.y,s.z)):y===1?(a.up.set(0,0,o[u]),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y+c[u],s.z)):(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y,s.z+c[u]));let x=this._cubeSize;na(i,y*x,u>2?x:0,x,x),l.setRenderTarget(i),v&&l.render(f,a),l.render(e,a)}l.toneMapping=p,l.autoClear=d,e.background=g}_textureToCubeUV(e,t){let n=this._renderer,i=e.mapping===$s||e.mapping===Yr;i?(this._cubemapMaterial===null&&(this._cubemapMaterial=Bf()),this._cubemapMaterial.uniforms.flipEnvMap.value=e.isRenderTargetTexture===!1?-1:1):this._equirectMaterial===null&&(this._equirectMaterial=Ff());let s=i?this._cubemapMaterial:this._equirectMaterial,a=this._lodMeshes[0];a.material=s,s.uniforms.envMap.value=e;let o=this._cubeSize;na(t,0,0,3*o,2*o),n.setRenderTarget(t),n.render(a,bo)}_applyPMREM(e){let t=this._renderer,n=t.autoClear;t.autoClear=!1;let i=this._lodMeshes.length;for(let s=1;s<i;s++)this._applyGGXFilter(e,s-1,s);t.autoClear=n}_applyGGXFilter(e,t,n){let i=this._renderer,s=this._pingPongRenderTarget,a=this._ggxMaterial,o=this._lodMeshes[n];o.material=a;let c=a.uniforms,l=n/(this._lodMeshes.length-1),d=t/(this._lodMeshes.length-1),p=Math.sqrt(l*l-d*d)*(0+1.25*l),{_lodMax:f}=this,m=this._sizeLods[n],v=3*m*(n>f-4?n-f+4:0),g=4*(this._cubeSize-m);c.envMap.value=e.texture,c.roughness.value=p,c.mipInt.value=f-t,na(s,v,g,3*m,2*m),i.setRenderTarget(s),i.render(o,bo),c.envMap.value=s.texture,c.roughness.value=0,c.mipInt.value=f-n,na(e,v,g,3*m,2*m),i.setRenderTarget(e),i.render(o,bo)}_blur(e,t,n,i,s){let a=this._pingPongRenderTarget;this._halfBlur(e,a,t,n,i,"latitudinal",s),this._halfBlur(a,e,n,n,i,"longitudinal",s)}_halfBlur(e,t,n,i,s,a,o){let c=this._renderer,l=this._blurMaterial;a!=="latitudinal"&&a!=="longitudinal"&&ot("blur direction must be either latitudinal or longitudinal!");let d=this._lodMeshes[i];d.material=l;let p=l.uniforms,f=this._sizeLods[n]-1,m=isFinite(s)?Math.PI/(2*f):2*Math.PI/39,v=s/m,g=isFinite(s)?1+Math.floor(3*v):Mo;g>Mo&&nt(`sigmaRadians, ${s}, is too large and will clip, as it requested ${g} samples when the maximum is set to 20`);let u=[],y=0;for(let w=0;w<Mo;++w){let P=w/v,I=Math.exp(-P*P/2);u.push(I),w===0?y+=I:w<g&&(y+=2*I)}for(let w=0;w<u.length;w++)u[w]=u[w]/y;p.envMap.value=e.texture,p.samples.value=g,p.weights.value=u,p.latitudinal.value=a==="latitudinal",o&&(p.poleAxis.value=o);let{_lodMax:x}=this;p.dTheta.value=m,p.mipInt.value=x-n;let T=this._sizeLods[i];na(t,3*T*(i>x-4?i-x+4:0),4*(this._cubeSize-T),3*T,2*T),c.setRenderTarget(t),c.render(d,bo)}};function Of(r,e,t){let n=new Yn(r,e,t);return n.texture.mapping=yo,n.texture.name="PMREM.cubeUv",n.scissorTest=!0,n}function na(r,e,t,n,i){r.viewport.set(e,t,n,i),r.scissor.set(e,t,n,i)}function Ff(){return new Kn({name:"EquirectangularToCubeUV",uniforms:{envMap:{value:null}},vertexShader:Bc(),fragmentShader:`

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
		`,blending:Ni,depthTest:!1,depthWrite:!1})}function Bf(){return new Kn({name:"CubemapToCubeUV",uniforms:{envMap:{value:null},flipEnvMap:{value:-1}},vertexShader:Bc(),fragmentShader:`

			precision mediump float;
			precision mediump int;

			uniform float flipEnvMap;

			varying vec3 vOutputDirection;

			uniform samplerCube envMap;

			void main() {

				gl_FragColor = textureCube( envMap, vec3( flipEnvMap * vOutputDirection.x, vOutputDirection.yz ) );

			}
		`,blending:Ni,depthTest:!1,depthWrite:!1})}function Bc(){return`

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
	`}var zc=class extends Yn{constructor(e=1,t={}){super(e,e,t),this.isWebGLCubeRenderTarget=!0;let n={width:e,height:e,depth:1},i=[n,n,n,n,n,n];this.texture=new Ka(i),this._setTextureOptions(t),this.texture.isRenderTargetTexture=!0}fromEquirectangularTexture(e,t){this.texture.type=t.type,this.texture.colorSpace=t.colorSpace,this.texture.generateMipmaps=t.generateMipmaps,this.texture.minFilter=t.minFilter,this.texture.magFilter=t.magFilter;let n={uniforms:{tEquirect:{value:null}},vertexShader:`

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
			`},i=new dn(5,5,5),s=new Kn({name:"CubemapFromEquirect",uniforms:Qr(n.uniforms),vertexShader:n.vertexShader,fragmentShader:n.fragmentShader,side:Fn,blending:Ni});s.uniforms.tEquirect.value=t;let a=new wt(i,s),o=t.minFilter;return t.minFilter===Zr&&(t.minFilter=on),new _c(1,10,this).update(e,a),t.minFilter=o,a.geometry.dispose(),a.material.dispose(),this}clear(e,t=!0,n=!0,i=!0){let s=e.getRenderTarget();for(let a=0;a<6;a++)e.setRenderTarget(this,a),e.clear(t,n,i);e.setRenderTarget(s)}};function R0(r){let e=new WeakMap,t=new WeakMap,n=null;function i(o,c){return c===xc?o.mapping=$s:c===Mc&&(o.mapping=Yr),o}function s(o){let c=o.target;c.removeEventListener("dispose",s);let l=e.get(c);l!==void 0&&(e.delete(c),l.dispose())}function a(o){let c=o.target;c.removeEventListener("dispose",a);let l=t.get(c);l!==void 0&&(t.delete(c),l.dispose())}return{get:function(o,c=!1){return o==null?null:c?function(l){if(l&&l.isTexture){let d=l.mapping,p=d===xc||d===Mc,f=d===$s||d===Yr;if(p||f){let m=t.get(l),v=m!==void 0?m.texture.pmremVersion:0;if(l.isRenderTargetTexture&&l.pmremVersion!==v)return n===null&&(n=new Fc(r)),m=p?n.fromEquirectangular(l,m):n.fromCubemap(l,m),m.texture.pmremVersion=l.pmremVersion,t.set(l,m),m.texture;if(m!==void 0)return m.texture;{let g=l.image;return p&&g&&g.height>0||f&&g&&function(u){let y=0,x=6;for(let T=0;T<x;T++)u[T]!==void 0&&y++;return y===x}(g)?(n===null&&(n=new Fc(r)),m=p?n.fromEquirectangular(l):n.fromCubemap(l),m.texture.pmremVersion=l.pmremVersion,t.set(l,m),l.addEventListener("dispose",a),m.texture):null}}}return l}(o):function(l){if(l&&l.isTexture){let d=l.mapping;if(d===xc||d===Mc){if(e.has(l))return i(e.get(l).texture,l.mapping);{let p=l.image;if(p&&p.height>0){let f=new zc(p.height);return f.fromEquirectangularTexture(r,l),e.set(l,f),l.addEventListener("dispose",s),i(f.texture,l.mapping)}return null}}}return l}(o)},dispose:function(){e=new WeakMap,t=new WeakMap,n!==null&&(n.dispose(),n=null)}}}function P0(r){let e={};function t(n){if(e[n]!==void 0)return e[n];let i=r.getExtension(n);return e[n]=i,i}return{has:function(n){return t(n)!==null},init:function(){t("EXT_color_buffer_float"),t("WEBGL_clip_cull_distance"),t("OES_texture_float_linear"),t("EXT_color_buffer_half_float"),t("WEBGL_multisampled_render_to_texture"),t("WEBGL_render_shared_exponent")},get:function(n){let i=t(n);return i===null&&Ha("WebGLRenderer: "+n+" extension not supported."),i}}}function I0(r,e,t,n){let i={},s=new WeakMap;function a(c){let l=c.target;l.index!==null&&e.remove(l.index);for(let p in l.attributes)e.remove(l.attributes[p]);l.removeEventListener("dispose",a),delete i[l.id];let d=s.get(l);d&&(e.remove(d),s.delete(l)),n.releaseStatesOfGeometry(l),l.isInstancedBufferGeometry===!0&&delete l._maxInstanceCount,t.memory.geometries--}function o(c){let l=[],d=c.index,p=c.attributes.position,f=0;if(p===void 0)return;if(d!==null){let g=d.array;f=d.version;for(let u=0,y=g.length;u<y;u+=3){let x=g[u+0],T=g[u+1],w=g[u+2];l.push(x,T,T,w,w,x)}}else{let g=p.array;f=p.version;for(let u=0,y=g.length/3-1;u<y;u+=3){let x=u+0,T=u+1,w=u+2;l.push(x,T,T,w,w,x)}}let m=new(p.count>=65535?Xa:ja)(l,1);m.version=f;let v=s.get(c);v&&e.remove(v),s.set(c,m)}return{get:function(c,l){return i[l.id]===!0||(l.addEventListener("dispose",a),i[l.id]=!0,t.memory.geometries++),l},update:function(c){let l=c.attributes;for(let d in l)e.update(l[d],r.ARRAY_BUFFER)},getWireframeAttribute:function(c){let l=s.get(c);if(l){let d=c.index;d!==null&&l.version<d.version&&o(c)}else o(c);return s.get(c)}}}function L0(r,e,t){let n,i,s;function a(o,c,l){l!==0&&(r.drawElementsInstanced(n,c,i,o*s,l),t.update(c,n,l))}this.setMode=function(o){n=o},this.setIndex=function(o){i=o.type,s=o.bytesPerElement},this.render=function(o,c){r.drawElements(n,c,i,o*s),t.update(c,n,1)},this.renderInstances=a,this.renderMultiDraw=function(o,c,l){if(l===0)return;e.get("WEBGL_multi_draw").multiDrawElementsWEBGL(n,c,0,i,o,0,l);let d=0;for(let p=0;p<l;p++)d+=c[p];t.update(d,n,1)},this.renderMultiDrawInstances=function(o,c,l,d){if(l===0)return;let p=e.get("WEBGL_multi_draw");if(p===null)for(let f=0;f<o.length;f++)a(o[f]/s,c[f],d[f]);else{p.multiDrawElementsInstancedWEBGL(n,c,0,i,o,0,d,0,l);let f=0;for(let m=0;m<l;m++)f+=c[m]*d[m];t.update(f,n,1)}}}function D0(r){let e={frame:0,calls:0,triangles:0,points:0,lines:0};return{memory:{geometries:0,textures:0},render:e,programs:null,autoReset:!0,reset:function(){e.calls=0,e.triangles=0,e.points=0,e.lines=0},update:function(t,n,i){switch(e.calls++,n){case r.TRIANGLES:e.triangles+=i*(t/3);break;case r.LINES:e.lines+=i*(t/2);break;case r.LINE_STRIP:e.lines+=i*(t-1);break;case r.LINE_LOOP:e.lines+=i*t;break;case r.POINTS:e.points+=i*t;break;default:ot("WebGLInfo: Unknown draw mode:",n)}}}}function U0(r,e,t){let n=new WeakMap,i=new Ft;return{update:function(s,a,o){let c=s.morphTargetInfluences,l=a.morphAttributes.position||a.morphAttributes.normal||a.morphAttributes.color,d=l!==void 0?l.length:0,p=n.get(a);if(p===void 0||p.count!==d){let Y=function(){I.dispose(),n.delete(a),a.removeEventListener("dispose",Y)};p!==void 0&&p.texture.dispose();let f=a.morphAttributes.position!==void 0,m=a.morphAttributes.normal!==void 0,v=a.morphAttributes.color!==void 0,g=a.morphAttributes.position||[],u=a.morphAttributes.normal||[],y=a.morphAttributes.color||[],x=0;f===!0&&(x=1),m===!0&&(x=2),v===!0&&(x=3);let T=a.attributes.position.count*x,w=1;T>e.maxTextureSize&&(w=Math.ceil(T/e.maxTextureSize),T=e.maxTextureSize);let P=new Float32Array(T*w*4*d),I=new Ga(P,T,w,d);I.type=ui,I.needsUpdate=!0;let W=4*x;for(let z=0;z<d;z++){let se=g[z],ae=u[z],ee=y[z],re=T*w*4*z;for(let ie=0;ie<se.count;ie++){let oe=ie*W;f===!0&&(i.fromBufferAttribute(se,ie),P[re+oe+0]=i.x,P[re+oe+1]=i.y,P[re+oe+2]=i.z,P[re+oe+3]=0),m===!0&&(i.fromBufferAttribute(ae,ie),P[re+oe+4]=i.x,P[re+oe+5]=i.y,P[re+oe+6]=i.z,P[re+oe+7]=0),v===!0&&(i.fromBufferAttribute(ee,ie),P[re+oe+8]=i.x,P[re+oe+9]=i.y,P[re+oe+10]=i.z,P[re+oe+11]=ee.itemSize===4?i.w:1)}}p={count:d,texture:I,size:new Re(T,w)},n.set(a,p),a.addEventListener("dispose",Y)}if(s.isInstancedMesh===!0&&s.morphTexture!==null)o.getUniforms().setValue(r,"morphTexture",s.morphTexture,t);else{let f=0;for(let v=0;v<c.length;v++)f+=c[v];let m=a.morphTargetsRelative?1:1-f;o.getUniforms().setValue(r,"morphTargetBaseInfluence",m),o.getUniforms().setValue(r,"morphTargetInfluences",c)}o.getUniforms().setValue(r,"morphTargetsTexture",p.texture,t),o.getUniforms().setValue(r,"morphTargetsTextureSize",p.size)}}}function N0(r,e,t,n,i){let s=new WeakMap;function a(o){let c=o.target;c.removeEventListener("dispose",a),n.releaseStatesOfObject(c),t.remove(c.instanceMatrix),c.instanceColor!==null&&t.remove(c.instanceColor)}return{update:function(o){let c=i.render.frame,l=o.geometry,d=e.get(o,l);if(s.get(d)!==c&&(e.update(d),s.set(d,c)),o.isInstancedMesh&&(o.hasEventListener("dispose",a)===!1&&o.addEventListener("dispose",a),s.get(o)!==c&&(t.update(o.instanceMatrix,r.ARRAY_BUFFER),o.instanceColor!==null&&t.update(o.instanceColor,r.ARRAY_BUFFER),s.set(o,c))),o.isSkinnedMesh){let p=o.skeleton;s.get(p)!==c&&(p.update(),s.set(p,c))}return d},dispose:function(){s=new WeakMap}}}var O0={[hu]:"LINEAR_TONE_MAPPING",[uu]:"REINHARD_TONE_MAPPING",[du]:"CINEON_TONE_MAPPING",[vo]:"ACES_FILMIC_TONE_MAPPING",[fu]:"AGX_TONE_MAPPING",[mu]:"NEUTRAL_TONE_MAPPING",[pu]:"CUSTOM_TONE_MAPPING"};function F0(r,e,t,n,i){let s=new Yn(e,t,{type:r,depthBuffer:n,stencilBuffer:i}),a=new Yn(e,t,{type:Oi,depthBuffer:!1,stencilBuffer:!1}),o=new Et;o.setAttribute("position",new et([-1,3,0,-1,-1,0,3,-1,0],3)),o.setAttribute("uv",new et([0,2,0,0,2,0],2));let c=new ic({uniforms:{tDiffuse:{value:null}},vertexShader:`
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
			}`,depthTest:!1,depthWrite:!1}),l=new wt(o,c),d=new Xs(-1,1,1,-1,0,1),p,f=null,m=null,v=!1,g=null,u=[],y=!1;this.setSize=function(x,T){s.setSize(x,T),a.setSize(x,T);for(let w=0;w<u.length;w++){let P=u[w];P.setSize&&P.setSize(x,T)}},this.setEffects=function(x){u=x,y=u.length>0&&u[0].isRenderPass===!0;let T=s.width,w=s.height;for(let P=0;P<u.length;P++){let I=u[P];I.setSize&&I.setSize(T,w)}},this.begin=function(x,T){if(v||x.toneMapping===bi&&u.length===0)return!1;if(g=T,T!==null){let w=T.width,P=T.height;s.width===w&&s.height===P||this.setSize(w,P)}return y===!1&&x.setRenderTarget(s),p=x.toneMapping,x.toneMapping=bi,!0},this.hasRenderPass=function(){return y},this.end=function(x,T){x.toneMapping=p,v=!0;let w=s,P=a;for(let I=0;I<u.length;I++){let W=u[I];if(W.enabled!==!1&&(W.render(x,P,w,T),W.needsSwap!==!1)){let Y=w;w=P,P=Y}}if(f!==x.outputColorSpace||m!==x.toneMapping){f=x.outputColorSpace,m=x.toneMapping,c.defines={},St.getTransfer(f)===Ct&&(c.defines.SRGB_TRANSFER="");let I=O0[m];I&&(c.defines[I]=""),c.needsUpdate=!0}c.uniforms.tDiffuse.value=w.texture,x.setRenderTarget(g),x.render(l,d),g=null,v=!1},this.isCompositing=function(){return v},this.dispose=function(){s.dispose(),a.dispose(),o.dispose(),c.dispose()}}var im=new bn,pd=new Sr(1,1),rm=new Ga,sm=new Pl,am=new Ka,zf=[],kf=[],Hf=new Float32Array(16),Gf=new Float32Array(9),Vf=new Float32Array(4);function ra(r,e,t){let n=r[0];if(n<=0||n>0)return r;let i=e*t,s=zf[i];if(s===void 0&&(s=new Float32Array(i),zf[i]=s),e!==0){n.toArray(s,0);for(let a=1,o=0;a!==e;++a)o+=t,r[a].toArray(s,o)}return s}function tn(r,e){if(r.length!==e.length)return!1;for(let t=0,n=r.length;t<n;t++)if(r[t]!==e[t])return!1;return!0}function nn(r,e){for(let t=0,n=e.length;t<n;t++)r[t]=e[t]}function Hc(r,e){let t=kf[e];t===void 0&&(t=new Int32Array(e),kf[e]=t);for(let n=0;n!==e;++n)t[n]=r.allocateTextureUnit();return t}function B0(r,e){let t=this.cache;t[0]!==e&&(r.uniform1f(this.addr,e),t[0]=e)}function z0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2f(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(tn(t,e))return;r.uniform2fv(this.addr,e),nn(t,e)}}function k0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3f(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else if(e.r!==void 0)t[0]===e.r&&t[1]===e.g&&t[2]===e.b||(r.uniform3f(this.addr,e.r,e.g,e.b),t[0]=e.r,t[1]=e.g,t[2]=e.b);else{if(tn(t,e))return;r.uniform3fv(this.addr,e),nn(t,e)}}function H0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4f(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(tn(t,e))return;r.uniform4fv(this.addr,e),nn(t,e)}}function G0(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(tn(t,e))return;r.uniformMatrix2fv(this.addr,!1,e),nn(t,e)}else{if(tn(t,n))return;Vf.set(n),r.uniformMatrix2fv(this.addr,!1,Vf),nn(t,n)}}function V0(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(tn(t,e))return;r.uniformMatrix3fv(this.addr,!1,e),nn(t,e)}else{if(tn(t,n))return;Gf.set(n),r.uniformMatrix3fv(this.addr,!1,Gf),nn(t,n)}}function W0(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(tn(t,e))return;r.uniformMatrix4fv(this.addr,!1,e),nn(t,e)}else{if(tn(t,n))return;Hf.set(n),r.uniformMatrix4fv(this.addr,!1,Hf),nn(t,n)}}function j0(r,e){let t=this.cache;t[0]!==e&&(r.uniform1i(this.addr,e),t[0]=e)}function X0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2i(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(tn(t,e))return;r.uniform2iv(this.addr,e),nn(t,e)}}function q0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3i(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(tn(t,e))return;r.uniform3iv(this.addr,e),nn(t,e)}}function Y0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4i(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(tn(t,e))return;r.uniform4iv(this.addr,e),nn(t,e)}}function Z0(r,e){let t=this.cache;t[0]!==e&&(r.uniform1ui(this.addr,e),t[0]=e)}function J0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2ui(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(tn(t,e))return;r.uniform2uiv(this.addr,e),nn(t,e)}}function K0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3ui(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(tn(t,e))return;r.uniform3uiv(this.addr,e),nn(t,e)}}function $0(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4ui(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(tn(t,e))return;r.uniform4uiv(this.addr,e),nn(t,e)}}function Q0(r,e,t){let n=this.cache,i=t.allocateTextureUnit(),s;n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),this.type===r.SAMPLER_2D_SHADOW?(pd.compareFunction=t.isReversedDepthBuffer()?Dc:Lc,s=pd):s=im,t.setTexture2D(e||s,i)}function eg(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture3D(e||sm,i)}function tg(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTextureCube(e||am,i)}function ng(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture2DArray(e||rm,i)}function ig(r,e){r.uniform1fv(this.addr,e)}function rg(r,e){let t=ra(e,this.size,2);r.uniform2fv(this.addr,t)}function sg(r,e){let t=ra(e,this.size,3);r.uniform3fv(this.addr,t)}function ag(r,e){let t=ra(e,this.size,4);r.uniform4fv(this.addr,t)}function og(r,e){let t=ra(e,this.size,4);r.uniformMatrix2fv(this.addr,!1,t)}function lg(r,e){let t=ra(e,this.size,9);r.uniformMatrix3fv(this.addr,!1,t)}function cg(r,e){let t=ra(e,this.size,16);r.uniformMatrix4fv(this.addr,!1,t)}function hg(r,e){r.uniform1iv(this.addr,e)}function ug(r,e){r.uniform2iv(this.addr,e)}function dg(r,e){r.uniform3iv(this.addr,e)}function pg(r,e){r.uniform4iv(this.addr,e)}function fg(r,e){r.uniform1uiv(this.addr,e)}function mg(r,e){r.uniform2uiv(this.addr,e)}function gg(r,e){r.uniform3uiv(this.addr,e)}function _g(r,e){r.uniform4uiv(this.addr,e)}function vg(r,e,t){let n=this.cache,i=e.length,s=Hc(t,i),a;tn(n,s)||(r.uniform1iv(this.addr,s),nn(n,s)),a=this.type===r.SAMPLER_2D_SHADOW?pd:im;for(let o=0;o!==i;++o)t.setTexture2D(e[o]||a,s[o])}function yg(r,e,t){let n=this.cache,i=e.length,s=Hc(t,i);tn(n,s)||(r.uniform1iv(this.addr,s),nn(n,s));for(let a=0;a!==i;++a)t.setTexture3D(e[a]||sm,s[a])}function xg(r,e,t){let n=this.cache,i=e.length,s=Hc(t,i);tn(n,s)||(r.uniform1iv(this.addr,s),nn(n,s));for(let a=0;a!==i;++a)t.setTextureCube(e[a]||am,s[a])}function Mg(r,e,t){let n=this.cache,i=e.length,s=Hc(t,i);tn(n,s)||(r.uniform1iv(this.addr,s),nn(n,s));for(let a=0;a!==i;++a)t.setTexture2DArray(e[a]||rm,s[a])}var fd=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.setValue=function(i){switch(i){case 5126:return B0;case 35664:return z0;case 35665:return k0;case 35666:return H0;case 35674:return G0;case 35675:return V0;case 35676:return W0;case 5124:case 35670:return j0;case 35667:case 35671:return X0;case 35668:case 35672:return q0;case 35669:case 35673:return Y0;case 5125:return Z0;case 36294:return J0;case 36295:return K0;case 36296:return $0;case 35678:case 36198:case 36298:case 36306:case 35682:return Q0;case 35679:case 36299:case 36307:return eg;case 35680:case 36300:case 36308:case 36293:return tg;case 36289:case 36303:case 36311:case 36292:return ng}}(t.type)}},md=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.size=t.size,this.setValue=function(i){switch(i){case 5126:return ig;case 35664:return rg;case 35665:return sg;case 35666:return ag;case 35674:return og;case 35675:return lg;case 35676:return cg;case 5124:case 35670:return hg;case 35667:case 35671:return ug;case 35668:case 35672:return dg;case 35669:case 35673:return pg;case 5125:return fg;case 36294:return mg;case 36295:return gg;case 36296:return _g;case 35678:case 36198:case 36298:case 36306:case 35682:return vg;case 35679:case 36299:case 36307:return yg;case 35680:case 36300:case 36308:case 36293:return xg;case 36289:case 36303:case 36311:case 36292:return Mg}}(t.type)}},gd=class{constructor(e){this.id=e,this.seq=[],this.map={}}setValue(e,t,n){let i=this.seq;for(let s=0,a=i.length;s!==a;++s){let o=i[s];o.setValue(e,t[o.id],n)}}},ud=/(\w+)(\])?(\[|\.)?/g;function Wf(r,e){r.seq.push(e),r.map[e.id]=e}function bg(r,e,t){let n=r.name,i=n.length;for(ud.lastIndex=0;;){let s=ud.exec(n),a=ud.lastIndex,o=s[1],c=s[2]==="]",l=s[3];if(c&&(o|=0),l===void 0||l==="["&&a+2===i){Wf(t,l===void 0?new fd(o,r,e):new md(o,r,e));break}{let d=t.map[o];d===void 0&&(d=new gd(o),Wf(t,d)),t=d}}}var ia=class{constructor(e,t){this.seq=[],this.map={};let n=e.getProgramParameter(t,e.ACTIVE_UNIFORMS);for(let a=0;a<n;++a){let o=e.getActiveUniform(t,a);bg(o,e.getUniformLocation(t,o.name),this)}let i=[],s=[];for(let a of this.seq)a.type===e.SAMPLER_2D_SHADOW||a.type===e.SAMPLER_CUBE_SHADOW||a.type===e.SAMPLER_2D_ARRAY_SHADOW?i.push(a):s.push(a);i.length>0&&(this.seq=i.concat(s))}setValue(e,t,n,i){let s=this.map[t];s!==void 0&&s.setValue(e,n,i)}setOptional(e,t,n){let i=t[n];i!==void 0&&this.setValue(e,n,i)}static upload(e,t,n,i){for(let s=0,a=t.length;s!==a;++s){let o=t[s],c=n[o.id];c.needsUpdate!==!1&&o.setValue(e,c.value,i)}}static seqWithValue(e,t){let n=[];for(let i=0,s=e.length;i!==s;++i){let a=e[i];a.id in t&&n.push(a)}return n}};function jf(r,e,t){let n=r.createShader(e);return r.shaderSource(n,t),r.compileShader(n),n}var Sg=0,Xf=new pt;function qf(r,e,t){let n=r.getShaderParameter(e,r.COMPILE_STATUS),i=(r.getShaderInfoLog(e)||"").trim();if(n&&i==="")return"";let s=/ERROR: 0:(\d+)/.exec(i);if(s){let a=parseInt(s[1]);return t.toUpperCase()+`

`+i+`

`+function(o,c){let l=o.split(`
`),d=[],p=Math.max(c-6,0),f=Math.min(c+6,l.length);for(let m=p;m<f;m++){let v=m+1;d.push(`${v===c?">":" "} ${v}: ${l[m]}`)}return d.join(`
`)}(r.getShaderSource(e),a)}return i}function Tg(r,e){let t=function(n){St._getMatrix(Xf,St.workingColorSpace,n);let i=`mat3( ${Xf.elements.map(s=>s.toFixed(4))} )`;switch(St.getTransfer(n)){case ka:return[i,"LinearTransferOETF"];case Ct:return[i,"sRGBTransferOETF"];default:return nt("WebGLProgram: Unsupported color space: ",n),[i,"LinearTransferOETF"]}}(e);return[`vec4 ${r}( vec4 value ) {`,`	return ${t[1]}( vec4( value.rgb * ${t[0]}, value.a ) );`,"}"].join(`
`)}var Eg={[hu]:"Linear",[uu]:"Reinhard",[du]:"Cineon",[vo]:"ACESFilmic",[fu]:"AgX",[mu]:"Neutral",[pu]:"Custom"};function wg(r,e){let t=Eg[e];return t===void 0?(nt("WebGLProgram: Unsupported toneMapping:",e),"vec3 "+r+"( vec3 color ) { return LinearToneMapping( color ); }"):"vec3 "+r+"( vec3 color ) { return "+t+"ToneMapping( color ); }"}var Oc=new U;function Ag(){return St.getLuminanceCoefficients(Oc),["float luminance( const in vec3 rgb ) {",`	const vec3 weights = vec3( ${Oc.x.toFixed(4)}, ${Oc.y.toFixed(4)}, ${Oc.z.toFixed(4)} );`,"	return dot( weights, rgb );","}"].join(`
`)}function So(r){return r!==""}function Yf(r,e){let t=e.numSpotLightShadows+e.numSpotLightMaps-e.numSpotLightShadowsWithMaps;return r.replace(/NUM_DIR_LIGHTS/g,e.numDirLights).replace(/NUM_SPOT_LIGHTS/g,e.numSpotLights).replace(/NUM_SPOT_LIGHT_MAPS/g,e.numSpotLightMaps).replace(/NUM_SPOT_LIGHT_COORDS/g,t).replace(/NUM_RECT_AREA_LIGHTS/g,e.numRectAreaLights).replace(/NUM_POINT_LIGHTS/g,e.numPointLights).replace(/NUM_HEMI_LIGHTS/g,e.numHemiLights).replace(/NUM_DIR_LIGHT_SHADOWS/g,e.numDirLightShadows).replace(/NUM_SPOT_LIGHT_SHADOWS_WITH_MAPS/g,e.numSpotLightShadowsWithMaps).replace(/NUM_SPOT_LIGHT_SHADOWS/g,e.numSpotLightShadows).replace(/NUM_POINT_LIGHT_SHADOWS/g,e.numPointLightShadows)}function Zf(r,e){return r.replace(/NUM_CLIPPING_PLANES/g,e.numClippingPlanes).replace(/UNION_CLIPPING_PLANES/g,e.numClippingPlanes-e.numClipIntersection)}var Cg=/^[ \t]*#include +<([\w\d./]+)>/gm;function _d(r){return r.replace(Cg,Pg)}var Rg=new Map;function Pg(r,e){let t=_t[e];if(t===void 0){let n=Rg.get(e);if(n===void 0)throw new Error("Can not resolve #include <"+e+">");t=_t[n],nt('WebGLRenderer: Shader chunk "%s" has been deprecated. Use "%s" instead.',e,n)}return _d(t)}var Ig=/#pragma unroll_loop_start\s+for\s*\(\s*int\s+i\s*=\s*(\d+)\s*;\s*i\s*<\s*(\d+)\s*;\s*i\s*\+\+\s*\)\s*{([\s\S]+?)}\s+#pragma unroll_loop_end/g;function Jf(r){return r.replace(Ig,Lg)}function Lg(r,e,t,n){let i="";for(let s=parseInt(e);s<parseInt(t);s++)i+=n.replace(/\[\s*i\s*\]/g,"[ "+s+" ]").replace(/UNROLLED_LOOP_INDEX/g,s);return i}function Kf(r){let e=`precision ${r.precision} float;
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
#define LOW_PRECISION`),e}var Dg={[qr]:"SHADOWMAP_TYPE_PCF",[Zs]:"SHADOWMAP_TYPE_VSM"},Ug={[$s]:"ENVMAP_TYPE_CUBE",[Yr]:"ENVMAP_TYPE_CUBE",[yo]:"ENVMAP_TYPE_CUBE_UV"},Ng={[Yr]:"ENVMAP_MODE_REFRACTION"},Og={[hf]:"ENVMAP_BLENDING_MULTIPLY",[uf]:"ENVMAP_BLENDING_MIX",[df]:"ENVMAP_BLENDING_ADD"};function Fg(r,e,t,n){let i=r.getContext(),s=t.defines,a=t.vertexShader,o=t.fragmentShader,c=function(ae){return Dg[ae.shadowMapType]||"SHADOWMAP_TYPE_BASIC"}(t),l=function(ae){return ae.envMap===!1?"ENVMAP_TYPE_CUBE":Ug[ae.envMapMode]||"ENVMAP_TYPE_CUBE"}(t),d=function(ae){return ae.envMap===!1?"ENVMAP_MODE_REFLECTION":Ng[ae.envMapMode]||"ENVMAP_MODE_REFLECTION"}(t),p=function(ae){return ae.envMap===!1?"ENVMAP_BLENDING_NONE":Og[ae.combine]||"ENVMAP_BLENDING_NONE"}(t),f=function(ae){let ee=ae.envMapCubeUVHeight;if(ee===null)return null;let re=Math.log2(ee)-2,ie=1/ee;return{texelWidth:1/(3*Math.max(Math.pow(2,re),112)),texelHeight:ie,maxMip:re}}(t),m=function(ae){return[ae.extensionClipCullDistance?"#extension GL_ANGLE_clip_cull_distance : require":"",ae.extensionMultiDraw?"#extension GL_ANGLE_multi_draw : require":""].filter(So).join(`
`)}(t),v=function(ae){let ee=[];for(let re in ae){let ie=ae[re];ie!==!1&&ee.push("#define "+re+" "+ie)}return ee.join(`
`)}(s),g=i.createProgram(),u,y,x=t.glslVersion?"#version "+t.glslVersion+`
`:"";t.isRawShaderMaterial?(u=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,v].filter(So).join(`
`),u.length>0&&(u+=`
`),y=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,v].filter(So).join(`
`),y.length>0&&(y+=`
`)):(u=[Kf(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,v,t.extensionClipCullDistance?"#define USE_CLIP_DISTANCE":"",t.batching?"#define USE_BATCHING":"",t.batchingColor?"#define USE_BATCHING_COLOR":"",t.instancing?"#define USE_INSTANCING":"",t.instancingColor?"#define USE_INSTANCING_COLOR":"",t.instancingMorph?"#define USE_INSTANCING_MORPH":"",t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.map?"#define USE_MAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+d:"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.displacementMap?"#define USE_DISPLACEMENTMAP":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.mapUv?"#define MAP_UV "+t.mapUv:"",t.alphaMapUv?"#define ALPHAMAP_UV "+t.alphaMapUv:"",t.lightMapUv?"#define LIGHTMAP_UV "+t.lightMapUv:"",t.aoMapUv?"#define AOMAP_UV "+t.aoMapUv:"",t.emissiveMapUv?"#define EMISSIVEMAP_UV "+t.emissiveMapUv:"",t.bumpMapUv?"#define BUMPMAP_UV "+t.bumpMapUv:"",t.normalMapUv?"#define NORMALMAP_UV "+t.normalMapUv:"",t.displacementMapUv?"#define DISPLACEMENTMAP_UV "+t.displacementMapUv:"",t.metalnessMapUv?"#define METALNESSMAP_UV "+t.metalnessMapUv:"",t.roughnessMapUv?"#define ROUGHNESSMAP_UV "+t.roughnessMapUv:"",t.anisotropyMapUv?"#define ANISOTROPYMAP_UV "+t.anisotropyMapUv:"",t.clearcoatMapUv?"#define CLEARCOATMAP_UV "+t.clearcoatMapUv:"",t.clearcoatNormalMapUv?"#define CLEARCOAT_NORMALMAP_UV "+t.clearcoatNormalMapUv:"",t.clearcoatRoughnessMapUv?"#define CLEARCOAT_ROUGHNESSMAP_UV "+t.clearcoatRoughnessMapUv:"",t.iridescenceMapUv?"#define IRIDESCENCEMAP_UV "+t.iridescenceMapUv:"",t.iridescenceThicknessMapUv?"#define IRIDESCENCE_THICKNESSMAP_UV "+t.iridescenceThicknessMapUv:"",t.sheenColorMapUv?"#define SHEEN_COLORMAP_UV "+t.sheenColorMapUv:"",t.sheenRoughnessMapUv?"#define SHEEN_ROUGHNESSMAP_UV "+t.sheenRoughnessMapUv:"",t.specularMapUv?"#define SPECULARMAP_UV "+t.specularMapUv:"",t.specularColorMapUv?"#define SPECULAR_COLORMAP_UV "+t.specularColorMapUv:"",t.specularIntensityMapUv?"#define SPECULAR_INTENSITYMAP_UV "+t.specularIntensityMapUv:"",t.transmissionMapUv?"#define TRANSMISSIONMAP_UV "+t.transmissionMapUv:"",t.thicknessMapUv?"#define THICKNESSMAP_UV "+t.thicknessMapUv:"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors?"#define USE_COLOR":"",t.vertexAlphas?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.flatShading?"#define FLAT_SHADED":"",t.skinning?"#define USE_SKINNING":"",t.morphTargets?"#define USE_MORPHTARGETS":"",t.morphNormals&&t.flatShading===!1?"#define USE_MORPHNORMALS":"",t.morphColors?"#define USE_MORPHCOLORS":"",t.morphTargetsCount>0?"#define MORPHTARGETS_TEXTURE_STRIDE "+t.morphTextureStride:"",t.morphTargetsCount>0?"#define MORPHTARGETS_COUNT "+t.morphTargetsCount:"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+c:"",t.sizeAttenuation?"#define USE_SIZEATTENUATION":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 modelMatrix;","uniform mat4 modelViewMatrix;","uniform mat4 projectionMatrix;","uniform mat4 viewMatrix;","uniform mat3 normalMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;","#ifdef USE_INSTANCING","	attribute mat4 instanceMatrix;","#endif","#ifdef USE_INSTANCING_COLOR","	attribute vec3 instanceColor;","#endif","#ifdef USE_INSTANCING_MORPH","	uniform sampler2D morphTexture;","#endif","attribute vec3 position;","attribute vec3 normal;","attribute vec2 uv;","#ifdef USE_UV1","	attribute vec2 uv1;","#endif","#ifdef USE_UV2","	attribute vec2 uv2;","#endif","#ifdef USE_UV3","	attribute vec2 uv3;","#endif","#ifdef USE_TANGENT","	attribute vec4 tangent;","#endif","#if defined( USE_COLOR_ALPHA )","	attribute vec4 color;","#elif defined( USE_COLOR )","	attribute vec3 color;","#endif","#ifdef USE_SKINNING","	attribute vec4 skinIndex;","	attribute vec4 skinWeight;","#endif",`
`].filter(So).join(`
`),y=[Kf(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,v,t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.alphaToCoverage?"#define ALPHA_TO_COVERAGE":"",t.map?"#define USE_MAP":"",t.matcap?"#define USE_MATCAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+l:"",t.envMap?"#define "+d:"",t.envMap?"#define "+p:"",f?"#define CUBEUV_TEXEL_WIDTH "+f.texelWidth:"",f?"#define CUBEUV_TEXEL_HEIGHT "+f.texelHeight:"",f?"#define CUBEUV_MAX_MIP "+f.maxMip+".0":"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoat?"#define USE_CLEARCOAT":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.dispersion?"#define USE_DISPERSION":"",t.iridescence?"#define USE_IRIDESCENCE":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaTest?"#define USE_ALPHATEST":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.sheen?"#define USE_SHEEN":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors||t.instancingColor?"#define USE_COLOR":"",t.vertexAlphas||t.batchingColor?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.gradientMap?"#define USE_GRADIENTMAP":"",t.flatShading?"#define FLAT_SHADED":"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+c:"",t.premultipliedAlpha?"#define PREMULTIPLIED_ALPHA":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.decodeVideoTexture?"#define DECODE_VIDEO_TEXTURE":"",t.decodeVideoTextureEmissive?"#define DECODE_VIDEO_TEXTURE_EMISSIVE":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 viewMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;",t.toneMapping!==bi?"#define TONE_MAPPING":"",t.toneMapping!==bi?_t.tonemapping_pars_fragment:"",t.toneMapping!==bi?wg("toneMapping",t.toneMapping):"",t.dithering?"#define DITHERING":"",t.opaque?"#define OPAQUE":"",_t.colorspace_pars_fragment,Tg("linearToOutputTexel",t.outputColorSpace),Ag(),t.useDepthPacking?"#define DEPTH_PACKING "+t.depthPacking:"",`
`].filter(So).join(`
`)),a=_d(a),a=Yf(a,t),a=Zf(a,t),o=_d(o),o=Yf(o,t),o=Zf(o,t),a=Jf(a),o=Jf(o),t.isRawShaderMaterial!==!0&&(x=`#version 300 es
`,u=[m,"#define attribute in","#define varying out","#define texture2D texture"].join(`
`)+`
`+u,y=["#define varying in",t.glslVersion===td?"":"layout(location = 0) out highp vec4 pc_fragColor;",t.glslVersion===td?"":"#define gl_FragColor pc_fragColor","#define gl_FragDepthEXT gl_FragDepth","#define texture2D texture","#define textureCube texture","#define texture2DProj textureProj","#define texture2DLodEXT textureLod","#define texture2DProjLodEXT textureProjLod","#define textureCubeLodEXT textureLod","#define texture2DGradEXT textureGrad","#define texture2DProjGradEXT textureProjGrad","#define textureCubeGradEXT textureGrad"].join(`
`)+`
`+y);let T=x+u+a,w=x+y+o,P=jf(i,i.VERTEX_SHADER,T),I=jf(i,i.FRAGMENT_SHADER,w);function W(ae){if(r.debug.checkShaderErrors){let ee=i.getProgramInfoLog(g)||"",re=i.getShaderInfoLog(P)||"",ie=i.getShaderInfoLog(I)||"",oe=ee.trim(),ue=re.trim(),K=ie.trim(),fe=!0,ve=!0;if(i.getProgramParameter(g,i.LINK_STATUS)===!1)if(fe=!1,typeof r.debug.onShaderError=="function")r.debug.onShaderError(i,g,P,I);else{let Ce=qf(i,P,"vertex"),Ue=qf(i,I,"fragment");ot("THREE.WebGLProgram: Shader Error "+i.getError()+" - VALIDATE_STATUS "+i.getProgramParameter(g,i.VALIDATE_STATUS)+`

Material Name: `+ae.name+`
Material Type: `+ae.type+`

Program Info Log: `+oe+`
`+Ce+`
`+Ue)}else oe!==""?nt("WebGLProgram: Program Info Log:",oe):ue!==""&&K!==""||(ve=!1);ve&&(ae.diagnostics={runnable:fe,programLog:oe,vertexShader:{log:ue,prefix:u},fragmentShader:{log:K,prefix:y}})}i.deleteShader(P),i.deleteShader(I),Y=new ia(i,g),z=function(ee,re){let ie={},oe=ee.getProgramParameter(re,ee.ACTIVE_ATTRIBUTES);for(let ue=0;ue<oe;ue++){let K=ee.getActiveAttrib(re,ue),fe=K.name,ve=1;K.type===ee.FLOAT_MAT2&&(ve=2),K.type===ee.FLOAT_MAT3&&(ve=3),K.type===ee.FLOAT_MAT4&&(ve=4),ie[fe]={type:K.type,location:ee.getAttribLocation(re,fe),locationSize:ve}}return ie}(i,g)}let Y,z;i.attachShader(g,P),i.attachShader(g,I),t.index0AttributeName!==void 0?i.bindAttribLocation(g,0,t.index0AttributeName):t.morphTargets===!0&&i.bindAttribLocation(g,0,"position"),i.linkProgram(g),this.getUniforms=function(){return Y===void 0&&W(this),Y},this.getAttributes=function(){return z===void 0&&W(this),z};let se=t.rendererExtensionParallelShaderCompile===!1;return this.isReady=function(){return se===!1&&(se=i.getProgramParameter(g,37297)),se},this.destroy=function(){n.releaseStatesOfProgram(this),i.deleteProgram(g),this.program=void 0},this.type=t.shaderType,this.name=t.shaderName,this.id=Sg++,this.cacheKey=e,this.usedTimes=1,this.program=g,this.vertexShader=P,this.fragmentShader=I,this}var Bg=0,vd=class{constructor(){this.shaderCache=new Map,this.materialCache=new Map}update(e){let t=e.vertexShader,n=e.fragmentShader,i=this._getShaderStage(t),s=this._getShaderStage(n),a=this._getShaderCacheForMaterial(e);return a.has(i)===!1&&(a.add(i),i.usedTimes++),a.has(s)===!1&&(a.add(s),s.usedTimes++),this}remove(e){let t=this.materialCache.get(e);for(let n of t)n.usedTimes--,n.usedTimes===0&&this.shaderCache.delete(n.code);return this.materialCache.delete(e),this}getVertexShaderID(e){return this._getShaderStage(e.vertexShader).id}getFragmentShaderID(e){return this._getShaderStage(e.fragmentShader).id}dispose(){this.shaderCache.clear(),this.materialCache.clear()}_getShaderCacheForMaterial(e){let t=this.materialCache,n=t.get(e);return n===void 0&&(n=new Set,t.set(e,n)),n}_getShaderStage(e){let t=this.shaderCache,n=t.get(e);return n===void 0&&(n=new yd(e),t.set(e,n)),n}},yd=class{constructor(e){this.id=Bg++,this.code=e,this.usedTimes=0}};function zg(r,e,t,n,i,s){let a=new Fs,o=new vd,c=new Set,l=[],d=new Map,p=n.logarithmicDepthBuffer,f=n.precision,m={MeshDepthMaterial:"depth",MeshDistanceMaterial:"distance",MeshNormalMaterial:"normal",MeshBasicMaterial:"basic",MeshLambertMaterial:"lambert",MeshPhongMaterial:"phong",MeshToonMaterial:"toon",MeshStandardMaterial:"physical",MeshPhysicalMaterial:"physical",MeshMatcapMaterial:"matcap",LineBasicMaterial:"basic",LineDashedMaterial:"dashed",PointsMaterial:"points",ShadowMaterial:"shadow",SpriteMaterial:"sprite"};function v(g){return c.add(g),g===0?"uv":`uv${g}`}return{getParameters:function(g,u,y,x,T){let w=x.fog,P=T.geometry,I=g.isMeshStandardMaterial||g.isMeshLambertMaterial||g.isMeshPhongMaterial?x.environment:null,W=g.isMeshStandardMaterial||g.isMeshLambertMaterial&&!g.envMap||g.isMeshPhongMaterial&&!g.envMap,Y=e.get(g.envMap||I,W),z=Y&&Y.mapping===yo?Y.image.height:null,se=m[g.type];g.precision!==null&&(f=n.getMaxPrecision(g.precision),f!==g.precision&&nt("WebGLProgram.getParameters:",g.precision,"not supported, using",f,"instead."));let ae=P.morphAttributes.position||P.morphAttributes.normal||P.morphAttributes.color,ee=ae!==void 0?ae.length:0,re,ie,oe,ue,K=0;if(P.morphAttributes.position!==void 0&&(K=1),P.morphAttributes.normal!==void 0&&(K=2),P.morphAttributes.color!==void 0&&(K=3),se){let rt=Bi[se];re=rt.vertexShader,ie=rt.fragmentShader}else re=g.vertexShader,ie=g.fragmentShader,o.update(g),oe=o.getVertexShaderID(g),ue=o.getFragmentShaderID(g);let fe=r.getRenderTarget(),ve=r.state.buffers.depth.getReversed(),Ce=T.isInstancedMesh===!0,Ue=T.isBatchedMesh===!0,Be=!!g.map,be=!!g.matcap,Pe=!!Y,Ne=!!g.aoMap,Xe=!!g.lightMap,Ve=!!g.bumpMap,N=!!g.normalMap,D=!!g.displacementMap,Q=!!g.emissiveMap,X=!!g.metalnessMap,C=!!g.roughnessMap,k=g.anisotropy>0,Z=g.clearcoat>0,G=g.dispersion>0,E=g.iridescence>0,H=g.sheen>0,L=g.transmission>0,R=k&&!!g.anisotropyMap,B=Z&&!!g.clearcoatMap,O=Z&&!!g.clearcoatNormalMap,j=Z&&!!g.clearcoatRoughnessMap,he=E&&!!g.iridescenceMap,we=E&&!!g.iridescenceThicknessMap,ye=H&&!!g.sheenColorMap,De=H&&!!g.sheenRoughnessMap,xe=!!g.specularMap,ce=!!g.specularColorMap,Ee=!!g.specularIntensityMap,Me=L&&!!g.transmissionMap,Le=L&&!!g.thicknessMap,$=!!g.gradientMap,Ae=!!g.alphaMap,b=g.alphaTest>0,Oe=!!g.alphaHash,Qe=!!g.extensions,Ke=bi;g.toneMapped&&(fe!==null&&fe.isXRRenderTarget!==!0||(Ke=r.toneMapping));let ze={shaderID:se,shaderType:g.type,shaderName:g.name,vertexShader:re,fragmentShader:ie,defines:g.defines,customVertexShaderID:oe,customFragmentShaderID:ue,isRawShaderMaterial:g.isRawShaderMaterial===!0,glslVersion:g.glslVersion,precision:f,batching:Ue,batchingColor:Ue&&T._colorsTexture!==null,instancing:Ce,instancingColor:Ce&&T.instanceColor!==null,instancingMorph:Ce&&T.morphTexture!==null,outputColorSpace:fe===null?r.outputColorSpace:fe.isXRRenderTarget===!0?fe.texture.colorSpace:Hr,alphaToCoverage:!!g.alphaToCoverage,map:Be,matcap:be,envMap:Pe,envMapMode:Pe&&Y.mapping,envMapCubeUVHeight:z,aoMap:Ne,lightMap:Xe,bumpMap:Ve,normalMap:N,displacementMap:D,emissiveMap:Q,normalMapObjectSpace:N&&g.normalMapType===_f,normalMapTangentSpace:N&&g.normalMapType===gf,metalnessMap:X,roughnessMap:C,anisotropy:k,anisotropyMap:R,clearcoat:Z,clearcoatMap:B,clearcoatNormalMap:O,clearcoatRoughnessMap:j,dispersion:G,iridescence:E,iridescenceMap:he,iridescenceThicknessMap:we,sheen:H,sheenColorMap:ye,sheenRoughnessMap:De,specularMap:xe,specularColorMap:ce,specularIntensityMap:Ee,transmission:L,transmissionMap:Me,thicknessMap:Le,gradientMap:$,opaque:g.transparent===!1&&g.blending===go&&g.alphaToCoverage===!1,alphaMap:Ae,alphaTest:b,alphaHash:Oe,combine:g.combine,mapUv:Be&&v(g.map.channel),aoMapUv:Ne&&v(g.aoMap.channel),lightMapUv:Xe&&v(g.lightMap.channel),bumpMapUv:Ve&&v(g.bumpMap.channel),normalMapUv:N&&v(g.normalMap.channel),displacementMapUv:D&&v(g.displacementMap.channel),emissiveMapUv:Q&&v(g.emissiveMap.channel),metalnessMapUv:X&&v(g.metalnessMap.channel),roughnessMapUv:C&&v(g.roughnessMap.channel),anisotropyMapUv:R&&v(g.anisotropyMap.channel),clearcoatMapUv:B&&v(g.clearcoatMap.channel),clearcoatNormalMapUv:O&&v(g.clearcoatNormalMap.channel),clearcoatRoughnessMapUv:j&&v(g.clearcoatRoughnessMap.channel),iridescenceMapUv:he&&v(g.iridescenceMap.channel),iridescenceThicknessMapUv:we&&v(g.iridescenceThicknessMap.channel),sheenColorMapUv:ye&&v(g.sheenColorMap.channel),sheenRoughnessMapUv:De&&v(g.sheenRoughnessMap.channel),specularMapUv:xe&&v(g.specularMap.channel),specularColorMapUv:ce&&v(g.specularColorMap.channel),specularIntensityMapUv:Ee&&v(g.specularIntensityMap.channel),transmissionMapUv:Me&&v(g.transmissionMap.channel),thicknessMapUv:Le&&v(g.thicknessMap.channel),alphaMapUv:Ae&&v(g.alphaMap.channel),vertexTangents:!!P.attributes.tangent&&(N||k),vertexColors:g.vertexColors,vertexAlphas:g.vertexColors===!0&&!!P.attributes.color&&P.attributes.color.itemSize===4,pointsUvs:T.isPoints===!0&&!!P.attributes.uv&&(Be||Ae),fog:!!w,useFog:g.fog===!0,fogExp2:!!w&&w.isFogExp2,flatShading:g.wireframe===!1&&(g.flatShading===!0||P.attributes.normal===void 0&&N===!1&&(g.isMeshLambertMaterial||g.isMeshPhongMaterial||g.isMeshStandardMaterial||g.isMeshPhysicalMaterial)),sizeAttenuation:g.sizeAttenuation===!0,logarithmicDepthBuffer:p,reversedDepthBuffer:ve,skinning:T.isSkinnedMesh===!0,morphTargets:P.morphAttributes.position!==void 0,morphNormals:P.morphAttributes.normal!==void 0,morphColors:P.morphAttributes.color!==void 0,morphTargetsCount:ee,morphTextureStride:K,numDirLights:u.directional.length,numPointLights:u.point.length,numSpotLights:u.spot.length,numSpotLightMaps:u.spotLightMap.length,numRectAreaLights:u.rectArea.length,numHemiLights:u.hemi.length,numDirLightShadows:u.directionalShadowMap.length,numPointLightShadows:u.pointShadowMap.length,numSpotLightShadows:u.spotShadowMap.length,numSpotLightShadowsWithMaps:u.numSpotLightShadowsWithMaps,numLightProbes:u.numLightProbes,numClippingPlanes:s.numPlanes,numClipIntersection:s.numIntersection,dithering:g.dithering,shadowMapEnabled:r.shadowMap.enabled&&y.length>0,shadowMapType:r.shadowMap.type,toneMapping:Ke,decodeVideoTexture:Be&&g.map.isVideoTexture===!0&&St.getTransfer(g.map.colorSpace)===Ct,decodeVideoTextureEmissive:Q&&g.emissiveMap.isVideoTexture===!0&&St.getTransfer(g.emissiveMap.colorSpace)===Ct,premultipliedAlpha:g.premultipliedAlpha,doubleSided:g.side===Ln,flipSided:g.side===Fn,useDepthPacking:g.depthPacking>=0,depthPacking:g.depthPacking||0,index0AttributeName:g.index0AttributeName,extensionClipCullDistance:Qe&&g.extensions.clipCullDistance===!0&&t.has("WEBGL_clip_cull_distance"),extensionMultiDraw:(Qe&&g.extensions.multiDraw===!0||Ue)&&t.has("WEBGL_multi_draw"),rendererExtensionParallelShaderCompile:t.has("KHR_parallel_shader_compile"),customProgramCacheKey:g.customProgramCacheKey()};return ze.vertexUv1s=c.has(1),ze.vertexUv2s=c.has(2),ze.vertexUv3s=c.has(3),c.clear(),ze},getProgramCacheKey:function(g){let u=[];if(g.shaderID?u.push(g.shaderID):(u.push(g.customVertexShaderID),u.push(g.customFragmentShaderID)),g.defines!==void 0)for(let y in g.defines)u.push(y),u.push(g.defines[y]);return g.isRawShaderMaterial===!1&&(function(y,x){y.push(x.precision),y.push(x.outputColorSpace),y.push(x.envMapMode),y.push(x.envMapCubeUVHeight),y.push(x.mapUv),y.push(x.alphaMapUv),y.push(x.lightMapUv),y.push(x.aoMapUv),y.push(x.bumpMapUv),y.push(x.normalMapUv),y.push(x.displacementMapUv),y.push(x.emissiveMapUv),y.push(x.metalnessMapUv),y.push(x.roughnessMapUv),y.push(x.anisotropyMapUv),y.push(x.clearcoatMapUv),y.push(x.clearcoatNormalMapUv),y.push(x.clearcoatRoughnessMapUv),y.push(x.iridescenceMapUv),y.push(x.iridescenceThicknessMapUv),y.push(x.sheenColorMapUv),y.push(x.sheenRoughnessMapUv),y.push(x.specularMapUv),y.push(x.specularColorMapUv),y.push(x.specularIntensityMapUv),y.push(x.transmissionMapUv),y.push(x.thicknessMapUv),y.push(x.combine),y.push(x.fogExp2),y.push(x.sizeAttenuation),y.push(x.morphTargetsCount),y.push(x.morphAttributeCount),y.push(x.numDirLights),y.push(x.numPointLights),y.push(x.numSpotLights),y.push(x.numSpotLightMaps),y.push(x.numHemiLights),y.push(x.numRectAreaLights),y.push(x.numDirLightShadows),y.push(x.numPointLightShadows),y.push(x.numSpotLightShadows),y.push(x.numSpotLightShadowsWithMaps),y.push(x.numLightProbes),y.push(x.shadowMapType),y.push(x.toneMapping),y.push(x.numClippingPlanes),y.push(x.numClipIntersection),y.push(x.depthPacking)}(u,g),function(y,x){a.disableAll(),x.instancing&&a.enable(0),x.instancingColor&&a.enable(1),x.instancingMorph&&a.enable(2),x.matcap&&a.enable(3),x.envMap&&a.enable(4),x.normalMapObjectSpace&&a.enable(5),x.normalMapTangentSpace&&a.enable(6),x.clearcoat&&a.enable(7),x.iridescence&&a.enable(8),x.alphaTest&&a.enable(9),x.vertexColors&&a.enable(10),x.vertexAlphas&&a.enable(11),x.vertexUv1s&&a.enable(12),x.vertexUv2s&&a.enable(13),x.vertexUv3s&&a.enable(14),x.vertexTangents&&a.enable(15),x.anisotropy&&a.enable(16),x.alphaHash&&a.enable(17),x.batching&&a.enable(18),x.dispersion&&a.enable(19),x.batchingColor&&a.enable(20),x.gradientMap&&a.enable(21),y.push(a.mask),a.disableAll(),x.fog&&a.enable(0),x.useFog&&a.enable(1),x.flatShading&&a.enable(2),x.logarithmicDepthBuffer&&a.enable(3),x.reversedDepthBuffer&&a.enable(4),x.skinning&&a.enable(5),x.morphTargets&&a.enable(6),x.morphNormals&&a.enable(7),x.morphColors&&a.enable(8),x.premultipliedAlpha&&a.enable(9),x.shadowMapEnabled&&a.enable(10),x.doubleSided&&a.enable(11),x.flipSided&&a.enable(12),x.useDepthPacking&&a.enable(13),x.dithering&&a.enable(14),x.transmission&&a.enable(15),x.sheen&&a.enable(16),x.opaque&&a.enable(17),x.pointsUvs&&a.enable(18),x.decodeVideoTexture&&a.enable(19),x.decodeVideoTextureEmissive&&a.enable(20),x.alphaToCoverage&&a.enable(21),y.push(a.mask)}(u,g),u.push(r.outputColorSpace)),u.push(g.customProgramCacheKey),u.join()},getUniforms:function(g){let u=m[g.type],y;if(u){let x=Bi[u];y=Lf.clone(x.uniforms)}else y=g.uniforms;return y},acquireProgram:function(g,u){let y=d.get(u);return y!==void 0?++y.usedTimes:(y=new Fg(r,u,g,i),l.push(y),d.set(u,y)),y},releaseProgram:function(g){if(--g.usedTimes===0){let u=l.indexOf(g);l[u]=l[l.length-1],l.pop(),d.delete(g.cacheKey),g.destroy()}},releaseShaderCache:function(g){o.remove(g)},programs:l,dispose:function(){o.dispose()}}}function kg(){let r=new WeakMap;return{has:function(e){return r.has(e)},get:function(e){let t=r.get(e);return t===void 0&&(t={},r.set(e,t)),t},remove:function(e){r.delete(e)},update:function(e,t,n){r.get(e)[t]=n},dispose:function(){r=new WeakMap}}}function Hg(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.material.id!==e.material.id?r.material.id-e.material.id:r.materialVariant!==e.materialVariant?r.materialVariant-e.materialVariant:r.z!==e.z?r.z-e.z:r.id-e.id}function $f(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.z!==e.z?e.z-r.z:r.id-e.id}function Qf(){let r=[],e=0,t=[],n=[],i=[];function s(o){let c=0;return o.isInstancedMesh&&(c+=2),o.isSkinnedMesh&&(c+=1),c}function a(o,c,l,d,p,f){let m=r[e];return m===void 0?(m={id:o.id,object:o,geometry:c,material:l,materialVariant:s(o),groupOrder:d,renderOrder:o.renderOrder,z:p,group:f},r[e]=m):(m.id=o.id,m.object=o,m.geometry=c,m.material=l,m.materialVariant=s(o),m.groupOrder=d,m.renderOrder=o.renderOrder,m.z=p,m.group=f),e++,m}return{opaque:t,transmissive:n,transparent:i,init:function(){e=0,t.length=0,n.length=0,i.length=0},push:function(o,c,l,d,p,f){let m=a(o,c,l,d,p,f);l.transmission>0?n.push(m):l.transparent===!0?i.push(m):t.push(m)},unshift:function(o,c,l,d,p,f){let m=a(o,c,l,d,p,f);l.transmission>0?n.unshift(m):l.transparent===!0?i.unshift(m):t.unshift(m)},finish:function(){for(let o=e,c=r.length;o<c;o++){let l=r[o];if(l.id===null)break;l.id=null,l.object=null,l.geometry=null,l.material=null,l.group=null}},sort:function(o,c){t.length>1&&t.sort(o||Hg),n.length>1&&n.sort(c||$f),i.length>1&&i.sort(c||$f)}}}function Gg(){let r=new WeakMap;return{get:function(e,t){let n=r.get(e),i;return n===void 0?(i=new Qf,r.set(e,[i])):t>=n.length?(i=new Qf,n.push(i)):i=n[t],i},dispose:function(){r=new WeakMap}}}function Vg(){let r={};return{get:function(e){if(r[e.id]!==void 0)return r[e.id];let t;switch(e.type){case"DirectionalLight":t={direction:new U,color:new ke};break;case"SpotLight":t={position:new U,direction:new U,color:new ke,distance:0,coneCos:0,penumbraCos:0,decay:0};break;case"PointLight":t={position:new U,color:new ke,distance:0,decay:0};break;case"HemisphereLight":t={direction:new U,skyColor:new ke,groundColor:new ke};break;case"RectAreaLight":t={color:new ke,position:new U,halfWidth:new U,halfHeight:new U}}return r[e.id]=t,t}}}var Wg=0;function jg(r,e){return(e.castShadow?2:0)-(r.castShadow?2:0)+(e.map?1:0)-(r.map?1:0)}function Xg(r){let e=new Vg,t=function(){let o={};return{get:function(c){if(o[c.id]!==void 0)return o[c.id];let l;switch(c.type){case"DirectionalLight":case"SpotLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Re};break;case"PointLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Re,shadowCameraNear:1,shadowCameraFar:1e3}}return o[c.id]=l,l}}}(),n={version:0,hash:{directionalLength:-1,pointLength:-1,spotLength:-1,rectAreaLength:-1,hemiLength:-1,numDirectionalShadows:-1,numPointShadows:-1,numSpotShadows:-1,numSpotMaps:-1,numLightProbes:-1},ambient:[0,0,0],probe:[],directional:[],directionalShadow:[],directionalShadowMap:[],directionalShadowMatrix:[],spot:[],spotLightMap:[],spotShadow:[],spotShadowMap:[],spotLightMatrix:[],rectArea:[],rectAreaLTC1:null,rectAreaLTC2:null,point:[],pointShadow:[],pointShadowMap:[],pointShadowMatrix:[],hemi:[],numSpotLightShadowsWithMaps:0,numLightProbes:0};for(let o=0;o<9;o++)n.probe.push(new U);let i=new U,s=new lt,a=new lt;return{setup:function(o){let c=0,l=0,d=0;for(let W=0;W<9;W++)n.probe[W].set(0,0,0);let p=0,f=0,m=0,v=0,g=0,u=0,y=0,x=0,T=0,w=0,P=0;o.sort(jg);for(let W=0,Y=o.length;W<Y;W++){let z=o[W],se=z.color,ae=z.intensity,ee=z.distance,re=null;if(z.shadow&&z.shadow.map&&(re=z.shadow.map.texture.format===ta?z.shadow.map.texture:z.shadow.map.depthTexture||z.shadow.map.texture),z.isAmbientLight)c+=se.r*ae,l+=se.g*ae,d+=se.b*ae;else if(z.isLightProbe){for(let ie=0;ie<9;ie++)n.probe[ie].addScaledVector(z.sh.coefficients[ie],ae);P++}else if(z.isDirectionalLight){let ie=e.get(z);if(ie.color.copy(z.color).multiplyScalar(z.intensity),z.castShadow){let oe=z.shadow,ue=t.get(z);ue.shadowIntensity=oe.intensity,ue.shadowBias=oe.bias,ue.shadowNormalBias=oe.normalBias,ue.shadowRadius=oe.radius,ue.shadowMapSize=oe.mapSize,n.directionalShadow[p]=ue,n.directionalShadowMap[p]=re,n.directionalShadowMatrix[p]=z.shadow.matrix,u++}n.directional[p]=ie,p++}else if(z.isSpotLight){let ie=e.get(z);ie.position.setFromMatrixPosition(z.matrixWorld),ie.color.copy(se).multiplyScalar(ae),ie.distance=ee,ie.coneCos=Math.cos(z.angle),ie.penumbraCos=Math.cos(z.angle*(1-z.penumbra)),ie.decay=z.decay,n.spot[m]=ie;let oe=z.shadow;if(z.map&&(n.spotLightMap[T]=z.map,T++,oe.updateMatrices(z),z.castShadow&&w++),n.spotLightMatrix[m]=oe.matrix,z.castShadow){let ue=t.get(z);ue.shadowIntensity=oe.intensity,ue.shadowBias=oe.bias,ue.shadowNormalBias=oe.normalBias,ue.shadowRadius=oe.radius,ue.shadowMapSize=oe.mapSize,n.spotShadow[m]=ue,n.spotShadowMap[m]=re,x++}m++}else if(z.isRectAreaLight){let ie=e.get(z);ie.color.copy(se).multiplyScalar(ae),ie.halfWidth.set(.5*z.width,0,0),ie.halfHeight.set(0,.5*z.height,0),n.rectArea[v]=ie,v++}else if(z.isPointLight){let ie=e.get(z);if(ie.color.copy(z.color).multiplyScalar(z.intensity),ie.distance=z.distance,ie.decay=z.decay,z.castShadow){let oe=z.shadow,ue=t.get(z);ue.shadowIntensity=oe.intensity,ue.shadowBias=oe.bias,ue.shadowNormalBias=oe.normalBias,ue.shadowRadius=oe.radius,ue.shadowMapSize=oe.mapSize,ue.shadowCameraNear=oe.camera.near,ue.shadowCameraFar=oe.camera.far,n.pointShadow[f]=ue,n.pointShadowMap[f]=re,n.pointShadowMatrix[f]=z.shadow.matrix,y++}n.point[f]=ie,f++}else if(z.isHemisphereLight){let ie=e.get(z);ie.skyColor.copy(z.color).multiplyScalar(ae),ie.groundColor.copy(z.groundColor).multiplyScalar(ae),n.hemi[g]=ie,g++}}v>0&&(r.has("OES_texture_float_linear")===!0?(n.rectAreaLTC1=Ge.LTC_FLOAT_1,n.rectAreaLTC2=Ge.LTC_FLOAT_2):(n.rectAreaLTC1=Ge.LTC_HALF_1,n.rectAreaLTC2=Ge.LTC_HALF_2)),n.ambient[0]=c,n.ambient[1]=l,n.ambient[2]=d;let I=n.hash;I.directionalLength===p&&I.pointLength===f&&I.spotLength===m&&I.rectAreaLength===v&&I.hemiLength===g&&I.numDirectionalShadows===u&&I.numPointShadows===y&&I.numSpotShadows===x&&I.numSpotMaps===T&&I.numLightProbes===P||(n.directional.length=p,n.spot.length=m,n.rectArea.length=v,n.point.length=f,n.hemi.length=g,n.directionalShadow.length=u,n.directionalShadowMap.length=u,n.pointShadow.length=y,n.pointShadowMap.length=y,n.spotShadow.length=x,n.spotShadowMap.length=x,n.directionalShadowMatrix.length=u,n.pointShadowMatrix.length=y,n.spotLightMatrix.length=x+T-w,n.spotLightMap.length=T,n.numSpotLightShadowsWithMaps=w,n.numLightProbes=P,I.directionalLength=p,I.pointLength=f,I.spotLength=m,I.rectAreaLength=v,I.hemiLength=g,I.numDirectionalShadows=u,I.numPointShadows=y,I.numSpotShadows=x,I.numSpotMaps=T,I.numLightProbes=P,n.version=Wg++)},setupView:function(o,c){let l=0,d=0,p=0,f=0,m=0,v=c.matrixWorldInverse;for(let g=0,u=o.length;g<u;g++){let y=o[g];if(y.isDirectionalLight){let x=n.directional[l];x.direction.setFromMatrixPosition(y.matrixWorld),i.setFromMatrixPosition(y.target.matrixWorld),x.direction.sub(i),x.direction.transformDirection(v),l++}else if(y.isSpotLight){let x=n.spot[p];x.position.setFromMatrixPosition(y.matrixWorld),x.position.applyMatrix4(v),x.direction.setFromMatrixPosition(y.matrixWorld),i.setFromMatrixPosition(y.target.matrixWorld),x.direction.sub(i),x.direction.transformDirection(v),p++}else if(y.isRectAreaLight){let x=n.rectArea[f];x.position.setFromMatrixPosition(y.matrixWorld),x.position.applyMatrix4(v),a.identity(),s.copy(y.matrixWorld),s.premultiply(v),a.extractRotation(s),x.halfWidth.set(.5*y.width,0,0),x.halfHeight.set(0,.5*y.height,0),x.halfWidth.applyMatrix4(a),x.halfHeight.applyMatrix4(a),f++}else if(y.isPointLight){let x=n.point[d];x.position.setFromMatrixPosition(y.matrixWorld),x.position.applyMatrix4(v),d++}else if(y.isHemisphereLight){let x=n.hemi[m];x.direction.setFromMatrixPosition(y.matrixWorld),x.direction.transformDirection(v),m++}}},state:n}}function em(r){let e=new Xg(r),t=[],n=[],i={lightsArray:t,shadowsArray:n,camera:null,lights:e,transmissionRenderTarget:{}};return{init:function(s){i.camera=s,t.length=0,n.length=0},state:i,setupLights:function(){e.setup(t)},setupLightsView:function(s){e.setupView(t,s)},pushLight:function(s){t.push(s)},pushShadow:function(s){n.push(s)}}}function qg(r){let e=new WeakMap;return{get:function(t,n=0){let i=e.get(t),s;return i===void 0?(s=new em(r),e.set(t,[s])):n>=i.length?(s=new em(r),i.push(s)):s=i[n],s},dispose:function(){e=new WeakMap}}}var Yg=[new U(1,0,0),new U(-1,0,0),new U(0,1,0),new U(0,-1,0),new U(0,0,1),new U(0,0,-1)],Zg=[new U(0,-1,0),new U(0,-1,0),new U(0,0,1),new U(0,0,-1),new U(0,-1,0),new U(0,-1,0)],tm=new lt,To=new U,dd=new U;function Jg(r,e,t){let n=new br,i=new Re,s=new Re,a=new Ft,o=new rc,c=new sc,l={},d=t.maxTextureSize,p={[Js]:Fn,[Fn]:Js,[Ln]:Ln},f=new Kn({defines:{VSM_SAMPLES:8},uniforms:{shadow_pass:{value:null},resolution:{value:new Re},radius:{value:4}},vertexShader:`void main() {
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
}`}),m=f.clone();m.defines.HORIZONTAL_PASS=1;let v=new Et;v.setAttribute("position",new hn(new Float32Array([-1,-1,.5,3,-1,.5,-1,3,.5]),3));let g=new wt(v,f),u=this;this.enabled=!1,this.autoUpdate=!0,this.needsUpdate=!1,this.type=qr;let y=this.type;function x(I,W){let Y=e.update(g);f.defines.VSM_SAMPLES!==I.blurSamples&&(f.defines.VSM_SAMPLES=I.blurSamples,m.defines.VSM_SAMPLES=I.blurSamples,f.needsUpdate=!0,m.needsUpdate=!0),I.mapPass===null&&(I.mapPass=new Yn(i.x,i.y,{format:ta,type:Oi})),f.uniforms.shadow_pass.value=I.map.depthTexture,f.uniforms.resolution.value=I.mapSize,f.uniforms.radius.value=I.radius,r.setRenderTarget(I.mapPass),r.clear(),r.renderBufferDirect(W,null,Y,f,g,null),m.uniforms.shadow_pass.value=I.mapPass.texture,m.uniforms.resolution.value=I.mapSize,m.uniforms.radius.value=I.radius,r.setRenderTarget(I.map),r.clear(),r.renderBufferDirect(W,null,Y,m,g,null)}function T(I,W,Y,z){let se=null,ae=Y.isPointLight===!0?I.customDistanceMaterial:I.customDepthMaterial;if(ae!==void 0)se=ae;else if(se=Y.isPointLight===!0?c:o,r.localClippingEnabled&&W.clipShadows===!0&&Array.isArray(W.clippingPlanes)&&W.clippingPlanes.length!==0||W.displacementMap&&W.displacementScale!==0||W.alphaMap&&W.alphaTest>0||W.map&&W.alphaTest>0||W.alphaToCoverage===!0){let ee=se.uuid,re=W.uuid,ie=l[ee];ie===void 0&&(ie={},l[ee]=ie);let oe=ie[re];oe===void 0&&(oe=se.clone(),ie[re]=oe,W.addEventListener("dispose",P)),se=oe}return se.visible=W.visible,se.wireframe=W.wireframe,se.side=z===Zs?W.shadowSide!==null?W.shadowSide:W.side:W.shadowSide!==null?W.shadowSide:p[W.side],se.alphaMap=W.alphaMap,se.alphaTest=W.alphaToCoverage===!0?.5:W.alphaTest,se.map=W.map,se.clipShadows=W.clipShadows,se.clippingPlanes=W.clippingPlanes,se.clipIntersection=W.clipIntersection,se.displacementMap=W.displacementMap,se.displacementScale=W.displacementScale,se.displacementBias=W.displacementBias,se.wireframeLinewidth=W.wireframeLinewidth,se.linewidth=W.linewidth,Y.isPointLight===!0&&se.isMeshDistanceMaterial===!0&&(r.properties.get(se).light=Y),se}function w(I,W,Y,z,se){if(I.visible===!1)return;if(I.layers.test(W.layers)&&(I.isMesh||I.isLine||I.isPoints)&&(I.castShadow||I.receiveShadow&&se===Zs)&&(!I.frustumCulled||n.intersectsObject(I))){I.modelViewMatrix.multiplyMatrices(Y.matrixWorldInverse,I.matrixWorld);let ee=e.update(I),re=I.material;if(Array.isArray(re)){let ie=ee.groups;for(let oe=0,ue=ie.length;oe<ue;oe++){let K=ie[oe],fe=re[K.materialIndex];if(fe&&fe.visible){let ve=T(I,fe,z,se);I.onBeforeShadow(r,I,W,Y,ee,ve,K),r.renderBufferDirect(Y,null,ee,ve,I,K),I.onAfterShadow(r,I,W,Y,ee,ve,K)}}}else if(re.visible){let ie=T(I,re,z,se);I.onBeforeShadow(r,I,W,Y,ee,ie,null),r.renderBufferDirect(Y,null,ee,ie,I,null),I.onAfterShadow(r,I,W,Y,ee,ie,null)}}let ae=I.children;for(let ee=0,re=ae.length;ee<re;ee++)w(ae[ee],W,Y,z,se)}function P(I){I.target.removeEventListener("dispose",P);for(let W in l){let Y=l[W],z=I.target.uuid;z in Y&&(Y[z].dispose(),delete Y[z])}}this.render=function(I,W,Y){if(u.enabled===!1||u.autoUpdate===!1&&u.needsUpdate===!1||I.length===0)return;this.type===Gp&&(nt("WebGLShadowMap: PCFSoftShadowMap has been deprecated. Using PCFShadowMap instead."),this.type=qr);let z=r.getRenderTarget(),se=r.getActiveCubeFace(),ae=r.getActiveMipmapLevel(),ee=r.state;ee.setBlending(Ni),ee.buffers.depth.getReversed()===!0?ee.buffers.color.setClear(0,0,0,0):ee.buffers.color.setClear(1,1,1,1),ee.buffers.depth.setTest(!0),ee.setScissorTest(!1);let re=y!==this.type;re&&W.traverse(function(ie){ie.material&&(Array.isArray(ie.material)?ie.material.forEach(oe=>oe.needsUpdate=!0):ie.material.needsUpdate=!0)});for(let ie=0,oe=I.length;ie<oe;ie++){let ue=I[ie],K=ue.shadow;if(K===void 0){nt("WebGLShadowMap:",ue,"has no shadow.");continue}if(K.autoUpdate===!1&&K.needsUpdate===!1)continue;i.copy(K.mapSize);let fe=K.getFrameExtents();i.multiply(fe),s.copy(K.mapSize),(i.x>d||i.y>d)&&(i.x>d&&(s.x=Math.floor(d/fe.x),i.x=s.x*fe.x,K.mapSize.x=s.x),i.y>d&&(s.y=Math.floor(d/fe.y),i.y=s.y*fe.y,K.mapSize.y=s.y));let ve=r.state.buffers.depth.getReversed();if(K.camera._reversedDepth=ve,K.map===null||re===!0){if(K.map!==null&&(K.map.depthTexture!==null&&(K.map.depthTexture.dispose(),K.map.depthTexture=null),K.map.dispose()),this.type===Zs){if(ue.isPointLight){nt("WebGLShadowMap: VSM shadow maps are not supported for PointLights. Use PCF or BasicShadowMap instead.");continue}K.map=new Yn(i.x,i.y,{format:ta,type:Oi,minFilter:on,magFilter:on,generateMipmaps:!1}),K.map.texture.name=ue.name+".shadowMap",K.map.depthTexture=new Sr(i.x,i.y,ui),K.map.depthTexture.name=ue.name+".shadowMapDepth",K.map.depthTexture.format=Cr,K.map.depthTexture.compareFunction=null,K.map.depthTexture.minFilter=li,K.map.depthTexture.magFilter=li}else ue.isPointLight?(K.map=new zc(i.x),K.map.depthTexture=new Ul(i.x,tr)):(K.map=new Yn(i.x,i.y),K.map.depthTexture=new Sr(i.x,i.y,tr)),K.map.depthTexture.name=ue.name+".shadowMap",K.map.depthTexture.format=Cr,this.type===qr?(K.map.depthTexture.compareFunction=ve?Dc:Lc,K.map.depthTexture.minFilter=on,K.map.depthTexture.magFilter=on):(K.map.depthTexture.compareFunction=null,K.map.depthTexture.minFilter=li,K.map.depthTexture.magFilter=li);K.camera.updateProjectionMatrix()}let Ce=K.map.isWebGLCubeRenderTarget?6:1;for(let Ue=0;Ue<Ce;Ue++){if(K.map.isWebGLCubeRenderTarget)r.setRenderTarget(K.map,Ue),r.clear();else{Ue===0&&(r.setRenderTarget(K.map),r.clear());let Be=K.getViewport(Ue);a.set(s.x*Be.x,s.y*Be.y,s.x*Be.z,s.y*Be.w),ee.viewport(a)}if(ue.isPointLight){let Be=K.camera,be=K.matrix,Pe=ue.distance||Be.far;Pe!==Be.far&&(Be.far=Pe,Be.updateProjectionMatrix()),To.setFromMatrixPosition(ue.matrixWorld),Be.position.copy(To),dd.copy(Be.position),dd.add(Yg[Ue]),Be.up.copy(Zg[Ue]),Be.lookAt(dd),Be.updateMatrixWorld(),be.makeTranslation(-To.x,-To.y,-To.z),tm.multiplyMatrices(Be.projectionMatrix,Be.matrixWorldInverse),K._frustum.setFromProjectionMatrix(tm,Be.coordinateSystem,Be.reversedDepth)}else K.updateMatrices(ue);n=K.getFrustum(),w(W,Y,K.camera,ue,this.type)}K.isPointLightShadow!==!0&&this.type===Zs&&x(K,Y),K.needsUpdate=!1}y=this.type,u.needsUpdate=!1,r.setRenderTarget(z,se,ae)}}function Kg(r,e){let t=new function(){let C=!1,k=new Ft,Z=null,G=new Ft(0,0,0,0);return{setMask:function(E){Z===E||C||(r.colorMask(E,E,E,E),Z=E)},setLocked:function(E){C=E},setClear:function(E,H,L,R,B){B===!0&&(E*=R,H*=R,L*=R),k.set(E,H,L,R),G.equals(k)===!1&&(r.clearColor(E,H,L,R),G.copy(k))},reset:function(){C=!1,Z=null,G.set(-1,0,0,0)}}},n=new function(){let C=!1,k=!1,Z=null,G=null,E=null;return{setReversed:function(H){if(k!==H){let L=e.get("EXT_clip_control");H?L.clipControlEXT(L.LOWER_LEFT_EXT,L.ZERO_TO_ONE_EXT):L.clipControlEXT(L.LOWER_LEFT_EXT,L.NEGATIVE_ONE_TO_ONE_EXT),k=H;let R=E;E=null,this.setClear(R)}},getReversed:function(){return k},setTest:function(H){H?Pe(r.DEPTH_TEST):Ne(r.DEPTH_TEST)},setMask:function(H){Z===H||C||(r.depthMask(H),Z=H)},setFunc:function(H){if(k&&(H=Af[H]),G!==H){switch(H){case iu:r.depthFunc(r.NEVER);break;case ru:r.depthFunc(r.ALWAYS);break;case su:r.depthFunc(r.LESS);break;case yc:r.depthFunc(r.LEQUAL);break;case au:r.depthFunc(r.EQUAL);break;case ou:r.depthFunc(r.GEQUAL);break;case lu:r.depthFunc(r.GREATER);break;case cu:r.depthFunc(r.NOTEQUAL);break;default:r.depthFunc(r.LEQUAL)}G=H}},setLocked:function(H){C=H},setClear:function(H){E!==H&&(E=H,k&&(H=1-H),r.clearDepth(H))},reset:function(){C=!1,Z=null,G=null,E=null,k=!1}}},i=new function(){let C=!1,k=null,Z=null,G=null,E=null,H=null,L=null,R=null,B=null;return{setTest:function(O){C||(O?Pe(r.STENCIL_TEST):Ne(r.STENCIL_TEST))},setMask:function(O){k===O||C||(r.stencilMask(O),k=O)},setFunc:function(O,j,he){Z===O&&G===j&&E===he||(r.stencilFunc(O,j,he),Z=O,G=j,E=he)},setOp:function(O,j,he){H===O&&L===j&&R===he||(r.stencilOp(O,j,he),H=O,L=j,R=he)},setLocked:function(O){C=O},setClear:function(O){B!==O&&(r.clearStencil(O),B=O)},reset:function(){C=!1,k=null,Z=null,G=null,E=null,H=null,L=null,R=null,B=null}}},s=new WeakMap,a=new WeakMap,o={},c={},l=new WeakMap,d=[],p=null,f=!1,m=null,v=null,g=null,u=null,y=null,x=null,T=null,w=new ke(0,0,0),P=0,I=!1,W=null,Y=null,z=null,se=null,ae=null,ee=r.getParameter(r.MAX_COMBINED_TEXTURE_IMAGE_UNITS),re=!1,ie=0,oe=r.getParameter(r.VERSION);oe.indexOf("WebGL")!==-1?(ie=parseFloat(/^WebGL (\d)/.exec(oe)[1]),re=ie>=1):oe.indexOf("OpenGL ES")!==-1&&(ie=parseFloat(/^OpenGL ES (\d)/.exec(oe)[1]),re=ie>=2);let ue=null,K={},fe=r.getParameter(r.SCISSOR_BOX),ve=r.getParameter(r.VIEWPORT),Ce=new Ft().fromArray(fe),Ue=new Ft().fromArray(ve);function Be(C,k,Z,G){let E=new Uint8Array(4),H=r.createTexture();r.bindTexture(C,H),r.texParameteri(C,r.TEXTURE_MIN_FILTER,r.NEAREST),r.texParameteri(C,r.TEXTURE_MAG_FILTER,r.NEAREST);for(let L=0;L<Z;L++)C===r.TEXTURE_3D||C===r.TEXTURE_2D_ARRAY?r.texImage3D(k,0,r.RGBA,1,1,G,0,r.RGBA,r.UNSIGNED_BYTE,E):r.texImage2D(k+L,0,r.RGBA,1,1,0,r.RGBA,r.UNSIGNED_BYTE,E);return H}let be={};function Pe(C){o[C]!==!0&&(r.enable(C),o[C]=!0)}function Ne(C){o[C]!==!1&&(r.disable(C),o[C]=!1)}be[r.TEXTURE_2D]=Be(r.TEXTURE_2D,r.TEXTURE_2D,1),be[r.TEXTURE_CUBE_MAP]=Be(r.TEXTURE_CUBE_MAP,r.TEXTURE_CUBE_MAP_POSITIVE_X,6),be[r.TEXTURE_2D_ARRAY]=Be(r.TEXTURE_2D_ARRAY,r.TEXTURE_2D_ARRAY,1,1),be[r.TEXTURE_3D]=Be(r.TEXTURE_3D,r.TEXTURE_3D,1,1),t.setClear(0,0,0,1),n.setClear(1),i.setClear(0),Pe(r.DEPTH_TEST),n.setFunc(yc),D(!1),Q(eu),Pe(r.CULL_FACE),N(Ni);let Xe={[Ks]:r.FUNC_ADD,[Wp]:r.FUNC_SUBTRACT,[jp]:r.FUNC_REVERSE_SUBTRACT};Xe[Xp]=r.MIN,Xe[qp]=r.MAX;let Ve={[Yp]:r.ZERO,[Zp]:r.ONE,[Jp]:r.SRC_COLOR,[$p]:r.SRC_ALPHA,[sf]:r.SRC_ALPHA_SATURATE,[nf]:r.DST_COLOR,[ef]:r.DST_ALPHA,[Kp]:r.ONE_MINUS_SRC_COLOR,[Qp]:r.ONE_MINUS_SRC_ALPHA,[rf]:r.ONE_MINUS_DST_COLOR,[tf]:r.ONE_MINUS_DST_ALPHA,[af]:r.CONSTANT_COLOR,[of]:r.ONE_MINUS_CONSTANT_COLOR,[lf]:r.CONSTANT_ALPHA,[cf]:r.ONE_MINUS_CONSTANT_ALPHA};function N(C,k,Z,G,E,H,L,R,B,O){if(C!==Ni){if(f===!1&&(Pe(r.BLEND),f=!0),C===Vp)E=E||k,H=H||Z,L=L||G,k===v&&E===y||(r.blendEquationSeparate(Xe[k],Xe[E]),v=k,y=E),Z===g&&G===u&&H===x&&L===T||(r.blendFuncSeparate(Ve[Z],Ve[G],Ve[H],Ve[L]),g=Z,u=G,x=H,T=L),R.equals(w)!==!1&&B===P||(r.blendColor(R.r,R.g,R.b,B),w.copy(R),P=B),m=C,I=!1;else if(C!==m||O!==I){if(v===Ks&&y===Ks||(r.blendEquation(r.FUNC_ADD),v=Ks,y=Ks),O)switch(C){case go:r.blendFuncSeparate(r.ONE,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case _o:r.blendFunc(r.ONE,r.ONE);break;case tu:r.blendFuncSeparate(r.ZERO,r.ONE_MINUS_SRC_COLOR,r.ZERO,r.ONE);break;case nu:r.blendFuncSeparate(r.DST_COLOR,r.ONE_MINUS_SRC_ALPHA,r.ZERO,r.ONE);break;default:ot("WebGLState: Invalid blending: ",C)}else switch(C){case go:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case _o:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE,r.ONE,r.ONE);break;case tu:ot("WebGLState: SubtractiveBlending requires material.premultipliedAlpha = true");break;case nu:ot("WebGLState: MultiplyBlending requires material.premultipliedAlpha = true");break;default:ot("WebGLState: Invalid blending: ",C)}g=null,u=null,x=null,T=null,w.set(0,0,0),P=0,m=C,I=O}}else f===!0&&(Ne(r.BLEND),f=!1)}function D(C){W!==C&&(C?r.frontFace(r.CW):r.frontFace(r.CCW),W=C)}function Q(C){C!==kp?(Pe(r.CULL_FACE),C!==Y&&(C===eu?r.cullFace(r.BACK):C===Hp?r.cullFace(r.FRONT):r.cullFace(r.FRONT_AND_BACK))):Ne(r.CULL_FACE),Y=C}function X(C,k,Z){C?(Pe(r.POLYGON_OFFSET_FILL),se===k&&ae===Z||(se=k,ae=Z,n.getReversed()&&(k=-k),r.polygonOffset(k,Z))):Ne(r.POLYGON_OFFSET_FILL)}return{buffers:{color:t,depth:n,stencil:i},enable:Pe,disable:Ne,bindFramebuffer:function(C,k){return c[C]!==k&&(r.bindFramebuffer(C,k),c[C]=k,C===r.DRAW_FRAMEBUFFER&&(c[r.FRAMEBUFFER]=k),C===r.FRAMEBUFFER&&(c[r.DRAW_FRAMEBUFFER]=k),!0)},drawBuffers:function(C,k){let Z=d,G=!1;if(C){Z=l.get(k),Z===void 0&&(Z=[],l.set(k,Z));let E=C.textures;if(Z.length!==E.length||Z[0]!==r.COLOR_ATTACHMENT0){for(let H=0,L=E.length;H<L;H++)Z[H]=r.COLOR_ATTACHMENT0+H;Z.length=E.length,G=!0}}else Z[0]!==r.BACK&&(Z[0]=r.BACK,G=!0);G&&r.drawBuffers(Z)},useProgram:function(C){return p!==C&&(r.useProgram(C),p=C,!0)},setBlending:N,setMaterial:function(C,k){C.side===Ln?Ne(r.CULL_FACE):Pe(r.CULL_FACE);let Z=C.side===Fn;k&&(Z=!Z),D(Z),C.blending===go&&C.transparent===!1?N(Ni):N(C.blending,C.blendEquation,C.blendSrc,C.blendDst,C.blendEquationAlpha,C.blendSrcAlpha,C.blendDstAlpha,C.blendColor,C.blendAlpha,C.premultipliedAlpha),n.setFunc(C.depthFunc),n.setTest(C.depthTest),n.setMask(C.depthWrite),t.setMask(C.colorWrite);let G=C.stencilWrite;i.setTest(G),G&&(i.setMask(C.stencilWriteMask),i.setFunc(C.stencilFunc,C.stencilRef,C.stencilFuncMask),i.setOp(C.stencilFail,C.stencilZFail,C.stencilZPass)),X(C.polygonOffset,C.polygonOffsetFactor,C.polygonOffsetUnits),C.alphaToCoverage===!0?Pe(r.SAMPLE_ALPHA_TO_COVERAGE):Ne(r.SAMPLE_ALPHA_TO_COVERAGE)},setFlipSided:D,setCullFace:Q,setLineWidth:function(C){C!==z&&(re&&r.lineWidth(C),z=C)},setPolygonOffset:X,setScissorTest:function(C){C?Pe(r.SCISSOR_TEST):Ne(r.SCISSOR_TEST)},activeTexture:function(C){C===void 0&&(C=r.TEXTURE0+ee-1),ue!==C&&(r.activeTexture(C),ue=C)},bindTexture:function(C,k,Z){Z===void 0&&(Z=ue===null?r.TEXTURE0+ee-1:ue);let G=K[Z];G===void 0&&(G={type:void 0,texture:void 0},K[Z]=G),G.type===C&&G.texture===k||(ue!==Z&&(r.activeTexture(Z),ue=Z),r.bindTexture(C,k||be[C]),G.type=C,G.texture=k)},unbindTexture:function(){let C=K[ue];C!==void 0&&C.type!==void 0&&(r.bindTexture(C.type,null),C.type=void 0,C.texture=void 0)},compressedTexImage2D:function(){try{r.compressedTexImage2D(...arguments)}catch(C){ot("WebGLState:",C)}},compressedTexImage3D:function(){try{r.compressedTexImage3D(...arguments)}catch(C){ot("WebGLState:",C)}},texImage2D:function(){try{r.texImage2D(...arguments)}catch(C){ot("WebGLState:",C)}},texImage3D:function(){try{r.texImage3D(...arguments)}catch(C){ot("WebGLState:",C)}},updateUBOMapping:function(C,k){let Z=a.get(k);Z===void 0&&(Z=new WeakMap,a.set(k,Z));let G=Z.get(C);G===void 0&&(G=r.getUniformBlockIndex(k,C.name),Z.set(C,G))},uniformBlockBinding:function(C,k){let Z=a.get(k).get(C);s.get(k)!==Z&&(r.uniformBlockBinding(k,Z,C.__bindingPointIndex),s.set(k,Z))},texStorage2D:function(){try{r.texStorage2D(...arguments)}catch(C){ot("WebGLState:",C)}},texStorage3D:function(){try{r.texStorage3D(...arguments)}catch(C){ot("WebGLState:",C)}},texSubImage2D:function(){try{r.texSubImage2D(...arguments)}catch(C){ot("WebGLState:",C)}},texSubImage3D:function(){try{r.texSubImage3D(...arguments)}catch(C){ot("WebGLState:",C)}},compressedTexSubImage2D:function(){try{r.compressedTexSubImage2D(...arguments)}catch(C){ot("WebGLState:",C)}},compressedTexSubImage3D:function(){try{r.compressedTexSubImage3D(...arguments)}catch(C){ot("WebGLState:",C)}},scissor:function(C){Ce.equals(C)===!1&&(r.scissor(C.x,C.y,C.z,C.w),Ce.copy(C))},viewport:function(C){Ue.equals(C)===!1&&(r.viewport(C.x,C.y,C.z,C.w),Ue.copy(C))},reset:function(){r.disable(r.BLEND),r.disable(r.CULL_FACE),r.disable(r.DEPTH_TEST),r.disable(r.POLYGON_OFFSET_FILL),r.disable(r.SCISSOR_TEST),r.disable(r.STENCIL_TEST),r.disable(r.SAMPLE_ALPHA_TO_COVERAGE),r.blendEquation(r.FUNC_ADD),r.blendFunc(r.ONE,r.ZERO),r.blendFuncSeparate(r.ONE,r.ZERO,r.ONE,r.ZERO),r.blendColor(0,0,0,0),r.colorMask(!0,!0,!0,!0),r.clearColor(0,0,0,0),r.depthMask(!0),r.depthFunc(r.LESS),n.setReversed(!1),r.clearDepth(1),r.stencilMask(4294967295),r.stencilFunc(r.ALWAYS,0,4294967295),r.stencilOp(r.KEEP,r.KEEP,r.KEEP),r.clearStencil(0),r.cullFace(r.BACK),r.frontFace(r.CCW),r.polygonOffset(0,0),r.activeTexture(r.TEXTURE0),r.bindFramebuffer(r.FRAMEBUFFER,null),r.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),r.bindFramebuffer(r.READ_FRAMEBUFFER,null),r.useProgram(null),r.lineWidth(1),r.scissor(0,0,r.canvas.width,r.canvas.height),r.viewport(0,0,r.canvas.width,r.canvas.height),o={},ue=null,K={},c={},l=new WeakMap,d=[],p=null,f=!1,m=null,v=null,g=null,u=null,y=null,x=null,T=null,w=new ke(0,0,0),P=0,I=!1,W=null,Y=null,z=null,se=null,ae=null,Ce.set(0,0,r.canvas.width,r.canvas.height),Ue.set(0,0,r.canvas.width,r.canvas.height),t.reset(),n.reset(),i.reset()}}}function $g(r,e,t,n,i,s,a){let o=e.has("WEBGL_multisampled_render_to_texture")?e.get("WEBGL_multisampled_render_to_texture"):null,c=typeof navigator<"u"&&/OculusBrowser/g.test(navigator.userAgent),l=new Re,d=new WeakMap,p,f=new WeakMap,m=!1;try{m=typeof OffscreenCanvas<"u"&&new OffscreenCanvas(1,1).getContext("2d")!==null}catch{}function v(N,D){return m?new OffscreenCanvas(N,D):Ds("canvas")}function g(N,D,Q){let X=1,C=Ve(N);if((C.width>Q||C.height>Q)&&(X=Q/Math.max(C.width,C.height)),X<1){if(typeof HTMLImageElement<"u"&&N instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&N instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&N instanceof ImageBitmap||typeof VideoFrame<"u"&&N instanceof VideoFrame){let k=Math.floor(X*C.width),Z=Math.floor(X*C.height);p===void 0&&(p=v(k,Z));let G=D?v(k,Z):p;return G.width=k,G.height=Z,G.getContext("2d").drawImage(N,0,0,k,Z),nt("WebGLRenderer: Texture has been resized from ("+C.width+"x"+C.height+") to ("+k+"x"+Z+")."),G}return"data"in N&&nt("WebGLRenderer: Image in DataTexture is too big ("+C.width+"x"+C.height+")."),N}return N}function u(N){return N.generateMipmaps}function y(N){r.generateMipmap(N)}function x(N){return N.isWebGLCubeRenderTarget?r.TEXTURE_CUBE_MAP:N.isWebGL3DRenderTarget?r.TEXTURE_3D:N.isWebGLArrayRenderTarget||N.isCompressedArrayTexture?r.TEXTURE_2D_ARRAY:r.TEXTURE_2D}function T(N,D,Q,X,C=!1){if(N!==null){if(r[N]!==void 0)return r[N];nt("WebGLRenderer: Attempt to use non-existing WebGL internal format '"+N+"'")}let k=D;if(D===r.RED&&(Q===r.FLOAT&&(k=r.R32F),Q===r.HALF_FLOAT&&(k=r.R16F),Q===r.UNSIGNED_BYTE&&(k=r.R8)),D===r.RED_INTEGER&&(Q===r.UNSIGNED_BYTE&&(k=r.R8UI),Q===r.UNSIGNED_SHORT&&(k=r.R16UI),Q===r.UNSIGNED_INT&&(k=r.R32UI),Q===r.BYTE&&(k=r.R8I),Q===r.SHORT&&(k=r.R16I),Q===r.INT&&(k=r.R32I)),D===r.RG&&(Q===r.FLOAT&&(k=r.RG32F),Q===r.HALF_FLOAT&&(k=r.RG16F),Q===r.UNSIGNED_BYTE&&(k=r.RG8)),D===r.RG_INTEGER&&(Q===r.UNSIGNED_BYTE&&(k=r.RG8UI),Q===r.UNSIGNED_SHORT&&(k=r.RG16UI),Q===r.UNSIGNED_INT&&(k=r.RG32UI),Q===r.BYTE&&(k=r.RG8I),Q===r.SHORT&&(k=r.RG16I),Q===r.INT&&(k=r.RG32I)),D===r.RGB_INTEGER&&(Q===r.UNSIGNED_BYTE&&(k=r.RGB8UI),Q===r.UNSIGNED_SHORT&&(k=r.RGB16UI),Q===r.UNSIGNED_INT&&(k=r.RGB32UI),Q===r.BYTE&&(k=r.RGB8I),Q===r.SHORT&&(k=r.RGB16I),Q===r.INT&&(k=r.RGB32I)),D===r.RGBA_INTEGER&&(Q===r.UNSIGNED_BYTE&&(k=r.RGBA8UI),Q===r.UNSIGNED_SHORT&&(k=r.RGBA16UI),Q===r.UNSIGNED_INT&&(k=r.RGBA32UI),Q===r.BYTE&&(k=r.RGBA8I),Q===r.SHORT&&(k=r.RGBA16I),Q===r.INT&&(k=r.RGBA32I)),D===r.RGB&&(Q===r.UNSIGNED_INT_5_9_9_9_REV&&(k=r.RGB9_E5),Q===r.UNSIGNED_INT_10F_11F_11F_REV&&(k=r.R11F_G11F_B10F)),D===r.RGBA){let Z=C?ka:St.getTransfer(X);Q===r.FLOAT&&(k=r.RGBA32F),Q===r.HALF_FLOAT&&(k=r.RGBA16F),Q===r.UNSIGNED_BYTE&&(k=Z===Ct?r.SRGB8_ALPHA8:r.RGBA8),Q===r.UNSIGNED_SHORT_4_4_4_4&&(k=r.RGBA4),Q===r.UNSIGNED_SHORT_5_5_5_1&&(k=r.RGB5_A1)}return k!==r.R16F&&k!==r.R32F&&k!==r.RG16F&&k!==r.RG32F&&k!==r.RGBA16F&&k!==r.RGBA32F||e.get("EXT_color_buffer_float"),k}function w(N,D){let Q;return N?D===null||D===tr||D===ea?Q=r.DEPTH24_STENCIL8:D===ui?Q=r.DEPTH32F_STENCIL8:D===Qs&&(Q=r.DEPTH24_STENCIL8,nt("DepthTexture: 16 bit depth attachment is not supported with stencil. Using 24-bit attachment.")):D===null||D===tr||D===ea?Q=r.DEPTH_COMPONENT24:D===ui?Q=r.DEPTH_COMPONENT32F:D===Qs&&(Q=r.DEPTH_COMPONENT16),Q}function P(N,D){return u(N)===!0||N.isFramebufferTexture&&N.minFilter!==li&&N.minFilter!==on?Math.log2(Math.max(D.width,D.height))+1:N.mipmaps!==void 0&&N.mipmaps.length>0?N.mipmaps.length:N.isCompressedTexture&&Array.isArray(N.image)?D.mipmaps.length:1}function I(N){let D=N.target;D.removeEventListener("dispose",I),function(Q){let X=n.get(Q);if(X.__webglInit===void 0)return;let C=Q.source,k=f.get(C);if(k){let Z=k[X.__cacheKey];Z.usedTimes--,Z.usedTimes===0&&Y(Q),Object.keys(k).length===0&&f.delete(C)}n.remove(Q)}(D),D.isVideoTexture&&d.delete(D)}function W(N){let D=N.target;D.removeEventListener("dispose",W),function(Q){let X=n.get(Q);if(Q.depthTexture&&(Q.depthTexture.dispose(),n.remove(Q.depthTexture)),Q.isWebGLCubeRenderTarget)for(let k=0;k<6;k++){if(Array.isArray(X.__webglFramebuffer[k]))for(let Z=0;Z<X.__webglFramebuffer[k].length;Z++)r.deleteFramebuffer(X.__webglFramebuffer[k][Z]);else r.deleteFramebuffer(X.__webglFramebuffer[k]);X.__webglDepthbuffer&&r.deleteRenderbuffer(X.__webglDepthbuffer[k])}else{if(Array.isArray(X.__webglFramebuffer))for(let k=0;k<X.__webglFramebuffer.length;k++)r.deleteFramebuffer(X.__webglFramebuffer[k]);else r.deleteFramebuffer(X.__webglFramebuffer);if(X.__webglDepthbuffer&&r.deleteRenderbuffer(X.__webglDepthbuffer),X.__webglMultisampledFramebuffer&&r.deleteFramebuffer(X.__webglMultisampledFramebuffer),X.__webglColorRenderbuffer)for(let k=0;k<X.__webglColorRenderbuffer.length;k++)X.__webglColorRenderbuffer[k]&&r.deleteRenderbuffer(X.__webglColorRenderbuffer[k]);X.__webglDepthRenderbuffer&&r.deleteRenderbuffer(X.__webglDepthRenderbuffer)}let C=Q.textures;for(let k=0,Z=C.length;k<Z;k++){let G=n.get(C[k]);G.__webglTexture&&(r.deleteTexture(G.__webglTexture),a.memory.textures--),n.remove(C[k])}n.remove(Q)}(D)}function Y(N){let D=n.get(N);r.deleteTexture(D.__webglTexture);let Q=N.source;delete f.get(Q)[D.__cacheKey],a.memory.textures--}let z=0;function se(N,D){let Q=n.get(N);if(N.isVideoTexture&&function(X){let C=a.render.frame;d.get(X)!==C&&(d.set(X,C),X.update())}(N),N.isRenderTargetTexture===!1&&N.isExternalTexture!==!0&&N.version>0&&Q.__version!==N.version){let X=N.image;if(X===null)nt("WebGLRenderer: Texture marked for update but no image data found.");else{if(X.complete!==!1)return void K(Q,N,D);nt("WebGLRenderer: Texture marked for update but image is incomplete")}}else N.isExternalTexture&&(Q.__webglTexture=N.sourceTexture?N.sourceTexture:null);t.bindTexture(r.TEXTURE_2D,Q.__webglTexture,r.TEXTURE0+D)}let ae={[Is]:r.REPEAT,[Mr]:r.CLAMP_TO_EDGE,[wl]:r.MIRRORED_REPEAT},ee={[li]:r.NEAREST,[pf]:r.NEAREST_MIPMAP_NEAREST,[xo]:r.NEAREST_MIPMAP_LINEAR,[on]:r.LINEAR,[bc]:r.LINEAR_MIPMAP_NEAREST,[Zr]:r.LINEAR_MIPMAP_LINEAR},re={[vf]:r.NEVER,[Sf]:r.ALWAYS,[yf]:r.LESS,[Lc]:r.LEQUAL,[xf]:r.EQUAL,[Dc]:r.GEQUAL,[Mf]:r.GREATER,[bf]:r.NOTEQUAL};function ie(N,D){if(D.type!==ui||e.has("OES_texture_float_linear")!==!1||D.magFilter!==on&&D.magFilter!==bc&&D.magFilter!==xo&&D.magFilter!==Zr&&D.minFilter!==on&&D.minFilter!==bc&&D.minFilter!==xo&&D.minFilter!==Zr||nt("WebGLRenderer: Unable to use linear filtering with floating point textures. OES_texture_float_linear not supported on this device."),r.texParameteri(N,r.TEXTURE_WRAP_S,ae[D.wrapS]),r.texParameteri(N,r.TEXTURE_WRAP_T,ae[D.wrapT]),N!==r.TEXTURE_3D&&N!==r.TEXTURE_2D_ARRAY||r.texParameteri(N,r.TEXTURE_WRAP_R,ae[D.wrapR]),r.texParameteri(N,r.TEXTURE_MAG_FILTER,ee[D.magFilter]),r.texParameteri(N,r.TEXTURE_MIN_FILTER,ee[D.minFilter]),D.compareFunction&&(r.texParameteri(N,r.TEXTURE_COMPARE_MODE,r.COMPARE_REF_TO_TEXTURE),r.texParameteri(N,r.TEXTURE_COMPARE_FUNC,re[D.compareFunction])),e.has("EXT_texture_filter_anisotropic")===!0){if(D.magFilter===li||D.minFilter!==xo&&D.minFilter!==Zr||D.type===ui&&e.has("OES_texture_float_linear")===!1)return;if(D.anisotropy>1||n.get(D).__currentAnisotropy){let Q=e.get("EXT_texture_filter_anisotropic");r.texParameterf(N,Q.TEXTURE_MAX_ANISOTROPY_EXT,Math.min(D.anisotropy,i.getMaxAnisotropy())),n.get(D).__currentAnisotropy=D.anisotropy}}}function oe(N,D){let Q=!1;N.__webglInit===void 0&&(N.__webglInit=!0,D.addEventListener("dispose",I));let X=D.source,C=f.get(X);C===void 0&&(C={},f.set(X,C));let k=function(Z){let G=[];return G.push(Z.wrapS),G.push(Z.wrapT),G.push(Z.wrapR||0),G.push(Z.magFilter),G.push(Z.minFilter),G.push(Z.anisotropy),G.push(Z.internalFormat),G.push(Z.format),G.push(Z.type),G.push(Z.generateMipmaps),G.push(Z.premultiplyAlpha),G.push(Z.flipY),G.push(Z.unpackAlignment),G.push(Z.colorSpace),G.join()}(D);if(k!==N.__cacheKey){C[k]===void 0&&(C[k]={texture:r.createTexture(),usedTimes:0},a.memory.textures++,Q=!0),C[k].usedTimes++;let Z=C[N.__cacheKey];Z!==void 0&&(C[N.__cacheKey].usedTimes--,Z.usedTimes===0&&Y(D)),N.__cacheKey=k,N.__webglTexture=C[k].texture}return Q}function ue(N,D,Q){return Math.floor(Math.floor(N/Q)/D)}function K(N,D,Q){let X=r.TEXTURE_2D;(D.isDataArrayTexture||D.isCompressedArrayTexture)&&(X=r.TEXTURE_2D_ARRAY),D.isData3DTexture&&(X=r.TEXTURE_3D);let C=oe(N,D),k=D.source;t.bindTexture(X,N.__webglTexture,r.TEXTURE0+Q);let Z=n.get(k);if(k.version!==Z.__version||C===!0){t.activeTexture(r.TEXTURE0+Q);let G=St.getPrimaries(St.workingColorSpace),E=D.colorSpace===Kr?null:St.getPrimaries(D.colorSpace),H=D.colorSpace===Kr||G===E?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,D.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,D.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,D.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,H);let L=g(D.image,!1,i.maxTextureSize);L=Xe(D,L);let R=s.convert(D.format,D.colorSpace),B=s.convert(D.type),O,j=T(D.internalFormat,R,B,D.colorSpace,D.isVideoTexture);ie(X,D);let he=D.mipmaps,we=D.isVideoTexture!==!0,ye=Z.__version===void 0||C===!0,De=k.dataReady,xe=P(D,L);if(D.isDepthTexture)j=w(D.format===Jr,D.type),ye&&(we?t.texStorage2D(r.TEXTURE_2D,1,j,L.width,L.height):t.texImage2D(r.TEXTURE_2D,0,j,L.width,L.height,0,R,B,null));else if(D.isDataTexture)if(he.length>0){we&&ye&&t.texStorage2D(r.TEXTURE_2D,xe,j,he[0].width,he[0].height);for(let ce=0,Ee=he.length;ce<Ee;ce++)O=he[ce],we?De&&t.texSubImage2D(r.TEXTURE_2D,ce,0,0,O.width,O.height,R,B,O.data):t.texImage2D(r.TEXTURE_2D,ce,j,O.width,O.height,0,R,B,O.data);D.generateMipmaps=!1}else we?(ye&&t.texStorage2D(r.TEXTURE_2D,xe,j,L.width,L.height),De&&function(ce,Ee,Me,Le){let $=ce.updateRanges;if($.length===0)t.texSubImage2D(r.TEXTURE_2D,0,0,0,Ee.width,Ee.height,Me,Le,Ee.data);else{$.sort((Ke,ze)=>Ke.start-ze.start);let Ae=0;for(let Ke=1;Ke<$.length;Ke++){let ze=$[Ae],rt=$[Ke],yt=ze.start+ze.count,q=ue(rt.start,Ee.width,4),it=ue(ze.start,Ee.width,4);rt.start<=yt+1&&q===it&&ue(rt.start+rt.count-1,Ee.width,4)===q?ze.count=Math.max(ze.count,rt.start+rt.count-ze.start):(++Ae,$[Ae]=rt)}$.length=Ae+1;let b=r.getParameter(r.UNPACK_ROW_LENGTH),Oe=r.getParameter(r.UNPACK_SKIP_PIXELS),Qe=r.getParameter(r.UNPACK_SKIP_ROWS);r.pixelStorei(r.UNPACK_ROW_LENGTH,Ee.width);for(let Ke=0,ze=$.length;Ke<ze;Ke++){let rt=$[Ke],yt=Math.floor(rt.start/4),q=Math.ceil(rt.count/4),it=yt%Ee.width,We=Math.floor(yt/Ee.width),tt=q;r.pixelStorei(r.UNPACK_SKIP_PIXELS,it),r.pixelStorei(r.UNPACK_SKIP_ROWS,We),t.texSubImage2D(r.TEXTURE_2D,0,it,We,tt,1,Me,Le,Ee.data)}ce.clearUpdateRanges(),r.pixelStorei(r.UNPACK_ROW_LENGTH,b),r.pixelStorei(r.UNPACK_SKIP_PIXELS,Oe),r.pixelStorei(r.UNPACK_SKIP_ROWS,Qe)}}(D,L,R,B)):t.texImage2D(r.TEXTURE_2D,0,j,L.width,L.height,0,R,B,L.data);else if(D.isCompressedTexture)if(D.isCompressedArrayTexture){we&&ye&&t.texStorage3D(r.TEXTURE_2D_ARRAY,xe,j,he[0].width,he[0].height,L.depth);for(let ce=0,Ee=he.length;ce<Ee;ce++)if(O=he[ce],D.format!==Si)if(R!==null)if(we){if(De)if(D.layerUpdates.size>0){let Me=ad(O.width,O.height,D.format,D.type);for(let Le of D.layerUpdates){let $=O.data.subarray(Le*Me/O.data.BYTES_PER_ELEMENT,(Le+1)*Me/O.data.BYTES_PER_ELEMENT);t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,ce,0,0,Le,O.width,O.height,1,R,$)}D.clearLayerUpdates()}else t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,ce,0,0,0,O.width,O.height,L.depth,R,O.data)}else t.compressedTexImage3D(r.TEXTURE_2D_ARRAY,ce,j,O.width,O.height,L.depth,0,O.data,0,0);else nt("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()");else we?De&&t.texSubImage3D(r.TEXTURE_2D_ARRAY,ce,0,0,0,O.width,O.height,L.depth,R,B,O.data):t.texImage3D(r.TEXTURE_2D_ARRAY,ce,j,O.width,O.height,L.depth,0,R,B,O.data)}else{we&&ye&&t.texStorage2D(r.TEXTURE_2D,xe,j,he[0].width,he[0].height);for(let ce=0,Ee=he.length;ce<Ee;ce++)O=he[ce],D.format!==Si?R!==null?we?De&&t.compressedTexSubImage2D(r.TEXTURE_2D,ce,0,0,O.width,O.height,R,O.data):t.compressedTexImage2D(r.TEXTURE_2D,ce,j,O.width,O.height,0,O.data):nt("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()"):we?De&&t.texSubImage2D(r.TEXTURE_2D,ce,0,0,O.width,O.height,R,B,O.data):t.texImage2D(r.TEXTURE_2D,ce,j,O.width,O.height,0,R,B,O.data)}else if(D.isDataArrayTexture)if(we){if(ye&&t.texStorage3D(r.TEXTURE_2D_ARRAY,xe,j,L.width,L.height,L.depth),De)if(D.layerUpdates.size>0){let ce=ad(L.width,L.height,D.format,D.type);for(let Ee of D.layerUpdates){let Me=L.data.subarray(Ee*ce/L.data.BYTES_PER_ELEMENT,(Ee+1)*ce/L.data.BYTES_PER_ELEMENT);t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,Ee,L.width,L.height,1,R,B,Me)}D.clearLayerUpdates()}else t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,0,L.width,L.height,L.depth,R,B,L.data)}else t.texImage3D(r.TEXTURE_2D_ARRAY,0,j,L.width,L.height,L.depth,0,R,B,L.data);else if(D.isData3DTexture)we?(ye&&t.texStorage3D(r.TEXTURE_3D,xe,j,L.width,L.height,L.depth),De&&t.texSubImage3D(r.TEXTURE_3D,0,0,0,0,L.width,L.height,L.depth,R,B,L.data)):t.texImage3D(r.TEXTURE_3D,0,j,L.width,L.height,L.depth,0,R,B,L.data);else if(D.isFramebufferTexture){if(ye)if(we)t.texStorage2D(r.TEXTURE_2D,xe,j,L.width,L.height);else{let ce=L.width,Ee=L.height;for(let Me=0;Me<xe;Me++)t.texImage2D(r.TEXTURE_2D,Me,j,ce,Ee,0,R,B,null),ce>>=1,Ee>>=1}}else if(he.length>0){if(we&&ye){let ce=Ve(he[0]);t.texStorage2D(r.TEXTURE_2D,xe,j,ce.width,ce.height)}for(let ce=0,Ee=he.length;ce<Ee;ce++)O=he[ce],we?De&&t.texSubImage2D(r.TEXTURE_2D,ce,0,0,R,B,O):t.texImage2D(r.TEXTURE_2D,ce,j,R,B,O);D.generateMipmaps=!1}else if(we){if(ye){let ce=Ve(L);t.texStorage2D(r.TEXTURE_2D,xe,j,ce.width,ce.height)}De&&t.texSubImage2D(r.TEXTURE_2D,0,0,0,R,B,L)}else t.texImage2D(r.TEXTURE_2D,0,j,R,B,L);u(D)&&y(X),Z.__version=k.version,D.onUpdate&&D.onUpdate(D)}N.__version=D.version}function fe(N,D,Q,X,C,k){let Z=s.convert(Q.format,Q.colorSpace),G=s.convert(Q.type),E=T(Q.internalFormat,Z,G,Q.colorSpace),H=n.get(D),L=n.get(Q);if(L.__renderTarget=D,!H.__hasExternalTextures){let R=Math.max(1,D.width>>k),B=Math.max(1,D.height>>k);C===r.TEXTURE_3D||C===r.TEXTURE_2D_ARRAY?t.texImage3D(C,k,E,R,B,D.depth,0,Z,G,null):t.texImage2D(C,k,E,R,B,0,Z,G,null)}t.bindFramebuffer(r.FRAMEBUFFER,N),Ne(D)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,X,C,L.__webglTexture,0,Pe(D)):(C===r.TEXTURE_2D||C>=r.TEXTURE_CUBE_MAP_POSITIVE_X&&C<=r.TEXTURE_CUBE_MAP_NEGATIVE_Z)&&r.framebufferTexture2D(r.FRAMEBUFFER,X,C,L.__webglTexture,k),t.bindFramebuffer(r.FRAMEBUFFER,null)}function ve(N,D,Q){if(r.bindRenderbuffer(r.RENDERBUFFER,N),D.depthBuffer){let X=D.depthTexture,C=X&&X.isDepthTexture?X.type:null,k=w(D.stencilBuffer,C),Z=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;Ne(D)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Pe(D),k,D.width,D.height):Q?r.renderbufferStorageMultisample(r.RENDERBUFFER,Pe(D),k,D.width,D.height):r.renderbufferStorage(r.RENDERBUFFER,k,D.width,D.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,Z,r.RENDERBUFFER,N)}else{let X=D.textures;for(let C=0;C<X.length;C++){let k=X[C],Z=s.convert(k.format,k.colorSpace),G=s.convert(k.type),E=T(k.internalFormat,Z,G,k.colorSpace);Ne(D)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Pe(D),E,D.width,D.height):Q?r.renderbufferStorageMultisample(r.RENDERBUFFER,Pe(D),E,D.width,D.height):r.renderbufferStorage(r.RENDERBUFFER,E,D.width,D.height)}}r.bindRenderbuffer(r.RENDERBUFFER,null)}function Ce(N,D,Q){let X=D.isWebGLCubeRenderTarget===!0;if(t.bindFramebuffer(r.FRAMEBUFFER,N),!D.depthTexture||!D.depthTexture.isDepthTexture)throw new Error("renderTarget.depthTexture must be an instance of THREE.DepthTexture");let C=n.get(D.depthTexture);if(C.__renderTarget=D,C.__webglTexture&&D.depthTexture.image.width===D.width&&D.depthTexture.image.height===D.height||(D.depthTexture.image.width=D.width,D.depthTexture.image.height=D.height,D.depthTexture.needsUpdate=!0),X){if(C.__webglInit===void 0&&(C.__webglInit=!0,D.depthTexture.addEventListener("dispose",I)),C.__webglTexture===void 0){C.__webglTexture=r.createTexture(),t.bindTexture(r.TEXTURE_CUBE_MAP,C.__webglTexture),ie(r.TEXTURE_CUBE_MAP,D.depthTexture);let H=s.convert(D.depthTexture.format),L=s.convert(D.depthTexture.type),R;D.depthTexture.format===Cr?R=r.DEPTH_COMPONENT24:D.depthTexture.format===Jr&&(R=r.DEPTH24_STENCIL8);for(let B=0;B<6;B++)r.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,0,R,D.width,D.height,0,H,L,null)}}else se(D.depthTexture,0);let k=C.__webglTexture,Z=Pe(D),G=X?r.TEXTURE_CUBE_MAP_POSITIVE_X+Q:r.TEXTURE_2D,E=D.depthTexture.format===Jr?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;if(D.depthTexture.format===Cr)Ne(D)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,E,G,k,0,Z):r.framebufferTexture2D(r.FRAMEBUFFER,E,G,k,0);else{if(D.depthTexture.format!==Jr)throw new Error("Unknown depthTexture format");Ne(D)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,E,G,k,0,Z):r.framebufferTexture2D(r.FRAMEBUFFER,E,G,k,0)}}function Ue(N){let D=n.get(N),Q=N.isWebGLCubeRenderTarget===!0;if(D.__boundDepthTexture!==N.depthTexture){let X=N.depthTexture;if(D.__depthDisposeCallback&&D.__depthDisposeCallback(),X){let C=()=>{delete D.__boundDepthTexture,delete D.__depthDisposeCallback,X.removeEventListener("dispose",C)};X.addEventListener("dispose",C),D.__depthDisposeCallback=C}D.__boundDepthTexture=X}if(N.depthTexture&&!D.__autoAllocateDepthBuffer)if(Q)for(let X=0;X<6;X++)Ce(D.__webglFramebuffer[X],N,X);else{let X=N.texture.mipmaps;X&&X.length>0?Ce(D.__webglFramebuffer[0],N,0):Ce(D.__webglFramebuffer,N,0)}else if(Q){D.__webglDepthbuffer=[];for(let X=0;X<6;X++)if(t.bindFramebuffer(r.FRAMEBUFFER,D.__webglFramebuffer[X]),D.__webglDepthbuffer[X]===void 0)D.__webglDepthbuffer[X]=r.createRenderbuffer(),ve(D.__webglDepthbuffer[X],N,!1);else{let C=N.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,k=D.__webglDepthbuffer[X];r.bindRenderbuffer(r.RENDERBUFFER,k),r.framebufferRenderbuffer(r.FRAMEBUFFER,C,r.RENDERBUFFER,k)}}else{let X=N.texture.mipmaps;if(X&&X.length>0?t.bindFramebuffer(r.FRAMEBUFFER,D.__webglFramebuffer[0]):t.bindFramebuffer(r.FRAMEBUFFER,D.__webglFramebuffer),D.__webglDepthbuffer===void 0)D.__webglDepthbuffer=r.createRenderbuffer(),ve(D.__webglDepthbuffer,N,!1);else{let C=N.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,k=D.__webglDepthbuffer;r.bindRenderbuffer(r.RENDERBUFFER,k),r.framebufferRenderbuffer(r.FRAMEBUFFER,C,r.RENDERBUFFER,k)}}t.bindFramebuffer(r.FRAMEBUFFER,null)}let Be=[],be=[];function Pe(N){return Math.min(i.maxSamples,N.samples)}function Ne(N){let D=n.get(N);return N.samples>0&&e.has("WEBGL_multisampled_render_to_texture")===!0&&D.__useRenderToTexture!==!1}function Xe(N,D){let Q=N.colorSpace,X=N.format,C=N.type;return N.isCompressedTexture===!0||N.isVideoTexture===!0||Q!==Hr&&Q!==Kr&&(St.getTransfer(Q)===Ct?X===Si&&C===$n||nt("WebGLTextures: sRGB encoded textures have to use RGBAFormat and UnsignedByteType."):ot("WebGLTextures: Unsupported texture color space:",Q)),D}function Ve(N){return typeof HTMLImageElement<"u"&&N instanceof HTMLImageElement?(l.width=N.naturalWidth||N.width,l.height=N.naturalHeight||N.height):typeof VideoFrame<"u"&&N instanceof VideoFrame?(l.width=N.displayWidth,l.height=N.displayHeight):(l.width=N.width,l.height=N.height),l}this.allocateTextureUnit=function(){let N=z;return N>=i.maxTextures&&nt("WebGLTextures: Trying to use "+N+" texture units while this GPU supports only "+i.maxTextures),z+=1,N},this.resetTextureUnits=function(){z=0},this.setTexture2D=se,this.setTexture2DArray=function(N,D){let Q=n.get(N);N.isRenderTargetTexture===!1&&N.version>0&&Q.__version!==N.version?K(Q,N,D):(N.isExternalTexture&&(Q.__webglTexture=N.sourceTexture?N.sourceTexture:null),t.bindTexture(r.TEXTURE_2D_ARRAY,Q.__webglTexture,r.TEXTURE0+D))},this.setTexture3D=function(N,D){let Q=n.get(N);N.isRenderTargetTexture===!1&&N.version>0&&Q.__version!==N.version?K(Q,N,D):t.bindTexture(r.TEXTURE_3D,Q.__webglTexture,r.TEXTURE0+D)},this.setTextureCube=function(N,D){let Q=n.get(N);N.isCubeDepthTexture!==!0&&N.version>0&&Q.__version!==N.version?function(X,C,k){if(C.image.length!==6)return;let Z=oe(X,C),G=C.source;t.bindTexture(r.TEXTURE_CUBE_MAP,X.__webglTexture,r.TEXTURE0+k);let E=n.get(G);if(G.version!==E.__version||Z===!0){t.activeTexture(r.TEXTURE0+k);let H=St.getPrimaries(St.workingColorSpace),L=C.colorSpace===Kr?null:St.getPrimaries(C.colorSpace),R=C.colorSpace===Kr||H===L?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,C.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,C.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,C.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,R);let B=C.isCompressedTexture||C.image[0].isCompressedTexture,O=C.image[0]&&C.image[0].isDataTexture,j=[];for(let $=0;$<6;$++)j[$]=B||O?O?C.image[$].image:C.image[$]:g(C.image[$],!0,i.maxCubemapSize),j[$]=Xe(C,j[$]);let he=j[0],we=s.convert(C.format,C.colorSpace),ye=s.convert(C.type),De=T(C.internalFormat,we,ye,C.colorSpace),xe=C.isVideoTexture!==!0,ce=E.__version===void 0||Z===!0,Ee=G.dataReady,Me,Le=P(C,he);if(ie(r.TEXTURE_CUBE_MAP,C),B){xe&&ce&&t.texStorage2D(r.TEXTURE_CUBE_MAP,Le,De,he.width,he.height);for(let $=0;$<6;$++){Me=j[$].mipmaps;for(let Ae=0;Ae<Me.length;Ae++){let b=Me[Ae];C.format!==Si?we!==null?xe?Ee&&t.compressedTexSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Ae,0,0,b.width,b.height,we,b.data):t.compressedTexImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Ae,De,b.width,b.height,0,b.data):nt("WebGLRenderer: Attempt to load unsupported compressed texture format in .setTextureCube()"):xe?Ee&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Ae,0,0,b.width,b.height,we,ye,b.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Ae,De,b.width,b.height,0,we,ye,b.data)}}}else{if(Me=C.mipmaps,xe&&ce){Me.length>0&&Le++;let $=Ve(j[0]);t.texStorage2D(r.TEXTURE_CUBE_MAP,Le,De,$.width,$.height)}for(let $=0;$<6;$++)if(O){xe?Ee&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,0,0,0,j[$].width,j[$].height,we,ye,j[$].data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,0,De,j[$].width,j[$].height,0,we,ye,j[$].data);for(let Ae=0;Ae<Me.length;Ae++){let b=Me[Ae].image[$].image;xe?Ee&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Ae+1,0,0,b.width,b.height,we,ye,b.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Ae+1,De,b.width,b.height,0,we,ye,b.data)}}else{xe?Ee&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,0,0,0,we,ye,j[$]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,0,De,we,ye,j[$]);for(let Ae=0;Ae<Me.length;Ae++){let b=Me[Ae];xe?Ee&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Ae+1,0,0,we,ye,b.image[$]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+$,Ae+1,De,we,ye,b.image[$])}}}u(C)&&y(r.TEXTURE_CUBE_MAP),E.__version=G.version,C.onUpdate&&C.onUpdate(C)}X.__version=C.version}(Q,N,D):t.bindTexture(r.TEXTURE_CUBE_MAP,Q.__webglTexture,r.TEXTURE0+D)},this.rebindTextures=function(N,D,Q){let X=n.get(N);D!==void 0&&fe(X.__webglFramebuffer,N,N.texture,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,0),Q!==void 0&&Ue(N)},this.setupRenderTarget=function(N){let D=N.texture,Q=n.get(N),X=n.get(D);N.addEventListener("dispose",W);let C=N.textures,k=N.isWebGLCubeRenderTarget===!0,Z=C.length>1;if(Z||(X.__webglTexture===void 0&&(X.__webglTexture=r.createTexture()),X.__version=D.version,a.memory.textures++),k){Q.__webglFramebuffer=[];for(let G=0;G<6;G++)if(D.mipmaps&&D.mipmaps.length>0){Q.__webglFramebuffer[G]=[];for(let E=0;E<D.mipmaps.length;E++)Q.__webglFramebuffer[G][E]=r.createFramebuffer()}else Q.__webglFramebuffer[G]=r.createFramebuffer()}else{if(D.mipmaps&&D.mipmaps.length>0){Q.__webglFramebuffer=[];for(let G=0;G<D.mipmaps.length;G++)Q.__webglFramebuffer[G]=r.createFramebuffer()}else Q.__webglFramebuffer=r.createFramebuffer();if(Z)for(let G=0,E=C.length;G<E;G++){let H=n.get(C[G]);H.__webglTexture===void 0&&(H.__webglTexture=r.createTexture(),a.memory.textures++)}if(N.samples>0&&Ne(N)===!1){Q.__webglMultisampledFramebuffer=r.createFramebuffer(),Q.__webglColorRenderbuffer=[],t.bindFramebuffer(r.FRAMEBUFFER,Q.__webglMultisampledFramebuffer);for(let G=0;G<C.length;G++){let E=C[G];Q.__webglColorRenderbuffer[G]=r.createRenderbuffer(),r.bindRenderbuffer(r.RENDERBUFFER,Q.__webglColorRenderbuffer[G]);let H=s.convert(E.format,E.colorSpace),L=s.convert(E.type),R=T(E.internalFormat,H,L,E.colorSpace,N.isXRRenderTarget===!0),B=Pe(N);r.renderbufferStorageMultisample(r.RENDERBUFFER,B,R,N.width,N.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+G,r.RENDERBUFFER,Q.__webglColorRenderbuffer[G])}r.bindRenderbuffer(r.RENDERBUFFER,null),N.depthBuffer&&(Q.__webglDepthRenderbuffer=r.createRenderbuffer(),ve(Q.__webglDepthRenderbuffer,N,!0)),t.bindFramebuffer(r.FRAMEBUFFER,null)}}if(k){t.bindTexture(r.TEXTURE_CUBE_MAP,X.__webglTexture),ie(r.TEXTURE_CUBE_MAP,D);for(let G=0;G<6;G++)if(D.mipmaps&&D.mipmaps.length>0)for(let E=0;E<D.mipmaps.length;E++)fe(Q.__webglFramebuffer[G][E],N,D,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+G,E);else fe(Q.__webglFramebuffer[G],N,D,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+G,0);u(D)&&y(r.TEXTURE_CUBE_MAP),t.unbindTexture()}else if(Z){for(let G=0,E=C.length;G<E;G++){let H=C[G],L=n.get(H),R=r.TEXTURE_2D;(N.isWebGL3DRenderTarget||N.isWebGLArrayRenderTarget)&&(R=N.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(R,L.__webglTexture),ie(R,H),fe(Q.__webglFramebuffer,N,H,r.COLOR_ATTACHMENT0+G,R,0),u(H)&&y(R)}t.unbindTexture()}else{let G=r.TEXTURE_2D;if((N.isWebGL3DRenderTarget||N.isWebGLArrayRenderTarget)&&(G=N.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(G,X.__webglTexture),ie(G,D),D.mipmaps&&D.mipmaps.length>0)for(let E=0;E<D.mipmaps.length;E++)fe(Q.__webglFramebuffer[E],N,D,r.COLOR_ATTACHMENT0,G,E);else fe(Q.__webglFramebuffer,N,D,r.COLOR_ATTACHMENT0,G,0);u(D)&&y(G),t.unbindTexture()}N.depthBuffer&&Ue(N)},this.updateRenderTargetMipmap=function(N){let D=N.textures;for(let Q=0,X=D.length;Q<X;Q++){let C=D[Q];if(u(C)){let k=x(N),Z=n.get(C).__webglTexture;t.bindTexture(k,Z),y(k),t.unbindTexture()}}},this.updateMultisampleRenderTarget=function(N){if(N.samples>0){if(Ne(N)===!1){let D=N.textures,Q=N.width,X=N.height,C=r.COLOR_BUFFER_BIT,k=N.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,Z=n.get(N),G=D.length>1;if(G)for(let H=0;H<D.length;H++)t.bindFramebuffer(r.FRAMEBUFFER,Z.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+H,r.RENDERBUFFER,null),t.bindFramebuffer(r.FRAMEBUFFER,Z.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+H,r.TEXTURE_2D,null,0);t.bindFramebuffer(r.READ_FRAMEBUFFER,Z.__webglMultisampledFramebuffer);let E=N.texture.mipmaps;E&&E.length>0?t.bindFramebuffer(r.DRAW_FRAMEBUFFER,Z.__webglFramebuffer[0]):t.bindFramebuffer(r.DRAW_FRAMEBUFFER,Z.__webglFramebuffer);for(let H=0;H<D.length;H++){if(N.resolveDepthBuffer&&(N.depthBuffer&&(C|=r.DEPTH_BUFFER_BIT),N.stencilBuffer&&N.resolveStencilBuffer&&(C|=r.STENCIL_BUFFER_BIT)),G){r.framebufferRenderbuffer(r.READ_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.RENDERBUFFER,Z.__webglColorRenderbuffer[H]);let L=n.get(D[H]).__webglTexture;r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,L,0)}r.blitFramebuffer(0,0,Q,X,0,0,Q,X,C,r.NEAREST),c===!0&&(Be.length=0,be.length=0,Be.push(r.COLOR_ATTACHMENT0+H),N.depthBuffer&&N.resolveDepthBuffer===!1&&(Be.push(k),be.push(k),r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,be)),r.invalidateFramebuffer(r.READ_FRAMEBUFFER,Be))}if(t.bindFramebuffer(r.READ_FRAMEBUFFER,null),t.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),G)for(let H=0;H<D.length;H++){t.bindFramebuffer(r.FRAMEBUFFER,Z.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+H,r.RENDERBUFFER,Z.__webglColorRenderbuffer[H]);let L=n.get(D[H]).__webglTexture;t.bindFramebuffer(r.FRAMEBUFFER,Z.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+H,r.TEXTURE_2D,L,0)}t.bindFramebuffer(r.DRAW_FRAMEBUFFER,Z.__webglMultisampledFramebuffer)}else if(N.depthBuffer&&N.resolveDepthBuffer===!1&&c){let D=N.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,[D])}}},this.setupDepthRenderbuffer=Ue,this.setupFrameBufferTexture=fe,this.useMultisampledRTT=Ne,this.isReversedDepthBuffer=function(){return t.buffers.depth.getReversed()}}function Qg(r,e){return{convert:function(t,n=Kr){let i,s=St.getTransfer(n);if(t===$n)return r.UNSIGNED_BYTE;if(t===Tc)return r.UNSIGNED_SHORT_4_4_4_4;if(t===Ec)return r.UNSIGNED_SHORT_5_5_5_1;if(t===yu)return r.UNSIGNED_INT_5_9_9_9_REV;if(t===xu)return r.UNSIGNED_INT_10F_11F_11F_REV;if(t===_u)return r.BYTE;if(t===vu)return r.SHORT;if(t===Qs)return r.UNSIGNED_SHORT;if(t===Sc)return r.INT;if(t===tr)return r.UNSIGNED_INT;if(t===ui)return r.FLOAT;if(t===Oi)return r.HALF_FLOAT;if(t===ff)return r.ALPHA;if(t===mf)return r.RGB;if(t===Si)return r.RGBA;if(t===Cr)return r.DEPTH_COMPONENT;if(t===Jr)return r.DEPTH_STENCIL;if(t===wc)return r.RED;if(t===Ac)return r.RED_INTEGER;if(t===ta)return r.RG;if(t===Mu)return r.RG_INTEGER;if(t===bu)return r.RGBA_INTEGER;if(t===Cc||t===Rc||t===Pc||t===Ic)if(s===Ct){if(i=e.get("WEBGL_compressed_texture_s3tc_srgb"),i===null)return null;if(t===Cc)return i.COMPRESSED_SRGB_S3TC_DXT1_EXT;if(t===Rc)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT;if(t===Pc)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT;if(t===Ic)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT}else{if(i=e.get("WEBGL_compressed_texture_s3tc"),i===null)return null;if(t===Cc)return i.COMPRESSED_RGB_S3TC_DXT1_EXT;if(t===Rc)return i.COMPRESSED_RGBA_S3TC_DXT1_EXT;if(t===Pc)return i.COMPRESSED_RGBA_S3TC_DXT3_EXT;if(t===Ic)return i.COMPRESSED_RGBA_S3TC_DXT5_EXT}if(t===Su||t===Tu||t===Eu||t===wu){if(i=e.get("WEBGL_compressed_texture_pvrtc"),i===null)return null;if(t===Su)return i.COMPRESSED_RGB_PVRTC_4BPPV1_IMG;if(t===Tu)return i.COMPRESSED_RGB_PVRTC_2BPPV1_IMG;if(t===Eu)return i.COMPRESSED_RGBA_PVRTC_4BPPV1_IMG;if(t===wu)return i.COMPRESSED_RGBA_PVRTC_2BPPV1_IMG}if(t===Au||t===Cu||t===Ru||t===Pu||t===Iu||t===Lu||t===Du){if(i=e.get("WEBGL_compressed_texture_etc"),i===null)return null;if(t===Au||t===Cu)return s===Ct?i.COMPRESSED_SRGB8_ETC2:i.COMPRESSED_RGB8_ETC2;if(t===Ru)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ETC2_EAC:i.COMPRESSED_RGBA8_ETC2_EAC;if(t===Pu)return i.COMPRESSED_R11_EAC;if(t===Iu)return i.COMPRESSED_SIGNED_R11_EAC;if(t===Lu)return i.COMPRESSED_RG11_EAC;if(t===Du)return i.COMPRESSED_SIGNED_RG11_EAC}if(t===Uu||t===Nu||t===Ou||t===Fu||t===Bu||t===zu||t===ku||t===Hu||t===Gu||t===Vu||t===Wu||t===ju||t===Xu||t===qu){if(i=e.get("WEBGL_compressed_texture_astc"),i===null)return null;if(t===Uu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_4x4_KHR:i.COMPRESSED_RGBA_ASTC_4x4_KHR;if(t===Nu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x4_KHR:i.COMPRESSED_RGBA_ASTC_5x4_KHR;if(t===Ou)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x5_KHR:i.COMPRESSED_RGBA_ASTC_5x5_KHR;if(t===Fu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x5_KHR:i.COMPRESSED_RGBA_ASTC_6x5_KHR;if(t===Bu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x6_KHR:i.COMPRESSED_RGBA_ASTC_6x6_KHR;if(t===zu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x5_KHR:i.COMPRESSED_RGBA_ASTC_8x5_KHR;if(t===ku)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x6_KHR:i.COMPRESSED_RGBA_ASTC_8x6_KHR;if(t===Hu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x8_KHR:i.COMPRESSED_RGBA_ASTC_8x8_KHR;if(t===Gu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x5_KHR:i.COMPRESSED_RGBA_ASTC_10x5_KHR;if(t===Vu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x6_KHR:i.COMPRESSED_RGBA_ASTC_10x6_KHR;if(t===Wu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x8_KHR:i.COMPRESSED_RGBA_ASTC_10x8_KHR;if(t===ju)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x10_KHR:i.COMPRESSED_RGBA_ASTC_10x10_KHR;if(t===Xu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x10_KHR:i.COMPRESSED_RGBA_ASTC_12x10_KHR;if(t===qu)return s===Ct?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x12_KHR:i.COMPRESSED_RGBA_ASTC_12x12_KHR}if(t===Yu||t===Zu||t===Ju){if(i=e.get("EXT_texture_compression_bptc"),i===null)return null;if(t===Yu)return s===Ct?i.COMPRESSED_SRGB_ALPHA_BPTC_UNORM_EXT:i.COMPRESSED_RGBA_BPTC_UNORM_EXT;if(t===Zu)return i.COMPRESSED_RGB_BPTC_SIGNED_FLOAT_EXT;if(t===Ju)return i.COMPRESSED_RGB_BPTC_UNSIGNED_FLOAT_EXT}if(t===Ku||t===$u||t===Qu||t===ed){if(i=e.get("EXT_texture_compression_rgtc"),i===null)return null;if(t===Ku)return i.COMPRESSED_RED_RGTC1_EXT;if(t===$u)return i.COMPRESSED_SIGNED_RED_RGTC1_EXT;if(t===Qu)return i.COMPRESSED_RED_GREEN_RGTC2_EXT;if(t===ed)return i.COMPRESSED_SIGNED_RED_GREEN_RGTC2_EXT}return t===ea?r.UNSIGNED_INT_24_8:r[t]!==void 0?r[t]:null}}}var xd=class{constructor(){this.texture=null,this.mesh=null,this.depthNear=0,this.depthFar=0}init(e,t){if(this.texture===null){let n=new $a(e.texture);e.depthNear===t.depthNear&&e.depthFar===t.depthFar||(this.depthNear=e.depthNear,this.depthFar=e.depthFar),this.texture=n}}getMesh(e){if(this.texture!==null&&this.mesh===null){let t=e.cameras[0].viewport,n=new Kn({vertexShader:`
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

}`,uniforms:{depthColor:{value:this.texture},depthWidth:{value:t.z},depthHeight:{value:t.w}}});this.mesh=new wt(new Sn(20,20),n)}return this.mesh}reset(){this.texture=null,this.mesh=null}getDepthTexture(){return this.texture}},Md=class extends Li{constructor(e,t){super();let n=this,i=null,s=1,a=null,o="local-floor",c=1,l=null,d=null,p=null,f=null,m=null,v=null,g=typeof XRWebGLBinding<"u",u=new xd,y={},x=t.getContextAttributes(),T=null,w=null,P=[],I=[],W=new Re,Y=null,z=new cn;z.viewport=new Ft;let se=new cn;se.viewport=new Ft;let ae=[z,se],ee=new vc,re=null,ie=null;function oe(be){let Pe=I.indexOf(be.inputSource);if(Pe===-1)return;let Ne=P[Pe];Ne!==void 0&&(Ne.update(be.inputSource,be.frame,l||a),Ne.dispatchEvent({type:be.type,data:be.inputSource}))}function ue(){i.removeEventListener("select",oe),i.removeEventListener("selectstart",oe),i.removeEventListener("selectend",oe),i.removeEventListener("squeeze",oe),i.removeEventListener("squeezestart",oe),i.removeEventListener("squeezeend",oe),i.removeEventListener("end",ue),i.removeEventListener("inputsourceschange",K);for(let be=0;be<P.length;be++){let Pe=I[be];Pe!==null&&(I[be]=null,P[be].disconnect(Pe))}re=null,ie=null,u.reset();for(let be in y)delete y[be];e.setRenderTarget(T),m=null,f=null,p=null,i=null,w=null,Be.stop(),n.isPresenting=!1,e.setPixelRatio(Y),e.setSize(W.width,W.height,!1),n.dispatchEvent({type:"sessionend"})}function K(be){for(let Pe=0;Pe<be.removed.length;Pe++){let Ne=be.removed[Pe],Xe=I.indexOf(Ne);Xe>=0&&(I[Xe]=null,P[Xe].disconnect(Ne))}for(let Pe=0;Pe<be.added.length;Pe++){let Ne=be.added[Pe],Xe=I.indexOf(Ne);if(Xe===-1){for(let N=0;N<P.length;N++){if(N>=I.length){I.push(Ne),Xe=N;break}if(I[N]===null){I[N]=Ne,Xe=N;break}}if(Xe===-1)break}let Ve=P[Xe];Ve&&Ve.connect(Ne)}}this.cameraAutoUpdate=!0,this.enabled=!1,this.isPresenting=!1,this.getController=function(be){let Pe=P[be];return Pe===void 0&&(Pe=new Bs,P[be]=Pe),Pe.getTargetRaySpace()},this.getControllerGrip=function(be){let Pe=P[be];return Pe===void 0&&(Pe=new Bs,P[be]=Pe),Pe.getGripSpace()},this.getHand=function(be){let Pe=P[be];return Pe===void 0&&(Pe=new Bs,P[be]=Pe),Pe.getHandSpace()},this.setFramebufferScaleFactor=function(be){s=be,n.isPresenting===!0&&nt("WebXRManager: Cannot change framebuffer scale while presenting.")},this.setReferenceSpaceType=function(be){o=be,n.isPresenting===!0&&nt("WebXRManager: Cannot change reference space type while presenting.")},this.getReferenceSpace=function(){return l||a},this.setReferenceSpace=function(be){l=be},this.getBaseLayer=function(){return f!==null?f:m},this.getBinding=function(){return p===null&&g&&(p=new XRWebGLBinding(i,t)),p},this.getFrame=function(){return v},this.getSession=function(){return i},this.setSession=async function(be){if(i=be,i!==null){if(T=e.getRenderTarget(),i.addEventListener("select",oe),i.addEventListener("selectstart",oe),i.addEventListener("selectend",oe),i.addEventListener("squeeze",oe),i.addEventListener("squeezestart",oe),i.addEventListener("squeezeend",oe),i.addEventListener("end",ue),i.addEventListener("inputsourceschange",K),x.xrCompatible!==!0&&await t.makeXRCompatible(),Y=e.getPixelRatio(),e.getSize(W),g&&"createProjectionLayer"in XRWebGLBinding.prototype){let Pe=null,Ne=null,Xe=null;x.depth&&(Xe=x.stencil?t.DEPTH24_STENCIL8:t.DEPTH_COMPONENT24,Pe=x.stencil?Jr:Cr,Ne=x.stencil?ea:tr);let Ve={colorFormat:t.RGBA8,depthFormat:Xe,scaleFactor:s};p=this.getBinding(),f=p.createProjectionLayer(Ve),i.updateRenderState({layers:[f]}),e.setPixelRatio(1),e.setSize(f.textureWidth,f.textureHeight,!1),w=new Yn(f.textureWidth,f.textureHeight,{format:Si,type:$n,depthTexture:new Sr(f.textureWidth,f.textureHeight,Ne,void 0,void 0,void 0,void 0,void 0,void 0,Pe),stencilBuffer:x.stencil,colorSpace:e.outputColorSpace,samples:x.antialias?4:0,resolveDepthBuffer:f.ignoreDepthValues===!1,resolveStencilBuffer:f.ignoreDepthValues===!1})}else{let Pe={antialias:x.antialias,alpha:!0,depth:x.depth,stencil:x.stencil,framebufferScaleFactor:s};m=new XRWebGLLayer(i,t,Pe),i.updateRenderState({baseLayer:m}),e.setPixelRatio(1),e.setSize(m.framebufferWidth,m.framebufferHeight,!1),w=new Yn(m.framebufferWidth,m.framebufferHeight,{format:Si,type:$n,colorSpace:e.outputColorSpace,stencilBuffer:x.stencil,resolveDepthBuffer:m.ignoreDepthValues===!1,resolveStencilBuffer:m.ignoreDepthValues===!1})}w.isXRRenderTarget=!0,this.setFoveation(c),l=null,a=await i.requestReferenceSpace(o),Be.setContext(i),Be.start(),n.isPresenting=!0,n.dispatchEvent({type:"sessionstart"})}},this.getEnvironmentBlendMode=function(){if(i!==null)return i.environmentBlendMode},this.getDepthTexture=function(){return u.getDepthTexture()};let fe=new U,ve=new U;function Ce(be,Pe){Pe===null?be.matrixWorld.copy(be.matrix):be.matrixWorld.multiplyMatrices(Pe.matrixWorld,be.matrix),be.matrixWorldInverse.copy(be.matrixWorld).invert()}this.updateCamera=function(be){if(i===null)return;let Pe=be.near,Ne=be.far;u.texture!==null&&(u.depthNear>0&&(Pe=u.depthNear),u.depthFar>0&&(Ne=u.depthFar)),ee.near=se.near=z.near=Pe,ee.far=se.far=z.far=Ne,re===ee.near&&ie===ee.far||(i.updateRenderState({depthNear:ee.near,depthFar:ee.far}),re=ee.near,ie=ee.far),ee.layers.mask=6|be.layers.mask,z.layers.mask=-5&ee.layers.mask,se.layers.mask=-3&ee.layers.mask;let Xe=be.parent,Ve=ee.cameras;Ce(ee,Xe);for(let N=0;N<Ve.length;N++)Ce(Ve[N],Xe);Ve.length===2?function(N,D,Q){fe.setFromMatrixPosition(D.matrixWorld),ve.setFromMatrixPosition(Q.matrixWorld);let X=fe.distanceTo(ve),C=D.projectionMatrix.elements,k=Q.projectionMatrix.elements,Z=C[14]/(C[10]-1),G=C[14]/(C[10]+1),E=(C[9]+1)/C[5],H=(C[9]-1)/C[5],L=(C[8]-1)/C[0],R=(k[8]+1)/k[0],B=Z*L,O=Z*R,j=X/(-L+R),he=j*-L;if(D.matrixWorld.decompose(N.position,N.quaternion,N.scale),N.translateX(he),N.translateZ(j),N.matrixWorld.compose(N.position,N.quaternion,N.scale),N.matrixWorldInverse.copy(N.matrixWorld).invert(),C[10]===-1)N.projectionMatrix.copy(D.projectionMatrix),N.projectionMatrixInverse.copy(D.projectionMatrixInverse);else{let we=Z+j,ye=G+j,De=B-he,xe=O+(X-he),ce=E*G/ye*we,Ee=H*G/ye*we;N.projectionMatrix.makePerspective(De,xe,ce,Ee,we,ye),N.projectionMatrixInverse.copy(N.projectionMatrix).invert()}}(ee,z,se):ee.projectionMatrix.copy(z.projectionMatrix),function(N,D,Q){Q===null?N.matrix.copy(D.matrixWorld):(N.matrix.copy(Q.matrixWorld),N.matrix.invert(),N.matrix.multiply(D.matrixWorld)),N.matrix.decompose(N.position,N.quaternion,N.scale),N.updateMatrixWorld(!0),N.projectionMatrix.copy(D.projectionMatrix),N.projectionMatrixInverse.copy(D.projectionMatrixInverse),N.isPerspectiveCamera&&(N.fov=2*Ns*Math.atan(1/N.projectionMatrix.elements[5]),N.zoom=1)}(be,ee,Xe)},this.getCamera=function(){return ee},this.getFoveation=function(){if(f!==null||m!==null)return c},this.setFoveation=function(be){c=be,f!==null&&(f.fixedFoveation=be),m!==null&&m.fixedFoveation!==void 0&&(m.fixedFoveation=be)},this.hasDepthSensing=function(){return u.texture!==null},this.getDepthSensingMesh=function(){return u.getMesh(ee)},this.getCameraTexture=function(be){return y[be]};let Ue=null,Be=new nm;Be.setAnimationLoop(function(be,Pe){if(d=Pe.getViewerPose(l||a),v=Pe,d!==null){let Ne=d.views;m!==null&&(e.setRenderTargetFramebuffer(w,m.framebuffer),e.setRenderTarget(w));let Xe=!1;Ne.length!==ee.cameras.length&&(ee.cameras.length=0,Xe=!0);for(let N=0;N<Ne.length;N++){let D=Ne[N],Q=null;if(m!==null)Q=m.getViewport(D);else{let C=p.getViewSubImage(f,D);Q=C.viewport,N===0&&(e.setRenderTargetTextures(w,C.colorTexture,C.depthStencilTexture),e.setRenderTarget(w))}let X=ae[N];X===void 0&&(X=new cn,X.layers.enable(N),X.viewport=new Ft,ae[N]=X),X.matrix.fromArray(D.transform.matrix),X.matrix.decompose(X.position,X.quaternion,X.scale),X.projectionMatrix.fromArray(D.projectionMatrix),X.projectionMatrixInverse.copy(X.projectionMatrix).invert(),X.viewport.set(Q.x,Q.y,Q.width,Q.height),N===0&&(ee.matrix.copy(X.matrix),ee.matrix.decompose(ee.position,ee.quaternion,ee.scale)),Xe===!0&&ee.cameras.push(X)}let Ve=i.enabledFeatures;if(Ve&&Ve.includes("depth-sensing")&&i.depthUsage=="gpu-optimized"&&g){p=n.getBinding();let N=p.getDepthInformation(Ne[0]);N&&N.isValid&&N.texture&&u.init(N,i.renderState)}if(Ve&&Ve.includes("camera-access")&&g){e.state.unbindTexture(),p=n.getBinding();for(let N=0;N<Ne.length;N++){let D=Ne[N].camera;if(D){let Q=y[D];Q||(Q=new $a,y[D]=Q);let X=p.getCameraImage(D);Q.sourceTexture=X}}}}for(let Ne=0;Ne<P.length;Ne++){let Xe=I[Ne],Ve=P[Ne];Xe!==null&&Ve!==void 0&&Ve.update(Xe,Pe,l||a)}Ue&&Ue(be,Pe),Pe.detectedPlanes&&n.dispatchEvent({type:"planesdetected",data:Pe}),v=null}),this.setAnimationLoop=function(be){Ue=be},this.dispose=function(){}}},ts=new Zn,e1=new lt;function t1(r,e){function t(i,s){i.matrixAutoUpdate===!0&&i.updateMatrix(),s.value.copy(i.matrix)}function n(i,s){i.opacity.value=s.opacity,s.color&&i.diffuse.value.copy(s.color),s.emissive&&i.emissive.value.copy(s.emissive).multiplyScalar(s.emissiveIntensity),s.map&&(i.map.value=s.map,t(s.map,i.mapTransform)),s.alphaMap&&(i.alphaMap.value=s.alphaMap,t(s.alphaMap,i.alphaMapTransform)),s.bumpMap&&(i.bumpMap.value=s.bumpMap,t(s.bumpMap,i.bumpMapTransform),i.bumpScale.value=s.bumpScale,s.side===Fn&&(i.bumpScale.value*=-1)),s.normalMap&&(i.normalMap.value=s.normalMap,t(s.normalMap,i.normalMapTransform),i.normalScale.value.copy(s.normalScale),s.side===Fn&&i.normalScale.value.negate()),s.displacementMap&&(i.displacementMap.value=s.displacementMap,t(s.displacementMap,i.displacementMapTransform),i.displacementScale.value=s.displacementScale,i.displacementBias.value=s.displacementBias),s.emissiveMap&&(i.emissiveMap.value=s.emissiveMap,t(s.emissiveMap,i.emissiveMapTransform)),s.specularMap&&(i.specularMap.value=s.specularMap,t(s.specularMap,i.specularMapTransform)),s.alphaTest>0&&(i.alphaTest.value=s.alphaTest);let a=e.get(s),o=a.envMap,c=a.envMapRotation;o&&(i.envMap.value=o,ts.copy(c),ts.x*=-1,ts.y*=-1,ts.z*=-1,o.isCubeTexture&&o.isRenderTargetTexture===!1&&(ts.y*=-1,ts.z*=-1),i.envMapRotation.value.setFromMatrix4(e1.makeRotationFromEuler(ts)),i.flipEnvMap.value=o.isCubeTexture&&o.isRenderTargetTexture===!1?-1:1,i.reflectivity.value=s.reflectivity,i.ior.value=s.ior,i.refractionRatio.value=s.refractionRatio),s.lightMap&&(i.lightMap.value=s.lightMap,i.lightMapIntensity.value=s.lightMapIntensity,t(s.lightMap,i.lightMapTransform)),s.aoMap&&(i.aoMap.value=s.aoMap,i.aoMapIntensity.value=s.aoMapIntensity,t(s.aoMap,i.aoMapTransform))}return{refreshFogUniforms:function(i,s){s.color.getRGB(i.fogColor.value,rd(r)),s.isFog?(i.fogNear.value=s.near,i.fogFar.value=s.far):s.isFogExp2&&(i.fogDensity.value=s.density)},refreshMaterialUniforms:function(i,s,a,o,c){s.isMeshBasicMaterial?n(i,s):s.isMeshLambertMaterial?(n(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshToonMaterial?(n(i,s),function(l,d){d.gradientMap&&(l.gradientMap.value=d.gradientMap)}(i,s)):s.isMeshPhongMaterial?(n(i,s),function(l,d){l.specular.value.copy(d.specular),l.shininess.value=Math.max(d.shininess,1e-4)}(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshStandardMaterial?(n(i,s),function(l,d){l.metalness.value=d.metalness,d.metalnessMap&&(l.metalnessMap.value=d.metalnessMap,t(d.metalnessMap,l.metalnessMapTransform)),l.roughness.value=d.roughness,d.roughnessMap&&(l.roughnessMap.value=d.roughnessMap,t(d.roughnessMap,l.roughnessMapTransform)),d.envMap&&(l.envMapIntensity.value=d.envMapIntensity)}(i,s),s.isMeshPhysicalMaterial&&function(l,d,p){l.ior.value=d.ior,d.sheen>0&&(l.sheenColor.value.copy(d.sheenColor).multiplyScalar(d.sheen),l.sheenRoughness.value=d.sheenRoughness,d.sheenColorMap&&(l.sheenColorMap.value=d.sheenColorMap,t(d.sheenColorMap,l.sheenColorMapTransform)),d.sheenRoughnessMap&&(l.sheenRoughnessMap.value=d.sheenRoughnessMap,t(d.sheenRoughnessMap,l.sheenRoughnessMapTransform))),d.clearcoat>0&&(l.clearcoat.value=d.clearcoat,l.clearcoatRoughness.value=d.clearcoatRoughness,d.clearcoatMap&&(l.clearcoatMap.value=d.clearcoatMap,t(d.clearcoatMap,l.clearcoatMapTransform)),d.clearcoatRoughnessMap&&(l.clearcoatRoughnessMap.value=d.clearcoatRoughnessMap,t(d.clearcoatRoughnessMap,l.clearcoatRoughnessMapTransform)),d.clearcoatNormalMap&&(l.clearcoatNormalMap.value=d.clearcoatNormalMap,t(d.clearcoatNormalMap,l.clearcoatNormalMapTransform),l.clearcoatNormalScale.value.copy(d.clearcoatNormalScale),d.side===Fn&&l.clearcoatNormalScale.value.negate())),d.dispersion>0&&(l.dispersion.value=d.dispersion),d.iridescence>0&&(l.iridescence.value=d.iridescence,l.iridescenceIOR.value=d.iridescenceIOR,l.iridescenceThicknessMinimum.value=d.iridescenceThicknessRange[0],l.iridescenceThicknessMaximum.value=d.iridescenceThicknessRange[1],d.iridescenceMap&&(l.iridescenceMap.value=d.iridescenceMap,t(d.iridescenceMap,l.iridescenceMapTransform)),d.iridescenceThicknessMap&&(l.iridescenceThicknessMap.value=d.iridescenceThicknessMap,t(d.iridescenceThicknessMap,l.iridescenceThicknessMapTransform))),d.transmission>0&&(l.transmission.value=d.transmission,l.transmissionSamplerMap.value=p.texture,l.transmissionSamplerSize.value.set(p.width,p.height),d.transmissionMap&&(l.transmissionMap.value=d.transmissionMap,t(d.transmissionMap,l.transmissionMapTransform)),l.thickness.value=d.thickness,d.thicknessMap&&(l.thicknessMap.value=d.thicknessMap,t(d.thicknessMap,l.thicknessMapTransform)),l.attenuationDistance.value=d.attenuationDistance,l.attenuationColor.value.copy(d.attenuationColor)),d.anisotropy>0&&(l.anisotropyVector.value.set(d.anisotropy*Math.cos(d.anisotropyRotation),d.anisotropy*Math.sin(d.anisotropyRotation)),d.anisotropyMap&&(l.anisotropyMap.value=d.anisotropyMap,t(d.anisotropyMap,l.anisotropyMapTransform))),l.specularIntensity.value=d.specularIntensity,l.specularColor.value.copy(d.specularColor),d.specularColorMap&&(l.specularColorMap.value=d.specularColorMap,t(d.specularColorMap,l.specularColorMapTransform)),d.specularIntensityMap&&(l.specularIntensityMap.value=d.specularIntensityMap,t(d.specularIntensityMap,l.specularIntensityMapTransform))}(i,s,c)):s.isMeshMatcapMaterial?(n(i,s),function(l,d){d.matcap&&(l.matcap.value=d.matcap)}(i,s)):s.isMeshDepthMaterial?n(i,s):s.isMeshDistanceMaterial?(n(i,s),function(l,d){let p=e.get(d).light;l.referencePosition.value.setFromMatrixPosition(p.matrixWorld),l.nearDistance.value=p.shadow.camera.near,l.farDistance.value=p.shadow.camera.far}(i,s)):s.isMeshNormalMaterial?n(i,s):s.isLineBasicMaterial?(function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform))}(i,s),s.isLineDashedMaterial&&function(l,d){l.dashSize.value=d.dashSize,l.totalSize.value=d.dashSize+d.gapSize,l.scale.value=d.scale}(i,s)):s.isPointsMaterial?function(l,d,p,f){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.size.value=d.size*p,l.scale.value=.5*f,d.map&&(l.map.value=d.map,t(d.map,l.uvTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s,a,o):s.isSpriteMaterial?function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.rotation.value=d.rotation,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s):s.isShadowMaterial?(i.color.value.copy(s.color),i.opacity.value=s.opacity):s.isShaderMaterial&&(s.uniformsNeedUpdate=!1)}}}function n1(r,e,t,n){let i={},s={},a=[],o=r.getParameter(r.MAX_UNIFORM_BUFFER_BINDINGS);function c(p,f,m,v){let g=p.value,u=f+"_"+m;if(v[u]===void 0)return v[u]=typeof g=="number"||typeof g=="boolean"?g:g.clone(),!0;{let y=v[u];if(typeof g=="number"||typeof g=="boolean"){if(y!==g)return v[u]=g,!0}else if(y.equals(g)===!1)return y.copy(g),!0}return!1}function l(p){let f={boundary:0,storage:0};return typeof p=="number"||typeof p=="boolean"?(f.boundary=4,f.storage=4):p.isVector2?(f.boundary=8,f.storage=8):p.isVector3||p.isColor?(f.boundary=16,f.storage=12):p.isVector4?(f.boundary=16,f.storage=16):p.isMatrix3?(f.boundary=48,f.storage=48):p.isMatrix4?(f.boundary=64,f.storage=64):p.isTexture?nt("WebGLRenderer: Texture samplers can not be part of an uniforms group."):nt("WebGLRenderer: Unsupported uniform value type.",p),f}function d(p){let f=p.target;f.removeEventListener("dispose",d);let m=a.indexOf(f.__bindingPointIndex);a.splice(m,1),r.deleteBuffer(i[f.id]),delete i[f.id],delete s[f.id]}return{bind:function(p,f){let m=f.program;n.uniformBlockBinding(p,m)},update:function(p,f){let m=i[p.id];m===void 0&&(function(u){let y=u.uniforms,x=0,T=16;for(let P=0,I=y.length;P<I;P++){let W=Array.isArray(y[P])?y[P]:[y[P]];for(let Y=0,z=W.length;Y<z;Y++){let se=W[Y],ae=Array.isArray(se.value)?se.value:[se.value];for(let ee=0,re=ae.length;ee<re;ee++){let ie=l(ae[ee]),oe=x%T,ue=oe%ie.boundary,K=oe+ue;x+=ue,K!==0&&T-K<ie.storage&&(x+=T-K),se.__data=new Float32Array(ie.storage/Float32Array.BYTES_PER_ELEMENT),se.__offset=x,x+=ie.storage}}}let w=x%T;w>0&&(x+=T-w),u.__size=x,u.__cache={}}(p),m=function(u){let y=function(){for(let P=0;P<o;P++)if(a.indexOf(P)===-1)return a.push(P),P;return ot("WebGLRenderer: Maximum number of simultaneously usable uniforms groups reached."),0}();u.__bindingPointIndex=y;let x=r.createBuffer(),T=u.__size,w=u.usage;return r.bindBuffer(r.UNIFORM_BUFFER,x),r.bufferData(r.UNIFORM_BUFFER,T,w),r.bindBuffer(r.UNIFORM_BUFFER,null),r.bindBufferBase(r.UNIFORM_BUFFER,y,x),x}(p),i[p.id]=m,p.addEventListener("dispose",d));let v=f.program;n.updateUBOMapping(p,v);let g=e.render.frame;s[p.id]!==g&&(function(u){let y=i[u.id],x=u.uniforms,T=u.__cache;r.bindBuffer(r.UNIFORM_BUFFER,y);for(let w=0,P=x.length;w<P;w++){let I=Array.isArray(x[w])?x[w]:[x[w]];for(let W=0,Y=I.length;W<Y;W++){let z=I[W];if(c(z,w,W,T)===!0){let se=z.__offset,ae=Array.isArray(z.value)?z.value:[z.value],ee=0;for(let re=0;re<ae.length;re++){let ie=ae[re],oe=l(ie);typeof ie=="number"||typeof ie=="boolean"?(z.__data[0]=ie,r.bufferSubData(r.UNIFORM_BUFFER,se+ee,z.__data)):ie.isMatrix3?(z.__data[0]=ie.elements[0],z.__data[1]=ie.elements[1],z.__data[2]=ie.elements[2],z.__data[3]=0,z.__data[4]=ie.elements[3],z.__data[5]=ie.elements[4],z.__data[6]=ie.elements[5],z.__data[7]=0,z.__data[8]=ie.elements[6],z.__data[9]=ie.elements[7],z.__data[10]=ie.elements[8],z.__data[11]=0):(ie.toArray(z.__data,ee),ee+=oe.storage/Float32Array.BYTES_PER_ELEMENT)}r.bufferSubData(r.UNIFORM_BUFFER,se,z.__data)}}}r.bindBuffer(r.UNIFORM_BUFFER,null)}(p),s[p.id]=g)},dispose:function(){for(let p in i)r.deleteBuffer(i[p]);a=[],i={},s={}}}}var i1=new Uint16Array([12469,15057,12620,14925,13266,14620,13807,14376,14323,13990,14545,13625,14713,13328,14840,12882,14931,12528,14996,12233,15039,11829,15066,11525,15080,11295,15085,10976,15082,10705,15073,10495,13880,14564,13898,14542,13977,14430,14158,14124,14393,13732,14556,13410,14702,12996,14814,12596,14891,12291,14937,11834,14957,11489,14958,11194,14943,10803,14921,10506,14893,10278,14858,9960,14484,14039,14487,14025,14499,13941,14524,13740,14574,13468,14654,13106,14743,12678,14818,12344,14867,11893,14889,11509,14893,11180,14881,10751,14852,10428,14812,10128,14765,9754,14712,9466,14764,13480,14764,13475,14766,13440,14766,13347,14769,13070,14786,12713,14816,12387,14844,11957,14860,11549,14868,11215,14855,10751,14825,10403,14782,10044,14729,9651,14666,9352,14599,9029,14967,12835,14966,12831,14963,12804,14954,12723,14936,12564,14917,12347,14900,11958,14886,11569,14878,11247,14859,10765,14828,10401,14784,10011,14727,9600,14660,9289,14586,8893,14508,8533,15111,12234,15110,12234,15104,12216,15092,12156,15067,12010,15028,11776,14981,11500,14942,11205,14902,10752,14861,10393,14812,9991,14752,9570,14682,9252,14603,8808,14519,8445,14431,8145,15209,11449,15208,11451,15202,11451,15190,11438,15163,11384,15117,11274,15055,10979,14994,10648,14932,10343,14871,9936,14803,9532,14729,9218,14645,8742,14556,8381,14461,8020,14365,7603,15273,10603,15272,10607,15267,10619,15256,10631,15231,10614,15182,10535,15118,10389,15042,10167,14963,9787,14883,9447,14800,9115,14710,8665,14615,8318,14514,7911,14411,7507,14279,7198,15314,9675,15313,9683,15309,9712,15298,9759,15277,9797,15229,9773,15166,9668,15084,9487,14995,9274,14898,8910,14800,8539,14697,8234,14590,7790,14479,7409,14367,7067,14178,6621,15337,8619,15337,8631,15333,8677,15325,8769,15305,8871,15264,8940,15202,8909,15119,8775,15022,8565,14916,8328,14804,8009,14688,7614,14569,7287,14448,6888,14321,6483,14088,6171,15350,7402,15350,7419,15347,7480,15340,7613,15322,7804,15287,7973,15229,8057,15148,8012,15046,7846,14933,7611,14810,7357,14682,7069,14552,6656,14421,6316,14251,5948,14007,5528,15356,5942,15356,5977,15353,6119,15348,6294,15332,6551,15302,6824,15249,7044,15171,7122,15070,7050,14949,6861,14818,6611,14679,6349,14538,6067,14398,5651,14189,5311,13935,4958,15359,4123,15359,4153,15356,4296,15353,4646,15338,5160,15311,5508,15263,5829,15188,6042,15088,6094,14966,6001,14826,5796,14678,5543,14527,5287,14377,4985,14133,4586,13869,4257,15360,1563,15360,1642,15358,2076,15354,2636,15341,3350,15317,4019,15273,4429,15203,4732,15105,4911,14981,4932,14836,4818,14679,4621,14517,4386,14359,4156,14083,3795,13808,3437,15360,122,15360,137,15358,285,15355,636,15344,1274,15322,2177,15281,2765,15215,3223,15120,3451,14995,3569,14846,3567,14681,3466,14511,3305,14344,3121,14037,2800,13753,2467,15360,0,15360,1,15359,21,15355,89,15346,253,15325,479,15287,796,15225,1148,15133,1492,15008,1749,14856,1882,14685,1886,14506,1783,14324,1608,13996,1398,13702,1183]),Fi=null,kc=class{constructor(e={}){let{canvas:t=Tf(),context:n=null,depth:i=!0,stencil:s=!1,alpha:a=!1,antialias:o=!1,premultipliedAlpha:c=!0,preserveDrawingBuffer:l=!1,powerPreference:d="default",failIfMajorPerformanceCaveat:p=!1,reversedDepthBuffer:f=!1,outputBufferType:m=$n}=e,v;if(this.isWebGLRenderer=!0,n!==null){if(typeof WebGLRenderingContext<"u"&&n instanceof WebGLRenderingContext)throw new Error("THREE.WebGLRenderer: WebGL 1 is not supported since r163.");v=n.getContextAttributes().alpha}else v=a;let g=m,u=new Set([bu,Mu,Ac]),y=new Set([$n,tr,Qs,ea,Tc,Ec]),x=new Uint32Array(4),T=new Int32Array(4),w=null,P=null,I=[],W=[],Y=null;this.domElement=t,this.debug={checkShaderErrors:!0,onShaderError:null},this.autoClear=!0,this.autoClearColor=!0,this.autoClearDepth=!0,this.autoClearStencil=!0,this.sortObjects=!0,this.clippingPlanes=[],this.localClippingEnabled=!1,this.toneMapping=bi,this.toneMappingExposure=1,this.transmissionResolutionScale=1;let z=this,se=!1;this._outputColorSpace=Qt;let ae=0,ee=0,re=null,ie=-1,oe=null,ue=new Ft,K=new Ft,fe=null,ve=new ke(0),Ce=0,Ue=t.width,Be=t.height,be=1,Pe=null,Ne=null,Xe=new Ft(0,0,Ue,Be),Ve=new Ft(0,0,Ue,Be),N=!1,D=new br,Q=!1,X=!1,C=new lt,k=new U,Z=new Ft,G={background:null,fog:null,environment:null,overrideMaterial:null,isScene:!0},E=!1;function H(){return re===null?be:1}let L,R,B,O,j,he,we,ye,De,xe,ce,Ee,Me,Le,$,Ae,b,Oe,Qe,Ke,ze,rt,yt,q=n;function it(F,le){return t.getContext(F,le)}try{let F={alpha:!0,depth:i,stencil:s,antialias:o,premultipliedAlpha:c,preserveDrawingBuffer:l,powerPreference:d,failIfMajorPerformanceCaveat:p};if("setAttribute"in t&&t.setAttribute("data-engine",`three.js r${El}`),t.addEventListener("webglcontextlost",Qn,!1),t.addEventListener("webglcontextrestored",Nt,!1),t.addEventListener("webglcontextcreationerror",Bt,!1),q===null){let le="webgl2";if(q=it(le,F),q===null)throw it(le)?new Error("Error creating WebGL context with your selected attributes."):new Error("Error creating WebGL context.")}}catch(F){throw ot("WebGLRenderer: "+F.message),F}function We(){L=new P0(q),L.init(),ze=new Qg(q,L),R=new w0(q,L,e,ze),B=new Kg(q,L),R.reversedDepthBuffer&&f&&B.buffers.depth.setReversed(!0),O=new D0(q),j=new kg,he=new $g(q,L,B,j,R,ze,O),we=new R0(z),ye=new M0(q),rt=new T0(q,ye),De=new I0(q,ye,O,rt),xe=new N0(q,De,ye,rt,O),Oe=new U0(q,R,he),$=new A0(j),ce=new zg(z,we,L,R,rt,$),Ee=new t1(z,j),Me=new Gg,Le=new qg(L),b=new S0(z,we,B,xe,v,c),Ae=new Jg(z,xe,R),yt=new n1(q,O,R,B),Qe=new E0(q,L,O),Ke=new L0(q,L,O),O.programs=ce.programs,z.capabilities=R,z.extensions=L,z.properties=j,z.renderLists=Me,z.shadowMap=Ae,z.state=B,z.info=O}We(),g!==$n&&(Y=new F0(g,t.width,t.height,i,s));let tt=new Md(z,q);function Qn(F){F.preventDefault(),nd("WebGLRenderer: Context Lost."),se=!0}function Nt(){nd("WebGLRenderer: Context Restored."),se=!1;let F=O.autoReset,le=Ae.enabled,ge=Ae.autoUpdate,Se=Ae.needsUpdate,me=Ae.type;We(),O.autoReset=F,Ae.enabled=le,Ae.autoUpdate=ge,Ae.needsUpdate=Se,Ae.type=me}function Bt(F){ot("WebGLRenderer: A WebGL context could not be created. Reason: ",F.statusMessage)}function nr(F){let le=F.target;le.removeEventListener("dispose",nr),function(ge){(function(Se){let me=j.get(Se).programs;me!==void 0&&(me.forEach(function(Fe){ce.releaseProgram(Fe)}),Se.isShaderMaterial&&ce.releaseShaderCache(Se))})(ge),j.remove(ge)}(le)}function di(F,le,ge){F.transparent===!0&&F.side===Ln&&F.forceSinglePass===!1?(F.side=Fn,F.needsUpdate=!0,Ir(F,le,ge),F.side=Js,F.needsUpdate=!0,Ir(F,le,ge),F.side=Ln):Ir(F,le,ge)}this.xr=tt,this.getContext=function(){return q},this.getContextAttributes=function(){return q.getContextAttributes()},this.forceContextLoss=function(){let F=L.get("WEBGL_lose_context");F&&F.loseContext()},this.forceContextRestore=function(){let F=L.get("WEBGL_lose_context");F&&F.restoreContext()},this.getPixelRatio=function(){return be},this.setPixelRatio=function(F){F!==void 0&&(be=F,this.setSize(Ue,Be,!1))},this.getSize=function(F){return F.set(Ue,Be)},this.setSize=function(F,le,ge=!0){tt.isPresenting?nt("WebGLRenderer: Can't change size while VR device is presenting."):(Ue=F,Be=le,t.width=Math.floor(F*be),t.height=Math.floor(le*be),ge===!0&&(t.style.width=F+"px",t.style.height=le+"px"),Y!==null&&Y.setSize(t.width,t.height),this.setViewport(0,0,F,le))},this.getDrawingBufferSize=function(F){return F.set(Ue*be,Be*be).floor()},this.setDrawingBufferSize=function(F,le,ge){Ue=F,Be=le,be=ge,t.width=Math.floor(F*ge),t.height=Math.floor(le*ge),this.setViewport(0,0,F,le)},this.setEffects=function(F){if(g!==$n){if(F){for(let le=0;le<F.length;le++)if(F[le].isOutputPass===!0){console.warn("THREE.WebGLRenderer: OutputPass is not needed in setEffects(). Tone mapping and color space conversion are applied automatically.");break}}Y.setEffects(F||[])}else console.error("THREE.WebGLRenderer: setEffects() requires outputBufferType set to HalfFloatType or FloatType.")},this.getCurrentViewport=function(F){return F.copy(ue)},this.getViewport=function(F){return F.copy(Xe)},this.setViewport=function(F,le,ge,Se){F.isVector4?Xe.set(F.x,F.y,F.z,F.w):Xe.set(F,le,ge,Se),B.viewport(ue.copy(Xe).multiplyScalar(be).round())},this.getScissor=function(F){return F.copy(Ve)},this.setScissor=function(F,le,ge,Se){F.isVector4?Ve.set(F.x,F.y,F.z,F.w):Ve.set(F,le,ge,Se),B.scissor(K.copy(Ve).multiplyScalar(be).round())},this.getScissorTest=function(){return N},this.setScissorTest=function(F){B.setScissorTest(N=F)},this.setOpaqueSort=function(F){Pe=F},this.setTransparentSort=function(F){Ne=F},this.getClearColor=function(F){return F.copy(b.getClearColor())},this.setClearColor=function(){b.setClearColor(...arguments)},this.getClearAlpha=function(){return b.getClearAlpha()},this.setClearAlpha=function(){b.setClearAlpha(...arguments)},this.clear=function(F=!0,le=!0,ge=!0){let Se=0;if(F){let me=!1;if(re!==null){let Fe=re.texture.format;me=u.has(Fe)}if(me){let Fe=re.texture.type,He=y.has(Fe),Ye=b.getClearColor(),Ze=b.getClearAlpha(),st=Ye.r,ft=Ye.g,vt=Ye.b;He?(x[0]=st,x[1]=ft,x[2]=vt,x[3]=Ze,q.clearBufferuiv(q.COLOR,0,x)):(T[0]=st,T[1]=ft,T[2]=vt,T[3]=Ze,q.clearBufferiv(q.COLOR,0,T))}else Se|=q.COLOR_BUFFER_BIT}le&&(Se|=q.DEPTH_BUFFER_BIT),ge&&(Se|=q.STENCIL_BUFFER_BIT,this.state.buffers.stencil.setMask(4294967295)),Se!==0&&q.clear(Se)},this.clearColor=function(){this.clear(!0,!1,!1)},this.clearDepth=function(){this.clear(!1,!0,!1)},this.clearStencil=function(){this.clear(!1,!1,!0)},this.dispose=function(){t.removeEventListener("webglcontextlost",Qn,!1),t.removeEventListener("webglcontextrestored",Nt,!1),t.removeEventListener("webglcontextcreationerror",Bt,!1),b.dispose(),Me.dispose(),Le.dispose(),j.dispose(),we.dispose(),xe.dispose(),rt.dispose(),yt.dispose(),ce.dispose(),tt.dispose(),tt.removeEventListener("sessionstart",Ti),tt.removeEventListener("sessionend",aa),jt.stop()},this.renderBufferDirect=function(F,le,ge,Se,me,Fe){le===null&&(le=G);let He=me.isMesh&&me.matrixWorld.determinant()<0,Ye=function(dt,Pt,Xt,ht,ut){Pt.isScene!==!0&&(Pt=G),he.resetTextureUnits();let fn=Pt.fog,Lr=ht.isMeshStandardMaterial||ht.isMeshLambertMaterial||ht.isMeshPhongMaterial?Pt.environment:null,ir=re===null?z.outputColorSpace:re.isXRRenderTarget===!0?re.texture.colorSpace:Hr,rr=ht.isMeshStandardMaterial||ht.isMeshLambertMaterial&&!ht.envMap||ht.isMeshPhongMaterial&&!ht.envMap,Nn=we.get(ht.envMap||Lr,rr),Ei=ht.vertexColors===!0&&!!Xt.attributes.color&&Xt.attributes.color.itemSize===4,kn=!!Xt.attributes.tangent&&(!!ht.normalMap||ht.anisotropy>0),zi=!!Xt.morphAttributes.position,ei=!!Xt.morphAttributes.normal,sr=!!Xt.morphAttributes.color,En=bi;ht.toneMapped&&(re!==null&&re.isXRRenderTarget!==!0||(En=z.toneMapping));let Tt=Xt.morphAttributes.position||Xt.morphAttributes.normal||Xt.morphAttributes.color,pi=Tt!==void 0?Tt.length:0,at=j.get(ht),fi=P.state.lights;if(Q===!0&&(X===!0||dt!==oe)){let Ut=dt===oe&&ht.id===ie;$.setState(ht,dt,Ut)}let sn=!1;ht.version===at.__version?at.needsLights&&at.lightsStateVersion!==fi.state.version||at.outputColorSpace!==ir||ut.isBatchedMesh&&at.batching===!1?sn=!0:ut.isBatchedMesh||at.batching!==!0?ut.isBatchedMesh&&at.batchingColor===!0&&ut.colorTexture===null||ut.isBatchedMesh&&at.batchingColor===!1&&ut.colorTexture!==null||ut.isInstancedMesh&&at.instancing===!1?sn=!0:ut.isInstancedMesh||at.instancing!==!0?ut.isSkinnedMesh&&at.skinning===!1?sn=!0:ut.isSkinnedMesh||at.skinning!==!0?ut.isInstancedMesh&&at.instancingColor===!0&&ut.instanceColor===null||ut.isInstancedMesh&&at.instancingColor===!1&&ut.instanceColor!==null||ut.isInstancedMesh&&at.instancingMorph===!0&&ut.morphTexture===null||ut.isInstancedMesh&&at.instancingMorph===!1&&ut.morphTexture!==null||at.envMap!==Nn||ht.fog===!0&&at.fog!==fn?sn=!0:at.numClippingPlanes===void 0||at.numClippingPlanes===$.numPlanes&&at.numIntersection===$.numIntersection?(at.vertexAlphas!==Ei||at.vertexTangents!==kn||at.morphTargets!==zi||at.morphNormals!==ei||at.morphColors!==sr||at.toneMapping!==En||at.morphTargetsCount!==pi)&&(sn=!0):sn=!0:sn=!0:sn=!0:sn=!0:(sn=!0,at.__version=ht.version);let ti=at.currentProgram;sn===!0&&(ti=Ir(ht,Pt,ut));let ni=!1,ar=!1,is=!1,Dt=ti.getUniforms(),mi=at.uniforms;if(B.useProgram(ti.program)&&(ni=!0,ar=!0,is=!0),ht.id!==ie&&(ie=ht.id,ar=!0),ni||oe!==dt){B.buffers.depth.getReversed()&&dt.reversedDepth!==!0&&(dt._reversedDepth=!0,dt.updateProjectionMatrix()),Dt.setValue(q,"projectionMatrix",dt.projectionMatrix),Dt.setValue(q,"viewMatrix",dt.matrixWorldInverse);let Ut=Dt.map.cameraPosition;Ut!==void 0&&Ut.setValue(q,k.setFromMatrixPosition(dt.matrixWorld)),R.logarithmicDepthBuffer&&Dt.setValue(q,"logDepthBufFC",2/(Math.log(dt.far+1)/Math.LN2)),(ht.isMeshPhongMaterial||ht.isMeshToonMaterial||ht.isMeshLambertMaterial||ht.isMeshBasicMaterial||ht.isMeshStandardMaterial||ht.isShaderMaterial)&&Dt.setValue(q,"isOrthographic",dt.isOrthographicCamera===!0),oe!==dt&&(oe=dt,ar=!0,is=!0)}if(at.needsLights&&(fi.state.directionalShadowMap.length>0&&Dt.setValue(q,"directionalShadowMap",fi.state.directionalShadowMap,he),fi.state.spotShadowMap.length>0&&Dt.setValue(q,"spotShadowMap",fi.state.spotShadowMap,he),fi.state.pointShadowMap.length>0&&Dt.setValue(q,"pointShadowMap",fi.state.pointShadowMap,he)),ut.isSkinnedMesh){Dt.setOptional(q,ut,"bindMatrix"),Dt.setOptional(q,ut,"bindMatrixInverse");let Ut=ut.skeleton;Ut&&(Ut.boneTexture===null&&Ut.computeBoneTexture(),Dt.setValue(q,"boneTexture",Ut.boneTexture,he))}ut.isBatchedMesh&&(Dt.setOptional(q,ut,"batchingTexture"),Dt.setValue(q,"batchingTexture",ut._matricesTexture,he),Dt.setOptional(q,ut,"batchingIdTexture"),Dt.setValue(q,"batchingIdTexture",ut._indirectTexture,he),Dt.setOptional(q,ut,"batchingColorTexture"),ut._colorsTexture!==null&&Dt.setValue(q,"batchingColorTexture",ut._colorsTexture,he));let rs=Xt.morphAttributes;rs.position===void 0&&rs.normal===void 0&&rs.color===void 0||Oe.update(ut,Xt,ti),(ar||at.receiveShadow!==ut.receiveShadow)&&(at.receiveShadow=ut.receiveShadow,Dt.setValue(q,"receiveShadow",ut.receiveShadow)),(ht.isMeshStandardMaterial||ht.isMeshLambertMaterial||ht.isMeshPhongMaterial)&&ht.envMap===null&&Pt.environment!==null&&(mi.envMapIntensity.value=Pt.environmentIntensity),mi.dfgLUT!==void 0&&(mi.dfgLUT.value=(Fi===null&&(Fi=new qa(i1,16,16,ta,Oi),Fi.name="DFG_LUT",Fi.minFilter=on,Fi.magFilter=on,Fi.wrapS=Mr,Fi.wrapT=Mr,Fi.generateMipmaps=!1,Fi.needsUpdate=!0),Fi)),ar&&(Dt.setValue(q,"toneMappingExposure",z.toneMappingExposure),at.needsLights&&(qt=is,(Hn=mi).ambientLightColor.needsUpdate=qt,Hn.lightProbe.needsUpdate=qt,Hn.directionalLights.needsUpdate=qt,Hn.directionalLightShadows.needsUpdate=qt,Hn.pointLights.needsUpdate=qt,Hn.pointLightShadows.needsUpdate=qt,Hn.spotLights.needsUpdate=qt,Hn.spotLightShadows.needsUpdate=qt,Hn.rectAreaLights.needsUpdate=qt,Hn.hemisphereLights.needsUpdate=qt),fn&&ht.fog===!0&&Ee.refreshFogUniforms(mi,fn),Ee.refreshMaterialUniforms(mi,ht,be,Be,P.state.transmissionRenderTarget[dt.id]),ia.upload(q,oa(at),mi,he));var Hn,qt;if(ht.isShaderMaterial&&ht.uniformsNeedUpdate===!0&&(ia.upload(q,oa(at),mi,he),ht.uniformsNeedUpdate=!1),ht.isSpriteMaterial&&Dt.setValue(q,"center",ut.center),Dt.setValue(q,"modelViewMatrix",ut.modelViewMatrix),Dt.setValue(q,"normalMatrix",ut.normalMatrix),Dt.setValue(q,"modelMatrix",ut.matrixWorld),ht.isShaderMaterial||ht.isRawShaderMaterial){let Ut=ht.uniformsGroups;for(let ii=0,ss=Ut.length;ii<ss;ii++){let mn=Ut[ii];yt.update(mn,ti),yt.bind(mn,ti)}}return ti}(F,le,ge,Se,me);B.setMaterial(Se,He);let Ze=ge.index,st=1;if(Se.wireframe===!0){if(Ze=De.getWireframeAttribute(ge),Ze===void 0)return;st=2}let ft=ge.drawRange,vt=ge.attributes.position,Je=ft.start*st,xt=(ft.start+ft.count)*st;Fe!==null&&(Je=Math.max(Je,Fe.start*st),xt=Math.min(xt,(Fe.start+Fe.count)*st)),Ze!==null?(Je=Math.max(Je,0),xt=Math.min(xt,Ze.count)):vt!=null&&(Je=Math.max(Je,0),xt=Math.min(xt,vt.count));let zt=xt-Je;if(zt<0||zt===1/0)return;let kt;rt.setup(me,Se,Ye,ge,Ze);let Rt=Qe;if(Ze!==null&&(kt=ye.get(Ze),Rt=Ke,Rt.setIndex(kt)),me.isMesh)Se.wireframe===!0?(B.setLineWidth(Se.wireframeLinewidth*H()),Rt.setMode(q.LINES)):Rt.setMode(q.TRIANGLES);else if(me.isLine){let dt=Se.linewidth;dt===void 0&&(dt=1),B.setLineWidth(dt*H()),me.isLineSegments?Rt.setMode(q.LINES):me.isLineLoop?Rt.setMode(q.LINE_LOOP):Rt.setMode(q.LINE_STRIP)}else me.isPoints?Rt.setMode(q.POINTS):me.isSprite&&Rt.setMode(q.TRIANGLES);if(me.isBatchedMesh)if(me._multiDrawInstances!==null)Ha("WebGLRenderer: renderMultiDrawInstances has been deprecated and will be removed in r184. Append to renderMultiDraw arguments and use indirection."),Rt.renderMultiDrawInstances(me._multiDrawStarts,me._multiDrawCounts,me._multiDrawCount,me._multiDrawInstances);else if(L.get("WEBGL_multi_draw"))Rt.renderMultiDraw(me._multiDrawStarts,me._multiDrawCounts,me._multiDrawCount);else{let dt=me._multiDrawStarts,Pt=me._multiDrawCounts,Xt=me._multiDrawCount,ht=Ze?ye.get(Ze).bytesPerElement:1,ut=j.get(Se).currentProgram.getUniforms();for(let fn=0;fn<Xt;fn++)ut.setValue(q,"_gl_DrawID",fn),Rt.render(dt[fn]/ht,Pt[fn])}else if(me.isInstancedMesh)Rt.renderInstances(Je,zt,me.count);else if(ge.isInstancedBufferGeometry){let dt=ge._maxInstanceCount!==void 0?ge._maxInstanceCount:1/0,Pt=Math.min(ge.instanceCount,dt);Rt.renderInstances(Je,zt,Pt)}else Rt.render(Je,zt)},this.compile=function(F,le,ge=null){ge===null&&(ge=F),P=Le.get(ge),P.init(le),W.push(P),ge.traverseVisible(function(me){me.isLight&&me.layers.test(le.layers)&&(P.pushLight(me),me.castShadow&&P.pushShadow(me))}),F!==ge&&F.traverseVisible(function(me){me.isLight&&me.layers.test(le.layers)&&(P.pushLight(me),me.castShadow&&P.pushShadow(me))}),P.setupLights();let Se=new Set;return F.traverse(function(me){if(!(me.isMesh||me.isPoints||me.isLine||me.isSprite))return;let Fe=me.material;if(Fe)if(Array.isArray(Fe))for(let He=0;He<Fe.length;He++){let Ye=Fe[He];di(Ye,ge,me),Se.add(Ye)}else di(Fe,ge,me),Se.add(Fe)}),P=W.pop(),Se},this.compileAsync=function(F,le,ge=null){let Se=this.compile(F,le,ge);return new Promise(me=>{function Fe(){Se.forEach(function(He){j.get(He).currentProgram.isReady()&&Se.delete(He)}),Se.size!==0?setTimeout(Fe,10):me(F)}L.get("KHR_parallel_shader_compile")!==null?Fe():setTimeout(Fe,10)})};let zn=null;function Ti(){jt.stop()}function aa(){jt.start()}let jt=new nm;function Ht(F,le,ge,Se){if(F.visible===!1)return;if(F.layers.test(le.layers)){if(F.isGroup)ge=F.renderOrder;else if(F.isLOD)F.autoUpdate===!0&&F.update(le);else if(F.isLight)P.pushLight(F),F.castShadow&&P.pushShadow(F);else if(F.isSprite){if(!F.frustumCulled||D.intersectsSprite(F)){Se&&Z.setFromMatrixPosition(F.matrixWorld).applyMatrix4(C);let Fe=xe.update(F),He=F.material;He.visible&&w.push(F,Fe,He,ge,Z.z,null)}}else if((F.isMesh||F.isLine||F.isPoints)&&(!F.frustumCulled||D.intersectsObject(F))){let Fe=xe.update(F),He=F.material;if(Se&&(F.boundingSphere!==void 0?(F.boundingSphere===null&&F.computeBoundingSphere(),Z.copy(F.boundingSphere.center)):(Fe.boundingSphere===null&&Fe.computeBoundingSphere(),Z.copy(Fe.boundingSphere.center)),Z.applyMatrix4(F.matrixWorld).applyMatrix4(C)),Array.isArray(He)){let Ye=Fe.groups;for(let Ze=0,st=Ye.length;Ze<st;Ze++){let ft=Ye[Ze],vt=He[ft.materialIndex];vt&&vt.visible&&w.push(F,Fe,vt,ge,Z.z,ft)}}else He.visible&&w.push(F,Fe,He,ge,Z.z,null)}}let me=F.children;for(let Fe=0,He=me.length;Fe<He;Fe++)Ht(me[Fe],le,ge,Se)}function wo(F,le,ge,Se){let{opaque:me,transmissive:Fe,transparent:He}=F;P.setupLightsView(ge),Q===!0&&$.setGlobalState(z.clippingPlanes,ge),Se&&B.viewport(ue.copy(Se)),me.length>0&&Dn(me,le,ge),Fe.length>0&&Dn(Fe,le,ge),He.length>0&&Dn(He,le,ge),B.buffers.depth.setTest(!0),B.buffers.depth.setMask(!0),B.buffers.color.setMask(!0),B.setPolygonOffset(!1)}function Ao(F,le,ge,Se){if((ge.isScene===!0?ge.overrideMaterial:null)!==null)return;if(P.state.transmissionRenderTarget[Se.id]===void 0){let vt=L.has("EXT_color_buffer_half_float")||L.has("EXT_color_buffer_float");P.state.transmissionRenderTarget[Se.id]=new Yn(1,1,{generateMipmaps:!0,type:vt?Oi:$n,minFilter:Zr,samples:R.samples,stencilBuffer:s,resolveDepthBuffer:!1,resolveStencilBuffer:!1,colorSpace:St.workingColorSpace})}let me=P.state.transmissionRenderTarget[Se.id],Fe=Se.viewport||ue;me.setSize(Fe.z*z.transmissionResolutionScale,Fe.w*z.transmissionResolutionScale);let He=z.getRenderTarget(),Ye=z.getActiveCubeFace(),Ze=z.getActiveMipmapLevel();z.setRenderTarget(me),z.getClearColor(ve),Ce=z.getClearAlpha(),Ce<1&&z.setClearColor(16777215,.5),z.clear(),E&&b.render(ge);let st=z.toneMapping;z.toneMapping=bi;let ft=Se.viewport;if(Se.viewport!==void 0&&(Se.viewport=void 0),P.setupLightsView(Se),Q===!0&&$.setGlobalState(z.clippingPlanes,Se),Dn(F,ge,Se),he.updateMultisampleRenderTarget(me),he.updateRenderTargetMipmap(me),L.has("WEBGL_multisampled_render_to_texture")===!1){let vt=!1;for(let Je=0,xt=le.length;Je<xt;Je++){let zt=le[Je],{object:kt,geometry:Rt,material:dt,group:Pt}=zt;if(dt.side===Ln&&kt.layers.test(Se.layers)){let Xt=dt.side;dt.side=Fn,dt.needsUpdate=!0,ns(kt,ge,Se,Rt,dt,Pt),dt.side=Xt,dt.needsUpdate=!0,vt=!0}}vt===!0&&(he.updateMultisampleRenderTarget(me),he.updateRenderTargetMipmap(me))}z.setRenderTarget(He,Ye,Ze),z.setClearColor(ve,Ce),ft!==void 0&&(Se.viewport=ft),z.toneMapping=st}function Dn(F,le,ge){let Se=le.isScene===!0?le.overrideMaterial:null;for(let me=0,Fe=F.length;me<Fe;me++){let He=F[me],{object:Ye,geometry:Ze,group:st}=He,ft=He.material;ft.allowOverride===!0&&Se!==null&&(ft=Se),Ye.layers.test(ge.layers)&&ns(Ye,le,ge,Ze,ft,st)}}function ns(F,le,ge,Se,me,Fe){F.onBeforeRender(z,le,ge,Se,me,Fe),F.modelViewMatrix.multiplyMatrices(ge.matrixWorldInverse,F.matrixWorld),F.normalMatrix.getNormalMatrix(F.modelViewMatrix),me.onBeforeRender(z,le,ge,Se,F,Fe),me.transparent===!0&&me.side===Ln&&me.forceSinglePass===!1?(me.side=Fn,me.needsUpdate=!0,z.renderBufferDirect(ge,le,Se,me,F,Fe),me.side=Js,me.needsUpdate=!0,z.renderBufferDirect(ge,le,Se,me,F,Fe),me.side=Ln):z.renderBufferDirect(ge,le,Se,me,F,Fe),F.onAfterRender(z,le,ge,Se,me,Fe)}function Ir(F,le,ge){le.isScene!==!0&&(le=G);let Se=j.get(F),me=P.state.lights,Fe=P.state.shadowsArray,He=me.state.version,Ye=ce.getParameters(F,me.state,Fe,le,ge),Ze=ce.getProgramCacheKey(Ye),st=Se.programs;Se.environment=F.isMeshStandardMaterial||F.isMeshLambertMaterial||F.isMeshPhongMaterial?le.environment:null,Se.fog=le.fog;let ft=F.isMeshStandardMaterial||F.isMeshLambertMaterial&&!F.envMap||F.isMeshPhongMaterial&&!F.envMap;Se.envMap=we.get(F.envMap||Se.environment,ft),Se.envMapRotation=Se.environment!==null&&F.envMap===null?le.environmentRotation:F.envMapRotation,st===void 0&&(F.addEventListener("dispose",nr),st=new Map,Se.programs=st);let vt=st.get(Ze);if(vt!==void 0){if(Se.currentProgram===vt&&Se.lightsStateVersion===He)return Un(F,Ye),vt}else Ye.uniforms=ce.getUniforms(F),F.onBeforeCompile(Ye,z),vt=ce.acquireProgram(Ye,Ze),st.set(Ze,vt),Se.uniforms=Ye.uniforms;let Je=Se.uniforms;return(F.isShaderMaterial||F.isRawShaderMaterial)&&F.clipping!==!0||(Je.clippingPlanes=$.uniform),Un(F,Ye),Se.needsLights=function(xt){return xt.isMeshLambertMaterial||xt.isMeshToonMaterial||xt.isMeshPhongMaterial||xt.isMeshStandardMaterial||xt.isShadowMaterial||xt.isShaderMaterial&&xt.lights===!0}(F),Se.lightsStateVersion=He,Se.needsLights&&(Je.ambientLightColor.value=me.state.ambient,Je.lightProbe.value=me.state.probe,Je.directionalLights.value=me.state.directional,Je.directionalLightShadows.value=me.state.directionalShadow,Je.spotLights.value=me.state.spot,Je.spotLightShadows.value=me.state.spotShadow,Je.rectAreaLights.value=me.state.rectArea,Je.ltc_1.value=me.state.rectAreaLTC1,Je.ltc_2.value=me.state.rectAreaLTC2,Je.pointLights.value=me.state.point,Je.pointLightShadows.value=me.state.pointShadow,Je.hemisphereLights.value=me.state.hemi,Je.directionalShadowMatrix.value=me.state.directionalShadowMatrix,Je.spotLightMatrix.value=me.state.spotLightMatrix,Je.spotLightMap.value=me.state.spotLightMap,Je.pointShadowMatrix.value=me.state.pointShadowMatrix),Se.currentProgram=vt,Se.uniformsList=null,vt}function oa(F){if(F.uniformsList===null){let le=F.currentProgram.getUniforms();F.uniformsList=ia.seqWithValue(le.seq,F.uniforms)}return F.uniformsList}function Un(F,le){let ge=j.get(F);ge.outputColorSpace=le.outputColorSpace,ge.batching=le.batching,ge.batchingColor=le.batchingColor,ge.instancing=le.instancing,ge.instancingColor=le.instancingColor,ge.instancingMorph=le.instancingMorph,ge.skinning=le.skinning,ge.morphTargets=le.morphTargets,ge.morphNormals=le.morphNormals,ge.morphColors=le.morphColors,ge.morphTargetsCount=le.morphTargetsCount,ge.numClippingPlanes=le.numClippingPlanes,ge.numIntersection=le.numClipIntersection,ge.vertexAlphas=le.vertexAlphas,ge.vertexTangents=le.vertexTangents,ge.toneMapping=le.toneMapping}jt.setAnimationLoop(function(F){zn&&zn(F)}),typeof self<"u"&&jt.setContext(self),this.setAnimationLoop=function(F){zn=F,tt.setAnimationLoop(F),F===null?jt.stop():jt.start()},tt.addEventListener("sessionstart",Ti),tt.addEventListener("sessionend",aa),this.render=function(F,le){if(le!==void 0&&le.isCamera!==!0)return void ot("WebGLRenderer.render: camera is not an instance of THREE.Camera.");if(se===!0)return;let ge=tt.enabled===!0&&tt.isPresenting===!0,Se=Y!==null&&(re===null||ge)&&Y.begin(z,re);if(F.matrixWorldAutoUpdate===!0&&F.updateMatrixWorld(),le.parent===null&&le.matrixWorldAutoUpdate===!0&&le.updateMatrixWorld(),tt.enabled!==!0||tt.isPresenting!==!0||Y!==null&&Y.isCompositing()!==!1||(tt.cameraAutoUpdate===!0&&tt.updateCamera(le),le=tt.getCamera()),F.isScene===!0&&F.onBeforeRender(z,F,le,re),P=Le.get(F,W.length),P.init(le),W.push(P),C.multiplyMatrices(le.projectionMatrix,le.matrixWorldInverse),D.setFromProjectionMatrix(C,Qi,le.reversedDepth),X=this.localClippingEnabled,Q=$.init(this.clippingPlanes,X),w=Me.get(F,I.length),w.init(),I.push(w),tt.enabled===!0&&tt.isPresenting===!0){let Fe=z.xr.getDepthSensingMesh();Fe!==null&&Ht(Fe,le,-1/0,z.sortObjects)}Ht(F,le,0,z.sortObjects),w.finish(),z.sortObjects===!0&&w.sort(Pe,Ne),E=tt.enabled===!1||tt.isPresenting===!1||tt.hasDepthSensing()===!1,E&&b.addToRenderList(w,F),this.info.render.frame++,Q===!0&&$.beginShadows();let me=P.state.shadowsArray;if(Ae.render(me,F,le),Q===!0&&$.endShadows(),this.info.autoReset===!0&&this.info.reset(),(Se&&Y.hasRenderPass())===!1){let Fe=w.opaque,He=w.transmissive;if(P.setupLights(),le.isArrayCamera){let Ye=le.cameras;if(He.length>0)for(let Ze=0,st=Ye.length;Ze<st;Ze++)Ao(Fe,He,F,Ye[Ze]);E&&b.render(F);for(let Ze=0,st=Ye.length;Ze<st;Ze++){let ft=Ye[Ze];wo(w,F,ft,ft.viewport)}}else He.length>0&&Ao(Fe,He,F,le),E&&b.render(F),wo(w,F,le)}re!==null&&ee===0&&(he.updateMultisampleRenderTarget(re),he.updateRenderTargetMipmap(re)),Se&&Y.end(z),F.isScene===!0&&F.onAfterRender(z,F,le),rt.resetDefaultState(),ie=-1,oe=null,W.pop(),W.length>0?(P=W[W.length-1],Q===!0&&$.setGlobalState(z.clippingPlanes,P.state.camera)):P=null,I.pop(),w=I.length>0?I[I.length-1]:null},this.getActiveCubeFace=function(){return ae},this.getActiveMipmapLevel=function(){return ee},this.getRenderTarget=function(){return re},this.setRenderTargetTextures=function(F,le,ge){let Se=j.get(F);Se.__autoAllocateDepthBuffer=F.resolveDepthBuffer===!1,Se.__autoAllocateDepthBuffer===!1&&(Se.__useRenderToTexture=!1),j.get(F.texture).__webglTexture=le,j.get(F.depthTexture).__webglTexture=Se.__autoAllocateDepthBuffer?void 0:ge,Se.__hasExternalTextures=!0},this.setRenderTargetFramebuffer=function(F,le){let ge=j.get(F);ge.__webglFramebuffer=le,ge.__useDefaultFramebuffer=le===void 0};let la=q.createFramebuffer();this.setRenderTarget=function(F,le=0,ge=0){re=F,ae=le,ee=ge;let Se=null,me=!1,Fe=!1;if(F){let He=j.get(F);if(He.__useDefaultFramebuffer!==void 0)return B.bindFramebuffer(q.FRAMEBUFFER,He.__webglFramebuffer),ue.copy(F.viewport),K.copy(F.scissor),fe=F.scissorTest,B.viewport(ue),B.scissor(K),B.setScissorTest(fe),void(ie=-1);if(He.__webglFramebuffer===void 0)he.setupRenderTarget(F);else if(He.__hasExternalTextures)he.rebindTextures(F,j.get(F.texture).__webglTexture,j.get(F.depthTexture).__webglTexture);else if(F.depthBuffer){let st=F.depthTexture;if(He.__boundDepthTexture!==st){if(st!==null&&j.has(st)&&(F.width!==st.image.width||F.height!==st.image.height))throw new Error("WebGLRenderTarget: Attached DepthTexture is initialized to the incorrect size.");he.setupDepthRenderbuffer(F)}}let Ye=F.texture;(Ye.isData3DTexture||Ye.isDataArrayTexture||Ye.isCompressedArrayTexture)&&(Fe=!0);let Ze=j.get(F).__webglFramebuffer;F.isWebGLCubeRenderTarget?(Se=Array.isArray(Ze[le])?Ze[le][ge]:Ze[le],me=!0):Se=F.samples>0&&he.useMultisampledRTT(F)===!1?j.get(F).__webglMultisampledFramebuffer:Array.isArray(Ze)?Ze[ge]:Ze,ue.copy(F.viewport),K.copy(F.scissor),fe=F.scissorTest}else ue.copy(Xe).multiplyScalar(be).floor(),K.copy(Ve).multiplyScalar(be).floor(),fe=N;if(ge!==0&&(Se=la),B.bindFramebuffer(q.FRAMEBUFFER,Se)&&B.drawBuffers(F,Se),B.viewport(ue),B.scissor(K),B.setScissorTest(fe),me){let He=j.get(F.texture);q.framebufferTexture2D(q.FRAMEBUFFER,q.COLOR_ATTACHMENT0,q.TEXTURE_CUBE_MAP_POSITIVE_X+le,He.__webglTexture,ge)}else if(Fe){let He=le;for(let Ye=0;Ye<F.textures.length;Ye++){let Ze=j.get(F.textures[Ye]);q.framebufferTextureLayer(q.FRAMEBUFFER,q.COLOR_ATTACHMENT0+Ye,Ze.__webglTexture,ge,He)}}else if(F!==null&&ge!==0){let He=j.get(F.texture);q.framebufferTexture2D(q.FRAMEBUFFER,q.COLOR_ATTACHMENT0,q.TEXTURE_2D,He.__webglTexture,ge)}ie=-1},this.readRenderTargetPixels=function(F,le,ge,Se,me,Fe,He,Ye=0){if(!F||!F.isWebGLRenderTarget)return void ot("WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let Ze=j.get(F).__webglFramebuffer;if(F.isWebGLCubeRenderTarget&&He!==void 0&&(Ze=Ze[He]),Ze){B.bindFramebuffer(q.FRAMEBUFFER,Ze);try{let st=F.textures[Ye],ft=st.format,vt=st.type;if(F.textures.length>1&&q.readBuffer(q.COLOR_ATTACHMENT0+Ye),!R.textureFormatReadable(ft))return void ot("WebGLRenderer.readRenderTargetPixels: renderTarget is not in RGBA or implementation defined format.");if(!R.textureTypeReadable(vt))return void ot("WebGLRenderer.readRenderTargetPixels: renderTarget is not in UnsignedByteType or implementation defined type.");le>=0&&le<=F.width-Se&&ge>=0&&ge<=F.height-me&&q.readPixels(le,ge,Se,me,ze.convert(ft),ze.convert(vt),Fe)}finally{let st=re!==null?j.get(re).__webglFramebuffer:null;B.bindFramebuffer(q.FRAMEBUFFER,st)}}},this.readRenderTargetPixelsAsync=async function(F,le,ge,Se,me,Fe,He,Ye=0){if(!F||!F.isWebGLRenderTarget)throw new Error("THREE.WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let Ze=j.get(F).__webglFramebuffer;if(F.isWebGLCubeRenderTarget&&He!==void 0&&(Ze=Ze[He]),Ze){if(le>=0&&le<=F.width-Se&&ge>=0&&ge<=F.height-me){B.bindFramebuffer(q.FRAMEBUFFER,Ze);let st=F.textures[Ye],ft=st.format,vt=st.type;if(F.textures.length>1&&q.readBuffer(q.COLOR_ATTACHMENT0+Ye),!R.textureFormatReadable(ft))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in RGBA or implementation defined format.");if(!R.textureTypeReadable(vt))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in UnsignedByteType or implementation defined type.");let Je=q.createBuffer();q.bindBuffer(q.PIXEL_PACK_BUFFER,Je),q.bufferData(q.PIXEL_PACK_BUFFER,Fe.byteLength,q.STREAM_READ),q.readPixels(le,ge,Se,me,ze.convert(ft),ze.convert(vt),0);let xt=re!==null?j.get(re).__webglFramebuffer:null;B.bindFramebuffer(q.FRAMEBUFFER,xt);let zt=q.fenceSync(q.SYNC_GPU_COMMANDS_COMPLETE,0);return q.flush(),await wf(q,zt,4),q.bindBuffer(q.PIXEL_PACK_BUFFER,Je),q.getBufferSubData(q.PIXEL_PACK_BUFFER,0,Fe),q.deleteBuffer(Je),q.deleteSync(zt),Fe}throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: requested read bounds are out of range.")}},this.copyFramebufferToTexture=function(F,le=null,ge=0){let Se=Math.pow(2,-ge),me=Math.floor(F.image.width*Se),Fe=Math.floor(F.image.height*Se),He=le!==null?le.x:0,Ye=le!==null?le.y:0;he.setTexture2D(F,0),q.copyTexSubImage2D(q.TEXTURE_2D,ge,0,0,He,Ye,me,Fe),B.unbindTexture()};let ca=q.createFramebuffer(),ha=q.createFramebuffer();this.copyTextureToTexture=function(F,le,ge=null,Se=null,me=0,Fe=0){let He,Ye,Ze,st,ft,vt,Je,xt,zt,kt=F.isCompressedTexture?F.mipmaps[Fe]:F.image;if(ge!==null)He=ge.max.x-ge.min.x,Ye=ge.max.y-ge.min.y,Ze=ge.isBox3?ge.max.z-ge.min.z:1,st=ge.min.x,ft=ge.min.y,vt=ge.isBox3?ge.min.z:0;else{let Nn=Math.pow(2,-me);He=Math.floor(kt.width*Nn),Ye=Math.floor(kt.height*Nn),Ze=F.isDataArrayTexture?kt.depth:F.isData3DTexture?Math.floor(kt.depth*Nn):1,st=0,ft=0,vt=0}Se!==null?(Je=Se.x,xt=Se.y,zt=Se.z):(Je=0,xt=0,zt=0);let Rt=ze.convert(le.format),dt=ze.convert(le.type),Pt;le.isData3DTexture?(he.setTexture3D(le,0),Pt=q.TEXTURE_3D):le.isDataArrayTexture||le.isCompressedArrayTexture?(he.setTexture2DArray(le,0),Pt=q.TEXTURE_2D_ARRAY):(he.setTexture2D(le,0),Pt=q.TEXTURE_2D),q.pixelStorei(q.UNPACK_FLIP_Y_WEBGL,le.flipY),q.pixelStorei(q.UNPACK_PREMULTIPLY_ALPHA_WEBGL,le.premultiplyAlpha),q.pixelStorei(q.UNPACK_ALIGNMENT,le.unpackAlignment);let Xt=q.getParameter(q.UNPACK_ROW_LENGTH),ht=q.getParameter(q.UNPACK_IMAGE_HEIGHT),ut=q.getParameter(q.UNPACK_SKIP_PIXELS),fn=q.getParameter(q.UNPACK_SKIP_ROWS),Lr=q.getParameter(q.UNPACK_SKIP_IMAGES);q.pixelStorei(q.UNPACK_ROW_LENGTH,kt.width),q.pixelStorei(q.UNPACK_IMAGE_HEIGHT,kt.height),q.pixelStorei(q.UNPACK_SKIP_PIXELS,st),q.pixelStorei(q.UNPACK_SKIP_ROWS,ft),q.pixelStorei(q.UNPACK_SKIP_IMAGES,vt);let ir=F.isDataArrayTexture||F.isData3DTexture,rr=le.isDataArrayTexture||le.isData3DTexture;if(F.isDepthTexture){let Nn=j.get(F),Ei=j.get(le),kn=j.get(Nn.__renderTarget),zi=j.get(Ei.__renderTarget);B.bindFramebuffer(q.READ_FRAMEBUFFER,kn.__webglFramebuffer),B.bindFramebuffer(q.DRAW_FRAMEBUFFER,zi.__webglFramebuffer);for(let ei=0;ei<Ze;ei++)ir&&(q.framebufferTextureLayer(q.READ_FRAMEBUFFER,q.COLOR_ATTACHMENT0,j.get(F).__webglTexture,me,vt+ei),q.framebufferTextureLayer(q.DRAW_FRAMEBUFFER,q.COLOR_ATTACHMENT0,j.get(le).__webglTexture,Fe,zt+ei)),q.blitFramebuffer(st,ft,He,Ye,Je,xt,He,Ye,q.DEPTH_BUFFER_BIT,q.NEAREST);B.bindFramebuffer(q.READ_FRAMEBUFFER,null),B.bindFramebuffer(q.DRAW_FRAMEBUFFER,null)}else if(me!==0||F.isRenderTargetTexture||j.has(F)){let Nn=j.get(F),Ei=j.get(le);B.bindFramebuffer(q.READ_FRAMEBUFFER,ca),B.bindFramebuffer(q.DRAW_FRAMEBUFFER,ha);for(let kn=0;kn<Ze;kn++)ir?q.framebufferTextureLayer(q.READ_FRAMEBUFFER,q.COLOR_ATTACHMENT0,Nn.__webglTexture,me,vt+kn):q.framebufferTexture2D(q.READ_FRAMEBUFFER,q.COLOR_ATTACHMENT0,q.TEXTURE_2D,Nn.__webglTexture,me),rr?q.framebufferTextureLayer(q.DRAW_FRAMEBUFFER,q.COLOR_ATTACHMENT0,Ei.__webglTexture,Fe,zt+kn):q.framebufferTexture2D(q.DRAW_FRAMEBUFFER,q.COLOR_ATTACHMENT0,q.TEXTURE_2D,Ei.__webglTexture,Fe),me!==0?q.blitFramebuffer(st,ft,He,Ye,Je,xt,He,Ye,q.COLOR_BUFFER_BIT,q.NEAREST):rr?q.copyTexSubImage3D(Pt,Fe,Je,xt,zt+kn,st,ft,He,Ye):q.copyTexSubImage2D(Pt,Fe,Je,xt,st,ft,He,Ye);B.bindFramebuffer(q.READ_FRAMEBUFFER,null),B.bindFramebuffer(q.DRAW_FRAMEBUFFER,null)}else rr?F.isDataTexture||F.isData3DTexture?q.texSubImage3D(Pt,Fe,Je,xt,zt,He,Ye,Ze,Rt,dt,kt.data):le.isCompressedArrayTexture?q.compressedTexSubImage3D(Pt,Fe,Je,xt,zt,He,Ye,Ze,Rt,kt.data):q.texSubImage3D(Pt,Fe,Je,xt,zt,He,Ye,Ze,Rt,dt,kt):F.isDataTexture?q.texSubImage2D(q.TEXTURE_2D,Fe,Je,xt,He,Ye,Rt,dt,kt.data):F.isCompressedTexture?q.compressedTexSubImage2D(q.TEXTURE_2D,Fe,Je,xt,kt.width,kt.height,Rt,kt.data):q.texSubImage2D(q.TEXTURE_2D,Fe,Je,xt,He,Ye,Rt,dt,kt);q.pixelStorei(q.UNPACK_ROW_LENGTH,Xt),q.pixelStorei(q.UNPACK_IMAGE_HEIGHT,ht),q.pixelStorei(q.UNPACK_SKIP_PIXELS,ut),q.pixelStorei(q.UNPACK_SKIP_ROWS,fn),q.pixelStorei(q.UNPACK_SKIP_IMAGES,Lr),Fe===0&&le.generateMipmaps&&q.generateMipmap(Pt),B.unbindTexture()},this.initRenderTarget=function(F){j.get(F).__webglFramebuffer===void 0&&he.setupRenderTarget(F)},this.initTexture=function(F){F.isCubeTexture?he.setTextureCube(F,0):F.isData3DTexture?he.setTexture3D(F,0):F.isDataArrayTexture||F.isCompressedArrayTexture?he.setTexture2DArray(F,0):he.setTexture2D(F,0),B.unbindTexture()},this.resetState=function(){ae=0,ee=0,re=null,B.reset(),rt.reset()},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}get coordinateSystem(){return Qi}get outputColorSpace(){return this._outputColorSpace}set outputColorSpace(e){this._outputColorSpace=e;let t=this.getContext();t.drawingBufferColorSpace=St._getDrawingBufferColorSpace(e),t.unpackColorSpace=St._getUnpackColorSpace()}};var om={type:"change"},Sd={type:"start"},cm={type:"end"},Gc=new Ui,lm=new ln,r1=Math.cos(70*ct.DEG2RAD),rn=new U,Bn=2*Math.PI,Lt={NONE:-1,ROTATE:0,DOLLY:1,PAN:2,TOUCH_ROTATE:3,TOUCH_PAN:4,TOUCH_DOLLY_PAN:5,TOUCH_DOLLY_ROTATE:6},bd=1e-6,Vc=class extends mo{constructor(e,t=null){super(e,t),this.state=Lt.NONE,this.target=new U,this.cursor=new U,this.minDistance=0,this.maxDistance=1/0,this.minZoom=0,this.maxZoom=1/0,this.minTargetRadius=0,this.maxTargetRadius=1/0,this.minPolarAngle=0,this.maxPolarAngle=Math.PI,this.minAzimuthAngle=-1/0,this.maxAzimuthAngle=1/0,this.enableDamping=!1,this.dampingFactor=.05,this.enableZoom=!0,this.zoomSpeed=1,this.enableRotate=!0,this.rotateSpeed=1,this.keyRotateSpeed=1,this.enablePan=!0,this.panSpeed=1,this.screenSpacePanning=!0,this.keyPanSpeed=7,this.zoomToCursor=!1,this.autoRotate=!1,this.autoRotateSpeed=2,this.keys={LEFT:"ArrowLeft",UP:"ArrowUp",RIGHT:"ArrowRight",BOTTOM:"ArrowDown"},this.mouseButtons={LEFT:wr.ROTATE,MIDDLE:wr.DOLLY,RIGHT:wr.PAN},this.touches={ONE:Ar.ROTATE,TWO:Ar.DOLLY_PAN},this.target0=this.target.clone(),this.position0=this.object.position.clone(),this.zoom0=this.object.zoom,this._cursorStyle="auto",this._domElementKeyEvents=null,this._lastPosition=new U,this._lastQuaternion=new Wt,this._lastTargetPosition=new U,this._quat=new Wt().setFromUnitVectors(e.up,new U(0,1,0)),this._quatInverse=this._quat.clone().invert(),this._spherical=new Ys,this._sphericalDelta=new Ys,this._scale=1,this._panOffset=new U,this._rotateStart=new Re,this._rotateEnd=new Re,this._rotateDelta=new Re,this._panStart=new Re,this._panEnd=new Re,this._panDelta=new Re,this._dollyStart=new Re,this._dollyEnd=new Re,this._dollyDelta=new Re,this._dollyDirection=new U,this._mouse=new Re,this._performCursorZoom=!1,this._pointers=[],this._pointerPositions={},this._controlActive=!1,this._onPointerMove=a1.bind(this),this._onPointerDown=s1.bind(this),this._onPointerUp=o1.bind(this),this._onContextMenu=f1.bind(this),this._onMouseWheel=h1.bind(this),this._onKeyDown=u1.bind(this),this._onTouchStart=d1.bind(this),this._onTouchMove=p1.bind(this),this._onMouseDown=l1.bind(this),this._onMouseMove=c1.bind(this),this._interceptControlDown=m1.bind(this),this._interceptControlUp=g1.bind(this),this.domElement!==null&&this.connect(this.domElement),this.update()}set cursorStyle(e){this._cursorStyle=e,e==="grab"?this.domElement.style.cursor="grab":this.domElement.style.cursor="auto"}get cursorStyle(){return this._cursorStyle}connect(e){super.connect(e),this.domElement.addEventListener("pointerdown",this._onPointerDown),this.domElement.addEventListener("pointercancel",this._onPointerUp),this.domElement.addEventListener("contextmenu",this._onContextMenu),this.domElement.addEventListener("wheel",this._onMouseWheel,{passive:!1}),this.domElement.getRootNode().addEventListener("keydown",this._interceptControlDown,{passive:!0,capture:!0}),this.domElement.style.touchAction="none"}disconnect(){this.domElement.removeEventListener("pointerdown",this._onPointerDown),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.domElement.removeEventListener("pointercancel",this._onPointerUp),this.domElement.removeEventListener("wheel",this._onMouseWheel),this.domElement.removeEventListener("contextmenu",this._onContextMenu),this.stopListenToKeyEvents(),this.domElement.getRootNode().removeEventListener("keydown",this._interceptControlDown,{capture:!0}),this.domElement.style.touchAction="auto"}dispose(){this.disconnect()}getPolarAngle(){return this._spherical.phi}getAzimuthalAngle(){return this._spherical.theta}getDistance(){return this.object.position.distanceTo(this.target)}listenToKeyEvents(e){e.addEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=e}stopListenToKeyEvents(){this._domElementKeyEvents!==null&&(this._domElementKeyEvents.removeEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=null)}saveState(){this.target0.copy(this.target),this.position0.copy(this.object.position),this.zoom0=this.object.zoom}reset(){this.target.copy(this.target0),this.object.position.copy(this.position0),this.object.zoom=this.zoom0,this.object.updateProjectionMatrix(),this.dispatchEvent(om),this.update(),this.state=Lt.NONE}pan(e,t){this._pan(e,t),this.update()}dollyIn(e){this._dollyIn(e),this.update()}dollyOut(e){this._dollyOut(e),this.update()}rotateLeft(e){this._rotateLeft(e),this.update()}rotateUp(e){this._rotateUp(e),this.update()}update(e=null){let t=this.object.position;rn.copy(t).sub(this.target),rn.applyQuaternion(this._quat),this._spherical.setFromVector3(rn),this.autoRotate&&this.state===Lt.NONE&&this._rotateLeft(this._getAutoRotationAngle(e)),this.enableDamping?(this._spherical.theta+=this._sphericalDelta.theta*this.dampingFactor,this._spherical.phi+=this._sphericalDelta.phi*this.dampingFactor):(this._spherical.theta+=this._sphericalDelta.theta,this._spherical.phi+=this._sphericalDelta.phi);let n=this.minAzimuthAngle,i=this.maxAzimuthAngle;isFinite(n)&&isFinite(i)&&(n<-Math.PI?n+=Bn:n>Math.PI&&(n-=Bn),i<-Math.PI?i+=Bn:i>Math.PI&&(i-=Bn),n<=i?this._spherical.theta=Math.max(n,Math.min(i,this._spherical.theta)):this._spherical.theta=this._spherical.theta>(n+i)/2?Math.max(n,this._spherical.theta):Math.min(i,this._spherical.theta)),this._spherical.phi=Math.max(this.minPolarAngle,Math.min(this.maxPolarAngle,this._spherical.phi)),this._spherical.makeSafe(),this.enableDamping===!0?this.target.addScaledVector(this._panOffset,this.dampingFactor):this.target.add(this._panOffset),this.target.sub(this.cursor),this.target.clampLength(this.minTargetRadius,this.maxTargetRadius),this.target.add(this.cursor);let s=!1;if(this.zoomToCursor&&this._performCursorZoom||this.object.isOrthographicCamera)this._spherical.radius=this._clampDistance(this._spherical.radius);else{let a=this._spherical.radius;this._spherical.radius=this._clampDistance(this._spherical.radius*this._scale),s=a!=this._spherical.radius}if(rn.setFromSpherical(this._spherical),rn.applyQuaternion(this._quatInverse),t.copy(this.target).add(rn),this.object.lookAt(this.target),this.enableDamping===!0?(this._sphericalDelta.theta*=1-this.dampingFactor,this._sphericalDelta.phi*=1-this.dampingFactor,this._panOffset.multiplyScalar(1-this.dampingFactor)):(this._sphericalDelta.set(0,0,0),this._panOffset.set(0,0,0)),this.zoomToCursor&&this._performCursorZoom){let a=null;if(this.object.isPerspectiveCamera){let o=rn.length();a=this._clampDistance(o*this._scale);let c=o-a;this.object.position.addScaledVector(this._dollyDirection,c),this.object.updateMatrixWorld(),s=!!c}else if(this.object.isOrthographicCamera){let o=new U(this._mouse.x,this._mouse.y,0);o.unproject(this.object);let c=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),this.object.updateProjectionMatrix(),s=c!==this.object.zoom;let l=new U(this._mouse.x,this._mouse.y,0);l.unproject(this.object),this.object.position.sub(l).add(o),this.object.updateMatrixWorld(),a=rn.length()}else console.warn("WARNING: OrbitControls.js encountered an unknown camera type - zoom to cursor disabled."),this.zoomToCursor=!1;a!==null&&(this.screenSpacePanning?this.target.set(0,0,-1).transformDirection(this.object.matrix).multiplyScalar(a).add(this.object.position):(Gc.origin.copy(this.object.position),Gc.direction.set(0,0,-1).transformDirection(this.object.matrix),Math.abs(this.object.up.dot(Gc.direction))<r1?this.object.lookAt(this.target):(lm.setFromNormalAndCoplanarPoint(this.object.up,this.target),Gc.intersectPlane(lm,this.target))))}else if(this.object.isOrthographicCamera){let a=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),a!==this.object.zoom&&(this.object.updateProjectionMatrix(),s=!0)}return this._scale=1,this._performCursorZoom=!1,s||this._lastPosition.distanceToSquared(this.object.position)>bd||8*(1-this._lastQuaternion.dot(this.object.quaternion))>bd||this._lastTargetPosition.distanceToSquared(this.target)>bd?(this.dispatchEvent(om),this._lastPosition.copy(this.object.position),this._lastQuaternion.copy(this.object.quaternion),this._lastTargetPosition.copy(this.target),!0):!1}_getAutoRotationAngle(e){return e!==null?Bn/60*this.autoRotateSpeed*e:Bn/60/60*this.autoRotateSpeed}_getZoomScale(e){let t=Math.abs(e*.01);return Math.pow(.95,this.zoomSpeed*t)}_rotateLeft(e){this._sphericalDelta.theta-=e}_rotateUp(e){this._sphericalDelta.phi-=e}_panLeft(e,t){rn.setFromMatrixColumn(t,0),rn.multiplyScalar(-e),this._panOffset.add(rn)}_panUp(e,t){this.screenSpacePanning===!0?rn.setFromMatrixColumn(t,1):(rn.setFromMatrixColumn(t,0),rn.crossVectors(this.object.up,rn)),rn.multiplyScalar(e),this._panOffset.add(rn)}_pan(e,t){let n=this.domElement;if(this.object.isPerspectiveCamera){let i=this.object.position;rn.copy(i).sub(this.target);let s=rn.length();s*=Math.tan(this.object.fov/2*Math.PI/180),this._panLeft(2*e*s/n.clientHeight,this.object.matrix),this._panUp(2*t*s/n.clientHeight,this.object.matrix)}else this.object.isOrthographicCamera?(this._panLeft(e*(this.object.right-this.object.left)/this.object.zoom/n.clientWidth,this.object.matrix),this._panUp(t*(this.object.top-this.object.bottom)/this.object.zoom/n.clientHeight,this.object.matrix)):(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - pan disabled."),this.enablePan=!1)}_dollyOut(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale/=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_dollyIn(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale*=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_updateZoomParameters(e,t){if(!this.zoomToCursor)return;this._performCursorZoom=!0;let n=this.domElement.getBoundingClientRect(),i=e-n.left,s=t-n.top,a=n.width,o=n.height;this._mouse.x=i/a*2-1,this._mouse.y=-(s/o)*2+1,this._dollyDirection.set(this._mouse.x,this._mouse.y,1).unproject(this.object).sub(this.object.position).normalize()}_clampDistance(e){return Math.max(this.minDistance,Math.min(this.maxDistance,e))}_handleMouseDownRotate(e){this._rotateStart.set(e.clientX,e.clientY)}_handleMouseDownDolly(e){this._updateZoomParameters(e.clientX,e.clientX),this._dollyStart.set(e.clientX,e.clientY)}_handleMouseDownPan(e){this._panStart.set(e.clientX,e.clientY)}_handleMouseMoveRotate(e){this._rotateEnd.set(e.clientX,e.clientY),this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(Bn*this._rotateDelta.x/t.clientHeight),this._rotateUp(Bn*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd),this.update()}_handleMouseMoveDolly(e){this._dollyEnd.set(e.clientX,e.clientY),this._dollyDelta.subVectors(this._dollyEnd,this._dollyStart),this._dollyDelta.y>0?this._dollyOut(this._getZoomScale(this._dollyDelta.y)):this._dollyDelta.y<0&&this._dollyIn(this._getZoomScale(this._dollyDelta.y)),this._dollyStart.copy(this._dollyEnd),this.update()}_handleMouseMovePan(e){this._panEnd.set(e.clientX,e.clientY),this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd),this.update()}_handleMouseWheel(e){this._updateZoomParameters(e.clientX,e.clientY),e.deltaY<0?this._dollyIn(this._getZoomScale(e.deltaY)):e.deltaY>0&&this._dollyOut(this._getZoomScale(e.deltaY)),this.update()}_handleKeyDown(e){let t=!1;switch(e.code){case this.keys.UP:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(Bn*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,this.keyPanSpeed),t=!0;break;case this.keys.BOTTOM:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(-Bn*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,-this.keyPanSpeed),t=!0;break;case this.keys.LEFT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(Bn*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(this.keyPanSpeed,0),t=!0;break;case this.keys.RIGHT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(-Bn*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(-this.keyPanSpeed,0),t=!0;break}t&&(e.preventDefault(),this.update())}_handleTouchStartRotate(e){if(this._pointers.length===1)this._rotateStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._rotateStart.set(n,i)}}_handleTouchStartPan(e){if(this._pointers.length===1)this._panStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panStart.set(n,i)}}_handleTouchStartDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyStart.set(0,s)}_handleTouchStartDollyPan(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enablePan&&this._handleTouchStartPan(e)}_handleTouchStartDollyRotate(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enableRotate&&this._handleTouchStartRotate(e)}_handleTouchMoveRotate(e){if(this._pointers.length==1)this._rotateEnd.set(e.pageX,e.pageY);else{let n=this._getSecondPointerPosition(e),i=.5*(e.pageX+n.x),s=.5*(e.pageY+n.y);this._rotateEnd.set(i,s)}this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(Bn*this._rotateDelta.x/t.clientHeight),this._rotateUp(Bn*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd)}_handleTouchMovePan(e){if(this._pointers.length===1)this._panEnd.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panEnd.set(n,i)}this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd)}_handleTouchMoveDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyEnd.set(0,s),this._dollyDelta.set(0,Math.pow(this._dollyEnd.y/this._dollyStart.y,this.zoomSpeed)),this._dollyOut(this._dollyDelta.y),this._dollyStart.copy(this._dollyEnd);let a=(e.pageX+t.x)*.5,o=(e.pageY+t.y)*.5;this._updateZoomParameters(a,o)}_handleTouchMoveDollyPan(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enablePan&&this._handleTouchMovePan(e)}_handleTouchMoveDollyRotate(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enableRotate&&this._handleTouchMoveRotate(e)}_addPointer(e){this._pointers.push(e.pointerId)}_removePointer(e){delete this._pointerPositions[e.pointerId];for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId){this._pointers.splice(t,1);return}}_isTrackingPointer(e){for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId)return!0;return!1}_trackPointer(e){let t=this._pointerPositions[e.pointerId];t===void 0&&(t=new Re,this._pointerPositions[e.pointerId]=t),t.set(e.pageX,e.pageY)}_getSecondPointerPosition(e){let t=e.pointerId===this._pointers[0]?this._pointers[1]:this._pointers[0];return this._pointerPositions[t]}_customWheelEvent(e){let t=e.deltaMode,n={clientX:e.clientX,clientY:e.clientY,deltaY:e.deltaY};switch(t){case 1:n.deltaY*=16;break;case 2:n.deltaY*=100;break}return e.ctrlKey&&!this._controlActive&&(n.deltaY*=10),n}};function s1(r){this.enabled!==!1&&(this._pointers.length===0&&(this.domElement.setPointerCapture(r.pointerId),this.domElement.ownerDocument.addEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.addEventListener("pointerup",this._onPointerUp)),!this._isTrackingPointer(r)&&(this._addPointer(r),r.pointerType==="touch"?this._onTouchStart(r):this._onMouseDown(r),this._cursorStyle==="grab"&&(this.domElement.style.cursor="grabbing")))}function a1(r){this.enabled!==!1&&(r.pointerType==="touch"?this._onTouchMove(r):this._onMouseMove(r))}function o1(r){switch(this._removePointer(r),this._pointers.length){case 0:this.domElement.releasePointerCapture(r.pointerId),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.dispatchEvent(cm),this.state=Lt.NONE,this._cursorStyle==="grab"&&(this.domElement.style.cursor="grab");break;case 1:let e=this._pointers[0],t=this._pointerPositions[e];this._onTouchStart({pointerId:e,pageX:t.x,pageY:t.y});break}}function l1(r){let e;switch(r.button){case 0:e=this.mouseButtons.LEFT;break;case 1:e=this.mouseButtons.MIDDLE;break;case 2:e=this.mouseButtons.RIGHT;break;default:e=-1}switch(e){case wr.DOLLY:if(this.enableZoom===!1)return;this._handleMouseDownDolly(r),this.state=Lt.DOLLY;break;case wr.ROTATE:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=Lt.PAN}else{if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=Lt.ROTATE}break;case wr.PAN:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=Lt.ROTATE}else{if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=Lt.PAN}break;default:this.state=Lt.NONE}this.state!==Lt.NONE&&this.dispatchEvent(Sd)}function c1(r){switch(this.state){case Lt.ROTATE:if(this.enableRotate===!1)return;this._handleMouseMoveRotate(r);break;case Lt.DOLLY:if(this.enableZoom===!1)return;this._handleMouseMoveDolly(r);break;case Lt.PAN:if(this.enablePan===!1)return;this._handleMouseMovePan(r);break}}function h1(r){this.enabled===!1||this.enableZoom===!1||this.state!==Lt.NONE||(r.preventDefault(),this.dispatchEvent(Sd),this._handleMouseWheel(this._customWheelEvent(r)),this.dispatchEvent(cm))}function u1(r){this.enabled!==!1&&this._handleKeyDown(r)}function d1(r){switch(this._trackPointer(r),this._pointers.length){case 1:switch(this.touches.ONE){case Ar.ROTATE:if(this.enableRotate===!1)return;this._handleTouchStartRotate(r),this.state=Lt.TOUCH_ROTATE;break;case Ar.PAN:if(this.enablePan===!1)return;this._handleTouchStartPan(r),this.state=Lt.TOUCH_PAN;break;default:this.state=Lt.NONE}break;case 2:switch(this.touches.TWO){case Ar.DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchStartDollyPan(r),this.state=Lt.TOUCH_DOLLY_PAN;break;case Ar.DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchStartDollyRotate(r),this.state=Lt.TOUCH_DOLLY_ROTATE;break;default:this.state=Lt.NONE}break;default:this.state=Lt.NONE}this.state!==Lt.NONE&&this.dispatchEvent(Sd)}function p1(r){switch(this._trackPointer(r),this.state){case Lt.TOUCH_ROTATE:if(this.enableRotate===!1)return;this._handleTouchMoveRotate(r),this.update();break;case Lt.TOUCH_PAN:if(this.enablePan===!1)return;this._handleTouchMovePan(r),this.update();break;case Lt.TOUCH_DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchMoveDollyPan(r),this.update();break;case Lt.TOUCH_DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchMoveDollyRotate(r),this.update();break;default:this.state=Lt.NONE}}function f1(r){this.enabled!==!1&&r.preventDefault()}function m1(r){r.key==="Control"&&(this._controlActive=!0,this.domElement.getRootNode().addEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}function g1(r){r.key==="Control"&&(this._controlActive=!1,this.domElement.getRootNode().removeEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}var Rr=ct.clamp,Wc=(r,e,t)=>ct.smoothstep(t,r,e),hm=(r,e,t=.35,n=.6)=>Wc(0,t,r)*(1-Wc(e-n,e,r));function um(r,e){let t=new dn(1,1,1),n=[],i=[],s=(L,R,B)=>new ke(L).lerp(new ke(R),B),a=L=>{let R=new pn({color:L,roughness:.86});return n.push(R),R},o=a(e.skin),c=a(s(e.skin,"#d97778",.28)),l=a(e.hair),d=a(s(e.hair,"#e6c49a",.17)),p=a(e.top),f=a(s(e.top,"#263941",.2)),m=a(e.bottom),v=a(s(e.bottom,"#e9dfcf",.14)),g=a("#30323b"),u=a("#302a30"),y=a("#fff9e9");function x(L,R,B,O){let j=new wt(t,O);return j.position.set(...R),j.scale.set(...B),j.castShadow=!0,j.receiveShadow=!0,j.userData.station="resident",L.add(j),i.push(j),j}function T(L,R,B){let O=new Zt;return O.name=R,O.position.set(...B),L.add(O),O}let w=T(r,"hips",[0,.76,0]);x(w,[0,.065,0],[.4,.19,.28],m);let P=T(w,"chest",[0,.12,0]);x(P,[0,.22,0],[.44,.43,.3],p),x(P,[0,.4,-.005],[.39,.1,.28],p),x(P,[0,.025,.002],[.46,.07,.32],f),x(P,[0,.45,.018],[.19,.08,.21],y),x(P,[0,.49,0],[.15,.1,.17],o),x(P,[.115,.255,.157],[.11,.1,.018],f),x(P,[.115,.3,.171],[.12,.022,.025],y);let I=T(P,"head",[0,.58,0]);x(I,[0,.11,0],[.55,.5,.46],o),x(I,[0,.105,.015],[.61,.36,.46],o),x(I,[0,-.15,.015],[.43,.075,.4],o),x(I,[0,.375,-.025],[.62,.1,.51],l),x(I,[-.025,.443,-.04],[.46,.06,.4],l),x(I,[0,.16,-.234],[.59,.4,.1],l);let W=[],Y=[],z=[],se=[],ae=[],ee=(L,R,B,O=l)=>{let j=T(I,"hair-lock",L);return j.userData.lean=B,W.push(j),x(j,[0,-R[1]/2,0],R,O),j};ee([-.215,.345,.227],[.18,.18,.09],-.14),ee([-.06,.38,.244],[.15,.12,.075],-.19,d),ee([.075,.365,.24],[.12,.105,.07],-.12),ee([.225,.34,.18],[.12,.23,.17],.12);for(let L of[-1,1]){x(I,[L*.32,.05,-.002],[.09,.12,.12],o),x(I,[L*.344,.05,.047],[.025,.06,.03],c),ee([L*.286,.3,-.032],[.095,.29,.35],L*.035);let R=T(I,"eye",[L*.124,.105,.253]);Y.push(R),x(R,[0,0,0],[.11,.12,.018],y);let B=T(R,"pupil",[0,0,.014]);z.push(B),x(B,[0,-.003,0],[.063,.088,.02],u),x(B,[-.014,.025,.013],[.022,.026,.01],y),x(R,[0,.065,.004],[.115,.018,.02],l);let O=T(I,"brow",[L*.125,.227,.256]);se.push(O),x(O,[0,0,0],[.106,.025,.021],l),x(I,[L*.212,-.032,.253],[.077,.035,.014],c);let j=x(I,[L*.045,-.092,.251],[.018,.018,.017],u);ae.push(j)}if(x(I,[0,.013,.263],[.046,.048,.04],o),x(I,[0,-.105,.25],[.078,.018,.018],u),e.hair_style!=="short"){let L=e.hair_style==="long";for(let R of[-1,1])ee([R*.285,.12,-.1],[.14,L?.7:.35,.28],R*-.025),ee([R*.19,.07,-.262],[.23,L?.73:.31,.13],R*.04)}if(e.accessory==="glasses"){for(let L of[-1,1]){for(let R of[.02,.195])x(I,[L*.133,R,.289],[.226,.022,.025],g);for(let R of[.031,.235])x(I,[L*R,.108,.289],[.022,.178,.025],g);x(I,[L*.285,.158,.115],[.025,.025,.34],g)}x(I,[0,.13,.289],[.065,.022,.025],g)}let re=[],ie=[],oe=[],ue=[],K=[],fe=[];for(let L of[-1,1]){let R=T(P,"shoulder",[L*.29,.38,0]);re.push(R),x(R,[0,-.105,0],[.17,.25,.23],p);let B=T(R,"elbow",[0,-.23,0]);ie.push(B),x(B,[0,-.095,0],[.145,.21,.18],p),x(B,[0,-.19,0],[.15,.06,.185],f);let O=T(B,"hand",[0,-.245,.006]);oe.push(O),x(O,[0,0,0],[.13,.13,.155],o),x(O,[-L*.064,.015,.029],[.045,.075,.08],o);let j=T(w,"hip",[L*.125,0,0]);ue.push(j),x(j,[0,-.17,0],[.175,.35,.235],m);let he=T(j,"knee",[0,-.37,0]);K.push(he),x(he,[0,-.135,0],[.155,.29,.215],m),x(he,[0,-.27,0],[.165,.04,.225],v);let we=T(he,"ankle",[0,-.33,0]);fe.push(we),x(we,[0,.005,.05],[.2,.11,.31],g),x(we,[0,-.045,.056],[.21,.032,.32],y),x(we,[0,.064,.11],[.12,.015,.07],y)}let ve=0,Ce=0,Ue=0,Be=2.1,be=-10,Pe=1.3,Ne=0,Xe=0,Ve=0,N=0,D=0,Q=6.5,X=-20,C=0,k=37,Z=!1,G=()=>(k=Math.imul(k,1664525)+1013904223>>>0,k/4294967296);function E(L,R,B,O,j){let ye=O-B,De=Rr(Math.hypot(ye,R),.08,.37+.33-.001),xe=Math.acos(Rr((De*De-.37*.37-.33*.33)/(2*.37*.33),-1,1)),ce=Math.atan2(-R,ye)-Math.atan2(.33*Math.sin(xe),.37+.33*Math.cos(xe));ue[L].rotation.x=ct.lerp(ce,-Math.PI/2,j),K[L].rotation.x=ct.lerp(xe,Math.PI/2,j),fe[L].rotation.x=-(ue[L].rotation.x+K[L].rotation.x)}function H(L,{distance:R=0,speed:B=0,sitting:O=0,attention:j=0,gazeYaw:he=0,gazePitch:we=0,turnRate:ye=0,reduced:De=!1}={}){De||(ve+=L),Ce+=R/(e.height||1)*Math.PI*2;let xe=(it,We,tt)=>De?We:ct.damp(it,We,tt,L);Ue=De?0:xe(Ue,Rr(B/.85,0,1),9),!De&&ve>=Be&&(be=ve,Be=ve+2.6+G()*3.6),!De&&ve>=Pe&&(Ne=(G()-.5)*.85,Xe=(G()-.5)*.16,Pe=ve+2.4+G()*3.8),!De&&ve>=Q&&(X=ve,C=(C+1)%3,Q=ve+7+G()*5);let ce=ve-X,Ee=De?0:hm(ce,3.6,.8,1)*(1-Ue),Me=3.2-j,Le=De||j<=0?0:hm(Me,3.2,.3,.75),$=Le*Wc(.12,.48,Me),Ae=De?0:Math.sin(ve*2.15)*.006,b=De?0:Math.sin(ve*.68)*.018*(1-Ue)*(1-O),Oe=O*(1-Le),Qe=Oe*Ee*+(C===1),Ke=Oe*Ee*+(C===2),ze=(1-O)*Ee*+(C===0)*(1-Le),rt=De?0:Le;D=xe(D,Rr(he*.45,-.72,.72)*rt+Math.sin(Ce)*.045*Ue,5);let yt=De?0:ct.lerp(Ne*(1-Ue*.65),Rr(he-D,-1.15,1.15),rt);Ve=xe(Ve,yt,5),N=xe(N,De?.12*O:(.16+Xe)*Oe-Qe*.13+we*rt+Xe*(1-O)*(1-rt),5),w.position.set(b,.76-.048*Ue*(1-O)+Math.cos(Ce*2)*.01*Ue*(1-O),.09*O),P.position.y=.12+Ae,P.rotation.set(.075*Ue+.14*Oe-.08*ze,D,-b*1.3+Math.sin(Ce)*.025*Ue-Rr(ye,-2,2)*.025*Ue),P.scale.y=1+Ae*.65,I.rotation.set(N,Ve,(De?0:Math.sin(ve*.71)*.025)+.095*Le-.075*Qe),Y.forEach((it,We)=>{let tt=ve-be-We*.012,Qn=De||tt<0||tt>.19?0:Math.sin(tt/.19*Math.PI);it.scale.y=Math.max(.07,1-Qn*.97-Le*.12),z[We].position.x=De?0:Rr(yt-Ve,-.6,.6)*.034+Ve*.014,z[We].position.y=De?0:-N*.04,se[We].rotation.z=(We?-1:1)*(.035+Le*.13+Qe*.1),se[We].position.y=.227+Le*.018,ae[We].position.y=-.09+Le*.013});for(let it=0;it<2;it++){let We=it?1:-1,tt=((Ce/(Math.PI*2)+it*.5)%1+1)%1,Qn=tt<.6,Nt=(tt-.6)/.4,Bt=Qn?.3-tt/.6*.6:-.3+Wc(0,1,Nt)*.6,nr=Qn?0:Math.sin(Nt*Math.PI)*.145;E(it,Bt*Ue+We*.017*(1-Ue),.061+nr*Ue,w.position.y,O),ue[it].rotation.z=b*1.3*(1-O);let di=Math.sin(Ce+it*Math.PI+.25)*Ue,zn=-1.37+((e.height||1)-1)*.9;re[it].rotation.set(di*.48*(1-O)+zn*Oe-ze*1.15,-We*.07*Oe,We*(.07+.06*Ue+.45*ze)),ie[it].rotation.set(-.12-Math.max(0,-di)*.35-.55*Oe-ze*.55,0,0),oe[it].rotation.set(-.08*Oe,0,0)}re[0].rotation.x+=Qe*.12,ie[0].rotation.x-=Qe*.72,re[1].rotation.y-=Ke*.3,oe[1].rotation.z+=Ke*.12,re[1].rotation.x=ct.lerp(re[1].rotation.x,-.35,$),re[1].rotation.z=ct.lerp(re[1].rotation.z,1.05,$),ie[1].rotation.z=$*(1.35+Math.sin(Me*13)*.2),ie[1].rotation.x=ct.lerp(ie[1].rotation.x,-.3,$),oe[1].rotation.z+=$*Math.sin(Me*13-.45)*.2,W.forEach((it,We)=>{it.rotation.z=it.userData.lean+(De?0:Math.sin(ve*2.15-We*.7)*.012+Math.sin(Ce-.6)*Ue*.035),it.rotation.x=De?0:-N*.1+Math.sin(Ce-.8)*Ue*.035+Rr(ye,-2,2)*(We%2?.025:-.025)});let q=!De||!Z;return Z=De,q}return{meshes:i,pose:H,dispose(){r.clear(),t.dispose(),n.forEach(L=>L.dispose())}}}function dm(r,e){let t=new Zt;r.add(t);let n=new Sn(2.4,2.4),i=new Kt({transparent:!0,alphaTest:.12,depthWrite:!0,side:Ln,toneMapped:!1}),s=new wt(n,i);t.add(s),s.position.y=(e.foot_y-128)*2.4/256,s.userData.station="resident";let a=!1,o=!1,c=!1,l=null,d=0,p="idle",f=-1,m=1,v=new ho().load(e.atlas,u=>{if(a){u.dispose();return}let y=document.createElement("canvas");y.width=u.image.width,y.height=u.image.height;let x=y.getContext("2d",{willReadFrequently:!0});x.drawImage(u.image,0,0),l=x.getImageData(0,0,y.width,y.height),o=!0,i.map=u,i.needsUpdate=!0,f=-1},void 0,()=>{c=!0});v.colorSpace=Qt,v.generateMipmaps=!1,v.minFilter=v.magFilter=on,v.repeat.set(1/e.columns,1/e.rows),s.visible=!1;let g=s.raycast.bind(s);return s.raycast=(u,y)=>{if(!o||f<0)return;let x=[];g(u,x);for(let T of x){let w=f*256+Math.min(255,Math.floor(T.uv.x*256)),P=e.actions[p].row*256+Math.min(255,Math.floor((1-T.uv.y)*256));l.data[(P*l.width+w)*4+3]>32&&y.push(T)}},{meshes:[s],get ready(){return o},get failed(){return c},pose(u,y){let x=y.sitting>.5?y.attention>.4?"wave_seated":y.reading?"read":"sit":y.attention>.4?"wave":y.speed>.04?"walk":"idle";x!==p&&(p=x,d=0),y.reduced||(d+=u);let T=e.actions[p],w=y.reduced?0:Math.floor(d*T.fps)%T.frames,P=t.rotation.y,I=m;t.rotation.y=y.gazeYaw||0,p==="walk"&&Math.abs(Math.sin(t.rotation.y))>.3&&(m=Math.sin(t.rotation.y)>0?-1:1),p!=="walk"&&(m=1),s.scale.x=m;let W=o&&(f!==w||v.offset.y!==1-(T.row+1)/e.rows);return W&&(f=w,v.offset.set(f/e.columns,1-(T.row+1)/e.rows),s.visible=!0),W||P!==t.rotation.y||I!==m},dispose(){a=!0,t.removeFromParent(),n.dispose(),i.dispose(),v.dispose(),l=null}}}function Pr(r,e,t=.25,n=[]){let{minX:i,maxX:s,minZ:a,maxZ:o}=e.bounds;return r.x-t<i||r.x+t>s||r.z-t<a||r.z+t>o?!1:!e.obstacles.some(c=>{if(n.includes(c.id))return!1;let l=r.x-c.x,d=r.z-c.z,p=Math.cos(c.angle)*l-Math.sin(c.angle)*d,f=Math.sin(c.angle)*l+Math.cos(c.angle)*d,m=Math.max(0,Math.abs(p)-c.halfX),v=Math.max(0,Math.abs(f)-c.halfZ);return m*m+v*v<=t*t})}function sa(r,e,t,n=.25,i=[]){let s=Math.max(1,Math.ceil(Math.hypot(e.x-r.x,e.z-r.z)/.08));for(let a=0;a<=s;a++){let o=a/s;if(!Pr({x:r.x+(e.x-r.x)*o,z:r.z+(e.z-r.z)*o},t,n,i))return!1}return!0}function jc(r,e,t=.25){let n=null,i=1/0;for(let s=e.bounds.minX+t;s<=e.bounds.maxX-t;s+=.28)for(let a=e.bounds.minZ+t;a<=e.bounds.maxZ-t;a+=.28){let o=(s-r.x)**2+(a-r.z)**2;o<i&&Pr({x:s,z:a},e,t)&&(n={x:s,z:a},i=o)}return n}function Td(r,e,t,n=.25){if(!Pr(r,t,n)||!Pr(e,t,n))return[];if(sa(r,e,t,n))return[{...e}];let i=.28,s=t.bounds.minX+n,a=t.bounds.minZ+n,o=Math.floor((t.bounds.maxX-n-s)/i)+1,c=Math.floor((t.bounds.maxZ-n-a)/i)+1,l=T=>({x:s+T%o*i,z:a+Math.floor(T/o)*i}),d=Array.from({length:o*c},(T,w)=>Pr(l(w),t,n));function p(T){return d.map((P,I)=>({ok:P,key:I,distance:Math.hypot(l(I).x-T.x,l(I).z-T.z)})).filter(P=>P.ok).sort((P,I)=>P.distance-I.distance).find(P=>sa(T,l(P.key),t,n))?.key}let f=p(r),m=p(e);if(f===void 0||m===void 0)return[];let v=[f],g=new Map([[f,null]]);for(let T=0;T<v.length&&!g.has(m);T++){let w=v[T],P=w%o,I=Math.floor(w/o),W=[P>0?w-1:-1,P+1<o?w+1:-1,I>0?w-o:-1,I+1<c?w+o:-1];for(let Y of W)Y>=0&&d[Y]&&!g.has(Y)&&sa(l(w),l(Y),t,n)&&(g.set(Y,w),v.push(Y))}if(!g.has(m))return[];let u=[e];for(let T=m;T!==null;T=g.get(T))u.unshift(l(T));let y=[],x=r;for(let T=0;T<u.length;){let w=T;for(;w+1<u.length&&sa(x,u[w+1],t,n);)w++;y.push(u[w]),x=u[w],T=w+1}return y}function pm(r,e,t){let n=new Zt;r.add(n),n.visible=!1;let i=null,s="",a="",o=null,c="",l={x:.8,z:2},d=[],p="idle",f="idle",m=4,v=0,g=1,u=.25,y=Math.PI,x=!1,T=0,w=null,P=0,I=0,W=0,Y=null,z="";function se(K){let fe=g;i?.dispose(),g=K.height||1,u=.25*g,n.scale.setScalar(g),i=o?.presentation?.mode==="paper"?dm(n,o.presentation.module):um(n,K),g!==fe&&(c="")}function ae(){return{phase:f,goal:p,blocked:x,facing:n.rotation.y,position:{...l},target:d.at(-1)||null,visible:n.visible,label:o?x?w?.desk?"在空处等一会儿，书桌前暂时过不去":"书桌收起了，先在小屋里歇一会儿":f==="seated"?`在书桌旁翻看${o.work?"「"+o.work.title+"」":"手账"}`:f==="walking"?p==="desk"?"走向书桌":"在屋里走走":"在小屋里歇一会儿":"正在读取角色",ref:o?.work?.ref||null,appearance:s?JSON.parse(s):null,presentation:o?.presentation?.mode||"voxel",paperReady:i?.ready??null,paperFailed:i?.failed??!1}}function ee(){let K=ae(),fe=JSON.stringify([K.phase,K.goal,K.blocked,K.label,K.visible]);fe!==z&&(z=fe,t?.(K))}function re(){if(!(!o||!w)){if(x=!1,d=[],!Pr(l,w,u)&&(f==="seated"&&w.desk&&c||(l=jc(l,w,u)),!l)){l={x:.8,z:2},n.visible=!1,x=!0;return}if(p==="desk"&&w.desk){let K=w.desk.approach,fe=w.desk.seat;if(sa(K,fe,w,u,["desk"])&&(d=Td(l,K,w,u),d.length)){d.push({x:fe.x,z:fe.z,dock:!0}),f="walking";return}x=!0}else p==="desk"&&(x=!0);f="idle",m=12,v=0}}function ie(){let K=e(),fe=JSON.stringify(K);if(fe===c)return;let ve=f==="seated";w=K,c=fe,ve&&(f="idle",l=jc(l,w,u)||l),re()}function oe(K){let fe=o,ve=K?JSON.stringify(K.appearance):"";if(o=K,!K){n.visible=!1,d=[],f="idle",p="idle",c="",I=0,W=0,Y=null,v=0,ee();return}let Ce=K.presentation?.mode==="paper"?K.presentation.id:"voxel";(ve!==s||Ce!==a)&&(s=ve,a=Ce,se(K.appearance)),p=K.work?"desk":"idle";let Ue=p!==(fe?.work?"desk":"idle")||JSON.stringify(fe?.work?.ref)!==JSON.stringify(K.work?.ref);ie(),Ue&&(f==="seated"&&(l=w.desk?.approach||jc(l,w,u)||l,f="idle"),re()),n.visible=!0,ee()}function ue(K,{paused:fe=!1,reduced:ve=!1,viewer:Ce=null}={}){if(!o)return!1;let Ue=n.visible;if(n.visible=!fe,fe)return Ue;let Be=Math.min(1,Math.max(0,K));P-=Be,Ce&&(Y=Ce),I=ve?0:Math.max(0,I-Be);let be=0;if(P<=0&&(ie(),P=.5),x&&!Pr(l,w,u)&&(n.visible=!1),!n.visible)return ee(),Ue;if(f==="idle"&&p!=="desk"&&!ve&&(m-=Be,m<=0)){let k=[{x:.8,z:2.5},{x:1.8,z:-.5},{x:-.6,z:.3},{x:2.6,z:3.6}],Z=k[T++%k.length];d=Td(l,Z,w,u),d.length?f="walking":m=8}if(f==="walking"){if(ve)l={...d.at(-1)},d=[];else{let k=0,Z=l;for(let H of d)k+=Math.hypot(H.x-Z.x,H.z-Z.z),Z=H;let G=I>.4?0:.85*Math.min(1,.22+k/.65),E=G*Be+(W-G)*(1-Math.exp(-6*Be))/6;for(W=ct.damp(W,G,6,Be);d.length&&E>0;){let H=d[0],L=Math.hypot(H.x-l.x,H.z-l.z);y=Math.atan2(H.x-l.x,H.z-l.z),L<=E?(l={x:H.x,z:H.z},d.shift(),E-=L,be+=L):(l.x+=(H.x-l.x)/L*E,l.z+=(H.z-l.z)/L*E,be+=E,E=0)}}d.length||(f=p==="desk"&&w.desk?"seated":"idle",m=14)}let Pe=f==="seated",Ne=v;(f!=="walking"||ve)&&(W=0),v=ve?Number(Pe):ct.damp(v,Number(Pe),6,Be),Pe&&(y=w.desk.angle);let Xe=Y?Math.atan2(Y.x-l.x,Y.z-l.z):y,Ve=I>.4&&!Pe?Xe:y,D=Math.atan2(Math.sin(Ve-n.rotation.y),Math.cos(Ve-n.rotation.y))*(ve?1:1-Math.exp(-5*Be));n.rotation.y+=D,n.position.set(l.x,w.desk?(w.desk.seat.y-.76*g)*v:0,l.z);let Q=Math.atan2(Math.sin(Xe-n.rotation.y),Math.cos(Xe-n.rotation.y)),X=Y?-Math.atan2(Y.y-(n.position.y+1.55*g),Math.hypot(Y.x-l.x,Y.z-l.z)):0,C=i.pose(Be,{distance:be,speed:Be>0?be/Be:W,sitting:v,attention:I,gazeYaw:Q,gazePitch:ct.clamp(X,-.3,.3),turnRate:Be>0?D/Be:0,reduced:ve,reading:!!o.work});return ee(),Ue!==n.visible||be>0||C||Ne!==v}return{setContext:oe,tick:ue,getState:ae,get meshes(){return i?.meshes||[]},greet(K){K&&(Y={x:K.x,y:K.y,z:K.z}),I=3.2},dispose(){n.removeFromParent(),i?.dispose()}}}function fm(r){let e=new Zt;e.name="preview-courtyard",r.add(e);let t=new dn(1,1,1),n=-.735,i=(E,H,L=0)=>{let R=Math.sin(E*127.1+H*311.7+L*73.9)*43758.5453;return R-Math.floor(R)},s=(E,H,L=0)=>E>-6.12-L&&E<6.12+L&&H>-4.72-L&&H<5.92+L,a=[[7.25,1.25],[8.6,1.25],[9.15,3.6],[8.6,6.4],[9.8,9.2],[13.2,12.6],[18.5,15.2]];function o(E,H){let L=1/0;for(let R=1;R<a.length;R++){let[B,O]=a[R-1],[j,he]=a[R],we=j-B,ye=he-O,De=Math.max(0,Math.min(1,((E-B)*we+(H-O)*ye)/(we*we+ye*ye)));L=Math.min(L,Math.hypot(E-B-we*De,H-O-ye*De))}return L}function c(E,H,L=3){let R=document.createElement("canvas");R.width=R.height=E,H(R.getContext("2d"),E);let B=new hi(R);return B.colorSpace=Qt,B.wrapS=B.wrapT=Is,B.repeat.set(L,L),B}let l={meadow:c(512,(E,H)=>{let L=new ke,R=new ke("#637c51"),B=new ke("#93a978");for(let O=0;O<H;O+=4)for(let j=0;j<H;j+=4){let he=O/H*54,we=j/H*54,ye=.45+Math.sin(he*.22+we*.16)*.2+Math.cos(we*.29-he*.12)*.14+i(he,we)*.08;L.copy(R).lerp(B,ct.clamp(ye,0,1)),E.fillStyle="#"+L.getHexString(),E.fillRect(O,j,4,4)}},3),forest:c(512,(E,H)=>{let L=new ke,R=new ke("#3b5239"),B=new ke("#677d50");for(let O=0;O<H;O+=4)for(let j=0;j<H;j+=4){let he=O/H*64,we=j/H*64,ye=.42+Math.sin(he*.31+we*.25)*.22+Math.cos(he*.18-we*.27)*.16+i(he,we,2)*.14;L.copy(R).lerp(B,ct.clamp(ye,0,1)),E.fillStyle="#"+L.getHexString(),E.fillRect(O,j,4,4)}},3),ocean:c(512,(E,H)=>{let L=new ke,R=new ke("#2b6e84"),B=new ke("#63b2bc"),O=new ke("#cce8ea");for(let j=0;j<H;j+=4)for(let he=0;he<H;he+=4){let we=j/H*42,ye=he/H*42,De=Math.sin(we*.45+Math.sin(ye*.25)*1.4)*.5+.5,xe=i(j,he,3)*.15;L.copy(R).lerp(B,ct.clamp(De*.78+xe,0,1)),De>.92&&L.lerp(O,(De-.92)*5.5),E.fillStyle="#"+L.getHexString(),E.fillRect(j,he,4,4)}},4),alpine:c(512,(E,H)=>{let L=new ke,R=new ke("#b4c4d0"),B=new ke("#e8eff4");for(let O=0;O<H;O+=4)for(let j=0;j<H;j+=4){let he=O/H*30,we=j/H*30,ye=.5+Math.sin(he*.28+we*.19)*.28+Math.cos(we*.31-he*.14)*.18;L.copy(R).lerp(B,ct.clamp(ye+i(he,we,7)*.08,0,1)),E.fillStyle="#"+L.getHexString(),E.fillRect(O,j,4,4)}},2),city:c(256,(E,H)=>{let L=new ke,R=new ke("#3b414a"),B=new ke("#525a66");for(let O=0;O<H;O+=4)for(let j=0;j<H;j+=4){let he=O%32===0||j%32===0?.18:0;L.copy(R).lerp(B,ct.clamp(.35+i(O,j,5)*.35+he,0,1)),E.fillStyle="#"+L.getHexString(),E.fillRect(O,j,4,4)}},6),zen:c(512,(E,H)=>{let L=new ke,R=new ke("#cfc9b7"),B=new ke("#e3decb");for(let O=0;O<H;O+=2)for(let j=0;j<H;j+=4){let he=Math.sin(j/H*Math.PI*36+Math.sin(O/H*Math.PI*4)*1.4)*.5+.5;L.copy(R).lerp(B,ct.clamp(he*.72+i(O,j,9)*.22,0,1)),E.fillStyle="#"+L.getHexString(),E.fillRect(O,j,2,4)}},4),snow:c(256,(E,H)=>{let L=new ke;for(let R=0;R<H;R+=4)for(let B=0;B<H;B+=4)L.set("#d8e3e8").lerp(new ke("#f6f9f7"),.4+i(R,B)*.6),E.fillStyle="#"+L.getHexString(),E.fillRect(R,B,4,4)},3)},d=new Sn(210,210),p=new pn({map:l.meadow,roughness:.96}),f=new wt(d,p);f.rotation.x=-Math.PI/2,f.position.y=n,f.receiveShadow=!0,e.add(f);let m=[t,d],v=[p],g=[],u={};function y(E){let H=new Zt;H.name=`world-${E}`,H.visible=!1,e.add(H);let L=[],R=[],B=[],O=(Me,Le,$,Ae,b,Oe,Qe,Ke=0,ze=!1)=>L.push({x:Me,y:Le,z:$,w:Ae,h:b,d:Oe,tint:Qe,angle:Ke,snowCap:ze}),j=(Me,Le,$,Ae,b,Oe,Qe="#ffe0a1")=>R.push({x:Me,y:Le,z:$,w:Ae,h:b,d:Oe,tint:Qe});function he(Me,Le){for(let $=-6.3;$<=6.35;$+=.5)for(let Ae of[-4.88,6.06])O($,n+.028,Ae,.48,.095,.44,i($,Ae)>.5?Me:Le);for(let $=-4.4;$<=5.8;$+=.5)for(let Ae of[-6.32,6.32])Ae>0&&$>-.3&&$<2.75||O(Ae,n+.028,$,.44,.095,.48,Me);O(7.32,-.632,1.25,.64,.19,2.6,Le,0,!0)}function we(Me,Le,$="#8f7252",Ae="#6f563d",b="#779267",Oe="#8aa376",Qe="#ddb2b0",Ke="#e7c7a0"){O(Me,1.42,Le,2.46,.21,.36,$,0,!0),O(Me,1.54,Le,2.38,.04,.29,Ae,0,!0);for(let ze of[-.88,.88])O(Me+ze,1.2,Le+.02,.11,.44,.11,Ae,0,!0);for(let ze=0;ze<9;ze++){let rt=Me-1.04+ze*.26,yt=Le+(i(ze,71)-.5)*.18,q=.22+i(ze,72)*.24;O(rt,1.58+q/2,yt,.055,q,.055,ze%2?b:Oe,0,!0),O(rt,1.62+q,yt,.16,.13,.16,ze%3?Qe:Ke,0,!0),O(rt-.07,1.56+q*.45,yt+.02,.1,.075,.085,ze%2?Oe:b,0,!0)}O(Me+.56,1.56,Le+.21,.24,.04,.22,Ae,0,!0),O(Me+.56,1.65,Le+.28,.13,.15,.13,Ae,0,!0),j(Me+.56,1.76,Le+.28,.1,.13,.1,"#ffdfa0"),O(Me+.56,1.84,Le+.28,.19,.048,.19,Ae,0,!0)}function ye(Me,Le,$=1,Ae="#9d9a84",b="#5f4a35",Oe="#ffe0a1"){let Qe=n;O(Me,Qe+.12*$,Le,.44*$,.24*$,.44*$,Ae,0,!0),O(Me,Qe+.44*$,Le,.17*$,.44*$,.17*$,b,0,!0),O(Me,Qe+.61*$,Le,.36*$,.24*$,.36*$,Ae,0,!0),j(Me,Qe+.67*$,Le,.22*$,.21*$,.22*$,Oe),O(Me,Qe+.79*$,Le,.48*$,.065*$,.48*$,b,0,!0),O(Me,Qe+.86*$,Le,.24*$,.1*$,.24*$,Ae,0,!0)}function De(Me,Le,$,Ae,b=["#567b53","#6d8c59","#7e9a69","#4e704d","#94a777"],Oe="#8a7860"){O(Me,n+1.38*$,Le,.28*$,2.76*$,.28*$,Oe),O(Me-.1*$,n+.22*$,Le+.1*$,.42*$,.44*$,.42*$,Oe),O(Me+.32*$,n+1.94*$,Le,.7*$,.18*$,.18*$,Oe,-.28);for(let Qe=-3;Qe<=3;Qe++)for(let Ke=-3;Ke<=3;Ke++)for(let ze=0;ze<5;ze++){if(Qe*Qe+Ke*Ke+(ze-2)*(ze-2)*1.32>11.4||i(Qe+Ae,Ke,ze)<.08)continue;let rt=.37*$;O(Me+Qe*rt,n+(2.15+ze*.33)*$,Le+Ke*rt,rt*1.03,.36*$,rt*1.03,b[Math.floor(i(Qe,Ke+Ae,ze)*b.length)],0,!0)}}function xe(Me,Le,$,Ae,b=["#2d4e3e","#386049","#477255","#244033","#568160"],Oe="#5d4736"){O(Me,n+1.5*$,Le,.26*$,3*$,.26*$,Oe);let Qe=6;for(let Ke=0;Ke<Qe;Ke++){let ze=Math.max(.35,2.15-Ke*.32)*$,rt=n+(1.45+Ke*.66)*$,yt=.42*$;for(let q=-ze;q<=ze;q+=yt)for(let it=-ze;it<=ze;it+=yt){if(Math.hypot(q,it)>ze*(.86+i(q+Ae,it,Ke)*.24))continue;let tt=b[Math.floor(i(q*3+Ae,it*3,Ke)*b.length)];O(Me+q,rt,Le+it,yt*1.04,.48*$,yt*1.04,tt,0,!0)}}O(Me,n+(1.45+Qe*.66)*$,Le,.32*$,.56*$,.32*$,b[2],0,!0)}function ce(Me,Le,$=1,Ae=0,b=["#e7c7a0","#ddb2b0","#d4ad76"]){for(let Oe=0;Oe<3;Oe++){let Qe=Me+(i(Oe,Ae,2)-.5)*.32*$,Ke=Le+(i(Oe,3,Ae)-.5)*.26*$,ze=(.1+i(Oe,Ae,4)*.14)*$;O(Qe,n+ze/2,Ke,.044*$,ze,.044*$,Oe%2?"#739064":"#88a474",0,!0),Oe!==2&&O(Qe,n+ze+.032*$,Ke,.088*$,.075*$,.088*$,b[(Oe+Math.floor(Ae))%b.length],0,!0)}}function Ee(Me){let Le=new pn({roughness:Me.roughness??.96,metalness:Me.metalness??.02});v.push(Le);let $=new In(t,Le,Math.max(1,L.length)),Ae=new lt,b=new U,Oe=new Wt,Qe=new U,Ke=new ke;L.forEach((We,tt)=>{b.set(We.x,We.y,We.z),Qe.set(We.w,We.h,We.d),Oe.setFromAxisAngle(Jt.DEFAULT_UP,We.angle),$.setMatrixAt(tt,Ae.compose(b,Oe,Qe)),$.setColorAt(tt,Ke.set(We.tint))}),$.count=L.length,$.castShadow=!0,$.receiveShadow=!0,$.computeBoundingSphere(),H.add($),g.push($);let ze=null,rt=null;R.length&&(rt=new Kt({color:"#ffffff",toneMapped:!1}),v.push(rt),ze=new In(t,rt,R.length),R.forEach((We,tt)=>{b.set(We.x,We.y,We.z),Qe.set(We.w,We.h,We.d),Oe.identity(),ze.setMatrixAt(tt,Ae.compose(b,Oe,Qe)),ze.setColorAt(tt,Ke.set(We.tint))}),ze.computeBoundingSphere(),H.add(ze),g.push(ze));let yt=new Map;L.filter(We=>We.snowCap).forEach(We=>{let tt=`${We.x.toFixed(1)}:${We.z.toFixed(1)}`;(!yt.has(tt)||yt.get(tt).y<We.y)&&yt.set(tt,We)});let q=new pn({color:"#edf4f6",roughness:.96});v.push(q);let it=new In(t,q,Math.max(1,yt.size));[...yt.values()].forEach((We,tt)=>{b.set(We.x,We.y+We.h/2+.026,We.z),Qe.set(We.w*1.01,.064,We.d*1.01),Oe.identity(),it.setMatrixAt(tt,Ae.compose(b,Oe,Qe))}),it.count=yt.size,it.receiveShadow=!0,it.computeBoundingSphere(),it.visible=!1,H.add(it),g.push(it),u[E]={group:H,mesh:$,material:Le,glowMesh:ze,glowMat:rt,snowCaps:it,animated:B,textureKey:Me.textureKey,roughness:Me.roughness??.96,lawnTint:Me.lawnTint||"#ffffff",ambientParticleColor:Me.ambientParticleColor||"#ffe4a2",ambientAlwaysOn:!!Me.ambientAlwaysOn}}return{group:H,box:O,glowBox:j,animated:B,foundationBorder:he,windowBox:we,stoneLantern:ye,broadleafTree:De,pineTree:xe,flowerCluster:ce,finalize:Ee}}{let E=y("classic");E.foundationBorder("#c4c2a8","#b5b69f");for(let R=7.2;R<19.5;R+=.46)for(let B=-.2;B<17;B+=.46){if(o(R,B)>1.02||s(R,B,.1))continue;let O=["#cbc6ac","#d6d1ba","#c3c0a7","#dfd8bf"];E.box(R,n+.024,B,.44,.07,.44,O[Math.floor(i(R,B,1)*O.length)],0,i(R,B)>.45)}for(let R of[-1.25,1.25])E.box(9.2+R,n+1.35,3.3,.18,2.7,.18,"#7e5e40",0,!0),E.box(9.2+R,n+1.35,4.4,.18,2.7,.18,"#7e5e40",0,!0),E.box(9.2+R,n+2.72,3.85,.18,.18,1.5,"#8f6c49",0,!0);for(let R=0;R<5;R++)E.box(9.2,n+2.86,3.15+R*.35,3.1,.12,.14,"#9d7954",0,!0);for(let R=0;R<16;R++){let B=R/15;E.box(7.9+B*2.6,n+2.96+R%2*.07,3.25+R%3*.45,.26,.16,.24,R%3?"#6c8c5c":"#89a570",0,!0),R%3===1&&E.box(7.95+B*2.5,n+3.04,3.45+R%2*.5,.14,.12,.14,"#e7b9b5",0,!0)}E.box(9.2,n+2.54,3.85,.05,.32,.05,"#4b3b2d"),E.glowBox(9.2,n+2.34,3.85,.18,.22,.18,"#ffe2a2"),E.box(9.2,n+2.46,3.85,.24,.05,.24,"#5d4834");for(let R=0;R<180;R++){let B=i(R,1)*34-17,O=i(R,2)*32-15;if(s(B,O,.65)||o(B,O)<1.2)continue;let j=.65+i(R,3)*.7;for(let he=0;he<3;he++){let we=B+(he-1)*.095*j,ye=(.17+i(B,O,he)*.15)*j;E.box(we,n+ye/2,O+he%2*.08,.055*j,ye,.05*j,i(B,O)>.5?"#6f8c66":"#8ca276",(he-1)*.25)}R%5===0&&E.flowerCluster(B,O,.72,R)}for(let R=0;R<36;R++){let B=-5.9+i(R,30)*11.8,O=R%2?-5.22-i(R,31)*.22:6.38+i(R,32)*.22;o(B,O)<1.1||E.flowerCluster(B,O,.7+i(R,33)*.25,R)}for(let[R,B,O,j]of[[-8.8,-4.7,1.22,1],[-5.3,-9.2,1.28,2],[-7.1,-8.7,.98,11],[4.1,-9.4,1.38,3],[9.4,-5.4,1.1,4],[-13.5,2.5,1.18,5],[-15,-13,1.85,6],[0,-18,1.85,7],[12.8,-15.5,1.75,8],[-20,-2,1.55,9],[21,-7,1.82,10]])E.broadleafTree(R,B,O,j);let H=-7.65,L=6.85;E.box(H,n+.025,L,2.3,.055,1.42,"#bcb9a0",-.18,!0);for(let R=0;R<3;R++)E.box(H+(R-1)*.33,n+.5,L,.3,.085,1.12,R%2?"#a9855e":"#b89469",-.18,!0);for(let R of[-.93,.93])E.box(H+R,n+.25,L-.39,.12,.5,.12,"#72583e",-.18,!0),E.box(H+R,n+.25,L+.39,.12,.5,.12,"#72583e",-.18,!0),E.box(H+R,n+.8,L-.42,.1,.62,.1,"#72583e",-.18,!0);for(let R=0;R<4;R++)E.box(H,n+.84+R*.14,L-.42,1.94,.1,.1,R%2?"#a9855e":"#b89469",-.18,!0);E.stoneLantern(-10.55,4.05,1),E.stoneLantern(8.55,2.1,.92),E.stoneLantern(11.95,11.45,.88),E.stoneLantern(-4.55,-5.35,.82),E.windowBox(-3.6,-4.78);for(let R of[-1,1]){let B=R<0?-5.1:-2.05;for(let O=0;O<8;O++){let j=1.75+O*.3,he=-4.65+(i(O,R+80)-.5)*.05;E.box(B+R*.03,j,he,.15,.11,.07,O%2?"#6f8b60":"#7e9a69",0,!0),O%3===1&&E.box(B+R*.02,j+.06,he+.02,.11,.08,.06,"#d9b47e",0,!0)}}for(let R=0;R<13;R++){let B=-10.5+R*1.48;if(E.box(B,n+.54,-7.1,.11,1.08,.11,"#c2bfa6"),R<12)for(let O of[.36,.77])E.box(B+.74,n+O,-7.1,1.47,.095,.085,"#d2ceb5",0,O>.5)}E.finalize({textureKey:"meadow",roughness:.96,ambientParticleColor:"#ffe4a2"})}{let E=y("cabin");E.foundationBorder("#73795e","#5b624b");let H=[[-16,-9.5],[-11,-8.2],[-6.5,-8.8],[3,-8.5],[8.8,-5.8],[11.6,-1.2],[11.9,4.5],[9.8,9.6],[6.2,13.5],[2.5,17.5]],L=(R,B)=>{let O=1/0;for(let j=1;j<H.length;j++){let[he,we]=H[j-1],[ye,De]=H[j],xe=ye-he,ce=De-we,Ee=Math.max(0,Math.min(1,((R-he)*xe+(B-we)*ce)/(xe*xe+ce*ce)));O=Math.min(O,Math.hypot(R-he-xe*Ee,B-we-ce*Ee))}return O};for(let R=-15;R<=15;R+=.55)for(let B=-11;B<=16;B+=.55){if(s(R,B,.8))continue;let O=L(R,B);if(O<1.15){let j=O<.65?i(R,B,5)>.5?"#4a848c":"#56959c":"#6ba8ad";E.box(R,n+.012,B,.54,.04,.54,j)}else if(O<1.65&&i(R,B,8)>.35){let j=.09+i(R,B,9)*.14;E.box(R,n+j/2,B,.42,j,.42,i(R,B,4)>.5?"#7a8072":"#67725c",0,!0)}}for(let R=0;R<11;R++){let B=7.4+R*.55,O=Math.sin(R/10*Math.PI)*.46;if(E.box(B,n+.16+O,1.25,.46,.1,2.2,R%2?"#7a583b":"#896444",0,!0),R%2===0)for(let j of[-1.02,1.02])E.box(B,n+.62+O,1.25+j,.12,.86,.12,"#5c422c",0,!0)}for(let R of[-1.02,1.02])E.box(10.15,n+1.15,1.25+R,5.6,.1,.12,"#6c4e35",0,!0);for(let[R,B,O,j]of[[-9.5,-5.2,1.35,1],[-6.2,-9.6,1.5,2],[-3.2,-10.8,1.3,3],[.8,-9.8,1.45,4],[5.2,-9.2,1.55,5],[9.8,-8.5,1.4,6],[-12.5,-1.8,1.45,7],[-11.2,3.8,1.25,8],[-14.8,8.2,1.35,9],[14.8,-3.5,1.45,10],[16.2,2.8,1.55,11],[14.5,8.5,1.35,12],[-16.5,-11.5,2,13],[-8.5,-16.5,2.1,14],[2.5,-17.5,2.2,15],[13.5,-14.5,2,16],[-19.5,1.5,1.85,17],[19.8,-7.2,1.9,18]])E.pineTree(R,B,O,j);E.broadleafTree(-7.6,-7.8,1.05,21,["#658852","#88a45c","#c8a45a","#527345","#a99953"],"#d7d0be"),E.broadleafTree(7.8,-6.2,.95,22,["#587d4b","#779759","#bd9852","#47693f"],"#d7d0be");for(let[R,B,O]of[[-8.2,1.8,1.2],[-8.6,5.8,1.4],[-3.8,7.6,1.1],[3.5,7.9,1.25],[8.5,5.4,1.15],[-2,-6.6,1.3]])E.box(R,n+.32*O,B,.95*O,.64*O,.82*O,"#6b7068",i(R,B)*.5,!0),E.box(R+.1*O,n+.66*O,B-.05*O,.72*O,.12*O,.64*O,"#5a7c4b",0,!0);for(let[R,B]of[[-7.2,3.2],[-6.8,3.6],[-4.4,6.8],[2.4,7.1],[7.8,4.4],[-7.4,-3.2]])E.box(R,n+.12,B,.08,.24,.08,"#e6dec8"),E.box(R,n+.27,B,.24,.12,.24,"#b85549",0,!0),E.box(R+.06,n+.34,B+.05,.05,.03,.05,"#f5ecd9");E.stoneLantern(-7.4,6.2,.95,"#7d8274","#4f4030","#ffd98a"),E.stoneLantern(7.7,-.4,.9,"#7d8274","#4f4030","#ffd98a"),E.stoneLantern(12.6,2.7,.9,"#7d8274","#4f4030","#ffd98a"),E.stoneLantern(-4.4,-5.6,.85,"#7d8274","#4f4030","#ffd98a"),E.windowBox(-3.6,-4.78,"#6f5036","#4c3624","#4c7548","#6f925b","#e8c488","#d78b72");for(let R=0;R<160;R++){let B=i(R,41)*30-15,O=i(R,42)*28-13;if(s(B,O,.7)||L(B,O)<1.3)continue;let j=.2+i(R,43)*.28;E.box(B,n+j/2,O,.22,j,.22,R%3?"#4b6f47":"#648653",i(R,44),!0),R%9===0&&E.flowerCluster(B,O,.65,R,["#f0dca8","#e5c19c","#d8e5b8"])}E.finalize({textureKey:"forest",roughness:.98,ambientParticleColor:"#c8f09c",ambientAlwaysOn:!0})}{let R=function(ce,Ee,Me,Le,$="#e7e2d5",Ae="#ffffff"){let b=new Zt;b.position.set(ce,n+.12,Ee);let Oe=new pn({roughness:.7});v.push(Oe);let Qe=[[0,.12,0,1.8,.32,.76,$],[0,.32,0,1.45,.12,.6,"#4c8398"],[.05,1.25,0,.08,1.9,.08,"#8b6d4c"],[.45,1.3,0,.75,1.25,.06,Ae],[-.32,1.1,0,.55,.9,.06,"#f2ebd9"]],Ke=new In(t,Oe,Qe.length),ze=new lt,rt=new U,yt=new Wt,q=new U,it=new ke;Qe.forEach((We,tt)=>{rt.set(We[0]*Me,We[1]*Me,We[2]*Me),q.set(We[3]*Me,We[4]*Me,We[5]*Me),Ke.setMatrixAt(tt,ze.compose(rt,yt,q)),Ke.setColorAt(tt,it.set(We[6]))}),Ke.castShadow=!0,b.add(Ke),E.group.add(b),g.push(Ke),E.animated.push({update(We){b.position.y=n+.14+Math.sin(We*1.4+Le)*.1,b.rotation.z=Math.sin(We*1.1+Le)*.06,b.rotation.y=Math.sin(We*.25+Le)*.15+.4}})},E=y("coastal");for(let ce=-8.6;ce<=9.6;ce+=.95)for(let Ee=-7.4;Ee<=8.6;Ee+=.95){let Me=(ce-.4)/9.2,Le=(Ee-.5)/8.2,$=Math.hypot(Me,Le)+(i(ce,Ee,15)-.5)*.16;if($>1.05)continue;let Ae=$>.82,b=Ae?.22:.42;E.box(ce,n+b/2,Ee,.96,b,.96,Ae?i(ce,Ee)>.5?"#e5d9bc":"#d9cca9":i(ce,Ee)>.5?"#e6e3d3":"#d6d4c3",0,!0)}E.foundationBorder("#dcdad0","#c9cfc7");for(let ce=0;ce<14;ce++){let Ee=7.1+ce*.62;if(E.box(Ee,n+.44,1.25,.52,.1,2.35,ce%2?"#cbb28c":"#bfa37a",0,!0),ce%3===0)for(let Me of[-1.05,1.05])E.box(Ee,n+.46,1.25+Me,.16,1.12,.16,"#856a4c",0,!0),E.box(Ee,n+1.04,1.25+Me,.2,.08,.2,"#f4f2e8",0,!0)}for(let ce of[-1.05,1.05])E.box(11.1,n+.86,1.25+ce,8.2,.05,.05,"#dfd3b8");for(let ce=-7.4;ce<=7.8;ce+=1.45)E.box(ce,n+.78,-6.2,.24,.76,.24,"#f4f3ea",0,!0),ce<7&&E.box(ce+.72,n+1.12,-6.2,1.46,.12,.22,"#4e869c",0,!0);let H=-11.5,L=-13.5;for(let ce=-2;ce<=2;ce++)for(let Ee=-2;Ee<=2;Ee++){if(Math.hypot(ce,Ee)>2.4)continue;let Me=.7+(2.5-Math.hypot(ce,Ee))*.55;E.box(H+ce*.95,n+Me/2,L+Ee*.95,.98,Me,.98,(ce+Ee)%2?"#7f8689":"#6c757a",0,!0)}for(let ce=0;ce<9;ce++){let Ee=1.85-ce*.1;E.box(H,n+1.7+ce*.78,L,Ee,.78,Ee,ce%2?"#c95b52":"#f4f1e6",0,ce===8)}E.box(H,n+8.85,L,1.55,.18,1.55,"#3e5f70",0,!0),E.glowBox(H,n+9.45,L,.95,.95,.95,"#fff0b0"),E.box(H,n+10.1,L,1.35,.35,1.35,"#c95b52",0,!0),E.box(H,n+10.5,L,.65,.45,.65,"#c95b52",0,!0);for(let[ce,Ee,Me]of[[11.5,-11.8,1.4],[-14.2,-3.5,1.1],[15.5,9.8,1.2],[-10.5,10.5,1]])E.box(ce,n+.65*Me,Ee,2.2*Me,1.3*Me,1.8*Me,"#818a8e",.3,!0),E.box(ce+.4*Me,n+1.2*Me,Ee-.3*Me,1.2*Me,.9*Me,1.2*Me,"#949ca0",.2,!0);for(let[ce,Ee,Me,Le]of[[-7.2,-4.6,.95,31],[-7.5,4.8,.9,32],[6.6,-5.2,1,33]])E.broadleafTree(ce,Ee,Me,Le,["#58856d","#6e9a81","#85ab92","#476e5c"],"#9c8d74");for(let ce=0;ce<22;ce++){let Ee=ce/22*Math.PI*2,Me=Math.cos(Ee)*7.2,Le=Math.sin(Ee)*6.5;s(Me,Le,.5)||Me>5.5&&Math.abs(Le-1.25)<2.2||E.flowerCluster(Me,Le,.85,ce+70,["#e37c8b","#f4ede0","#7fb5c7"])}E.box(-7.1,n+.55,6.2,1.9,.12,.9,"#f3eee2",-.22,!0),E.box(-7.8,n+.78,6.05,.5,.42,.88,"#568fa4",-.22,!0),E.box(-6.6,n+1.45,7.1,.1,2.3,.1,"#c7ab82");for(let ce=-3;ce<=3;ce++)for(let Ee=-3;Ee<=3;Ee++){if(Math.hypot(ce,Ee)>3.3)continue;let Me=Math.hypot(ce,Ee)*.08;E.box(-6.6+ce*.34,n+2.65-Me,7.1+Ee*.34,.34,.1,.34,(Math.abs(ce)+Math.abs(Ee))%2?"#f6f2e8":"#4b8ea4",0,!0)}E.stoneLantern(7.8,-.35,.9,"#ebe8dc","#4a7f94","#ffe7a8"),E.stoneLantern(14.5,2.4,.85,"#ebe8dc","#4a7f94","#ffe7a8"),E.windowBox(-3.6,-4.78,"#5e8d9b","#3d6f84","#5c8c72","#7aa68d","#e37c8b","#f6f2e8"),R(-3.5,-13.2,1.15,.4),R(16.8,-5.2,1,2.2,"#c86c5a","#faf5ea"),R(9.5,13.8,.92,4.1);let B=new Kt({color:"#eaf7f8",transparent:!0,opacity:.46,depthWrite:!1});v.push(B);let O=44,j=new In(t,B,O),he=Array.from({length:O},(ce,Ee)=>{let Me=Ee/O*Math.PI*2,Le=10.2+i(Ee,91)*14;return{x:Math.cos(Me)*Le,z:Math.sin(Me)*Le,w:1.1+i(Ee,92)*1.8,phase:i(Ee,93)*6.28}});E.group.add(j),g.push(j);let we=new lt,ye=new U,De=new Wt,xe=new U;E.animated.push({update(ce){he.forEach((Ee,Me)=>{let Le=Math.sin(ce*.9+Ee.phase)*.55;ye.set(Ee.x+Le,n+.03,Ee.z+Math.cos(ce*.6+Ee.phase)*.25),xe.set(Ee.w*(.75+.25*Math.sin(ce*1.3+Ee.phase)),.03,.16),j.setMatrixAt(Me,we.compose(ye,De,xe))}),j.instanceMatrix.needsUpdate=!0}}),E.finalize({textureKey:"ocean",roughness:.72,ambientParticleColor:"#e8fbff",ambientAlwaysOn:!0})}{let H=function(ye,De,xe,ce,Ee){let Le=Math.floor(ce/1.15);for(let $=0;$<Le;$++){let Ae=1-$/Le,b=xe*Ae,Oe=n+.55+$*1.12,Qe=$>Le*.58;for(let Ke=-b;Ke<=b;Ke+=1.65)for(let ze=-b;ze<=b;ze+=1.65){if(Math.hypot(Ke,ze)>b*(.85+i(Ke+Ee,ze,$)*.28))continue;let yt=Qe?i(Ke,ze,$)>.35?"#edf3f7":"#dbe6ee":$>Le*.32?i(Ke,ze,$)>.5?"#7b8796":"#6a7788":i(Ke,ze,$)>.5?"#5b7167":"#4d635b";E.box(ye+Ke,Oe,De+ze,1.65*1.04,1.18,1.65*1.04,yt,0,Qe)}}},E=y("french");for(let ye=-8.2;ye<=9.2;ye+=.92)for(let De=-7;De<=8.2;De+=.92){let xe=Math.hypot((ye-.4)/8.8,(De-.5)/7.8)+(i(ye,De,25)-.5)*.14;if(xe>1.03)continue;let ce=xe>.84?.28:.48,Ee=xe>.88?"#8e96a1":i(ye,De)>.5?"#d8d1c2":"#cbc4b4";E.box(ye,n+ce/2,De,.94,ce,.94,Ee,0,!0)}E.foundationBorder("#d9d2c3","#c8c0b0");for(let ye=-7.2;ye<=7.4;ye+=1.2)E.box(ye,n+.82,-5.9,.22,.84,.22,"#eee7d8",0,!0),ye<7&&E.box(ye+.6,n+1.24,-5.9,1.22,.12,.26,"#f4ede0",0,!0);for(let ye=-5.4;ye<=6.2;ye+=1.25)E.box(-7.2,n+.82,ye,.22,.84,.22,"#eee7d8",0,!0),ye<5.6&&E.box(-7.2,n+1.24,ye+.62,.26,.12,1.26,"#f4ede0",0,!0);for(let ye=0;ye<6;ye++)E.box(7.2+ye*.55,n+.46,1.25,.5,.14,2.5,ye%2?"#ded7c7":"#d0c8b8",0,!0);E.box(9.6,n+.92,.45,.12,.95,.12,"#5c4b3c"),E.box(9.6,n+1.46,.45,.18,.18,.95,"#cfa75f",-.45),E.box(9.6,n+1.48,.9,.24,.24,.2,"#a98142",-.45),H(-16.5,-18.5,8.2,13.5,1),H(-3.2,-23.5,9.8,16.5,2),H(12.8,-19.5,8.8,14.5,3),H(-22.5,-4.5,7.2,10.8,4),H(22.5,-7.2,7.6,11.4,5);for(let[ye,De,xe,ce]of[[-7.2,-4.8,1.05,51],[-7.5,4.6,.95,52],[7.2,-5.2,1.1,53],[-5.2,-8.2,.85,54]])E.pineTree(ye,De,xe,ce,["#3a5a52","#4c6d63","#608174","#2f4a44"],"#675748");E.stoneLantern(-6.8,6.2,.95,"#e6dfd0","#9c876a","#ffe6b0"),E.stoneLantern(8.6,2.4,.9,"#e6dfd0","#9c876a","#ffe6b0"),E.stoneLantern(-4.2,-5.6,.85,"#e6dfd0","#9c876a","#ffe6b0"),E.windowBox(-3.6,-4.78,"#d9c7a9","#b59b77","#678572","#84a08b","#f3e8d8","#d7a6ab");let L=new pn({color:"#f5f8fb",roughness:1,transparent:!0,opacity:.78,depthWrite:!1});v.push(L);let R=[];for(let ye=0;ye<42;ye++){let De=ye/42*Math.PI*2,xe=10.8+i(ye,101)*14;R.push({x:Math.cos(De)*xe,y:n+.2+(i(ye,102)-.3)*2.2,z:Math.sin(De)*xe,sx:3.4+i(ye,103)*3.8,sy:.7+i(ye,104)*.8,sz:2.2+i(ye,105)*2.6,speed:.2+i(ye,106)*.35,phase:i(ye,107)*6.28})}let B=new In(t,L,R.length);E.group.add(B),g.push(B);let O=new lt,j=new U,he=new Wt,we=new U;E.animated.push({update(ye,De){L.color.set(De==="night"?"#5a7290":De==="dusk"?"#f4c8b6":De==="dawn"?"#f5e3d6":"#f5f8fb"),R.forEach((xe,ce)=>{j.set(xe.x+Math.sin(ye*xe.speed+xe.phase)*1.4,xe.y+Math.cos(ye*.3+xe.phase)*.18,xe.z),we.set(xe.sx,xe.sy,xe.sz),B.setMatrixAt(ce,O.compose(j,he,we))}),B.instanceMatrix.needsUpdate=!0}}),E.finalize({textureKey:"alpine",roughness:.92,ambientParticleColor:"#fff2d2",ambientAlwaysOn:!0})}{let E=y("loft");for(let O=-8.4;O<=9.4;O+=1.2)for(let j=-6.8;j<=8.2;j+=1.2)E.box(O,n+.18,j,1.18,.36,1.18,Math.round(O+j)%2?"#6d747c":"#626972");E.foundationBorder("#596068","#4d545c");for(let O=-8.4;O<=9.4;O+=1.2)E.box(O,n+.64,-6.9,1.18,.56,.34,"#7a7068",0,!0),E.box(O,n+.96,-6.9,1.22,.1,.42,"#979ba0",0,!0);for(let O=-6.4;O<=8;O+=1.2)E.box(-8.5,n+.64,O,.34,.56,1.18,"#7a7068",0,!0),E.box(-8.5,n+.96,O,.42,.1,1.22,"#979ba0",0,!0);[[-7.6,7.2],[7.8,7.2],[8.2,-5.8],[-7.6,-5.8]].forEach(([O,j])=>{E.box(O,n+1.9,j,.1,3.2,.1,"#333b42"),E.glowBox(O,n+3.45,j,.16,.16,.16,"#ffd28a")});for(let O=1;O<8;O++){let j=O/8,he=Math.sin(j*Math.PI)*.42;E.glowBox(-7.6+j*15.4,n+3.4-he,7.2,.12,.12,.12,O%2?"#ffcf82":"#ffe6b3"),E.glowBox(8.2,n+3.4-he,-5.8+j*13,.12,.12,.12,O%2?"#ffe6b3":"#ffcf82")}let L=-9.6,R=-8.6;for(let O of[-.65,.65])for(let j of[-.65,.65])E.box(L+O,n+1.4,R+j,.16,2.8,.16,"#394248");E.box(L,n+2.85,R,2.1,.16,2.1,"#444d54"),E.box(L,n+4.05,R,1.85,2.2,1.85,"#8a684e");for(let O of[3.4,4.05,4.7])E.box(L,n+O,R,1.92,.09,1.92,"#394248");E.box(L,n+5.3,R,2.1,.25,2.1,"#4b555c",0,!0),E.box(L,n+5.6,R,1.3,.35,1.3,"#4b555c",0,!0),[[-15.5,-15.2,4,12.8,3.8,"#47515e","#ffcf87"],[-10.2,-17.5,4.6,16.5,4.2,"#3b4654","#8ce4f2"],[-4.2,-16.8,4.4,14.2,3.8,"#525a66","#ffd694"],[2.2,-18.8,5.2,18.4,4.6,"#394452","#ffca80"],[8.8,-16.2,4.2,13.6,4,"#4c5460","#9ae3eb"],[15.2,-14.8,4.8,15.8,4.2,"#414a57","#ffcf87"],[-18.5,-6.5,4,11.4,4.4,"#4b5461","#ffd694"],[-19.2,1.8,4.4,10.2,4.2,"#3f4956","#8ce4f2"],[18.8,-5.5,4.2,12.6,4.4,"#454f5d","#ffcf87"],[19.6,3.8,4.6,10.6,4,"#3b4654","#ffd694"]].forEach(([O,j,he,we,ye,De,xe],ce)=>{E.box(O,n+we/2,j,he,we,ye,De,0,!0),E.box(O,n+we+.45,j,he*.62,.9,ye*.62,"#313942",0,!0),we>14&&(E.box(O,n+we+1.6,j,.14,1.8,.14,"#6f7782"),E.glowBox(O,n+we+2.55,j,.24,.24,.24,"#ff6b6b"));let Ee=Math.floor(he/.85),Me=Math.floor((we-1.5)/1.15);for(let Le=0;Le<Me;Le++)for(let $=0;$<Ee;$++){if(i($+ce*7,Le,19)<.42)continue;let Ae=O-he/2+.55+$*.82,b=n+1.4+Le*1.12,Oe=i($,Le+ce,23)>.78?"#9be4f0":xe;j<-8&&E.glowBox(Ae,b,j+ye/2+.04,.42,.58,.06,Oe),O<-12&&E.glowBox(O+he/2+.04,b,j-ye/2+.55+$%4*.9,.06,.58,.42,Oe),O>12&&E.glowBox(O-he/2-.04,b,j-ye/2+.55+$%4*.9,.06,.58,.42,Oe)}(ce===1||ce===3)&&E.glowBox(O,n+we+.6,j+ye/2+.08,he*.55,.42,.08,ce===1?"#ff8b7b":"#7ad8e8")});for(let[O,j]of[[-7.4,2.2],[-7.4,5.2],[7.4,4.4],[2.4,7.1]])E.box(O,n+.58,j,1.35,.52,.72,"#7e5d4b",0,!0),E.box(O,n+.98,j,1.15,.44,.54,"#587954",0,!0);E.windowBox(-3.6,-4.78,"#4b555c","#343c42","#597b58","#74926c","#e49d6a","#eed29d"),E.finalize({textureKey:"city",roughness:.88,metalness:.06,ambientParticleColor:"#ffd892",ambientAlwaysOn:!0})}{let H=function(L,R,B,O){let j=Math.floor(B/.65);for(let he=0;he<j;he++)if(E.box(L,n+.32+he*.65,R,.14,.61,.14,he%2?"#698a52":"#77995e"),E.box(L,n+.62+he*.65,R,.17,.05,.17,"#93ad76"),he>j-4)for(let we=0;we<3;we++){let ye=O+we*2.1+he;E.box(L+Math.cos(ye)*.36,n+.5+he*.65,R+Math.sin(ye)*.36,.42,.08,.24,"#587d47",ye,!0)}},E=y("washitsu");E.foundationBorder("#9c9884","#8c8875");for(let L=0;L<11;L++){let R=7.4+L*.72,B=1.25+Math.sin(L*.55)*.9;E.box(R,n+.04,B,.58,.09,.48,L%2?"#8b8d83":"#7c7f76",L*.2,!0)}for(let L=3.5;L<=12.2;L+=.55)for(let R=6.2;R<=12.4;R+=.55){let B=Math.hypot((L-7.8)/4.2,(R-9.2)/3);if(!(B>1))if(B>.84){let O=.12+i(L,R,31)*.22;E.box(L,n+O/2,R,.54,O,.54,i(L,R)>.5?"#7a7d73":"#666b63",0,!0)}else E.box(L,n+.02,R,.55,.04,.55,B<.45?"#3d7474":"#4d8784"),i(L,R,33)>.86&&E.box(L,n+.055,R,.34,.03,.34,"#5d8754"),i(L,R,34)>.94&&E.box(L,n+.045,R,.22,.03,.09,"#e67c4c",.5)}for(let L=0;L<42;L++){let R=L%3,B,O;R===0?(B=-10.5+i(L,61)*20,O=-7.2-i(L,62)*5.2):R===1?(B=-8.2-i(L,63)*4.6,O=-6+i(L,64)*13.5):(B=8.4+i(L,65)*4.5,O=-6.5+i(L,66)*5.2),H(B,O,3.8+i(L,67)*3.4,L)}E.broadleafTree(-6.5,-8.5,1.15,77,["#b84f3f","#cc664b","#d98256","#9a3f34","#e3a26b"],"#5c4738"),E.broadleafTree(8.2,-6.5,1,78,["#b84f3f","#cc664b","#d98256","#9a3f34"],"#5c4738");for(let[L,R,B]of[[-4.2,7.8,1.2],[-1.2,8.6,.9],[-8.2,7.2,1.15]])E.box(L,n+.36*B,R,1.1*B,.72*B,.85*B,"#777b74",.3,!0),E.box(L,n+.74*B,R,.8*B,.1*B,.62*B,"#658454",.3,!0);E.stoneLantern(-7.4,5.4,1,"#a8a596","#7a796e","#ffdfa2"),E.stoneLantern(8.5,4.6,.95,"#a8a596","#7a796e","#ffdfa2"),E.stoneLantern(-4.5,-5.6,.88,"#a8a596","#7a796e","#ffdfa2"),E.windowBox(-3.6,-4.78,"#997b4c","#635b3e","#5d7d4b","#789862","#d96b52","#f0e2c6"),E.finalize({textureKey:"zen",roughness:.97,ambientParticleColor:"#ffdca0"})}let x=document.createElement("canvas");x.width=x.height=32;let T=x.getContext("2d"),w=T.createRadialGradient(16,16,1,16,16,15);w.addColorStop(0,"rgba(255,255,230,1)"),w.addColorStop(.35,"rgba(255,232,165,0.85)"),w.addColorStop(1,"rgba(255,210,120,0)"),T.fillStyle=w,T.fillRect(0,0,32,32);let P=new hi(x),I=42,W=[],Y=[],z=new Float32Array(I*3);for(let E=0;E<I;E++){let H,L,R=0;do E<18?(H=-7+i(E,61)*16,L=6.8+i(E,62)*6.5):E<30?(H=-14+i(E,63)*8,L=-5+i(E,64)*14):(H=6.8+i(E,65)*8,L=-4+i(E,66)*14);while(s(H,L,.5)&&++R<12);let B=n+.55+i(E,67)*2.1;W.push(H,B,L),Y.push(i(E,68)*Math.PI*2),z[E*3]=H,z[E*3+1]=B,z[E*3+2]=L}let se=new Et;se.setAttribute("position",new hn(z,3).setUsage(Uc));let ae=new zs({map:P,color:"#ffe4a2",size:4.8,sizeAttenuation:!1,transparent:!0,opacity:.85,depthWrite:!1,blending:_o}),ee=new Ja(se,ae);ee.frustumCulled=!1,ee.visible=!1,e.add(ee),m.push(se),v.push(ae);function re(E){let H=se.attributes.position;for(let L=0;L<I;L++){let R=Y[L];H.array[L*3]=W[L*3]+Math.sin(E*.45+R)*.42,H.array[L*3+1]=W[L*3+1]+Math.sin(E*.62+R*1.7)*.24,H.array[L*3+2]=W[L*3+2]+Math.cos(E*.38+R*2.1)*.36}H.needsUpdate=!0,ae.opacity=.55+.3*Math.sin(E*.9)}let ie=new pn({color:"#9fbcc3",roughness:.18,metalness:.12,transparent:!0,opacity:.58});v.push(ie);let oe=[[8.7,6.5,.8],[10.9,10.6,1.1],[7.7,3.2,.7],[-8.2,6.9,1.2],[3.8,8.8,.7],[-4.5,9.8,.9],[11.8,-.7,1.1],[-8.7,-.9,.8],[13,7.6,.9],[5.2,-6.2,.8]],ue=new In(t,ie,oe.length*3),K=new lt,fe=new U,ve=new Wt,Ce=new U;oe.forEach(([E,H,L],R)=>{for(let B=0;B<3;B++)fe.set(E+(B-1)*.23*L,n+(o(E,H)<1.1?.064:.015),H+B%2*.17),Ce.set((B===1?1.25:.75)*L,.01,.42*L),ue.setMatrixAt(R*3+B,K.compose(fe,ve,Ce))}),ue.computeBoundingSphere(),e.add(ue),g.push(ue);let Ue=new pn({color:"#edf3ef",roughness:1,transparent:!0,opacity:.66,depthWrite:!1});v.push(Ue);let Be=new In(t,Ue,15);[[-19,9.5,-27],[-3,12.5,-32],[19,11.2,-25]].forEach(([E,H,L],R)=>{for(let B=0;B<5;B++)fe.set(E+(B-2)*1.7,H+B%2*.55,L+B%3*.35),Ce.set(3,.58+i(R,B)*.55,1.6),Be.setMatrixAt(R*5+B,K.compose(fe,ve,Ce))}),Be.computeBoundingSphere(),e.add(Be),g.push(Be);let be=new Kt({color:"#d6e7f1",transparent:!0,opacity:.6,depthWrite:!1});v.push(be);let Pe=new In(t,be,640);Pe.instanceMatrix.setUsage(Uc),Pe.frustumCulled=!1,e.add(Pe),g.push(Pe);let Ne=new U(0,0,1),Xe=Array.from({length:640},(E,H)=>{let L,R,B=0;do L=i(H,11,B)*40-19,R=i(H,12,B++)*40-17;while(s(L,R,.8));return{x:L,z:R,phase:i(H,13),size:.72+i(H,14)*.55}}),Ve="clear",N="day",D="classic",Q=0,X=0;function C(E){let H=Ve==="snow",L=H?.072:Ve==="storm"?.94:.66;for(let R=0;R<X;R++){let B=Xe[R],O=(B.phase+E*L)%1;fe.set(B.x+(H?Math.sin(E*.8+R)*.18:0),n+.06+(1-O)*10.5,B.z),H?(Ce.setScalar(.066*B.size),ve.setFromAxisAngle(Jt.DEFAULT_UP,E*.22+R)):(Ce.set(.017,(Ve==="storm"?.52:.35)*B.size,.017),ve.setFromAxisAngle(Ne,-.12)),Pe.setMatrixAt(R,K.compose(fe,ve,Ce))}Pe.instanceMatrix.needsUpdate=!0}function k(){let E=u[D]||u.classic;for(let[we,ye]of Object.entries(u))ye.group.visible=we===D;let H=Ve==="snow",L=["rain","storm"].includes(Ve),R=N==="night",B=["cloudy","rain","storm","snow","mist"].includes(Ve),O=D==="coastal";p.map=H&&!O?l.snow:l[E.textureKey],p.needsUpdate=!0;let j=H&&!O?"#ffffff":L?O?"#6e9aa8":"#a2b9bc":Ve==="mist"?"#d7e2db":R&&O?"#436d82":R&&D==="french"?"#6c7f99":R&&D==="loft"?"#4e5663":N==="dusk"&&O?"#d8b4a6":E.lawnTint;p.color.set(j),p.roughness=O?.28:L?.62:.96,p.metalness=O?.16:0,E.material.color.set(L?"#b5c5ca":"#ffffff"),E.material.roughness=L?Math.max(.55,E.roughness-.25):E.roughness,E.snowCaps.visible=H,E.glowMesh&&(E.glowMesh.visible=!0,E.glowMat.color.set(R?"#ffffff":N==="dusk"?"#fff2d8":"#d8d0be")),ue.visible=L&&!O,Be.visible=B||D==="french",Ue.color.set(R?"#748799":Ve==="storm"?"#8c9da7":Ve==="rain"?"#becdd2":N==="dusk"?"#f2cfc0":"#e9f0f0"),Ue.opacity=Ve==="mist"?.35:.68,X=H?240:Ve==="storm"?640:L?430:0,Pe.visible=X>0,Pe.count=X,be.color.set(H?"#ffffff":R?"#b1c5df":"#d6e7f1"),be.opacity=H?.9:Ve==="storm"?.63:.5,ae.color.set(E.ambientParticleColor);let he=!["rain","storm","snow"].includes(Ve);ee.visible=he&&(N==="night"||N==="dusk"||E.ambientAlwaysOn),E.animated.forEach(we=>we.update(Q,N)),C(Q)}function Z(E){let H=Object.hasOwn(u,E)?E:"classic";H===D&&u[H].group.visible||(D=H,k())}function G(E,H){Ve=E,N=H,k()}return Z("classic"),G("clear","day"),{setWorld:Z,setWeather:G,tick(E){let H=u[D]||u.classic,L=H.animated.length>0;return!X&&!ee.visible&&!L?!1:(Q=E,X&&C(E),ee.visible&&re(E),L&&H.animated.forEach(R=>R.update(E,N)),!0)},getState(){let E=u[D]||u.classic;return{worldStyle:D,condition:Ve,light:N,particles:X,elapsed:Q,snowCover:E.snowCaps.visible,wetGround:ue.visible,clouds:Be.visible,fireflies:ee.visible}},dispose(){e.removeFromParent(),g.forEach(E=>E.dispose()),m.forEach(E=>E.dispose()),v.forEach(E=>E.dispose()),Object.values(l).forEach(E=>E.dispose()),P.dispose()}}}window.PrivateCompanionHomeRoom3D=(()=>{let r=new WeakMap,e={calendar:{label:"生活日历",target:[-5.2,2.4,-2.85],position:[3.1,5.4,5.1],fov:38},desk:{label:"日记与便签",target:[-3.7,1.35,-3.25],position:[2.3,6.4,4.5],fov:36},shelf:{label:"故事书架",target:[-4.8,1.9,-.3],position:[5.2,4.8,5.8],fov:37},wardrobe:{label:"衣柜 · 房间陈设",target:[-.25,1.9,-3.2],position:[5.9,4.6,6.3],fov:35},bed:{label:"睡眠与梦境",target:[3.8,.9,-2.1],position:[9.4,6.1,6.3],fov:36},radio:{label:"见闻电台",target:[-4.8,1,3],position:[3.5,3.7,9.1],fov:36},garden:{label:"慢慢成长",target:[4.35,.9,2.95],position:[9.9,4.3,10.5],fov:34},game:{label:"游戏伴侣"},image:{label:"生图工作室"},together:{label:"在一起"},art:{label:"相框与照片"}},t={desk:"窗边书桌",shelf:"故事书架",wardrobe:"衣柜",bed:"床与床头柜",radio:"电台边柜",garden:"阶梯花架",lounge:"阅读扶手椅",readingLamp:"落地灯",stool:"茶几",rug:"编织地毯",game:"游戏伴侣摆件",image:"生图摆件",together:"在一起电话",calendar:"生活挂历",art:"植物装饰画"},n={floor:"地面","back-wall":"后墙","left-wall":"左墙"},i=["back-wall","left-wall"],s={game:{chess:{label:"双人棋桌",surfaces:["floor"]},arcade:{label:"复古街机",surfaces:["floor"]},console:{label:"游戏挂屏",surfaces:i}},image:{camera:{label:"三脚架相机",surfaces:["floor"]},instant:{label:"拍立得展台",surfaces:["floor"]},gallery:{label:"照片挂架",surfaces:i}},together:{telephone:{label:"转盘电话柜",surfaces:["floor"]},wallPhone:{label:"壁挂电话",surfaces:i}},calendar:{calendar:{label:"便签挂历",surfaces:i}},art:{botanical:{label:"植物装饰画",surfaces:i}}},a={minX:-5.62,maxX:5.7,minZ:-4.2,maxZ:5.46,wallTop:4.65,lowWallTop:1.38,lowWallStart:1.62},o={oak:"原木日常",cream:"奶油轻居",ink:"墨蓝复古",rattan:"日式藤编",walnut:"胡桃中古",loft:"工业拼搭",blossom:"樱色软装",nordic:"北欧几何"},c=["rattan","walnut","loft","blossom","nordic"],l={oak:{note:"温润木色，保留熟悉的生活细节。",models:["窗边书桌","开放书格","竖纹双门柜","木栅床头","格栅边柜","阶梯花架","木扶手阅读椅","层叠布罩灯","编织矮茶几","椭圆织毯"]},cream:{note:"浅色饰面和饱满轮廓，让角落更轻柔。",models:["浅木围板桌","错层书格","素面分格柜","三片软包床","浅色包边柜","方柱花架","宽背软椅","方筒布罩灯","奶油方茶几","奶油条纹毯"]},ink:{note:"墨蓝与暖金搭配，点缀复古细节。",models:["金属脚书桌","宽檐书架","金线双门柜","高低栅格床","金边收音柜","细脚花架","高背阅读椅","锥形层叠灯","金脚矮茶几","墨蓝织纹毯"]},rattan:{note:"藤编格纹、细木框与竹节，带一点庭院气息。",models:["藤编抽屉桌","竹格书架","藤芯双门柜","藤编屏风床","藤编唱片柜","竹梯花架","藤背休闲椅","竹编宫灯","藤篮茶几","流苏草编毯"]},walnut:{note:"深胡桃木、收分轮廓与黄铜细节。",models:["中古抽屉桌","胡桃分区书柜","雕线胡桃柜","翼形木床头","中古唱片柜","胡桃陈列架","翼背扶手椅","琥珀蘑菇灯","椭圆双层茶几","复古菱格毯"]},loft:{note:"深色钢架、铆钉和交叉撑杆，结构清晰利落。",models:["钢架工作台","桁架书架","铆钉储物柜","钢管框架床","铆钉器材柜","钢架植物台","悬臂框架椅","折臂工作灯","框架工作茶几","拼色方格毯"]},blossom:{note:"樱粉软包和花瓣轮廓，配细腻的浅色木脚。",models:["樱色梳写桌","花瓣顶书架","花窗双门柜","花瓣软包床","樱色小边柜","花瓣托盘架","花瓣靠背椅","花苞落地灯","花瓣矮茶几","花朵簇绒毯"]},nordic:{note:"白蜡木、鼠尾草绿与几何留白，轻巧通透。",models:["A 字支架桌","几何分格架","拼色平板柜","三角拼板床","拼色几何柜","A 字花架","曲折木框椅","三脚折纸灯","三脚圆茶几","山形几何毯"]}},d={rattan:{wood:"#c6a16a",edge:"#876740",accent:"#91a17a",dark:"#596d4d",light:"#d6c59c",fabric:"#cebd92",rose:"#bb8765"},walnut:{wood:"#76503a",edge:"#48392f",accent:"#986d46",dark:"#543f34",light:"#bc996e",fabric:"#ad845f",rose:"#ba754f"},loft:{wood:"#b49a79",edge:"#38474b",accent:"#72888a",dark:"#3d4e53",light:"#b9c4bf",fabric:"#879b98",rose:"#c68a50"},blossom:{wood:"#e1c6ad",edge:"#a48a7c",accent:"#d99fac",dark:"#9c6c80",light:"#f0c6ca",fabric:"#e2b1bc",rose:"#b66f89"},nordic:{wood:"#d0b589",edge:"#786e58",accent:"#91a899",dark:"#506b63",light:"#e4eadb",fabric:"#adc2b5",rose:"#c29569"}},p={classic:{label:"庭院木屋",materials:"暖木花庭 · 绿墙裙 · 拱架花园",note:"熟悉且温润的原木小屋，窗外是花架、石径与漫步的阳光。"},cabin:{label:"森林木屋",materials:"深林松杉 · 溪流木桥 · 外露木梁",note:"隐于深林松涛与林间溪畔的横木小屋，窗外萤光点点。"},coastal:{label:"海畔白屋",materials:"碧海灯塔 · 蓝白花砖 · 百叶窗",note:"坐落海角崖边的白灰小屋，木栈道伸向波光粼粼的海面。"},french:{label:"山巅云屋",materials:"雪峰云海 · 法式线板 · 拱形观景窗",note:"云海与雪峰环绕的山巅石台，晨昏时分云雾在窗沿流动。"},loft:{label:"城市天台",materials:"天际霓虹 · 红砖水泥 · 钢格窗",note:"俯瞰城市天际线的红砖阁楼天台，夜幕降临时万家灯火亮起。"},washitsu:{label:"竹林和室",materials:"竹影红枫 · 枯山水 · 榻榻米纸窗",note:"细木格与柔光纸窗，窗外是竹林、锦鲤池与静谧枯山水。"}},f={washitsu:{wall:"#e4dfc9",lower:"#d2c9aa",wood:"#a88855",edge:"#635b3e",accent:"#788369",floor:["#b7b185","#c9c39a","#c1bb90"]},loft:{wall:"#b87961",lower:"#a96e57",wood:"#796955",edge:"#3e4b4d",accent:"#617a7b",floor:["#a7aaa1","#b5b7ad","#aeb2a7"]},french:{wall:"#f2e9da",lower:"#e4d8c2",wood:"#d9c7a9",edge:"#b59b77",accent:"#b8b89e",floor:["#bf9870","#d1b18b","#c8a67f"]},coastal:{wall:"#f0f0df",lower:"#e3e9dd",wood:"#5e8d9b",edge:"#3d6f84",accent:"#74a0ad",floor:["#e5dfc7","#f0e9d6","#dcd5bd"]},cabin:{wall:"#b28b60",lower:"#ac8056",wood:"#7e5c3f",edge:"#543f30",accent:"#799079",floor:["#b88d5f","#c6a173","#ac8257"]}},m={classic:{sky:{day:"#c7d6d8",dawn:"#e0dacc",dusk:"#dcc8bb",night:"#253a49"},fog:[27,66],hemiSky:{day:"#e9f2ef",dawn:"#e9e2d9",dusk:"#f0d8cf",night:"#b6cce6"},hemiGround:{day:"#6d5c46",dawn:"#6b5a4a",dusk:"#6d5347",night:"#4d4a55"},sunColor:{day:"#ffe0b0",dawn:"#ffd9a3",dusk:"#ffb27a",night:"#a8c9ef"},sunScale:1,hemiScale:1,fillTint:"#cfe3e7",rimTint:"#c9e0e2",lampBoost:1,exposure:1.05},cabin:{sky:{day:"#9cb5a4",dawn:"#c8d0be",dusk:"#9e9888",night:"#172926"},fog:[18,50],hemiSky:{day:"#c5ded0",dawn:"#dbe2ce",dusk:"#d7c9b3",night:"#82ada2"},hemiGround:{day:"#44543c",dawn:"#4c5640",dusk:"#4d4234",night:"#29352b"},sunColor:{day:"#f3e7b8",dawn:"#ffe0a8",dusk:"#f4a86e",night:"#8ec4be"},sunScale:.78,hemiScale:.94,fillTint:"#9ec2b0",rimTint:"#a8cfba",lampBoost:1.42,exposure:1.02},coastal:{sky:{day:"#a6d4e6",dawn:"#ebd9cd",dusk:"#e6b39c",night:"#1c334b"},fog:[30,82],hemiSky:{day:"#dff4ff",dawn:"#f7e5d9",dusk:"#f7cbb6",night:"#9ec4ea"},hemiGround:{day:"#528a99",dawn:"#6d7b85",dusk:"#78696c",night:"#2c4c63"},sunColor:{day:"#fff0cb",dawn:"#ffdbad",dusk:"#ff9b6b",night:"#b4d6ff"},sunScale:1.12,hemiScale:1.08,fillTint:"#a6dce8",rimTint:"#b8e6f2",lampBoost:.95,exposure:1.08},french:{sky:{day:"#bed4e8",dawn:"#e9d7d3",dusk:"#d8b4bc",night:"#1d2942"},fog:[24,72],hemiSky:{day:"#e8f2fc",dawn:"#f7e4df",dusk:"#efd0d5",night:"#a8bee6"},hemiGround:{day:"#8e99a6",dawn:"#8f848c",dusk:"#827380",night:"#434c63"},sunColor:{day:"#fff4dc",dawn:"#ffd8c2",dusk:"#ffab8f",night:"#bfd4ff"},sunScale:1.08,hemiScale:1.04,fillTint:"#d4e3f5",rimTint:"#e2eeff",lampBoost:1.08,exposure:1.07},loft:{sky:{day:"#aebbc7",dawn:"#d6c4c6",dusk:"#7e7894",night:"#141a2b"},fog:[22,64],hemiSky:{day:"#d4dde6",dawn:"#e8d6d8",dusk:"#b6a9cf",night:"#7b91c4"},hemiGround:{day:"#585a64",dawn:"#625861",dusk:"#5a4d5c",night:"#33364a"},sunColor:{day:"#ffe2be",dawn:"#ffcaa6",dusk:"#ff8c66",night:"#8cb3e8"},sunScale:.9,hemiScale:.9,fillTint:"#9eb8d6",rimTint:"#c8a3d9",lampBoost:1.55,exposure:1.04},washitsu:{sky:{day:"#c7d4ca",dawn:"#e3dcd0",dusk:"#d5bfb2",night:"#1e2e30"},fog:[20,56],hemiSky:{day:"#e5eee6",dawn:"#eee6d8",dusk:"#ebd4c4",night:"#9ab8be"},hemiGround:{day:"#6b6e56",dawn:"#6c6554",dusk:"#67574c",night:"#3b4340"},sunColor:{day:"#ffebc4",dawn:"#ffe0b2",dusk:"#f5aa7a",night:"#a6c5cc"},sunScale:.88,hemiScale:1,fillTint:"#c8ddd2",rimTint:"#d5e4d8",lampBoost:1.25,exposure:1.03}},v={classic:"classic",courtyard:"classic",forest:"cabin",cabin:"cabin",ocean:"coastal",sea:"coastal",coastal:"coastal",mountain:"french",peak:"french",french:"french",city:"loft",urban:"loft",loft:"loft",zen:"washitsu",bamboo:"washitsu",washitsu:"washitsu"},g=[{label:"01 / 越过屋檐 · 俯冲入室",points:[[0,18,2],[8,12,10],[6,5,9],[3,2.3,6]],target:[0,1,0],fovs:[46,50,58,64],bank:-.075,seconds:8},{label:"02 / 桌沿掠影 · 推拉变焦",anchor:"desk",points:[[2.5,2.1,4.1],[1.2,1.8,2.8],[-.4,2.7,2.9],[-1,4.6,4.8]],target:[0,1.4,.1],fovs:[50,67,54,36],bank:.045,seconds:8},{label:"03 / 书脊长廊 · 横移掠过",anchor:"shelf",points:[[-2,2.5,4.3],[0,1.85,3.6],[2.3,2.7,4]],target:[0,1.8,.1],fovs:[55,62,49],bank:-.035,seconds:7},{label:"04 / 床边低语 · 半环绕升起",anchor:"bed",points:[[-.7,1.8,4.5],[-1.8,2.4,4.1],[-2.8,3.5,2.8],[-1.6,6,1.4]],target:[0,.9,0],fovs:[59,57,50,43],bank:.075,seconds:8},{label:"05 / 叶间光线 · 低位环绕",anchor:"garden",points:[[2.4,1.7,3],[0,2.1,3.1],[-2.1,1.7,2.2],[-2.4,3.8,.6]],target:[0,1,0],fovs:[55,63,58,46],bank:-.06,seconds:7},{label:"06 / 一间生活 · 螺旋拉远",points:[[0,8,7],[-1,16,9],[12.9,12.2,15.1]],target:[0,1.15,0],fovs:[48,44,38],bank:.06,seconds:7}],u={wood:"#a9764f",edge:"#77553f",oak:"#d0a574",cream:"#f5ecd9",paper:"#fff6df",teal:"#507e7a",tealLight:"#7bada1",tealDark:"#365f5a",rose:"#c47465",mustard:"#d6ad55",navy:"#435369",green:"#657c45",leaf:"#91a768",dark:"#303e3d",brass:"#d7b66c"},y=(T,w,P)=>{let I=parseInt(T.slice(1),16),W=parseInt(w.slice(1),16),Y=z=>Math.round((I>>z&255)*(1-P)+(W>>z&255)*P);return"#"+(Y(16)<<16|Y(8)<<8|Y(0)).toString(16).padStart(6,"0")};function x(T,w={}){var $d;let P=structuredClone(e),I={...t},W=structuredClone(s),Y=new Map,z=new Map,se=new Map,ae={},ee=new Set,re=new Set,ie=0,oe=0,ue=null,K=new Wa,fe=new cn(38,1,.1,110),ve=new kc({antialias:!0,powerPreference:"high-performance"});ve.setPixelRatio(Math.min(window.devicePixelRatio||1,1.65)),ve.shadowMap.enabled=!0,ve.shadowMap.type=qr,ve.shadowMap.autoUpdate=!1,ve.shadowMap.needsUpdate=!0,ve.outputColorSpace=Qt,ve.toneMapping=vo,ve.toneMappingExposure=1.05,T.replaceChildren(ve.domElement),ve.domElement.setAttribute("aria-label","体素小屋。可拖动旋转、滚轮缩放，也可使用下方家具按钮浏览内容。");let Ce=new Vc(fe,ve.domElement);Ce.enableDamping=!0,Ce.dampingFactor=.085,Ce.enablePan=!1,Ce.minDistance=1.5,Ce.maxDistance=36,Ce.minPolarAngle=.06,Ce.maxPolarAngle=Math.PI*.49,Ce.minAzimuthAngle=-.17,Ce.maxAzimuthAngle=Math.PI*.59;let Ue=new dn(1,1,1),Be=new pn({roughness:.94,metalness:.02}),be=document.createElement("canvas");be.width=be.height=128;let Pe=be.getContext("2d"),Ne=Pe.createRadialGradient(64,64,5,64,64,64);Ne.addColorStop(0,"rgba(0,0,0,.58)"),Ne.addColorStop(.52,"rgba(0,0,0,.30)"),Ne.addColorStop(.82,"rgba(0,0,0,.08)"),Ne.addColorStop(1,"rgba(0,0,0,0)"),Pe.fillStyle=Ne,Pe.fillRect(0,0,128,128);let Xe=new hi(be),Ve=new Kt({map:Xe,color:"#2c2118",transparent:!0,opacity:.26,depthWrite:!1,toneMapped:!1}),N=new Sn(1,1),D=new ln(new U(0,-1,0),-1.05),Q=ve.clippingPlanes.slice(),X=ve.shadowMap.enabled,C=1,k=new Map,Z=[],G={},E=[],H={},L={},R={},B={},O=new lt,j=new Wt,he=new U,we=new U,ye=new ke,De=0;function xe(h,_=0,S=0,M=0,A=0,te=K){let V=new Zt;return V.position.set(_,S,M),V.rotation.y=A,V.userData.station=h,te.add(V),V}function ce(h){let _=h.userData.station,S=xe(_,0,0,0,0,h);return(L[_]||(L[_]=[])).push(S),S}let Ee=xe(""),Me=xe(""),Le=xe(""),$=xe(""),Ae=xe("");function b(h,_,S,M,A,te,V,ne=u.oak,de=0,Te=0){k.has(h)||k.set(h,[]),k.get(h).push({x:_,y:S,z:M,w:A,h:te,d:V,tint:ne,ry:de,rz:Te}),De++}function Oe(h,_,S,M,A,te){b(h,_,S,M,A,A,A,te)}function Qe(h,_,S,M,A=1){for(let te=0;te<4;te++)b(h,_,S+(.08+te*.13)*A,M,(.36+te*.055)*A,.13*A,(.36+te*.055)*A,te===3?u.cream:u.rose);b(h,_,S+.48*A,M,.37*A,.055*A,.37*A,u.edge);for(let te=0;te<7;te++){let V=te*2.4,ne=.72+te%3*.22;for(let de=0;de<5;de++){let Te=de/4;Oe(h,_+Math.cos(V)*Te*.34*A,S+(.48+ne*Te*.64)*A,M+Math.sin(V)*Te*.34*A,.105*A,u.tealDark)}for(let de=-1;de<=1;de++)for(let Te=0;Te<3;Te++)Oe(h,_+(Math.cos(V)*.34+de*.1)*A,S+(.48+ne*.64+Te*.085)*A,M+(Math.sin(V)*.34+Te*.025)*A,.13*A,(te+Te)%2?u.green:u.leaf)}}function Ke(h,_,S,M,A,te=.64,V=.16){b(h,_,S+te/2,M,V,te,.43,A),b(h,_,S+te/2,M+.221,V*.62,.024,.012,u.brass),b(h,_,S+te-.09,M+.221,V*.72,.022,.012,u.paper),b(h,_,S+te-.015,M,V*.7,.018,.38,u.paper)}function ze(h,_,S,M,A=1){b(h,_,S+.06*A,M,.48*A,.12*A,.48*A,u.brass),b(h,_,S+.4*A,M,.075*A,.65*A,.075*A,u.edge);for(let te=0;te<5;te++){let V=(.68-te*.075)*A;b(h,_,S+(.6+te*.085)*A,M,V,.087*A,V,te%2?"#e8ca87":"#f9dc9f")}}function rt(h,_,S=u.cream,M=u.teal,A=u.oak){b(h,0,1.43,_+.06,3.96,.07,.075,A);for(let te of[-1,1])for(let V=0;V<5;V++)Oe(h,te*(1.2+V*.2),1.43,_+.12,.045,u.brass);for(let te of[-1,1]){for(let V=0;V<3;V++){let ne=te*(1.31+V*.145);b(h,ne,-.02,_+.13+V%2*.012,.145,2.52-V*.035,.072,V%2?S:u.paper),b(h,ne-.078,-.62,_+.17,.022,2.4,.012,y(u.edge,S,.35))}b(h,te*1.43,-1.3,_+.15,.53,.065,.1,S),b(h,te*1.43,-1.34,_+.16,.55,.04,.11,y(u.edge,S,.3)),b(h,te*1.43,-.55,_+.17,.47,.075,.13,M),b(h,te*1.43,-.51,_+.2,.13,.16,.04,u.brass)}}b(Ee,0,-.43,.6,12.05,.54,10.45,u.tealDark),b(Ee,0,-.14,.6,12.14,.13,10.52,u.edge);for(let h=0;h<34;h++)for(let _=0;_<9;_++){let S=-5.98+_*1.51+(h%2?-.74:0),M=Math.max(-5.98,S),A=Math.min(5.98,S+1.49);if(A<=M)continue;let te=-4.43+h*.3,V=["#cda374","#d6af82","#c49b6d","#dfbb90","#d1a97a"][(h*3+_)%5];b(Me,(M+A)/2,-.043,te,A-M,.065,.286,V);for(let ne=0;ne<3;ne++)b(Me,(M+A)/2+(ne-1)*.07,-.008,te+(ne-1)*.063,(A-M)*.68,.003,.008,h%2?"#bb9365":"#c59e72")}for(let h=-5.7;h<5.9;h+=.3)for(let _=.16;_<4.8;_+=.3)h>-5.2&&h<-1.95&&_>1.6&&_<4.25||b(Le,h,_,-4.47,.294,.294,.22,_<1.45?"#7d9b90":["#e6dfca","#eae3d0","#e2dbc7"][Math.abs(Math.round(h*10+_*10))%3]);for(let h=-4.4;h<5.7;h+=.3)for(let _=.15;_<(h>1.7?1.48:4.8);_+=.3)b($,-5.9,_,h,.22,.293,.294,_<1.5?"#76948c":"#e5dfcd");for(let h of[.18,1.48,4.8])b(Le,0,h,-4.29,12,.1,.13,h===4.8?u.cream:u.tealDark);for(let h of[.18,1.48])b($,-5.72,h,.6,.13,.1,10.2,u.tealDark);b($,-5.88,4.8,-1.35,.33,.12,6.1,u.cream);for(let h=-5.5;h<5.8;h+=.55)b(Le,h,.83,-4.27,.05,1.16,.08,"#adc0aa");for(let h=-4.2;h<5.7;h+=.55)b($,-5.74,.83,h,.08,1.16,.05,"#adc0aa");let yt=xe("",-3.6,2.94,-4.45),q=xe("",0,0,0,0,yt);for(let h of[-1.65,0,1.65])b(q,h,0,.06,.11,2.83,.23,u.cream);for(let h of[-1.39,0,1.39])b(q,0,h,.07,3.43,.11,.24,u.cream);b(q,0,-1.48,.29,3.7,.14,.68,u.oak);for(let h of[-1,1])for(let _=0;_<6;_++)b(q,h*(1.46+_*.085),-.02,.3+_%2*.065,.095,3.1-_*.025,.12,_%2?"#ecd8b8":"#fff0d0");rt(q,.34,u.cream,u.teal,u.oak),Qe(yt,-1.05,-1.4,.33,.48);let it=xe("",0,0,0,0,yt);b(it,.7,-1.38,.41,.16,.3,.12,u.brass),b(it,.7,-1.24,.41,.1,.06,.1,u.mustard),b(it,.94,-1.38,.41,.06,.22,.06,u.cream),b(it,1.18,-1.39,.41,.32,.035,.23,u.teal),b(it,1.18,-1.355,.41,.29,.03,.2,u.rose),b(it,1.18,-1.32,.41,.24,.03,.16,u.paper);let We=new pn({color:"#d7e9e7",roughness:.16,metalness:0,transparent:!0,opacity:.13,depthWrite:!1,side:Ln}),tt=new Sn(3.16,2.62),Qn=new wt(tt,We);Qn.position.set(-3.6,2.93,-4.415),Qn.renderOrder=0,K.add(Qn);for(let[h,_,S,M,A,te,V]of[[0,.075,-4.325,11.86,.13,.07,u.cream],[-5.755,.075,.62,.07,.13,10.02,u.cream],[0,.148,-4.325,11.86,.022,.082,u.edge],[-5.755,.148,.62,.082,.022,10.02,u.edge],[0,4.735,-4.325,11.86,.055,.06,u.cream],[-5.76,2.4,-4.33,.055,4.55,.055,u.cream],[-5.17,2.93,-4.47,.072,2.7,.22,u.cream],[-1.98,2.93,-4.47,.072,2.7,.22,u.cream],[-3.575,4.235,-4.47,3.26,.075,.22,u.cream],[-3.575,1.61,-4.47,3.26,.075,.22,u.cream],[-5.16,2.93,-4.345,.018,2.74,.028,u.edge],[-1.99,2.93,-4.345,.018,2.74,.028,u.edge],[-3.575,4.242,-4.345,3.26,.018,.028,u.edge]])b(Ae,h,_,S,M,A,te,V);let Nt={x:1.38,y:3.36,z:-4.31,cell:.071};for(let h=-3;h<=3;h++)for(let _=-3;_<=3;_++){let S=Math.hypot(_,h);S>3.22||b(Ae,Nt.x+_*Nt.cell,Nt.y+h*Nt.cell,Nt.z,Nt.cell-.006,Nt.cell-.006,.035,S>2.55?u.edge:u.paper)}b(Ae,Nt.x,Nt.y+.035,Nt.z+.022,.022,.16,.018,u.dark),b(Ae,Nt.x+.045,Nt.y,Nt.z+.022,.12,.022,.018,u.dark),Oe(Ae,Nt.x,Nt.y,Nt.z+.028,.034,u.brass),b(Ae,Nt.x,Nt.y+.25,Nt.z,.026,.09,.022,u.brass);for(let h of[2,4.35,5.28]){b(Ae,-5.66,1.61,h,.18,.16,.18,"#b46f4f"),b(Ae,-5.66,1.7,h,.14,.022,.14,"#594331");for(let _=0;_<3;_++)b(Ae,-5.7+_*.04,1.77+_*.055,h,.075,.1,.075,_%2?u.leaf:u.tealLight);h!==4.35&&b(Ae,-5.66,1.87,h,.1,.05,.1,u.rose)}for(let[h,_]of[[2.22,.92],[5.12,.84]]){b(Ae,h,3.2,-4.3,_,.055,.2,u.oak);for(let S of[-1,1])b(Ae,h+S*(_/2-.07),3.08,-4.33,.05,.18,.06,u.edge)}for(let h=0;h<4;h++)b(Ae,1.88+h*.16,3.31,-4.3,.13,.17-h*.018,.18,[u.teal,u.rose,u.mustard,u.paper][h]);b(Ae,2.5,3.35,-4.3,.16,.14,.16,"#b46f4f"),b(Ae,2.5,3.45,-4.3,.22,.05,.22,u.leaf),b(Ae,5.12,3.31,-4.3,.22,.16,.18,"#b46f4f"),b(Ae,5.12,3.43,-4.3,.26,.07,.22,u.leaf),b(Ae,5.36,3.32,-4.3,.11,.22,.12,u.brass),b(Ae,5.36,3.45,-4.3,.08,.08,.08,u.mustard);let Bt=G.desk=xe("desk",-3.7,0,-3.45),nr=ce(Bt);b(Bt,0,1.22,0,3.3,.18,1.3,u.oak);for(let h=0;h<11;h++)b(Bt,-1.49+h*.298,1.318,0,.285,.017,1.27,h%3?"#d8b68b":"#c9a779");for(let h of[-1.42,1.42])for(let _ of[-.46,.46])b(nr,h,.58,_,.14,1.16,.14,u.edge);for(let h=0;h<3;h++)b(nr,1.03,.43+h*.25,.02,.68,.235,1,u.teal),b(nr,1.03,.43+h*.25,.55,.19,.05,.06,u.brass);for(let h of[-1,1]){b(Bt,h*.3-.12,1.365,.07,.59,.055,.76,u.rose,0,h*.045);for(let _=0;_<4;_++)b(Bt,h*.29-.12,1.397+_*.009,.07,.54,.008,.7,u.paper,0,h*.035);for(let _=0;_<6;_++)b(Bt,h*.29-.12,1.442,-.17+_*.073,.38,.007,.012,"#acb3a0")}b(Bt,.5,1.37,.28,.04,.045,.57,u.navy,-.26),ze(Bt,-1.13,1.32,-.24,.76),b(Bt,.77,1.49,-.36,.26,.34,.26,u.cream);for(let h=0;h<4;h++)b(Bt,.69+h*.05,1.76,-.37,.027,.41,.03,h%2?u.rose:u.navy,0,(h-1)*.1);for(let h=0;h<3;h++)b(Bt,.34+h*.02,1.35+h*.028,-.42,.3,.023,.23,[u.mustard,u.rose,u.tealLight][h]);b(Bt,-1.34,1.42,.32,.17,.22,.17,u.cream),b(Bt,-1.45,1.47,.32,.05,.08,.05,u.cream),b(Bt,-1.34,1.53,.32,.12,.02,.12,u.edge),b(Bt,1.34,1.38,-.5,.38,.055,.29,u.teal),b(Bt,1.34,1.435,-.5,.34,.045,.26,u.rose),b(Bt,1.34,1.49,-.5,.28,.045,.22,u.paper);let di=xe("desk",-.4,0,1.27,-.18,Bt);b(di,0,.7,0,.87,.17,.82,u.teal);for(let h of[-.34,.34])for(let _ of[-.29,.29])b(di,h,.34,_,.1,.68,.1,u.edge);for(let h=0;h<5;h++)b(di,-.35+h*.176,1.18,.33,.12,.86,.12,u.teal);b(di,0,1.59,.33,.9,.13,.16,u.tealDark),b(di,0,.8,.02,.78,.065,.72,u.rose);let zn=G.calendar=xe("calendar",-5.69,2.84,-2.98,Math.PI/2);b(zn,0,0,0,1.9,1.72,.09,u.edge),b(zn,0,0,.06,1.72,1.54,.08,"#b59265"),b(zn,-.25,.11,.12,1,1.23,.07,u.paper),b(zn,-.25,.63,.17,1.01,.23,.05,u.rose);for(let h=0;h<7;h++)for(let _=0;_<4;_++)b(zn,-.65+h*.128,.34-_*.18,.17,.065,.064,.012,_===1&&h===3?u.rose:"#b6b5a2");for(let h=0;h<3;h++)b(zn,.58,.46-h*.43,.16,.4,.32,.03,[u.mustard,u.tealLight,u.cream][h],0,(h-1)*.08),Oe(zn,.58,.56-h*.43,.19,.043,u.rose);let Ti=G.shelf=xe("shelf",-5.19,0,-.1,Math.PI/2),aa=ce(Ti);b(aa,0,1.74,-.32,2.68,3.45,.09,u.edge);for(let h of[-1.37,1.37])b(aa,h,1.77,0,.16,3.54,.78,u.oak);for(let h=0;h<5;h++)if(b(Ti,0,.18+h*.84,0,2.9,.12,.85,u.oak),h!==4){for(let _=0;_<(h===2?6:11);_++)Ke(Ti,-1.17+_*.228,.245+h*.84,.035,[u.teal,u.rose,u.navy,u.mustard,u.cream][(_+h*2)%5],.49+(_*7+h)%4*.065,.15+_%2*.025);if(h===2){for(let _=0;_<3;_++)b(Ti,.7,1.99+_*.12,.1,.65,.1,.42,_%2?u.tealLight:u.cream);b(Ti,.7,2.42,.1,.35,.13,.3,u.brass)}}Qe(Ti,.87,3.6,0,.68);for(let h=0;h<3;h++)b(Ti,-.67,3.67+h*.12,0,.66,.1,.47,[u.teal,u.paper,u.rose][h]);let jt=G.wardrobe=xe("wardrobe",-.25,0,-3.63);b(jt,0,1.68,-.39,2.55,3.25,.1,u.tealDark);for(let h of[-1.32,1.32])b(jt,h,1.7,0,.16,3.4,1.05,u.teal);for(let h of[.2,3.4])b(jt,0,h,0,2.85,.18,1.15,u.teal);b(jt,0,2.83,0,2.53,.06,.06,u.brass);for(let h=0;h<6;h++){let _=-.91+h*.36;b(jt,_,2.67,0,.04,.28,.04,u.brass);for(let S=0;S<9;S++)b(jt,_,2.48-S*.125,.04,.21+(S<2?.1:S*.009),.122,.51,[u.rose,u.cream,u.navy,u.mustard,u.tealLight,u.paper][h])}for(let h of[-.67,.67])b(jt,h,.51,0,1.15,.5,.89,u.oak),b(jt,h,.54,.48,.26,.06,.06,u.brass);for(let h of[-1,1]){let _=xe("wardrobe",h*1.31,0,.56,0,jt);E.push({group:_,side:h});let S=ce(_);b(S,-h*.647,1.84,0,1.28,2.92,.095,u.teal);for(let M=0;M<7;M++)b(S,-h*(.1+M*.175),1.84,.052,.025,2.68,.025,"#6b9890");for(let M of[.51,3.16])b(S,-h*.65,M,.075,1.12,.055,.035,u.tealLight);b(_,-h*1.15,1.74,.11,.054,.23,.07,u.brass)}for(let h=0;h<2;h++)b(jt,-.48+h*1.1,3.7,-.05,.85,.43,.73,h?u.mustard:u.cream);b(jt,.88,3.99,.18,.18,.16,.18,u.edge),b(jt,.88,4.1,.18,.23,.045,.23,u.brass);for(let h=0;h<4;h++)b(jt,.8+h*.055,4.15+h*.055,.18,.12,.1,.12,h%2?u.leaf:u.tealDark);for(let h=0;h<3;h++)b(jt,.97,4.02-h*.12,.43,.055,.13,.055,h%2?u.leaf:u.tealLight);let Ht=G.bed=xe("bed",3.9,0,-2.2);for(let h of[-1.18,1.18])for(let _ of[-1.64,1.64])b(Ht,h,.21,_,.17,.43,.17,u.edge);b(Ht,0,.43,0,2.81,.24,3.78,u.oak);let wo=ce(Ht);for(let h=0;h<13;h++)b(wo,-1.27+h*.212,1.05,-1.86,.18,1.44-Math.abs(h-6)*.023,.15,u.teal);for(let h=0;h<4;h++)b(Ht,0,.57+h*.07,0,2.65-(h===3?.12:0),.072,3.59,h%2?u.paper:"#e1d5b9");for(let h=0;h<22;h++)for(let _=0;_<24;_++){let S=-1.32+h*.126,M=-.87+_*.115,A=.9-Math.max(0,Math.abs(S)-1.12)*1.5+Math.sin(h*.68)*.024;Oe(Ht,S,A,M,.126,_%8===0||h%8===0?"#a9c3ac":(h+_)%3?"#6e9990":"#82a89a")}for(let h of[-.68,.67])for(let _=0;_<9;_++)for(let S=0;S<5;S++)Oe(Ht,h-.44+_*.11,.96+(_>0&&_<8&&S>0&&S<4?.07:0),-1.51+S*.11,.118,h<0?u.paper:"#d6bd99");for(let h=0;h<24;h++)b(Ht,-1.39+h*.12,.94,1.39,.115,.055,.48,h%4<2?u.rose:"#dc9b79");for(let h=0;h<4;h++)b(Ht,-1.14+h*.57,1.01,.66,.54,.06,.48,h%2?u.rose:"#dc9b79");b(Ht,-1.16,1.055,1.36,.28,.035,.1,u.paper),b(Ht,-.12,1.055,1.36,.28,.035,.1,u.paper),b(Ht,.28,1.045,.68,.38,.045,.3,u.paper),b(Ht,.28,1.09,.68,.34,.025,.26,u.tealDark),b(Ht,.02,1.05,-1.42,.48,.3,.17,y(u.mustard,u.cream,.26)),b(Ht,.02,1.21,-1.4,.2,.045,.13,u.brass),b(Ht,-1.98,.5,-1.09,.75,.94,.85,u.oak),b(Ht,-1.98,.52,-.637,.57,.65,.07,u.cream),Oe(Ht,-1.98,.59,-.576,.075,u.brass),ze(Ht,-1.98,1.01,-1.09,.79);let Ao=ce(G.rug=xe("rug",-1.65,0,1.62));for(let h=-22;h<=22;h++)for(let _=-16;_<=16;_++){if((h/23)**2+(_/17)**2>1)continue;let S=(h/23)**2+(_/17)**2>.78;b(Ao,h*.115,.025,_*.115,.112,.036,.112,S?(h+_)%3?u.rose:u.mustard:(h+_)%4?"#e5d8b8":"#dbcaab")}let Dn=G.radio=xe("radio",-5.12,0,3,Math.PI/2),ns=ce(Dn);for(let h of[-.94,.94])for(let _ of[-.34,.34])b(ns,h,.17,_,.12,.34,.12,u.edge);b(ns,0,.64,0,2.34,.78,.95,u.oak);for(let h=0;h<16;h++)b(ns,-.97+h*.129,.65,.495,.06,.58,.07,u.edge);b(Dn,-.35,1.37,-.02,1.3,.64,.5,u.tealDark),b(Dn,-.55,1.38,.25,.69,.44,.035,u.cream);for(let h=0;h<7;h++)for(let _=0;_<4;_++)Oe(Dn,-.81+h*.088,1.24+_*.091,.278,.027,u.edge);b(Dn,.055,1.45,.253,.24,.15,.04,u.mustard);for(let h of[-.01,.13])Oe(Dn,h,1.23,.29,.09,u.brass);b(Dn,-.86,1.99,-.09,.027,.72,.027,u.brass,0,-.22);for(let h=0;h<4;h++)b(Dn,.73,1.09+h*.075,.04,.49,.057,.51,h%2?u.paper:u.rose);Qe(Dn,.71,1.35,-.03,.47);let Ir=G.garden=xe("garden",4.4,0,3.4),oa=ce(Ir);for(let h=0;h<3;h++){let _=.18+h*.26,S=-.62+h*.55;b(oa,S,_,-.13,.62,.09,.8,u.oak);for(let M of[-.45,.17])b(oa,S,_/2,M,.07,_,.07,u.edge);Qe(Ir,S,_+.05,-.11,[.73,.92,1.15][h])}let Un=ce(G.lounge=xe("lounge",-2.85,0,1.3,Math.PI/2));for(let h of[-.57,.57])for(let _ of[-.5,.5])b(Un,h,.17,_,.13,.34,.13,u.edge);b(Un,0,.46,0,1.44,.25,1.5,u.oak);for(let h=0;h<10;h++)for(let _=0;_<9;_++)Oe(Un,-.58+h*.13,.69+(h>0&&h<9&&_>0&&_<8?.04:0),-.48+_*.13,.132,(h+_)%4?"#c89669":"#d4a87a");for(let h=0;h<11;h++)b(Un,-.65+h*.13,1.16,-.64,.125,1.03,.2,h%3?"#bd895d":"#c89669");for(let h of[-.76,.76])b(Un,h,.8,0,.2,.75,1.45,u.oak),b(Un,h,1.2,.02,.24,.11,1.51,u.edge);for(let h=0;h<5;h++)for(let _=0;_<5;_++)Oe(Un,-.25+h*.115,.92+_*.115,-.4,.118,(h+_)%3?u.cream:u.mustard);b(Un,0,1.86,-.6,1.3,.055,.24,u.rose),b(Un,0,1.55,-.72,1.22,.48,.055,y(u.rose,u.cream,.34)),b(Un,-.18,.86,-.2,.36,.045,.27,u.paper),b(Un,-.18,.905,-.2,.3,.022,.22,u.tealDark);let la=ce(G.readingLamp=xe("readingLamp",-4.1,0,.16));ze(la,0,1.13,0,1.08),b(la,0,.61,0,.07,1.25,.07,u.edge),b(la,0,.065,0,.5,.13,.5,u.brass);let ca=ce(G.stool=xe("stool",-.95,0,1.6));for(let h=0;h<5;h++)b(ca,0,.16+h*.095,0,.95-Math.abs(h-2)*.09,.095,.83,h%2?"#c89963":"#d9b486");b(ca,0,.67,0,1.25,.1,1,u.edge),b(ca,-.14,.75,.03,.74,.045,.56,u.oak);for(let h of[-.32,.02])b(G.stool,h,.83,.02,.19,.13,.19,u.paper),b(G.stool,h,.9,.02,.13,.015,.13,u.edge);let ha=G.art=xe("art",3.92,2.99,-4.25);b(ha,0,0,0,.58,.82,.08,u.edge),b(ha,0,0,.05,.46,.68,.04,u.paper);for(let h=0;h<6;h++)Oe(ha,-.12+h%3*.09,-.2+h*.075,.087,.09,h%2?u.green:u.mustard);let F=G.entrance=xe("entrance",5.89,0,1.25,-Math.PI/2),le=xe("entrance",0,0,0,0,F);for(let h of[-1.25,1.25]){for(let _=.15;_<3.6;_+=.3)b(le,h,_,0,.3,.294,.24,_<1.5?"#7d9b90":"#eae3d0");b(le,h*.87,1.65,.02,.13,3.35,.33,u.cream)}b(le,0,3.48,0,2.8,.3,.28,u.cream),b(le,0,3.29,.02,2.28,.13,.33,u.oak),b(le,0,.025,-.16,2.2,.05,.58,u.edge);for(let h=0;h<3;h++)b(le,0,-.13-h*.17,-.54-h*.36,2.48,.17,.4,"#c6cab9");let ge=xe("entrance",-1.04,0,.03,0,F),Se=xe("entrance",0,0,0,0,ge);b(Se,1.025,1.63,0,2.03,3.2,.13,u.tealDark);for(let h of[.17,1.88])b(Se,h,1.63,.08,.095,2.94,.045,u.oak);for(let h of[.25,1.33,3.02])b(Se,1.025,h,.08,1.8,.08,.04,u.oak);for(let h=0;h<8;h++)b(Se,.32+h*.2,2.18,.075,.14,1.47,.025,"#537e73");b(ge,1.74,1.54,.15,.08,.28,.07,u.brass),b(ge,1.63,1.61,.23,.3,.055,.07,u.brass),b(F,0,.06,.63,1.76,.045,.66,u.rose);for(let h=0;h<10;h++)b(F,-.76+h*.169,.086,.63,.02,.006,.54,u.cream);for(let[h,_]of Object.entries(G))if(I[h]&&(H[h]={},!W[h]))for(let S of["cream","ink"]){let M=xe(h,0,0,0,0,_);M.visible=!1,H[h][S]=M;let A=S==="cream",te=A?u.cream:u.navy;if(h==="bed"){for(let V=0;V<(A?3:9);V++)b(M,A?-.84+V*.84:-1.2+V*.3,1.18,-1.73,A?.8:.2,A?1.45:1.65-Math.abs(V-4)*.1,.23,te);b(M,0,.26,0,2.64,.24,3.58,A?u.paper:u.navy)}else if(h==="lounge"){b(M,0,1.17,-.49,1.23,A?1.12:1.48,.25,te);for(let V of[-.76,.76])b(M,V,.93,.05,.25,A?.62:.34,1.48,te)}else if(h==="desk")if(b(M,0,.95,-.47,2.64,.36,.12,te),A)b(M,1.04,1.17,.02,.74,.13,1.07,u.cream);else for(let V of[-1.43,1.43])b(M,V,.32,0,.16,.07,1.14,u.brass);else if(h==="shelf"){for(let V=0;V<4;V++)b(M,(V%2?1:-1)*.27,.59+V*.84,.05,.075,.72,.72,te);b(M,0,3.64,0,A?2.9:3.12,.13,A?.87:1,te)}else if(h==="wardrobe"){b(M,0,3.51,0,A?2.86:3.06,A?.1:.18,1.2,te);for(let V of E){let ne=xe(h,0,0,0,0,V.group);ne.visible=!1,(($d=M.userData).doorPanels||($d.doorPanels=[])).push(ne);for(let de=0;de<3;de++)b(ne,-V.side*.65,.98+de*.87,.077,1.08,A?.71:.025,.035,te)}}else if(h==="stool"){b(M,0,.7,0,A?1.38:1.27,.12,A?1.1:1.04,te);for(let V of[-.5,.5])b(M,V,.28,0,.09,.53,.78,A?u.cream:u.brass)}else if(h==="radio"){b(M,0,1.04,0,2.5,.12,1.06,te);for(let V of[-1.06,1.06])b(M,V,.63,.55,.07,.7,.1,A?u.cream:u.brass)}else if(h==="readingLamp")for(let V=0;V<3;V++)b(M,0,1.95+V*.1,0,A?.62:.8-V*.18,.1,A?.62:.8-V*.18,te);else if(h==="garden")for(let V=0;V<3;V++)b(M,-.62+V*.55,.1+V*.13,-.13,A?.42:.08,.18+V*.26,.56,te);else if(h==="rug")for(let V=-15;V<=15;V++)b(M,V*.14,.05,0,.06,.014,2.4*Math.sqrt(1-(V/18)**2),A?u.paper:V%3?u.navy:u.brass)}function me(h,_,S,M,A){let te=new U(..._),V=new U(...S),ne=te.distanceTo(V),de=Math.ceil(ne/(M*.7));for(let Te=0;Te<=de;Te++){let J=te.clone().lerp(V,Te/de);Oe(h,J.x,J.y,J.z,M,A)}}function Fe(h,_,S,M,A,te,V){for(let ne=0;ne<=Math.floor(A/.13);ne++)b(h,_-A/2+ne*.13,S,M,.035,te,.038,V);for(let ne=0;ne<=Math.floor(te/.13);ne++)b(h,_,S-te/2+ne*.13,M+.021,A,.035,.025,V)}function He(h,_,S,M,A,te,V,ne,de=0){for(let Te=-A;Te<=A;Te+=.11)for(let J=-te;J<=te;J+=.11){let _e=Math.hypot(Te/A,J/te),pe=de?.88+.12*Math.cos(Math.atan2(J/te,Te/A)*de):1;_e<=pe&&b(h,_+Te,S,M+J,.113,V,.113,ne)}}function Ye(h,_){var Te;let S=G[h],M=d[_],A=xe(h,0,0,0,0,S);A.visible=!1,A.userData.variant=_,H[h][_]=A;let te=_==="rattan",V=_==="walnut",ne=_==="loft",de=_==="blossom";if(h==="desk"){for(let J of[-1.39,1.39])if(ne){for(let _e of[-.46,.46])b(A,J,.58,_e,.1,1.16,.1,M.edge);b(A,J,.08,0,.11,.1,1.02,M.edge),me(A,[J,.14,-.4],[J,1.13,.4],.07,M.edge)}else if(_==="nordic"){for(let _e of[-.48,.48])me(A,[J,.08,_e],[J,1.17,0],.11,M.wood);b(A,J,.43,0,.09,.09,.69,M.edge)}else for(let _e of[-.43,.43])me(A,[J,.07,_e],[J*.95,1.17,_e*.85],de?.14:.11,M.edge);if(b(A,V||de?0:.99,1,.03,V||de?2.55:.81,.33,.98,M.wood),te)Fe(A,.99,1,.54,.69,.25,M.light);else for(let J=0;J<(V||de?3:1);J++){let _e=V||de?-.85+J*.85:.99;b(A,_e,1,.535,V||de?.79:.68,.27,.05,M.accent),b(A,_e,1,.58,de?.09:.2,.045,.05,de?u.cream:u.brass)}ne&&me(A,[-1.28,.18,-.47],[1.28,1.12,-.47],.065,M.edge)}else if(h==="shelf"){for(let J of[-1.36,1.36])for(let _e of[-.31,.3])b(A,J,1.77,_e,ne?.085:.12,3.54,.12,M.edge);if(te)Fe(A,0,1.81,-.35,2.59,3.25,M.wood);else if(ne)me(A,[-1.27,.26,-.35],[1.27,3.5,-.35],.06,M.edge),me(A,[1.27,.26,-.35],[-1.27,3.5,-.35],.06,M.edge);else{b(A,0,1.78,-.36,2.63,3.38,.075,V?M.dark:M.light);for(let J=0;J<4;J++)b(A,(J%2?1:-1)*.52,.6+J*.84,.04,.09,.73,.68,M.wood)}if(de)for(let J=-6;J<=6;J++)b(A,J*.21,3.5+.22*Math.sqrt(1-(J/7)**2),0,.205,.18,.79,M.accent);V&&(b(A,0,3.52,0,2.85,.15,.9,M.wood),b(A,0,.06,0,2.7,.12,.8,M.dark))}else if(h==="wardrobe"){for(let J of E){let _e=xe(h,0,0,0,0,J.group),pe=-J.side*.647;_e.visible=!1,_e.userData.variant=_,((Te=A.userData).doorPanels||(Te.doorPanels=[])).push(_e),b(_e,pe,1.84,-.015,1.28,2.92,.08,te?M.dark:M.accent);for(let Ie of[-.59,.59])b(_e,pe+Ie,1.84,.045,.075,2.92,.07,M.wood);for(let Ie of[.43,3.25])b(_e,pe,Ie,.045,1.22,.08,.07,M.wood);if(te)Fe(_e,pe,1.84,.052,1.1,2.66,M.light);else if(V)for(let Ie=0;Ie<8;Ie++)b(_e,pe-.49+Ie*.14,1.84,.06,.06,2.6,.04,Ie%2?M.wood:M.dark);else if(ne){for(let Ie of[-.53,.53])for(let je of[.62,1.4,2.22,3.06])Oe(_e,pe+Ie,je,.087,.06,u.brass);for(let Ie=0;Ie<6;Ie++)b(_e,pe,2.36+Ie*.11,.042,.72,.035,.026,M.dark)}else if(de){for(let Ie=-4;Ie<=4;Ie++)b(_e,pe+Ie*.11,2.01+.12*Math.sqrt(1-(Ie/5)**2),.05,.105,1.84+.24*Math.sqrt(1-(Ie/5)**2),.04,M.light);for(let Ie=0;Ie<4;Ie++)Oe(_e,pe+Math.cos(Ie*Math.PI/2)*.1,2.66+Math.sin(Ie*Math.PI/2)*.1,.09,.12,u.cream)}else b(_e,pe-J.side*.23,1.84,.045,.53,2.74,.04,M.light),b(_e,pe,.97,.075,1.12,.06,.03,M.wood)}(V||de)&&b(A,0,3.49,0,2.92,.12,1.16,M.wood)}else if(h==="bed"){if(te){b(A,0,1.22,-1.87,2.65,1.68,.08,M.dark),Fe(A,0,1.26,-1.8,2.42,1.38,M.light);for(let J of[-1.3,1.3])b(A,J,1.14,-1.83,.11,1.94,.15,M.wood);for(let J of[.53,2.03])b(A,0,J,-1.8,2.7,.1,.13,M.wood)}else if(ne){for(let J of[-1.27,1.27])b(A,J,1.05,-1.86,.1,1.91,.1,M.edge);for(let J of[.8,1.98])b(A,0,J,-1.86,2.58,.08,.1,M.edge);for(let J=-5;J<=5;J++)b(A,J*.22,1.4,-1.86,.055,1.12,.055,M.edge)}else for(let J=-7;J<=7;J++){let _e=de?1.22+.6*Math.sqrt(1-(J/8)**2):V?1.25+.35*Math.abs(J/7):1.12+.5*(1-Math.abs(J/7));b(A,J*.175,.43+_e/2,-1.84,.17,_e,de?.26:.16,de?J%3?M.accent:M.light:V?M.wood:J<0?M.accent:M.light)}if(V)for(let J of[-1.35,1.35])b(A,J,1.18,-1.68,.12,1.5,.4,M.wood)}else if(h==="radio"){b(A,0,.98,0,2.36,.12,.98,M.wood),b(A,0,.37,0,2.2,.1,.88,M.wood);for(let J of[-1.06,1.06]){b(A,J,.68,0,.11,.56,.9,M.wood);for(let _e of[-.32,.32])me(A,[J,.03,_e],[J*.94,.38,_e*.9],.095,M.edge)}for(let J of[-.54,.54])if(te)b(A,J,.67,.39,.98,.47,.045,M.dark),Fe(A,J,.67,.43,.93,.43,M.light);else{if(b(A,J,.67,.43,.97,.47,.05,V?M.wood:J<0?M.accent:M.light),b(A,J+.32,.7,.49,.09,.055,.04,u.brass),ne)for(let _e of[-.4,.4])for(let pe of[.5,.84])Oe(A,J+_e,pe,.48,.05,M.edge);if(V)for(let _e=0;_e<7;_e++)b(A,J-.41+_e*.137,.67,.47,.025,.42,.025,M.light)}}else if(h==="garden"){for(let J=0;J<3;J++){let _e=-.62+J*.55,pe=.18+J*.26;de?He(A,_e,pe,-.13,.4,.43,.08,J%2?M.light:M.accent,5):b(A,_e,pe,-.13,.66,.08,.79,M.wood);for(let Ie of[-.43,.16])_==="nordic"&&me(A,[_e-.24,.04,Ie],[_e,pe,Ie],.065,M.edge),b(A,_e+(_==="nordic"?.24:0),pe/2,Ie,ne?.06:.09,pe,.07,M.edge)}(te||ne)&&(me(A,[-.88,.1,-.48],[.78,.94,-.48],.065,M.edge),me(A,[-.88,.08,-.48],[-.88,.6,-.48],.07,M.edge))}else if(h==="lounge"){for(let J of[-.55,.55])for(let _e of[-.49,.49])me(A,[J,.05,_e],[J*.9,.63,_e*.83],ne?.075:.1,M.edge);if(b(A,0,.56,0,1.36,.18,1.35,M.wood),b(A,0,.71,.02,1.25,.19,1.19,M.fabric),te){Fe(A,0,1.27,-.59,1.25,1.02,M.light);for(let J of[-.66,.66])b(A,J,1.26,-.6,.09,1.2,.11,M.wood);b(A,0,1.85,-.6,1.42,.08,.13,M.wood)}else if(de||V){for(let J=-4;J<=4;J++){let _e=.83+.45*Math.sqrt(1-(J/5)**2);b(A,J*.15,.65+_e/2,-.55,.145,_e,.22,de&&J%2?M.light:M.accent)}for(let J of[-.7,.7])b(A,J,1.32,-.38,.16,.88,.48,M.accent)}else{b(A,0,1.24,-.58,1.23,.98,.16,M.accent);for(let J of[-.68,.68])me(A,[J,.12,.6],[J,1.8,-.6],ne?.08:.12,M.edge)}for(let J of[-.75,.75])b(A,J,.98,.1,.13,.47,.12,M.edge),b(A,J,1.19,0,.2,.1,1.43,V?M.wood:M.light);b(A,.12,1.01,-.31,.57,.49,.18,de?u.cream:M.light,0,-.13)}else if(h==="readingLamp"){if(_==="nordic")for(let J=0;J<3;J++){let _e=J*Math.PI*2/3;me(A,[Math.cos(_e)*.36,.06,Math.sin(_e)*.36],[0,1.78,0],.07,M.wood)}else He(A,0,.07,0,.3,.3,.12,M.edge),b(A,0,.91,0,.07,1.76,.07,M.edge);if(te){for(let J of[1.7,2.31])b(A,0,J,0,.64,.08,.64,M.wood);for(let J of[-.29,.29])for(let _e=-.27;_e<.3;_e+=.09)b(A,J,2,_e,.045,.59,.045,M.wood);for(let J of[-.29,.29])for(let _e=-.27;_e<.3;_e+=.09)b(A,_e,2,J,.045,.59,.045,M.wood);b(A,0,2,0,.42,.49,.42,"#ffdfa0")}else if(ne){me(A,[0,1.7,0],[.35,2.16,0],.08,M.edge),Oe(A,0,1.7,0,.15,u.brass);for(let J=0;J<4;J++)b(A,.29,1.98+J*.09,0,.56-J*.1,.095,.47-J*.075,M.accent)}else for(let J=0;J<7;J++){let _e=V?.44*Math.sqrt(1-(J/8)**2):de?.16+Math.sin(J/6*Math.PI)*.19:.43-J*.039;He(A,0,1.78+J*.077,0,_e,_e,.079,J===0?"#ffe2a6":de?J%2?M.light:M.accent:V?"#c58d49":M.light,de?5:0)}}else if(h==="stool")if(te){for(let J of[-.39,.39])Fe(A,0,.35,J,.91,.48,M.light);for(let J of[-.47,.47])b(A,J,.34,0,.07,.55,.8,M.wood);b(A,0,.69,0,1.25,.12,1.02,M.wood)}else{if(ne){b(A,0,.69,0,1.29,.12,1.02,M.wood);for(let J of[-.52,.52]){for(let _e of[-.39,.39])b(A,J,.33,_e,.07,.59,.07,M.edge);b(A,J,.08,0,.075,.075,.86,M.edge)}}else{He(A,0,.69,0,V?.76:.7,.56,.11,de?M.light:M.wood,de?5:0);for(let J=0;J<3;J++){let _e=J*Math.PI*2/3;me(A,[Math.cos(_e)*.49,.04,Math.sin(_e)*.4],[Math.cos(_e)*.31,.66,Math.sin(_e)*.3],.095,M.edge)}}V&&He(A,0,.23,0,.61,.43,.07,M.wood)}else if(h==="rug"){for(let J=-22;J<=22;J++)for(let _e=-16;_e<=16;_e++){let pe=J/22,Ie=_e/16,je=Math.hypot(pe,Ie);if(!(de?je<=.87+.13*Math.cos(Math.atan2(Ie,pe)*6):ne?!0:je<=1))continue;let qe=te?_e%3?M.light:M.wood:V?(Math.abs(J)+Math.abs(_e))%9<3?M.accent:M.light:ne?(Math.floor((J+22)/6)+Math.floor((_e+16)/6))%2?M.dark:M.fabric:de?je<.24?u.mustard:je>.68?M.accent:M.light:_e+16<Math.abs(J)*.8?M.light:_e%9<3?M.dark:M.fabric;b(A,J*.113,.027,_e*.113,.111,.04,.111,qe)}if(te)for(let J=-11;J<=11;J++)for(let _e of[-1,1])b(A,J*.14,.023,_e*(1.76-Math.abs(J)*.038),.045,.028,.24,M.light)}}function Ze(h){let _=f[h],S=xe("");S.visible=!1,R[h]=S;let M=xe("",0,0,0,0,yt),A=xe("entrance",0,0,0,0,ge);M.visible=!1,A.visible=!1,S.userData.parts=[M,A];let te=h==="washitsu",V=h==="loft",ne=h==="french",de=h==="coastal",Te=h==="cabin",J=Te?.28:V?.23:.3,_e=V?.59:Te?1.47:.6;for(let pe=0,Ie=J/2;Ie<4.8;pe++,Ie+=J){for(let je=-5.98+(V&&pe%2?-_e/2:0);je<5.99;je+=_e){let $e=Math.max(-5.98,je),qe=Math.min(5.99,je+_e),Mt=Ie-J/2,Rn=Ie+J/2>1.6&&Mt<4.29?[[$e,Math.min(qe,-5.25)],[Math.max($e,-1.93),qe]]:[[$e,qe]];for(let[yn,Wn]of Rn)if(Wn-yn>.018){let dr=V?[_.wall,_.lower,"#c08b70","#aa725e"][Math.abs(pe+Math.round(je*10+60))%4]:Te?[_.wall,_.lower,"#bc956e"][(pe+60+Math.round(je))%3]:Ie<1.48?_.lower:_.wall;b(S,(yn+Wn)/2,Ie,-4.47,Wn-yn-.012,J-.012,Te?.27:.22,dr)}}for(let je=-4.5+(V&&pe%2?-_e/2:0);je<5.7;je+=_e){let $e=Math.max(-4.5,je),qe=Math.min(5.7,je+_e);if(Ie>1.48&&($e+qe)/2>1.7)continue;let Mt=V?[_.wall,_.lower,"#c08b70"][(pe+Math.round(je*10+60))%3]:Ie<1.48?_.lower:_.wall;b(S,-5.9,Ie,($e+qe)/2,Te?.27:.22,J-.012,qe-$e-.012,Mt)}}for(let pe of[.13,4.8])b(S,0,pe,-4.29,12,Te?.2:.09,Te?.3:.14,_.edge);if(b(S,-5.72,.13,.6,.14,.09,10.2,_.edge),b(S,-5.86,4.8,-1.35,Te?.35:.2,Te?.23:.1,6.1,_.edge),te||Te||V){for(let pe of[-5.77,-1.73,5.79])b(S,pe,2.43,-4.25,Te?.22:.13,4.8,Te?.28:.14,_.edge);for(let pe of[-4.36,1.62])b(S,-5.7,2.41,pe,.16,4.7,Te?.22:.14,_.edge)}if(V){for(let pe of[-5.78,-1.73,5.78])for(let Ie=.35;Ie<4.65;Ie+=.52)Oe(S,pe,Ie,-4.16,.065,"#a1a69c");for(let pe of[4.44,4.65])b(S,0,pe,-4.29,11.84,.055,.18,_.edge)}if(ne){for(let pe of[.25,1.48,4.54,4.7])b(S,0,pe,-4.28,11.85,.07,.08,"#fff4df"),b(S,-5.71,Math.min(pe,1.48),.6,.08,.07,10.06,"#fff4df");for(let pe=-5.23;pe<5.6;pe+=1.32){for(let Ie of[-.5,.5])b(S,pe+Ie,.86,-4.23,.032,.97,.026,"#fff3db");for(let Ie of[.37,1.34])b(S,pe,Ie,-4.23,1.03,.03,.026,"#fff3db")}for(let pe of[2.35,4.68]){for(let Ie of[-.96,.96])b(S,pe+Ie,3.07,-4.26,.04,2.17,.05,"#fff5e3");for(let Ie of[1.97,4.17])b(S,pe,Ie,-4.26,1.96,.04,.05,"#fff5e3")}}if(de){b(S,0,1.5,-4.26,11.85,.075,.12,_.wood),b(S,-5.7,1.5,.6,.12,.075,10.09,_.wood);for(let pe=-5.7;pe<5.9;pe+=.36)b(S,pe,.78,-4.27,.026,1.3,.03,"#bccdc2")}if(te)for(let pe=0;pe<7;pe++)for(let Ie=0;Ie<4;Ie++){let je=-4.47+Ie*2.98,$e=-3.75+pe*1.455;b(S,je,-.038,$e,2.96,.065,1.435,_.edge),b(S,je,-.006,$e,2.81,.012,1.285,_.floor[(pe+Ie)%3]);for(let qe=0;qe<11;qe++)b(S,je,.001,$e-.55+qe*.11,2.76,.004,.018,"#a9a578")}else if(V||de){let pe=V?1.49:.596;for(let Ie=0;Ie<(V?7:17);Ie++)for(let je=0;je<(V?8:20);je++){let $e=-5.96+pe/2+je*pe,qe=-4.47+pe/2+Ie*pe,Mt=de&&(Ie===0||Ie===16||je===0||je===19),vn=Math.min(pe,5.68-(qe-pe/2));b(S,$e,-.032,qe-(pe-vn)/2,pe-.017,.05,vn-.017,Mt?_.edge:_.floor[(Ie*2+je)%3]),Mt&&b(S,$e,-.004,qe,.2,.006,.2,"#eee9d5",Math.PI/4)}}else for(let pe=0;pe<23;pe++)for(let Ie=0;Ie<8;Ie++){let je=-5.96+Ie*1.49,$e=-4.46+pe*.442;if(ne){let qe=(pe+Ie)%2===0;for(let Mt=0;Mt<3;Mt++)b(S,je+.745+(qe?(Mt-1)*.49:0),-.032,$e+.223+(qe?0:(Mt-1)*.145),qe?.48:1.47,.05,qe?.432:.139,_.floor[Mt])}else{b(S,je+.745,-.032,$e+.223,1.474,.05,.432,_.floor[(pe+Ie)%3]);for(let qe of[-.12,.12])b(S,je+.745,-.005,$e+.223+qe,1.2,.004,.009,_.wood)}}for(let pe of[-1.65,1.65])b(M,pe,0,.1,Te?.2:.12,2.9,.28,_.wood);for(let pe of[-1.4,1.4])b(M,0,pe,.1,3.5,Te?.18:.12,.28,_.wood);if(b(M,0,-1.48,.24,3.7,.14,.68,_.wood),te)b(M,0,0,.014,3.19,2.67,.03,"#eee9cb"),Fe(M,0,0,.11,3.15,2.62,_.wood);else if(ne){for(let pe of[-.52,.52])b(M,pe,-.22,.15,.055,2.25,.08,"#fff5df");for(let pe=-14;pe<=14;pe++){let Ie=pe/14,je=.62+.72*Math.sqrt(Math.max(0,1-Ie*Ie));b(M,Ie*1.53,je,.17,.117,.12,.12,"#fff6e2"),je<1.28&&b(M,Ie*1.53,(je+1.36)/2,.06,.114,1.36-je,.1,_.wall)}b(M,0,-.24,.15,3.16,.055,.08,"#fff5df")}else{for(let pe=1;pe<(V?5:3);pe++)b(M,-1.65+pe*3.3/(V?5:3),0,.14,V?.05:.07,2.7,.09,_.edge);for(let pe of V?[-.68,0,.68]:[0])b(M,0,pe,.14,3.24,.06,.09,_.edge)}if(de)for(let pe of[-1,1]){b(M,pe*1.85,0,.25,.38,2.88,.11,_.edge);for(let Ie=0;Ie<19;Ie++)b(M,pe*1.85,-1.29+Ie*.143,.33,.34,.065,.1,_.accent)}if(Te){b(M,0,1.52,.05,3.96,.21,.45,_.edge);for(let pe of[-1.74,1.74])for(let Ie of[-1.32,1.32])Oe(M,pe,Ie,.27,.09,"#343f37")}te||rt(M,.34,ne?"#fff6e6":de?"#f3f0dd":Te?"#d8c29f":V?"#d8cbb7":_.wall,de?_.wood:_.accent,_.wood),b(A,1.025,1.63,0,2.03,3.2,.13,te?"#e2ddbe":V?_.edge:ne?_.wall:_.wood);for(let pe of[.08,1.97])b(A,pe,1.63,.08,.09,3.12,.06,_.edge);for(let pe of[.11,3.16])b(A,1.025,pe,.08,1.95,.09,.06,_.edge);if(te)Fe(A,1.025,1.67,.087,1.77,2.83,_.wood);else if(ne)for(let[pe,Ie]of[[.76,.96],[2.19,1.36]]){for(let je of[.27,1.77])b(A,je,pe,.09,.045,Ie,.04,_.wood);for(let je of[pe-Ie/2,pe+Ie/2])b(A,1.02,je,.09,1.55,.045,.04,_.wood)}else if(V){for(let pe of[.21,1.84])for(let Ie=.32;Ie<3.1;Ie+=.43)Oe(A,pe,Ie,.09,.075,"#a9b3a7");for(let pe=0;pe<5;pe++)b(A,1.025,2.28+pe*.13,.075,1.24,.038,.025,_.accent)}else{for(let pe=0;pe<8;pe++)b(A,.24+pe*.223,1.63,.079,.026,2.94,.028,_.edge);if(Te){for(let pe of[.58,2.73])b(A,1.025,pe,.12,1.8,.13,.08,_.edge);me(A,[.27,.68,.12],[1.8,2.63,.12],.1,_.edge)}}ft()}function st(h,_){let S=G[h],M=xe(h,0,0,0,0,S);(B[h]||(B[h]={}))[_]=M;let A=(ne=1.15)=>{b(M,0,.76,0,ne,.12,.8,u.oak);for(let de of[-1,1])for(let Te of[-1,1])b(M,de*(ne/2-.12),.37,Te*.28,.12,.74,.12,u.edge)},te=(ne,de,Te=1.45,J=.9)=>{b(M,0,ne,de,Te+.16,J+.16,.16,u.dark),b(M,0,ne,de+.09,Te,J,.035,u.tealDark);for(let _e=0;_e<8;_e++)Oe(M,-.52+_e*.14,ne-.25+_e%3*.15,de+.115,.1,_e%2?u.mustard:u.tealLight)},V=(ne,de)=>{b(M,0,ne,0,.8,de?.94:.19,de?.22:.57,u.teal);for(let Te=0;Te<10;Te++){let J=Te*Math.PI/5;Oe(M,Math.cos(J)*.16,de?ne-.07+Math.sin(J)*.16:ne+.13,de?.14:Math.sin(J)*.16,.065,u.brass)}b(M,0,ne+(de?.3:.23),de?.23:-.1,.84,.13,.15,u.rose);for(let Te of[-.34,.34])b(M,Te,ne+(de?.25:.19),de?.25:-.1,.2,.23,.24,u.rose);for(let Te=0;Te<16;Te++)Oe(M,.44+Te%2*.06,ne-.04-Te*.035,.1,.06,u.dark)};if(_==="chess"){A(1.55),b(M,0,.87,0,1.5,.12,1.3,u.edge);for(let ne=0;ne<8;ne++)for(let de=0;de<8;de++)b(M,-.56+ne*.16,.94,-.56+de*.16,.155,.025,.155,(ne+de)%2?u.cream:u.tealDark);for(let ne=0;ne<8;ne++)for(let de of[-.56,.56])b(M,-.56+ne*.16,1.01,de,.09,.12,.09,de<0?u.cream:u.rose),Oe(M,-.56+ne*.16,1.1+ne%3*.015,de,.08,de<0?u.cream:u.rose)}else if(_==="arcade"){b(M,0,.64,0,1.14,1.28,.95,u.teal),b(M,0,1.43,-.26,1.14,1.62,.44,u.teal),te(1.62,.005,.88,.66),b(M,0,2.25,-.06,1.2,.27,.8,u.rose),b(M,0,1.22,.31,1.2,.13,.62,u.dark),b(M,-.3,1.38,.37,.055,.22,.055,u.edge),Oe(M,-.3,1.5,.37,.13,u.rose);for(let ne=0;ne<3;ne++)Oe(M,.13+ne*.17,1.31,.39,.1,ne%2?u.mustard:u.tealLight);for(let ne=0;ne<6;ne++)Oe(M,-.4+ne*.16,2.25,.35,.08,u.cream)}else if(_==="console"){te(.1,.03),b(M,0,-.63,.16,1.62,.1,.45,u.oak),b(M,0,-.51,.19,.7,.15,.28,u.cream);for(let ne of[-.22,.22])Oe(M,ne,-.42,.3,.1,u.rose)}else if(_==="camera"||_==="instant"){let ne=_==="camera"?1.65:1.08;if(_==="instant")A();else{b(M,0,.95,0,.07,1.18,.07,u.edge);for(let[de,Te]of[[-.5,.32],[.5,.32],[0,-.5]])me(M,[0,1.25,0],[de,.07,Te],.065,u.edge)}b(M,0,ne,0,.88,.57,.37,_==="instant"?u.cream:u.teal),b(M,-.06,ne,.26,.37,.37,.23,u.dark),b(M,-.06,ne,.39,.23,.23,.045,u.tealLight),b(M,-.21,ne+.33,-.02,.28,.11,.2,u.dark),Oe(M,.28,ne+.3,0,.12,u.rose),_==="instant"&&(b(M,0,ne-.36,.23,.6,.025,.45,u.paper),b(M,0,ne-.34,.23,.45,.012,.29,u.tealLight))}else if(_==="gallery"){b(M,0,.48,0,1.75,.065,.1,u.edge);for(let ne=-1;ne<=1;ne++)b(M,ne*.57,.07-ne%2*.1,.04,.49,.67,.07,u.cream),b(M,ne*.57,.12-ne%2*.1,.085,.37,.43,.02,ne===0?u.tealLight:u.rose),Oe(M,ne*.57,.44,.08,.09,u.brass)}else if(_==="telephone")A(),V(1.02,!1);else if(_==="wallPhone")V(0,!0),b(M,0,0,-.15,1.08,1.44,.1,u.oak);else if(_==="monitor")A(.9),b(M,0,1.08,0,.14,.35,.15,u.navy),b(M,0,1.48,0,1.13,.73,.12,u.navy),b(M,0,1.48,.071,.97,.57,.025,u.teal),b(M,-.18,1.56,.09,.47,.04,.025,u.paper),b(M,-.25,1.44,.09,.33,.04,.025,u.tealLight),b(M,0,.955,.32,.63,.04,.2,u.cream);else if(_==="pedestal")A(.8),b(M,0,.99,0,.52,.34,.44,u.teal),b(M,0,1.18,0,.58,.045,.5,u.paper),Oe(M,0,1.28,0,.16,u.brass);else if(_==="globe"){b(M,0,.78,0,.86,.08,.86,u.oak),b(M,0,.72,0,.76,.05,.76,u.wood),b(M,0,.23,0,.66,.055,.66,u.wood);for(let $e of[-.3,.3])for(let qe of[-.3,.3])b(M,$e,.38,qe,.09,.76,.09,u.edge);b(M,-.09,.29,.08,.36,.065,.075,u.paper),b(M,-.09,.295,.08,.045,.072,.082,u.brass),b(M,.17,.28,-.08,.13,.045,.13,u.brass),b(M,.17,.305,-.08,.08,.016,.08,u.tealDark),b(M,0,.85,0,.44,.06,.44,u.edge),b(M,0,.905,0,.3,.05,.3,u.wood),b(M,0,.97,0,.1,.09,.1,u.brass);let ne=xe(h,0,1.42,0,0,M);ne.rotation.z=ct.degToRad(-23.5);for(let $e=-7;$e<=7;$e++){let qe=$e/7*(Math.PI*.52);Oe(ne,Math.cos(qe)*.44,Math.sin(qe)*.44,0,.055,u.brass)}b(ne,0,.41,0,.05,.12,.05,u.brass),b(ne,0,-.41,0,.05,.12,.05,u.brass),Oe(ne,0,.48,0,.078,u.brass),Oe(ne,0,-.475,0,.066,u.brass);let de=xe(h,0,0,0,0,ne);de.userData.variant="globe";let Te=.078,J=($e,qe)=>$e>.14&&$e<.78&&qe>.2&&qe<2.25||$e>-.48&&$e<.24&&qe>-.22&&qe<.75||$e>.18&&$e<.76&&qe>-2.35&&qe<-1.05||$e>-.58&&$e<.14&&qe>-1.38&&qe<-.58||$e>-.52&&$e<-.18&&qe>1.85&&qe<2.65,_e=[[.55,2.08],[.69,2.03],[.39,1.99],[.84,.28],[.89,.01],[.71,-.06],[.71,-1.29],[.6,-2.06],[.34,1.27],[-.41,-.81],[-.59,2.64],[.52,.54]],pe=[];for(let $e=-4;$e<=4;$e++)for(let qe=-4;qe<=4;qe++)for(let Mt=-4;Mt<=4;Mt++){let vn=$e*$e+qe*qe+Mt*Mt;if(vn>18.2||vn<10.2)continue;let Rn=Math.sqrt(vn)||1,yn=$e/Rn,Wn=qe/Rn,dr=Mt/Rn,Qd=Math.asin(Wn),ep=Math.atan2(dr,yn),Aa,jo,tp=!1;if(Math.abs(qe)>=4||Math.abs(qe)===3&&($e+Mt&1)===0)Aa="#edf4f6",jo="#6a8198";else if(J(Qd,ep)){let np=($e+qe+Mt&3)===0;Aa=np?"#cfa96c":($e^Mt)&1?"#6aa063":"#87b575",jo=np?"#49493f":"#274142",tp=_e.some(([Bm,zm])=>Math.abs(Qd-Bm)<.19&&Math.abs(ep-zm)<.24)}else Aa=$e+qe+Mt&1?"#3b7ea4":"#2f6a8d",jo=$e+qe+Mt&1?"#193550":"#142a40";Oe(de,$e*Te,qe*Te,Mt*Te,Te*1.03,Aa),pe.push({nx:yn,ny:Wn,nz:dr,dayTint:Aa,nightTint:jo,isCity:tp})}ft();let Ie=de.children.find($e=>$e.isInstancedMesh)||null,je=new Zt;je.userData.station=h,de.add(je),z.set(h,{spinner:de,earthMesh:Ie,voxelMeta:pe,overlay:je,overlayDisposables:[],beacons:[],traveler:null,arcCurve:null,spinSpeed:.38,hoverLift:0}),Fo(h),Dd(h,se.get(h)||null);return}ft()}for(let[h,_,S]of[["game",.6,3.5],["image",2.9,4.65],["together",-2.2,4.5]])G[h]=xe(h,_,0,S),H[h]={},st(h,Object.keys(W[h])[0]);function ft(){for(let[h,_]of k){let S=new In(Ue,Be,_.length);_.forEach((M,A)=>{he.set(M.x,M.y,M.z),we.set(M.w,M.h,M.d),j.setFromEuler(new Zn(0,M.ry,M.rz)),O.compose(he,j,we),S.setMatrixAt(A,O),S.setColorAt(A,ye.set(M.tint))}),S.castShadow=!0,S.receiveShadow=!0,S.userData.station=h.userData.station,S.userData.baseColors=_.map(M=>M.tint),S.userData.variant=h.userData.variant||"",h.add(S),Z.push(S)}k.clear(),T.dataset.voxelCount=String(De)}ft();let vt=new uo("#e9f2ef","#6d5c46",1.95),Je=new Xr("#ffe0b0",5);Je.position.set(-2.5,7.5,8.2),Je.castShadow=!0,Je.shadow.mapSize.set(2048,2048),Object.assign(Je.shadow.camera,{left:-16,right:16,top:17,bottom:-16,near:.5,far:48}),Je.shadow.normalBias=.02,Je.shadow.bias=-15e-5,Je.shadow.radius=2.2;let xt=new Xr("#cfe3e7",.55);xt.position.set(7,5,-1);let zt=new Xr("#c9e0e2",.32);zt.position.set(-8,6,-6);let kt=new js("#ffd094",10,7,2);kt.position.set(-1.98,1.7,-1.09),Ht.add(kt);let Rt=new js("#ffcd83",7,5,2);Rt.position.set(-1.13,2,-.24),Bt.add(Rt),K.add(vt,Je,xt,zt);let dt=new wt(new Sn(180,180),new pn({color:"#d8dfd2",roughness:1}));dt.rotation.x=-Math.PI/2,dt.position.y=-.74,dt.receiveShadow=!0,K.add(dt);let Pt=document.createElement("canvas");Pt.width=Pt.height=64;let Xt=Pt.getContext("2d"),ht=Xt.createLinearGradient(0,0,0,64);ht.addColorStop(0,"rgba(0,0,0,.34)"),ht.addColorStop(1,"rgba(0,0,0,0)"),Xt.fillStyle=ht,Xt.fillRect(0,0,64,64);let ut=new hi(Pt),fn=document.createElement("canvas");fn.width=fn.height=64;let Lr=fn.getContext("2d"),ir=Lr.createLinearGradient(0,0,64,0);ir.addColorStop(0,"rgba(0,0,0,.34)"),ir.addColorStop(1,"rgba(0,0,0,0)"),Lr.fillStyle=ir,Lr.fillRect(0,0,64,64);let rr=new hi(fn),Nn=new Sn(1,1),Ei=new Kt({map:ut,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1}),kn=new Kt({map:rr,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1}),zi=new wt(Nn,Ei);zi.rotation.x=-Math.PI/2,zi.position.set(0,.012,-3.86),zi.scale.set(11.86,1.05,1),zi.renderOrder=1;let ei=new wt(Nn,kn);ei.rotation.x=-Math.PI/2,ei.position.set(-5.29,.012,.62),ei.scale.set(1.05,10.02,1),ei.renderOrder=1,K.add(zi,ei);let sr=fm(K);T.dataset.environment="courtyard";let En=new fo(new un,"#dfb55d");En.material.depthTest=!0,En.material.transparent=!0,En.material.opacity=.32,En.visible=!1,En.renderOrder=8,K.add(En);let Tt=document.createElement("div");Tt.className="home-room-hover-title",Tt.hidden=!0,Tt.setAttribute("role","tooltip"),T.appendChild(Tt);let pi=!1,at="",fi="",sn=0,ti=()=>{sn&&(clearTimeout(sn),sn=0)},ni=()=>{ti(),pi=!1,at="",fi="",Tt.hidden=!0,Tt.classList.remove("is-interactive")},ar=()=>{sn||!at||(sn=setTimeout(()=>{sn=0,!pi&&Yt!==at&&ni()},180))},is=()=>{at&&(pi=!0,ti())},Dt=()=>{at&&!pi&&(pi=!0,ti())},mi=()=>{pi=!1,Yt!==at&&ar()},rs=h=>{h.stopPropagation()},Hn=h=>{if(!h.target?.closest?.("[data-globe-tip-action]")||!at)return;h.preventDefault(),h.stopPropagation();let S=at;ni(),w.onSelect?.(S)};Tt.addEventListener("pointerenter",is),Tt.addEventListener("pointermove",Dt),Tt.addEventListener("pointerleave",mi),Tt.addEventListener("pointerdown",rs),Tt.addEventListener("click",Hn);let qt=new po(12,48,"#547d71","#8ba698");qt.position.set(0,.04,.6),qt.scale.z=.85,qt.visible=!1,qt.material.transparent=!0,qt.material.opacity=.3,K.add(qt);let Ut=!1,ii=!1,ss=0,mn="overview",Yt="",bt=!0,gi=!1,ua=-1,At=null,Xc=0,or=!1,da=1,pa=1,fa=0,lr=!1,Dr=0,gt=!1,gn="lounge",cr=[],as=[],wn=null,_i="classic",It=null,wi={},ki={},Gn={},Ai={},Hi={},os={},ri="",Gi=!1,ma=[],qc=!!w.reducedMotion,An=qc||!!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,Yc=window.matchMedia?.("(prefers-reduced-motion: reduce)"),Zc=new qs,Jc=new qs,Ed=new Re,Co={x:0,y:0},_n=null,Vi=null,ga={},_a={photo:null,work:null},Kc=0,vi=pm(K,()=>({bounds:a,obstacles:[{id:"door-sweep",x:4.8,z:1.365,halfX:1.18,halfZ:1.285,angle:0},...Object.keys(I).filter(h=>h!=="rug"&&G[h]?.visible&&Gn[h]==="floor").map(h=>{let _=ih(h);return{id:h,x:_.center.x,z:_.center.z,halfX:_.half.x,halfZ:_.half.z,angle:G[h].rotation.y}})],desk:G.desk.visible?{approach:G.desk.localToWorld(new U(-.4,0,2.28)),seat:G.desk.localToWorld(new U(-.4,.795,1.27)),angle:G.desk.rotation.y+Math.PI-.18}:null}),h=>w.onResidentChange?.(h)),$c=0,mm=new ln(new U(0,1,0),0);for(let h of Object.keys(I)){let _=G[h];_.updateWorldMatrix(!0,!0);let S=_.matrixWorld.clone().invert(),M=new un;_.traverse(A=>{A.isInstancedMesh&&(A.computeBoundingBox(),M.union(A.boundingBox.clone().applyMatrix4(S.clone().multiply(A.matrixWorld))))}),Hi[h]=M,os[h]={legacy:M.clone()},ki[h]=W[h]?Object.keys(W[h])[0]:"default",Gn[h]=h==="calendar"?"left-wall":h==="art"?"back-wall":"floor",Ai[h]={x:_.position.x,y:_.position.y,z:_.position.z,rotation:_.rotation.y*180/Math.PI,style:"oak",model:ki[h],surface:Gn[h]},wi[h]="oak"}for(let h of Object.keys(I)){if(h==="rug"||Gn[h]!=="floor")continue;let _=Hi[h];if(!_||_.isEmpty())continue;let S=_.getCenter(new U),M=_.getSize(new U),A=new wt(N,Ve);A.rotation.x=-Math.PI/2,A.position.set(S.x,.006,S.z),A.scale.set(Math.max(.32,M.x*1.14),Math.max(.32,M.z*1.08),1),A.renderOrder=2,G[h].add(A)}let wd=[];function si(h,_,S,M,A=1){let te=new Kt({color:M,transparent:A<1,opacity:A,depthWrite:A===1});wd.push(te);let V=new wt(Ue,te);return V.position.set(..._),V.scale.set(...S),h.add(V),V}let Ad=xe("",-.32,.94,.02,0,G.stool),Cd=Array.from({length:7},(h,_)=>si(Ad,[0,_*.1,0],[.08,.07,.07],"#f9eee0",.35)),va=xe("",0,1.8,0,0,G.garden);si(va,[0,0,0],[.07,.2,.07],"#6b533c");let gm=[-1,1].map(h=>{let _=xe("",h*.04,0,0,0,va);return si(_,[h*.11,.045,0],[.22,.21,.045],"#e3b15e"),si(_,[h*.08,-.09,0],[.15,.11,.045],"#e6d5a3"),si(_,[h*.16,.08,.025],[.06,.07,.025],"#825f4e"),_}),hr=xe("",.86,-1.23,.41,0,yt);si(hr,[0,0,0],[.3,.25,.23],"#8c9e9a"),si(hr,[.14,.13,0],[.19,.2,.2],"#cabca0"),si(hr,[.24,.11,0],[.12,.065,.1],"#cb9a4c"),si(hr,[.19,.17,.105],[.035,.035,.02],"#344a47"),si(hr,[-.18,-.01,0],[.18,.08,.14],"#607d78");for(let h of[-.07,.07])si(hr,[h,-.15,.01],[.045,.1,.05],"#b08b52");let Rd=xe("",0,1.4,0,0,G.garden),_m=Array.from({length:8},(h,_)=>si(Rd,[Math.sin(_*2.4)*.6,_%3*.24,Math.cos(_*2.4)*.6],[.06,.06,.06],"#e6f4ae")),Ro={steam:Ad,butterfly:va,bird:hr,fireflies:Rd};Object.values(Ro).forEach(h=>{h.visible=!1});let vm={steam:"杯口升起一缕热气，慢慢散在小屋里。",butterfly:"一只小蝴蝶绕着绿植，轻轻停了一会儿。",bird:"窗沿落下一只小鸟，歪着脑袋看了看。",fireflies:"叶片间亮起几粒萤火，像藏起来的小星星。"},Cn="day",On="unknown",ls=!0,cs=!0,Po=0,Qc=0,hs=0,Io=0,en="",eh="",ya=40+Math.random()*35;function th(){return!ii||gt||gi}function ym(){return{condition:On,light:Cn,motion:ls&&!An,events:cs,paused:th(),weatherPaused:!ii||gt||!ls||An,event:en||null,eventElapsed:hs,nextIn:ya,elapsed:Po,precipitation:sr.getState().particles>0,courtyard:sr.getState(),fog:{near:K.fog?.near,far:K.fog?.far}}}function xa(){Object.values(Ro).forEach(h=>{h.visible=!1}),en="",hs=0,Io=0,ya=90+Math.random()*150,bt=!0,w.onMoment?.(null)}function Pd(h=!1){if(Ut||th()||en||h&&!cs)return!1;let _=!["rain","snow","storm","mist"].includes(On),S=["steam"];Cn==="night"&&_&&S.push("fireflies"),Cn!=="night"&&_&&S.push("bird"),Cn!=="night"&&["clear","cloudy"].includes(On)&&S.push("butterfly");let M=S.filter(A=>A!==eh);return en=(M.length?M:S)[Math.floor(Math.random()*(M.length||S.length))],eh=en,hs=0,Io=12,Ro[en].visible=!0,Lo(0),bt=!0,Gt(),w.onMoment?.({id:en,caption:vm[en]}),!0}function Lo(h){en==="steam"&&Cd.forEach((_,S)=>{let M=(S/Cd.length+h*.2)%1;_.position.set(Math.sin(M*7+S)*.08,M*.72,Math.cos(M*6)*.025),_.material.opacity=Math.sin(M*Math.PI)*.46}),en==="butterfly"&&(va.position.set(Math.sin(h*.7)*.52,1.85+Math.sin(h*.9)*.18,Math.cos(h*.7)*.42),va.rotation.y=-h*.7,gm.forEach((_,S)=>{_.rotation.y=(S?1:-1)*(.4+Math.sin(h*9)*.55)})),en==="bird"&&(hr.rotation.y=Math.sin(h*.6)*.25),en==="fireflies"&&_m.forEach((_,S)=>{_.position.set(Math.sin(S*2.4+h*.3)*.65,S%3*.24+Math.sin(h*.6+S)*.1,Math.cos(S*2.4+h*.3)*.6)})}function Do(h){let _=th();for(let[M,A]of Object.entries(Ro)){let te=M===en&&!_;A.visible!==te&&(A.visible=te,bt=!0)}if(!ii||gt)return;let S=Math.min(h,.1);en&&!_?(Io-=S,Io<=0&&xa()):!_&&cs&&!_n&&!At&&(ya-=S,ya<=0&&Pd(!0)),!(!ls||An)&&(Po+=S,Qc+=S,en&&!_&&(hs+=S),!(Qc<1/24)&&(Qc=0,sr.tick(Po)&&(bt=!0),en&&!_&&(Lo(hs),bt=!0)))}function xm(h={}){let _=["clear","cloudy","rain","snow","storm","mist"].includes(h.condition)?h.condition:"unknown",S=ls!==(h.motion!==!1),M=cs!==(h.events!==!1);ls=h.motion!==!1,cs=h.events!==!1,_!==On&&(On=_,en&&xa(),fs(Cn,!0)),M&&!cs&&en&&xa(),S&&(ls||Lo(0),bt=!0,Gt()),w.onAtmosphereChange?.()}function Mm(){xa(),eh="",Po=0,hs=0,ya=40+Math.random()*35,On="unknown",fs(Cn,!0)}let Ur=h=>Math.round(h*100)/100;function Vn(){return{version:1,houseStyle:It?.target||_i,items:{...structuredClone(ae),...Object.fromEntries(Object.keys(I).map(h=>[h,{x:Ur(G[h].position.x),y:Ur(G[h].position.y),z:Ur(G[h].position.z),rotation:Ur(ct.radToDeg(G[h].rotation.y)),style:wi[h],model:ki[h],surface:Gn[h],...re.has(h)?{stored:!0}:{}}]))}}}function Uo(h){return G[h].updateWorldMatrix(!0,!0),Hi[h].clone().applyMatrix4(G[h].matrixWorld)}function bm(){return ri||(re.has(gn)?"已收纳。位置与外观仍保留，功能可以从清单打开。":Gn[gn]!=="floor"?"沿墙拖动；方向键左右移动、上下调高低。挂件会避开窗户和家具。":gn==="rug"?"地毯可铺在家具下。拖动摆放，空白处旋转视角。":"拖动摆放，重叠时保留上一个位置。方向键微调，R 旋转，Ctrl / ⌘ Z 撤销。")}function Nr(){T.dataset.placementBlocked=String(Gi),w.onEditorChange?.({editing:gt,houseStyle:_i,id:gn,label:I[gn],item:Vn().items[gn],canUndo:cr.length>0,canRedo:as.length>0,hint:bm(),blocked:Gi})}function us(h){JSON.stringify(h)!==JSON.stringify(Vn())&&(cr.push(h),cr.length>60&&cr.shift(),as=[]),Nr()}function No(h){if(typeof h!="string")return"classic";let _=v[h]||h;return Object.hasOwn(p,_)?_:"classic"}function Ma(h){let _=No(h);if(T.dataset.houseStyle=_,sr.setWorld(_),_===_i){fs(Cn,!0);return}_!=="classic"&&!R[_]&&Ze(_),_i=_;for(let A of[Me,Le,$,q,Se])A.visible=_==="classic";for(let[A,te]of Object.entries(R))te.visible=A===_,te.userData.parts.forEach(V=>{V.visible=te.visible});let S=f[_],M=S?{[u.tealDark]:S.edge,[u.edge]:S.edge,[u.oak]:S.wood,[u.cream]:S.wall,"#7d9b90":S.lower,"#eae3d0":S.wall,"#c6cab9":S.floor[1]}:{};for(let A of[Ee,le])A.traverse(te=>{te.isInstancedMesh&&(te.userData.baseColors.forEach((V,ne)=>{te.setColorAt(ne,ye.set(M[V]||V))}),te.instanceColor.needsUpdate=!0)});K.updateMatrixWorld(!0),Yt="",bt=!0,ve.shadowMap.needsUpdate=!0,fs(Cn,!0)}function nh(h,_){let S=No(h);if(S===_i&&!It){_?.();return}if(An||!ii){It=null,ji(1),Ma(S),_?.(),Gt();return}let M=It?C:1;It={target:S,phase:"degrade",elapsed:0,degradeDuration:Math.max(.18,.44*M),growDuration:.62,startProgress:M,onCommitted:_},bt=!0}function Sm(h){if(!It)return;It.elapsed+=Math.min(h,.06);let _=S=>S<.5?2*S*S:1-Math.pow(-2*S+2,2)/2;if(It.phase==="degrade"){let S=Math.min(1,It.elapsed/It.degradeDuration),M=ct.lerp(It.startProgress,0,_(S));ji(M),S>=1&&(Ma(It.target),It.onCommitted?.(),It.onCommitted=null,It.phase="grow",It.elapsed=0,ji(0))}else{let S=Math.min(1,It.elapsed/It.growDuration),M=1-Math.pow(1-S,3);ji(M),S>=1&&(It=null,ji(1),ve.shadowMap.needsUpdate=!0)}bt=!0}function Tm(h){if(!gt)return;let _=Vn(),S=No(h);S===_i&&!It||nh(S,()=>us(_))}function Id(h,_){if(wi[h]===_)return;let S=!W[h]&&c.includes(_),M=d[_];S&&!H[h][_]&&(Ye(h,_),ft()),wi[h]=_;let A=_==="cream"?{[u.oak]:"#e6ddc6",[u.wood]:"#c8b696",[u.edge]:"#ab987d",[u.teal]:"#d5cdb5",[u.tealDark]:"#879287",[u.tealLight]:"#e8dcc5",[u.rose]:"#cfa796"}:_==="ink"?{[u.oak]:"#78654f",[u.wood]:"#675541",[u.edge]:"#3f464b",[u.teal]:"#3f546c",[u.tealDark]:"#293b50",[u.tealLight]:"#74899b",[u.rose]:"#bc794f"}:M?{[u.oak]:M.wood,[u.wood]:M.wood,[u.edge]:M.edge,[u.teal]:M.accent,[u.tealDark]:M.dark,[u.tealLight]:M.light,[u.rose]:M.rose,"#d8b68b":M.wood,"#c9a779":M.light,"#dc9b79":M.rose}:{};_==="oak"&&Y.has(h)&&(A[u.teal]=Y.get(h).accent);let te=["#6e9990","#82a89a","#a9c3ac","#c89669","#d4a87a","#bd895d","#e5d8b8","#dbcaab","#6b9890"];G[h].traverse(V=>{!V.isInstancedMesh||V.userData.variant||(V.userData.baseColors.forEach((ne,de)=>{let Te=_!=="oak"&&te.includes(ne)?M?.fabric||(_==="cream"?"#e1d7c4":"#546c85"):ne;V.setColorAt(de,ye.set(A[ne]||Te))}),V.instanceColor.needsUpdate=!0)});for(let[V,ne]of Object.entries(H[h])){ne.visible=V===_;for(let de of ne.userData.doorPanels||[])de.visible=ne.visible}for(let V of L[h]||[])V.visible=!S}function Em(h){let _=`${ki[h]}:${wi[h]}`;if(!os[h][_]){let S=E.map(V=>V.group.rotation.y);for(let V of E)V.group.rotation.y=0;let M=G[h];M.updateWorldMatrix(!0,!0);let A=M.matrixWorld.clone().invert(),te=new un;M.traverse(V=>{if(V.isInstancedMesh){for(let ne=V;ne!==M;ne=ne.parent)if(!ne.visible)return;V.boundingBox||V.computeBoundingBox(),te.union(V.boundingBox.clone().applyMatrix4(A.clone().multiply(V.matrixWorld)))}}),os[h][_]=te,E.forEach((V,ne)=>{V.group.rotation.y=S[ne]})}Hi[h]=os[h][_].clone()}function wm(h){return W[h]?.[ki[h]]?.surfaces||["floor"]}function Wi(h,_={}){let S=G[h],M=Ai[h],A=(_e,pe)=>typeof _e=="number"&&Number.isFinite(_e)?_e:pe,te=W[h]&&typeof _.model=="string"&&Object.hasOwn(W[h],_.model)?_.model:M.model;if(te!==ki[h]){(Y.has(h)||["game","image","together"].includes(h))&&!B[h]?.[te]&&st(h,te);for(let[_e,pe]of Object.entries(B[h]||{}))pe.visible=_e===te;ki[h]=te,wi[h]=""}Id(h,typeof _.style=="string"&&Object.hasOwn(o,_.style)?_.style:"oak"),Em(h);let V=wm(h);Gn[h]=V.includes(_.surface)?_.surface:V.includes(M.surface)?M.surface:V[0];let ne=Gn[h],de=ne!=="floor";S.rotation.y=de?ne==="left-wall"?Math.PI/2:0:ct.degToRad((A(_.rotation,M.rotation)%360+360)%360);let Te=Hi[h].clone().applyMatrix4(new lt().makeRotationY(S.rotation.y));S.position.x=Ur(ct.clamp(A(_.x,M.x),a.minX-Te.min.x,a.maxX-Te.max.x)),S.position.z=Ur(ct.clamp(A(_.z,M.z),a.minZ-Te.min.z,a.maxZ-Te.max.z)),ne==="back-wall"&&(S.position.z=a.minZ-Te.min.z),ne==="left-wall"&&(S.position.x=a.minX-Te.min.x);let J=ne==="left-wall"&&S.position.z+Te.max.z>a.lowWallStart?a.lowWallTop:a.wallTop;S.position.y=de?Ur(ct.clamp(A(_.y,M.y||2.8),.22-Te.min.y,J-Te.max.y)):0,S.updateWorldMatrix(!0,!0),bt=!0,ve.shadowMap.needsUpdate=!0}function ih(h){let _=G[h],S=Hi[h],M=S.getCenter(new U),A=S.getSize(new U).multiplyScalar(.5),te=_.localToWorld(M),V=_.rotation.y;return{center:te,half:A,axes:[new U(Math.cos(V),0,-Math.sin(V)),new U(Math.sin(V),0,Math.cos(V))]}}function Am(h,_){let S=_.center.clone().sub(h.center);return Math.abs(S.y)>=h.half.y+_.half.y-.025?!1:[...h.axes,..._.axes].every(M=>{let A=te=>te.half.x*Math.abs(te.axes[0].dot(M))+te.half.z*Math.abs(te.axes[1].dot(M));return Math.abs(S.dot(M))<A(h)+A(_)-.025})}function ba(h,_=Object.keys(I)){let S=Uo(h),M=Gn[h];if(S.min.x<a.minX-.015||S.max.x>a.maxX+.015||S.min.z<a.minZ-.015||S.max.z>a.maxZ+.015||S.min.y<-.1||S.max.y>a.wallTop+.015)return"超出房间边界";if(M==="left-wall"&&S.max.z>a.lowWallStart&&S.max.y>a.lowWallTop+.015)return"此处是矮墙，挂件需要降低或移向里侧";if(M==="back-wall"&&S.max.x>-5.55&&S.min.x<-1.55&&S.max.y>1.38&&S.min.y<4.55)return"这里是窗户，请移到窗边的实墙";if(h!=="rug"&&S.max.x>3.62&&S.max.z>.08&&S.min.z<2.65&&S.min.y<3.48)return"请给房门留出开合空间";if(h==="rug")return"";let A=ih(h),te=_.find(V=>V!==h&&V!=="rug"&&G[V]?.visible&&Am(A,ih(V)));return te?`与${I[te]}重叠`:""}function Oo(h,_,S){if(Wi(h,_),!ba(h,S))return!0;let M=G[h].position.clone(),A=Gn[h],te=[],V=A!=="floor";for(let ne=-48;ne<=48;ne++)for(let de=V?-19:-40;de<=(V?19:40);de++)te.push([ne,de]);te.sort((ne,de)=>ne[0]**2+ne[1]**2-de[0]**2-de[1]**2);for(let[ne,de]of te){let Te=A==="left-wall"?M.x:M.x+ne*.25,J=A==="back-wall"?M.z:M.z+(V?-ne:de)*.25;if(Wi(h,{..._,x:Te,z:J,y:V?M.y+de*.25:0}),!ba(h,S))return!0}return!1}function rh(h,_,S=!1){let M=Vn().items[h];if(re.has(h))return Wi(h,_),!0;Wi(h,_);let A=ba(h);return Gi=!1,ri="",A&&!(S&&Oo(h,_))?(Wi(h,M),Gi=!0,ri=`${A}，已保留原位。可先移动家具再切换外观。`,!1):(A&&(ri="已放到附近的空位，可继续拖动微调。"),G[h].visible=!0,ee.delete(h),!0)}function ds(h){let _=h?.version===1&&h.items&&typeof h.items=="object"?h.items:Ai;for(let M of Object.keys(ae))delete ae[M];for(let[M,A]of Object.entries(_))/^ext-[0-9a-f]{24}$/.test(M)&&!I[M]&&A&&typeof A=="object"&&(ae[M]=structuredClone(A));Ma(h?.version===1?h.houseStyle:"classic"),ri="",Gi=!1,ma=[];let S=[];for(let M of Object.keys(I)){G[M].visible=!0,ee.delete(M),re.delete(M);let A=_[M]&&typeof _[M]=="object"?_[M]:Ai[M];if(Wi(M,A),A.stored===!0){re.add(M),G[M].visible=!1;continue}if(ba(M,S)&&(ma.push(M),!Oo(M,A,S)&&!Oo(M,Ai[M],S))){if(Y.has(M)){Wi(M,A),G[M].visible=!1,ee.add(M);continue}if(_!==Ai){ds(null),ri="原布局没有足够空位，已恢复默认布置；浏览器中的原记录仍保留。",Nr();return}}S.push(M)}ma.length&&(ri=`已为${ma.map(M=>I[M]).join("、")}避让重叠或门窗；保存后记住新位置。`),Nr(),Gt()}function sh(h){if(h){for(let _ of h.overlayDisposables||[])try{_.dispose?.()}catch{}h.overlayDisposables=[],h.beacons=[],h.traveler=null,h.arcCurve=null,h.overlay&&h.overlay.clear()}}function Ld(h,_,S=.355){let M=ct.degToRad(ct.clamp(Number(h)||0,-90,90)),A=ct.degToRad(ct.clamp(Number(_)||0,-180,180));return new U(S*Math.cos(M)*Math.cos(A),S*Math.sin(M),S*Math.cos(M)*Math.sin(A))}function Cm(){let h=new Date,_=Date.UTC(h.getUTCFullYear(),0,0),S=Math.floor((h.getTime()-_)/864e5),M=ct.degToRad(-23.44*Math.cos(2*Math.PI*(S+10)/365)),A=h.getUTCHours()+h.getUTCMinutes()/60,te=ct.degToRad((12-A)*15);return new U(Math.cos(M)*Math.cos(te),Math.sin(M),Math.cos(M)*Math.sin(te)).normalize()}function Fo(h){let _=z.get(h);if(!_?.earthMesh||!_.voxelMeta?.length)return;let S=Cm(),M=Cn==="night"?1:Cn==="dusk"?.72:.42,A=new ke,te=new ke,V=new ke("#efb468"),ne=new ke("#f6d67a"),de=_.voxelMeta;for(let Te=0;Te<de.length;Te++){let J=de[Te],_e=J.nx*S.x+J.ny*S.y+J.nz*S.z;if(_e>.14)A.set(J.dayTint);else if(_e>=-.14){let pe=(_e+.14)/.28;A.set(J.nightTint).lerp(te.set(J.dayTint),pe).lerp(V,(1-Math.abs(pe*2-1))*.34)}else J.isCity?A.set(J.nightTint).lerp(ne,.55+M*.42):A.set(J.nightTint);_.earthMesh.setColorAt(Te,A)}_.earthMesh.instanceColor&&(_.earthMesh.instanceColor.needsUpdate=!0),bt=!0}function Dd(h,_){let S=z.get(h);if(!S?.overlay)return;sh(S);let M=S.overlay,A=je=>(S.overlayDisposables.push(je),je),te=je=>je&&Number.isFinite(Number(je.lat))&&Number.isFinite(Number(je.lon)),V=A(new dn(.038,.062,.038)),ne=A(new dn(.056,.056,.056)),de=new U(0,1,0),Te=(je,$e,qe,Mt,vn=.355)=>{let Rn=Ld(je,$e,1).normalize(),yn=new Zt;yn.userData={station:h,baseRadius:vn,dir:Rn};let Wn=new wt(V,A(new Kt({color:qe,toneMapped:!1})));Wn.position.y=.028,Wn.userData.station=h;let dr=new wt(ne,A(new Kt({color:Mt,toneMapped:!1})));return dr.position.y=.074,dr.userData.station=h,yn.add(Wn,dr),yn.position.copy(Rn).multiplyScalar(vn),yn.quaternion.setFromUnitVectors(de,Rn),M.add(yn),S.beacons.push(yn),yn.position.clone()},J=_?.primary;if(!te(J)){Te(35,118,"#d97a58","#f4ca64",.345),bt=!0;return}let _e=Te(Number(J.lat),Number(J.lon),"#e06d53","#f4ca64"),pe=Array.isArray(_?.waypoints)?_.waypoints.slice(0,6).filter(te):[];if(pe.length){let je=A(new dn(.028,.028,.028)),$e=A(new Kt({color:"#fff6df",toneMapped:!1}));for(let qe of pe){let Mt=new wt(je,$e);Mt.position.copy(Ld(Number(qe.lat),Number(qe.lon),.362)),Mt.userData.station=h,M.add(Mt)}}let Ie=_?.companion_peer;if(_?.arc?.same_city||Ie?.co_present){let je=_e.clone().normalize(),$e=new U().crossVectors(je,Math.abs(je.y)<.9?de:new U(1,0,0)).normalize(),qe=new U().crossVectors(je,$e).normalize(),Mt=Array.from({length:25},(Rn,yn)=>{let Wn=yn/24*Math.PI*2;return _e.clone().addScaledVector(je,.042).addScaledVector($e,Math.cos(Wn)*.085).addScaledVector(qe,Math.sin(Wn)*.085)}),vn=new Gr(A(new Et().setFromPoints(Mt)),A(new er({color:"#f6d67a",transparent:!0,opacity:.9,toneMapped:!1})));vn.userData.station=h,M.add(vn)}else if(te(Ie)){let je=Te(Number(Ie.lat),Number(Ie.lon),"#4f9d95","#a7e6dc"),$e=_e.distanceTo(je);if($e>.03){let qe=_e.clone().add(je).multiplyScalar(.5);qe.lengthSq()<1e-4&&qe.set(0,1,0),qe.normalize().multiplyScalar(.355*(1.34+Math.min(.32,$e*.35)));let Mt=new Wr(_e.clone().multiplyScalar(1.06),qe,je.clone().multiplyScalar(1.06)),vn=new Gr(A(new Et().setFromPoints(Mt.getPoints(22))),A(new er({color:"#f4ca64",transparent:!0,opacity:.82,toneMapped:!1})));vn.userData.station=h;let Rn=new wt(A(new dn(.036,.036,.036)),A(new Kt({color:"#fff6df",toneMapped:!1})));Rn.position.copy(Mt.getPoint(0)),Rn.userData.station=h,M.add(vn,Rn),S.arcCurve=Mt,S.traveler=Rn}}bt=!0}function Rm(h,_){Ut||!h||(se.set(h,_?structuredClone(_):null),z.has(h)&&(Dd(h,_||null),Fo(h),Gt(!1)))}function Ud(h){ae[h]=Vn().items[h],sh(z.get(h)),G[h].traverse(_=>{if(!_.isInstancedMesh)return;let S=Z.indexOf(_);S>=0&&Z.splice(S,1),De-=_.count,_.dispose()}),G[h].removeFromParent();for(let _ of[G,I,P,W,H,B,wi,ki,Gn,Ai,Hi,os])delete _[h];Y.delete(h),z.delete(h),ee.delete(h),re.delete(h)}function Nd(h){if(Ut||!Array.isArray(h))return;if(gt){ue=structuredClone(h);return}let _=h.filter(M=>/^ext-[0-9a-f]{24}$/.test(M?.id)),S=new Set(_.map(M=>M.id));for(let M of Y.keys())S.has(M)||Ud(M);for(let M of _){let A=M.id,te=["pedestal","camera","telephone","chess","gallery","monitor","globe"].includes(M.model)?M.model:"pedestal",V={...M,model:te,accent:/^#[0-9a-f]{6}$/i.test(M.accent)?M.accent:u.teal},ne=Y.get(A);if(ne&&ne.model!==te&&Ud(A),Y.set(A,V),I[A]=String(V.label||"拓展家具"),P[A]={...P[A]||{},label:I[A],...V.richTooltip?{richTooltip:V.richTooltip}:{}},G[A]){if(ne.accent!==V.accent){let _e=wi[A];wi[A]="",Id(A,_e)}continue}let de=te==="gallery"?i:["floor"];W[A]={[te]:{label:I[A],surfaces:de}},G[A]=xe(A),H[A]={},os[A]={},ki[A]=te,wi[A]="",Gn[A]=de[0];let Te=te==="globe"?{x:2.1,z:1.2}:{x:0,z:.5};Ai[A]={x:Te.x,y:te==="gallery"?3.4:0,z:te==="gallery"?-4.2:Te.z,rotation:0,style:"oak",model:te,surface:de[0]},st(A,te);let J=ae[A]||Ai[A];J.stored===!0?(Wi(A,J),G[A].visible=!1,re.add(A)):Oo(A,J,Object.keys(I).filter(_e=>_e!==A))||(Wi(A,J),G[A].visible=!1,ee.add(A)),delete ae[A]}I[gn]||(gn="lounge"),P[mn]||(mn="overview"),Yt="",Vi=null,ve.shadowMap.needsUpdate=!0,bt=!0,T.dataset.voxelCount=String(De),Nr(),Gt()}function Sa(h){let _=ga[h];_&&(_.removeFromParent(),_.geometry.dispose(),_.material.map?.dispose(),_.material.dispose(),delete ga[h])}function Od(h,_,S){Sa(h),_.colorSpace=Qt;let M=h==="photo",A=new wt(new Sn(M?.47:.78,M?.69:.62),new Kt({map:_,side:Ln}));A.userData={station:M?"art":"desk",roomObject:structuredClone(S.ref),title:S.title},M?(A.position.set(0,0,.16),G.art.add(A)):(A.rotation.x=-Math.PI/2,A.rotation.z=-.12,A.position.set(.96,1.45,.27),G.desk.add(A)),ga[h]=A,bt=!0,Gt()}function Bo(h){let _=h?.ref;return _?[_.kind,_.id,_.revision,_.scope].join("\0"):""}function Pm(h){if(!(Ut||!h)){if(Object.hasOwn(h,"work")&&Bo(h.work)!==Bo(_a.work)&&(_a.work=h.work,Sa("work"),h.work)){let _=document.createElement("canvas");_.width=520,_.height=410;let S=_.getContext("2d");S.fillStyle="#fff4d8",S.fillRect(0,0,520,410),S.fillStyle="#3e514a",S.font="bold 30px sans-serif",S.fillText(String(h.work.title||"原稿").slice(0,14),32,62),S.font="24px sans-serif";let M=[...String(h.work.summary||"")];for(let A=0;A<5;A++)S.fillText(M.slice(A*17,A*17+17).join(""),32,125+A*46);Od("work",new hi(_),h.work)}if(Object.hasOwn(h,"photo")&&(Bo(h.photo)!==Bo(_a.photo)||h.photo?.image!==_a.photo?.image)){let _=++$c;_a.photo=h.photo,Sa("photo");let S=h.photo;if(S&&/^data:image\/(jpeg|png);base64,/.test(S.image||"")){let M=new Image;M.onload=()=>{if(Ut||_!==$c)return;let A=document.createElement("canvas");A.width=470,A.height=690;let te=A.getContext("2d"),V=Math.min(450/M.width,670/M.height);te.fillStyle="#fff4d8",te.fillRect(0,0,470,690),te.drawImage(M,(470-M.width*V)/2,(690-M.height*V)/2,M.width*V,M.height*V),Od("photo",new hi(A),S)},M.src=S.image}}bt=!0,Gt()}}function Im(h){if(!gt)return;let _=Vn(),S={..._.items[gn],...h};h.model&&h.model!==_.items[gn].model&&(delete S.surface,S.y=2.8),rh(gn,S,!!(h.model||h.surface||h.style)),us(_),Gt()}function Lm(h){if(!gt||!I[gn])return;let _=Vn(),S=gn;Gi=!1,ri="",h?(re.add(S),ee.delete(S),G[S].visible=!1):(re.delete(S),rh(S,_.items[S],!0)||(_.items[S].stored&&re.add(S),G[S].visible=!1,ri="房间暂时没有合适空位，仍保留在收纳中。可先移动或收纳其他家具。")),Yt="",ve.shadowMap.needsUpdate=!0,bt=!0,us(_),Gt()}function ah(h){!gt||!I[h]||(gn=h,Yt="",ri="",Gi=!1,Nr(),Gt())}function Dm(h){if(wa(),!h&&It){let _=It;It=null,ji(1),Ma(_.target),_.onCommitted?.()}if(gt=!!h,qt.visible=gt,cr=[],as=[],mn="overview",Yt="",ni(),Ta("overview"),Nr(),!gt&&ue){let _=ue;ue=null,Nd(_)}Do(0),w.onAtmosphereChange?.(),Gt()}function Um(h=!1){if(!gt)return;let _=h?as:cr,S=h?cr:as;_.length&&(S.push(Vn()),ds(_.pop()))}function zo(){return{position:[13.5,12.8,16.2],target:[0,1.15,.5],fov:38}}let ko=null;function ji(h){if(Ut)return;let _=ct.clamp(Number(h)||0,0,1);if(_>=1)ve.clippingPlanes=Q,C<1&&(ve.shadowMap.enabled=X,ve.shadowMap.needsUpdate=!0);else{let S=It?18.5:5.05;D.constant=ct.lerp(-1.05,S,_),ve.clippingPlanes=[D],ve.shadowMap.enabled&&(ve.shadowMap.enabled=!1)}C=_,bt=!0}function Fd(h){if(Ut)return;let _=ct.clamp(Number(h)||0,0,1);gi&&ps(),ko=_<1?_:null,mn="overview",Yt="",At=null,oh(),or=!0;let S=Ho(zo());fe.position.copy(S.t).lerp(S.p,.38+.62*_),Ce.target.copy(S.t),fe.fov=S.fov,fe.updateProjectionMatrix(),Gt()}function Bd(h){if(h==="overview")return gt?{position:[7.8,17,12.8],target:[0,0,0],fov:40}:zo();let _=G[h];if(!_||!_.visible)return zo();let S=Hi[h]?.getCenter(new U)||new U(0,1.6,0),M=_.localToWorld(S),A=new U(2.7,3.4,7.2).applyAxisAngle(new U(0,1,0),_.rotation.y);return{position:Ea(M.clone().add(A)).toArray(),target:M.toArray(),fov:40,focusId:h}}function zd(){return[...Z,...Object.values(ga),...gt?[]:vi.meshes].filter(h=>{for(let _=h;_;_=_.parent)if(!_.visible)return!1;return!0})}function Ho(h){let _=new U(...h.position),S=new U(...h.target);if(fe.aspect<1.25&&_.sub(S).multiplyScalar(1+(1.25-fe.aspect)*.64).add(S),h.focusId){K.updateMatrixWorld(!0);let M=zd(),A=_.clone().sub(S),te=[[0,0],[-.5,0],[.5,0],[-.9,1],[.9,1],[0,4]],V=Uo(h.focusId).getSize(new U).multiplyScalar(.37),ne=[S,S.clone().add(new U(V.x,0,0)),S.clone().add(new U(-V.x,0,0)),S.clone().add(new U(0,0,V.z)),S.clone().add(new U(0,0,-V.z)),S.clone().add(new U(0,V.y,0))],de=-1;for(let[Te,J]of te){let _e=Ea(A.clone().applyAxisAngle(new U(0,1,0),Te).add(S));_e.y+=J;let pe=0;for(let Ie of ne){Jc.set(_e,Ie.clone().sub(_e).normalize()),Jc.far=_e.distanceTo(Ie)+.1;let je=Jc.intersectObjects(M,!1)[0];(!je||je.object.userData.station===h.focusId)&&pe++}if(pe>de&&(de=pe,_.copy(_e)),pe===ne.length)break}}return{p:_,t:S,fov:h.fov||38}}function oh(){or||(Ce.enableDamping=!1,Ce.update(),Ce.enableDamping=!0),fe.up.set(0,1,0)}function kd(h,_=1.45){let S=Ho(h);if(oh(),or=!0,Yt="",An||fe.position.distanceToSquared(S.p)<1e-5)fe.position.copy(S.p),Ce.target.copy(S.t),fe.fov=S.fov,fe.updateProjectionMatrix(),At=null;else{let M=fe.position.clone(),A=Ce.target.clone(),te=M.clone().lerp(S.p,.5),V=M.distanceTo(S.p);te.y+=Math.min(4,V*.26),te.x+=Math.min(2.8,V*.18),At={curve:new Vr([M,te,S.p]),start:A,end:S.t,fov:fe.fov,endFov:S.fov,duration:_,time:0}}Gt()}function ps(){gi=!1,bt=!0,w.onTourChange?.(!1),w.onShotChange?.("自由观察"),w.onAtmosphereChange?.()}function Ta(h,_={}){ko=null,ps(),Yt="",mn=P[h]?h:"overview",w.onFocusChange?.(mn);let S=typeof _?.duration=="number"&&Number.isFinite(_.duration)&&_.duration>=0?_.duration:1.45;kd(Bd(mn),S)}function Nm(h){if(h==="resident"&&!gt){vi.greet(fe.position),w.onResidentSelect?.();return}if(h==="entrance"){Yd();return}if(gt){ah(h);return}P[h]&&(Ta(h),w.onSelect?.(h==="art"?"album":h))}function Ea(h){h.x=Math.max(-5.25,h.x),h.z=Math.max(-3.85,h.z),h.y=Math.max(1.35,h.y);for(let _ of Object.keys(I).filter(S=>S!=="rug"&&G[S].visible)){let S=Uo(_).expandByScalar(.3);h.x>S.min.x&&h.x<S.max.x&&h.z>S.min.z&&h.z<S.max.z&&(h.y=Math.max(h.y,S.max.y+.3))}return h}function lh(){ua=(ua+1)%g.length;let h=g[ua],_=G[h.anchor],S=new U(...h.target);_&&_.localToWorld(S);let M=h.points.map(V=>{let ne=new U(...V);return _&&_.localToWorld(ne),Ea(ne)});oh(),or=!0;let A=fe.position.clone(),te=A.clone().lerp(M[0],.5);te.y=Math.max(A.y,M[0].y)+1,At={curve:new Vr([A,te,...M],!1,"centripetal"),start:Ce.target.clone(),end:S,fov:fe.fov,fovs:[fe.fov,fe.fov,...h.fovs],endFov:h.fovs.at(-1),duration:h.seconds,time:0,bank:h.bank,cinematic:!0},w.onShotChange?.(h.label),Do(0),w.onAtmosphereChange?.()}function Om(){return gi?(ps(),At=null,!1):gt?!1:An?(w.onShotChange?.("已开启减少动态效果 · 可手动选择家具"),!1):(gi=!0,Yt="",mn="overview",ua=-1,w.onTourChange?.(!0),w.onFocusChange?.("overview"),lh(),!0)}function Fm(h,_,S,M,A,te){let ne=Math.max(1,A),de=Math.max(1,te),Te=Math.min(S,Math.max(120,ne-10*2)),J=Math.min(M,Math.max(28,de-10*2)),_e=h+14,pe=_-J-12;return(_e+Te>ne-10||pe<58&&_e+Te>ne-148)&&(_e=h-Te-14),pe<10&&(pe=_+18),_e<248&&pe+J>de-54&&(pe=Math.min(pe,de-54-J-6)),{left:Math.round(ct.clamp(_e,10,Math.max(10,ne-Te-10))),top:Math.round(ct.clamp(pe,10,Math.max(10,de-J-10)))}}function ch(){if(gi||_n||At){ni();return}let h=Yt||(pi?at:""),_=h==="resident"?{label:vi.getState().label+" · 查看角色"}:h==="entrance"?{label:lr?"关上房门":"打开房门"}:gt&&I[h]?{label:I[h]}:P[h];if(!_){if(at&&!gt){ar();return}ni();return}ti();let S=!gt&&!Vi?.title&&_.richTooltip&&typeof _.richTooltip=="object"?_.richTooltip:null,M=!!(S&&S.connected&&S.actionLabel);M?(at=h,Tt.classList.add("is-interactive")):(at="",pi=!1,Tt.classList.remove("is-interactive")),Tt.hidden=!1,Tt.classList.toggle("is-rich-globe",!!S);let A=S?JSON.stringify([h,S.title,S.line1,S.line2,S.weatherText,S.actionLabel,S.connected]):`p:${h}:${!gt&&Vi?.title?Vi.title:_.label}`;if(A!==fi)if(fi=A,S){let te=(ne,de,Te)=>{let J=document.createElement(ne);return de&&(J.className=de),Te&&(J.textContent=String(Te)),J};Tt.replaceChildren();let V=te("div","globe-tip-head");if(S.connected){let ne=te("span","globe-tip-dot");ne.setAttribute("aria-hidden","true"),V.appendChild(ne)}if(V.appendChild(te("strong","",S.title||_.label||"")),Tt.appendChild(V),S.line1&&Tt.appendChild(te("div","globe-tip-line",S.line1)),M){let ne=te("div","globe-tip-foot");S.weatherText&&ne.appendChild(te("span","globe-tip-weather",S.weatherText));let de=te("button","globe-tip-action",`${S.actionLabel} ↗`);de.type="button",de.setAttribute("data-globe-tip-action","1"),ne.appendChild(de),Tt.appendChild(ne)}else S.line2&&Tt.appendChild(te("div","globe-tip-meta",S.line2))}else Tt.textContent=!gt&&Vi?.title?Vi.title:_.label;if(!pi){let te=Tt.offsetWidth||(S?236:138),V=Tt.offsetHeight||(S?74:34),ne=Fm(Co.x,Co.y,te,V,da,pa);Tt.style.left=`${ne.left}px`,Tt.style.top=`${ne.top}px`}}function Gt(h=!0){if(Ut)return;let _=!or&&Ce.enabled?Ce.update():!1;if(!h&&!_&&!bt)return;bt=!1;let S=gt?gn:Yt,M=G[S];En.visible=!!M?.visible&&!gi&&!At&&(gt||!_n),En.material.opacity=gt?.85:.32,En.material.color.set(Gi&&gt?"#ca6859":"#dfb55d"),M&&En.box.copy(Hi[S]?Uo(S):new un().setFromObject(M)).expandByScalar(.035),or&&fe.lookAt(Ce.target),ve.render(K,fe),ch()}function Hd(h){if(!ii||Ut)return;let _=Math.max(0,(h-Xc)/1e3);if(Xc=h,At){bt=!0,At.time+=_;let A=Math.min(1,At.time/At.duration),te=At.cinematic?A:ct.clamp(A*A*A*(A*(A*6-15)+10),0,1);if(fe.position.copy(At.curve.getPointAt(te)),At.cinematic&&Ea(fe.position),Ce.target.lerpVectors(At.start,At.end,At.cinematic?Math.min(1,A*2.6)**.7:te),At.fovs){let V=A*(At.fovs.length-1),ne=Math.min(At.fovs.length-2,Math.floor(V));fe.fov=ct.lerp(At.fovs[ne],At.fovs[ne+1],V-ne)}else fe.fov=ct.lerp(At.fov,At.endFov,te);fe.up.set(Math.sin(Math.PI*A)*(At.bank||0),1,0).normalize(),fe.updateProjectionMatrix(),A>=1&&(At=null,gi&&lh())}let S=fa;fa=An?mn==="wardrobe"?1:0:ct.damp(fa,mn==="wardrobe"?1:0,5,_),Math.abs(S-fa)>1e-4&&(bt=!0,ve.shadowMap.needsUpdate=!0);for(let A of E)A.group.rotation.y=A.side*fa*1.65;let M=Dr;if(Dr=An?Number(lr):ct.damp(Dr,Number(lr),4.5,_),ge.rotation.y=Dr===0?0:-Dr*Math.PI*.55,Math.abs(M-Dr)>1e-4&&(bt=!0,ve.shadowMap.needsUpdate=!0),Sm(_),Do(_),Kc+=_,vi.tick(_,{paused:gt,reduced:An,viewer:fe.position})&&(bt=!0,Kc>=.16&&(ve.shadowMap.needsUpdate=!0,Kc=0)),!gt&&z.size){if(ie+=_,oe+=_,oe>=60){oe=0;for(let A of z.keys())Fo(A)}if(!An){let A=!1;for(let[te,V]of z){if(!G[te]?.visible||!V.spinner?.parent?.visible)continue;let ne=Yt===te;if(V.spinSpeed=ct.damp(V.spinSpeed,ne?.105:.38,6,_),V.hoverLift=ct.damp(V.hoverLift,ne?.028:0,8,_),V.spinner.rotation.y=(V.spinner.rotation.y+_*V.spinSpeed)%(Math.PI*2),V.spinner.position.y=V.hoverLift,V.traveler&&V.arcCurve){let de=ie*.22%1;V.traveler.position.copy(V.arcCurve.getPoint(de))}if(V.beacons.length){let de=Math.sin(ie*2.6)*.009;for(let Te of V.beacons)Te.position.copy(Te.userData.dir).multiplyScalar(Te.userData.baseRadius+de)}A=!0}A&&(bt=!0)}}Gt(!1),ss=requestAnimationFrame(Hd)}function Go(){if(Ut)return;let h=Math.max(1,T.clientWidth),_=Math.max(1,T.clientHeight);if(!(h===da&&_===pa)){if(da=h,pa=_,fe.aspect=da/pa,fe.updateProjectionMatrix(),ve.setSize(da,pa,!1),ko!==null){Fd(ko);return}if(!gi){let S=Ho(Bd(mn));fe.position.copy(S.p),Ce.target.copy(S.t),fe.up.set(0,1,0),fe.fov=S.fov,fe.updateProjectionMatrix(),or=!0,At=null}Gt()}}function hh(h){let _=!!h&&!document.hidden;Ut||_===ii||(ii=_,ii?(Go(),Xc=performance.now(),ss=requestAnimationFrame(Hd)):(wa(),ni(),cancelAnimationFrame(ss),ss=0),Do(0),w.onAtmosphereChange?.())}let ur=null,Gd={sunny:{hemi:1,sun:1,fog:1,exp:1,tint:"#ffffff"},cloudy:{hemi:1.15,sun:.7,fog:.85,exp:.95,tint:"#e0e8e8"},rain:{hemi:.85,sun:.4,fog:.5,exp:.85,tint:"#b0c4de"},storm:{hemi:.65,sun:.25,fog:.35,exp:.75,tint:"#708090"},snow:{hemi:1.3,sun:.85,fog:.6,exp:1.1,tint:"#f0f8ff"},mist:{hemi:.75,sun:.45,fog:.25,exp:.9,tint:"#d1ded9"}};function fs(h,_=!1){let S=["night","dusk","dawn"].includes(h)?h:"day";if(!_&&S===Cn&&K.background)return;S!==Cn&&en&&xa(),Cn=S;let M=m[_i]||m.classic,A=Gd[On]||Gd.sunny,te=new ke(M.sky[S]||M.sky.day);On!=="sunny"&&te.lerp(new ke(A.tint),.3),K.background=te;let[V,ne]=M.fog;K.fog=new Va(K.background,V*A.fog,ne*A.fog),ve.toneMappingExposure=M.exposure*A.exp*(S==="night"?.9:1);let de=S==="night",Te=S==="dusk",J=S==="dawn",_e=de?.92:Te?1.35:J?1.5:1.95;vt.intensity=_e*M.hemiScale*A.hemi,vt.color.set(M.hemiSky[S]).lerp(new ke(A.tint),.2),vt.groundColor.set(M.hemiGround[S]);let pe=de?.55:Te?3.2:J?3.4:5;Je.intensity=pe*M.sunScale*A.sun,Je.position.set(...J?[6,6,-3.8]:Te?[-8,6,3.5]:de?[-4,8,-2]:[-2.5,7.5,8.2]),Je.color.set(M.sunColor[S]).lerp(new ke(A.tint),.3),xt.intensity=(de?.4:.55)*M.lampBoost*A.hemi,xt.color.set(M.fillTint),zt.intensity=(de?.24:.34)*(_i==="loft"?1.3:1)*A.hemi,zt.color.set(M.rimTint),kt.intensity=(de?24:5)*M.lampBoost,Rt.intensity=(de?18:4)*M.lampBoost,Ve.opacity=de?.12:.26,Ei.opacity=kn.opacity=de?.32:.62,We.opacity=_i==="coastal"?de?.08:.11:de?.09:.13,sr.setWeather(On,Cn);for(let Ie of z.keys())Fo(Ie);T.dataset.weather=On,T.dataset.light=Cn,ve.shadowMap.needsUpdate=!0,Gt()}function _1(h){if(!ur)return;ur.elapsed+=h;let _=Math.min(ur.elapsed/ur.duration,1),S=_<.5?2*_*_:1-Math.pow(-2*_+2,2)/2,M=ur.mode==="night",A=ur.mode==="dusk",te=ur.mode==="dawn",V=["rain","storm","snow","mist","cloudy"].includes(On),ne=On==="mist",de=On==="storm",Te=On==="snow",J=m[_i]||m.classic,_e=new ke(M?V?"#293a4a":"#253a49":A?V?"#bab9c1":"#dcc8bb":te?V?"#c4ced0":"#e0dacc":ne?"#d1ded9":Te?"#d2e0e5":de?"#93a8b2":V?"#bdcec9":"#c7d6d8");K.background.lerp(_e,S),_>=1&&(ur=null),bt=!0}function Vo(h){let _=ve.domElement.getBoundingClientRect();Ed.set((h.clientX-_.left)/_.width*2-1,-(h.clientY-_.top)/_.height*2+1),Zc.setFromCamera(Ed,fe),K.updateMatrixWorld(!0);let S=Zc.intersectObjects(zd(),!1)[0]?.object?.userData;Vi=!gt&&S?.roomObject?{ref:S.roomObject,title:S.title}:null;let M=S?.station||"";return P[M]||M==="entrance"||!gt&&M==="resident"||gt&&I[M]?M:""}function Vd(h,_){Vo(h);let S=Gn[_],M=G[_],A=S==="back-wall"?new ln(new U(0,0,1),-M.position.z):S==="left-wall"?new ln(new U(1,0,0),-M.position.x):mm;return Zc.ray.intersectPlane(A,new U)}function Wd(h){if(h.button===0){if(gt){let _=Vo(h),S=I[_]?Vd(h,_):null;I[_]&&S&&(h.stopImmediatePropagation(),h.preventDefault(),At=null,ah(_),Ce.enabled=!1,wn={id:_,before:Vn(),offset:G[_].position.clone().sub(S),pointerId:h.pointerId},ve.domElement.setPointerCapture(h.pointerId))}_n={x:h.clientX,y:h.clientY,id:h.pointerId,moved:!1},Yt="",ni(),bt=!0}}function jd(h){if(_n&&Math.hypot(h.clientX-_n.x,h.clientY-_n.y)>7&&(_n.moved=!0),wn&&h.pointerId===wn.pointerId){let _=Vd(h,wn.id);_&&_n?.moved&&(_.add(wn.offset),rh(wn.id,{...Vn().items[wn.id],x:Math.round(_.x*4)/4,y:Math.round(_.y*4)/4,z:Math.round(_.z*4)/4}),Nr(),Gt());return}if(!_n&&h.pointerType!=="touch"){let _=ve.domElement.getBoundingClientRect();Co.x=h.clientX-_.left,Co.y=h.clientY-_.top;let S=Vo(h);Yt!==S&&(bt=!0),Yt=S,ve.domElement.style.cursor=Yt?"pointer":"grab",ch()}}function Xd(h){if(wn&&h.pointerId===wn.pointerId){let _=wn.before;wn=null,_n=null,Ce.enabled=!0,ve.domElement.hasPointerCapture(h.pointerId)&&ve.domElement.releasePointerCapture(h.pointerId),us(_),Gt();return}if(_n&&_n.id===h.pointerId&&!_n.moved){let _=Vo(h);!gt&&Vi?w.onObjectSelect?.(structuredClone(Vi.ref)):_&&Nm(_)}_n=null}function wa(){if(wn){let{before:h,pointerId:_}=wn;wn=null,Ce.enabled=!0,ds(h),ve.domElement.hasPointerCapture(_)&&ve.domElement.releasePointerCapture(_)}_n=null}function Wo(h){wn&&h.type==="pointerleave"||(wa(),Yt="",bt=!0,ch())}function qd(){ps(),At=null,or=!1,fe.up.set(0,1,0),Yt="",ni()}function Yd(h,_=!0){let S=typeof h=="boolean"?h:!lr;return S===lr?lr:(lr=S,T.dataset.doorOpen=String(S),bt=!0,An&&(Dr=Number(S),ge.rotation.y=S?-Math.PI*.55:0,ve.shadowMap.needsUpdate=!0,Gt()),_&&w.onDoorChange?.(S),S)}function uh(h){if(An=qc||h.matches,An){if(ps(),At=null,It){let _=It;It=null,ji(1),Ma(_.target),_.onCommitted?.()}Ta(mn),Lo(0)}bt=!0,Gt(),w.onAtmosphereChange?.()}function Zd(h){h.preventDefault(),hh(!1),w.onError?.("显卡连接中断，请重试加载小屋")}let ai=ve.domElement;ai.addEventListener("pointerdown",Wd,!0),ai.addEventListener("pointermove",jd),ai.addEventListener("pointerup",Xd),ai.addEventListener("pointercancel",Wo),ai.addEventListener("pointerleave",Wo),ai.addEventListener("webglcontextlost",Zd),Ce.addEventListener("start",qd),Yc?.addEventListener?.("change",uh);let Jd=new ResizeObserver(Go);Jd.observe(T);let Kd=Ho(zo());return fe.position.copy(Kd.p),Ce.target.copy(Kd.t),fs(w.light),ds(w.layout),Go(),w.onTourChange?.(!1),w.onShotChange?.("自由观察"),T.dataset.doorOpen="false",{setTheme(h){let _=No(h);if(gt){let S=Vn();nh(_,()=>us(S))}else nh(_)},focus:Ta,resize:Go,setActive:hh,setLight:fs,toggleTour:Om,setEntranceProgress:Fd,setConstructionProgress:ji,setStationLabels(h){for(let[_,S]of Object.entries(h||{}))if(I[_]){if(typeof S=="string")P[_]={...P[_],label:S,richTooltip:null};else if(S&&typeof S=="object"){let M=typeof S.label=="string"&&S.label?S.label:P[_]?.label||I[_];P[_]={...P[_],label:M,richTooltip:S.richTooltip||null}}}bt=!0,Gt()},setGlobeTelemetry:Rm,setReducedMotion(h){qc=!!h,uh({matches:!!Yc?.matches})},setAtmosphere:xm,getAmbientState:ym,resetAtmosphere:Mm,encounter:Pd,nextShot(){return gt||An?!1:(gi=!0,mn="overview",Yt="",w.onTourChange?.(!0),lh(),!0)},getLayout:Vn,setEditing:Dm,selectFurniture:ah,updateFurniture:Im,setFurnitureStored:Lm,updateHouseStyle:Tm,undoEdit:Um,toggleDoor:Yd,setFurnitureCatalog:Nd,setRoomTraces:Pm,setResident(h){vi.setContext(h),vi.tick(0,{paused:gt,reduced:An}),bt=!0,ve.shadowMap.needsUpdate=!0,Gt()},getResidentState(){return vi.getState()},focusResident(){if(gt||!vi.getState().visible)return;let h=vi.getState(),{x:_,z:S}=h.position,M=h.appearance?.height||1,A=h.phase==="seated"?h.facing-1.05:h.facing+.6,te=h.phase==="seated"?2.25:3,V=Ea(new U(_+Math.sin(A)*te,2.2*M,S+Math.cos(A)*te));ps(),kd({position:V.toArray(),target:[_,1.35*M,S],fov:42}),vi.greet(V)},getCatalog(){return{furniture:{...I},styles:{...o},surfaces:{...n},objectModels:structuredClone(W),houseStyles:Object.fromEntries(Object.entries(p).map(([h,_])=>[h,{..._}])),styleDetails:Object.fromEntries(Object.entries(l).map(([h,_])=>[h,{note:_.note,models:Object.fromEntries(Object.keys(I).map((S,M)=>[S,_.models[M]]))}]))}},setLayout(h){wa(),It=null,ji(1),cr=[],as=[],ds(h)},restoreDefaults(){if(!gt)return;let h=Vn();ds({version:1,items:Ai}),us(h)},reset(){wa(),Ta("overview")},getState(){return{editing:gt,editId:gn,houseStyle:_i,placementBlocked:Gi,placementMessage:ri,storedFurniture:[...re,...ee],roomTraces:Object.fromEntries(Object.entries(ga).map(([h,_])=>[h,structuredClone(_.userData.roomObject)])),layoutRepairs:[...ma],placementIssues:Object.fromEntries(Object.keys(I).filter(h=>G[h].visible).map(h=>[h,ba(h)]).filter(([,h])=>h)),doorOpen:lr,doorAngle:ge.rotation.y,tourRunning:gi,shotIndex:ua,moving:!!At,constructionProgress:C,camera:{position:fe.position.toArray(),target:Ce.target.toArray(),fov:fe.fov,up:fe.up.toArray()}}},dispose(){if(!Ut){hh(!1),Ut=!0,Jd.disconnect(),Yc?.removeEventListener?.("change",uh),$c++,Sa("photo"),Sa("work"),vi.dispose(),sr.dispose(),Ce.removeEventListener("start",qd),Ce.dispose(),ai.removeEventListener("pointerdown",Wd,!0),ai.removeEventListener("pointermove",jd),ai.removeEventListener("pointerup",Xd),ai.removeEventListener("pointercancel",Wo),ai.removeEventListener("pointerleave",Wo),ai.removeEventListener("webglcontextlost",Zd),ni(),Tt.removeEventListener("pointerenter",is),Tt.removeEventListener("pointermove",Dt),Tt.removeEventListener("pointerleave",mi),Tt.removeEventListener("pointerdown",rs),Tt.removeEventListener("click",Hn),Z.forEach(h=>h.dispose()),Ue.dispose(),Be.dispose();for(let h of z.values())sh(h);z.clear(),se.clear(),wd.forEach(h=>h.dispose()),N.dispose(),Ve.dispose(),Xe.dispose(),Nn.dispose(),Ei.dispose(),kn.dispose(),ut.dispose(),rr.dispose(),tt.dispose(),We.dispose(),dt.geometry.dispose(),dt.material.dispose(),En.geometry.dispose(),En.material.dispose(),qt.geometry.dispose(),qt.material.dispose(),ve.dispose(),T.replaceChildren(),r.delete(T)}}}}return{mount(T,w={}){if(r.has(T))return r.get(T);let P=x(T,w);return r.set(T,P),P}}})();})();
/**
 * @license
 * Copyright 2010-2026 Three.js Authors
 * SPDX-License-Identifier: MIT
 */
