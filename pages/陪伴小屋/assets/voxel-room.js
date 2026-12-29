(()=>{var Ec="183",as={LEFT:0,MIDDLE:1,RIGHT:2,ROTATE:0,DOLLY:1,PAN:2},os={ROTATE:0,PAN:1,DOLLY_PAN:2,DOLLY_ROTATE:3},um=0,dd=1,dm=2;var Ds=1,pm=2,Fa=3,Oa=0,pi=1,ci=2,or=0,ol=1,Us=2,pd=3,fd=4,fm=5;var Ba=100,mm=101,gm=102,vm=103,_m=104,xm=200,ym=201,Mm=202,bm=203,Sm=204,Em=205,Tm=206,wm=207,Am=208,Rm=209,Cm=210,Pm=211,Im=212,Lm=213,Dm=214,md=0,gd=1,vd=2,_h=3,_d=4,xd=5,yd=6,Md=7,Um=0,Nm=1,Fm=2,Xi=0,bd=1,Sd=2,Ed=3,ll=4,Td=5,wd=6,Ad=7;var Rd=300,za=301,Ns=302,xh=303,yh=304,cl=306,Sa=1e3,Kr=1001,Tc=1002,di=1003,Om=1004;var hl=1005;var Bn=1006,Mh=1007;var Fs=1008;var Ti=1009,Cd=1010,Pd=1011,ka=1012,bh=1013,qi=1014,Fi=1015,Oi=1016,Sh=1017,Eh=1018,Ha=1020,Id=35902,Ld=35899,Bm=1021,zm=1022,Yi=1023,ls=1026,Os=1027,Th=1028,wh=1029,Ga=1030,Dd=1031;var Ud=1033,Ah=33776,Rh=33777,Ch=33778,Ph=33779,Nd=35840,Fd=35841,Od=35842,Bd=35843,zd=36196,kd=37492,Hd=37496,Gd=37488,Vd=37489,Wd=37490,jd=37491,Xd=37808,qd=37809,Yd=37810,Zd=37811,Jd=37812,Kd=37813,$d=37814,Qd=37815,ep=37816,tp=37817,np=37818,ip=37819,rp=37820,sp=37821,ap=36492,op=36494,lp=36495,cp=36283,hp=36284,up=36285,dp=36286;var Uo=2300,wc=2301,bc=2302,$u=2303,Qu=2400,ed=2401,td=2402;var km=0,Hm=1,Bs="",Mn="srgb",Es="srgb-linear",No="linear",tn="srgb";var Ss=7680;var Gm=512,Vm=513,Wm=514,Ih=515,jm=516,Xm=517,Lh=518,qm=519,nd=35044,Dh=35048;var pp="300 es",Lr=2e3,Ea=2001;function Sg(r){return ArrayBuffer.isView(r)&&!(r instanceof DataView)}function Ta(r){return document.createElementNS("http://www.w3.org/1999/xhtml",r)}function Ym(){let r=Ta("canvas");return r.style.display="block",r}var Rf={},wa=null;function fp(...r){let e="THREE."+r.shift();wa?wa("log",e,...r):console.log(e,...r)}function Zm(r){let e=r[0];if(typeof e=="string"&&e.startsWith("TSL:")){let t=r[1];t&&t.isStackTrace?r[0]+=" "+t.getLocation():r[1]='Stack trace not available. Enable "THREE.Node.captureStackTrace" to capture stack traces.'}return r}function _t(...r){let e="THREE."+(r=Zm(r)).shift();if(wa)wa("warn",e,...r);else{let t=r[0];t&&t.isStackTrace?console.warn(t.getError(e)):console.warn(e,...r)}}function bt(...r){let e="THREE."+(r=Zm(r)).shift();if(wa)wa("error",e,...r);else{let t=r[0];t&&t.isStackTrace?console.error(t.getError(e)):console.error(e,...r)}}function Fo(...r){let e=r.join(" ");e in Rf||(Rf[e]=!0,_t(...r))}function Jm(r,e,t){return new Promise(function(n,i){setTimeout(function s(){switch(r.clientWaitSync(e,r.SYNC_FLUSH_COMMANDS_BIT,0)){case r.WAIT_FAILED:i();break;case r.TIMEOUT_EXPIRED:setTimeout(s,t);break;default:n()}},t)})}var Km={[md]:1,[vd]:6,[_d]:7,[_h]:5,[gd]:0,[yd]:2,[Md]:4,[xd]:3},rr=class{addEventListener(e,t){this._listeners===void 0&&(this._listeners={});let n=this._listeners;n[e]===void 0&&(n[e]=[]),n[e].indexOf(t)===-1&&n[e].push(t)}hasEventListener(e,t){let n=this._listeners;return n!==void 0&&n[e]!==void 0&&n[e].indexOf(t)!==-1}removeEventListener(e,t){let n=this._listeners;if(n===void 0)return;let i=n[e];if(i!==void 0){let s=i.indexOf(t);s!==-1&&i.splice(s,1)}}dispatchEvent(e){let t=this._listeners;if(t===void 0)return;let n=t[e.type];if(n!==void 0){e.target=this;let i=n.slice(0);for(let s=0,a=i.length;s<a;s++)i[s].call(this,e);e.target=null}}},Jn=["00","01","02","03","04","05","06","07","08","09","0a","0b","0c","0d","0e","0f","10","11","12","13","14","15","16","17","18","19","1a","1b","1c","1d","1e","1f","20","21","22","23","24","25","26","27","28","29","2a","2b","2c","2d","2e","2f","30","31","32","33","34","35","36","37","38","39","3a","3b","3c","3d","3e","3f","40","41","42","43","44","45","46","47","48","49","4a","4b","4c","4d","4e","4f","50","51","52","53","54","55","56","57","58","59","5a","5b","5c","5d","5e","5f","60","61","62","63","64","65","66","67","68","69","6a","6b","6c","6d","6e","6f","70","71","72","73","74","75","76","77","78","79","7a","7b","7c","7d","7e","7f","80","81","82","83","84","85","86","87","88","89","8a","8b","8c","8d","8e","8f","90","91","92","93","94","95","96","97","98","99","9a","9b","9c","9d","9e","9f","a0","a1","a2","a3","a4","a5","a6","a7","a8","a9","aa","ab","ac","ad","ae","af","b0","b1","b2","b3","b4","b5","b6","b7","b8","b9","ba","bb","bc","bd","be","bf","c0","c1","c2","c3","c4","c5","c6","c7","c8","c9","ca","cb","cc","cd","ce","cf","d0","d1","d2","d3","d4","d5","d6","d7","d8","d9","da","db","dc","dd","de","df","e0","e1","e2","e3","e4","e5","e6","e7","e8","e9","ea","eb","ec","ed","ee","ef","f0","f1","f2","f3","f4","f5","f6","f7","f8","f9","fa","fb","fc","fd","fe","ff"],Cf=1234567,Ma=Math.PI/180,Aa=180/Math.PI;function zs(){let r=4294967295*Math.random()|0,e=4294967295*Math.random()|0,t=4294967295*Math.random()|0,n=4294967295*Math.random()|0;return(Jn[255&r]+Jn[r>>8&255]+Jn[r>>16&255]+Jn[r>>24&255]+"-"+Jn[255&e]+Jn[e>>8&255]+"-"+Jn[e>>16&15|64]+Jn[e>>24&255]+"-"+Jn[63&t|128]+Jn[t>>8&255]+"-"+Jn[t>>16&255]+Jn[t>>24&255]+Jn[255&n]+Jn[n>>8&255]+Jn[n>>16&255]+Jn[n>>24&255]).toLowerCase()}function Ut(r,e,t){return Math.max(e,Math.min(t,r))}function id(r,e){return(r%e+e)%e}function Io(r,e,t){return(1-t)*r+t*e}function ya(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return r/4294967295;case Uint16Array:return r/65535;case Uint8Array:return r/255;case Int32Array:return Math.max(r/2147483647,-1);case Int16Array:return Math.max(r/32767,-1);case Int8Array:return Math.max(r/127,-1);default:throw new Error("Invalid component type.")}}function ai(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return Math.round(4294967295*r);case Uint16Array:return Math.round(65535*r);case Uint8Array:return Math.round(255*r);case Int32Array:return Math.round(2147483647*r);case Int16Array:return Math.round(32767*r);case Int8Array:return Math.round(127*r);default:throw new Error("Invalid component type.")}}var lt={DEG2RAD:Ma,RAD2DEG:Aa,generateUUID:zs,clamp:Ut,euclideanModulo:id,mapLinear:function(r,e,t,n,i){return n+(r-e)*(i-n)/(t-e)},inverseLerp:function(r,e,t){return r!==e?(t-r)/(e-r):0},lerp:Io,damp:function(r,e,t,n){return Io(r,e,1-Math.exp(-t*n))},pingpong:function(r,e=1){return e-Math.abs(id(r,2*e)-e)},smoothstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*(3-2*r)},smootherstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*r*(r*(6*r-15)+10)},randInt:function(r,e){return r+Math.floor(Math.random()*(e-r+1))},randFloat:function(r,e){return r+Math.random()*(e-r)},randFloatSpread:function(r){return r*(.5-Math.random())},seededRandom:function(r){r!==void 0&&(Cf=r);let e=Cf+=1831565813;return e=Math.imul(e^e>>>15,1|e),e^=e+Math.imul(e^e>>>7,61|e),((e^e>>>14)>>>0)/4294967296},degToRad:function(r){return r*Ma},radToDeg:function(r){return r*Aa},isPowerOfTwo:function(r){return!(r&r-1)&&r!==0},ceilPowerOfTwo:function(r){return Math.pow(2,Math.ceil(Math.log(r)/Math.LN2))},floorPowerOfTwo:function(r){return Math.pow(2,Math.floor(Math.log(r)/Math.LN2))},setQuaternionFromProperEuler:function(r,e,t,n,i){let s=Math.cos,a=Math.sin,o=s(t/2),h=a(t/2),l=s((e+n)/2),d=a((e+n)/2),f=s((e-n)/2),_=a((e-n)/2),v=s((n-e)/2),M=a((n-e)/2);switch(i){case"XYX":r.set(o*d,h*f,h*_,o*l);break;case"YZY":r.set(h*_,o*d,h*f,o*l);break;case"ZXZ":r.set(h*f,h*_,o*d,o*l);break;case"XZX":r.set(o*d,h*M,h*v,o*l);break;case"YXY":r.set(h*v,o*d,h*M,o*l);break;case"ZYZ":r.set(h*M,h*v,o*d,o*l);break;default:_t("MathUtils: .setQuaternionFromProperEuler() encountered an unknown order: "+i)}},normalize:ai,denormalize:ya},Fe=class r{constructor(e=0,t=0){r.prototype.isVector2=!0,this.x=e,this.y=t}get width(){return this.x}set width(e){this.x=e}get height(){return this.y}set height(e){this.y=e}set(e,t){return this.x=e,this.y=t,this}setScalar(e){return this.x=e,this.y=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y)}copy(e){return this.x=e.x,this.y=e.y,this}add(e){return this.x+=e.x,this.y+=e.y,this}addScalar(e){return this.x+=e,this.y+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this}subScalar(e){return this.x-=e,this.y-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this}multiply(e){return this.x*=e.x,this.y*=e.y,this}multiplyScalar(e){return this.x*=e,this.y*=e,this}divide(e){return this.x/=e.x,this.y/=e.y,this}divideScalar(e){return this.multiplyScalar(1/e)}applyMatrix3(e){let t=this.x,n=this.y,i=e.elements;return this.x=i[0]*t+i[3]*n+i[6],this.y=i[1]*t+i[4]*n+i[7],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this}clamp(e,t){return this.x=Ut(this.x,e.x,t.x),this.y=Ut(this.y,e.y,t.y),this}clampScalar(e,t){return this.x=Ut(this.x,e,t),this.y=Ut(this.y,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Ut(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this}negate(){return this.x=-this.x,this.y=-this.y,this}dot(e){return this.x*e.x+this.y*e.y}cross(e){return this.x*e.y-this.y*e.x}lengthSq(){return this.x*this.x+this.y*this.y}length(){return Math.sqrt(this.x*this.x+this.y*this.y)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)}normalize(){return this.divideScalar(this.length()||1)}angle(){return Math.atan2(-this.y,-this.x)+Math.PI}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(Ut(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y;return t*t+n*n}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this}equals(e){return e.x===this.x&&e.y===this.y}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this}rotateAround(e,t){let n=Math.cos(t),i=Math.sin(t),s=this.x-e.x,a=this.y-e.y;return this.x=s*n-a*i+e.x,this.y=s*i+a*n+e.y,this}random(){return this.x=Math.random(),this.y=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y}},pn=class{constructor(e=0,t=0,n=0,i=1){this.isQuaternion=!0,this._x=e,this._y=t,this._z=n,this._w=i}static slerpFlat(e,t,n,i,s,a,o){let h=n[i+0],l=n[i+1],d=n[i+2],f=n[i+3],_=s[a+0],v=s[a+1],M=s[a+2],x=s[a+3];if(f!==x||h!==_||l!==v||d!==M){let u=h*_+l*v+d*M+f*x;u<0&&(_=-_,v=-v,M=-M,x=-x,u=-u);let m=1-o;if(u<.9995){let g=Math.acos(u),S=Math.sin(g);m=Math.sin(m*g)/S,h=h*m+_*(o=Math.sin(o*g)/S),l=l*m+v*o,d=d*m+M*o,f=f*m+x*o}else{h=h*m+_*o,l=l*m+v*o,d=d*m+M*o,f=f*m+x*o;let g=1/Math.sqrt(h*h+l*l+d*d+f*f);h*=g,l*=g,d*=g,f*=g}}e[t]=h,e[t+1]=l,e[t+2]=d,e[t+3]=f}static multiplyQuaternionsFlat(e,t,n,i,s,a){let o=n[i],h=n[i+1],l=n[i+2],d=n[i+3],f=s[a],_=s[a+1],v=s[a+2],M=s[a+3];return e[t]=o*M+d*f+h*v-l*_,e[t+1]=h*M+d*_+l*f-o*v,e[t+2]=l*M+d*v+o*_-h*f,e[t+3]=d*M-o*f-h*_-l*v,e}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get w(){return this._w}set w(e){this._w=e,this._onChangeCallback()}set(e,t,n,i){return this._x=e,this._y=t,this._z=n,this._w=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._w)}copy(e){return this._x=e.x,this._y=e.y,this._z=e.z,this._w=e.w,this._onChangeCallback(),this}setFromEuler(e,t=!0){let n=e._x,i=e._y,s=e._z,a=e._order,o=Math.cos,h=Math.sin,l=o(n/2),d=o(i/2),f=o(s/2),_=h(n/2),v=h(i/2),M=h(s/2);switch(a){case"XYZ":this._x=_*d*f+l*v*M,this._y=l*v*f-_*d*M,this._z=l*d*M+_*v*f,this._w=l*d*f-_*v*M;break;case"YXZ":this._x=_*d*f+l*v*M,this._y=l*v*f-_*d*M,this._z=l*d*M-_*v*f,this._w=l*d*f+_*v*M;break;case"ZXY":this._x=_*d*f-l*v*M,this._y=l*v*f+_*d*M,this._z=l*d*M+_*v*f,this._w=l*d*f-_*v*M;break;case"ZYX":this._x=_*d*f-l*v*M,this._y=l*v*f+_*d*M,this._z=l*d*M-_*v*f,this._w=l*d*f+_*v*M;break;case"YZX":this._x=_*d*f+l*v*M,this._y=l*v*f+_*d*M,this._z=l*d*M-_*v*f,this._w=l*d*f-_*v*M;break;case"XZY":this._x=_*d*f-l*v*M,this._y=l*v*f-_*d*M,this._z=l*d*M+_*v*f,this._w=l*d*f+_*v*M;break;default:_t("Quaternion: .setFromEuler() encountered an unknown order: "+a)}return t===!0&&this._onChangeCallback(),this}setFromAxisAngle(e,t){let n=t/2,i=Math.sin(n);return this._x=e.x*i,this._y=e.y*i,this._z=e.z*i,this._w=Math.cos(n),this._onChangeCallback(),this}setFromRotationMatrix(e){let t=e.elements,n=t[0],i=t[4],s=t[8],a=t[1],o=t[5],h=t[9],l=t[2],d=t[6],f=t[10],_=n+o+f;if(_>0){let v=.5/Math.sqrt(_+1);this._w=.25/v,this._x=(d-h)*v,this._y=(s-l)*v,this._z=(a-i)*v}else if(n>o&&n>f){let v=2*Math.sqrt(1+n-o-f);this._w=(d-h)/v,this._x=.25*v,this._y=(i+a)/v,this._z=(s+l)/v}else if(o>f){let v=2*Math.sqrt(1+o-n-f);this._w=(s-l)/v,this._x=(i+a)/v,this._y=.25*v,this._z=(h+d)/v}else{let v=2*Math.sqrt(1+f-n-o);this._w=(a-i)/v,this._x=(s+l)/v,this._y=(h+d)/v,this._z=.25*v}return this._onChangeCallback(),this}setFromUnitVectors(e,t){let n=e.dot(t)+1;return n<1e-8?(n=0,Math.abs(e.x)>Math.abs(e.z)?(this._x=-e.y,this._y=e.x,this._z=0,this._w=n):(this._x=0,this._y=-e.z,this._z=e.y,this._w=n)):(this._x=e.y*t.z-e.z*t.y,this._y=e.z*t.x-e.x*t.z,this._z=e.x*t.y-e.y*t.x,this._w=n),this.normalize()}angleTo(e){return 2*Math.acos(Math.abs(Ut(this.dot(e),-1,1)))}rotateTowards(e,t){let n=this.angleTo(e);if(n===0)return this;let i=Math.min(1,t/n);return this.slerp(e,i),this}identity(){return this.set(0,0,0,1)}invert(){return this.conjugate()}conjugate(){return this._x*=-1,this._y*=-1,this._z*=-1,this._onChangeCallback(),this}dot(e){return this._x*e._x+this._y*e._y+this._z*e._z+this._w*e._w}lengthSq(){return this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w}length(){return Math.sqrt(this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w)}normalize(){let e=this.length();return e===0?(this._x=0,this._y=0,this._z=0,this._w=1):(e=1/e,this._x=this._x*e,this._y=this._y*e,this._z=this._z*e,this._w=this._w*e),this._onChangeCallback(),this}multiply(e){return this.multiplyQuaternions(this,e)}premultiply(e){return this.multiplyQuaternions(e,this)}multiplyQuaternions(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=t._x,h=t._y,l=t._z,d=t._w;return this._x=n*d+a*o+i*l-s*h,this._y=i*d+a*h+s*o-n*l,this._z=s*d+a*l+n*h-i*o,this._w=a*d-n*o-i*h-s*l,this._onChangeCallback(),this}slerp(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=this.dot(e);o<0&&(n=-n,i=-i,s=-s,a=-a,o=-o);let h=1-t;if(o<.9995){let l=Math.acos(o),d=Math.sin(l);h=Math.sin(h*l)/d,t=Math.sin(t*l)/d,this._x=this._x*h+n*t,this._y=this._y*h+i*t,this._z=this._z*h+s*t,this._w=this._w*h+a*t,this._onChangeCallback()}else this._x=this._x*h+n*t,this._y=this._y*h+i*t,this._z=this._z*h+s*t,this._w=this._w*h+a*t,this.normalize();return this}slerpQuaternions(e,t,n){return this.copy(e).slerp(t,n)}random(){let e=2*Math.PI*Math.random(),t=2*Math.PI*Math.random(),n=Math.random(),i=Math.sqrt(1-n),s=Math.sqrt(n);return this.set(i*Math.sin(e),i*Math.cos(e),s*Math.sin(t),s*Math.cos(t))}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._w===this._w}fromArray(e,t=0){return this._x=e[t],this._y=e[t+1],this._z=e[t+2],this._w=e[t+3],this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._w,e}fromBufferAttribute(e,t){return this._x=e.getX(t),this._y=e.getY(t),this._z=e.getZ(t),this._w=e.getW(t),this._onChangeCallback(),this}toJSON(){return this.toArray()}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._w}},P=class r{constructor(e=0,t=0,n=0){r.prototype.isVector3=!0,this.x=e,this.y=t,this.z=n}set(e,t,n){return n===void 0&&(n=this.z),this.x=e,this.y=t,this.z=n,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this}multiplyVectors(e,t){return this.x=e.x*t.x,this.y=e.y*t.y,this.z=e.z*t.z,this}applyEuler(e){return this.applyQuaternion(Pf.setFromEuler(e))}applyAxisAngle(e,t){return this.applyQuaternion(Pf.setFromAxisAngle(e,t))}applyMatrix3(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[3]*n+s[6]*i,this.y=s[1]*t+s[4]*n+s[7]*i,this.z=s[2]*t+s[5]*n+s[8]*i,this}applyNormalMatrix(e){return this.applyMatrix3(e).normalize()}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=e.elements,a=1/(s[3]*t+s[7]*n+s[11]*i+s[15]);return this.x=(s[0]*t+s[4]*n+s[8]*i+s[12])*a,this.y=(s[1]*t+s[5]*n+s[9]*i+s[13])*a,this.z=(s[2]*t+s[6]*n+s[10]*i+s[14])*a,this}applyQuaternion(e){let t=this.x,n=this.y,i=this.z,s=e.x,a=e.y,o=e.z,h=e.w,l=2*(a*i-o*n),d=2*(o*t-s*i),f=2*(s*n-a*t);return this.x=t+h*l+a*f-o*d,this.y=n+h*d+o*l-s*f,this.z=i+h*f+s*d-a*l,this}project(e){return this.applyMatrix4(e.matrixWorldInverse).applyMatrix4(e.projectionMatrix)}unproject(e){return this.applyMatrix4(e.projectionMatrixInverse).applyMatrix4(e.matrixWorld)}transformDirection(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[4]*n+s[8]*i,this.y=s[1]*t+s[5]*n+s[9]*i,this.z=s[2]*t+s[6]*n+s[10]*i,this.normalize()}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this}divideScalar(e){return this.multiplyScalar(1/e)}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this}clamp(e,t){return this.x=Ut(this.x,e.x,t.x),this.y=Ut(this.y,e.y,t.y),this.z=Ut(this.z,e.z,t.z),this}clampScalar(e,t){return this.x=Ut(this.x,e,t),this.y=Ut(this.y,e,t),this.z=Ut(this.z,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Ut(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this}cross(e){return this.crossVectors(this,e)}crossVectors(e,t){let n=e.x,i=e.y,s=e.z,a=t.x,o=t.y,h=t.z;return this.x=i*h-s*o,this.y=s*a-n*h,this.z=n*o-i*a,this}projectOnVector(e){let t=e.lengthSq();if(t===0)return this.set(0,0,0);let n=e.dot(this)/t;return this.copy(e).multiplyScalar(n)}projectOnPlane(e){return Eu.copy(this).projectOnVector(e),this.sub(Eu)}reflect(e){return this.sub(Eu.copy(e).multiplyScalar(2*this.dot(e)))}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(Ut(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y,i=this.z-e.z;return t*t+n*n+i*i}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)+Math.abs(this.z-e.z)}setFromSpherical(e){return this.setFromSphericalCoords(e.radius,e.phi,e.theta)}setFromSphericalCoords(e,t,n){let i=Math.sin(t)*e;return this.x=i*Math.sin(n),this.y=Math.cos(t)*e,this.z=i*Math.cos(n),this}setFromCylindrical(e){return this.setFromCylindricalCoords(e.radius,e.theta,e.y)}setFromCylindricalCoords(e,t,n){return this.x=e*Math.sin(t),this.y=n,this.z=e*Math.cos(t),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this}setFromMatrixScale(e){let t=this.setFromMatrixColumn(e,0).length(),n=this.setFromMatrixColumn(e,1).length(),i=this.setFromMatrixColumn(e,2).length();return this.x=t,this.y=n,this.z=i,this}setFromMatrixColumn(e,t){return this.fromArray(e.elements,4*t)}setFromMatrix3Column(e,t){return this.fromArray(e.elements,3*t)}setFromEuler(e){return this.x=e._x,this.y=e._y,this.z=e._z,this}setFromColor(e){return this.x=e.r,this.y=e.g,this.z=e.b,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this}randomDirection(){let e=Math.random()*Math.PI*2,t=2*Math.random()-1,n=Math.sqrt(1-t*t);return this.x=n*Math.cos(e),this.y=t,this.z=n*Math.sin(e),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z}},Eu=new P,Pf=new pn,Dt=class r{constructor(e,t,n,i,s,a,o,h,l){r.prototype.isMatrix3=!0,this.elements=[1,0,0,0,1,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,h,l)}set(e,t,n,i,s,a,o,h,l){let d=this.elements;return d[0]=e,d[1]=i,d[2]=o,d[3]=t,d[4]=s,d[5]=h,d[6]=n,d[7]=a,d[8]=l,this}identity(){return this.set(1,0,0,0,1,0,0,0,1),this}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],this}extractBasis(e,t,n){return e.setFromMatrix3Column(this,0),t.setFromMatrix3Column(this,1),n.setFromMatrix3Column(this,2),this}setFromMatrix4(e){let t=e.elements;return this.set(t[0],t[4],t[8],t[1],t[5],t[9],t[2],t[6],t[10]),this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[3],h=n[6],l=n[1],d=n[4],f=n[7],_=n[2],v=n[5],M=n[8],x=i[0],u=i[3],m=i[6],g=i[1],S=i[4],T=i[7],A=i[2],R=i[5],O=i[8];return s[0]=a*x+o*g+h*A,s[3]=a*u+o*S+h*R,s[6]=a*m+o*T+h*O,s[1]=l*x+d*g+f*A,s[4]=l*u+d*S+f*R,s[7]=l*m+d*T+f*O,s[2]=_*x+v*g+M*A,s[5]=_*u+v*S+M*R,s[8]=_*m+v*T+M*O,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[3]*=e,t[6]*=e,t[1]*=e,t[4]*=e,t[7]*=e,t[2]*=e,t[5]*=e,t[8]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8];return t*a*d-t*o*l-n*s*d+n*o*h+i*s*l-i*a*h}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8],f=d*a-o*l,_=o*h-d*s,v=l*s-a*h,M=t*f+n*_+i*v;if(M===0)return this.set(0,0,0,0,0,0,0,0,0);let x=1/M;return e[0]=f*x,e[1]=(i*l-d*n)*x,e[2]=(o*n-i*a)*x,e[3]=_*x,e[4]=(d*t-i*h)*x,e[5]=(i*s-o*t)*x,e[6]=v*x,e[7]=(n*h-l*t)*x,e[8]=(a*t-n*s)*x,this}transpose(){let e,t=this.elements;return e=t[1],t[1]=t[3],t[3]=e,e=t[2],t[2]=t[6],t[6]=e,e=t[5],t[5]=t[7],t[7]=e,this}getNormalMatrix(e){return this.setFromMatrix4(e).invert().transpose()}transposeIntoArray(e){let t=this.elements;return e[0]=t[0],e[1]=t[3],e[2]=t[6],e[3]=t[1],e[4]=t[4],e[5]=t[7],e[6]=t[2],e[7]=t[5],e[8]=t[8],this}setUvTransform(e,t,n,i,s,a,o){let h=Math.cos(s),l=Math.sin(s);return this.set(n*h,n*l,-n*(h*a+l*o)+a+e,-i*l,i*h,-i*(-l*a+h*o)+o+t,0,0,1),this}scale(e,t){return this.premultiply(Tu.makeScale(e,t)),this}rotate(e){return this.premultiply(Tu.makeRotation(-e)),this}translate(e,t){return this.premultiply(Tu.makeTranslation(e,t)),this}makeTranslation(e,t){return e.isVector2?this.set(1,0,e.x,0,1,e.y,0,0,1):this.set(1,0,e,0,1,t,0,0,1),this}makeRotation(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,n,t,0,0,0,1),this}makeScale(e,t){return this.set(e,0,0,0,t,0,0,0,1),this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<9;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<9;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e}clone(){return new this.constructor().fromArray(this.elements)}},Tu=new Dt,If=new Dt().set(.4123908,.3575843,.1804808,.212639,.7151687,.0721923,.0193308,.1191948,.9505322),Lf=new Dt().set(3.2409699,-1.5373832,-.4986108,-.9692436,1.8759675,.0415551,.0556301,-.203977,1.0569715);function Eg(){let r={enabled:!0,workingColorSpace:Es,spaces:{},convert:function(i,s,a){return this.enabled!==!1&&s!==a&&s&&a&&(this.spaces[s].transfer===tn&&(i.r=Ir(i.r),i.g=Ir(i.g),i.b=Ir(i.b)),this.spaces[s].primaries!==this.spaces[a].primaries&&(i.applyMatrix3(this.spaces[s].toXYZ),i.applyMatrix3(this.spaces[a].fromXYZ)),this.spaces[a].transfer===tn&&(i.r=ba(i.r),i.g=ba(i.g),i.b=ba(i.b))),i},workingToColorSpace:function(i,s){return this.convert(i,this.workingColorSpace,s)},colorSpaceToWorking:function(i,s){return this.convert(i,s,this.workingColorSpace)},getPrimaries:function(i){return this.spaces[i].primaries},getTransfer:function(i){return i===""?No:this.spaces[i].transfer},getToneMappingMode:function(i){return this.spaces[i].outputColorSpaceConfig.toneMappingMode||"standard"},getLuminanceCoefficients:function(i,s=this.workingColorSpace){return i.fromArray(this.spaces[s].luminanceCoefficients)},define:function(i){Object.assign(this.spaces,i)},_getMatrix:function(i,s,a){return i.copy(this.spaces[s].toXYZ).multiply(this.spaces[a].fromXYZ)},_getDrawingBufferColorSpace:function(i){return this.spaces[i].outputColorSpaceConfig.drawingBufferColorSpace},_getUnpackColorSpace:function(i=this.workingColorSpace){return this.spaces[i].workingColorSpaceConfig.unpackColorSpace},fromWorkingColorSpace:function(i,s){return Fo("ColorManagement: .fromWorkingColorSpace() has been renamed to .workingToColorSpace()."),r.workingToColorSpace(i,s)},toWorkingColorSpace:function(i,s){return Fo("ColorManagement: .toWorkingColorSpace() has been renamed to .colorSpaceToWorking()."),r.colorSpaceToWorking(i,s)}},e=[.64,.33,.3,.6,.15,.06],t=[.2126,.7152,.0722],n=[.3127,.329];return r.define({[Es]:{primaries:e,whitePoint:n,transfer:No,toXYZ:If,fromXYZ:Lf,luminanceCoefficients:t,workingColorSpaceConfig:{unpackColorSpace:Mn},outputColorSpaceConfig:{drawingBufferColorSpace:Mn}},[Mn]:{primaries:e,whitePoint:n,transfer:tn,toXYZ:If,fromXYZ:Lf,luminanceCoefficients:t,outputColorSpaceConfig:{drawingBufferColorSpace:Mn}}}),r}var Xt=Eg();function Ir(r){return r<.04045?.0773993808*r:Math.pow(.9478672986*r+.0521327014,2.4)}function ba(r){return r<.0031308?12.92*r:1.055*Math.pow(r,.41666)-.055}var oa,Ac=class{static getDataURL(e,t="image/png"){if(/^data:/i.test(e.src)||typeof HTMLCanvasElement>"u")return e.src;let n;if(e instanceof HTMLCanvasElement)n=e;else{oa===void 0&&(oa=Ta("canvas")),oa.width=e.width,oa.height=e.height;let i=oa.getContext("2d");e instanceof ImageData?i.putImageData(e,0,0):i.drawImage(e,0,0,e.width,e.height),n=oa}return n.toDataURL(t)}static sRGBToLinear(e){if(typeof HTMLImageElement<"u"&&e instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&e instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&e instanceof ImageBitmap){let t=Ta("canvas");t.width=e.width,t.height=e.height;let n=t.getContext("2d");n.drawImage(e,0,0,e.width,e.height);let i=n.getImageData(0,0,e.width,e.height),s=i.data;for(let a=0;a<s.length;a++)s[a]=255*Ir(s[a]/255);return n.putImageData(i,0,0),t}if(e.data){let t=e.data.slice(0);for(let n=0;n<t.length;n++)t instanceof Uint8Array||t instanceof Uint8ClampedArray?t[n]=Math.floor(255*Ir(t[n]/255)):t[n]=Ir(t[n]);return{data:t,width:e.width,height:e.height}}return _t("ImageUtils.sRGBToLinear(): Unsupported image type. No color space conversion applied."),e}},Tg=0,Ra=class{constructor(e=null){this.isSource=!0,Object.defineProperty(this,"id",{value:Tg++}),this.uuid=zs(),this.data=e,this.dataReady=!0,this.version=0}getSize(e){let t=this.data;return typeof HTMLVideoElement<"u"&&t instanceof HTMLVideoElement?e.set(t.videoWidth,t.videoHeight,0):typeof VideoFrame<"u"&&t instanceof VideoFrame?e.set(t.displayHeight,t.displayWidth,0):t!==null?e.set(t.width,t.height,t.depth||0):e.set(0,0,0),e}set needsUpdate(e){e===!0&&this.version++}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.images[this.uuid]!==void 0)return e.images[this.uuid];let n={uuid:this.uuid,url:""},i=this.data;if(i!==null){let s;if(Array.isArray(i)){s=[];for(let a=0,o=i.length;a<o;a++)i[a].isDataTexture?s.push(wu(i[a].image)):s.push(wu(i[a]))}else s=wu(i);n.url=s}return t||(e.images[this.uuid]=n),n}};function wu(r){return typeof HTMLImageElement<"u"&&r instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&r instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&r instanceof ImageBitmap?Ac.getDataURL(r):r.data?{data:Array.from(r.data),width:r.width,height:r.height,type:r.data.constructor.name}:(_t("Texture: Unable to serialize Texture."),{})}var wg=0,Au=new P,$n=class r extends rr{constructor(e=r.DEFAULT_IMAGE,t=r.DEFAULT_MAPPING,n=1001,i=1001,s=1006,a=1008,o=1023,h=1009,l=r.DEFAULT_ANISOTROPY,d=""){super(),this.isTexture=!0,Object.defineProperty(this,"id",{value:wg++}),this.uuid=zs(),this.name="",this.source=new Ra(e),this.mipmaps=[],this.mapping=t,this.channel=0,this.wrapS=n,this.wrapT=i,this.magFilter=s,this.minFilter=a,this.anisotropy=l,this.format=o,this.internalFormat=null,this.type=h,this.offset=new Fe(0,0),this.repeat=new Fe(1,1),this.center=new Fe(0,0),this.rotation=0,this.matrixAutoUpdate=!0,this.matrix=new Dt,this.generateMipmaps=!0,this.premultiplyAlpha=!1,this.flipY=!0,this.unpackAlignment=4,this.colorSpace=d,this.userData={},this.updateRanges=[],this.version=0,this.onUpdate=null,this.renderTarget=null,this.isRenderTargetTexture=!1,this.isArrayTexture=!!(e&&e.depth&&e.depth>1),this.pmremVersion=0}get width(){return this.source.getSize(Au).x}get height(){return this.source.getSize(Au).y}get depth(){return this.source.getSize(Au).z}get image(){return this.source.data}set image(e=null){this.source.data=e}updateMatrix(){this.matrix.setUvTransform(this.offset.x,this.offset.y,this.repeat.x,this.repeat.y,this.rotation,this.center.x,this.center.y)}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}clone(){return new this.constructor().copy(this)}copy(e){return this.name=e.name,this.source=e.source,this.mipmaps=e.mipmaps.slice(0),this.mapping=e.mapping,this.channel=e.channel,this.wrapS=e.wrapS,this.wrapT=e.wrapT,this.magFilter=e.magFilter,this.minFilter=e.minFilter,this.anisotropy=e.anisotropy,this.format=e.format,this.internalFormat=e.internalFormat,this.type=e.type,this.offset.copy(e.offset),this.repeat.copy(e.repeat),this.center.copy(e.center),this.rotation=e.rotation,this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrix.copy(e.matrix),this.generateMipmaps=e.generateMipmaps,this.premultiplyAlpha=e.premultiplyAlpha,this.flipY=e.flipY,this.unpackAlignment=e.unpackAlignment,this.colorSpace=e.colorSpace,this.renderTarget=e.renderTarget,this.isRenderTargetTexture=e.isRenderTargetTexture,this.isArrayTexture=e.isArrayTexture,this.userData=JSON.parse(JSON.stringify(e.userData)),this.needsUpdate=!0,this}setValues(e){for(let t in e){let n=e[t];if(n===void 0){_t(`Texture.setValues(): parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&n&&i.isVector2&&n.isVector2||i&&n&&i.isVector3&&n.isVector3||i&&n&&i.isMatrix3&&n.isMatrix3?i.copy(n):this[t]=n:_t(`Texture.setValues(): property '${t}' does not exist.`)}}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.textures[this.uuid]!==void 0)return e.textures[this.uuid];let n={metadata:{version:4.7,type:"Texture",generator:"Texture.toJSON"},uuid:this.uuid,name:this.name,image:this.source.toJSON(e).uuid,mapping:this.mapping,channel:this.channel,repeat:[this.repeat.x,this.repeat.y],offset:[this.offset.x,this.offset.y],center:[this.center.x,this.center.y],rotation:this.rotation,wrap:[this.wrapS,this.wrapT],format:this.format,internalFormat:this.internalFormat,type:this.type,colorSpace:this.colorSpace,minFilter:this.minFilter,magFilter:this.magFilter,anisotropy:this.anisotropy,flipY:this.flipY,generateMipmaps:this.generateMipmaps,premultiplyAlpha:this.premultiplyAlpha,unpackAlignment:this.unpackAlignment};return Object.keys(this.userData).length>0&&(n.userData=this.userData),t||(e.textures[this.uuid]=n),n}dispose(){this.dispatchEvent({type:"dispose"})}transformUv(e){if(this.mapping!==Rd)return e;if(e.applyMatrix3(this.matrix),e.x<0||e.x>1)switch(this.wrapS){case Sa:e.x=e.x-Math.floor(e.x);break;case Kr:e.x=e.x<0?0:1;break;case Tc:Math.abs(Math.floor(e.x)%2)===1?e.x=Math.ceil(e.x)-e.x:e.x=e.x-Math.floor(e.x)}if(e.y<0||e.y>1)switch(this.wrapT){case Sa:e.y=e.y-Math.floor(e.y);break;case Kr:e.y=e.y<0?0:1;break;case Tc:Math.abs(Math.floor(e.y)%2)===1?e.y=Math.ceil(e.y)-e.y:e.y=e.y-Math.floor(e.y)}return this.flipY&&(e.y=1-e.y),e}set needsUpdate(e){e===!0&&(this.version++,this.source.needsUpdate=!0)}set needsPMREMUpdate(e){e===!0&&this.pmremVersion++}};$n.DEFAULT_IMAGE=null,$n.DEFAULT_MAPPING=Rd,$n.DEFAULT_ANISOTROPY=1;var an=class r{constructor(e=0,t=0,n=0,i=1){r.prototype.isVector4=!0,this.x=e,this.y=t,this.z=n,this.w=i}get width(){return this.z}set width(e){this.z=e}get height(){return this.w}set height(e){this.w=e}set(e,t,n,i){return this.x=e,this.y=t,this.z=n,this.w=i,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this.w=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setW(e){return this.w=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;case 3:this.w=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;case 3:return this.w;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z,this.w)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this.w=e.w!==void 0?e.w:1,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this.w+=e.w,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this.w+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this.w=e.w+t.w,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this.w+=e.w*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this.w-=e.w,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this.w-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this.w=e.w-t.w,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this.w*=e.w,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this.w*=e,this}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=this.w,a=e.elements;return this.x=a[0]*t+a[4]*n+a[8]*i+a[12]*s,this.y=a[1]*t+a[5]*n+a[9]*i+a[13]*s,this.z=a[2]*t+a[6]*n+a[10]*i+a[14]*s,this.w=a[3]*t+a[7]*n+a[11]*i+a[15]*s,this}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this.w/=e.w,this}divideScalar(e){return this.multiplyScalar(1/e)}setAxisAngleFromQuaternion(e){this.w=2*Math.acos(e.w);let t=Math.sqrt(1-e.w*e.w);return t<1e-4?(this.x=1,this.y=0,this.z=0):(this.x=e.x/t,this.y=e.y/t,this.z=e.z/t),this}setAxisAngleFromRotationMatrix(e){let t,n,i,s,h=e.elements,l=h[0],d=h[4],f=h[8],_=h[1],v=h[5],M=h[9],x=h[2],u=h[6],m=h[10];if(Math.abs(d-_)<.01&&Math.abs(f-x)<.01&&Math.abs(M-u)<.01){if(Math.abs(d+_)<.1&&Math.abs(f+x)<.1&&Math.abs(M+u)<.1&&Math.abs(l+v+m-3)<.1)return this.set(1,0,0,0),this;t=Math.PI;let S=(l+1)/2,T=(v+1)/2,A=(m+1)/2,R=(d+_)/4,O=(f+x)/4,H=(M+u)/4;return S>T&&S>A?S<.01?(n=0,i=.707106781,s=.707106781):(n=Math.sqrt(S),i=R/n,s=O/n):T>A?T<.01?(n=.707106781,i=0,s=.707106781):(i=Math.sqrt(T),n=R/i,s=H/i):A<.01?(n=.707106781,i=.707106781,s=0):(s=Math.sqrt(A),n=O/s,i=H/s),this.set(n,i,s,t),this}let g=Math.sqrt((u-M)*(u-M)+(f-x)*(f-x)+(_-d)*(_-d));return Math.abs(g)<.001&&(g=1),this.x=(u-M)/g,this.y=(f-x)/g,this.z=(_-d)/g,this.w=Math.acos((l+v+m-1)/2),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this.w=t[15],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this.w=Math.min(this.w,e.w),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this.w=Math.max(this.w,e.w),this}clamp(e,t){return this.x=Ut(this.x,e.x,t.x),this.y=Ut(this.y,e.y,t.y),this.z=Ut(this.z,e.z,t.z),this.w=Ut(this.w,e.w,t.w),this}clampScalar(e,t){return this.x=Ut(this.x,e,t),this.y=Ut(this.y,e,t),this.z=Ut(this.z,e,t),this.w=Ut(this.w,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Ut(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this.w=Math.floor(this.w),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this.w=Math.ceil(this.w),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this.w=Math.round(this.w),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this.w=Math.trunc(this.w),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this.w=-this.w,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z+this.w*e.w}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)+Math.abs(this.w)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this.w+=(e.w-this.w)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this.w=e.w+(t.w-e.w)*n,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z&&e.w===this.w}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this.w=e[t+3],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e[t+3]=this.w,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this.w=e.getW(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this.w=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z,yield this.w}},Rc=class extends rr{constructor(e=1,t=1,n={}){super(),n=Object.assign({generateMipmaps:!1,internalFormat:null,minFilter:Bn,depthBuffer:!0,stencilBuffer:!1,resolveDepthBuffer:!0,resolveStencilBuffer:!0,depthTexture:null,samples:0,count:1,depth:1,multiview:!1},n),this.isRenderTarget=!0,this.width=e,this.height=t,this.depth=n.depth,this.scissor=new an(0,0,e,t),this.scissorTest=!1,this.viewport=new an(0,0,e,t),this.textures=[];let i={width:e,height:t,depth:n.depth},s=new $n(i),a=n.count;for(let o=0;o<a;o++)this.textures[o]=s.clone(),this.textures[o].isRenderTargetTexture=!0,this.textures[o].renderTarget=this;this._setTextureOptions(n),this.depthBuffer=n.depthBuffer,this.stencilBuffer=n.stencilBuffer,this.resolveDepthBuffer=n.resolveDepthBuffer,this.resolveStencilBuffer=n.resolveStencilBuffer,this._depthTexture=null,this.depthTexture=n.depthTexture,this.samples=n.samples,this.multiview=n.multiview}_setTextureOptions(e={}){let t={minFilter:Bn,generateMipmaps:!1,flipY:!1,internalFormat:null};e.mapping!==void 0&&(t.mapping=e.mapping),e.wrapS!==void 0&&(t.wrapS=e.wrapS),e.wrapT!==void 0&&(t.wrapT=e.wrapT),e.wrapR!==void 0&&(t.wrapR=e.wrapR),e.magFilter!==void 0&&(t.magFilter=e.magFilter),e.minFilter!==void 0&&(t.minFilter=e.minFilter),e.format!==void 0&&(t.format=e.format),e.type!==void 0&&(t.type=e.type),e.anisotropy!==void 0&&(t.anisotropy=e.anisotropy),e.colorSpace!==void 0&&(t.colorSpace=e.colorSpace),e.flipY!==void 0&&(t.flipY=e.flipY),e.generateMipmaps!==void 0&&(t.generateMipmaps=e.generateMipmaps),e.internalFormat!==void 0&&(t.internalFormat=e.internalFormat);for(let n=0;n<this.textures.length;n++)this.textures[n].setValues(t)}get texture(){return this.textures[0]}set texture(e){this.textures[0]=e}set depthTexture(e){this._depthTexture!==null&&(this._depthTexture.renderTarget=null),e!==null&&(e.renderTarget=this),this._depthTexture=e}get depthTexture(){return this._depthTexture}setSize(e,t,n=1){if(this.width!==e||this.height!==t||this.depth!==n){this.width=e,this.height=t,this.depth=n;for(let i=0,s=this.textures.length;i<s;i++)this.textures[i].image.width=e,this.textures[i].image.height=t,this.textures[i].image.depth=n,this.textures[i].isData3DTexture!==!0&&(this.textures[i].isArrayTexture=this.textures[i].image.depth>1);this.dispose()}this.viewport.set(0,0,e,t),this.scissor.set(0,0,e,t)}clone(){return new this.constructor().copy(this)}copy(e){this.width=e.width,this.height=e.height,this.depth=e.depth,this.scissor.copy(e.scissor),this.scissorTest=e.scissorTest,this.viewport.copy(e.viewport),this.textures.length=0;for(let t=0,n=e.textures.length;t<n;t++){this.textures[t]=e.textures[t].clone(),this.textures[t].isRenderTargetTexture=!0,this.textures[t].renderTarget=this;let i=Object.assign({},e.textures[t].image);this.textures[t].source=new Ra(i)}return this.depthBuffer=e.depthBuffer,this.stencilBuffer=e.stencilBuffer,this.resolveDepthBuffer=e.resolveDepthBuffer,this.resolveStencilBuffer=e.resolveStencilBuffer,e.depthTexture!==null&&(this.depthTexture=e.depthTexture.clone()),this.samples=e.samples,this}dispose(){this.dispatchEvent({type:"dispose"})}},Vn=class extends Rc{constructor(e=1,t=1,n={}){super(e,t,n),this.isWebGLRenderTarget=!0}},Oo=class extends $n{constructor(e=null,t=1,n=1,i=1){super(null),this.isDataArrayTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=di,this.minFilter=di,this.wrapR=Kr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1,this.layerUpdates=new Set}addLayerUpdate(e){this.layerUpdates.add(e)}clearLayerUpdates(){this.layerUpdates.clear()}};var Cc=class extends $n{constructor(e=null,t=1,n=1,i=1){super(null),this.isData3DTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=di,this.minFilter=di,this.wrapR=Kr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}};var ct=class r{constructor(e,t,n,i,s,a,o,h,l,d,f,_,v,M,x,u){r.prototype.isMatrix4=!0,this.elements=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,h,l,d,f,_,v,M,x,u)}set(e,t,n,i,s,a,o,h,l,d,f,_,v,M,x,u){let m=this.elements;return m[0]=e,m[4]=t,m[8]=n,m[12]=i,m[1]=s,m[5]=a,m[9]=o,m[13]=h,m[2]=l,m[6]=d,m[10]=f,m[14]=_,m[3]=v,m[7]=M,m[11]=x,m[15]=u,this}identity(){return this.set(1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1),this}clone(){return new r().fromArray(this.elements)}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],t[9]=n[9],t[10]=n[10],t[11]=n[11],t[12]=n[12],t[13]=n[13],t[14]=n[14],t[15]=n[15],this}copyPosition(e){let t=this.elements,n=e.elements;return t[12]=n[12],t[13]=n[13],t[14]=n[14],this}setFromMatrix3(e){let t=e.elements;return this.set(t[0],t[3],t[6],0,t[1],t[4],t[7],0,t[2],t[5],t[8],0,0,0,0,1),this}extractBasis(e,t,n){return this.determinant()===0?(e.set(1,0,0),t.set(0,1,0),n.set(0,0,1),this):(e.setFromMatrixColumn(this,0),t.setFromMatrixColumn(this,1),n.setFromMatrixColumn(this,2),this)}makeBasis(e,t,n){return this.set(e.x,t.x,n.x,0,e.y,t.y,n.y,0,e.z,t.z,n.z,0,0,0,0,1),this}extractRotation(e){if(e.determinant()===0)return this.identity();let t=this.elements,n=e.elements,i=1/la.setFromMatrixColumn(e,0).length(),s=1/la.setFromMatrixColumn(e,1).length(),a=1/la.setFromMatrixColumn(e,2).length();return t[0]=n[0]*i,t[1]=n[1]*i,t[2]=n[2]*i,t[3]=0,t[4]=n[4]*s,t[5]=n[5]*s,t[6]=n[6]*s,t[7]=0,t[8]=n[8]*a,t[9]=n[9]*a,t[10]=n[10]*a,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromEuler(e){let t=this.elements,n=e.x,i=e.y,s=e.z,a=Math.cos(n),o=Math.sin(n),h=Math.cos(i),l=Math.sin(i),d=Math.cos(s),f=Math.sin(s);if(e.order==="XYZ"){let _=a*d,v=a*f,M=o*d,x=o*f;t[0]=h*d,t[4]=-h*f,t[8]=l,t[1]=v+M*l,t[5]=_-x*l,t[9]=-o*h,t[2]=x-_*l,t[6]=M+v*l,t[10]=a*h}else if(e.order==="YXZ"){let _=h*d,v=h*f,M=l*d,x=l*f;t[0]=_+x*o,t[4]=M*o-v,t[8]=a*l,t[1]=a*f,t[5]=a*d,t[9]=-o,t[2]=v*o-M,t[6]=x+_*o,t[10]=a*h}else if(e.order==="ZXY"){let _=h*d,v=h*f,M=l*d,x=l*f;t[0]=_-x*o,t[4]=-a*f,t[8]=M+v*o,t[1]=v+M*o,t[5]=a*d,t[9]=x-_*o,t[2]=-a*l,t[6]=o,t[10]=a*h}else if(e.order==="ZYX"){let _=a*d,v=a*f,M=o*d,x=o*f;t[0]=h*d,t[4]=M*l-v,t[8]=_*l+x,t[1]=h*f,t[5]=x*l+_,t[9]=v*l-M,t[2]=-l,t[6]=o*h,t[10]=a*h}else if(e.order==="YZX"){let _=a*h,v=a*l,M=o*h,x=o*l;t[0]=h*d,t[4]=x-_*f,t[8]=M*f+v,t[1]=f,t[5]=a*d,t[9]=-o*d,t[2]=-l*d,t[6]=v*f+M,t[10]=_-x*f}else if(e.order==="XZY"){let _=a*h,v=a*l,M=o*h,x=o*l;t[0]=h*d,t[4]=-f,t[8]=l*d,t[1]=_*f+x,t[5]=a*d,t[9]=v*f-M,t[2]=M*f-v,t[6]=o*d,t[10]=x*f+_}return t[3]=0,t[7]=0,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromQuaternion(e){return this.compose(Ag,e,Rg)}lookAt(e,t,n){let i=this.elements;return yi.subVectors(e,t),yi.lengthSq()===0&&(yi.z=1),yi.normalize(),Vr.crossVectors(n,yi),Vr.lengthSq()===0&&(Math.abs(n.z)===1?yi.x+=1e-4:yi.z+=1e-4,yi.normalize(),Vr.crossVectors(n,yi)),Vr.normalize(),jl.crossVectors(yi,Vr),i[0]=Vr.x,i[4]=jl.x,i[8]=yi.x,i[1]=Vr.y,i[5]=jl.y,i[9]=yi.y,i[2]=Vr.z,i[6]=jl.z,i[10]=yi.z,this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[4],h=n[8],l=n[12],d=n[1],f=n[5],_=n[9],v=n[13],M=n[2],x=n[6],u=n[10],m=n[14],g=n[3],S=n[7],T=n[11],A=n[15],R=i[0],O=i[4],H=i[8],U=i[12],q=i[1],se=i[5],te=i[9],Q=i[13],ne=i[2],oe=i[6],he=i[10],K=i[14],fe=i[3],me=i[7],ze=i[11],Oe=i[15];return s[0]=a*R+o*q+h*ne+l*fe,s[4]=a*O+o*se+h*oe+l*me,s[8]=a*H+o*te+h*he+l*ze,s[12]=a*U+o*Q+h*K+l*Oe,s[1]=d*R+f*q+_*ne+v*fe,s[5]=d*O+f*se+_*oe+v*me,s[9]=d*H+f*te+_*he+v*ze,s[13]=d*U+f*Q+_*K+v*Oe,s[2]=M*R+x*q+u*ne+m*fe,s[6]=M*O+x*se+u*oe+m*me,s[10]=M*H+x*te+u*he+m*ze,s[14]=M*U+x*Q+u*K+m*Oe,s[3]=g*R+S*q+T*ne+A*fe,s[7]=g*O+S*se+T*oe+A*me,s[11]=g*H+S*te+T*he+A*ze,s[15]=g*U+S*Q+T*K+A*Oe,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[4]*=e,t[8]*=e,t[12]*=e,t[1]*=e,t[5]*=e,t[9]*=e,t[13]*=e,t[2]*=e,t[6]*=e,t[10]*=e,t[14]*=e,t[3]*=e,t[7]*=e,t[11]*=e,t[15]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[4],i=e[8],s=e[12],a=e[1],o=e[5],h=e[9],l=e[13],d=e[2],f=e[6],_=e[10],v=e[14],M=e[3],x=e[7],u=e[11],m=e[15],g=h*v-l*_,S=o*v-l*f,T=o*_-h*f,A=a*v-l*d,R=a*_-h*d,O=a*f-o*d;return t*(x*g-u*S+m*T)-n*(M*g-u*A+m*R)+i*(M*S-x*A+m*O)-s*(M*T-x*R+u*O)}transpose(){let e=this.elements,t;return t=e[1],e[1]=e[4],e[4]=t,t=e[2],e[2]=e[8],e[8]=t,t=e[6],e[6]=e[9],e[9]=t,t=e[3],e[3]=e[12],e[12]=t,t=e[7],e[7]=e[13],e[13]=t,t=e[11],e[11]=e[14],e[14]=t,this}setPosition(e,t,n){let i=this.elements;return e.isVector3?(i[12]=e.x,i[13]=e.y,i[14]=e.z):(i[12]=e,i[13]=t,i[14]=n),this}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],h=e[6],l=e[7],d=e[8],f=e[9],_=e[10],v=e[11],M=e[12],x=e[13],u=e[14],m=e[15],g=t*o-n*a,S=t*h-i*a,T=t*l-s*a,A=n*h-i*o,R=n*l-s*o,O=i*l-s*h,H=d*x-f*M,U=d*u-_*M,q=d*m-v*M,se=f*u-_*x,te=f*m-v*x,Q=_*m-v*u,ne=g*Q-S*te+T*se+A*q-R*U+O*H;if(ne===0)return this.set(0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0);let oe=1/ne;return e[0]=(o*Q-h*te+l*se)*oe,e[1]=(i*te-n*Q-s*se)*oe,e[2]=(x*O-u*R+m*A)*oe,e[3]=(_*R-f*O-v*A)*oe,e[4]=(h*q-a*Q-l*U)*oe,e[5]=(t*Q-i*q+s*U)*oe,e[6]=(u*T-M*O-m*S)*oe,e[7]=(d*O-_*T+v*S)*oe,e[8]=(a*te-o*q+l*H)*oe,e[9]=(n*q-t*te-s*H)*oe,e[10]=(M*R-x*T+m*g)*oe,e[11]=(f*T-d*R-v*g)*oe,e[12]=(o*U-a*se-h*H)*oe,e[13]=(t*se-n*U+i*H)*oe,e[14]=(x*S-M*A-u*g)*oe,e[15]=(d*A-f*S+_*g)*oe,this}scale(e){let t=this.elements,n=e.x,i=e.y,s=e.z;return t[0]*=n,t[4]*=i,t[8]*=s,t[1]*=n,t[5]*=i,t[9]*=s,t[2]*=n,t[6]*=i,t[10]*=s,t[3]*=n,t[7]*=i,t[11]*=s,this}getMaxScaleOnAxis(){let e=this.elements,t=e[0]*e[0]+e[1]*e[1]+e[2]*e[2],n=e[4]*e[4]+e[5]*e[5]+e[6]*e[6],i=e[8]*e[8]+e[9]*e[9]+e[10]*e[10];return Math.sqrt(Math.max(t,n,i))}makeTranslation(e,t,n){return e.isVector3?this.set(1,0,0,e.x,0,1,0,e.y,0,0,1,e.z,0,0,0,1):this.set(1,0,0,e,0,1,0,t,0,0,1,n,0,0,0,1),this}makeRotationX(e){let t=Math.cos(e),n=Math.sin(e);return this.set(1,0,0,0,0,t,-n,0,0,n,t,0,0,0,0,1),this}makeRotationY(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,0,n,0,0,1,0,0,-n,0,t,0,0,0,0,1),this}makeRotationZ(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,0,n,t,0,0,0,0,1,0,0,0,0,1),this}makeRotationAxis(e,t){let n=Math.cos(t),i=Math.sin(t),s=1-n,a=e.x,o=e.y,h=e.z,l=s*a,d=s*o;return this.set(l*a+n,l*o-i*h,l*h+i*o,0,l*o+i*h,d*o+n,d*h-i*a,0,l*h-i*o,d*h+i*a,s*h*h+n,0,0,0,0,1),this}makeScale(e,t,n){return this.set(e,0,0,0,0,t,0,0,0,0,n,0,0,0,0,1),this}makeShear(e,t,n,i,s,a){return this.set(1,n,s,0,e,1,a,0,t,i,1,0,0,0,0,1),this}compose(e,t,n){let i=this.elements,s=t._x,a=t._y,o=t._z,h=t._w,l=s+s,d=a+a,f=o+o,_=s*l,v=s*d,M=s*f,x=a*d,u=a*f,m=o*f,g=h*l,S=h*d,T=h*f,A=n.x,R=n.y,O=n.z;return i[0]=(1-(x+m))*A,i[1]=(v+T)*A,i[2]=(M-S)*A,i[3]=0,i[4]=(v-T)*R,i[5]=(1-(_+m))*R,i[6]=(u+g)*R,i[7]=0,i[8]=(M+S)*O,i[9]=(u-g)*O,i[10]=(1-(_+x))*O,i[11]=0,i[12]=e.x,i[13]=e.y,i[14]=e.z,i[15]=1,this}decompose(e,t,n){let i=this.elements;e.x=i[12],e.y=i[13],e.z=i[14];let s=this.determinant();if(s===0)return n.set(1,1,1),t.identity(),this;let a=la.set(i[0],i[1],i[2]).length(),o=la.set(i[4],i[5],i[6]).length(),h=la.set(i[8],i[9],i[10]).length();s<0&&(a=-a),Hi.copy(this);let l=1/a,d=1/o,f=1/h;return Hi.elements[0]*=l,Hi.elements[1]*=l,Hi.elements[2]*=l,Hi.elements[4]*=d,Hi.elements[5]*=d,Hi.elements[6]*=d,Hi.elements[8]*=f,Hi.elements[9]*=f,Hi.elements[10]*=f,t.setFromRotationMatrix(Hi),n.x=a,n.y=o,n.z=h,this}makePerspective(e,t,n,i,s,a,o=2e3,h=!1){let l=this.elements,d=2*s/(t-e),f=2*s/(n-i),_=(t+e)/(t-e),v=(n+i)/(n-i),M,x;if(h)M=s/(a-s),x=a*s/(a-s);else if(o===Lr)M=-(a+s)/(a-s),x=-2*a*s/(a-s);else{if(o!==Ea)throw new Error("THREE.Matrix4.makePerspective(): Invalid coordinate system: "+o);M=-a/(a-s),x=-a*s/(a-s)}return l[0]=d,l[4]=0,l[8]=_,l[12]=0,l[1]=0,l[5]=f,l[9]=v,l[13]=0,l[2]=0,l[6]=0,l[10]=M,l[14]=x,l[3]=0,l[7]=0,l[11]=-1,l[15]=0,this}makeOrthographic(e,t,n,i,s,a,o=2e3,h=!1){let l=this.elements,d=2/(t-e),f=2/(n-i),_=-(t+e)/(t-e),v=-(n+i)/(n-i),M,x;if(h)M=1/(a-s),x=a/(a-s);else if(o===Lr)M=-2/(a-s),x=-(a+s)/(a-s);else{if(o!==Ea)throw new Error("THREE.Matrix4.makeOrthographic(): Invalid coordinate system: "+o);M=-1/(a-s),x=-s/(a-s)}return l[0]=d,l[4]=0,l[8]=0,l[12]=_,l[1]=0,l[5]=f,l[9]=0,l[13]=v,l[2]=0,l[6]=0,l[10]=M,l[14]=x,l[3]=0,l[7]=0,l[11]=0,l[15]=1,this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<16;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<16;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e[t+9]=n[9],e[t+10]=n[10],e[t+11]=n[11],e[t+12]=n[12],e[t+13]=n[13],e[t+14]=n[14],e[t+15]=n[15],e}},la=new P,Hi=new ct,Ag=new P(0,0,0),Rg=new P(1,1,1),Vr=new P,jl=new P,yi=new P,Df=new ct,Uf=new pn,zn=class r{constructor(e=0,t=0,n=0,i=r.DEFAULT_ORDER){this.isEuler=!0,this._x=e,this._y=t,this._z=n,this._order=i}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get order(){return this._order}set order(e){this._order=e,this._onChangeCallback()}set(e,t,n,i=this._order){return this._x=e,this._y=t,this._z=n,this._order=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._order)}copy(e){return this._x=e._x,this._y=e._y,this._z=e._z,this._order=e._order,this._onChangeCallback(),this}setFromRotationMatrix(e,t=this._order,n=!0){let i=e.elements,s=i[0],a=i[4],o=i[8],h=i[1],l=i[5],d=i[9],f=i[2],_=i[6],v=i[10];switch(t){case"XYZ":this._y=Math.asin(Ut(o,-1,1)),Math.abs(o)<.9999999?(this._x=Math.atan2(-d,v),this._z=Math.atan2(-a,s)):(this._x=Math.atan2(_,l),this._z=0);break;case"YXZ":this._x=Math.asin(-Ut(d,-1,1)),Math.abs(d)<.9999999?(this._y=Math.atan2(o,v),this._z=Math.atan2(h,l)):(this._y=Math.atan2(-f,s),this._z=0);break;case"ZXY":this._x=Math.asin(Ut(_,-1,1)),Math.abs(_)<.9999999?(this._y=Math.atan2(-f,v),this._z=Math.atan2(-a,l)):(this._y=0,this._z=Math.atan2(h,s));break;case"ZYX":this._y=Math.asin(-Ut(f,-1,1)),Math.abs(f)<.9999999?(this._x=Math.atan2(_,v),this._z=Math.atan2(h,s)):(this._x=0,this._z=Math.atan2(-a,l));break;case"YZX":this._z=Math.asin(Ut(h,-1,1)),Math.abs(h)<.9999999?(this._x=Math.atan2(-d,l),this._y=Math.atan2(-f,s)):(this._x=0,this._y=Math.atan2(o,v));break;case"XZY":this._z=Math.asin(-Ut(a,-1,1)),Math.abs(a)<.9999999?(this._x=Math.atan2(_,l),this._y=Math.atan2(o,s)):(this._x=Math.atan2(-d,v),this._y=0);break;default:_t("Euler: .setFromRotationMatrix() encountered an unknown order: "+t)}return this._order=t,n===!0&&this._onChangeCallback(),this}setFromQuaternion(e,t,n){return Df.makeRotationFromQuaternion(e),this.setFromRotationMatrix(Df,t,n)}setFromVector3(e,t=this._order){return this.set(e.x,e.y,e.z,t)}reorder(e){return Uf.setFromEuler(this),this.setFromQuaternion(Uf,e)}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._order===this._order}fromArray(e){return this._x=e[0],this._y=e[1],this._z=e[2],e[3]!==void 0&&(this._order=e[3]),this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._order,e}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._order}};zn.DEFAULT_ORDER="XYZ";var Ca=class{constructor(){this.mask=1}set(e){this.mask=1<<e>>>0}enable(e){this.mask|=1<<e}enableAll(){this.mask=-1}toggle(e){this.mask^=1<<e}disable(e){this.mask&=~(1<<e)}disableAll(){this.mask=0}test(e){return(this.mask&e.mask)!==0}isEnabled(e){return!!(this.mask&1<<e)}},Cg=0,Nf=new P,ca=new pn,Tr=new ct,Xl=new P,So=new P,Pg=new P,Ig=new pn,Ff=new P(1,0,0),Of=new P(0,1,0),Bf=new P(0,0,1),zf={type:"added"},Lg={type:"removed"},ha={type:"childadded",child:null},Ru={type:"childremoved",child:null},Tn=class r extends rr{constructor(){super(),this.isObject3D=!0,Object.defineProperty(this,"id",{value:Cg++}),this.uuid=zs(),this.name="",this.type="Object3D",this.parent=null,this.children=[],this.up=r.DEFAULT_UP.clone();let e=new P,t=new zn,n=new pn,i=new P(1,1,1);t._onChange(function(){n.setFromEuler(t,!1)}),n._onChange(function(){t.setFromQuaternion(n,void 0,!1)}),Object.defineProperties(this,{position:{configurable:!0,enumerable:!0,value:e},rotation:{configurable:!0,enumerable:!0,value:t},quaternion:{configurable:!0,enumerable:!0,value:n},scale:{configurable:!0,enumerable:!0,value:i},modelViewMatrix:{value:new ct},normalMatrix:{value:new Dt}}),this.matrix=new ct,this.matrixWorld=new ct,this.matrixAutoUpdate=r.DEFAULT_MATRIX_AUTO_UPDATE,this.matrixWorldAutoUpdate=r.DEFAULT_MATRIX_WORLD_AUTO_UPDATE,this.matrixWorldNeedsUpdate=!1,this.layers=new Ca,this.visible=!0,this.castShadow=!1,this.receiveShadow=!1,this.frustumCulled=!0,this.renderOrder=0,this.animations=[],this.customDepthMaterial=void 0,this.customDistanceMaterial=void 0,this.static=!1,this.userData={},this.pivot=null}onBeforeShadow(){}onAfterShadow(){}onBeforeRender(){}onAfterRender(){}applyMatrix4(e){this.matrixAutoUpdate&&this.updateMatrix(),this.matrix.premultiply(e),this.matrix.decompose(this.position,this.quaternion,this.scale)}applyQuaternion(e){return this.quaternion.premultiply(e),this}setRotationFromAxisAngle(e,t){this.quaternion.setFromAxisAngle(e,t)}setRotationFromEuler(e){this.quaternion.setFromEuler(e,!0)}setRotationFromMatrix(e){this.quaternion.setFromRotationMatrix(e)}setRotationFromQuaternion(e){this.quaternion.copy(e)}rotateOnAxis(e,t){return ca.setFromAxisAngle(e,t),this.quaternion.multiply(ca),this}rotateOnWorldAxis(e,t){return ca.setFromAxisAngle(e,t),this.quaternion.premultiply(ca),this}rotateX(e){return this.rotateOnAxis(Ff,e)}rotateY(e){return this.rotateOnAxis(Of,e)}rotateZ(e){return this.rotateOnAxis(Bf,e)}translateOnAxis(e,t){return Nf.copy(e).applyQuaternion(this.quaternion),this.position.add(Nf.multiplyScalar(t)),this}translateX(e){return this.translateOnAxis(Ff,e)}translateY(e){return this.translateOnAxis(Of,e)}translateZ(e){return this.translateOnAxis(Bf,e)}localToWorld(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(this.matrixWorld)}worldToLocal(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(Tr.copy(this.matrixWorld).invert())}lookAt(e,t,n){e.isVector3?Xl.copy(e):Xl.set(e,t,n);let i=this.parent;this.updateWorldMatrix(!0,!1),So.setFromMatrixPosition(this.matrixWorld),this.isCamera||this.isLight?Tr.lookAt(So,Xl,this.up):Tr.lookAt(Xl,So,this.up),this.quaternion.setFromRotationMatrix(Tr),i&&(Tr.extractRotation(i.matrixWorld),ca.setFromRotationMatrix(Tr),this.quaternion.premultiply(ca.invert()))}add(e){if(arguments.length>1){for(let t=0;t<arguments.length;t++)this.add(arguments[t]);return this}return e===this?(bt("Object3D.add: object can't be added as a child of itself.",e),this):(e&&e.isObject3D?(e.removeFromParent(),e.parent=this,this.children.push(e),e.dispatchEvent(zf),ha.child=e,this.dispatchEvent(ha),ha.child=null):bt("Object3D.add: object not an instance of THREE.Object3D.",e),this)}remove(e){if(arguments.length>1){for(let n=0;n<arguments.length;n++)this.remove(arguments[n]);return this}let t=this.children.indexOf(e);return t!==-1&&(e.parent=null,this.children.splice(t,1),e.dispatchEvent(Lg),Ru.child=e,this.dispatchEvent(Ru),Ru.child=null),this}removeFromParent(){let e=this.parent;return e!==null&&e.remove(this),this}clear(){return this.remove(...this.children)}attach(e){return this.updateWorldMatrix(!0,!1),Tr.copy(this.matrixWorld).invert(),e.parent!==null&&(e.parent.updateWorldMatrix(!0,!1),Tr.multiply(e.parent.matrixWorld)),e.applyMatrix4(Tr),e.removeFromParent(),e.parent=this,this.children.push(e),e.updateWorldMatrix(!1,!0),e.dispatchEvent(zf),ha.child=e,this.dispatchEvent(ha),ha.child=null,this}getObjectById(e){return this.getObjectByProperty("id",e)}getObjectByName(e){return this.getObjectByProperty("name",e)}getObjectByProperty(e,t){if(this[e]===t)return this;for(let n=0,i=this.children.length;n<i;n++){let s=this.children[n].getObjectByProperty(e,t);if(s!==void 0)return s}}getObjectsByProperty(e,t,n=[]){this[e]===t&&n.push(this);let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].getObjectsByProperty(e,t,n);return n}getWorldPosition(e){return this.updateWorldMatrix(!0,!1),e.setFromMatrixPosition(this.matrixWorld)}getWorldQuaternion(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(So,e,Pg),e}getWorldScale(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(So,Ig,e),e}getWorldDirection(e){this.updateWorldMatrix(!0,!1);let t=this.matrixWorld.elements;return e.set(t[8],t[9],t[10]).normalize()}raycast(){}traverse(e){e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverse(e)}traverseVisible(e){if(this.visible===!1)return;e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverseVisible(e)}traverseAncestors(e){let t=this.parent;t!==null&&(e(t),t.traverseAncestors(e))}updateMatrix(){this.matrix.compose(this.position,this.quaternion,this.scale);let e=this.pivot;if(e!==null){let t=e.x,n=e.y,i=e.z,s=this.matrix.elements;s[12]+=t-s[0]*t-s[4]*n-s[8]*i,s[13]+=n-s[1]*t-s[5]*n-s[9]*i,s[14]+=i-s[2]*t-s[6]*n-s[10]*i}this.matrixWorldNeedsUpdate=!0}updateMatrixWorld(e){this.matrixAutoUpdate&&this.updateMatrix(),(this.matrixWorldNeedsUpdate||e)&&(this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),this.matrixWorldNeedsUpdate=!1,e=!0);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].updateMatrixWorld(e)}updateWorldMatrix(e,t){let n=this.parent;if(e===!0&&n!==null&&n.updateWorldMatrix(!0,!1),this.matrixAutoUpdate&&this.updateMatrix(),this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),t===!0){let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].updateWorldMatrix(!1,!0)}}toJSON(e){let t=e===void 0||typeof e=="string",n={};t&&(e={geometries:{},materials:{},textures:{},images:{},shapes:{},skeletons:{},animations:{},nodes:{}},n.metadata={version:4.7,type:"Object",generator:"Object3D.toJSON"});let i={};function s(o,h){return o[h.uuid]===void 0&&(o[h.uuid]=h.toJSON(e)),h.uuid}if(i.uuid=this.uuid,i.type=this.type,this.name!==""&&(i.name=this.name),this.castShadow===!0&&(i.castShadow=!0),this.receiveShadow===!0&&(i.receiveShadow=!0),this.visible===!1&&(i.visible=!1),this.frustumCulled===!1&&(i.frustumCulled=!1),this.renderOrder!==0&&(i.renderOrder=this.renderOrder),this.static!==!1&&(i.static=this.static),Object.keys(this.userData).length>0&&(i.userData=this.userData),i.layers=this.layers.mask,i.matrix=this.matrix.toArray(),i.up=this.up.toArray(),this.pivot!==null&&(i.pivot=this.pivot.toArray()),this.matrixAutoUpdate===!1&&(i.matrixAutoUpdate=!1),this.morphTargetDictionary!==void 0&&(i.morphTargetDictionary=Object.assign({},this.morphTargetDictionary)),this.morphTargetInfluences!==void 0&&(i.morphTargetInfluences=this.morphTargetInfluences.slice()),this.isInstancedMesh&&(i.type="InstancedMesh",i.count=this.count,i.instanceMatrix=this.instanceMatrix.toJSON(),this.instanceColor!==null&&(i.instanceColor=this.instanceColor.toJSON())),this.isBatchedMesh&&(i.type="BatchedMesh",i.perObjectFrustumCulled=this.perObjectFrustumCulled,i.sortObjects=this.sortObjects,i.drawRanges=this._drawRanges,i.reservedRanges=this._reservedRanges,i.geometryInfo=this._geometryInfo.map(o=>({...o,boundingBox:o.boundingBox?o.boundingBox.toJSON():void 0,boundingSphere:o.boundingSphere?o.boundingSphere.toJSON():void 0})),i.instanceInfo=this._instanceInfo.map(o=>({...o})),i.availableInstanceIds=this._availableInstanceIds.slice(),i.availableGeometryIds=this._availableGeometryIds.slice(),i.nextIndexStart=this._nextIndexStart,i.nextVertexStart=this._nextVertexStart,i.geometryCount=this._geometryCount,i.maxInstanceCount=this._maxInstanceCount,i.maxVertexCount=this._maxVertexCount,i.maxIndexCount=this._maxIndexCount,i.geometryInitialized=this._geometryInitialized,i.matricesTexture=this._matricesTexture.toJSON(e),i.indirectTexture=this._indirectTexture.toJSON(e),this._colorsTexture!==null&&(i.colorsTexture=this._colorsTexture.toJSON(e)),this.boundingSphere!==null&&(i.boundingSphere=this.boundingSphere.toJSON()),this.boundingBox!==null&&(i.boundingBox=this.boundingBox.toJSON())),this.isScene)this.background&&(this.background.isColor?i.background=this.background.toJSON():this.background.isTexture&&(i.background=this.background.toJSON(e).uuid)),this.environment&&this.environment.isTexture&&this.environment.isRenderTargetTexture!==!0&&(i.environment=this.environment.toJSON(e).uuid);else if(this.isMesh||this.isLine||this.isPoints){i.geometry=s(e.geometries,this.geometry);let o=this.geometry.parameters;if(o!==void 0&&o.shapes!==void 0){let h=o.shapes;if(Array.isArray(h))for(let l=0,d=h.length;l<d;l++){let f=h[l];s(e.shapes,f)}else s(e.shapes,h)}}if(this.isSkinnedMesh&&(i.bindMode=this.bindMode,i.bindMatrix=this.bindMatrix.toArray(),this.skeleton!==void 0&&(s(e.skeletons,this.skeleton),i.skeleton=this.skeleton.uuid)),this.material!==void 0)if(Array.isArray(this.material)){let o=[];for(let h=0,l=this.material.length;h<l;h++)o.push(s(e.materials,this.material[h]));i.material=o}else i.material=s(e.materials,this.material);if(this.children.length>0){i.children=[];for(let o=0;o<this.children.length;o++)i.children.push(this.children[o].toJSON(e).object)}if(this.animations.length>0){i.animations=[];for(let o=0;o<this.animations.length;o++){let h=this.animations[o];i.animations.push(s(e.animations,h))}}if(t){let o=a(e.geometries),h=a(e.materials),l=a(e.textures),d=a(e.images),f=a(e.shapes),_=a(e.skeletons),v=a(e.animations),M=a(e.nodes);o.length>0&&(n.geometries=o),h.length>0&&(n.materials=h),l.length>0&&(n.textures=l),d.length>0&&(n.images=d),f.length>0&&(n.shapes=f),_.length>0&&(n.skeletons=_),v.length>0&&(n.animations=v),M.length>0&&(n.nodes=M)}return n.object=i,n;function a(o){let h=[];for(let l in o){let d=o[l];delete d.metadata,h.push(d)}return h}}clone(e){return new this.constructor().copy(this,e)}copy(e,t=!0){if(this.name=e.name,this.up.copy(e.up),this.position.copy(e.position),this.rotation.order=e.rotation.order,this.quaternion.copy(e.quaternion),this.scale.copy(e.scale),e.pivot!==null&&(this.pivot=e.pivot.clone()),this.matrix.copy(e.matrix),this.matrixWorld.copy(e.matrixWorld),this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrixWorldAutoUpdate=e.matrixWorldAutoUpdate,this.matrixWorldNeedsUpdate=e.matrixWorldNeedsUpdate,this.layers.mask=e.layers.mask,this.visible=e.visible,this.castShadow=e.castShadow,this.receiveShadow=e.receiveShadow,this.frustumCulled=e.frustumCulled,this.renderOrder=e.renderOrder,this.static=e.static,this.animations=e.animations.slice(),this.userData=JSON.parse(JSON.stringify(e.userData)),t===!0)for(let n=0;n<e.children.length;n++){let i=e.children[n];this.add(i.clone())}return this}};Tn.DEFAULT_UP=new P(0,1,0),Tn.DEFAULT_MATRIX_AUTO_UPDATE=!0,Tn.DEFAULT_MATRIX_WORLD_AUTO_UPDATE=!0;var gn=class extends Tn{constructor(){super(),this.isGroup=!0,this.type="Group"}},Dg={type:"move"},Pa=class{constructor(){this._targetRay=null,this._grip=null,this._hand=null}getHandSpace(){return this._hand===null&&(this._hand=new gn,this._hand.matrixAutoUpdate=!1,this._hand.visible=!1,this._hand.joints={},this._hand.inputState={pinching:!1}),this._hand}getTargetRaySpace(){return this._targetRay===null&&(this._targetRay=new gn,this._targetRay.matrixAutoUpdate=!1,this._targetRay.visible=!1,this._targetRay.hasLinearVelocity=!1,this._targetRay.linearVelocity=new P,this._targetRay.hasAngularVelocity=!1,this._targetRay.angularVelocity=new P),this._targetRay}getGripSpace(){return this._grip===null&&(this._grip=new gn,this._grip.matrixAutoUpdate=!1,this._grip.visible=!1,this._grip.hasLinearVelocity=!1,this._grip.linearVelocity=new P,this._grip.hasAngularVelocity=!1,this._grip.angularVelocity=new P),this._grip}dispatchEvent(e){return this._targetRay!==null&&this._targetRay.dispatchEvent(e),this._grip!==null&&this._grip.dispatchEvent(e),this._hand!==null&&this._hand.dispatchEvent(e),this}connect(e){if(e&&e.hand){let t=this._hand;if(t)for(let n of e.hand.values())this._getHandJoint(t,n)}return this.dispatchEvent({type:"connected",data:e}),this}disconnect(e){return this.dispatchEvent({type:"disconnected",data:e}),this._targetRay!==null&&(this._targetRay.visible=!1),this._grip!==null&&(this._grip.visible=!1),this._hand!==null&&(this._hand.visible=!1),this}update(e,t,n){let i=null,s=null,a=null,o=this._targetRay,h=this._grip,l=this._hand;if(e&&t.session.visibilityState!=="visible-blurred"){if(l&&e.hand){a=!0;for(let x of e.hand.values()){let u=t.getJointPose(x,n),m=this._getHandJoint(l,x);u!==null&&(m.matrix.fromArray(u.transform.matrix),m.matrix.decompose(m.position,m.rotation,m.scale),m.matrixWorldNeedsUpdate=!0,m.jointRadius=u.radius),m.visible=u!==null}let d=l.joints["index-finger-tip"],f=l.joints["thumb-tip"],_=d.position.distanceTo(f.position),v=.02,M=.005;l.inputState.pinching&&_>v+M?(l.inputState.pinching=!1,this.dispatchEvent({type:"pinchend",handedness:e.handedness,target:this})):!l.inputState.pinching&&_<=v-M&&(l.inputState.pinching=!0,this.dispatchEvent({type:"pinchstart",handedness:e.handedness,target:this}))}else h!==null&&e.gripSpace&&(s=t.getPose(e.gripSpace,n),s!==null&&(h.matrix.fromArray(s.transform.matrix),h.matrix.decompose(h.position,h.rotation,h.scale),h.matrixWorldNeedsUpdate=!0,s.linearVelocity?(h.hasLinearVelocity=!0,h.linearVelocity.copy(s.linearVelocity)):h.hasLinearVelocity=!1,s.angularVelocity?(h.hasAngularVelocity=!0,h.angularVelocity.copy(s.angularVelocity)):h.hasAngularVelocity=!1));o!==null&&(i=t.getPose(e.targetRaySpace,n),i===null&&s!==null&&(i=s),i!==null&&(o.matrix.fromArray(i.transform.matrix),o.matrix.decompose(o.position,o.rotation,o.scale),o.matrixWorldNeedsUpdate=!0,i.linearVelocity?(o.hasLinearVelocity=!0,o.linearVelocity.copy(i.linearVelocity)):o.hasLinearVelocity=!1,i.angularVelocity?(o.hasAngularVelocity=!0,o.angularVelocity.copy(i.angularVelocity)):o.hasAngularVelocity=!1,this.dispatchEvent(Dg)))}return o!==null&&(o.visible=i!==null),h!==null&&(h.visible=s!==null),l!==null&&(l.visible=a!==null),this}_getHandJoint(e,t){if(e.joints[t.jointName]===void 0){let n=new gn;n.matrixAutoUpdate=!1,n.visible=!1,e.joints[t.jointName]=n,e.add(n)}return e.joints[t.jointName]}},$m={aliceblue:15792383,antiquewhite:16444375,aqua:65535,aquamarine:8388564,azure:15794175,beige:16119260,bisque:16770244,black:0,blanchedalmond:16772045,blue:255,blueviolet:9055202,brown:10824234,burlywood:14596231,cadetblue:6266528,chartreuse:8388352,chocolate:13789470,coral:16744272,cornflowerblue:6591981,cornsilk:16775388,crimson:14423100,cyan:65535,darkblue:139,darkcyan:35723,darkgoldenrod:12092939,darkgray:11119017,darkgreen:25600,darkgrey:11119017,darkkhaki:12433259,darkmagenta:9109643,darkolivegreen:5597999,darkorange:16747520,darkorchid:10040012,darkred:9109504,darksalmon:15308410,darkseagreen:9419919,darkslateblue:4734347,darkslategray:3100495,darkslategrey:3100495,darkturquoise:52945,darkviolet:9699539,deeppink:16716947,deepskyblue:49151,dimgray:6908265,dimgrey:6908265,dodgerblue:2003199,firebrick:11674146,floralwhite:16775920,forestgreen:2263842,fuchsia:16711935,gainsboro:14474460,ghostwhite:16316671,gold:16766720,goldenrod:14329120,gray:8421504,green:32768,greenyellow:11403055,grey:8421504,honeydew:15794160,hotpink:16738740,indianred:13458524,indigo:4915330,ivory:16777200,khaki:15787660,lavender:15132410,lavenderblush:16773365,lawngreen:8190976,lemonchiffon:16775885,lightblue:11393254,lightcoral:15761536,lightcyan:14745599,lightgoldenrodyellow:16448210,lightgray:13882323,lightgreen:9498256,lightgrey:13882323,lightpink:16758465,lightsalmon:16752762,lightseagreen:2142890,lightskyblue:8900346,lightslategray:7833753,lightslategrey:7833753,lightsteelblue:11584734,lightyellow:16777184,lime:65280,limegreen:3329330,linen:16445670,magenta:16711935,maroon:8388608,mediumaquamarine:6737322,mediumblue:205,mediumorchid:12211667,mediumpurple:9662683,mediumseagreen:3978097,mediumslateblue:8087790,mediumspringgreen:64154,mediumturquoise:4772300,mediumvioletred:13047173,midnightblue:1644912,mintcream:16121850,mistyrose:16770273,moccasin:16770229,navajowhite:16768685,navy:128,oldlace:16643558,olive:8421376,olivedrab:7048739,orange:16753920,orangered:16729344,orchid:14315734,palegoldenrod:15657130,palegreen:10025880,paleturquoise:11529966,palevioletred:14381203,papayawhip:16773077,peachpuff:16767673,peru:13468991,pink:16761035,plum:14524637,powderblue:11591910,purple:8388736,rebeccapurple:6697881,red:16711680,rosybrown:12357519,royalblue:4286945,saddlebrown:9127187,salmon:16416882,sandybrown:16032864,seagreen:3050327,seashell:16774638,sienna:10506797,silver:12632256,skyblue:8900331,slateblue:6970061,slategray:7372944,slategrey:7372944,snow:16775930,springgreen:65407,steelblue:4620980,tan:13808780,teal:32896,thistle:14204888,tomato:16737095,turquoise:4251856,violet:15631086,wheat:16113331,white:16777215,whitesmoke:16119285,yellow:16776960,yellowgreen:10145074},Wr={h:0,s:0,l:0},ql={h:0,s:0,l:0};function Cu(r,e,t){return t<0&&(t+=1),t>1&&(t-=1),t<1/6?r+6*(e-r)*t:t<.5?e:t<2/3?r+6*(e-r)*(2/3-t):r}var Je=class{constructor(e,t,n){return this.isColor=!0,this.r=1,this.g=1,this.b=1,this.set(e,t,n)}set(e,t,n){if(t===void 0&&n===void 0){let i=e;i&&i.isColor?this.copy(i):typeof i=="number"?this.setHex(i):typeof i=="string"&&this.setStyle(i)}else this.setRGB(e,t,n);return this}setScalar(e){return this.r=e,this.g=e,this.b=e,this}setHex(e,t=Mn){return e=Math.floor(e),this.r=(e>>16&255)/255,this.g=(e>>8&255)/255,this.b=(255&e)/255,Xt.colorSpaceToWorking(this,t),this}setRGB(e,t,n,i=Xt.workingColorSpace){return this.r=e,this.g=t,this.b=n,Xt.colorSpaceToWorking(this,i),this}setHSL(e,t,n,i=Xt.workingColorSpace){if(e=id(e,1),t=Ut(t,0,1),n=Ut(n,0,1),t===0)this.r=this.g=this.b=n;else{let s=n<=.5?n*(1+t):n+t-n*t,a=2*n-s;this.r=Cu(a,s,e+1/3),this.g=Cu(a,s,e),this.b=Cu(a,s,e-1/3)}return Xt.colorSpaceToWorking(this,i),this}setStyle(e,t=Mn){function n(s){s!==void 0&&parseFloat(s)<1&&_t("Color: Alpha component of "+e+" will be ignored.")}let i;if(i=/^(\w+)\(([^\)]*)\)/.exec(e)){let s,a=i[1],o=i[2];switch(a){case"rgb":case"rgba":if(s=/^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(255,parseInt(s[1],10))/255,Math.min(255,parseInt(s[2],10))/255,Math.min(255,parseInt(s[3],10))/255,t);if(s=/^\s*(\d+)\%\s*,\s*(\d+)\%\s*,\s*(\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(100,parseInt(s[1],10))/100,Math.min(100,parseInt(s[2],10))/100,Math.min(100,parseInt(s[3],10))/100,t);break;case"hsl":case"hsla":if(s=/^\s*(\d*\.?\d+)\s*,\s*(\d*\.?\d+)\%\s*,\s*(\d*\.?\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setHSL(parseFloat(s[1])/360,parseFloat(s[2])/100,parseFloat(s[3])/100,t);break;default:_t("Color: Unknown color model "+e)}}else if(i=/^\#([A-Fa-f\d]+)$/.exec(e)){let s=i[1],a=s.length;if(a===3)return this.setRGB(parseInt(s.charAt(0),16)/15,parseInt(s.charAt(1),16)/15,parseInt(s.charAt(2),16)/15,t);if(a===6)return this.setHex(parseInt(s,16),t);_t("Color: Invalid hex color "+e)}else if(e&&e.length>0)return this.setColorName(e,t);return this}setColorName(e,t=Mn){let n=$m[e.toLowerCase()];return n!==void 0?this.setHex(n,t):_t("Color: Unknown color "+e),this}clone(){return new this.constructor(this.r,this.g,this.b)}copy(e){return this.r=e.r,this.g=e.g,this.b=e.b,this}copySRGBToLinear(e){return this.r=Ir(e.r),this.g=Ir(e.g),this.b=Ir(e.b),this}copyLinearToSRGB(e){return this.r=ba(e.r),this.g=ba(e.g),this.b=ba(e.b),this}convertSRGBToLinear(){return this.copySRGBToLinear(this),this}convertLinearToSRGB(){return this.copyLinearToSRGB(this),this}getHex(e=Mn){return Xt.workingToColorSpace(Kn.copy(this),e),65536*Math.round(Ut(255*Kn.r,0,255))+256*Math.round(Ut(255*Kn.g,0,255))+Math.round(Ut(255*Kn.b,0,255))}getHexString(e=Mn){return("000000"+this.getHex(e).toString(16)).slice(-6)}getHSL(e,t=Xt.workingColorSpace){Xt.workingToColorSpace(Kn.copy(this),t);let n=Kn.r,i=Kn.g,s=Kn.b,a=Math.max(n,i,s),o=Math.min(n,i,s),h,l,d=(o+a)/2;if(o===a)h=0,l=0;else{let f=a-o;switch(l=d<=.5?f/(a+o):f/(2-a-o),a){case n:h=(i-s)/f+(i<s?6:0);break;case i:h=(s-n)/f+2;break;case s:h=(n-i)/f+4}h/=6}return e.h=h,e.s=l,e.l=d,e}getRGB(e,t=Xt.workingColorSpace){return Xt.workingToColorSpace(Kn.copy(this),t),e.r=Kn.r,e.g=Kn.g,e.b=Kn.b,e}getStyle(e=Mn){Xt.workingToColorSpace(Kn.copy(this),e);let t=Kn.r,n=Kn.g,i=Kn.b;return e!==Mn?`color(${e} ${t.toFixed(3)} ${n.toFixed(3)} ${i.toFixed(3)})`:`rgb(${Math.round(255*t)},${Math.round(255*n)},${Math.round(255*i)})`}offsetHSL(e,t,n){return this.getHSL(Wr),this.setHSL(Wr.h+e,Wr.s+t,Wr.l+n)}add(e){return this.r+=e.r,this.g+=e.g,this.b+=e.b,this}addColors(e,t){return this.r=e.r+t.r,this.g=e.g+t.g,this.b=e.b+t.b,this}addScalar(e){return this.r+=e,this.g+=e,this.b+=e,this}sub(e){return this.r=Math.max(0,this.r-e.r),this.g=Math.max(0,this.g-e.g),this.b=Math.max(0,this.b-e.b),this}multiply(e){return this.r*=e.r,this.g*=e.g,this.b*=e.b,this}multiplyScalar(e){return this.r*=e,this.g*=e,this.b*=e,this}lerp(e,t){return this.r+=(e.r-this.r)*t,this.g+=(e.g-this.g)*t,this.b+=(e.b-this.b)*t,this}lerpColors(e,t,n){return this.r=e.r+(t.r-e.r)*n,this.g=e.g+(t.g-e.g)*n,this.b=e.b+(t.b-e.b)*n,this}lerpHSL(e,t){this.getHSL(Wr),e.getHSL(ql);let n=Io(Wr.h,ql.h,t),i=Io(Wr.s,ql.s,t),s=Io(Wr.l,ql.l,t);return this.setHSL(n,i,s),this}setFromVector3(e){return this.r=e.x,this.g=e.y,this.b=e.z,this}applyMatrix3(e){let t=this.r,n=this.g,i=this.b,s=e.elements;return this.r=s[0]*t+s[3]*n+s[6]*i,this.g=s[1]*t+s[4]*n+s[7]*i,this.b=s[2]*t+s[5]*n+s[8]*i,this}equals(e){return e.r===this.r&&e.g===this.g&&e.b===this.b}fromArray(e,t=0){return this.r=e[t],this.g=e[t+1],this.b=e[t+2],this}toArray(e=[],t=0){return e[t]=this.r,e[t+1]=this.g,e[t+2]=this.b,e}fromBufferAttribute(e,t){return this.r=e.getX(t),this.g=e.getY(t),this.b=e.getZ(t),this}toJSON(){return this.getHex()}*[Symbol.iterator](){yield this.r,yield this.g,yield this.b}},Kn=new Je;Je.NAMES=$m;var Bo=class r{constructor(e,t=1,n=1e3){this.isFog=!0,this.name="",this.color=new Je(e),this.near=t,this.far=n}clone(){return new r(this.color,this.near,this.far)}toJSON(){return{type:"Fog",name:this.name,color:this.color.getHex(),near:this.near,far:this.far}}},Wi=class extends Tn{constructor(){super(),this.isScene=!0,this.type="Scene",this.background=null,this.environment=null,this.fog=null,this.backgroundBlurriness=0,this.backgroundIntensity=1,this.backgroundRotation=new zn,this.environmentIntensity=1,this.environmentRotation=new zn,this.overrideMaterial=null,typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}copy(e,t){return super.copy(e,t),e.background!==null&&(this.background=e.background.clone()),e.environment!==null&&(this.environment=e.environment.clone()),e.fog!==null&&(this.fog=e.fog.clone()),this.backgroundBlurriness=e.backgroundBlurriness,this.backgroundIntensity=e.backgroundIntensity,this.backgroundRotation.copy(e.backgroundRotation),this.environmentIntensity=e.environmentIntensity,this.environmentRotation.copy(e.environmentRotation),e.overrideMaterial!==null&&(this.overrideMaterial=e.overrideMaterial.clone()),this.matrixAutoUpdate=e.matrixAutoUpdate,this}toJSON(e){let t=super.toJSON(e);return this.fog!==null&&(t.object.fog=this.fog.toJSON()),this.backgroundBlurriness>0&&(t.object.backgroundBlurriness=this.backgroundBlurriness),this.backgroundIntensity!==1&&(t.object.backgroundIntensity=this.backgroundIntensity),t.object.backgroundRotation=this.backgroundRotation.toArray(),this.environmentIntensity!==1&&(t.object.environmentIntensity=this.environmentIntensity),t.object.environmentRotation=this.environmentRotation.toArray(),t}},Gi=new P,wr=new P,Pu=new P,Ar=new P,ua=new P,da=new P,kf=new P,Iu=new P,Lu=new P,Du=new P,Uu=new an,Nu=new an,Fu=new an,Pr=class r{constructor(e=new P,t=new P,n=new P){this.a=e,this.b=t,this.c=n}static getNormal(e,t,n,i){i.subVectors(n,t),Gi.subVectors(e,t),i.cross(Gi);let s=i.lengthSq();return s>0?i.multiplyScalar(1/Math.sqrt(s)):i.set(0,0,0)}static getBarycoord(e,t,n,i,s){Gi.subVectors(i,t),wr.subVectors(n,t),Pu.subVectors(e,t);let a=Gi.dot(Gi),o=Gi.dot(wr),h=Gi.dot(Pu),l=wr.dot(wr),d=wr.dot(Pu),f=a*l-o*o;if(f===0)return s.set(0,0,0),null;let _=1/f,v=(l*h-o*d)*_,M=(a*d-o*h)*_;return s.set(1-v-M,M,v)}static containsPoint(e,t,n,i){return this.getBarycoord(e,t,n,i,Ar)!==null&&Ar.x>=0&&Ar.y>=0&&Ar.x+Ar.y<=1}static getInterpolation(e,t,n,i,s,a,o,h){return this.getBarycoord(e,t,n,i,Ar)===null?(h.x=0,h.y=0,"z"in h&&(h.z=0),"w"in h&&(h.w=0),null):(h.setScalar(0),h.addScaledVector(s,Ar.x),h.addScaledVector(a,Ar.y),h.addScaledVector(o,Ar.z),h)}static getInterpolatedAttribute(e,t,n,i,s,a){return Uu.setScalar(0),Nu.setScalar(0),Fu.setScalar(0),Uu.fromBufferAttribute(e,t),Nu.fromBufferAttribute(e,n),Fu.fromBufferAttribute(e,i),a.setScalar(0),a.addScaledVector(Uu,s.x),a.addScaledVector(Nu,s.y),a.addScaledVector(Fu,s.z),a}static isFrontFacing(e,t,n,i){return Gi.subVectors(n,t),wr.subVectors(e,t),Gi.cross(wr).dot(i)<0}set(e,t,n){return this.a.copy(e),this.b.copy(t),this.c.copy(n),this}setFromPointsAndIndices(e,t,n,i){return this.a.copy(e[t]),this.b.copy(e[n]),this.c.copy(e[i]),this}setFromAttributeAndIndices(e,t,n,i){return this.a.fromBufferAttribute(e,t),this.b.fromBufferAttribute(e,n),this.c.fromBufferAttribute(e,i),this}clone(){return new this.constructor().copy(this)}copy(e){return this.a.copy(e.a),this.b.copy(e.b),this.c.copy(e.c),this}getArea(){return Gi.subVectors(this.c,this.b),wr.subVectors(this.a,this.b),.5*Gi.cross(wr).length()}getMidpoint(e){return e.addVectors(this.a,this.b).add(this.c).multiplyScalar(1/3)}getNormal(e){return r.getNormal(this.a,this.b,this.c,e)}getPlane(e){return e.setFromCoplanarPoints(this.a,this.b,this.c)}getBarycoord(e,t){return r.getBarycoord(e,this.a,this.b,this.c,t)}getInterpolation(e,t,n,i,s){return r.getInterpolation(e,this.a,this.b,this.c,t,n,i,s)}containsPoint(e){return r.containsPoint(e,this.a,this.b,this.c)}isFrontFacing(e){return r.isFrontFacing(this.a,this.b,this.c,e)}intersectsBox(e){return e.intersectsTriangle(this)}closestPointToPoint(e,t){let n=this.a,i=this.b,s=this.c,a,o;ua.subVectors(i,n),da.subVectors(s,n),Iu.subVectors(e,n);let h=ua.dot(Iu),l=da.dot(Iu);if(h<=0&&l<=0)return t.copy(n);Lu.subVectors(e,i);let d=ua.dot(Lu),f=da.dot(Lu);if(d>=0&&f<=d)return t.copy(i);let _=h*f-d*l;if(_<=0&&h>=0&&d<=0)return a=h/(h-d),t.copy(n).addScaledVector(ua,a);Du.subVectors(e,s);let v=ua.dot(Du),M=da.dot(Du);if(M>=0&&v<=M)return t.copy(s);let x=v*l-h*M;if(x<=0&&l>=0&&M<=0)return o=l/(l-M),t.copy(n).addScaledVector(da,o);let u=d*M-v*f;if(u<=0&&f-d>=0&&v-M>=0)return kf.subVectors(s,i),o=(f-d)/(f-d+(v-M)),t.copy(i).addScaledVector(kf,o);let m=1/(u+x+_);return a=x*m,o=_*m,t.copy(n).addScaledVector(ua,a).addScaledVector(da,o)}equals(e){return e.a.equals(this.a)&&e.b.equals(this.b)&&e.c.equals(this.c)}},wn=class{constructor(e=new P(1/0,1/0,1/0),t=new P(-1/0,-1/0,-1/0)){this.isBox3=!0,this.min=e,this.max=t}set(e,t){return this.min.copy(e),this.max.copy(t),this}setFromArray(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t+=3)this.expandByPoint(Vi.fromArray(e,t));return this}setFromBufferAttribute(e){this.makeEmpty();for(let t=0,n=e.count;t<n;t++)this.expandByPoint(Vi.fromBufferAttribute(e,t));return this}setFromPoints(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t++)this.expandByPoint(e[t]);return this}setFromCenterAndSize(e,t){let n=Vi.copy(t).multiplyScalar(.5);return this.min.copy(e).sub(n),this.max.copy(e).add(n),this}setFromObject(e,t=!1){return this.makeEmpty(),this.expandByObject(e,t)}clone(){return new this.constructor().copy(this)}copy(e){return this.min.copy(e.min),this.max.copy(e.max),this}makeEmpty(){return this.min.x=this.min.y=this.min.z=1/0,this.max.x=this.max.y=this.max.z=-1/0,this}isEmpty(){return this.max.x<this.min.x||this.max.y<this.min.y||this.max.z<this.min.z}getCenter(e){return this.isEmpty()?e.set(0,0,0):e.addVectors(this.min,this.max).multiplyScalar(.5)}getSize(e){return this.isEmpty()?e.set(0,0,0):e.subVectors(this.max,this.min)}expandByPoint(e){return this.min.min(e),this.max.max(e),this}expandByVector(e){return this.min.sub(e),this.max.add(e),this}expandByScalar(e){return this.min.addScalar(-e),this.max.addScalar(e),this}expandByObject(e,t=!1){e.updateWorldMatrix(!1,!1);let n=e.geometry;if(n!==void 0){let s=n.getAttribute("position");if(t===!0&&s!==void 0&&e.isInstancedMesh!==!0)for(let a=0,o=s.count;a<o;a++)e.isMesh===!0?e.getVertexPosition(a,Vi):Vi.fromBufferAttribute(s,a),Vi.applyMatrix4(e.matrixWorld),this.expandByPoint(Vi);else e.boundingBox!==void 0?(e.boundingBox===null&&e.computeBoundingBox(),Yl.copy(e.boundingBox)):(n.boundingBox===null&&n.computeBoundingBox(),Yl.copy(n.boundingBox)),Yl.applyMatrix4(e.matrixWorld),this.union(Yl)}let i=e.children;for(let s=0,a=i.length;s<a;s++)this.expandByObject(i[s],t);return this}containsPoint(e){return e.x>=this.min.x&&e.x<=this.max.x&&e.y>=this.min.y&&e.y<=this.max.y&&e.z>=this.min.z&&e.z<=this.max.z}containsBox(e){return this.min.x<=e.min.x&&e.max.x<=this.max.x&&this.min.y<=e.min.y&&e.max.y<=this.max.y&&this.min.z<=e.min.z&&e.max.z<=this.max.z}getParameter(e,t){return t.set((e.x-this.min.x)/(this.max.x-this.min.x),(e.y-this.min.y)/(this.max.y-this.min.y),(e.z-this.min.z)/(this.max.z-this.min.z))}intersectsBox(e){return e.max.x>=this.min.x&&e.min.x<=this.max.x&&e.max.y>=this.min.y&&e.min.y<=this.max.y&&e.max.z>=this.min.z&&e.min.z<=this.max.z}intersectsSphere(e){return this.clampPoint(e.center,Vi),Vi.distanceToSquared(e.center)<=e.radius*e.radius}intersectsPlane(e){let t,n;return e.normal.x>0?(t=e.normal.x*this.min.x,n=e.normal.x*this.max.x):(t=e.normal.x*this.max.x,n=e.normal.x*this.min.x),e.normal.y>0?(t+=e.normal.y*this.min.y,n+=e.normal.y*this.max.y):(t+=e.normal.y*this.max.y,n+=e.normal.y*this.min.y),e.normal.z>0?(t+=e.normal.z*this.min.z,n+=e.normal.z*this.max.z):(t+=e.normal.z*this.max.z,n+=e.normal.z*this.min.z),t<=-e.constant&&n>=-e.constant}intersectsTriangle(e){if(this.isEmpty())return!1;this.getCenter(Eo),Zl.subVectors(this.max,Eo),pa.subVectors(e.a,Eo),fa.subVectors(e.b,Eo),ma.subVectors(e.c,Eo),jr.subVectors(fa,pa),Xr.subVectors(ma,fa),xs.subVectors(pa,ma);let t=[0,-jr.z,jr.y,0,-Xr.z,Xr.y,0,-xs.z,xs.y,jr.z,0,-jr.x,Xr.z,0,-Xr.x,xs.z,0,-xs.x,-jr.y,jr.x,0,-Xr.y,Xr.x,0,-xs.y,xs.x,0];return!!Ou(t,pa,fa,ma,Zl)&&(t=[1,0,0,0,1,0,0,0,1],!!Ou(t,pa,fa,ma,Zl)&&(Jl.crossVectors(jr,Xr),t=[Jl.x,Jl.y,Jl.z],Ou(t,pa,fa,ma,Zl)))}clampPoint(e,t){return t.copy(e).clamp(this.min,this.max)}distanceToPoint(e){return this.clampPoint(e,Vi).distanceTo(e)}getBoundingSphere(e){return this.isEmpty()?e.makeEmpty():(this.getCenter(e.center),e.radius=.5*this.getSize(Vi).length()),e}intersect(e){return this.min.max(e.min),this.max.min(e.max),this.isEmpty()&&this.makeEmpty(),this}union(e){return this.min.min(e.min),this.max.max(e.max),this}applyMatrix4(e){return this.isEmpty()||(Rr[0].set(this.min.x,this.min.y,this.min.z).applyMatrix4(e),Rr[1].set(this.min.x,this.min.y,this.max.z).applyMatrix4(e),Rr[2].set(this.min.x,this.max.y,this.min.z).applyMatrix4(e),Rr[3].set(this.min.x,this.max.y,this.max.z).applyMatrix4(e),Rr[4].set(this.max.x,this.min.y,this.min.z).applyMatrix4(e),Rr[5].set(this.max.x,this.min.y,this.max.z).applyMatrix4(e),Rr[6].set(this.max.x,this.max.y,this.min.z).applyMatrix4(e),Rr[7].set(this.max.x,this.max.y,this.max.z).applyMatrix4(e),this.setFromPoints(Rr)),this}translate(e){return this.min.add(e),this.max.add(e),this}equals(e){return e.min.equals(this.min)&&e.max.equals(this.max)}toJSON(){return{min:this.min.toArray(),max:this.max.toArray()}}fromJSON(e){return this.min.fromArray(e.min),this.max.fromArray(e.max),this}},Rr=[new P,new P,new P,new P,new P,new P,new P,new P],Vi=new P,Yl=new wn,pa=new P,fa=new P,ma=new P,jr=new P,Xr=new P,xs=new P,Eo=new P,Zl=new P,Jl=new P,ys=new P;function Ou(r,e,t,n,i){for(let s=0,a=r.length-3;s<=a;s+=3){ys.fromArray(r,s);let o=i.x*Math.abs(ys.x)+i.y*Math.abs(ys.y)+i.z*Math.abs(ys.z),h=e.dot(ys),l=t.dot(ys),d=n.dot(ys);if(Math.max(-Math.max(h,l,d),Math.min(h,l,d))>o)return!1}return!0}var s_=Ug();function Ug(){let r=new ArrayBuffer(4),e=new Float32Array(r),t=new Uint32Array(r),n=new Uint32Array(512),i=new Uint32Array(512);for(let h=0;h<256;++h){let l=h-127;l<-27?(n[h]=0,n[256|h]=32768,i[h]=24,i[256|h]=24):l<-14?(n[h]=1024>>-l-14,n[256|h]=1024>>-l-14|32768,i[h]=-l-1,i[256|h]=-l-1):l<=15?(n[h]=l+15<<10,n[256|h]=l+15<<10|32768,i[h]=13,i[256|h]=13):l<128?(n[h]=31744,n[256|h]=64512,i[h]=24,i[256|h]=24):(n[h]=31744,n[256|h]=64512,i[h]=13,i[256|h]=13)}let s=new Uint32Array(2048),a=new Uint32Array(64),o=new Uint32Array(64);for(let h=1;h<1024;++h){let l=h<<13,d=0;for(;!(8388608&l);)l<<=1,d-=8388608;l&=-8388609,d+=947912704,s[h]=l|d}for(let h=1024;h<2048;++h)s[h]=939524096+(h-1024<<13);for(let h=1;h<31;++h)a[h]=h<<23;a[31]=1199570944,a[32]=2147483648;for(let h=33;h<63;++h)a[h]=2147483648+(h-32<<23);a[63]=3347054592;for(let h=1;h<64;++h)h!==32&&(o[h]=1024);return{floatView:e,uint32View:t,baseTable:n,shiftTable:i,mantissaTable:s,exponentTable:a,offsetTable:o}}var Rn=new P,Kl=new Fe,Ng=0,on=class{constructor(e,t,n=!1){if(Array.isArray(e))throw new TypeError("THREE.BufferAttribute: array should be a Typed Array.");this.isBufferAttribute=!0,Object.defineProperty(this,"id",{value:Ng++}),this.name="",this.array=e,this.itemSize=t,this.count=e!==void 0?e.length/t:0,this.normalized=n,this.usage=nd,this.updateRanges=[],this.gpuType=Fi,this.version=0}onUploadCallback(){}set needsUpdate(e){e===!0&&this.version++}setUsage(e){return this.usage=e,this}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}copy(e){return this.name=e.name,this.array=new e.array.constructor(e.array),this.itemSize=e.itemSize,this.count=e.count,this.normalized=e.normalized,this.usage=e.usage,this.gpuType=e.gpuType,this}copyAt(e,t,n){e*=this.itemSize,n*=t.itemSize;for(let i=0,s=this.itemSize;i<s;i++)this.array[e+i]=t.array[n+i];return this}copyArray(e){return this.array.set(e),this}applyMatrix3(e){if(this.itemSize===2)for(let t=0,n=this.count;t<n;t++)Kl.fromBufferAttribute(this,t),Kl.applyMatrix3(e),this.setXY(t,Kl.x,Kl.y);else if(this.itemSize===3)for(let t=0,n=this.count;t<n;t++)Rn.fromBufferAttribute(this,t),Rn.applyMatrix3(e),this.setXYZ(t,Rn.x,Rn.y,Rn.z);return this}applyMatrix4(e){for(let t=0,n=this.count;t<n;t++)Rn.fromBufferAttribute(this,t),Rn.applyMatrix4(e),this.setXYZ(t,Rn.x,Rn.y,Rn.z);return this}applyNormalMatrix(e){for(let t=0,n=this.count;t<n;t++)Rn.fromBufferAttribute(this,t),Rn.applyNormalMatrix(e),this.setXYZ(t,Rn.x,Rn.y,Rn.z);return this}transformDirection(e){for(let t=0,n=this.count;t<n;t++)Rn.fromBufferAttribute(this,t),Rn.transformDirection(e),this.setXYZ(t,Rn.x,Rn.y,Rn.z);return this}set(e,t=0){return this.array.set(e,t),this}getComponent(e,t){let n=this.array[e*this.itemSize+t];return this.normalized&&(n=ya(n,this.array)),n}setComponent(e,t,n){return this.normalized&&(n=ai(n,this.array)),this.array[e*this.itemSize+t]=n,this}getX(e){let t=this.array[e*this.itemSize];return this.normalized&&(t=ya(t,this.array)),t}setX(e,t){return this.normalized&&(t=ai(t,this.array)),this.array[e*this.itemSize]=t,this}getY(e){let t=this.array[e*this.itemSize+1];return this.normalized&&(t=ya(t,this.array)),t}setY(e,t){return this.normalized&&(t=ai(t,this.array)),this.array[e*this.itemSize+1]=t,this}getZ(e){let t=this.array[e*this.itemSize+2];return this.normalized&&(t=ya(t,this.array)),t}setZ(e,t){return this.normalized&&(t=ai(t,this.array)),this.array[e*this.itemSize+2]=t,this}getW(e){let t=this.array[e*this.itemSize+3];return this.normalized&&(t=ya(t,this.array)),t}setW(e,t){return this.normalized&&(t=ai(t,this.array)),this.array[e*this.itemSize+3]=t,this}setXY(e,t,n){return e*=this.itemSize,this.normalized&&(t=ai(t,this.array),n=ai(n,this.array)),this.array[e+0]=t,this.array[e+1]=n,this}setXYZ(e,t,n,i){return e*=this.itemSize,this.normalized&&(t=ai(t,this.array),n=ai(n,this.array),i=ai(i,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this}setXYZW(e,t,n,i,s){return e*=this.itemSize,this.normalized&&(t=ai(t,this.array),n=ai(n,this.array),i=ai(i,this.array),s=ai(s,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this.array[e+3]=s,this}onUpload(e){return this.onUploadCallback=e,this}clone(){return new this.constructor(this.array,this.itemSize).copy(this)}toJSON(){let e={itemSize:this.itemSize,type:this.array.constructor.name,array:Array.from(this.array),normalized:this.normalized};return this.name!==""&&(e.name=this.name),this.usage!==nd&&(e.usage=this.usage),e}};var zo=class extends on{constructor(e,t,n){super(new Uint16Array(e),t,n)}};var ko=class extends on{constructor(e,t,n){super(new Uint32Array(e),t,n)}};var it=class extends on{constructor(e,t,n){super(new Float32Array(e),t,n)}},Fg=new wn,To=new P,Bu=new P,Ni=class{constructor(e=new P,t=-1){this.isSphere=!0,this.center=e,this.radius=t}set(e,t){return this.center.copy(e),this.radius=t,this}setFromPoints(e,t){let n=this.center;t!==void 0?n.copy(t):Fg.setFromPoints(e).getCenter(n);let i=0;for(let s=0,a=e.length;s<a;s++)i=Math.max(i,n.distanceToSquared(e[s]));return this.radius=Math.sqrt(i),this}copy(e){return this.center.copy(e.center),this.radius=e.radius,this}isEmpty(){return this.radius<0}makeEmpty(){return this.center.set(0,0,0),this.radius=-1,this}containsPoint(e){return e.distanceToSquared(this.center)<=this.radius*this.radius}distanceToPoint(e){return e.distanceTo(this.center)-this.radius}intersectsSphere(e){let t=this.radius+e.radius;return e.center.distanceToSquared(this.center)<=t*t}intersectsBox(e){return e.intersectsSphere(this)}intersectsPlane(e){return Math.abs(e.distanceToPoint(this.center))<=this.radius}clampPoint(e,t){let n=this.center.distanceToSquared(e);return t.copy(e),n>this.radius*this.radius&&(t.sub(this.center).normalize(),t.multiplyScalar(this.radius).add(this.center)),t}getBoundingBox(e){return this.isEmpty()?(e.makeEmpty(),e):(e.set(this.center,this.center),e.expandByScalar(this.radius),e)}applyMatrix4(e){return this.center.applyMatrix4(e),this.radius=this.radius*e.getMaxScaleOnAxis(),this}translate(e){return this.center.add(e),this}expandByPoint(e){if(this.isEmpty())return this.center.copy(e),this.radius=0,this;To.subVectors(e,this.center);let t=To.lengthSq();if(t>this.radius*this.radius){let n=Math.sqrt(t),i=.5*(n-this.radius);this.center.addScaledVector(To,i/n),this.radius+=i}return this}union(e){return e.isEmpty()?this:this.isEmpty()?(this.copy(e),this):(this.center.equals(e.center)===!0?this.radius=Math.max(this.radius,e.radius):(Bu.subVectors(e.center,this.center).setLength(e.radius),this.expandByPoint(To.copy(e.center).add(Bu)),this.expandByPoint(To.copy(e.center).sub(Bu))),this)}equals(e){return e.center.equals(this.center)&&e.radius===this.radius}clone(){return new this.constructor().copy(this)}toJSON(){return{radius:this.radius,center:this.center.toArray()}}fromJSON(e){return this.radius=e.radius,this.center.fromArray(e.center),this}},Og=0,Ui=new ct,zu=new Tn,ga=new P,Mi=new wn,wo=new wn,On=new P,Nt=class r extends rr{constructor(){super(),this.isBufferGeometry=!0,Object.defineProperty(this,"id",{value:Og++}),this.uuid=zs(),this.name="",this.type="BufferGeometry",this.index=null,this.indirect=null,this.indirectOffset=0,this.attributes={},this.morphAttributes={},this.morphTargetsRelative=!1,this.groups=[],this.boundingBox=null,this.boundingSphere=null,this.drawRange={start:0,count:1/0},this.userData={}}getIndex(){return this.index}setIndex(e){return Array.isArray(e)?this.index=new(function(t){for(let n=t.length-1;n>=0;--n)if(t[n]>=65535)return!0;return!1}(e)?ko:zo)(e,1):this.index=e,this}setIndirect(e,t=0){return this.indirect=e,this.indirectOffset=t,this}getIndirect(){return this.indirect}getAttribute(e){return this.attributes[e]}setAttribute(e,t){return this.attributes[e]=t,this}deleteAttribute(e){return delete this.attributes[e],this}hasAttribute(e){return this.attributes[e]!==void 0}addGroup(e,t,n=0){this.groups.push({start:e,count:t,materialIndex:n})}clearGroups(){this.groups=[]}setDrawRange(e,t){this.drawRange.start=e,this.drawRange.count=t}applyMatrix4(e){let t=this.attributes.position;t!==void 0&&(t.applyMatrix4(e),t.needsUpdate=!0);let n=this.attributes.normal;if(n!==void 0){let s=new Dt().getNormalMatrix(e);n.applyNormalMatrix(s),n.needsUpdate=!0}let i=this.attributes.tangent;return i!==void 0&&(i.transformDirection(e),i.needsUpdate=!0),this.boundingBox!==null&&this.computeBoundingBox(),this.boundingSphere!==null&&this.computeBoundingSphere(),this}applyQuaternion(e){return Ui.makeRotationFromQuaternion(e),this.applyMatrix4(Ui),this}rotateX(e){return Ui.makeRotationX(e),this.applyMatrix4(Ui),this}rotateY(e){return Ui.makeRotationY(e),this.applyMatrix4(Ui),this}rotateZ(e){return Ui.makeRotationZ(e),this.applyMatrix4(Ui),this}translate(e,t,n){return Ui.makeTranslation(e,t,n),this.applyMatrix4(Ui),this}scale(e,t,n){return Ui.makeScale(e,t,n),this.applyMatrix4(Ui),this}lookAt(e){return zu.lookAt(e),zu.updateMatrix(),this.applyMatrix4(zu.matrix),this}center(){return this.computeBoundingBox(),this.boundingBox.getCenter(ga).negate(),this.translate(ga.x,ga.y,ga.z),this}setFromPoints(e){let t=this.getAttribute("position");if(t===void 0){let n=[];for(let i=0,s=e.length;i<s;i++){let a=e[i];n.push(a.x,a.y,a.z||0)}this.setAttribute("position",new it(n,3))}else{let n=Math.min(e.length,t.count);for(let i=0;i<n;i++){let s=e[i];t.setXYZ(i,s.x,s.y,s.z||0)}e.length>t.count&&_t("BufferGeometry: Buffer size too small for points data. Use .dispose() and create a new geometry."),t.needsUpdate=!0}return this}computeBoundingBox(){this.boundingBox===null&&(this.boundingBox=new wn);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return bt("BufferGeometry.computeBoundingBox(): GLBufferAttribute requires a manual bounding box.",this),void this.boundingBox.set(new P(-1/0,-1/0,-1/0),new P(1/0,1/0,1/0));if(e!==void 0){if(this.boundingBox.setFromBufferAttribute(e),t)for(let n=0,i=t.length;n<i;n++){let s=t[n];Mi.setFromBufferAttribute(s),this.morphTargetsRelative?(On.addVectors(this.boundingBox.min,Mi.min),this.boundingBox.expandByPoint(On),On.addVectors(this.boundingBox.max,Mi.max),this.boundingBox.expandByPoint(On)):(this.boundingBox.expandByPoint(Mi.min),this.boundingBox.expandByPoint(Mi.max))}}else this.boundingBox.makeEmpty();(isNaN(this.boundingBox.min.x)||isNaN(this.boundingBox.min.y)||isNaN(this.boundingBox.min.z))&&bt('BufferGeometry.computeBoundingBox(): Computed min/max have NaN values. The "position" attribute is likely to have NaN values.',this)}computeBoundingSphere(){this.boundingSphere===null&&(this.boundingSphere=new Ni);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return bt("BufferGeometry.computeBoundingSphere(): GLBufferAttribute requires a manual bounding sphere.",this),void this.boundingSphere.set(new P,1/0);if(e){let n=this.boundingSphere.center;if(Mi.setFromBufferAttribute(e),t)for(let s=0,a=t.length;s<a;s++){let o=t[s];wo.setFromBufferAttribute(o),this.morphTargetsRelative?(On.addVectors(Mi.min,wo.min),Mi.expandByPoint(On),On.addVectors(Mi.max,wo.max),Mi.expandByPoint(On)):(Mi.expandByPoint(wo.min),Mi.expandByPoint(wo.max))}Mi.getCenter(n);let i=0;for(let s=0,a=e.count;s<a;s++)On.fromBufferAttribute(e,s),i=Math.max(i,n.distanceToSquared(On));if(t)for(let s=0,a=t.length;s<a;s++){let o=t[s],h=this.morphTargetsRelative;for(let l=0,d=o.count;l<d;l++)On.fromBufferAttribute(o,l),h&&(ga.fromBufferAttribute(e,l),On.add(ga)),i=Math.max(i,n.distanceToSquared(On))}this.boundingSphere.radius=Math.sqrt(i),isNaN(this.boundingSphere.radius)&&bt('BufferGeometry.computeBoundingSphere(): Computed radius is NaN. The "position" attribute is likely to have NaN values.',this)}}computeTangents(){let e=this.index,t=this.attributes;if(e===null||t.position===void 0||t.normal===void 0||t.uv===void 0)return void bt("BufferGeometry: .computeTangents() failed. Missing required attributes (index, position, normal or uv)");let n=t.position,i=t.normal,s=t.uv;this.hasAttribute("tangent")===!1&&this.setAttribute("tangent",new on(new Float32Array(4*n.count),4));let a=this.getAttribute("tangent"),o=[],h=[];for(let H=0;H<n.count;H++)o[H]=new P,h[H]=new P;let l=new P,d=new P,f=new P,_=new Fe,v=new Fe,M=new Fe,x=new P,u=new P;function m(H,U,q){l.fromBufferAttribute(n,H),d.fromBufferAttribute(n,U),f.fromBufferAttribute(n,q),_.fromBufferAttribute(s,H),v.fromBufferAttribute(s,U),M.fromBufferAttribute(s,q),d.sub(l),f.sub(l),v.sub(_),M.sub(_);let se=1/(v.x*M.y-M.x*v.y);isFinite(se)&&(x.copy(d).multiplyScalar(M.y).addScaledVector(f,-v.y).multiplyScalar(se),u.copy(f).multiplyScalar(v.x).addScaledVector(d,-M.x).multiplyScalar(se),o[H].add(x),o[U].add(x),o[q].add(x),h[H].add(u),h[U].add(u),h[q].add(u))}let g=this.groups;g.length===0&&(g=[{start:0,count:e.count}]);for(let H=0,U=g.length;H<U;++H){let q=g[H],se=q.start;for(let te=se,Q=se+q.count;te<Q;te+=3)m(e.getX(te+0),e.getX(te+1),e.getX(te+2))}let S=new P,T=new P,A=new P,R=new P;function O(H){A.fromBufferAttribute(i,H),R.copy(A);let U=o[H];S.copy(U),S.sub(A.multiplyScalar(A.dot(U))).normalize(),T.crossVectors(R,U);let q=T.dot(h[H])<0?-1:1;a.setXYZW(H,S.x,S.y,S.z,q)}for(let H=0,U=g.length;H<U;++H){let q=g[H],se=q.start;for(let te=se,Q=se+q.count;te<Q;te+=3)O(e.getX(te+0)),O(e.getX(te+1)),O(e.getX(te+2))}}computeVertexNormals(){let e=this.index,t=this.getAttribute("position");if(t!==void 0){let n=this.getAttribute("normal");if(n===void 0)n=new on(new Float32Array(3*t.count),3),this.setAttribute("normal",n);else for(let _=0,v=n.count;_<v;_++)n.setXYZ(_,0,0,0);let i=new P,s=new P,a=new P,o=new P,h=new P,l=new P,d=new P,f=new P;if(e)for(let _=0,v=e.count;_<v;_+=3){let M=e.getX(_+0),x=e.getX(_+1),u=e.getX(_+2);i.fromBufferAttribute(t,M),s.fromBufferAttribute(t,x),a.fromBufferAttribute(t,u),d.subVectors(a,s),f.subVectors(i,s),d.cross(f),o.fromBufferAttribute(n,M),h.fromBufferAttribute(n,x),l.fromBufferAttribute(n,u),o.add(d),h.add(d),l.add(d),n.setXYZ(M,o.x,o.y,o.z),n.setXYZ(x,h.x,h.y,h.z),n.setXYZ(u,l.x,l.y,l.z)}else for(let _=0,v=t.count;_<v;_+=3)i.fromBufferAttribute(t,_+0),s.fromBufferAttribute(t,_+1),a.fromBufferAttribute(t,_+2),d.subVectors(a,s),f.subVectors(i,s),d.cross(f),n.setXYZ(_+0,d.x,d.y,d.z),n.setXYZ(_+1,d.x,d.y,d.z),n.setXYZ(_+2,d.x,d.y,d.z);this.normalizeNormals(),n.needsUpdate=!0}}normalizeNormals(){let e=this.attributes.normal;for(let t=0,n=e.count;t<n;t++)On.fromBufferAttribute(e,t),On.normalize(),e.setXYZ(t,On.x,On.y,On.z)}toNonIndexed(){function e(o,h){let l=o.array,d=o.itemSize,f=o.normalized,_=new l.constructor(h.length*d),v=0,M=0;for(let x=0,u=h.length;x<u;x++){v=o.isInterleavedBufferAttribute?h[x]*o.data.stride+o.offset:h[x]*d;for(let m=0;m<d;m++)_[M++]=l[v++]}return new on(_,d,f)}if(this.index===null)return _t("BufferGeometry.toNonIndexed(): BufferGeometry is already non-indexed."),this;let t=new r,n=this.index.array,i=this.attributes;for(let o in i){let h=e(i[o],n);t.setAttribute(o,h)}let s=this.morphAttributes;for(let o in s){let h=[],l=s[o];for(let d=0,f=l.length;d<f;d++){let _=e(l[d],n);h.push(_)}t.morphAttributes[o]=h}t.morphTargetsRelative=this.morphTargetsRelative;let a=this.groups;for(let o=0,h=a.length;o<h;o++){let l=a[o];t.addGroup(l.start,l.count,l.materialIndex)}return t}toJSON(){let e={metadata:{version:4.7,type:"BufferGeometry",generator:"BufferGeometry.toJSON"}};if(e.uuid=this.uuid,e.type=this.type,this.name!==""&&(e.name=this.name),Object.keys(this.userData).length>0&&(e.userData=this.userData),this.parameters!==void 0){let h=this.parameters;for(let l in h)h[l]!==void 0&&(e[l]=h[l]);return e}e.data={attributes:{}};let t=this.index;t!==null&&(e.data.index={type:t.array.constructor.name,array:Array.prototype.slice.call(t.array)});let n=this.attributes;for(let h in n){let l=n[h];e.data.attributes[h]=l.toJSON(e.data)}let i={},s=!1;for(let h in this.morphAttributes){let l=this.morphAttributes[h],d=[];for(let f=0,_=l.length;f<_;f++){let v=l[f];d.push(v.toJSON(e.data))}d.length>0&&(i[h]=d,s=!0)}s&&(e.data.morphAttributes=i,e.data.morphTargetsRelative=this.morphTargetsRelative);let a=this.groups;a.length>0&&(e.data.groups=JSON.parse(JSON.stringify(a)));let o=this.boundingSphere;return o!==null&&(e.data.boundingSphere=o.toJSON()),e}clone(){return new this.constructor().copy(this)}copy(e){this.index=null,this.attributes={},this.morphAttributes={},this.groups=[],this.boundingBox=null,this.boundingSphere=null;let t={};this.name=e.name;let n=e.index;n!==null&&this.setIndex(n.clone());let i=e.attributes;for(let l in i){let d=i[l];this.setAttribute(l,d.clone(t))}let s=e.morphAttributes;for(let l in s){let d=[],f=s[l];for(let _=0,v=f.length;_<v;_++)d.push(f[_].clone(t));this.morphAttributes[l]=d}this.morphTargetsRelative=e.morphTargetsRelative;let a=e.groups;for(let l=0,d=a.length;l<d;l++){let f=a[l];this.addGroup(f.start,f.count,f.materialIndex)}let o=e.boundingBox;o!==null&&(this.boundingBox=o.clone());let h=e.boundingSphere;return h!==null&&(this.boundingSphere=h.clone()),this.drawRange.start=e.drawRange.start,this.drawRange.count=e.drawRange.count,this.userData=e.userData,this}dispose(){this.dispatchEvent({type:"dispose"})}};var a_=new P;var Bg=0,ji=class extends rr{constructor(){super(),this.isMaterial=!0,Object.defineProperty(this,"id",{value:Bg++}),this.uuid=zs(),this.name="",this.type="Material",this.blending=1,this.side=0,this.vertexColors=!1,this.opacity=1,this.transparent=!1,this.alphaHash=!1,this.blendSrc=204,this.blendDst=205,this.blendEquation=100,this.blendSrcAlpha=null,this.blendDstAlpha=null,this.blendEquationAlpha=null,this.blendColor=new Je(0,0,0),this.blendAlpha=0,this.depthFunc=3,this.depthTest=!0,this.depthWrite=!0,this.stencilWriteMask=255,this.stencilFunc=519,this.stencilRef=0,this.stencilFuncMask=255,this.stencilFail=Ss,this.stencilZFail=Ss,this.stencilZPass=Ss,this.stencilWrite=!1,this.clippingPlanes=null,this.clipIntersection=!1,this.clipShadows=!1,this.shadowSide=null,this.colorWrite=!0,this.precision=null,this.polygonOffset=!1,this.polygonOffsetFactor=0,this.polygonOffsetUnits=0,this.dithering=!1,this.alphaToCoverage=!1,this.premultipliedAlpha=!1,this.forceSinglePass=!1,this.allowOverride=!0,this.visible=!0,this.toneMapped=!0,this.userData={},this.version=0,this._alphaTest=0}get alphaTest(){return this._alphaTest}set alphaTest(e){this._alphaTest>0!=e>0&&this.version++,this._alphaTest=e}onBeforeRender(){}onBeforeCompile(){}customProgramCacheKey(){return this.onBeforeCompile.toString()}setValues(e){if(e!==void 0)for(let t in e){let n=e[t];if(n===void 0){_t(`Material: parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&i.isColor?i.set(n):i&&i.isVector3&&n&&n.isVector3?i.copy(n):this[t]=n:_t(`Material: '${t}' is not a property of THREE.${this.type}.`)}}toJSON(e){let t=e===void 0||typeof e=="string";t&&(e={textures:{},images:{}});let n={metadata:{version:4.7,type:"Material",generator:"Material.toJSON"}};function i(s){let a=[];for(let o in s){let h=s[o];delete h.metadata,a.push(h)}return a}if(n.uuid=this.uuid,n.type=this.type,this.name!==""&&(n.name=this.name),this.color&&this.color.isColor&&(n.color=this.color.getHex()),this.roughness!==void 0&&(n.roughness=this.roughness),this.metalness!==void 0&&(n.metalness=this.metalness),this.sheen!==void 0&&(n.sheen=this.sheen),this.sheenColor&&this.sheenColor.isColor&&(n.sheenColor=this.sheenColor.getHex()),this.sheenRoughness!==void 0&&(n.sheenRoughness=this.sheenRoughness),this.emissive&&this.emissive.isColor&&(n.emissive=this.emissive.getHex()),this.emissiveIntensity!==void 0&&this.emissiveIntensity!==1&&(n.emissiveIntensity=this.emissiveIntensity),this.specular&&this.specular.isColor&&(n.specular=this.specular.getHex()),this.specularIntensity!==void 0&&(n.specularIntensity=this.specularIntensity),this.specularColor&&this.specularColor.isColor&&(n.specularColor=this.specularColor.getHex()),this.shininess!==void 0&&(n.shininess=this.shininess),this.clearcoat!==void 0&&(n.clearcoat=this.clearcoat),this.clearcoatRoughness!==void 0&&(n.clearcoatRoughness=this.clearcoatRoughness),this.clearcoatMap&&this.clearcoatMap.isTexture&&(n.clearcoatMap=this.clearcoatMap.toJSON(e).uuid),this.clearcoatRoughnessMap&&this.clearcoatRoughnessMap.isTexture&&(n.clearcoatRoughnessMap=this.clearcoatRoughnessMap.toJSON(e).uuid),this.clearcoatNormalMap&&this.clearcoatNormalMap.isTexture&&(n.clearcoatNormalMap=this.clearcoatNormalMap.toJSON(e).uuid,n.clearcoatNormalScale=this.clearcoatNormalScale.toArray()),this.sheenColorMap&&this.sheenColorMap.isTexture&&(n.sheenColorMap=this.sheenColorMap.toJSON(e).uuid),this.sheenRoughnessMap&&this.sheenRoughnessMap.isTexture&&(n.sheenRoughnessMap=this.sheenRoughnessMap.toJSON(e).uuid),this.dispersion!==void 0&&(n.dispersion=this.dispersion),this.iridescence!==void 0&&(n.iridescence=this.iridescence),this.iridescenceIOR!==void 0&&(n.iridescenceIOR=this.iridescenceIOR),this.iridescenceThicknessRange!==void 0&&(n.iridescenceThicknessRange=this.iridescenceThicknessRange),this.iridescenceMap&&this.iridescenceMap.isTexture&&(n.iridescenceMap=this.iridescenceMap.toJSON(e).uuid),this.iridescenceThicknessMap&&this.iridescenceThicknessMap.isTexture&&(n.iridescenceThicknessMap=this.iridescenceThicknessMap.toJSON(e).uuid),this.anisotropy!==void 0&&(n.anisotropy=this.anisotropy),this.anisotropyRotation!==void 0&&(n.anisotropyRotation=this.anisotropyRotation),this.anisotropyMap&&this.anisotropyMap.isTexture&&(n.anisotropyMap=this.anisotropyMap.toJSON(e).uuid),this.map&&this.map.isTexture&&(n.map=this.map.toJSON(e).uuid),this.matcap&&this.matcap.isTexture&&(n.matcap=this.matcap.toJSON(e).uuid),this.alphaMap&&this.alphaMap.isTexture&&(n.alphaMap=this.alphaMap.toJSON(e).uuid),this.lightMap&&this.lightMap.isTexture&&(n.lightMap=this.lightMap.toJSON(e).uuid,n.lightMapIntensity=this.lightMapIntensity),this.aoMap&&this.aoMap.isTexture&&(n.aoMap=this.aoMap.toJSON(e).uuid,n.aoMapIntensity=this.aoMapIntensity),this.bumpMap&&this.bumpMap.isTexture&&(n.bumpMap=this.bumpMap.toJSON(e).uuid,n.bumpScale=this.bumpScale),this.normalMap&&this.normalMap.isTexture&&(n.normalMap=this.normalMap.toJSON(e).uuid,n.normalMapType=this.normalMapType,n.normalScale=this.normalScale.toArray()),this.displacementMap&&this.displacementMap.isTexture&&(n.displacementMap=this.displacementMap.toJSON(e).uuid,n.displacementScale=this.displacementScale,n.displacementBias=this.displacementBias),this.roughnessMap&&this.roughnessMap.isTexture&&(n.roughnessMap=this.roughnessMap.toJSON(e).uuid),this.metalnessMap&&this.metalnessMap.isTexture&&(n.metalnessMap=this.metalnessMap.toJSON(e).uuid),this.emissiveMap&&this.emissiveMap.isTexture&&(n.emissiveMap=this.emissiveMap.toJSON(e).uuid),this.specularMap&&this.specularMap.isTexture&&(n.specularMap=this.specularMap.toJSON(e).uuid),this.specularIntensityMap&&this.specularIntensityMap.isTexture&&(n.specularIntensityMap=this.specularIntensityMap.toJSON(e).uuid),this.specularColorMap&&this.specularColorMap.isTexture&&(n.specularColorMap=this.specularColorMap.toJSON(e).uuid),this.envMap&&this.envMap.isTexture&&(n.envMap=this.envMap.toJSON(e).uuid,this.combine!==void 0&&(n.combine=this.combine)),this.envMapRotation!==void 0&&(n.envMapRotation=this.envMapRotation.toArray()),this.envMapIntensity!==void 0&&(n.envMapIntensity=this.envMapIntensity),this.reflectivity!==void 0&&(n.reflectivity=this.reflectivity),this.refractionRatio!==void 0&&(n.refractionRatio=this.refractionRatio),this.gradientMap&&this.gradientMap.isTexture&&(n.gradientMap=this.gradientMap.toJSON(e).uuid),this.transmission!==void 0&&(n.transmission=this.transmission),this.transmissionMap&&this.transmissionMap.isTexture&&(n.transmissionMap=this.transmissionMap.toJSON(e).uuid),this.thickness!==void 0&&(n.thickness=this.thickness),this.thicknessMap&&this.thicknessMap.isTexture&&(n.thicknessMap=this.thicknessMap.toJSON(e).uuid),this.attenuationDistance!==void 0&&this.attenuationDistance!==1/0&&(n.attenuationDistance=this.attenuationDistance),this.attenuationColor!==void 0&&(n.attenuationColor=this.attenuationColor.getHex()),this.size!==void 0&&(n.size=this.size),this.shadowSide!==null&&(n.shadowSide=this.shadowSide),this.sizeAttenuation!==void 0&&(n.sizeAttenuation=this.sizeAttenuation),this.blending!==1&&(n.blending=this.blending),this.side!==0&&(n.side=this.side),this.vertexColors===!0&&(n.vertexColors=!0),this.opacity<1&&(n.opacity=this.opacity),this.transparent===!0&&(n.transparent=!0),this.blendSrc!==204&&(n.blendSrc=this.blendSrc),this.blendDst!==205&&(n.blendDst=this.blendDst),this.blendEquation!==100&&(n.blendEquation=this.blendEquation),this.blendSrcAlpha!==null&&(n.blendSrcAlpha=this.blendSrcAlpha),this.blendDstAlpha!==null&&(n.blendDstAlpha=this.blendDstAlpha),this.blendEquationAlpha!==null&&(n.blendEquationAlpha=this.blendEquationAlpha),this.blendColor&&this.blendColor.isColor&&(n.blendColor=this.blendColor.getHex()),this.blendAlpha!==0&&(n.blendAlpha=this.blendAlpha),this.depthFunc!==3&&(n.depthFunc=this.depthFunc),this.depthTest===!1&&(n.depthTest=this.depthTest),this.depthWrite===!1&&(n.depthWrite=this.depthWrite),this.colorWrite===!1&&(n.colorWrite=this.colorWrite),this.stencilWriteMask!==255&&(n.stencilWriteMask=this.stencilWriteMask),this.stencilFunc!==519&&(n.stencilFunc=this.stencilFunc),this.stencilRef!==0&&(n.stencilRef=this.stencilRef),this.stencilFuncMask!==255&&(n.stencilFuncMask=this.stencilFuncMask),this.stencilFail!==Ss&&(n.stencilFail=this.stencilFail),this.stencilZFail!==Ss&&(n.stencilZFail=this.stencilZFail),this.stencilZPass!==Ss&&(n.stencilZPass=this.stencilZPass),this.stencilWrite===!0&&(n.stencilWrite=this.stencilWrite),this.rotation!==void 0&&this.rotation!==0&&(n.rotation=this.rotation),this.polygonOffset===!0&&(n.polygonOffset=!0),this.polygonOffsetFactor!==0&&(n.polygonOffsetFactor=this.polygonOffsetFactor),this.polygonOffsetUnits!==0&&(n.polygonOffsetUnits=this.polygonOffsetUnits),this.linewidth!==void 0&&this.linewidth!==1&&(n.linewidth=this.linewidth),this.dashSize!==void 0&&(n.dashSize=this.dashSize),this.gapSize!==void 0&&(n.gapSize=this.gapSize),this.scale!==void 0&&(n.scale=this.scale),this.dithering===!0&&(n.dithering=!0),this.alphaTest>0&&(n.alphaTest=this.alphaTest),this.alphaHash===!0&&(n.alphaHash=!0),this.alphaToCoverage===!0&&(n.alphaToCoverage=!0),this.premultipliedAlpha===!0&&(n.premultipliedAlpha=!0),this.forceSinglePass===!0&&(n.forceSinglePass=!0),this.allowOverride===!1&&(n.allowOverride=!1),this.wireframe===!0&&(n.wireframe=!0),this.wireframeLinewidth>1&&(n.wireframeLinewidth=this.wireframeLinewidth),this.wireframeLinecap!=="round"&&(n.wireframeLinecap=this.wireframeLinecap),this.wireframeLinejoin!=="round"&&(n.wireframeLinejoin=this.wireframeLinejoin),this.flatShading===!0&&(n.flatShading=!0),this.visible===!1&&(n.visible=!1),this.toneMapped===!1&&(n.toneMapped=!1),this.fog===!1&&(n.fog=!1),Object.keys(this.userData).length>0&&(n.userData=this.userData),t){let s=i(e.textures),a=i(e.images);s.length>0&&(n.textures=s),a.length>0&&(n.images=a)}return n}clone(){return new this.constructor().copy(this)}copy(e){this.name=e.name,this.blending=e.blending,this.side=e.side,this.vertexColors=e.vertexColors,this.opacity=e.opacity,this.transparent=e.transparent,this.blendSrc=e.blendSrc,this.blendDst=e.blendDst,this.blendEquation=e.blendEquation,this.blendSrcAlpha=e.blendSrcAlpha,this.blendDstAlpha=e.blendDstAlpha,this.blendEquationAlpha=e.blendEquationAlpha,this.blendColor.copy(e.blendColor),this.blendAlpha=e.blendAlpha,this.depthFunc=e.depthFunc,this.depthTest=e.depthTest,this.depthWrite=e.depthWrite,this.stencilWriteMask=e.stencilWriteMask,this.stencilFunc=e.stencilFunc,this.stencilRef=e.stencilRef,this.stencilFuncMask=e.stencilFuncMask,this.stencilFail=e.stencilFail,this.stencilZFail=e.stencilZFail,this.stencilZPass=e.stencilZPass,this.stencilWrite=e.stencilWrite;let t=e.clippingPlanes,n=null;if(t!==null){let i=t.length;n=new Array(i);for(let s=0;s!==i;++s)n[s]=t[s].clone()}return this.clippingPlanes=n,this.clipIntersection=e.clipIntersection,this.clipShadows=e.clipShadows,this.shadowSide=e.shadowSide,this.colorWrite=e.colorWrite,this.precision=e.precision,this.polygonOffset=e.polygonOffset,this.polygonOffsetFactor=e.polygonOffsetFactor,this.polygonOffsetUnits=e.polygonOffsetUnits,this.dithering=e.dithering,this.alphaTest=e.alphaTest,this.alphaHash=e.alphaHash,this.alphaToCoverage=e.alphaToCoverage,this.premultipliedAlpha=e.premultipliedAlpha,this.forceSinglePass=e.forceSinglePass,this.allowOverride=e.allowOverride,this.visible=e.visible,this.toneMapped=e.toneMapped,this.userData=JSON.parse(JSON.stringify(e.userData)),this}dispose(){this.dispatchEvent({type:"dispose"})}set needsUpdate(e){e===!0&&this.version++}};var o_=new P,l_=new P,c_=new P,h_=new Fe,u_=new Fe,d_=new ct,p_=new P,f_=new P,m_=new P,g_=new Fe,v_=new Fe,__=new Fe;var x_=new P,y_=new P;var Cr=new P,ku=new P,$l=new P,qr=new P,Hu=new P,Ql=new P,Gu=new P,sr=class{constructor(e=new P,t=new P(0,0,-1)){this.origin=e,this.direction=t}set(e,t){return this.origin.copy(e),this.direction.copy(t),this}copy(e){return this.origin.copy(e.origin),this.direction.copy(e.direction),this}at(e,t){return t.copy(this.origin).addScaledVector(this.direction,e)}lookAt(e){return this.direction.copy(e).sub(this.origin).normalize(),this}recast(e){return this.origin.copy(this.at(e,Cr)),this}closestPointToPoint(e,t){t.subVectors(e,this.origin);let n=t.dot(this.direction);return n<0?t.copy(this.origin):t.copy(this.origin).addScaledVector(this.direction,n)}distanceToPoint(e){return Math.sqrt(this.distanceSqToPoint(e))}distanceSqToPoint(e){let t=Cr.subVectors(e,this.origin).dot(this.direction);return t<0?this.origin.distanceToSquared(e):(Cr.copy(this.origin).addScaledVector(this.direction,t),Cr.distanceToSquared(e))}distanceSqToSegment(e,t,n,i){ku.copy(e).add(t).multiplyScalar(.5),$l.copy(t).sub(e).normalize(),qr.copy(this.origin).sub(ku);let s=.5*e.distanceTo(t),a=-this.direction.dot($l),o=qr.dot(this.direction),h=-qr.dot($l),l=qr.lengthSq(),d=Math.abs(1-a*a),f,_,v,M;if(d>0)if(f=a*h-o,_=a*o-h,M=s*d,f>=0)if(_>=-M)if(_<=M){let x=1/d;f*=x,_*=x,v=f*(f+a*_+2*o)+_*(a*f+_+2*h)+l}else _=s,f=Math.max(0,-(a*_+o)),v=-f*f+_*(_+2*h)+l;else _=-s,f=Math.max(0,-(a*_+o)),v=-f*f+_*(_+2*h)+l;else _<=-M?(f=Math.max(0,-(-a*s+o)),_=f>0?-s:Math.min(Math.max(-s,-h),s),v=-f*f+_*(_+2*h)+l):_<=M?(f=0,_=Math.min(Math.max(-s,-h),s),v=_*(_+2*h)+l):(f=Math.max(0,-(a*s+o)),_=f>0?s:Math.min(Math.max(-s,-h),s),v=-f*f+_*(_+2*h)+l);else _=a>0?-s:s,f=Math.max(0,-(a*_+o)),v=-f*f+_*(_+2*h)+l;return n&&n.copy(this.origin).addScaledVector(this.direction,f),i&&i.copy(ku).addScaledVector($l,_),v}intersectSphere(e,t){Cr.subVectors(e.center,this.origin);let n=Cr.dot(this.direction),i=Cr.dot(Cr)-n*n,s=e.radius*e.radius;if(i>s)return null;let a=Math.sqrt(s-i),o=n-a,h=n+a;return h<0?null:o<0?this.at(h,t):this.at(o,t)}intersectsSphere(e){return!(e.radius<0)&&this.distanceSqToPoint(e.center)<=e.radius*e.radius}distanceToPlane(e){let t=e.normal.dot(this.direction);if(t===0)return e.distanceToPoint(this.origin)===0?0:null;let n=-(this.origin.dot(e.normal)+e.constant)/t;return n>=0?n:null}intersectPlane(e,t){let n=this.distanceToPlane(e);return n===null?null:this.at(n,t)}intersectsPlane(e){let t=e.distanceToPoint(this.origin);return t===0?!0:e.normal.dot(this.direction)*t<0}intersectBox(e,t){let n,i,s,a,o,h,l=1/this.direction.x,d=1/this.direction.y,f=1/this.direction.z,_=this.origin;return l>=0?(n=(e.min.x-_.x)*l,i=(e.max.x-_.x)*l):(n=(e.max.x-_.x)*l,i=(e.min.x-_.x)*l),d>=0?(s=(e.min.y-_.y)*d,a=(e.max.y-_.y)*d):(s=(e.max.y-_.y)*d,a=(e.min.y-_.y)*d),n>a||s>i?null:((s>n||isNaN(n))&&(n=s),(a<i||isNaN(i))&&(i=a),f>=0?(o=(e.min.z-_.z)*f,h=(e.max.z-_.z)*f):(o=(e.max.z-_.z)*f,h=(e.min.z-_.z)*f),n>h||o>i?null:((o>n||n!=n)&&(n=o),(h<i||i!=i)&&(i=h),i<0?null:this.at(n>=0?n:i,t)))}intersectsBox(e){return this.intersectBox(e,Cr)!==null}intersectTriangle(e,t,n,i,s){Hu.subVectors(t,e),Ql.subVectors(n,e),Gu.crossVectors(Hu,Ql);let a,o=this.direction.dot(Gu);if(o>0){if(i)return null;a=1}else{if(!(o<0))return null;a=-1,o=-o}qr.subVectors(this.origin,e);let h=a*this.direction.dot(Ql.crossVectors(qr,Ql));if(h<0)return null;let l=a*this.direction.dot(Hu.cross(qr));if(l<0||h+l>o)return null;let d=-a*qr.dot(Gu);return d<0?null:this.at(d/o,s)}applyMatrix4(e){return this.origin.applyMatrix4(e),this.direction.transformDirection(e),this}equals(e){return e.origin.equals(this.origin)&&e.direction.equals(this.direction)}clone(){return new this.constructor().copy(this)}},An=class extends ji{constructor(e){super(),this.isMeshBasicMaterial=!0,this.type="MeshBasicMaterial",this.color=new Je(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new zn,this.combine=0,this.reflectivity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.fog=e.fog,this}},Hf=new ct,Ms=new sr,ec=new Ni,Gf=new P,tc=new P,nc=new P,ic=new P,Vu=new P,rc=new P,Vf=new P,sc=new P,Ht=class extends Tn{constructor(e=new Nt,t=new An){super(),this.isMesh=!0,this.type="Mesh",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.count=1,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),e.morphTargetInfluences!==void 0&&(this.morphTargetInfluences=e.morphTargetInfluences.slice()),e.morphTargetDictionary!==void 0&&(this.morphTargetDictionary=Object.assign({},e.morphTargetDictionary)),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}getVertexPosition(e,t){let n=this.geometry,i=n.attributes.position,s=n.morphAttributes.position,a=n.morphTargetsRelative;t.fromBufferAttribute(i,e);let o=this.morphTargetInfluences;if(s&&o){rc.set(0,0,0);for(let h=0,l=s.length;h<l;h++){let d=o[h],f=s[h];d!==0&&(Vu.fromBufferAttribute(f,e),a?rc.addScaledVector(Vu,d):rc.addScaledVector(Vu.sub(t),d))}t.add(rc)}return t}raycast(e,t){let n=this.geometry,i=this.material,s=this.matrixWorld;if(i!==void 0){if(n.boundingSphere===null&&n.computeBoundingSphere(),ec.copy(n.boundingSphere),ec.applyMatrix4(s),Ms.copy(e.ray).recast(e.near),ec.containsPoint(Ms.origin)===!1&&(Ms.intersectSphere(ec,Gf)===null||Ms.origin.distanceToSquared(Gf)>(e.far-e.near)**2))return;Hf.copy(s).invert(),Ms.copy(e.ray).applyMatrix4(Hf),n.boundingBox!==null&&Ms.intersectsBox(n.boundingBox)===!1||this._computeIntersections(e,t,Ms)}}_computeIntersections(e,t,n){let i,s=this.geometry,a=this.material,o=s.index,h=s.attributes.position,l=s.attributes.uv,d=s.attributes.uv1,f=s.attributes.normal,_=s.groups,v=s.drawRange;if(o!==null)if(Array.isArray(a))for(let M=0,x=_.length;M<x;M++){let u=_[M],m=a[u.materialIndex];for(let g=Math.max(u.start,v.start),S=Math.min(o.count,Math.min(u.start+u.count,v.start+v.count));g<S;g+=3)i=ac(this,m,e,n,l,d,f,o.getX(g),o.getX(g+1),o.getX(g+2)),i&&(i.faceIndex=Math.floor(g/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let M=Math.max(0,v.start),x=Math.min(o.count,v.start+v.count);M<x;M+=3)i=ac(this,a,e,n,l,d,f,o.getX(M),o.getX(M+1),o.getX(M+2)),i&&(i.faceIndex=Math.floor(M/3),t.push(i));else if(h!==void 0)if(Array.isArray(a))for(let M=0,x=_.length;M<x;M++){let u=_[M],m=a[u.materialIndex];for(let g=Math.max(u.start,v.start),S=Math.min(h.count,Math.min(u.start+u.count,v.start+v.count));g<S;g+=3)i=ac(this,m,e,n,l,d,f,g,g+1,g+2),i&&(i.faceIndex=Math.floor(g/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let M=Math.max(0,v.start),x=Math.min(h.count,v.start+v.count);M<x;M+=3)i=ac(this,a,e,n,l,d,f,M,M+1,M+2),i&&(i.faceIndex=Math.floor(M/3),t.push(i))}};function ac(r,e,t,n,i,s,a,o,h,l){r.getVertexPosition(o,tc),r.getVertexPosition(h,nc),r.getVertexPosition(l,ic);let d=function(f,_,v,M,x,u,m,g){let S;if(S=_.side===1?M.intersectTriangle(m,u,x,!0,g):M.intersectTriangle(x,u,m,_.side===0,g),S===null)return null;sc.copy(g),sc.applyMatrix4(f.matrixWorld);let T=v.ray.origin.distanceTo(sc);return T<v.near||T>v.far?null:{distance:T,point:sc.clone(),object:f}}(r,e,t,n,tc,nc,ic,Vf);if(d){let f=new P;Pr.getBarycoord(Vf,tc,nc,ic,f),i&&(d.uv=Pr.getInterpolatedAttribute(i,o,h,l,f,new Fe)),s&&(d.uv1=Pr.getInterpolatedAttribute(s,o,h,l,f,new Fe)),a&&(d.normal=Pr.getInterpolatedAttribute(a,o,h,l,f,new P),d.normal.dot(n.direction)>0&&d.normal.multiplyScalar(-1));let _={a:o,b:h,c:l,normal:new P,materialIndex:0};Pr.getNormal(tc,nc,ic,_.normal),d.face=_,d.barycoord=f}return d}var M_=new P,b_=new an,S_=new an,E_=new P,T_=new ct,w_=new P,A_=new Ni,R_=new ct,C_=new sr;var Ho=class extends $n{constructor(e=null,t=1,n=1,i,s,a,o,h,l=1003,d=1003,f,_){super(null,a,o,h,l,d,i,s,f,_),this.isDataTexture=!0,this.image={data:e,width:t,height:n},this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}},P_=new ct,I_=new ct;var Go=class extends on{constructor(e,t,n,i=1){super(e,t,n),this.isInstancedBufferAttribute=!0,this.meshPerAttribute=i}copy(e){return super.copy(e),this.meshPerAttribute=e.meshPerAttribute,this}toJSON(){let e=super.toJSON();return e.meshPerAttribute=this.meshPerAttribute,e.isInstancedBufferAttribute=!0,e}},va=new ct,Wf=new ct,oc=[],jf=new wn,zg=new ct,Ao=new Ht,Ro=new Ni,In=class extends Ht{constructor(e,t,n){super(e,t),this.isInstancedMesh=!0,this.instanceMatrix=new Go(new Float32Array(16*n),16),this.previousInstanceMatrix=null,this.instanceColor=null,this.morphTexture=null,this.count=n,this.boundingBox=null,this.boundingSphere=null;for(let i=0;i<n;i++)this.setMatrixAt(i,zg)}computeBoundingBox(){let e=this.geometry,t=this.count;this.boundingBox===null&&(this.boundingBox=new wn),e.boundingBox===null&&e.computeBoundingBox(),this.boundingBox.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,va),jf.copy(e.boundingBox).applyMatrix4(va),this.boundingBox.union(jf)}computeBoundingSphere(){let e=this.geometry,t=this.count;this.boundingSphere===null&&(this.boundingSphere=new Ni),e.boundingSphere===null&&e.computeBoundingSphere(),this.boundingSphere.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,va),Ro.copy(e.boundingSphere).applyMatrix4(va),this.boundingSphere.union(Ro)}copy(e,t){return super.copy(e,t),this.instanceMatrix.copy(e.instanceMatrix),e.previousInstanceMatrix!==null&&(this.previousInstanceMatrix=e.previousInstanceMatrix.clone()),e.morphTexture!==null&&(this.morphTexture=e.morphTexture.clone()),e.instanceColor!==null&&(this.instanceColor=e.instanceColor.clone()),this.count=e.count,e.boundingBox!==null&&(this.boundingBox=e.boundingBox.clone()),e.boundingSphere!==null&&(this.boundingSphere=e.boundingSphere.clone()),this}getColorAt(e,t){t.fromArray(this.instanceColor.array,3*e)}getMatrixAt(e,t){t.fromArray(this.instanceMatrix.array,16*e)}getMorphAt(e,t){let n=t.morphTargetInfluences,i=this.morphTexture.source.data.data,s=e*(n.length+1)+1;for(let a=0;a<n.length;a++)n[a]=i[s+a]}raycast(e,t){let n=this.matrixWorld,i=this.count;if(Ao.geometry=this.geometry,Ao.material=this.material,Ao.material!==void 0&&(this.boundingSphere===null&&this.computeBoundingSphere(),Ro.copy(this.boundingSphere),Ro.applyMatrix4(n),e.ray.intersectsSphere(Ro)!==!1))for(let s=0;s<i;s++){this.getMatrixAt(s,va),Wf.multiplyMatrices(n,va),Ao.matrixWorld=Wf,Ao.raycast(e,oc);for(let a=0,o=oc.length;a<o;a++){let h=oc[a];h.instanceId=s,h.object=this,t.push(h)}oc.length=0}}setColorAt(e,t){this.instanceColor===null&&(this.instanceColor=new Go(new Float32Array(3*this.instanceMatrix.count).fill(1),3)),t.toArray(this.instanceColor.array,3*e)}setMatrixAt(e,t){t.toArray(this.instanceMatrix.array,16*e)}setMorphAt(e,t){let n=t.morphTargetInfluences,i=n.length+1;this.morphTexture===null&&(this.morphTexture=new Ho(new Float32Array(i*this.count),i,this.count,Th,Fi));let s=this.morphTexture.source.data.data,a=0;for(let l=0;l<n.length;l++)a+=n[l];let o=this.geometry.morphTargetsRelative?1:1-a,h=i*e;s[h]=o,s.set(n,h+1)}updateMorphTargets(){}dispose(){this.dispatchEvent({type:"dispose"}),this.morphTexture!==null&&(this.morphTexture.dispose(),this.morphTexture=null)}},Wu=new P,kg=new P,Hg=new Dt,Gn=class{constructor(e=new P(1,0,0),t=0){this.isPlane=!0,this.normal=e,this.constant=t}set(e,t){return this.normal.copy(e),this.constant=t,this}setComponents(e,t,n,i){return this.normal.set(e,t,n),this.constant=i,this}setFromNormalAndCoplanarPoint(e,t){return this.normal.copy(e),this.constant=-t.dot(this.normal),this}setFromCoplanarPoints(e,t,n){let i=Wu.subVectors(n,t).cross(kg.subVectors(e,t)).normalize();return this.setFromNormalAndCoplanarPoint(i,e),this}copy(e){return this.normal.copy(e.normal),this.constant=e.constant,this}normalize(){let e=1/this.normal.length();return this.normal.multiplyScalar(e),this.constant*=e,this}negate(){return this.constant*=-1,this.normal.negate(),this}distanceToPoint(e){return this.normal.dot(e)+this.constant}distanceToSphere(e){return this.distanceToPoint(e.center)-e.radius}projectPoint(e,t){return t.copy(e).addScaledVector(this.normal,-this.distanceToPoint(e))}intersectLine(e,t){let n=e.delta(Wu),i=this.normal.dot(n);if(i===0)return this.distanceToPoint(e.start)===0?t.copy(e.start):null;let s=-(e.start.dot(this.normal)+this.constant)/i;return s<0||s>1?null:t.copy(e.start).addScaledVector(n,s)}intersectsLine(e){let t=this.distanceToPoint(e.start),n=this.distanceToPoint(e.end);return t<0&&n>0||n<0&&t>0}intersectsBox(e){return e.intersectsPlane(this)}intersectsSphere(e){return e.intersectsPlane(this)}coplanarPoint(e){return e.copy(this.normal).multiplyScalar(-this.constant)}applyMatrix4(e,t){let n=t||Hg.getNormalMatrix(e),i=this.coplanarPoint(Wu).applyMatrix4(e),s=this.normal.applyMatrix3(n).normalize();return this.constant=-i.dot(s),this}translate(e){return this.constant-=e.dot(this.normal),this}equals(e){return e.normal.equals(this.normal)&&e.constant===this.constant}clone(){return new this.constructor().copy(this)}},bs=new Ni,Gg=new Fe(.5,.5),lc=new P,$r=class{constructor(e=new Gn,t=new Gn,n=new Gn,i=new Gn,s=new Gn,a=new Gn){this.planes=[e,t,n,i,s,a]}set(e,t,n,i,s,a){let o=this.planes;return o[0].copy(e),o[1].copy(t),o[2].copy(n),o[3].copy(i),o[4].copy(s),o[5].copy(a),this}copy(e){let t=this.planes;for(let n=0;n<6;n++)t[n].copy(e.planes[n]);return this}setFromProjectionMatrix(e,t=2e3,n=!1){let i=this.planes,s=e.elements,a=s[0],o=s[1],h=s[2],l=s[3],d=s[4],f=s[5],_=s[6],v=s[7],M=s[8],x=s[9],u=s[10],m=s[11],g=s[12],S=s[13],T=s[14],A=s[15];if(i[0].setComponents(l-a,v-d,m-M,A-g).normalize(),i[1].setComponents(l+a,v+d,m+M,A+g).normalize(),i[2].setComponents(l+o,v+f,m+x,A+S).normalize(),i[3].setComponents(l-o,v-f,m-x,A-S).normalize(),n)i[4].setComponents(h,_,u,T).normalize(),i[5].setComponents(l-h,v-_,m-u,A-T).normalize();else if(i[4].setComponents(l-h,v-_,m-u,A-T).normalize(),t===Lr)i[5].setComponents(l+h,v+_,m+u,A+T).normalize();else{if(t!==Ea)throw new Error("THREE.Frustum.setFromProjectionMatrix(): Invalid coordinate system: "+t);i[5].setComponents(h,_,u,T).normalize()}return this}intersectsObject(e){if(e.boundingSphere!==void 0)e.boundingSphere===null&&e.computeBoundingSphere(),bs.copy(e.boundingSphere).applyMatrix4(e.matrixWorld);else{let t=e.geometry;t.boundingSphere===null&&t.computeBoundingSphere(),bs.copy(t.boundingSphere).applyMatrix4(e.matrixWorld)}return this.intersectsSphere(bs)}intersectsSprite(e){bs.center.set(0,0,0);let t=Gg.distanceTo(e.center);return bs.radius=.7071067811865476+t,bs.applyMatrix4(e.matrixWorld),this.intersectsSphere(bs)}intersectsSphere(e){let t=this.planes,n=e.center,i=-e.radius;for(let s=0;s<6;s++)if(t[s].distanceToPoint(n)<i)return!1;return!0}intersectsBox(e){let t=this.planes;for(let n=0;n<6;n++){let i=t[n];if(lc.x=i.normal.x>0?e.max.x:e.min.x,lc.y=i.normal.y>0?e.max.y:e.min.y,lc.z=i.normal.z>0?e.max.z:e.min.z,i.distanceToPoint(lc)<0)return!1}return!0}containsPoint(e){let t=this.planes;for(let n=0;n<6;n++)if(t[n].distanceToPoint(e)<0)return!1;return!0}clone(){return new this.constructor().copy(this)}},er=new ct,tr=new $r,Pc=class r{constructor(){this.coordinateSystem=Lr}intersectsObject(e,t){if(!t.isArrayCamera||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.intersectsObject(e))return!0}return!1}intersectsSprite(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.intersectsSprite(e))return!0}return!1}intersectsSphere(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.intersectsSphere(e))return!0}return!1}intersectsBox(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.intersectsBox(e))return!0}return!1}containsPoint(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(er.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),tr.setFromProjectionMatrix(er,i.coordinateSystem,i.reversedDepth),tr.containsPoint(e))return!0}return!1}clone(){return new r}};var rd=class{constructor(){this.index=0,this.pool=[],this.list=[]}push(e,t,n,i){let s=this.pool,a=this.list;this.index>=s.length&&s.push({start:-1,count:-1,z:-1,index:-1});let o=s[this.index];a.push(o),this.index++,o.start=e,o.count=t,o.z=n,o.index=i}reset(){this.list.length=0,this.index=0}},L_=new ct,D_=new Je(1,1,1),U_=new $r,N_=new Pc,F_=new wn,O_=new Ni,B_=new P,z_=new P,k_=new P,H_=new rd,G_=new Ht;var Dr=class extends ji{constructor(e){super(),this.isLineBasicMaterial=!0,this.type="LineBasicMaterial",this.color=new Je(16777215),this.map=null,this.linewidth=1,this.linecap="round",this.linejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.linewidth=e.linewidth,this.linecap=e.linecap,this.linejoin=e.linejoin,this.fog=e.fog,this}},Ic=new P,Lc=new P,Xf=new ct,Co=new sr,cc=new Ni,ju=new P,qf=new P,Ts=class extends Tn{constructor(e=new Nt,t=new Dr){super(),this.isLine=!0,this.type="Line",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[0];for(let i=1,s=t.count;i<s;i++)Ic.fromBufferAttribute(t,i-1),Lc.fromBufferAttribute(t,i),n[i]=n[i-1],n[i]+=Ic.distanceTo(Lc);e.setAttribute("lineDistance",new it(n,1))}else _t("Line.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Line.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),cc.copy(n.boundingSphere),cc.applyMatrix4(i),cc.radius+=s,e.ray.intersectsSphere(cc)===!1)return;Xf.copy(i).invert(),Co.copy(e.ray).applyMatrix4(Xf);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),h=o*o,l=this.isLineSegments?2:1,d=n.index,f=n.attributes.position;if(d!==null){let _=Math.max(0,a.start),v=Math.min(d.count,a.start+a.count);for(let M=_,x=v-1;M<x;M+=l){let u=d.getX(M),m=d.getX(M+1),g=hc(this,e,Co,h,u,m,M);g&&t.push(g)}if(this.isLineLoop){let M=d.getX(v-1),x=d.getX(_),u=hc(this,e,Co,h,M,x,v-1);u&&t.push(u)}}else{let _=Math.max(0,a.start),v=Math.min(f.count,a.start+a.count);for(let M=_,x=v-1;M<x;M+=l){let u=hc(this,e,Co,h,M,M+1,M);u&&t.push(u)}if(this.isLineLoop){let M=hc(this,e,Co,h,v-1,_,v-1);M&&t.push(M)}}}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function hc(r,e,t,n,i,s,a){let o=r.geometry.attributes.position;if(Ic.fromBufferAttribute(o,i),Lc.fromBufferAttribute(o,s),t.distanceSqToSegment(Ic,Lc,ju,qf)>n)return;ju.applyMatrix4(r.matrixWorld);let h=e.ray.origin.distanceTo(ju);return h<e.near||h>e.far?void 0:{distance:h,point:qf.clone().applyMatrix4(r.matrixWorld),index:a,face:null,faceIndex:null,barycoord:null,object:r}}var Yf=new P,Zf=new P,Vo=class extends Ts{constructor(e,t){super(e,t),this.isLineSegments=!0,this.type="LineSegments"}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[];for(let i=0,s=t.count;i<s;i+=2)Yf.fromBufferAttribute(t,i),Zf.fromBufferAttribute(t,i+1),n[i]=i===0?0:n[i-1],n[i+1]=n[i]+Yf.distanceTo(Zf);e.setAttribute("lineDistance",new it(n,1))}else _t("LineSegments.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}};var Qr=class extends ji{constructor(e){super(),this.isPointsMaterial=!0,this.type="PointsMaterial",this.color=new Je(16777215),this.map=null,this.alphaMap=null,this.size=1,this.sizeAttenuation=!0,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.alphaMap=e.alphaMap,this.size=e.size,this.sizeAttenuation=e.sizeAttenuation,this.fog=e.fog,this}},Jf=new ct,sd=new sr,uc=new Ni,dc=new P,es=class extends Tn{constructor(e=new Nt,t=new Qr){super(),this.isPoints=!0,this.type="Points",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Points.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),uc.copy(n.boundingSphere),uc.applyMatrix4(i),uc.radius+=s,e.ray.intersectsSphere(uc)===!1)return;Jf.copy(i).invert(),sd.copy(e.ray).applyMatrix4(Jf);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),h=o*o,l=n.index,d=n.attributes.position;if(l!==null)for(let f=Math.max(0,a.start),_=Math.min(l.count,a.start+a.count);f<_;f++){let v=l.getX(f);dc.fromBufferAttribute(d,v),Kf(dc,v,h,i,e,t,this)}else for(let f=Math.max(0,a.start),_=Math.min(d.count,a.start+a.count);f<_;f++)dc.fromBufferAttribute(d,f),Kf(dc,f,h,i,e,t,this)}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function Kf(r,e,t,n,i,s,a){let o=sd.distanceSqToPoint(r);if(o<t){let h=new P;sd.closestPointToPoint(r,h),h.applyMatrix4(n);let l=i.ray.origin.distanceTo(h);if(l<i.near||l>i.far)return;s.push({distance:l,distanceToRay:Math.sqrt(o),point:h,index:e,face:null,faceIndex:null,barycoord:null,object:a})}}var Wo=class extends $n{constructor(e=[],t=301,n,i,s,a,o,h,l,d){super(e,t,n,i,s,a,o,h,l,d),this.isCubeTexture=!0,this.flipY=!1}get images(){return this.image}set images(e){this.image=e}},Si=class extends $n{constructor(e,t,n,i,s,a,o,h,l){super(e,t,n,i,s,a,o,h,l),this.isCanvasTexture=!0,this.needsUpdate=!0}},ar=class extends $n{constructor(e,t,n=1014,i,s,a,o=1003,h=1003,l,d=1026,f=1){if(d!==ls&&d!==1027)throw new Error("DepthTexture format must be either THREE.DepthFormat or THREE.DepthStencilFormat");super({width:e,height:t,depth:f},i,s,a,o,h,d,n,l),this.isDepthTexture=!0,this.flipY=!1,this.generateMipmaps=!1,this.compareFunction=null}copy(e){return super.copy(e),this.source=new Ra(Object.assign({},e.image)),this.compareFunction=e.compareFunction,this}toJSON(e){let t=super.toJSON(e);return this.compareFunction!==null&&(t.compareFunction=this.compareFunction),t}},Dc=class extends ar{constructor(e,t=1014,n=301,i,s,a=1003,o=1003,h,l=1026){let d={width:e,height:e,depth:1},f=[d,d,d,d,d,d];super(e,e,t,n,i,s,a,o,h,l),this.image=f,this.isCubeDepthTexture=!0,this.isCubeTexture=!0}get images(){return this.image}set images(e){this.image=e}},jo=class extends $n{constructor(e=null){super(),this.sourceTexture=e,this.isExternalTexture=!0}copy(e){return super.copy(e),this.sourceTexture=e.sourceTexture,this}},Wn=class r extends Nt{constructor(e=1,t=1,n=1,i=1,s=1,a=1){super(),this.type="BoxGeometry",this.parameters={width:e,height:t,depth:n,widthSegments:i,heightSegments:s,depthSegments:a};let o=this;i=Math.floor(i),s=Math.floor(s),a=Math.floor(a);let h=[],l=[],d=[],f=[],_=0,v=0;function M(x,u,m,g,S,T,A,R,O,H,U){let q=T/O,se=A/H,te=T/2,Q=A/2,ne=R/2,oe=O+1,he=H+1,K=0,fe=0,me=new P;for(let ze=0;ze<he;ze++){let Oe=ze*se-Q;for(let ue=0;ue<oe;ue++){let xe=ue*q-te;me[x]=xe*g,me[u]=Oe*S,me[m]=ne,l.push(me.x,me.y,me.z),me[x]=0,me[u]=0,me[m]=R>0?1:-1,d.push(me.x,me.y,me.z),f.push(ue/O),f.push(1-ze/H),K+=1}}for(let ze=0;ze<H;ze++)for(let Oe=0;Oe<O;Oe++){let ue=_+Oe+oe*ze,xe=_+Oe+oe*(ze+1),Re=_+(Oe+1)+oe*(ze+1),Ue=_+(Oe+1)+oe*ze;h.push(ue,xe,Ue),h.push(xe,Re,Ue),fe+=6}o.addGroup(v,fe,U),v+=fe,_+=K}M("z","y","x",-1,-1,n,t,e,a,s,0),M("z","y","x",1,-1,n,t,-e,a,s,1),M("x","z","y",1,1,e,n,t,i,a,2),M("x","z","y",1,-1,e,n,-t,i,a,3),M("x","y","z",1,-1,e,t,n,i,s,4),M("x","y","z",-1,-1,e,t,-n,i,s,5),this.setIndex(h),this.setAttribute("position",new it(l,3)),this.setAttribute("normal",new it(d,3)),this.setAttribute("uv",new it(f,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.depth,e.widthSegments,e.heightSegments,e.depthSegments)}},Uc=class r extends Nt{constructor(e=1,t=1,n=4,i=8,s=1){super(),this.type="CapsuleGeometry",this.parameters={radius:e,height:t,capSegments:n,radialSegments:i,heightSegments:s},t=Math.max(0,t),n=Math.max(1,Math.floor(n)),i=Math.max(3,Math.floor(i)),s=Math.max(1,Math.floor(s));let a=[],o=[],h=[],l=[],d=t/2,f=Math.PI/2*e,_=t,v=2*f+_,M=2*n+s,x=i+1,u=new P,m=new P;for(let g=0;g<=M;g++){let S=0,T=0,A=0,R=0;if(g<=n){let U=g/n,q=U*Math.PI/2;T=-d-e*Math.cos(q),A=e*Math.sin(q),R=-e*Math.cos(q),S=U*f}else if(g<=n+s){let U=(g-n)/s;T=U*t-d,A=e,R=0,S=f+U*_}else{let U=(g-n-s)/n,q=U*Math.PI/2;T=d+e*Math.sin(q),A=e*Math.cos(q),R=e*Math.sin(q),S=f+_+U*f}let O=Math.max(0,Math.min(1,S/v)),H=0;g===0?H=.5/i:g===M&&(H=-.5/i);for(let U=0;U<=i;U++){let q=U/i,se=q*Math.PI*2,te=Math.sin(se),Q=Math.cos(se);m.x=-A*Q,m.y=T,m.z=A*te,o.push(m.x,m.y,m.z),u.set(-A*Q,R,A*te),u.normalize(),h.push(u.x,u.y,u.z),l.push(q+H,O)}if(g>0){let U=(g-1)*x;for(let q=0;q<i;q++){let se=U+q,te=U+q+1,Q=g*x+q,ne=g*x+q+1;a.push(se,te,Q),a.push(te,ne,Q)}}}this.setIndex(a),this.setAttribute("position",new it(o,3)),this.setAttribute("normal",new it(h,3)),this.setAttribute("uv",new it(l,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.height,e.capSegments,e.radialSegments,e.heightSegments)}},Nc=class r extends Nt{constructor(e=1,t=32,n=0,i=2*Math.PI){super(),this.type="CircleGeometry",this.parameters={radius:e,segments:t,thetaStart:n,thetaLength:i},t=Math.max(3,t);let s=[],a=[],o=[],h=[],l=new P,d=new Fe;a.push(0,0,0),o.push(0,0,1),h.push(.5,.5);for(let f=0,_=3;f<=t;f++,_+=3){let v=n+f/t*i;l.x=e*Math.cos(v),l.y=e*Math.sin(v),a.push(l.x,l.y,l.z),o.push(0,0,1),d.x=(a[_]/e+1)/2,d.y=(a[_+1]/e+1)/2,h.push(d.x,d.y)}for(let f=1;f<=t;f++)s.push(f,f+1,0);this.setIndex(s),this.setAttribute("position",new it(a,3)),this.setAttribute("normal",new it(o,3)),this.setAttribute("uv",new it(h,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.segments,e.thetaStart,e.thetaLength)}},Xo=class r extends Nt{constructor(e=1,t=1,n=1,i=32,s=1,a=!1,o=0,h=2*Math.PI){super(),this.type="CylinderGeometry",this.parameters={radiusTop:e,radiusBottom:t,height:n,radialSegments:i,heightSegments:s,openEnded:a,thetaStart:o,thetaLength:h};let l=this;i=Math.floor(i),s=Math.floor(s);let d=[],f=[],_=[],v=[],M=0,x=[],u=n/2,m=0;function g(S){let T=M,A=new Fe,R=new P,O=0,H=S===!0?e:t,U=S===!0?1:-1;for(let se=1;se<=i;se++)f.push(0,u*U,0),_.push(0,U,0),v.push(.5,.5),M++;let q=M;for(let se=0;se<=i;se++){let te=se/i*h+o,Q=Math.cos(te),ne=Math.sin(te);R.x=H*ne,R.y=u*U,R.z=H*Q,f.push(R.x,R.y,R.z),_.push(0,U,0),A.x=.5*Q+.5,A.y=.5*ne*U+.5,v.push(A.x,A.y),M++}for(let se=0;se<i;se++){let te=T+se,Q=q+se;S===!0?d.push(Q,Q+1,te):d.push(Q+1,Q,te),O+=3}l.addGroup(m,O,S===!0?1:2),m+=O}(function(){let S=new P,T=new P,A=0,R=(t-e)/n;for(let O=0;O<=s;O++){let H=[],U=O/s,q=U*(t-e)+e;for(let se=0;se<=i;se++){let te=se/i,Q=te*h+o,ne=Math.sin(Q),oe=Math.cos(Q);T.x=q*ne,T.y=-U*n+u,T.z=q*oe,f.push(T.x,T.y,T.z),S.set(ne,R,oe).normalize(),_.push(S.x,S.y,S.z),v.push(te,1-U),H.push(M++)}x.push(H)}for(let O=0;O<i;O++)for(let H=0;H<s;H++){let U=x[H][O],q=x[H+1][O],se=x[H+1][O+1],te=x[H][O+1];(e>0||H!==0)&&(d.push(U,q,te),A+=3),(t>0||H!==s-1)&&(d.push(q,se,te),A+=3)}l.addGroup(m,A,0),m+=A})(),a===!1&&(e>0&&g(!0),t>0&&g(!1)),this.setIndex(d),this.setAttribute("position",new it(f,3)),this.setAttribute("normal",new it(_,3)),this.setAttribute("uv",new it(v,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radiusTop,e.radiusBottom,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},Fc=class r extends Xo{constructor(e=1,t=1,n=32,i=1,s=!1,a=0,o=2*Math.PI){super(0,e,t,n,i,s,a,o),this.type="ConeGeometry",this.parameters={radius:e,height:t,radialSegments:n,heightSegments:i,openEnded:s,thetaStart:a,thetaLength:o}}static fromJSON(e){return new r(e.radius,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},ts=class r extends Nt{constructor(e=[],t=[],n=1,i=0){super(),this.type="PolyhedronGeometry",this.parameters={vertices:e,indices:t,radius:n,detail:i};let s=[],a=[];function o(v,M,x,u){let m=u+1,g=[];for(let S=0;S<=m;S++){g[S]=[];let T=v.clone().lerp(x,S/m),A=M.clone().lerp(x,S/m),R=m-S;for(let O=0;O<=R;O++)g[S][O]=O===0&&S===m?T:T.clone().lerp(A,O/R)}for(let S=0;S<m;S++)for(let T=0;T<2*(m-S)-1;T++){let A=Math.floor(T/2);T%2==0?(h(g[S][A+1]),h(g[S+1][A]),h(g[S][A])):(h(g[S][A+1]),h(g[S+1][A+1]),h(g[S+1][A]))}}function h(v){s.push(v.x,v.y,v.z)}function l(v,M){let x=3*v;M.x=e[x+0],M.y=e[x+1],M.z=e[x+2]}function d(v,M,x,u){u<0&&v.x===1&&(a[M]=v.x-1),x.x===0&&x.z===0&&(a[M]=u/2/Math.PI+.5)}function f(v){return Math.atan2(v.z,-v.x)}function _(v){return Math.atan2(-v.y,Math.sqrt(v.x*v.x+v.z*v.z))}(function(v){let M=new P,x=new P,u=new P;for(let m=0;m<t.length;m+=3)l(t[m+0],M),l(t[m+1],x),l(t[m+2],u),o(M,x,u,v)})(i),function(v){let M=new P;for(let x=0;x<s.length;x+=3)M.x=s[x+0],M.y=s[x+1],M.z=s[x+2],M.normalize().multiplyScalar(v),s[x+0]=M.x,s[x+1]=M.y,s[x+2]=M.z}(n),function(){let v=new P;for(let M=0;M<s.length;M+=3){v.x=s[M+0],v.y=s[M+1],v.z=s[M+2];let x=f(v)/2/Math.PI+.5,u=_(v)/Math.PI+.5;a.push(x,1-u)}(function(){let M=new P,x=new P,u=new P,m=new P,g=new Fe,S=new Fe,T=new Fe;for(let A=0,R=0;A<s.length;A+=9,R+=6){M.set(s[A+0],s[A+1],s[A+2]),x.set(s[A+3],s[A+4],s[A+5]),u.set(s[A+6],s[A+7],s[A+8]),g.set(a[R+0],a[R+1]),S.set(a[R+2],a[R+3]),T.set(a[R+4],a[R+5]),m.copy(M).add(x).add(u).divideScalar(3);let O=f(m);d(g,R+0,M,O),d(S,R+2,x,O),d(T,R+4,u,O)}})(),function(){for(let M=0;M<a.length;M+=6){let x=a[M+0],u=a[M+2],m=a[M+4],g=Math.max(x,u,m),S=Math.min(x,u,m);g>.9&&S<.1&&(x<.2&&(a[M+0]+=1),u<.2&&(a[M+2]+=1),m<.2&&(a[M+4]+=1))}}()}(),this.setAttribute("position",new it(s,3)),this.setAttribute("normal",new it(s.slice(),3)),this.setAttribute("uv",new it(a,2)),i===0?this.computeVertexNormals():this.normalizeNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.vertices,e.indices,e.radius,e.detail)}},Oc=class r extends ts{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2,i=1/n;super([-1,-1,-1,-1,-1,1,-1,1,-1,-1,1,1,1,-1,-1,1,-1,1,1,1,-1,1,1,1,0,-i,-n,0,-i,n,0,i,-n,0,i,n,-i,-n,0,-i,n,0,i,-n,0,i,n,0,-n,0,-i,n,0,-i,-n,0,i,n,0,i],[3,11,7,3,7,15,3,15,13,7,19,17,7,17,6,7,6,15,17,4,8,17,8,10,17,10,6,8,0,16,8,16,2,8,2,10,0,12,1,0,1,18,0,18,16,6,10,2,6,2,13,6,13,15,2,16,18,2,18,3,2,3,13,18,1,9,18,9,11,18,11,3,4,14,12,4,12,0,4,0,8,11,9,5,11,5,19,11,19,7,19,5,14,19,14,4,19,4,17,1,12,14,1,14,5,1,5,9],e,t),this.type="DodecahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},pc=new P,fc=new P,Xu=new P,mc=new Pr,Bc=class extends Nt{constructor(e=null,t=1){if(super(),this.type="EdgesGeometry",this.parameters={geometry:e,thresholdAngle:t},e!==null){let i=Math.pow(10,4),s=Math.cos(Ma*t),a=e.getIndex(),o=e.getAttribute("position"),h=a?a.count:o.count,l=[0,0,0],d=["a","b","c"],f=new Array(3),_={},v=[];for(let M=0;M<h;M+=3){a?(l[0]=a.getX(M),l[1]=a.getX(M+1),l[2]=a.getX(M+2)):(l[0]=M,l[1]=M+1,l[2]=M+2);let{a:x,b:u,c:m}=mc;if(x.fromBufferAttribute(o,l[0]),u.fromBufferAttribute(o,l[1]),m.fromBufferAttribute(o,l[2]),mc.getNormal(Xu),f[0]=`${Math.round(x.x*i)},${Math.round(x.y*i)},${Math.round(x.z*i)}`,f[1]=`${Math.round(u.x*i)},${Math.round(u.y*i)},${Math.round(u.z*i)}`,f[2]=`${Math.round(m.x*i)},${Math.round(m.y*i)},${Math.round(m.z*i)}`,f[0]!==f[1]&&f[1]!==f[2]&&f[2]!==f[0])for(let g=0;g<3;g++){let S=(g+1)%3,T=f[g],A=f[S],R=mc[d[g]],O=mc[d[S]],H=`${T}_${A}`,U=`${A}_${T}`;U in _&&_[U]?(Xu.dot(_[U].normal)<=s&&(v.push(R.x,R.y,R.z),v.push(O.x,O.y,O.z)),_[U]=null):H in _||(_[H]={index0:l[g],index1:l[S],normal:Xu.clone()})}}for(let M in _)if(_[M]){let{index0:x,index1:u}=_[M];pc.fromBufferAttribute(o,x),fc.fromBufferAttribute(o,u),v.push(pc.x,pc.y,pc.z),v.push(fc.x,fc.y,fc.z)}this.setAttribute("position",new it(v,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}},Ei=class{constructor(){this.type="Curve",this.arcLengthDivisions=200,this.needsUpdate=!1,this.cacheArcLengths=null}getPoint(){_t("Curve: .getPoint() not implemented.")}getPointAt(e,t){let n=this.getUtoTmapping(e);return this.getPoint(n,t)}getPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return t}getSpacedPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPointAt(n/e));return t}getLength(){let e=this.getLengths();return e[e.length-1]}getLengths(e=this.arcLengthDivisions){if(this.cacheArcLengths&&this.cacheArcLengths.length===e+1&&!this.needsUpdate)return this.cacheArcLengths;this.needsUpdate=!1;let t=[],n,i=this.getPoint(0),s=0;t.push(0);for(let a=1;a<=e;a++)n=this.getPoint(a/e),s+=n.distanceTo(i),t.push(s),i=n;return this.cacheArcLengths=t,t}updateArcLengths(){this.needsUpdate=!0,this.getLengths()}getUtoTmapping(e,t=null){let n=this.getLengths(),i=0,s=n.length,a;a=t||e*n[s-1];let o,h=0,l=s-1;for(;h<=l;)if(i=Math.floor(h+(l-h)/2),o=n[i]-a,o<0)h=i+1;else{if(!(o>0)){l=i;break}l=i-1}if(i=l,n[i]===a)return i/(s-1);let d=n[i];return(i+(a-d)/(n[i+1]-d))/(s-1)}getTangent(e,t){let i=e-1e-4,s=e+1e-4;i<0&&(i=0),s>1&&(s=1);let a=this.getPoint(i),o=this.getPoint(s),h=t||(a.isVector2?new Fe:new P);return h.copy(o).sub(a).normalize(),h}getTangentAt(e,t){let n=this.getUtoTmapping(e);return this.getTangent(n,t)}computeFrenetFrames(e,t=!1){let n=new P,i=[],s=[],a=[],o=new P,h=new ct;for(let v=0;v<=e;v++){let M=v/e;i[v]=this.getTangentAt(M,new P)}s[0]=new P,a[0]=new P;let l=Number.MAX_VALUE,d=Math.abs(i[0].x),f=Math.abs(i[0].y),_=Math.abs(i[0].z);d<=l&&(l=d,n.set(1,0,0)),f<=l&&(l=f,n.set(0,1,0)),_<=l&&n.set(0,0,1),o.crossVectors(i[0],n).normalize(),s[0].crossVectors(i[0],o),a[0].crossVectors(i[0],s[0]);for(let v=1;v<=e;v++){if(s[v]=s[v-1].clone(),a[v]=a[v-1].clone(),o.crossVectors(i[v-1],i[v]),o.length()>Number.EPSILON){o.normalize();let M=Math.acos(Ut(i[v-1].dot(i[v]),-1,1));s[v].applyMatrix4(h.makeRotationAxis(o,M))}a[v].crossVectors(i[v],s[v])}if(t===!0){let v=Math.acos(Ut(s[0].dot(s[e]),-1,1));v/=e,i[0].dot(o.crossVectors(s[0],s[e]))>0&&(v=-v);for(let M=1;M<=e;M++)s[M].applyMatrix4(h.makeRotationAxis(i[M],v*M)),a[M].crossVectors(i[M],s[M])}return{tangents:i,normals:s,binormals:a}}clone(){return new this.constructor().copy(this)}copy(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}toJSON(){let e={metadata:{version:4.7,type:"Curve",generator:"Curve.toJSON"}};return e.arcLengthDivisions=this.arcLengthDivisions,e.type=this.type,e}fromJSON(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}},Ia=class extends Ei{constructor(e=0,t=0,n=1,i=1,s=0,a=2*Math.PI,o=!1,h=0){super(),this.isEllipseCurve=!0,this.type="EllipseCurve",this.aX=e,this.aY=t,this.xRadius=n,this.yRadius=i,this.aStartAngle=s,this.aEndAngle=a,this.aClockwise=o,this.aRotation=h}getPoint(e,t=new Fe){let n=t,i=2*Math.PI,s=this.aEndAngle-this.aStartAngle,a=Math.abs(s)<Number.EPSILON;for(;s<0;)s+=i;for(;s>i;)s-=i;s<Number.EPSILON&&(s=a?0:i),this.aClockwise!==!0||a||(s===i?s=-i:s-=i);let o=this.aStartAngle+e*s,h=this.aX+this.xRadius*Math.cos(o),l=this.aY+this.yRadius*Math.sin(o);if(this.aRotation!==0){let d=Math.cos(this.aRotation),f=Math.sin(this.aRotation),_=h-this.aX,v=l-this.aY;h=_*d-v*f+this.aX,l=_*f+v*d+this.aY}return n.set(h,l)}copy(e){return super.copy(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}toJSON(){let e=super.toJSON();return e.aX=this.aX,e.aY=this.aY,e.xRadius=this.xRadius,e.yRadius=this.yRadius,e.aStartAngle=this.aStartAngle,e.aEndAngle=this.aEndAngle,e.aClockwise=this.aClockwise,e.aRotation=this.aRotation,e}fromJSON(e){return super.fromJSON(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}},zc=class extends Ia{constructor(e,t,n,i,s,a){super(e,t,n,n,i,s,a),this.isArcCurve=!0,this.type="ArcCurve"}};function mp(){let r=0,e=0,t=0,n=0;function i(s,a,o,h){r=s,e=o,t=-3*s+3*a-2*o-h,n=2*s-2*a+o+h}return{initCatmullRom:function(s,a,o,h,l){i(a,o,l*(o-s),l*(h-a))},initNonuniformCatmullRom:function(s,a,o,h,l,d,f){let _=(a-s)/l-(o-s)/(l+d)+(o-a)/d,v=(o-a)/d-(h-a)/(d+f)+(h-o)/f;_*=d,v*=d,i(a,o,_,v)},calc:function(s){let a=s*s;return r+e*s+t*a+n*(a*s)}}}var gc=new P,qu=new mp,Yu=new mp,Zu=new mp,ws=class extends Ei{constructor(e=[],t=!1,n="centripetal",i=.5){super(),this.isCatmullRomCurve3=!0,this.type="CatmullRomCurve3",this.points=e,this.closed=t,this.curveType=n,this.tension=i}getPoint(e,t=new P){let n=t,i=this.points,s=i.length,a=(s-(this.closed?0:1))*e,o,h,l=Math.floor(a),d=a-l;this.closed?l+=l>0?0:(Math.floor(Math.abs(l)/s)+1)*s:d===0&&l===s-1&&(l=s-2,d=1),this.closed||l>0?o=i[(l-1)%s]:(gc.subVectors(i[0],i[1]).add(i[0]),o=gc);let f=i[l%s],_=i[(l+1)%s];if(this.closed||l+2<s?h=i[(l+2)%s]:(gc.subVectors(i[s-1],i[s-2]).add(i[s-1]),h=gc),this.curveType==="centripetal"||this.curveType==="chordal"){let v=this.curveType==="chordal"?.5:.25,M=Math.pow(o.distanceToSquared(f),v),x=Math.pow(f.distanceToSquared(_),v),u=Math.pow(_.distanceToSquared(h),v);x<1e-4&&(x=1),M<1e-4&&(M=x),u<1e-4&&(u=x),qu.initNonuniformCatmullRom(o.x,f.x,_.x,h.x,M,x,u),Yu.initNonuniformCatmullRom(o.y,f.y,_.y,h.y,M,x,u),Zu.initNonuniformCatmullRom(o.z,f.z,_.z,h.z,M,x,u)}else this.curveType==="catmullrom"&&(qu.initCatmullRom(o.x,f.x,_.x,h.x,this.tension),Yu.initCatmullRom(o.y,f.y,_.y,h.y,this.tension),Zu.initCatmullRom(o.z,f.z,_.z,h.z,this.tension));return n.set(qu.calc(d),Yu.calc(d),Zu.calc(d)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e.closed=this.closed,e.curveType=this.curveType,e.tension=this.tension,e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new P().fromArray(i))}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}};function $f(r,e,t,n,i){let s=.5*(n-e),a=.5*(i-t),o=r*r;return(2*t-2*n+s+a)*(r*o)+(-3*t+3*n-2*s-a)*o+s*r+t}function Lo(r,e,t,n){return function(i,s){let a=1-i;return a*a*s}(r,e)+function(i,s){return 2*(1-i)*i*s}(r,t)+function(i,s){return i*i*s}(r,n)}function Do(r,e,t,n,i){return function(s,a){let o=1-s;return o*o*o*a}(r,e)+function(s,a){let o=1-s;return 3*o*o*s*a}(r,t)+function(s,a){return 3*(1-s)*s*s*a}(r,n)+function(s,a){return s*s*s*a}(r,i)}var qo=class extends Ei{constructor(e=new Fe,t=new Fe,n=new Fe,i=new Fe){super(),this.isCubicBezierCurve=!0,this.type="CubicBezierCurve",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new Fe){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(Do(e,i.x,s.x,a.x,o.x),Do(e,i.y,s.y,a.y,o.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},kc=class extends Ei{constructor(e=new P,t=new P,n=new P,i=new P){super(),this.isCubicBezierCurve3=!0,this.type="CubicBezierCurve3",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new P){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(Do(e,i.x,s.x,a.x,o.x),Do(e,i.y,s.y,a.y,o.y),Do(e,i.z,s.z,a.z,o.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},Yo=class extends Ei{constructor(e=new Fe,t=new Fe){super(),this.isLineCurve=!0,this.type="LineCurve",this.v1=e,this.v2=t}getPoint(e,t=new Fe){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new Fe){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Hc=class extends Ei{constructor(e=new P,t=new P){super(),this.isLineCurve3=!0,this.type="LineCurve3",this.v1=e,this.v2=t}getPoint(e,t=new P){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new P){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Zo=class extends Ei{constructor(e=new Fe,t=new Fe,n=new Fe){super(),this.isQuadraticBezierCurve=!0,this.type="QuadraticBezierCurve",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new Fe){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Lo(e,i.x,s.x,a.x),Lo(e,i.y,s.y,a.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},As=class extends Ei{constructor(e=new P,t=new P,n=new P){super(),this.isQuadraticBezierCurve3=!0,this.type="QuadraticBezierCurve3",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new P){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Lo(e,i.x,s.x,a.x),Lo(e,i.y,s.y,a.y),Lo(e,i.z,s.z,a.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Jo=class extends Ei{constructor(e=[]){super(),this.isSplineCurve=!0,this.type="SplineCurve",this.points=e}getPoint(e,t=new Fe){let n=t,i=this.points,s=(i.length-1)*e,a=Math.floor(s),o=s-a,h=i[a===0?a:a-1],l=i[a],d=i[a>i.length-2?i.length-1:a+1],f=i[a>i.length-3?i.length-1:a+2];return n.set($f(o,h.x,l.x,d.x,f.x),$f(o,h.y,l.y,d.y,f.y)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new Fe().fromArray(i))}return this}},Gc=Object.freeze({__proto__:null,ArcCurve:zc,CatmullRomCurve3:ws,CubicBezierCurve:qo,CubicBezierCurve3:kc,EllipseCurve:Ia,LineCurve:Yo,LineCurve3:Hc,QuadraticBezierCurve:Zo,QuadraticBezierCurve3:As,SplineCurve:Jo}),Vc=class extends Ei{constructor(){super(),this.type="CurvePath",this.curves=[],this.autoClose=!1}add(e){this.curves.push(e)}closePath(){let e=this.curves[0].getPoint(0),t=this.curves[this.curves.length-1].getPoint(1);if(!e.equals(t)){let n=e.isVector2===!0?"LineCurve":"LineCurve3";this.curves.push(new Gc[n](t,e))}return this}getPoint(e,t){let n=e*this.getLength(),i=this.getCurveLengths(),s=0;for(;s<i.length;){if(i[s]>=n){let a=i[s]-n,o=this.curves[s],h=o.getLength(),l=h===0?0:1-a/h;return o.getPointAt(l,t)}s++}return null}getLength(){let e=this.getCurveLengths();return e[e.length-1]}updateArcLengths(){this.needsUpdate=!0,this.cacheLengths=null,this.getCurveLengths()}getCurveLengths(){if(this.cacheLengths&&this.cacheLengths.length===this.curves.length)return this.cacheLengths;let e=[],t=0;for(let n=0,i=this.curves.length;n<i;n++)t+=this.curves[n].getLength(),e.push(t);return this.cacheLengths=e,e}getSpacedPoints(e=40){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return this.autoClose&&t.push(t[0]),t}getPoints(e=12){let t=[],n;for(let i=0,s=this.curves;i<s.length;i++){let a=s[i],o=a.isEllipseCurve?2*e:a.isLineCurve||a.isLineCurve3?1:a.isSplineCurve?e*a.points.length:e,h=a.getPoints(o);for(let l=0;l<h.length;l++){let d=h[l];n&&n.equals(d)||(t.push(d),n=d)}}return this.autoClose&&t.length>1&&!t[t.length-1].equals(t[0])&&t.push(t[0]),t}copy(e){super.copy(e),this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(i.clone())}return this.autoClose=e.autoClose,this}toJSON(){let e=super.toJSON();e.autoClose=this.autoClose,e.curves=[];for(let t=0,n=this.curves.length;t<n;t++){let i=this.curves[t];e.curves.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.autoClose=e.autoClose,this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(new Gc[i.type]().fromJSON(i))}return this}},Ko=class extends Vc{constructor(e){super(),this.type="Path",this.currentPoint=new Fe,e&&this.setFromPoints(e)}setFromPoints(e){this.moveTo(e[0].x,e[0].y);for(let t=1,n=e.length;t<n;t++)this.lineTo(e[t].x,e[t].y);return this}moveTo(e,t){return this.currentPoint.set(e,t),this}lineTo(e,t){let n=new Yo(this.currentPoint.clone(),new Fe(e,t));return this.curves.push(n),this.currentPoint.set(e,t),this}quadraticCurveTo(e,t,n,i){let s=new Zo(this.currentPoint.clone(),new Fe(e,t),new Fe(n,i));return this.curves.push(s),this.currentPoint.set(n,i),this}bezierCurveTo(e,t,n,i,s,a){let o=new qo(this.currentPoint.clone(),new Fe(e,t),new Fe(n,i),new Fe(s,a));return this.curves.push(o),this.currentPoint.set(s,a),this}splineThru(e){let t=[this.currentPoint.clone()].concat(e),n=new Jo(t);return this.curves.push(n),this.currentPoint.copy(e[e.length-1]),this}arc(e,t,n,i,s,a){let o=this.currentPoint.x,h=this.currentPoint.y;return this.absarc(e+o,t+h,n,i,s,a),this}absarc(e,t,n,i,s,a){return this.absellipse(e,t,n,n,i,s,a),this}ellipse(e,t,n,i,s,a,o,h){let l=this.currentPoint.x,d=this.currentPoint.y;return this.absellipse(e+l,t+d,n,i,s,a,o,h),this}absellipse(e,t,n,i,s,a,o,h){let l=new Ia(e,t,n,i,s,a,o,h);if(this.curves.length>0){let f=l.getPoint(0);f.equals(this.currentPoint)||this.lineTo(f.x,f.y)}this.curves.push(l);let d=l.getPoint(1);return this.currentPoint.copy(d),this}copy(e){return super.copy(e),this.currentPoint.copy(e.currentPoint),this}toJSON(){let e=super.toJSON();return e.currentPoint=this.currentPoint.toArray(),e}fromJSON(e){return super.fromJSON(e),this.currentPoint.fromArray(e.currentPoint),this}},$o=class extends Ko{constructor(e){super(e),this.uuid=zs(),this.type="Shape",this.holes=[]}getPointsHoles(e){let t=[];for(let n=0,i=this.holes.length;n<i;n++)t[n]=this.holes[n].getPoints(e);return t}extractPoints(e){return{shape:this.getPoints(e),holes:this.getPointsHoles(e)}}copy(e){super.copy(e),this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.uuid=this.uuid,e.holes=[];for(let t=0,n=this.holes.length;t<n;t++){let i=this.holes[t];e.holes.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.uuid=e.uuid,this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(new Ko().fromJSON(i))}return this}};function Vg(r,e,t=2){let n=e&&e.length,i=n?e[0]*t:r.length,s=Qf(r,0,i,t,!0),a=[];if(!s||s.next===s.prev)return a;let o,h,l;if(n&&(s=function(d,f,_,v){let M=[];for(let x=0,u=f.length;x<u;x++){let m=Qf(d,f[x]*v,x<u-1?f[x+1]*v:d.length,v,!1);m===m.next&&(m.steiner=!0),M.push(Kg(m))}M.sort(Yg);for(let x=0;x<M.length;x++)_=Zg(M[x],_);return _}(r,e,s,t)),r.length>80*t){o=r[0],h=r[1];let d=o,f=h;for(let _=t;_<i;_+=t){let v=r[_],M=r[_+1];v<o&&(o=v),M<h&&(h=M),v>d&&(d=v),M>f&&(f=M)}l=Math.max(d-o,f-h),l=l!==0?32767/l:0}return Qo(s,a,t,o,h,l,0),a}function Qf(r,e,t,n,i){let s;if(i===function(a,o,h,l){let d=0;for(let f=o,_=h-l;f<h;f+=l)d+=(a[_]-a[f])*(a[f+1]+a[_+1]),_=f;return d}(r,e,t,n)>0)for(let a=e;a<t;a+=n)s=em(a/n|0,r[a],r[a+1],s);else for(let a=t-n;a>=e;a-=n)s=em(a/n|0,r[a],r[a+1],s);return s&&La(s,s.next)&&(tl(s),s=s.next),s}function Rs(r,e){if(!r)return r;e||(e=r);let t,n=r;do if(t=!1,n.steiner||!La(n,n.next)&&xn(n.prev,n,n.next)!==0)n=n.next;else{if(tl(n),n=e=n.prev,n===n.next)break;t=!0}while(t||n!==e);return e}function Qo(r,e,t,n,i,s,a){if(!r)return;!a&&s&&function(h,l,d,f){let _=h;do _.z===0&&(_.z=ad(_.x,_.y,l,d,f)),_.prevZ=_.prev,_.nextZ=_.next,_=_.next;while(_!==h);_.prevZ.nextZ=null,_.prevZ=null,function(v){let M,x=1;do{let u,m=v;v=null;let g=null;for(M=0;m;){M++;let S=m,T=0;for(let R=0;R<x&&(T++,S=S.nextZ,S);R++);let A=x;for(;T>0||A>0&&S;)T!==0&&(A===0||!S||m.z<=S.z)?(u=m,m=m.nextZ,T--):(u=S,S=S.nextZ,A--),g?g.nextZ=u:v=u,u.prevZ=g,g=u;m=S}g.nextZ=null,x*=2}while(M>1)}(_)}(r,n,i,s);let o=r;for(;r.prev!==r.next;){let h=r.prev,l=r.next;if(s?jg(r,n,i,s):Wg(r))e.push(h.i,r.i,l.i),tl(r),r=l.next,o=l.next;else if((r=l)===o){a?a===1?Qo(r=Xg(Rs(r),e),e,t,n,i,s,2):a===2&&qg(r,e,t,n,i,s):Qo(Rs(r),e,t,n,i,s,1);break}}}function Wg(r){let e=r.prev,t=r,n=r.next;if(xn(e,t,n)>=0)return!1;let i=e.x,s=t.x,a=n.x,o=e.y,h=t.y,l=n.y,d=Math.min(i,s,a),f=Math.min(o,h,l),_=Math.max(i,s,a),v=Math.max(o,h,l),M=n.next;for(;M!==e;){if(M.x>=d&&M.x<=_&&M.y>=f&&M.y<=v&&Po(i,o,s,h,a,l,M.x,M.y)&&xn(M.prev,M,M.next)>=0)return!1;M=M.next}return!0}function jg(r,e,t,n){let i=r.prev,s=r,a=r.next;if(xn(i,s,a)>=0)return!1;let o=i.x,h=s.x,l=a.x,d=i.y,f=s.y,_=a.y,v=Math.min(o,h,l),M=Math.min(d,f,_),x=Math.max(o,h,l),u=Math.max(d,f,_),m=ad(v,M,e,t,n),g=ad(x,u,e,t,n),S=r.prevZ,T=r.nextZ;for(;S&&S.z>=m&&T&&T.z<=g;){if(S.x>=v&&S.x<=x&&S.y>=M&&S.y<=u&&S!==i&&S!==a&&Po(o,d,h,f,l,_,S.x,S.y)&&xn(S.prev,S,S.next)>=0||(S=S.prevZ,T.x>=v&&T.x<=x&&T.y>=M&&T.y<=u&&T!==i&&T!==a&&Po(o,d,h,f,l,_,T.x,T.y)&&xn(T.prev,T,T.next)>=0))return!1;T=T.nextZ}for(;S&&S.z>=m;){if(S.x>=v&&S.x<=x&&S.y>=M&&S.y<=u&&S!==i&&S!==a&&Po(o,d,h,f,l,_,S.x,S.y)&&xn(S.prev,S,S.next)>=0)return!1;S=S.prevZ}for(;T&&T.z<=g;){if(T.x>=v&&T.x<=x&&T.y>=M&&T.y<=u&&T!==i&&T!==a&&Po(o,d,h,f,l,_,T.x,T.y)&&xn(T.prev,T,T.next)>=0)return!1;T=T.nextZ}return!0}function Xg(r,e){let t=r;do{let n=t.prev,i=t.next.next;!La(n,i)&&e0(n,t,t.next,i)&&el(n,i)&&el(i,n)&&(e.push(n.i,t.i,i.i),tl(t),tl(t.next),t=r=i),t=t.next}while(t!==r);return Rs(t)}function qg(r,e,t,n,i,s){let a=r;do{let o=a.next.next;for(;o!==a.prev;){if(a.i!==o.i&&$g(a,o)){let h=t0(a,o);return a=Rs(a,a.next),h=Rs(h,h.next),Qo(a,e,t,n,i,s,0),void Qo(h,e,t,n,i,s,0)}o=o.next}a=a.next}while(a!==r)}function Yg(r,e){let t=r.x-e.x;return t===0&&(t=r.y-e.y,t===0)&&(t=(r.next.y-r.y)/(r.next.x-r.x)-(e.next.y-e.y)/(e.next.x-e.x)),t}function Zg(r,e){let t=function(i,s){let a=s,o=i.x,h=i.y,l,d=-1/0;if(La(i,a))return a;do{if(La(i,a.next))return a.next;if(h<=a.y&&h>=a.next.y&&a.next.y!==a.y){let x=a.x+(h-a.y)*(a.next.x-a.x)/(a.next.y-a.y);if(x<=o&&x>d&&(d=x,l=a.x<a.next.x?a:a.next,x===o))return l}a=a.next}while(a!==s);if(!l)return null;let f=l,_=l.x,v=l.y,M=1/0;a=l;do{if(o>=a.x&&a.x>=_&&o!==a.x&&Qm(h<v?o:d,h,_,v,h<v?d:o,h,a.x,a.y)){let x=Math.abs(h-a.y)/(o-a.x);el(a,i)&&(x<M||x===M&&(a.x>l.x||a.x===l.x&&Jg(l,a)))&&(l=a,M=x)}a=a.next}while(a!==f);return l}(r,e);if(!t)return e;let n=t0(t,r);return Rs(n,n.next),Rs(t,t.next)}function Jg(r,e){return xn(r.prev,r,e.prev)<0&&xn(e.next,r,r.next)<0}function ad(r,e,t,n,i){return(r=1431655765&((r=858993459&((r=252645135&((r=16711935&((r=(r-t)*i|0)|r<<8))|r<<4))|r<<2))|r<<1))|(e=1431655765&((e=858993459&((e=252645135&((e=16711935&((e=(e-n)*i|0)|e<<8))|e<<4))|e<<2))|e<<1))<<1}function Kg(r){let e=r,t=r;do(e.x<t.x||e.x===t.x&&e.y<t.y)&&(t=e),e=e.next;while(e!==r);return t}function Qm(r,e,t,n,i,s,a,o){return(i-a)*(e-o)>=(r-a)*(s-o)&&(r-a)*(n-o)>=(t-a)*(e-o)&&(t-a)*(s-o)>=(i-a)*(n-o)}function Po(r,e,t,n,i,s,a,o){return!(r===a&&e===o)&&Qm(r,e,t,n,i,s,a,o)}function $g(r,e){return r.next.i!==e.i&&r.prev.i!==e.i&&!function(t,n){let i=t;do{if(i.i!==t.i&&i.next.i!==t.i&&i.i!==n.i&&i.next.i!==n.i&&e0(i,i.next,t,n))return!0;i=i.next}while(i!==t);return!1}(r,e)&&(el(r,e)&&el(e,r)&&function(t,n){let i=t,s=!1,a=(t.x+n.x)/2,o=(t.y+n.y)/2;do i.y>o!=i.next.y>o&&i.next.y!==i.y&&a<(i.next.x-i.x)*(o-i.y)/(i.next.y-i.y)+i.x&&(s=!s),i=i.next;while(i!==t);return s}(r,e)&&(xn(r.prev,r,e.prev)||xn(r,e.prev,e))||La(r,e)&&xn(r.prev,r,r.next)>0&&xn(e.prev,e,e.next)>0)}function xn(r,e,t){return(e.y-r.y)*(t.x-e.x)-(e.x-r.x)*(t.y-e.y)}function La(r,e){return r.x===e.x&&r.y===e.y}function e0(r,e,t,n){let i=_c(xn(r,e,t)),s=_c(xn(r,e,n)),a=_c(xn(t,n,r)),o=_c(xn(t,n,e));return i!==s&&a!==o||!(i!==0||!vc(r,t,e))||!(s!==0||!vc(r,n,e))||!(a!==0||!vc(t,r,n))||!(o!==0||!vc(t,e,n))}function vc(r,e,t){return e.x<=Math.max(r.x,t.x)&&e.x>=Math.min(r.x,t.x)&&e.y<=Math.max(r.y,t.y)&&e.y>=Math.min(r.y,t.y)}function _c(r){return r>0?1:r<0?-1:0}function el(r,e){return xn(r.prev,r,r.next)<0?xn(r,e,r.next)>=0&&xn(r,r.prev,e)>=0:xn(r,e,r.prev)<0||xn(r,r.next,e)<0}function t0(r,e){let t=od(r.i,r.x,r.y),n=od(e.i,e.x,e.y),i=r.next,s=e.prev;return r.next=e,e.prev=r,t.next=i,i.prev=t,n.next=t,t.prev=n,s.next=n,n.prev=s,n}function em(r,e,t,n){let i=od(r,e,t);return n?(i.next=n.next,i.prev=n,n.next.prev=i,n.next=i):(i.prev=i,i.next=i),i}function tl(r){r.next.prev=r.prev,r.prev.next=r.next,r.prevZ&&(r.prevZ.nextZ=r.nextZ),r.nextZ&&(r.nextZ.prevZ=r.prevZ)}function od(r,e,t){return{i:r,x:e,y:t,prev:null,next:null,z:0,prevZ:null,nextZ:null,steiner:!1}}var ld=class{static triangulate(e,t,n=2){return Vg(e,t,n)}},ir=class r{static area(e){let t=e.length,n=0;for(let i=t-1,s=0;s<t;i=s++)n+=e[i].x*e[s].y-e[s].x*e[i].y;return .5*n}static isClockWise(e){return r.area(e)<0}static triangulateShape(e,t){let n=[],i=[],s=[];tm(e),nm(n,e);let a=e.length;t.forEach(tm);for(let h=0;h<t.length;h++)i.push(a),a+=t[h].length,nm(n,t[h]);let o=ld.triangulate(n,i);for(let h=0;h<o.length;h+=3)s.push(o.slice(h,h+3));return s}};function tm(r){let e=r.length;e>2&&r[e-1].equals(r[0])&&r.pop()}function nm(r,e){for(let t=0;t<e.length;t++)r.push(e[t].x),r.push(e[t].y)}var Wc=class r extends Nt{constructor(e=new $o([new Fe(.5,.5),new Fe(-.5,.5),new Fe(-.5,-.5),new Fe(.5,-.5)]),t={}){super(),this.type="ExtrudeGeometry",this.parameters={shapes:e,options:t},e=Array.isArray(e)?e:[e];let n=this,i=[],s=[];for(let o=0,h=e.length;o<h;o++)a(e[o]);function a(o){let h=[],l=t.curveSegments!==void 0?t.curveSegments:12,d=t.steps!==void 0?t.steps:1,f=t.depth!==void 0?t.depth:1,_=t.bevelEnabled===void 0||t.bevelEnabled,v=t.bevelThickness!==void 0?t.bevelThickness:.2,M=t.bevelSize!==void 0?t.bevelSize:v-.1,x=t.bevelOffset!==void 0?t.bevelOffset:0,u=t.bevelSegments!==void 0?t.bevelSegments:3,m=t.extrudePath,g=t.UVGenerator!==void 0?t.UVGenerator:Qg,S,T,A,R,O,H=!1;if(m){S=m.getSpacedPoints(d),H=!0,_=!1;let X=!!m.isCatmullRomCurve3&&m.closed;T=m.computeFrenetFrames(d,X),A=new P,R=new P,O=new P}_||(u=0,v=0,M=0,x=0);let U=o.extractPoints(l),q=U.shape,se=U.holes;if(!ir.isClockWise(q)){q=q.reverse();for(let X=0,C=se.length;X<C;X++){let B=se[X];ir.isClockWise(B)&&(se[X]=B.reverse())}}function te(X){let C=10000000000000001e-36,B=X[0];for(let $=1;$<=X.length;$++){let ee=$%X.length,Te=X[ee],we=Te.x-B.x,re=Te.y-B.y,Me=we*we+re*re,Se=Math.max(Math.abs(Te.x),Math.abs(Te.y),Math.abs(B.x),Math.abs(B.y));Me<=C*Se*Se?(X.splice(ee,1),$--):B=Te}}te(q),se.forEach(te);let Q=se.length,ne=q;for(let X=0;X<Q;X++){let C=se[X];q=q.concat(C)}function oe(X,C,B){return C||bt("ExtrudeGeometry: vec does not exist"),X.clone().addScaledVector(C,B)}let he=q.length;function K(X,C,B){let $,ee,Te,we=X.x-C.x,re=X.y-C.y,Me=B.x-X.x,Se=B.y-X.y,ge=we*we+re*re,Ee=we*Se-re*Me;if(Math.abs(Ee)>Number.EPSILON){let Le=Math.sqrt(ge),Ve=Math.sqrt(Me*Me+Se*Se),et=C.x-re/Le,tt=C.y+we/Le,ht=((B.x-Se/Ve-et)*Se-(B.y+Me/Ve-tt)*Me)/(we*Se-re*Me);$=et+we*ht-X.x,ee=tt+re*ht-X.y;let Xe=$*$+ee*ee;if(Xe<=2)return new Fe($,ee);Te=Math.sqrt(Xe/2)}else{let Le=!1;we>Number.EPSILON?Me>Number.EPSILON&&(Le=!0):we<-Number.EPSILON?Me<-Number.EPSILON&&(Le=!0):Math.sign(re)===Math.sign(Se)&&(Le=!0),Le?($=-re,ee=we,Te=Math.sqrt(ge)):($=we,ee=re,Te=Math.sqrt(ge/2))}return new Fe($/Te,ee/Te)}let fe=[];for(let X=0,C=ne.length,B=C-1,$=X+1;X<C;X++,B++,$++)B===C&&(B=0),$===C&&($=0),fe[X]=K(ne[X],ne[B],ne[$]);let me=[],ze,Oe,ue=fe.concat();for(let X=0,C=Q;X<C;X++){let B=se[X];ze=[];for(let $=0,ee=B.length,Te=ee-1,we=$+1;$<ee;$++,Te++,we++)Te===ee&&(Te=0),we===ee&&(we=0),ze[$]=K(B[$],B[Te],B[we]);me.push(ze),ue=ue.concat(ze)}if(u===0)Oe=ir.triangulateShape(ne,se);else{let X=[],C=[];for(let B=0;B<u;B++){let $=B/u,ee=v*Math.cos($*Math.PI/2),Te=M*Math.sin($*Math.PI/2)+x;for(let we=0,re=ne.length;we<re;we++){let Me=oe(ne[we],fe[we],Te);We(Me.x,Me.y,-ee),$===0&&X.push(Me)}for(let we=0,re=Q;we<re;we++){let Me=se[we];ze=me[we];let Se=[];for(let ge=0,Ee=Me.length;ge<Ee;ge++){let Le=oe(Me[ge],ze[ge],Te);We(Le.x,Le.y,-ee),$===0&&Se.push(Le)}$===0&&C.push(Se)}}Oe=ir.triangulateShape(X,C)}let xe=Oe.length,Re=M+x;for(let X=0;X<he;X++){let C=_?oe(q[X],ue[X],Re):q[X];H?(R.copy(T.normals[0]).multiplyScalar(C.x),A.copy(T.binormals[0]).multiplyScalar(C.y),O.copy(S[0]).add(R).add(A),We(O.x,O.y,O.z)):We(C.x,C.y,0)}for(let X=1;X<=d;X++)for(let C=0;C<he;C++){let B=_?oe(q[C],ue[C],Re):q[C];H?(R.copy(T.normals[X]).multiplyScalar(B.x),A.copy(T.binormals[X]).multiplyScalar(B.y),O.copy(S[X]).add(R).add(A),We(O.x,O.y,O.z)):We(B.x,B.y,f/d*X)}for(let X=u-1;X>=0;X--){let C=X/u,B=v*Math.cos(C*Math.PI/2),$=M*Math.sin(C*Math.PI/2)+x;for(let ee=0,Te=ne.length;ee<Te;ee++){let we=oe(ne[ee],fe[ee],$);We(we.x,we.y,f+B)}for(let ee=0,Te=se.length;ee<Te;ee++){let we=se[ee];ze=me[ee];for(let re=0,Me=we.length;re<Me;re++){let Se=oe(we[re],ze[re],$);H?We(Se.x,Se.y+S[d-1].y,S[d-1].x+B):We(Se.x,Se.y,f+B)}}}function Ue(X,C){let B=X.length;for(;--B>=0;){let $=B,ee=B-1;ee<0&&(ee=X.length-1);for(let Te=0,we=d+2*u;Te<we;Te++){let re=he*Te,Me=he*(Te+1);D(C+$+re,C+ee+re,C+ee+Me,C+$+Me)}}}function We(X,C,B){h.push(X),h.push(C),h.push(B)}function je(X,C,B){I(X),I(C),I(B);let $=i.length/3,ee=g.generateTopUV(n,i,$-3,$-2,$-1);ie(ee[0]),ie(ee[1]),ie(ee[2])}function D(X,C,B,$){I(X),I(C),I($),I(C),I(B),I($);let ee=i.length/3,Te=g.generateSideWallUV(n,i,ee-6,ee-3,ee-2,ee-1);ie(Te[0]),ie(Te[1]),ie(Te[3]),ie(Te[1]),ie(Te[2]),ie(Te[3])}function I(X){i.push(h[3*X+0]),i.push(h[3*X+1]),i.push(h[3*X+2])}function ie(X){s.push(X.x),s.push(X.y)}(function(){let X=i.length/3;if(_){let C=0,B=he*C;for(let $=0;$<xe;$++){let ee=Oe[$];je(ee[2]+B,ee[1]+B,ee[0]+B)}C=d+2*u,B=he*C;for(let $=0;$<xe;$++){let ee=Oe[$];je(ee[0]+B,ee[1]+B,ee[2]+B)}}else{for(let C=0;C<xe;C++){let B=Oe[C];je(B[2],B[1],B[0])}for(let C=0;C<xe;C++){let B=Oe[C];je(B[0]+he*d,B[1]+he*d,B[2]+he*d)}}n.addGroup(X,i.length/3-X,0)})(),function(){let X=i.length/3,C=0;Ue(ne,C),C+=ne.length;for(let B=0,$=se.length;B<$;B++){let ee=se[B];Ue(ee,C),C+=ee.length}n.addGroup(X,i.length/3-X,1)}()}this.setAttribute("position",new it(i,3)),this.setAttribute("uv",new it(s,2)),this.computeVertexNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n,i){if(i.shapes=[],Array.isArray(t))for(let s=0,a=t.length;s<a;s++){let o=t[s];i.shapes.push(o.uuid)}else i.shapes.push(t.uuid);return i.options=Object.assign({},n),n.extrudePath!==void 0&&(i.options.extrudePath=n.extrudePath.toJSON()),i}(this.parameters.shapes,this.parameters.options,e)}static fromJSON(e,t){let n=[];for(let s=0,a=e.shapes.length;s<a;s++){let o=t[e.shapes[s]];n.push(o)}let i=e.options.extrudePath;return i!==void 0&&(e.options.extrudePath=new Gc[i.type]().fromJSON(i)),new r(n,e.options)}},Qg={generateTopUV:function(r,e,t,n,i){let s=e[3*t],a=e[3*t+1],o=e[3*n],h=e[3*n+1],l=e[3*i],d=e[3*i+1];return[new Fe(s,a),new Fe(o,h),new Fe(l,d)]},generateSideWallUV:function(r,e,t,n,i,s){let a=e[3*t],o=e[3*t+1],h=e[3*t+2],l=e[3*n],d=e[3*n+1],f=e[3*n+2],_=e[3*i],v=e[3*i+1],M=e[3*i+2],x=e[3*s],u=e[3*s+1],m=e[3*s+2];return Math.abs(o-d)<Math.abs(a-l)?[new Fe(a,1-h),new Fe(l,1-f),new Fe(_,1-M),new Fe(x,1-m)]:[new Fe(o,1-h),new Fe(d,1-f),new Fe(v,1-M),new Fe(u,1-m)]}},jc=class r extends ts{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2;super([-1,n,0,1,n,0,-1,-n,0,1,-n,0,0,-1,n,0,1,n,0,-1,-n,0,1,-n,n,0,-1,n,0,1,-n,0,-1,-n,0,1],[0,11,5,0,5,1,0,1,7,0,7,10,0,10,11,1,5,9,5,11,4,11,10,2,10,7,6,7,1,8,3,9,4,3,4,2,3,2,6,3,6,8,3,8,9,4,9,5,2,4,11,6,2,10,8,6,7,9,8,1],e,t),this.type="IcosahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Xc=class r extends Nt{constructor(e=[new Fe(0,-.5),new Fe(.5,0),new Fe(0,.5)],t=12,n=0,i=2*Math.PI){super(),this.type="LatheGeometry",this.parameters={points:e,segments:t,phiStart:n,phiLength:i},t=Math.floor(t),i=Ut(i,0,2*Math.PI);let s=[],a=[],o=[],h=[],l=[],d=1/t,f=new P,_=new Fe,v=new P,M=new P,x=new P,u=0,m=0;for(let g=0;g<=e.length-1;g++)switch(g){case 0:u=e[g+1].x-e[g].x,m=e[g+1].y-e[g].y,v.x=1*m,v.y=-u,v.z=0*m,x.copy(v),v.normalize(),h.push(v.x,v.y,v.z);break;case e.length-1:h.push(x.x,x.y,x.z);break;default:u=e[g+1].x-e[g].x,m=e[g+1].y-e[g].y,v.x=1*m,v.y=-u,v.z=0*m,M.copy(v),v.x+=x.x,v.y+=x.y,v.z+=x.z,v.normalize(),h.push(v.x,v.y,v.z),x.copy(M)}for(let g=0;g<=t;g++){let S=n+g*d*i,T=Math.sin(S),A=Math.cos(S);for(let R=0;R<=e.length-1;R++){f.x=e[R].x*T,f.y=e[R].y,f.z=e[R].x*A,a.push(f.x,f.y,f.z),_.x=g/t,_.y=R/(e.length-1),o.push(_.x,_.y);let O=h[3*R+0]*T,H=h[3*R+1],U=h[3*R+0]*A;l.push(O,H,U)}}for(let g=0;g<t;g++)for(let S=0;S<e.length-1;S++){let T=S+g*e.length,A=T,R=T+e.length,O=T+e.length+1,H=T+1;s.push(A,R,H),s.push(O,H,R)}this.setIndex(s),this.setAttribute("position",new it(a,3)),this.setAttribute("uv",new it(o,2)),this.setAttribute("normal",new it(l,3))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.points,e.segments,e.phiStart,e.phiLength)}},qc=class r extends ts{constructor(e=1,t=0){super([1,0,0,-1,0,0,0,1,0,0,-1,0,0,0,1,0,0,-1],[0,2,4,0,4,3,0,3,5,0,5,2,1,2,5,1,5,3,1,3,4,1,4,2],e,t),this.type="OctahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},oi=class r extends Nt{constructor(e=1,t=1,n=1,i=1){super(),this.type="PlaneGeometry",this.parameters={width:e,height:t,widthSegments:n,heightSegments:i};let s=e/2,a=t/2,o=Math.floor(n),h=Math.floor(i),l=o+1,d=h+1,f=e/o,_=t/h,v=[],M=[],x=[],u=[];for(let m=0;m<d;m++){let g=m*_-a;for(let S=0;S<l;S++){let T=S*f-s;M.push(T,-g,0),x.push(0,0,1),u.push(S/o),u.push(1-m/h)}}for(let m=0;m<h;m++)for(let g=0;g<o;g++){let S=g+l*m,T=g+l*(m+1),A=g+1+l*(m+1),R=g+1+l*m;v.push(S,T,R),v.push(T,A,R)}this.setIndex(v),this.setAttribute("position",new it(M,3)),this.setAttribute("normal",new it(x,3)),this.setAttribute("uv",new it(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.widthSegments,e.heightSegments)}},Yc=class r extends Nt{constructor(e=.5,t=1,n=32,i=1,s=0,a=2*Math.PI){super(),this.type="RingGeometry",this.parameters={innerRadius:e,outerRadius:t,thetaSegments:n,phiSegments:i,thetaStart:s,thetaLength:a},n=Math.max(3,n);let o=[],h=[],l=[],d=[],f=e,_=(t-e)/(i=Math.max(1,i)),v=new P,M=new Fe;for(let x=0;x<=i;x++){for(let u=0;u<=n;u++){let m=s+u/n*a;v.x=f*Math.cos(m),v.y=f*Math.sin(m),h.push(v.x,v.y,v.z),l.push(0,0,1),M.x=(v.x/t+1)/2,M.y=(v.y/t+1)/2,d.push(M.x,M.y)}f+=_}for(let x=0;x<i;x++){let u=x*(n+1);for(let m=0;m<n;m++){let g=m+u,S=g,T=g+n+1,A=g+n+2,R=g+1;o.push(S,T,R),o.push(T,A,R)}}this.setIndex(o),this.setAttribute("position",new it(h,3)),this.setAttribute("normal",new it(l,3)),this.setAttribute("uv",new it(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.innerRadius,e.outerRadius,e.thetaSegments,e.phiSegments,e.thetaStart,e.thetaLength)}},Zc=class r extends Nt{constructor(e=new $o([new Fe(0,.5),new Fe(-.5,-.5),new Fe(.5,-.5)]),t=12){super(),this.type="ShapeGeometry",this.parameters={shapes:e,curveSegments:t};let n=[],i=[],s=[],a=[],o=0,h=0;if(Array.isArray(e)===!1)l(e);else for(let d=0;d<e.length;d++)l(e[d]),this.addGroup(o,h,d),o+=h,h=0;function l(d){let f=i.length/3,_=d.extractPoints(t),v=_.shape,M=_.holes;ir.isClockWise(v)===!1&&(v=v.reverse());for(let u=0,m=M.length;u<m;u++){let g=M[u];ir.isClockWise(g)===!0&&(M[u]=g.reverse())}let x=ir.triangulateShape(v,M);for(let u=0,m=M.length;u<m;u++){let g=M[u];v=v.concat(g)}for(let u=0,m=v.length;u<m;u++){let g=v[u];i.push(g.x,g.y,0),s.push(0,0,1),a.push(g.x,g.y)}for(let u=0,m=x.length;u<m;u++){let g=x[u],S=g[0]+f,T=g[1]+f,A=g[2]+f;n.push(S,T,A),h+=3}}this.setIndex(n),this.setAttribute("position",new it(i,3)),this.setAttribute("normal",new it(s,3)),this.setAttribute("uv",new it(a,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n){if(n.shapes=[],Array.isArray(t))for(let i=0,s=t.length;i<s;i++){let a=t[i];n.shapes.push(a.uuid)}else n.shapes.push(t.uuid);return n}(this.parameters.shapes,e)}static fromJSON(e,t){let n=[];for(let i=0,s=e.shapes.length;i<s;i++){let a=t[e.shapes[i]];n.push(a)}return new r(n,e.curveSegments)}},Jc=class r extends Nt{constructor(e=1,t=32,n=16,i=0,s=2*Math.PI,a=0,o=Math.PI){super(),this.type="SphereGeometry",this.parameters={radius:e,widthSegments:t,heightSegments:n,phiStart:i,phiLength:s,thetaStart:a,thetaLength:o},t=Math.max(3,Math.floor(t)),n=Math.max(2,Math.floor(n));let h=Math.min(a+o,Math.PI),l=0,d=[],f=new P,_=new P,v=[],M=[],x=[],u=[];for(let m=0;m<=n;m++){let g=[],S=m/n,T=0;m===0&&a===0?T=.5/t:m===n&&h===Math.PI&&(T=-.5/t);for(let A=0;A<=t;A++){let R=A/t;f.x=-e*Math.cos(i+R*s)*Math.sin(a+S*o),f.y=e*Math.cos(a+S*o),f.z=e*Math.sin(i+R*s)*Math.sin(a+S*o),M.push(f.x,f.y,f.z),_.copy(f).normalize(),x.push(_.x,_.y,_.z),u.push(R+T,1-S),g.push(l++)}d.push(g)}for(let m=0;m<n;m++)for(let g=0;g<t;g++){let S=d[m][g+1],T=d[m][g],A=d[m+1][g],R=d[m+1][g+1];(m!==0||a>0)&&v.push(S,T,R),(m!==n-1||h<Math.PI)&&v.push(T,A,R)}this.setIndex(v),this.setAttribute("position",new it(M,3)),this.setAttribute("normal",new it(x,3)),this.setAttribute("uv",new it(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.widthSegments,e.heightSegments,e.phiStart,e.phiLength,e.thetaStart,e.thetaLength)}},Kc=class r extends ts{constructor(e=1,t=0){super([1,1,1,-1,-1,1,-1,1,-1,1,-1,-1],[2,1,0,0,3,2,1,3,0,2,3,1],e,t),this.type="TetrahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},$c=class r extends Nt{constructor(e=1,t=.4,n=12,i=48,s=2*Math.PI,a=0,o=2*Math.PI){super(),this.type="TorusGeometry",this.parameters={radius:e,tube:t,radialSegments:n,tubularSegments:i,arc:s,thetaStart:a,thetaLength:o},n=Math.floor(n),i=Math.floor(i);let h=[],l=[],d=[],f=[],_=new P,v=new P,M=new P;for(let x=0;x<=n;x++){let u=a+x/n*o;for(let m=0;m<=i;m++){let g=m/i*s;v.x=(e+t*Math.cos(u))*Math.cos(g),v.y=(e+t*Math.cos(u))*Math.sin(g),v.z=t*Math.sin(u),l.push(v.x,v.y,v.z),_.x=e*Math.cos(g),_.y=e*Math.sin(g),M.subVectors(v,_).normalize(),d.push(M.x,M.y,M.z),f.push(m/i),f.push(x/n)}}for(let x=1;x<=n;x++)for(let u=1;u<=i;u++){let m=(i+1)*x+u-1,g=(i+1)*(x-1)+u-1,S=(i+1)*(x-1)+u,T=(i+1)*x+u;h.push(m,g,T),h.push(g,S,T)}this.setIndex(h),this.setAttribute("position",new it(l,3)),this.setAttribute("normal",new it(d,3)),this.setAttribute("uv",new it(f,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.radialSegments,e.tubularSegments,e.arc)}},Qc=class r extends Nt{constructor(e=1,t=.4,n=64,i=8,s=2,a=3){super(),this.type="TorusKnotGeometry",this.parameters={radius:e,tube:t,tubularSegments:n,radialSegments:i,p:s,q:a},n=Math.floor(n),i=Math.floor(i);let o=[],h=[],l=[],d=[],f=new P,_=new P,v=new P,M=new P,x=new P,u=new P,m=new P;for(let S=0;S<=n;++S){let T=S/n*s*Math.PI*2;g(T,s,a,e,v),g(T+.01,s,a,e,M),u.subVectors(M,v),m.addVectors(M,v),x.crossVectors(u,m),m.crossVectors(x,u),x.normalize(),m.normalize();for(let A=0;A<=i;++A){let R=A/i*Math.PI*2,O=-t*Math.cos(R),H=t*Math.sin(R);f.x=v.x+(O*m.x+H*x.x),f.y=v.y+(O*m.y+H*x.y),f.z=v.z+(O*m.z+H*x.z),h.push(f.x,f.y,f.z),_.subVectors(f,v).normalize(),l.push(_.x,_.y,_.z),d.push(S/n),d.push(A/i)}}for(let S=1;S<=n;S++)for(let T=1;T<=i;T++){let A=(i+1)*(S-1)+(T-1),R=(i+1)*S+(T-1),O=(i+1)*S+T,H=(i+1)*(S-1)+T;o.push(A,R,H),o.push(R,O,H)}function g(S,T,A,R,O){let H=Math.cos(S),U=Math.sin(S),q=A/T*S,se=Math.cos(q);O.x=R*(2+se)*.5*H,O.y=R*(2+se)*U*.5,O.z=R*Math.sin(q)*.5}this.setIndex(o),this.setAttribute("position",new it(h,3)),this.setAttribute("normal",new it(l,3)),this.setAttribute("uv",new it(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.tubularSegments,e.radialSegments,e.p,e.q)}},eh=class r extends Nt{constructor(e=new As(new P(-1,-1,0),new P(-1,1,0),new P(1,1,0)),t=64,n=1,i=8,s=!1){super(),this.type="TubeGeometry",this.parameters={path:e,tubularSegments:t,radius:n,radialSegments:i,closed:s};let a=e.computeFrenetFrames(t,s);this.tangents=a.tangents,this.normals=a.normals,this.binormals=a.binormals;let o=new P,h=new P,l=new Fe,d=new P,f=[],_=[],v=[],M=[];function x(u){d=e.getPointAt(u/t,d);let m=a.normals[u],g=a.binormals[u];for(let S=0;S<=i;S++){let T=S/i*Math.PI*2,A=Math.sin(T),R=-Math.cos(T);h.x=R*m.x+A*g.x,h.y=R*m.y+A*g.y,h.z=R*m.z+A*g.z,h.normalize(),_.push(h.x,h.y,h.z),o.x=d.x+n*h.x,o.y=d.y+n*h.y,o.z=d.z+n*h.z,f.push(o.x,o.y,o.z)}}(function(){for(let u=0;u<t;u++)x(u);x(s===!1?t:0),function(){for(let u=0;u<=t;u++)for(let m=0;m<=i;m++)l.x=u/t,l.y=m/i,v.push(l.x,l.y)}(),function(){for(let u=1;u<=t;u++)for(let m=1;m<=i;m++){let g=(i+1)*(u-1)+(m-1),S=(i+1)*u+(m-1),T=(i+1)*u+m,A=(i+1)*(u-1)+m;M.push(g,S,A),M.push(S,T,A)}}()})(),this.setIndex(M),this.setAttribute("position",new it(f,3)),this.setAttribute("normal",new it(_,3)),this.setAttribute("uv",new it(v,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return e.path=this.parameters.path.toJSON(),e}static fromJSON(e){return new r(new Gc[e.path.type]().fromJSON(e.path),e.tubularSegments,e.radius,e.radialSegments,e.closed)}},th=class extends Nt{constructor(e=null){if(super(),this.type="WireframeGeometry",this.parameters={geometry:e},e!==null){let t=[],n=new Set,i=new P,s=new P;if(e.index!==null){let a=e.attributes.position,o=e.index,h=e.groups;h.length===0&&(h=[{start:0,count:o.count,materialIndex:0}]);for(let l=0,d=h.length;l<d;++l){let f=h[l],_=f.start;for(let v=_,M=_+f.count;v<M;v+=3)for(let x=0;x<3;x++){let u=o.getX(v+x),m=o.getX(v+(x+1)%3);i.fromBufferAttribute(a,u),s.fromBufferAttribute(a,m),im(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}}else{let a=e.attributes.position;for(let o=0,h=a.count/3;o<h;o++)for(let l=0;l<3;l++){let d=3*o+l,f=3*o+(l+1)%3;i.fromBufferAttribute(a,d),s.fromBufferAttribute(a,f),im(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}this.setAttribute("position",new it(t,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}};function im(r,e,t){let n=`${r.x},${r.y},${r.z}-${e.x},${e.y},${e.z}`,i=`${e.x},${e.y},${e.z}-${r.x},${r.y},${r.z}`;return t.has(n)!==!0&&t.has(i)!==!0&&(t.add(n),t.add(i),!0)}var V_=Object.freeze({__proto__:null,BoxGeometry:Wn,CapsuleGeometry:Uc,CircleGeometry:Nc,ConeGeometry:Fc,CylinderGeometry:Xo,DodecahedronGeometry:Oc,EdgesGeometry:Bc,ExtrudeGeometry:Wc,IcosahedronGeometry:jc,LatheGeometry:Xc,OctahedronGeometry:qc,PlaneGeometry:oi,PolyhedronGeometry:ts,RingGeometry:Yc,ShapeGeometry:Zc,SphereGeometry:Jc,TetrahedronGeometry:Kc,TorusGeometry:$c,TorusKnotGeometry:Qc,TubeGeometry:eh,WireframeGeometry:th});function ks(r){let e={};for(let t in r){e[t]={};for(let n in r[t]){let i=r[t][n];i&&(i.isColor||i.isMatrix3||i.isMatrix4||i.isVector2||i.isVector3||i.isVector4||i.isTexture||i.isQuaternion)?i.isRenderTargetTexture?(_t("UniformsUtils: Textures of render targets cannot be cloned via cloneUniforms() or mergeUniforms()."),e[t][n]=null):e[t][n]=i.clone():Array.isArray(i)?e[t][n]=i.slice():e[t][n]=i}}return e}function Qn(r){let e={};for(let t=0;t<r.length;t++){let n=ks(r[t]);for(let i in n)e[i]=n[i]}return e}function gp(r){let e=r.getRenderTarget();return e===null?r.outputColorSpace:e.isXRRenderTarget===!0?e.texture.colorSpace:Xt.workingColorSpace}var n0={clone:ks,merge:Qn},li=class extends ji{constructor(e){super(),this.isShaderMaterial=!0,this.type="ShaderMaterial",this.defines={},this.uniforms={},this.uniformsGroups=[],this.vertexShader=`void main() {
	gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
}`,this.fragmentShader=`void main() {
	gl_FragColor = vec4( 1.0, 0.0, 0.0, 1.0 );
}`,this.linewidth=1,this.wireframe=!1,this.wireframeLinewidth=1,this.fog=!1,this.lights=!1,this.clipping=!1,this.forceSinglePass=!0,this.extensions={clipCullDistance:!1,multiDraw:!1},this.defaultAttributeValues={color:[1,1,1],uv:[0,0],uv1:[0,0]},this.index0AttributeName=void 0,this.uniformsNeedUpdate=!1,this.glslVersion=null,e!==void 0&&this.setValues(e)}copy(e){return super.copy(e),this.fragmentShader=e.fragmentShader,this.vertexShader=e.vertexShader,this.uniforms=ks(e.uniforms),this.uniformsGroups=function(t){let n=[];for(let i=0;i<t.length;i++)n.push(t[i].clone());return n}(e.uniformsGroups),this.defines=Object.assign({},e.defines),this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.fog=e.fog,this.lights=e.lights,this.clipping=e.clipping,this.extensions=Object.assign({},e.extensions),this.glslVersion=e.glslVersion,this.defaultAttributeValues=Object.assign({},e.defaultAttributeValues),this.index0AttributeName=e.index0AttributeName,this.uniformsNeedUpdate=e.uniformsNeedUpdate,this}toJSON(e){let t=super.toJSON(e);t.glslVersion=this.glslVersion,t.uniforms={};for(let i in this.uniforms){let s=this.uniforms[i].value;s&&s.isTexture?t.uniforms[i]={type:"t",value:s.toJSON(e).uuid}:s&&s.isColor?t.uniforms[i]={type:"c",value:s.getHex()}:s&&s.isVector2?t.uniforms[i]={type:"v2",value:s.toArray()}:s&&s.isVector3?t.uniforms[i]={type:"v3",value:s.toArray()}:s&&s.isVector4?t.uniforms[i]={type:"v4",value:s.toArray()}:s&&s.isMatrix3?t.uniforms[i]={type:"m3",value:s.toArray()}:s&&s.isMatrix4?t.uniforms[i]={type:"m4",value:s.toArray()}:t.uniforms[i]={value:s}}Object.keys(this.defines).length>0&&(t.defines=this.defines),t.vertexShader=this.vertexShader,t.fragmentShader=this.fragmentShader,t.lights=this.lights,t.clipping=this.clipping;let n={};for(let i in this.extensions)this.extensions[i]===!0&&(n[i]=!0);return Object.keys(n).length>0&&(t.extensions=n),t}},nh=class extends li{constructor(e){super(e),this.isRawShaderMaterial=!0,this.type="RawShaderMaterial"}},jn=class extends ji{constructor(e){super(),this.isMeshStandardMaterial=!0,this.type="MeshStandardMaterial",this.defines={STANDARD:""},this.color=new Je(16777215),this.roughness=1,this.metalness=0,this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new Je(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Fe(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.roughnessMap=null,this.metalnessMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new zn,this.envMapIntensity=1,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.defines={STANDARD:""},this.color.copy(e.color),this.roughness=e.roughness,this.metalness=e.metalness,this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.roughnessMap=e.roughnessMap,this.metalnessMap=e.metalnessMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.envMapIntensity=e.envMapIntensity,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}};var Cs=class extends ji{constructor(e){super(),this.isMeshLambertMaterial=!0,this.type="MeshLambertMaterial",this.color=new Je(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new Je(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Fe(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new zn,this.combine=0,this.reflectivity=1,this.envMapIntensity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.envMapIntensity=e.envMapIntensity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}},ih=class extends ji{constructor(e){super(),this.isMeshDepthMaterial=!0,this.type="MeshDepthMaterial",this.depthPacking=3200,this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.wireframe=!1,this.wireframeLinewidth=1,this.setValues(e)}copy(e){return super.copy(e),this.depthPacking=e.depthPacking,this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this}},rh=class extends ji{constructor(e){super(),this.isMeshDistanceMaterial=!0,this.type="MeshDistanceMaterial",this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.setValues(e)}copy(e){return super.copy(e),this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this}};function xc(r,e){return r&&r.constructor!==e?typeof e.BYTES_PER_ELEMENT=="number"?new e(r):Array.prototype.slice.call(r):r}var ns=class{constructor(e,t,n,i){this.parameterPositions=e,this._cachedIndex=0,this.resultBuffer=i!==void 0?i:new t.constructor(n),this.sampleValues=t,this.valueSize=n,this.settings=null,this.DefaultSettings_={}}evaluate(e){let t=this.parameterPositions,n=this._cachedIndex,i=t[n],s=t[n-1];n:{e:{let a;t:{i:if(!(e<i)){for(let o=n+2;;){if(i===void 0){if(e<s)break i;return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}if(n===o)break;if(s=i,i=t[++n],e<i)break e}a=t.length;break t}if(!(e>=s)){let o=t[1];e<o&&(n=2,s=o);for(let h=n-2;;){if(s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(n===h)break;if(i=s,s=t[--n-1],e>=s)break e}a=n,n=0;break t}break n}for(;n<a;){let o=n+a>>>1;e<t[o]?a=o:n=o+1}if(i=t[n],s=t[n-1],s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(i===void 0)return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}this._cachedIndex=n,this.intervalChanged_(n,s,i)}return this.interpolate_(n,s,e,i)}getSettings_(){return this.settings||this.DefaultSettings_}copySampleValue_(e){let t=this.resultBuffer,n=this.sampleValues,i=this.valueSize,s=e*i;for(let a=0;a!==i;++a)t[a]=n[s+a];return t}interpolate_(){throw new Error("call to abstract method")}intervalChanged_(){}},sh=class extends ns{constructor(e,t,n,i){super(e,t,n,i),this._weightPrev=-0,this._offsetPrev=-0,this._weightNext=-0,this._offsetNext=-0,this.DefaultSettings_={endingStart:Qu,endingEnd:Qu}}intervalChanged_(e,t,n){let i=this.parameterPositions,s=e-2,a=e+1,o=i[s],h=i[a];if(o===void 0)switch(this.getSettings_().endingStart){case ed:s=e,o=2*t-n;break;case td:s=i.length-2,o=t+i[s]-i[s+1];break;default:s=e,o=n}if(h===void 0)switch(this.getSettings_().endingEnd){case ed:a=e,h=2*n-t;break;case td:a=1,h=n+i[1]-i[0];break;default:a=e-1,h=t}let l=.5*(n-t),d=this.valueSize;this._weightPrev=l/(t-o),this._weightNext=l/(h-n),this._offsetPrev=s*d,this._offsetNext=a*d}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=this._offsetPrev,f=this._offsetNext,_=this._weightPrev,v=this._weightNext,M=(n-t)/(i-t),x=M*M,u=x*M,m=-_*u+2*_*x-_*M,g=(1+_)*u+(-1.5-2*_)*x+(-.5+_)*M+1,S=(-1-v)*u+(1.5+v)*x+.5*M,T=v*u-v*x;for(let A=0;A!==o;++A)s[A]=m*a[d+A]+g*a[l+A]+S*a[h+A]+T*a[f+A];return s}},ah=class extends ns{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=(n-t)/(i-t),f=1-d;for(let _=0;_!==o;++_)s[_]=a[l+_]*f+a[h+_]*d;return s}},oh=class extends ns{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e){return this.copySampleValue_(e-1)}},lh=class extends ns{interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=e*o,l=h-o,d=this.settings||this.DefaultSettings_,f=d.inTangents,_=d.outTangents;if(!f||!_){let x=(n-t)/(i-t),u=1-x;for(let m=0;m!==o;++m)s[m]=a[l+m]*u+a[h+m]*x;return s}let v=2*o,M=e-1;for(let x=0;x!==o;++x){let u=a[l+x],m=a[h+x],g=M*v+2*x,S=_[g],T=_[g+1],A=e*v+2*x,R=f[A],O=f[A+1],H,U,q,se,te,Q=(n-t)/(i-t);for(let ne=0;ne<8;ne++){H=Q*Q,U=H*Q,q=1-Q,se=q*q,te=se*q;let oe=te*t+3*se*Q*S+3*q*H*R+U*i-n;if(Math.abs(oe)<1e-10)break;let he=3*se*(S-t)+6*q*Q*(R-S)+3*H*(i-R);if(Math.abs(he)<1e-10)break;Q-=oe/he,Q=Math.max(0,Math.min(1,Q))}s[x]=te*u+3*se*Q*T+3*q*H*O+U*m}return s}},bi=class{constructor(e,t,n,i){if(e===void 0)throw new Error("THREE.KeyframeTrack: track name is undefined");if(t===void 0||t.length===0)throw new Error("THREE.KeyframeTrack: no keyframes in track named "+e);this.name=e,this.times=xc(t,this.TimeBufferType),this.values=xc(n,this.ValueBufferType),this.setInterpolation(i||this.DefaultInterpolation)}static toJSON(e){let t=e.constructor,n;if(t.toJSON!==this.toJSON)n=t.toJSON(e);else{n={name:e.name,times:xc(e.times,Array),values:xc(e.values,Array)};let i=e.getInterpolation();i!==e.DefaultInterpolation&&(n.interpolation=i)}return n.type=e.ValueTypeName,n}InterpolantFactoryMethodDiscrete(e){return new oh(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodLinear(e){return new ah(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodSmooth(e){return new sh(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodBezier(e){let t=new lh(this.times,this.values,this.getValueSize(),e);return this.settings&&(t.settings=this.settings),t}setInterpolation(e){let t;switch(e){case Uo:t=this.InterpolantFactoryMethodDiscrete;break;case wc:t=this.InterpolantFactoryMethodLinear;break;case bc:t=this.InterpolantFactoryMethodSmooth;break;case $u:t=this.InterpolantFactoryMethodBezier}if(t===void 0){let n="unsupported interpolation for "+this.ValueTypeName+" keyframe track named "+this.name;if(this.createInterpolant===void 0){if(e===this.DefaultInterpolation)throw new Error(n);this.setInterpolation(this.DefaultInterpolation)}return _t("KeyframeTrack:",n),this}return this.createInterpolant=t,this}getInterpolation(){switch(this.createInterpolant){case this.InterpolantFactoryMethodDiscrete:return Uo;case this.InterpolantFactoryMethodLinear:return wc;case this.InterpolantFactoryMethodSmooth:return bc;case this.InterpolantFactoryMethodBezier:return $u}}getValueSize(){return this.values.length/this.times.length}shift(e){if(e!==0){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]+=e}return this}scale(e){if(e!==1){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]*=e}return this}trim(e,t){let n=this.times,i=n.length,s=0,a=i-1;for(;s!==i&&n[s]<e;)++s;for(;a!==-1&&n[a]>t;)--a;if(++a,s!==0||a!==i){s>=a&&(a=Math.max(a,1),s=a-1);let o=this.getValueSize();this.times=n.slice(s,a),this.values=this.values.slice(s*o,a*o)}return this}validate(){let e=!0,t=this.getValueSize();t-Math.floor(t)!==0&&(bt("KeyframeTrack: Invalid value size in track.",this),e=!1);let n=this.times,i=this.values,s=n.length;s===0&&(bt("KeyframeTrack: Track is empty.",this),e=!1);let a=null;for(let o=0;o!==s;o++){let h=n[o];if(typeof h=="number"&&isNaN(h)){bt("KeyframeTrack: Time is not a valid number.",this,o,h),e=!1;break}if(a!==null&&a>h){bt("KeyframeTrack: Out of order keys.",this,o,h,a),e=!1;break}a=h}if(i!==void 0&&Sg(i))for(let o=0,h=i.length;o!==h;++o){let l=i[o];if(isNaN(l)){bt("KeyframeTrack: Value is not a valid number.",this,o,l),e=!1;break}}return e}optimize(){let e=this.times.slice(),t=this.values.slice(),n=this.getValueSize(),i=this.getInterpolation()===bc,s=e.length-1,a=1;for(let o=1;o<s;++o){let h=!1,l=e[o];if(l!==e[o+1]&&(o!==1||l!==e[0]))if(i)h=!0;else{let d=o*n,f=d-n,_=d+n;for(let v=0;v!==n;++v){let M=t[d+v];if(M!==t[f+v]||M!==t[_+v]){h=!0;break}}}if(h){if(o!==a){e[a]=e[o];let d=o*n,f=a*n;for(let _=0;_!==n;++_)t[f+_]=t[d+_]}++a}}if(s>0){e[a]=e[s];for(let o=s*n,h=a*n,l=0;l!==n;++l)t[h+l]=t[o+l];++a}return a!==e.length?(this.times=e.slice(0,a),this.values=t.slice(0,a*n)):(this.times=e,this.values=t),this}clone(){let e=this.times.slice(),t=this.values.slice(),n=new this.constructor(this.name,e,t);return n.createInterpolant=this.createInterpolant,n}};bi.prototype.ValueTypeName="",bi.prototype.TimeBufferType=Float32Array,bi.prototype.ValueBufferType=Float32Array,bi.prototype.DefaultInterpolation=wc;var Zr=class extends bi{constructor(e,t,n){super(e,t,n)}};Zr.prototype.ValueTypeName="bool",Zr.prototype.ValueBufferType=Array,Zr.prototype.DefaultInterpolation=Uo,Zr.prototype.InterpolantFactoryMethodLinear=void 0,Zr.prototype.InterpolantFactoryMethodSmooth=void 0;var ch=class extends bi{constructor(e,t,n,i){super(e,t,n,i)}};ch.prototype.ValueTypeName="color";var hh=class extends bi{constructor(e,t,n,i){super(e,t,n,i)}};hh.prototype.ValueTypeName="number";var uh=class extends ns{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,h=(n-t)/(i-t),l=e*o;for(let d=l+o;l!==d;l+=4)pn.slerpFlat(s,0,a,l-o,a,l,h);return s}},nl=class extends bi{constructor(e,t,n,i){super(e,t,n,i)}InterpolantFactoryMethodLinear(e){return new uh(this.times,this.values,this.getValueSize(),e)}};nl.prototype.ValueTypeName="quaternion",nl.prototype.InterpolantFactoryMethodSmooth=void 0;var Jr=class extends bi{constructor(e,t,n){super(e,t,n)}};Jr.prototype.ValueTypeName="string",Jr.prototype.ValueBufferType=Array,Jr.prototype.DefaultInterpolation=Uo,Jr.prototype.InterpolantFactoryMethodLinear=void 0,Jr.prototype.InterpolantFactoryMethodSmooth=void 0;var dh=class extends bi{constructor(e,t,n,i){super(e,t,n,i)}};dh.prototype.ValueTypeName="vector";var Sc={enabled:!1,files:{},add:function(r,e){this.enabled!==!1&&(rm(r)||(this.files[r]=e))},get:function(r){if(this.enabled!==!1&&!rm(r))return this.files[r]},remove:function(r){delete this.files[r]},clear:function(){this.files={}}};function rm(r){try{let e=r.slice(r.indexOf(":")+1);return new URL(e).protocol==="blob:"}catch{return!1}}var ph=class{constructor(e,t,n){let i=this,s,a=!1,o=0,h=0,l=[];this.onStart=void 0,this.onLoad=e,this.onProgress=t,this.onError=n,this._abortController=null,this.itemStart=function(d){h++,a===!1&&i.onStart!==void 0&&i.onStart(d,o,h),a=!0},this.itemEnd=function(d){o++,i.onProgress!==void 0&&i.onProgress(d,o,h),o===h&&(a=!1,i.onLoad!==void 0&&i.onLoad())},this.itemError=function(d){i.onError!==void 0&&i.onError(d)},this.resolveURL=function(d){return s?s(d):d},this.setURLModifier=function(d){return s=d,this},this.addHandler=function(d,f){return l.push(d,f),this},this.removeHandler=function(d){let f=l.indexOf(d);return f!==-1&&l.splice(f,2),this},this.getHandler=function(d){for(let f=0,_=l.length;f<_;f+=2){let v=l[f],M=l[f+1];if(v.global&&(v.lastIndex=0),v.test(d))return M}return null},this.abort=function(){return this.abortController.abort(),this._abortController=null,this}}get abortController(){return this._abortController||(this._abortController=new AbortController),this._abortController}},i0=new ph,Da=class{constructor(e){this.manager=e!==void 0?e:i0,this.crossOrigin="anonymous",this.withCredentials=!1,this.path="",this.resourcePath="",this.requestHeader={},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}load(){}loadAsync(e,t){let n=this;return new Promise(function(i,s){n.load(e,i,t,s)})}parse(){}setCrossOrigin(e){return this.crossOrigin=e,this}setWithCredentials(e){return this.withCredentials=e,this}setPath(e){return this.path=e,this}setResourcePath(e){return this.resourcePath=e,this}setRequestHeader(e){return this.requestHeader=e,this}abort(){return this}};Da.DEFAULT_MATERIAL_NAME="__DEFAULT";var _a=new WeakMap,fh=class extends Da{constructor(e){super(e)}load(e,t,n,i){this.path!==void 0&&(e=this.path+e),e=this.manager.resolveURL(e);let s=this,a=Sc.get(`image:${e}`);if(a!==void 0){if(a.complete===!0)s.manager.itemStart(e),setTimeout(function(){t&&t(a),s.manager.itemEnd(e)},0);else{let f=_a.get(a);f===void 0&&(f=[],_a.set(a,f)),f.push({onLoad:t,onError:i})}return a}let o=Ta("img");function h(){d(),t&&t(this);let f=_a.get(this)||[];for(let _=0;_<f.length;_++){let v=f[_];v.onLoad&&v.onLoad(this)}_a.delete(this),s.manager.itemEnd(e)}function l(f){d(),i&&i(f),Sc.remove(`image:${e}`);let _=_a.get(this)||[];for(let v=0;v<_.length;v++){let M=_[v];M.onError&&M.onError(f)}_a.delete(this),s.manager.itemError(e),s.manager.itemEnd(e)}function d(){o.removeEventListener("load",h,!1),o.removeEventListener("error",l,!1)}return o.addEventListener("load",h,!1),o.addEventListener("error",l,!1),e.slice(0,5)!=="data:"&&this.crossOrigin!==void 0&&(o.crossOrigin=this.crossOrigin),Sc.add(`image:${e}`,o),s.manager.itemStart(e),o.src=e,o}};var Ps=class extends Da{constructor(e){super(e)}load(e,t,n,i){let s=new $n,a=new fh(this.manager);return a.setCrossOrigin(this.crossOrigin),a.setPath(this.path),a.load(e,function(o){s.image=o,s.needsUpdate=!0,t!==void 0&&t(s)},n,i),s}},Is=class extends Tn{constructor(e,t=1){super(),this.isLight=!0,this.type="Light",this.color=new Je(e),this.intensity=t}dispose(){this.dispatchEvent({type:"dispose"})}copy(e,t){return super.copy(e,t),this.color.copy(e.color),this.intensity=e.intensity,this}toJSON(e){let t=super.toJSON(e);return t.object.color=this.color.getHex(),t.object.intensity=this.intensity,t}},Ls=class extends Is{constructor(e,t,n){super(e,n),this.isHemisphereLight=!0,this.type="HemisphereLight",this.position.copy(Tn.DEFAULT_UP),this.updateMatrix(),this.groundColor=new Je(t)}copy(e,t){return super.copy(e,t),this.groundColor.copy(e.groundColor),this}toJSON(e){let t=super.toJSON(e);return t.object.groundColor=this.groundColor.getHex(),t}},Ju=new ct,sm=new P,am=new P,mh=class{constructor(e){this.camera=e,this.intensity=1,this.bias=0,this.biasNode=null,this.normalBias=0,this.radius=1,this.blurSamples=8,this.mapSize=new Fe(512,512),this.mapType=Ti,this.map=null,this.mapPass=null,this.matrix=new ct,this.autoUpdate=!0,this.needsUpdate=!1,this._frustum=new $r,this._frameExtents=new Fe(1,1),this._viewportCount=1,this._viewports=[new an(0,0,1,1)]}getViewportCount(){return this._viewportCount}getFrustum(){return this._frustum}updateMatrices(e){let t=this.camera,n=this.matrix;sm.setFromMatrixPosition(e.matrixWorld),t.position.copy(sm),am.setFromMatrixPosition(e.target.matrixWorld),t.lookAt(am),t.updateMatrixWorld(),Ju.multiplyMatrices(t.projectionMatrix,t.matrixWorldInverse),this._frustum.setFromProjectionMatrix(Ju,t.coordinateSystem,t.reversedDepth),t.coordinateSystem===Ea||t.reversedDepth?n.set(.5,0,0,.5,0,.5,0,.5,0,0,1,0,0,0,0,1):n.set(.5,0,0,.5,0,.5,0,.5,0,0,.5,.5,0,0,0,1),n.multiply(Ju)}getViewport(e){return this._viewports[e]}getFrameExtents(){return this._frameExtents}dispose(){this.map&&this.map.dispose(),this.mapPass&&this.mapPass.dispose()}copy(e){return this.camera=e.camera.clone(),this.intensity=e.intensity,this.bias=e.bias,this.radius=e.radius,this.autoUpdate=e.autoUpdate,this.needsUpdate=e.needsUpdate,this.normalBias=e.normalBias,this.blurSamples=e.blurSamples,this.mapSize.copy(e.mapSize),this.biasNode=e.biasNode,this}clone(){return new this.constructor().copy(this)}toJSON(){let e={};return this.intensity!==1&&(e.intensity=this.intensity),this.bias!==0&&(e.bias=this.bias),this.normalBias!==0&&(e.normalBias=this.normalBias),this.radius!==1&&(e.radius=this.radius),this.mapSize.x===512&&this.mapSize.y===512||(e.mapSize=this.mapSize.toArray()),e.camera=this.camera.toJSON(!1).object,delete e.camera.matrix,e}},yc=new P,Mc=new pn,nr=new P,is=class extends Tn{constructor(){super(),this.isCamera=!0,this.type="Camera",this.matrixWorldInverse=new ct,this.projectionMatrix=new ct,this.projectionMatrixInverse=new ct,this.coordinateSystem=Lr,this._reversedDepth=!1}get reversedDepth(){return this._reversedDepth}copy(e,t){return super.copy(e,t),this.matrixWorldInverse.copy(e.matrixWorldInverse),this.projectionMatrix.copy(e.projectionMatrix),this.projectionMatrixInverse.copy(e.projectionMatrixInverse),this.coordinateSystem=e.coordinateSystem,this}getWorldDirection(e){return super.getWorldDirection(e).negate()}updateMatrixWorld(e){super.updateMatrixWorld(e),this.matrixWorld.decompose(yc,Mc,nr),nr.x===1&&nr.y===1&&nr.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(yc,Mc,nr.set(1,1,1)).invert()}updateWorldMatrix(e,t){super.updateWorldMatrix(e,t),this.matrixWorld.decompose(yc,Mc,nr),nr.x===1&&nr.y===1&&nr.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(yc,Mc,nr.set(1,1,1)).invert()}clone(){return new this.constructor().copy(this)}},Yr=new P,om=new Fe,lm=new Fe,Pn=class extends is{constructor(e=50,t=1,n=.1,i=2e3){super(),this.isPerspectiveCamera=!0,this.type="PerspectiveCamera",this.fov=e,this.zoom=1,this.near=n,this.far=i,this.focus=10,this.aspect=t,this.view=null,this.filmGauge=35,this.filmOffset=0,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.fov=e.fov,this.zoom=e.zoom,this.near=e.near,this.far=e.far,this.focus=e.focus,this.aspect=e.aspect,this.view=e.view===null?null:Object.assign({},e.view),this.filmGauge=e.filmGauge,this.filmOffset=e.filmOffset,this}setFocalLength(e){let t=.5*this.getFilmHeight()/e;this.fov=2*Aa*Math.atan(t),this.updateProjectionMatrix()}getFocalLength(){let e=Math.tan(.5*Ma*this.fov);return .5*this.getFilmHeight()/e}getEffectiveFOV(){return 2*Aa*Math.atan(Math.tan(.5*Ma*this.fov)/this.zoom)}getFilmWidth(){return this.filmGauge*Math.min(this.aspect,1)}getFilmHeight(){return this.filmGauge/Math.max(this.aspect,1)}getViewBounds(e,t,n){Yr.set(-1,-1,.5).applyMatrix4(this.projectionMatrixInverse),t.set(Yr.x,Yr.y).multiplyScalar(-e/Yr.z),Yr.set(1,1,.5).applyMatrix4(this.projectionMatrixInverse),n.set(Yr.x,Yr.y).multiplyScalar(-e/Yr.z)}getViewSize(e,t){return this.getViewBounds(e,om,lm),t.subVectors(lm,om)}setViewOffset(e,t,n,i,s,a){this.aspect=e/t,this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=this.near,t=e*Math.tan(.5*Ma*this.fov)/this.zoom,n=2*t,i=this.aspect*n,s=-.5*i,a=this.view;if(this.view!==null&&this.view.enabled){let h=a.fullWidth,l=a.fullHeight;s+=a.offsetX*i/h,t-=a.offsetY*n/l,i*=a.width/h,n*=a.height/l}let o=this.filmOffset;o!==0&&(s+=e*o/this.getFilmWidth()),this.projectionMatrix.makePerspective(s,s+i,t,t-n,e,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.fov=this.fov,t.object.zoom=this.zoom,t.object.near=this.near,t.object.far=this.far,t.object.focus=this.focus,t.object.aspect=this.aspect,this.view!==null&&(t.object.view=Object.assign({},this.view)),t.object.filmGauge=this.filmGauge,t.object.filmOffset=this.filmOffset,t}};var cd=class extends mh{constructor(){super(new Pn(90,1,.5,500)),this.isPointLightShadow=!0}},rs=class extends Is{constructor(e,t,n=0,i=2){super(e,t),this.isPointLight=!0,this.type="PointLight",this.distance=n,this.decay=i,this.shadow=new cd}get power(){return 4*this.intensity*Math.PI}set power(e){this.intensity=e/(4*Math.PI)}dispose(){super.dispose(),this.shadow.dispose()}copy(e,t){return super.copy(e,t),this.distance=e.distance,this.decay=e.decay,this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.distance=this.distance,t.object.decay=this.decay,t.object.shadow=this.shadow.toJSON(),t}},ss=class extends is{constructor(e=-1,t=1,n=1,i=-1,s=.1,a=2e3){super(),this.isOrthographicCamera=!0,this.type="OrthographicCamera",this.zoom=1,this.view=null,this.left=e,this.right=t,this.top=n,this.bottom=i,this.near=s,this.far=a,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.left=e.left,this.right=e.right,this.top=e.top,this.bottom=e.bottom,this.near=e.near,this.far=e.far,this.zoom=e.zoom,this.view=e.view===null?null:Object.assign({},e.view),this}setViewOffset(e,t,n,i,s,a){this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=(this.right-this.left)/(2*this.zoom),t=(this.top-this.bottom)/(2*this.zoom),n=(this.right+this.left)/2,i=(this.top+this.bottom)/2,s=n-e,a=n+e,o=i+t,h=i-t;if(this.view!==null&&this.view.enabled){let l=(this.right-this.left)/this.view.fullWidth/this.zoom,d=(this.top-this.bottom)/this.view.fullHeight/this.zoom;s+=l*this.view.offsetX,a=s+l*this.view.width,o-=d*this.view.offsetY,h=o-d*this.view.height}this.projectionMatrix.makeOrthographic(s,a,o,h,this.near,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.zoom=this.zoom,t.object.left=this.left,t.object.right=this.right,t.object.top=this.top,t.object.bottom=this.bottom,t.object.near=this.near,t.object.far=this.far,this.view!==null&&(t.object.view=Object.assign({},this.view)),t}},hd=class extends mh{constructor(){super(new ss(-5,5,5,-5,.5,500)),this.isDirectionalLightShadow=!0}},Ur=class extends Is{constructor(e,t){super(e,t),this.isDirectionalLight=!0,this.type="DirectionalLight",this.position.copy(Tn.DEFAULT_UP),this.updateMatrix(),this.target=new Tn,this.shadow=new hd}dispose(){super.dispose(),this.shadow.dispose()}copy(e){return super.copy(e),this.target=e.target.clone(),this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.shadow=this.shadow.toJSON(),t.object.target=this.target.uuid,t}},il=class extends Is{constructor(e,t){super(e,t),this.isAmbientLight=!0,this.type="AmbientLight"}};var W_=new ct,j_=new ct,X_=new ct;var xa=-90,gh=class extends Tn{constructor(e,t,n){super(),this.type="CubeCamera",this.renderTarget=n,this.coordinateSystem=null,this.activeMipmapLevel=0;let i=new Pn(xa,1,e,t);i.layers=this.layers,this.add(i);let s=new Pn(xa,1,e,t);s.layers=this.layers,this.add(s);let a=new Pn(xa,1,e,t);a.layers=this.layers,this.add(a);let o=new Pn(xa,1,e,t);o.layers=this.layers,this.add(o);let h=new Pn(xa,1,e,t);h.layers=this.layers,this.add(h);let l=new Pn(xa,1,e,t);l.layers=this.layers,this.add(l)}updateCoordinateSystem(){let e=this.coordinateSystem,t=this.children.concat(),[n,i,s,a,o,h]=t;for(let l of t)this.remove(l);if(e===Lr)n.up.set(0,1,0),n.lookAt(1,0,0),i.up.set(0,1,0),i.lookAt(-1,0,0),s.up.set(0,0,-1),s.lookAt(0,1,0),a.up.set(0,0,1),a.lookAt(0,-1,0),o.up.set(0,1,0),o.lookAt(0,0,1),h.up.set(0,1,0),h.lookAt(0,0,-1);else{if(e!==Ea)throw new Error("THREE.CubeCamera.updateCoordinateSystem(): Invalid coordinate system: "+e);n.up.set(0,-1,0),n.lookAt(-1,0,0),i.up.set(0,-1,0),i.lookAt(1,0,0),s.up.set(0,0,1),s.lookAt(0,1,0),a.up.set(0,0,-1),a.lookAt(0,-1,0),o.up.set(0,-1,0),o.lookAt(0,0,1),h.up.set(0,-1,0),h.lookAt(0,0,-1)}for(let l of t)this.add(l),l.updateMatrixWorld()}update(e,t){this.parent===null&&this.updateMatrixWorld();let{renderTarget:n,activeMipmapLevel:i}=this;this.coordinateSystem!==e.coordinateSystem&&(this.coordinateSystem=e.coordinateSystem,this.updateCoordinateSystem());let[s,a,o,h,l,d]=this.children,f=e.getRenderTarget(),_=e.getActiveCubeFace(),v=e.getActiveMipmapLevel(),M=e.xr.enabled;e.xr.enabled=!1;let x=n.texture.generateMipmaps;n.texture.generateMipmaps=!1;let u=!1;u=e.isWebGLRenderer===!0?e.state.buffers.depth.getReversed():e.reversedDepthBuffer,e.setRenderTarget(n,0,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,s),e.setRenderTarget(n,1,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,a),e.setRenderTarget(n,2,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,o),e.setRenderTarget(n,3,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,h),e.setRenderTarget(n,4,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,l),n.texture.generateMipmaps=x,e.setRenderTarget(n,5,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,d),e.setRenderTarget(f,_,v),e.xr.enabled=M,n.texture.needsPMREMUpdate=!0}},vh=class extends Pn{constructor(e=[]){super(),this.isArrayCamera=!0,this.isMultiViewCamera=!1,this.cameras=e}};var q_=new P,Y_=new pn,Z_=new P,J_=new P,K_=new P;var $_=new P,Q_=new pn,ex=new P,tx=new P;var vp="\\[\\]\\.:\\/",e1=new RegExp("["+vp+"]","g"),Ku="[^"+vp+"]",t1="[^"+vp.replace("\\.","")+"]",n1=new RegExp("^"+/((?:WC+[\/:])*)/.source.replace("WC",Ku)+/(WCOD+)?/.source.replace("WCOD",t1)+/(?:\.(WC+)(?:\[(.+)\])?)?/.source.replace("WC",Ku)+/\.(WC+)(?:\[(.+)\])?/.source.replace("WC",Ku)+"$"),i1=["material","materials","bones","map"],dn=class r{constructor(e,t,n){this.path=t,this.parsedPath=n||r.parseTrackName(t),this.node=r.findNode(e,this.parsedPath.nodeName),this.rootNode=e,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}static create(e,t,n){return e&&e.isAnimationObjectGroup?new r.Composite(e,t,n):new r(e,t,n)}static sanitizeNodeName(e){return e.replace(/\s/g,"_").replace(e1,"")}static parseTrackName(e){let t=n1.exec(e);if(t===null)throw new Error("PropertyBinding: Cannot parse trackName: "+e);let n={nodeName:t[2],objectName:t[3],objectIndex:t[4],propertyName:t[5],propertyIndex:t[6]},i=n.nodeName&&n.nodeName.lastIndexOf(".");if(i!==void 0&&i!==-1){let s=n.nodeName.substring(i+1);i1.indexOf(s)!==-1&&(n.nodeName=n.nodeName.substring(0,i),n.objectName=s)}if(n.propertyName===null||n.propertyName.length===0)throw new Error("PropertyBinding: can not parse propertyName from trackName: "+e);return n}static findNode(e,t){if(t===void 0||t===""||t==="."||t===-1||t===e.name||t===e.uuid)return e;if(e.skeleton){let n=e.skeleton.getBoneByName(t);if(n!==void 0)return n}if(e.children){let n=function(s){for(let a=0;a<s.length;a++){let o=s[a];if(o.name===t||o.uuid===t)return o;let h=n(o.children);if(h)return h}return null},i=n(e.children);if(i)return i}return null}_getValue_unavailable(){}_setValue_unavailable(){}_getValue_direct(e,t){e[t]=this.targetObject[this.propertyName]}_getValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)e[t++]=n[i]}_getValue_arrayElement(e,t){e[t]=this.resolvedProperty[this.propertyIndex]}_getValue_toArray(e,t){this.resolvedProperty.toArray(e,t)}_setValue_direct(e,t){this.targetObject[this.propertyName]=e[t]}_setValue_direct_setNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.needsUpdate=!0}_setValue_direct_setMatrixWorldNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++]}_setValue_array_setNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.needsUpdate=!0}_setValue_array_setMatrixWorldNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_arrayElement(e,t){this.resolvedProperty[this.propertyIndex]=e[t]}_setValue_arrayElement_setNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.needsUpdate=!0}_setValue_arrayElement_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_fromArray(e,t){this.resolvedProperty.fromArray(e,t)}_setValue_fromArray_setNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.needsUpdate=!0}_setValue_fromArray_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.matrixWorldNeedsUpdate=!0}_getValue_unbound(e,t){this.bind(),this.getValue(e,t)}_setValue_unbound(e,t){this.bind(),this.setValue(e,t)}bind(){let e=this.node,t=this.parsedPath,n=t.objectName,i=t.propertyName,s=t.propertyIndex;if(e||(e=r.findNode(this.rootNode,t.nodeName),this.node=e),this.getValue=this._getValue_unavailable,this.setValue=this._setValue_unavailable,!e)return void _t("PropertyBinding: No target node found for track: "+this.path+".");if(n){let l=t.objectIndex;switch(n){case"materials":if(!e.material)return void bt("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.materials)return void bt("PropertyBinding: Can not bind to material.materials as node.material does not have a materials array.",this);e=e.material.materials;break;case"bones":if(!e.skeleton)return void bt("PropertyBinding: Can not bind to bones as node does not have a skeleton.",this);e=e.skeleton.bones;for(let d=0;d<e.length;d++)if(e[d].name===l){l=d;break}break;case"map":if("map"in e){e=e.map;break}if(!e.material)return void bt("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.map)return void bt("PropertyBinding: Can not bind to material.map as node.material does not have a map.",this);e=e.material.map;break;default:if(e[n]===void 0)return void bt("PropertyBinding: Can not bind to objectName of node undefined.",this);e=e[n]}if(l!==void 0){if(e[l]===void 0)return void bt("PropertyBinding: Trying to bind to objectIndex of objectName, but is undefined.",this,e);e=e[l]}}let a=e[i];if(a===void 0)return void bt("PropertyBinding: Trying to update property for track: "+t.nodeName+"."+i+" but it wasn't found.",e);let o=this.Versioning.None;this.targetObject=e,e.isMaterial===!0?o=this.Versioning.NeedsUpdate:e.isObject3D===!0&&(o=this.Versioning.MatrixWorldNeedsUpdate);let h=this.BindingType.Direct;if(s!==void 0){if(i==="morphTargetInfluences"){if(!e.geometry)return void bt("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.",this);if(!e.geometry.morphAttributes)return void bt("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.morphAttributes.",this);e.morphTargetDictionary[s]!==void 0&&(s=e.morphTargetDictionary[s])}h=this.BindingType.ArrayElement,this.resolvedProperty=a,this.propertyIndex=s}else a.fromArray!==void 0&&a.toArray!==void 0?(h=this.BindingType.HasFromToArray,this.resolvedProperty=a):Array.isArray(a)?(h=this.BindingType.EntireArray,this.resolvedProperty=a):this.propertyName=i;this.getValue=this.GetterByBindingType[h],this.setValue=this.SetterByBindingTypeAndVersioning[h][o]}unbind(){this.node=null,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}};dn.Composite=class{constructor(r,e,t){let n=t||dn.parseTrackName(e);this._targetGroup=r,this._bindings=r.subscribe_(e,n)}getValue(r,e){this.bind();let t=this._targetGroup.nCachedObjects_,n=this._bindings[t];n!==void 0&&n.getValue(r,e)}setValue(r,e){let t=this._bindings;for(let n=this._targetGroup.nCachedObjects_,i=t.length;n!==i;++n)t[n].setValue(r,e)}bind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].bind()}unbind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].unbind()}},dn.prototype.BindingType={Direct:0,EntireArray:1,ArrayElement:2,HasFromToArray:3},dn.prototype.Versioning={None:0,NeedsUpdate:1,MatrixWorldNeedsUpdate:2},dn.prototype.GetterByBindingType=[dn.prototype._getValue_direct,dn.prototype._getValue_array,dn.prototype._getValue_arrayElement,dn.prototype._getValue_toArray],dn.prototype.SetterByBindingTypeAndVersioning=[[dn.prototype._setValue_direct,dn.prototype._setValue_direct_setNeedsUpdate,dn.prototype._setValue_direct_setMatrixWorldNeedsUpdate],[dn.prototype._setValue_array,dn.prototype._setValue_array_setNeedsUpdate,dn.prototype._setValue_array_setMatrixWorldNeedsUpdate],[dn.prototype._setValue_arrayElement,dn.prototype._setValue_arrayElement_setNeedsUpdate,dn.prototype._setValue_arrayElement_setMatrixWorldNeedsUpdate],[dn.prototype._setValue_fromArray,dn.prototype._setValue_fromArray_setNeedsUpdate,dn.prototype._setValue_fromArray_setMatrixWorldNeedsUpdate]];var nx=new Float32Array(1);var cm=new ct,Ua=class{constructor(e,t,n=0,i=1/0){this.ray=new sr(e,t),this.near=n,this.far=i,this.camera=null,this.layers=new Ca,this.params={Mesh:{},Line:{threshold:1},LOD:{},Points:{threshold:1},Sprite:{}}}set(e,t){this.ray.set(e,t)}setFromCamera(e,t){t.isPerspectiveCamera?(this.ray.origin.setFromMatrixPosition(t.matrixWorld),this.ray.direction.set(e.x,e.y,.5).unproject(t).sub(this.ray.origin).normalize(),this.camera=t):t.isOrthographicCamera?(this.ray.origin.set(e.x,e.y,(t.near+t.far)/(t.near-t.far)).unproject(t),this.ray.direction.set(0,0,-1).transformDirection(t.matrixWorld),this.camera=t):bt("Raycaster: Unsupported camera type: "+t.type)}setFromXRController(e){return cm.identity().extractRotation(e.matrixWorld),this.ray.origin.setFromMatrixPosition(e.matrixWorld),this.ray.direction.set(0,0,-1).applyMatrix4(cm),this}intersectObject(e,t=!0,n=[]){return ud(e,this,n,t),n.sort(hm),n}intersectObjects(e,t=!0,n=[]){for(let i=0,s=e.length;i<s;i++)ud(e[i],this,n,t);return n.sort(hm),n}};function hm(r,e){return r.distance-e.distance}function ud(r,e,t,n){let i=!0;if(r.layers.test(e.layers)&&r.raycast(e,t)===!1&&(i=!1),i===!0&&n===!0){let s=r.children;for(let a=0,o=s.length;a<o;a++)ud(s[a],e,t,!0)}}var Na=class{constructor(e=1,t=0,n=0){this.radius=e,this.phi=t,this.theta=n}set(e,t,n){return this.radius=e,this.phi=t,this.theta=n,this}copy(e){return this.radius=e.radius,this.phi=e.phi,this.theta=e.theta,this}makeSafe(){return this.phi=Ut(this.phi,1e-6,Math.PI-1e-6),this}setFromVector3(e){return this.setFromCartesianCoords(e.x,e.y,e.z)}setFromCartesianCoords(e,t,n){return this.radius=Math.sqrt(e*e+t*t+n*n),this.radius===0?(this.theta=0,this.phi=0):(this.theta=Math.atan2(e,n),this.phi=Math.acos(Ut(t/this.radius,-1,1))),this}clone(){return new this.constructor().copy(this)}};var ix=new Fe;var rx=new P,sx=new P,ax=new P,ox=new P,lx=new P,cx=new P,hx=new P;var ux=new P;var dx=new P,px=new ct,fx=new ct;var mx=new P,gx=new Je,vx=new Je;var rl=class extends Vo{constructor(e=10,t=10,n=4473924,i=8947848){n=new Je(n),i=new Je(i);let s=t/2,a=e/t,o=e/2,h=[],l=[];for(let f=0,_=0,v=-o;f<=t;f++,v+=a){h.push(-o,0,v,o,0,v),h.push(v,0,-o,v,0,o);let M=f===s?n:i;M.toArray(l,_),_+=3,M.toArray(l,_),_+=3,M.toArray(l,_),_+=3,M.toArray(l,_),_+=3}let d=new Nt;d.setAttribute("position",new it(h,3)),d.setAttribute("color",new it(l,3)),super(d,new Dr({vertexColors:!0,toneMapped:!1})),this.type="GridHelper"}dispose(){this.geometry.dispose(),this.material.dispose()}};var _x=new P,xx=new P,yx=new P;var Mx=new P,bx=new is;var Sx=new wn;var sl=class extends Vo{constructor(e,t=16776960){let n=new Uint16Array([0,1,1,2,2,3,3,0,4,5,5,6,6,7,7,4,0,4,1,5,2,6,3,7]),i=new Nt;i.setIndex(new on(n,1)),i.setAttribute("position",new it([1,1,1,-1,1,1,-1,-1,1,1,-1,1,1,1,-1,-1,1,-1,-1,-1,-1,1,-1,-1],3)),super(i,new Dr({color:t,toneMapped:!1})),this.box=e,this.type="Box3Helper",this.geometry.computeBoundingSphere()}updateMatrixWorld(e){let t=this.box;t.isEmpty()||(t.getCenter(this.position),t.getSize(this.scale),this.scale.multiplyScalar(.5),super.updateMatrixWorld(e))}dispose(){this.geometry.dispose(),this.material.dispose()}};var Ex=new P;var al=class extends rr{constructor(e,t=null){super(),this.object=e,this.domElement=t,this.enabled=!0,this.state=-1,this.keys={},this.mouseButtons={LEFT:null,MIDDLE:null,RIGHT:null},this.touches={ONE:null,TWO:null}}connect(e){e!==void 0?(this.domElement!==null&&this.disconnect(),this.domElement=e):_t("Controls: connect() now requires an element.")}disconnect(){}dispose(){}update(){}};function _p(r,e,t,n){let i=function(s){switch(s){case Ti:case Cd:return{byteLength:1,components:1};case ka:case Pd:case Oi:return{byteLength:2,components:1};case Sh:case Eh:return{byteLength:2,components:4};case qi:case bh:case Fi:return{byteLength:4,components:1};case Id:case Ld:return{byteLength:4,components:3}}throw new Error(`Unknown texture type ${s}.`)}(n);switch(t){case 1021:return r*e;case Th:case wh:return r*e/i.components*i.byteLength;case 1030:case 1031:return r*e*2/i.components*i.byteLength;case 1022:return r*e*3/i.components*i.byteLength;case Yi:case 1033:return r*e*4/i.components*i.byteLength;case 33776:case 33777:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 33778:case 33779:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 35841:case 35843:return Math.max(r,16)*Math.max(e,8)/4;case 35840:case 35842:return Math.max(r,8)*Math.max(e,8)/2;case 36196:case 37492:case 37488:case 37489:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 37496:case 37490:case 37491:case 37808:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 37809:return Math.floor((r+4)/5)*Math.floor((e+3)/4)*16;case 37810:return Math.floor((r+4)/5)*Math.floor((e+4)/5)*16;case 37811:return Math.floor((r+5)/6)*Math.floor((e+4)/5)*16;case 37812:return Math.floor((r+5)/6)*Math.floor((e+5)/6)*16;case 37813:return Math.floor((r+7)/8)*Math.floor((e+4)/5)*16;case 37814:return Math.floor((r+7)/8)*Math.floor((e+5)/6)*16;case 37815:return Math.floor((r+7)/8)*Math.floor((e+7)/8)*16;case 37816:return Math.floor((r+9)/10)*Math.floor((e+4)/5)*16;case 37817:return Math.floor((r+9)/10)*Math.floor((e+5)/6)*16;case 37818:return Math.floor((r+9)/10)*Math.floor((e+7)/8)*16;case 37819:return Math.floor((r+9)/10)*Math.floor((e+9)/10)*16;case 37820:return Math.floor((r+11)/12)*Math.floor((e+9)/10)*16;case 37821:return Math.floor((r+11)/12)*Math.floor((e+11)/12)*16;case 36492:case 36494:case 36495:return Math.ceil(r/4)*Math.ceil(e/4)*16;case 36283:case 36284:return Math.ceil(r/4)*Math.ceil(e/4)*8;case 36285:case 36286:return Math.ceil(r/4)*Math.ceil(e/4)*16}throw new Error(`Unable to determine texture byte length for ${t} format.`)}typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("register",{detail:{revision:Ec}})),typeof window<"u"&&(window.__THREE__?_t("WARNING: Multiple instances of Three.js being imported."):window.__THREE__=Ec);function w0(){let r=null,e=!1,t=null,n=null;function i(s,a){t(s,a),n=r.requestAnimationFrame(i)}return{start:function(){e!==!0&&t!==null&&(n=r.requestAnimationFrame(i),e=!0)},stop:function(){r.cancelAnimationFrame(n),e=!1},setAnimationLoop:function(s){t=s},setContext:function(s){r=s}}}function r1(r){let e=new WeakMap;return{get:function(t){return t.isInterleavedBufferAttribute&&(t=t.data),e.get(t)},remove:function(t){t.isInterleavedBufferAttribute&&(t=t.data);let n=e.get(t);n&&(r.deleteBuffer(n.buffer),e.delete(t))},update:function(t,n){if(t.isInterleavedBufferAttribute&&(t=t.data),t.isGLBufferAttribute){let s=e.get(t);return void((!s||s.version<t.version)&&e.set(t,{buffer:t.buffer,type:t.type,bytesPerElement:t.elementSize,version:t.version}))}let i=e.get(t);if(i===void 0)e.set(t,function(s,a){let o=s.array,h=s.usage,l=o.byteLength,d=r.createBuffer(),f;if(r.bindBuffer(a,d),r.bufferData(a,o,h),s.onUploadCallback(),o instanceof Float32Array)f=r.FLOAT;else if(typeof Float16Array<"u"&&o instanceof Float16Array)f=r.HALF_FLOAT;else if(o instanceof Uint16Array)f=s.isFloat16BufferAttribute?r.HALF_FLOAT:r.UNSIGNED_SHORT;else if(o instanceof Int16Array)f=r.SHORT;else if(o instanceof Uint32Array)f=r.UNSIGNED_INT;else if(o instanceof Int32Array)f=r.INT;else if(o instanceof Int8Array)f=r.BYTE;else if(o instanceof Uint8Array)f=r.UNSIGNED_BYTE;else{if(!(o instanceof Uint8ClampedArray))throw new Error("THREE.WebGLAttributes: Unsupported buffer data format: "+o);f=r.UNSIGNED_BYTE}return{buffer:d,type:f,bytesPerElement:o.BYTES_PER_ELEMENT,version:s.version,size:l}}(t,n));else if(i.version<t.version){if(i.size!==t.array.byteLength)throw new Error("THREE.WebGLAttributes: The size of the buffer attribute's array buffer does not match the original size. Resizing buffer attributes is not supported.");(function(s,a,o){let h=a.array,l=a.updateRanges;if(r.bindBuffer(o,s),l.length===0)r.bufferSubData(o,0,h);else{l.sort((f,_)=>f.start-_.start);let d=0;for(let f=1;f<l.length;f++){let _=l[d],v=l[f];v.start<=_.start+_.count+1?_.count=Math.max(_.count,v.start+v.count-_.start):(++d,l[d]=v)}l.length=d+1;for(let f=0,_=l.length;f<_;f++){let v=l[f];r.bufferSubData(o,v.start*h.BYTES_PER_ELEMENT,h,v.start,v.count)}a.clearUpdateRanges()}a.onUploadCallback()})(i.buffer,t,n),i.version=t.version}}}}var zt={alphahash_fragment:`#ifdef USE_ALPHAHASH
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
}`},Ze={common:{diffuse:{value:new Je(16777215)},opacity:{value:1},map:{value:null},mapTransform:{value:new Dt},alphaMap:{value:null},alphaMapTransform:{value:new Dt},alphaTest:{value:0}},specularmap:{specularMap:{value:null},specularMapTransform:{value:new Dt}},envmap:{envMap:{value:null},envMapRotation:{value:new Dt},flipEnvMap:{value:-1},reflectivity:{value:1},ior:{value:1.5},refractionRatio:{value:.98},dfgLUT:{value:null}},aomap:{aoMap:{value:null},aoMapIntensity:{value:1},aoMapTransform:{value:new Dt}},lightmap:{lightMap:{value:null},lightMapIntensity:{value:1},lightMapTransform:{value:new Dt}},bumpmap:{bumpMap:{value:null},bumpMapTransform:{value:new Dt},bumpScale:{value:1}},normalmap:{normalMap:{value:null},normalMapTransform:{value:new Dt},normalScale:{value:new Fe(1,1)}},displacementmap:{displacementMap:{value:null},displacementMapTransform:{value:new Dt},displacementScale:{value:1},displacementBias:{value:0}},emissivemap:{emissiveMap:{value:null},emissiveMapTransform:{value:new Dt}},metalnessmap:{metalnessMap:{value:null},metalnessMapTransform:{value:new Dt}},roughnessmap:{roughnessMap:{value:null},roughnessMapTransform:{value:new Dt}},gradientmap:{gradientMap:{value:null}},fog:{fogDensity:{value:25e-5},fogNear:{value:1},fogFar:{value:2e3},fogColor:{value:new Je(16777215)}},lights:{ambientLightColor:{value:[]},lightProbe:{value:[]},directionalLights:{value:[],properties:{direction:{},color:{}}},directionalLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},directionalShadowMatrix:{value:[]},spotLights:{value:[],properties:{color:{},position:{},direction:{},distance:{},coneCos:{},penumbraCos:{},decay:{}}},spotLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},spotLightMap:{value:[]},spotLightMatrix:{value:[]},pointLights:{value:[],properties:{color:{},position:{},decay:{},distance:{}}},pointLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{},shadowCameraNear:{},shadowCameraFar:{}}},pointShadowMatrix:{value:[]},hemisphereLights:{value:[],properties:{direction:{},skyColor:{},groundColor:{}}},rectAreaLights:{value:[],properties:{color:{},position:{},width:{},height:{}}},ltc_1:{value:null},ltc_2:{value:null}},points:{diffuse:{value:new Je(16777215)},opacity:{value:1},size:{value:1},scale:{value:1},map:{value:null},alphaMap:{value:null},alphaMapTransform:{value:new Dt},alphaTest:{value:0},uvTransform:{value:new Dt}},sprite:{diffuse:{value:new Je(16777215)},opacity:{value:1},center:{value:new Fe(.5,.5)},rotation:{value:0},map:{value:null},mapTransform:{value:new Dt},alphaMap:{value:null},alphaMapTransform:{value:new Dt},alphaTest:{value:0}}},cr={basic:{uniforms:Qn([Ze.common,Ze.specularmap,Ze.envmap,Ze.aomap,Ze.lightmap,Ze.fog]),vertexShader:zt.meshbasic_vert,fragmentShader:zt.meshbasic_frag},lambert:{uniforms:Qn([Ze.common,Ze.specularmap,Ze.envmap,Ze.aomap,Ze.lightmap,Ze.emissivemap,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.fog,Ze.lights,{emissive:{value:new Je(0)},envMapIntensity:{value:1}}]),vertexShader:zt.meshlambert_vert,fragmentShader:zt.meshlambert_frag},phong:{uniforms:Qn([Ze.common,Ze.specularmap,Ze.envmap,Ze.aomap,Ze.lightmap,Ze.emissivemap,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.fog,Ze.lights,{emissive:{value:new Je(0)},specular:{value:new Je(1118481)},shininess:{value:30},envMapIntensity:{value:1}}]),vertexShader:zt.meshphong_vert,fragmentShader:zt.meshphong_frag},standard:{uniforms:Qn([Ze.common,Ze.envmap,Ze.aomap,Ze.lightmap,Ze.emissivemap,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.roughnessmap,Ze.metalnessmap,Ze.fog,Ze.lights,{emissive:{value:new Je(0)},roughness:{value:1},metalness:{value:0},envMapIntensity:{value:1}}]),vertexShader:zt.meshphysical_vert,fragmentShader:zt.meshphysical_frag},toon:{uniforms:Qn([Ze.common,Ze.aomap,Ze.lightmap,Ze.emissivemap,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.gradientmap,Ze.fog,Ze.lights,{emissive:{value:new Je(0)}}]),vertexShader:zt.meshtoon_vert,fragmentShader:zt.meshtoon_frag},matcap:{uniforms:Qn([Ze.common,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.fog,{matcap:{value:null}}]),vertexShader:zt.meshmatcap_vert,fragmentShader:zt.meshmatcap_frag},points:{uniforms:Qn([Ze.points,Ze.fog]),vertexShader:zt.points_vert,fragmentShader:zt.points_frag},dashed:{uniforms:Qn([Ze.common,Ze.fog,{scale:{value:1},dashSize:{value:1},totalSize:{value:2}}]),vertexShader:zt.linedashed_vert,fragmentShader:zt.linedashed_frag},depth:{uniforms:Qn([Ze.common,Ze.displacementmap]),vertexShader:zt.depth_vert,fragmentShader:zt.depth_frag},normal:{uniforms:Qn([Ze.common,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,{opacity:{value:1}}]),vertexShader:zt.meshnormal_vert,fragmentShader:zt.meshnormal_frag},sprite:{uniforms:Qn([Ze.sprite,Ze.fog]),vertexShader:zt.sprite_vert,fragmentShader:zt.sprite_frag},background:{uniforms:{uvTransform:{value:new Dt},t2D:{value:null},backgroundIntensity:{value:1}},vertexShader:zt.background_vert,fragmentShader:zt.background_frag},backgroundCube:{uniforms:{envMap:{value:null},flipEnvMap:{value:-1},backgroundBlurriness:{value:0},backgroundIntensity:{value:1},backgroundRotation:{value:new Dt}},vertexShader:zt.backgroundCube_vert,fragmentShader:zt.backgroundCube_frag},cube:{uniforms:{tCube:{value:null},tFlip:{value:-1},opacity:{value:1}},vertexShader:zt.cube_vert,fragmentShader:zt.cube_frag},equirect:{uniforms:{tEquirect:{value:null}},vertexShader:zt.equirect_vert,fragmentShader:zt.equirect_frag},distance:{uniforms:Qn([Ze.common,Ze.displacementmap,{referencePosition:{value:new P},nearDistance:{value:1},farDistance:{value:1e3}}]),vertexShader:zt.distance_vert,fragmentShader:zt.distance_frag},shadow:{uniforms:Qn([Ze.lights,Ze.fog,{color:{value:new Je(0)},opacity:{value:1}}]),vertexShader:zt.shadow_vert,fragmentShader:zt.shadow_frag}};cr.physical={uniforms:Qn([cr.standard.uniforms,{clearcoat:{value:0},clearcoatMap:{value:null},clearcoatMapTransform:{value:new Dt},clearcoatNormalMap:{value:null},clearcoatNormalMapTransform:{value:new Dt},clearcoatNormalScale:{value:new Fe(1,1)},clearcoatRoughness:{value:0},clearcoatRoughnessMap:{value:null},clearcoatRoughnessMapTransform:{value:new Dt},dispersion:{value:0},iridescence:{value:0},iridescenceMap:{value:null},iridescenceMapTransform:{value:new Dt},iridescenceIOR:{value:1.3},iridescenceThicknessMinimum:{value:100},iridescenceThicknessMaximum:{value:400},iridescenceThicknessMap:{value:null},iridescenceThicknessMapTransform:{value:new Dt},sheen:{value:0},sheenColor:{value:new Je(0)},sheenColorMap:{value:null},sheenColorMapTransform:{value:new Dt},sheenRoughness:{value:1},sheenRoughnessMap:{value:null},sheenRoughnessMapTransform:{value:new Dt},transmission:{value:0},transmissionMap:{value:null},transmissionMapTransform:{value:new Dt},transmissionSamplerSize:{value:new Fe},transmissionSamplerMap:{value:null},thickness:{value:0},thicknessMap:{value:null},thicknessMapTransform:{value:new Dt},attenuationDistance:{value:0},attenuationColor:{value:new Je(0)},specularColor:{value:new Je(1,1,1)},specularColorMap:{value:null},specularColorMapTransform:{value:new Dt},specularIntensity:{value:1},specularIntensityMap:{value:null},specularIntensityMapTransform:{value:new Dt},anisotropyVector:{value:new Fe},anisotropyMap:{value:null},anisotropyMapTransform:{value:new Dt}}]),vertexShader:zt.meshphysical_vert,fragmentShader:zt.meshphysical_frag};var Uh={r:0,b:0,g:0},Hs=new zn,s1=new ct;function a1(r,e,t,n,i,s){let a=new Je(0),o,h,l=i===!0?0:1,d=null,f=0,_=null;function v(x){let u=x.isScene===!0?x.background:null;if(u&&u.isTexture){let m=x.backgroundBlurriness>0;u=e.get(u,m)}return u}function M(x,u){x.getRGB(Uh,gp(r)),t.buffers.color.setClear(Uh.r,Uh.g,Uh.b,u,s)}return{getClearColor:function(){return a},setClearColor:function(x,u=1){a.set(x),l=u,M(a,l)},getClearAlpha:function(){return l},setClearAlpha:function(x){l=x,M(a,l)},render:function(x){let u=!1,m=v(x);m===null?M(a,l):m&&m.isColor&&(M(m,1),u=!0);let g=r.xr.getEnvironmentBlendMode();g==="additive"?t.buffers.color.setClear(0,0,0,1,s):g==="alpha-blend"&&t.buffers.color.setClear(0,0,0,0,s),(r.autoClear||u)&&(t.buffers.depth.setTest(!0),t.buffers.depth.setMask(!0),t.buffers.color.setMask(!0),r.clear(r.autoClearColor,r.autoClearDepth,r.autoClearStencil))},addToRenderList:function(x,u){let m=v(u);m&&(m.isCubeTexture||m.mapping===cl)?(h===void 0&&(h=new Ht(new Wn(1,1,1),new li({name:"BackgroundCubeMaterial",uniforms:ks(cr.backgroundCube.uniforms),vertexShader:cr.backgroundCube.vertexShader,fragmentShader:cr.backgroundCube.fragmentShader,side:pi,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),h.geometry.deleteAttribute("normal"),h.geometry.deleteAttribute("uv"),h.onBeforeRender=function(g,S,T){this.matrixWorld.copyPosition(T.matrixWorld)},Object.defineProperty(h.material,"envMap",{get:function(){return this.uniforms.envMap.value}}),n.update(h)),Hs.copy(u.backgroundRotation),Hs.x*=-1,Hs.y*=-1,Hs.z*=-1,m.isCubeTexture&&m.isRenderTargetTexture===!1&&(Hs.y*=-1,Hs.z*=-1),h.material.uniforms.envMap.value=m,h.material.uniforms.flipEnvMap.value=m.isCubeTexture&&m.isRenderTargetTexture===!1?-1:1,h.material.uniforms.backgroundBlurriness.value=u.backgroundBlurriness,h.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,h.material.uniforms.backgroundRotation.value.setFromMatrix4(s1.makeRotationFromEuler(Hs)),h.material.toneMapped=Xt.getTransfer(m.colorSpace)!==tn,d===m&&f===m.version&&_===r.toneMapping||(h.material.needsUpdate=!0,d=m,f=m.version,_=r.toneMapping),h.layers.enableAll(),x.unshift(h,h.geometry,h.material,0,0,null)):m&&m.isTexture&&(o===void 0&&(o=new Ht(new oi(2,2),new li({name:"BackgroundMaterial",uniforms:ks(cr.background.uniforms),vertexShader:cr.background.vertexShader,fragmentShader:cr.background.fragmentShader,side:Oa,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),o.geometry.deleteAttribute("normal"),Object.defineProperty(o.material,"map",{get:function(){return this.uniforms.t2D.value}}),n.update(o)),o.material.uniforms.t2D.value=m,o.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,o.material.toneMapped=Xt.getTransfer(m.colorSpace)!==tn,m.matrixAutoUpdate===!0&&m.updateMatrix(),o.material.uniforms.uvTransform.value.copy(m.matrix),d===m&&f===m.version&&_===r.toneMapping||(o.material.needsUpdate=!0,d=m,f=m.version,_=r.toneMapping),o.layers.enableAll(),x.unshift(o,o.geometry,o.material,0,0,null))},dispose:function(){h!==void 0&&(h.geometry.dispose(),h.material.dispose(),h=void 0),o!==void 0&&(o.geometry.dispose(),o.material.dispose(),o=void 0)}}}function o1(r,e){let t=r.getParameter(r.MAX_VERTEX_ATTRIBS),n={},i=l(null),s=i,a=!1;function o(m){return r.bindVertexArray(m)}function h(m){return r.deleteVertexArray(m)}function l(m){let g=[],S=[],T=[];for(let A=0;A<t;A++)g[A]=0,S[A]=0,T[A]=0;return{geometry:null,program:null,wireframe:!1,newAttributes:g,enabledAttributes:S,attributeDivisors:T,object:m,attributes:{},index:null}}function d(){let m=s.newAttributes;for(let g=0,S=m.length;g<S;g++)m[g]=0}function f(m){_(m,0)}function _(m,g){let S=s.newAttributes,T=s.enabledAttributes,A=s.attributeDivisors;S[m]=1,T[m]===0&&(r.enableVertexAttribArray(m),T[m]=1),A[m]!==g&&(r.vertexAttribDivisor(m,g),A[m]=g)}function v(){let m=s.newAttributes,g=s.enabledAttributes;for(let S=0,T=g.length;S<T;S++)g[S]!==m[S]&&(r.disableVertexAttribArray(S),g[S]=0)}function M(m,g,S,T,A,R,O){O===!0?r.vertexAttribIPointer(m,g,S,A,R):r.vertexAttribPointer(m,g,S,T,A,R)}function x(){u(),a=!0,s!==i&&(s=i,o(s.object))}function u(){i.geometry=null,i.program=null,i.wireframe=!1}return{setup:function(m,g,S,T,A){let R=!1,O=function(H,U,q,se){let te=se.wireframe===!0,Q=n[U.id];Q===void 0&&(Q={},n[U.id]=Q);let ne=H.isInstancedMesh===!0?H.id:0,oe=Q[ne];oe===void 0&&(oe={},Q[ne]=oe);let he=oe[q.id];he===void 0&&(he={},oe[q.id]=he);let K=he[te];return K===void 0&&(K=l(r.createVertexArray()),he[te]=K),K}(m,T,S,g);s!==O&&(s=O,o(s.object)),R=function(H,U,q,se){let te=s.attributes,Q=U.attributes,ne=0,oe=q.getAttributes();for(let he in oe)if(oe[he].location>=0){let K=te[he],fe=Q[he];if(fe===void 0&&(he==="instanceMatrix"&&H.instanceMatrix&&(fe=H.instanceMatrix),he==="instanceColor"&&H.instanceColor&&(fe=H.instanceColor)),K===void 0||K.attribute!==fe||fe&&K.data!==fe.data)return!0;ne++}return s.attributesNum!==ne||s.index!==se}(m,T,S,A),R&&function(H,U,q,se){let te={},Q=U.attributes,ne=0,oe=q.getAttributes();for(let he in oe)if(oe[he].location>=0){let K=Q[he];K===void 0&&(he==="instanceMatrix"&&H.instanceMatrix&&(K=H.instanceMatrix),he==="instanceColor"&&H.instanceColor&&(K=H.instanceColor));let fe={};fe.attribute=K,K&&K.data&&(fe.data=K.data),te[he]=fe,ne++}s.attributes=te,s.attributesNum=ne,s.index=se}(m,T,S,A),A!==null&&e.update(A,r.ELEMENT_ARRAY_BUFFER),(R||a)&&(a=!1,function(H,U,q,se){d();let te=se.attributes,Q=q.getAttributes(),ne=U.defaultAttributeValues;for(let oe in Q){let he=Q[oe];if(he.location>=0){let K=te[oe];if(K===void 0&&(oe==="instanceMatrix"&&H.instanceMatrix&&(K=H.instanceMatrix),oe==="instanceColor"&&H.instanceColor&&(K=H.instanceColor)),K!==void 0){let fe=K.normalized,me=K.itemSize,ze=e.get(K);if(ze===void 0)continue;let Oe=ze.buffer,ue=ze.type,xe=ze.bytesPerElement,Re=ue===r.INT||ue===r.UNSIGNED_INT||K.gpuType===bh;if(K.isInterleavedBufferAttribute){let Ue=K.data,We=Ue.stride,je=K.offset;if(Ue.isInstancedInterleavedBuffer){for(let D=0;D<he.locationSize;D++)_(he.location+D,Ue.meshPerAttribute);H.isInstancedMesh!==!0&&se._maxInstanceCount===void 0&&(se._maxInstanceCount=Ue.meshPerAttribute*Ue.count)}else for(let D=0;D<he.locationSize;D++)f(he.location+D);r.bindBuffer(r.ARRAY_BUFFER,Oe);for(let D=0;D<he.locationSize;D++)M(he.location+D,me/he.locationSize,ue,fe,We*xe,(je+me/he.locationSize*D)*xe,Re)}else{if(K.isInstancedBufferAttribute){for(let Ue=0;Ue<he.locationSize;Ue++)_(he.location+Ue,K.meshPerAttribute);H.isInstancedMesh!==!0&&se._maxInstanceCount===void 0&&(se._maxInstanceCount=K.meshPerAttribute*K.count)}else for(let Ue=0;Ue<he.locationSize;Ue++)f(he.location+Ue);r.bindBuffer(r.ARRAY_BUFFER,Oe);for(let Ue=0;Ue<he.locationSize;Ue++)M(he.location+Ue,me/he.locationSize,ue,fe,me*xe,me/he.locationSize*Ue*xe,Re)}}else if(ne!==void 0){let fe=ne[oe];if(fe!==void 0)switch(fe.length){case 2:r.vertexAttrib2fv(he.location,fe);break;case 3:r.vertexAttrib3fv(he.location,fe);break;case 4:r.vertexAttrib4fv(he.location,fe);break;default:r.vertexAttrib1fv(he.location,fe)}}}}v()}(m,g,S,T),A!==null&&r.bindBuffer(r.ELEMENT_ARRAY_BUFFER,e.get(A).buffer))},reset:x,resetDefaultState:u,dispose:function(){x();for(let m in n){let g=n[m];for(let S in g){let T=g[S];for(let A in T){let R=T[A];for(let O in R)h(R[O].object),delete R[O];delete T[A]}}delete n[m]}},releaseStatesOfGeometry:function(m){if(n[m.id]===void 0)return;let g=n[m.id];for(let S in g){let T=g[S];for(let A in T){let R=T[A];for(let O in R)h(R[O].object),delete R[O];delete T[A]}}delete n[m.id]},releaseStatesOfObject:function(m){for(let g in n){let S=n[g],T=m.isInstancedMesh===!0?m.id:0,A=S[T];if(A!==void 0){for(let R in A){let O=A[R];for(let H in O)h(O[H].object),delete O[H];delete A[R]}delete S[T],Object.keys(S).length===0&&delete n[g]}}},releaseStatesOfProgram:function(m){for(let g in n){let S=n[g];for(let T in S){let A=S[T];if(A[m.id]===void 0)continue;let R=A[m.id];for(let O in R)h(R[O].object),delete R[O];delete A[m.id]}}},initAttributes:d,enableAttribute:f,disableUnusedAttributes:v}}function l1(r,e,t){let n;function i(s,a,o){o!==0&&(r.drawArraysInstanced(n,s,a,o),t.update(a,n,o))}this.setMode=function(s){n=s},this.render=function(s,a){r.drawArrays(n,s,a),t.update(a,n,1)},this.renderInstances=i,this.renderMultiDraw=function(s,a,o){if(o===0)return;e.get("WEBGL_multi_draw").multiDrawArraysWEBGL(n,s,0,a,0,o);let h=0;for(let l=0;l<o;l++)h+=a[l];t.update(h,n,1)},this.renderMultiDrawInstances=function(s,a,o,h){if(o===0)return;let l=e.get("WEBGL_multi_draw");if(l===null)for(let d=0;d<s.length;d++)i(s[d],a[d],h[d]);else{l.multiDrawArraysInstancedWEBGL(n,s,0,a,0,h,0,o);let d=0;for(let f=0;f<o;f++)d+=a[f]*h[f];t.update(d,n,1)}}}function c1(r,e,t,n){let i;function s(h){if(h==="highp"){if(r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.HIGH_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.HIGH_FLOAT).precision>0)return"highp";h="mediump"}return h==="mediump"&&r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.MEDIUM_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.MEDIUM_FLOAT).precision>0?"mediump":"lowp"}let a=t.precision!==void 0?t.precision:"highp",o=s(a);return o!==a&&(_t("WebGLRenderer:",a,"not supported, using",o,"instead."),a=o),{isWebGL2:!0,getMaxAnisotropy:function(){if(i!==void 0)return i;if(e.has("EXT_texture_filter_anisotropic")===!0){let h=e.get("EXT_texture_filter_anisotropic");i=r.getParameter(h.MAX_TEXTURE_MAX_ANISOTROPY_EXT)}else i=0;return i},getMaxPrecision:s,textureFormatReadable:function(h){return h===Yi||n.convert(h)===r.getParameter(r.IMPLEMENTATION_COLOR_READ_FORMAT)},textureTypeReadable:function(h){let l=h===Oi&&(e.has("EXT_color_buffer_half_float")||e.has("EXT_color_buffer_float"));return!(h!==Ti&&n.convert(h)!==r.getParameter(r.IMPLEMENTATION_COLOR_READ_TYPE)&&h!==Fi&&!l)},precision:a,logarithmicDepthBuffer:t.logarithmicDepthBuffer===!0,reversedDepthBuffer:t.reversedDepthBuffer===!0&&e.has("EXT_clip_control"),maxTextures:r.getParameter(r.MAX_TEXTURE_IMAGE_UNITS),maxVertexTextures:r.getParameter(r.MAX_VERTEX_TEXTURE_IMAGE_UNITS),maxTextureSize:r.getParameter(r.MAX_TEXTURE_SIZE),maxCubemapSize:r.getParameter(r.MAX_CUBE_MAP_TEXTURE_SIZE),maxAttributes:r.getParameter(r.MAX_VERTEX_ATTRIBS),maxVertexUniforms:r.getParameter(r.MAX_VERTEX_UNIFORM_VECTORS),maxVaryings:r.getParameter(r.MAX_VARYING_VECTORS),maxFragmentUniforms:r.getParameter(r.MAX_FRAGMENT_UNIFORM_VECTORS),maxSamples:r.getParameter(r.MAX_SAMPLES),samples:r.getParameter(r.SAMPLES)}}function h1(r){let e=this,t=null,n=0,i=!1,s=!1,a=new Gn,o=new Dt,h={value:null,needsUpdate:!1};function l(d,f,_,v){let M=d!==null?d.length:0,x=null;if(M!==0){if(x=h.value,v!==!0||x===null){let u=_+4*M,m=f.matrixWorldInverse;o.getNormalMatrix(m),(x===null||x.length<u)&&(x=new Float32Array(u));for(let g=0,S=_;g!==M;++g,S+=4)a.copy(d[g]).applyMatrix4(m,o),a.normal.toArray(x,S),x[S+3]=a.constant}h.value=x,h.needsUpdate=!0}return e.numPlanes=M,e.numIntersection=0,x}this.uniform=h,this.numPlanes=0,this.numIntersection=0,this.init=function(d,f){let _=d.length!==0||f||n!==0||i;return i=f,n=d.length,_},this.beginShadows=function(){s=!0,l(null)},this.endShadows=function(){s=!1},this.setGlobalState=function(d,f){t=l(d,f,0)},this.setState=function(d,f,_){let v=d.clippingPlanes,M=d.clipIntersection,x=d.clipShadows,u=r.get(d);if(!i||v===null||v.length===0||s&&!x)s?l(null):function(){h.value!==t&&(h.value=t,h.needsUpdate=n>0),e.numPlanes=n,e.numIntersection=0}();else{let m=s?0:n,g=4*m,S=u.clippingState||null;h.value=S,S=l(v,f,g,_);for(let T=0;T!==g;++T)S[T]=t[T];u.clippingState=S,this.numIntersection=M?this.numPlanes:0,this.numPlanes+=m}}}var r0=[.125,.215,.35,.446,.526,.582],ul=20,dl=new ss,s0=new Je,xp=null,yp=0,Mp=0,bp=!1,u1=new P,Fh=class{constructor(e){this._renderer=e,this._pingPongRenderTarget=null,this._lodMax=0,this._cubeSize=0,this._sizeLods=[],this._sigmas=[],this._lodMeshes=[],this._backgroundBox=null,this._cubemapMaterial=null,this._equirectMaterial=null,this._blurMaterial=null,this._ggxMaterial=null}fromScene(e,t=0,n=.1,i=100,s={}){let{size:a=256,position:o=u1}=s;xp=this._renderer.getRenderTarget(),yp=this._renderer.getActiveCubeFace(),Mp=this._renderer.getActiveMipmapLevel(),bp=this._renderer.xr.enabled,this._renderer.xr.enabled=!1,this._setSize(a);let h=this._allocateTargets();return h.depthBuffer=!0,this._sceneToCubeUV(e,n,i,h,o),t>0&&this._blur(h,0,0,t),this._applyPMREM(h),this._cleanup(h),h}fromEquirectangular(e,t=null){return this._fromTexture(e,t)}fromCubemap(e,t=null){return this._fromTexture(e,t)}compileCubemapShader(){this._cubemapMaterial===null&&(this._cubemapMaterial=l0(),this._compileMaterial(this._cubemapMaterial))}compileEquirectangularShader(){this._equirectMaterial===null&&(this._equirectMaterial=o0(),this._compileMaterial(this._equirectMaterial))}dispose(){this._dispose(),this._cubemapMaterial!==null&&this._cubemapMaterial.dispose(),this._equirectMaterial!==null&&this._equirectMaterial.dispose(),this._backgroundBox!==null&&(this._backgroundBox.geometry.dispose(),this._backgroundBox.material.dispose())}_setSize(e){this._lodMax=Math.floor(Math.log2(e)),this._cubeSize=Math.pow(2,this._lodMax)}_dispose(){this._blurMaterial!==null&&this._blurMaterial.dispose(),this._ggxMaterial!==null&&this._ggxMaterial.dispose(),this._pingPongRenderTarget!==null&&this._pingPongRenderTarget.dispose();for(let e=0;e<this._lodMeshes.length;e++)this._lodMeshes[e].geometry.dispose()}_cleanup(e){this._renderer.setRenderTarget(xp,yp,Mp),this._renderer.xr.enabled=bp,e.scissorTest=!1,Va(e,0,0,e.width,e.height)}_fromTexture(e,t){e.mapping===za||e.mapping===Ns?this._setSize(e.image.length===0?16:e.image[0].width||e.image[0].image.width):this._setSize(e.image.width/4),xp=this._renderer.getRenderTarget(),yp=this._renderer.getActiveCubeFace(),Mp=this._renderer.getActiveMipmapLevel(),bp=this._renderer.xr.enabled,this._renderer.xr.enabled=!1;let n=t||this._allocateTargets();return this._textureToCubeUV(e,n),this._applyPMREM(n),this._cleanup(n),n}_allocateTargets(){let e=3*Math.max(this._cubeSize,112),t=4*this._cubeSize,n={magFilter:Bn,minFilter:Bn,generateMipmaps:!1,type:Oi,format:Yi,colorSpace:Es,depthBuffer:!1},i=a0(e,t,n);if(this._pingPongRenderTarget===null||this._pingPongRenderTarget.width!==e||this._pingPongRenderTarget.height!==t){this._pingPongRenderTarget!==null&&this._dispose(),this._pingPongRenderTarget=a0(e,t,n);let{_lodMax:s}=this;({lodMeshes:this._lodMeshes,sizeLods:this._sizeLods,sigmas:this._sigmas}=function(a){let o=[],h=[],l=[],d=a,f=a-4+1+r0.length;for(let _=0;_<f;_++){let v=Math.pow(2,d);o.push(v);let M=1/v;_>a-4?M=r0[_-a+4-1]:_===0&&(M=0),h.push(M);let x=1/(v-2),u=-x,m=1+x,g=[u,u,m,u,m,m,u,u,m,m,u,m],S=6,T=6,A=3,R=2,O=1,H=new Float32Array(A*T*S),U=new Float32Array(R*T*S),q=new Float32Array(O*T*S);for(let te=0;te<S;te++){let Q=te%3*2/3-1,ne=te>2?0:-1,oe=[Q,ne,0,Q+2/3,ne,0,Q+2/3,ne+1,0,Q,ne,0,Q+2/3,ne+1,0,Q,ne+1,0];H.set(oe,A*T*te),U.set(g,R*T*te);let he=[te,te,te,te,te,te];q.set(he,O*T*te)}let se=new Nt;se.setAttribute("position",new on(H,A)),se.setAttribute("uv",new on(U,R)),se.setAttribute("faceIndex",new on(q,O)),l.push(new Ht(se,null)),d>4&&d--}return{lodMeshes:l,sizeLods:o,sigmas:h}}(s)),this._blurMaterial=function(a,o,h){let l=new Float32Array(ul),d=new P(0,1,0);return new li({name:"SphericalGaussianBlur",defines:{n:ul,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/h,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},samples:{value:1},weights:{value:l},latitudinal:{value:!1},dTheta:{value:0},mipInt:{value:0},poleAxis:{value:d}},vertexShader:Oh(),fragmentShader:`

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
		`,blending:or,depthTest:!1,depthWrite:!1})}(s,e,t),this._ggxMaterial=function(a,o,h){return new li({name:"PMREMGGXConvolution",defines:{GGX_SAMPLES:256,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/h,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},roughness:{value:0},mipInt:{value:0}},vertexShader:Oh(),fragmentShader:`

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
		`,blending:or,depthTest:!1,depthWrite:!1})}(s,e,t)}return i}_compileMaterial(e){let t=new Ht(new Nt,e);this._renderer.compile(t,dl)}_sceneToCubeUV(e,t,n,i,s){let a=new Pn(90,1,t,n),o=[1,-1,1,1,1,1],h=[1,1,1,-1,-1,-1],l=this._renderer,d=l.autoClear,f=l.toneMapping;l.getClearColor(s0),l.toneMapping=Xi,l.autoClear=!1,l.state.buffers.depth.getReversed()&&(l.setRenderTarget(i),l.clearDepth(),l.setRenderTarget(null)),this._backgroundBox===null&&(this._backgroundBox=new Ht(new Wn,new An({name:"PMREM.Background",side:pi,depthWrite:!1,depthTest:!1})));let _=this._backgroundBox,v=_.material,M=!1,x=e.background;x?x.isColor&&(v.color.copy(x),e.background=null,M=!0):(v.color.copy(s0),M=!0);for(let u=0;u<6;u++){let m=u%3;m===0?(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x+h[u],s.y,s.z)):m===1?(a.up.set(0,0,o[u]),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y+h[u],s.z)):(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y,s.z+h[u]));let g=this._cubeSize;Va(i,m*g,u>2?g:0,g,g),l.setRenderTarget(i),M&&l.render(_,a),l.render(e,a)}l.toneMapping=f,l.autoClear=d,e.background=x}_textureToCubeUV(e,t){let n=this._renderer,i=e.mapping===za||e.mapping===Ns;i?(this._cubemapMaterial===null&&(this._cubemapMaterial=l0()),this._cubemapMaterial.uniforms.flipEnvMap.value=e.isRenderTargetTexture===!1?-1:1):this._equirectMaterial===null&&(this._equirectMaterial=o0());let s=i?this._cubemapMaterial:this._equirectMaterial,a=this._lodMeshes[0];a.material=s,s.uniforms.envMap.value=e;let o=this._cubeSize;Va(t,0,0,3*o,2*o),n.setRenderTarget(t),n.render(a,dl)}_applyPMREM(e){let t=this._renderer,n=t.autoClear;t.autoClear=!1;let i=this._lodMeshes.length;for(let s=1;s<i;s++)this._applyGGXFilter(e,s-1,s);t.autoClear=n}_applyGGXFilter(e,t,n){let i=this._renderer,s=this._pingPongRenderTarget,a=this._ggxMaterial,o=this._lodMeshes[n];o.material=a;let h=a.uniforms,l=n/(this._lodMeshes.length-1),d=t/(this._lodMeshes.length-1),f=Math.sqrt(l*l-d*d)*(0+1.25*l),{_lodMax:_}=this,v=this._sizeLods[n],M=3*v*(n>_-4?n-_+4:0),x=4*(this._cubeSize-v);h.envMap.value=e.texture,h.roughness.value=f,h.mipInt.value=_-t,Va(s,M,x,3*v,2*v),i.setRenderTarget(s),i.render(o,dl),h.envMap.value=s.texture,h.roughness.value=0,h.mipInt.value=_-n,Va(e,M,x,3*v,2*v),i.setRenderTarget(e),i.render(o,dl)}_blur(e,t,n,i,s){let a=this._pingPongRenderTarget;this._halfBlur(e,a,t,n,i,"latitudinal",s),this._halfBlur(a,e,n,n,i,"longitudinal",s)}_halfBlur(e,t,n,i,s,a,o){let h=this._renderer,l=this._blurMaterial;a!=="latitudinal"&&a!=="longitudinal"&&bt("blur direction must be either latitudinal or longitudinal!");let d=this._lodMeshes[i];d.material=l;let f=l.uniforms,_=this._sizeLods[n]-1,v=isFinite(s)?Math.PI/(2*_):2*Math.PI/39,M=s/v,x=isFinite(s)?1+Math.floor(3*M):ul;x>ul&&_t(`sigmaRadians, ${s}, is too large and will clip, as it requested ${x} samples when the maximum is set to 20`);let u=[],m=0;for(let T=0;T<ul;++T){let A=T/M,R=Math.exp(-A*A/2);u.push(R),T===0?m+=R:T<x&&(m+=2*R)}for(let T=0;T<u.length;T++)u[T]=u[T]/m;f.envMap.value=e.texture,f.samples.value=x,f.weights.value=u,f.latitudinal.value=a==="latitudinal",o&&(f.poleAxis.value=o);let{_lodMax:g}=this;f.dTheta.value=v,f.mipInt.value=g-n;let S=this._sizeLods[i];Va(t,3*S*(i>g-4?i-g+4:0),4*(this._cubeSize-S),3*S,2*S),h.setRenderTarget(t),h.render(d,dl)}};function a0(r,e,t){let n=new Vn(r,e,t);return n.texture.mapping=cl,n.texture.name="PMREM.cubeUv",n.scissorTest=!0,n}function Va(r,e,t,n,i){r.viewport.set(e,t,n,i),r.scissor.set(e,t,n,i)}function o0(){return new li({name:"EquirectangularToCubeUV",uniforms:{envMap:{value:null}},vertexShader:Oh(),fragmentShader:`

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
		`,blending:or,depthTest:!1,depthWrite:!1})}function l0(){return new li({name:"CubemapToCubeUV",uniforms:{envMap:{value:null},flipEnvMap:{value:-1}},vertexShader:Oh(),fragmentShader:`

			precision mediump float;
			precision mediump int;

			uniform float flipEnvMap;

			varying vec3 vOutputDirection;

			uniform samplerCube envMap;

			void main() {

				gl_FragColor = textureCube( envMap, vec3( flipEnvMap * vOutputDirection.x, vOutputDirection.yz ) );

			}
		`,blending:or,depthTest:!1,depthWrite:!1})}function Oh(){return`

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
	`}var Bh=class extends Vn{constructor(e=1,t={}){super(e,e,t),this.isWebGLCubeRenderTarget=!0;let n={width:e,height:e,depth:1},i=[n,n,n,n,n,n];this.texture=new Wo(i),this._setTextureOptions(t),this.texture.isRenderTargetTexture=!0}fromEquirectangularTexture(e,t){this.texture.type=t.type,this.texture.colorSpace=t.colorSpace,this.texture.generateMipmaps=t.generateMipmaps,this.texture.minFilter=t.minFilter,this.texture.magFilter=t.magFilter;let n={uniforms:{tEquirect:{value:null}},vertexShader:`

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
			`},i=new Wn(5,5,5),s=new li({name:"CubemapFromEquirect",uniforms:ks(n.uniforms),vertexShader:n.vertexShader,fragmentShader:n.fragmentShader,side:pi,blending:or});s.uniforms.tEquirect.value=t;let a=new Ht(i,s),o=t.minFilter;return t.minFilter===Fs&&(t.minFilter=Bn),new gh(1,10,this).update(e,a),t.minFilter=o,a.geometry.dispose(),a.material.dispose(),this}clear(e,t=!0,n=!0,i=!0){let s=e.getRenderTarget();for(let a=0;a<6;a++)e.setRenderTarget(this,a),e.clear(t,n,i);e.setRenderTarget(s)}};function d1(r){let e=new WeakMap,t=new WeakMap,n=null;function i(o,h){return h===xh?o.mapping=za:h===yh&&(o.mapping=Ns),o}function s(o){let h=o.target;h.removeEventListener("dispose",s);let l=e.get(h);l!==void 0&&(e.delete(h),l.dispose())}function a(o){let h=o.target;h.removeEventListener("dispose",a);let l=t.get(h);l!==void 0&&(t.delete(h),l.dispose())}return{get:function(o,h=!1){return o==null?null:h?function(l){if(l&&l.isTexture){let d=l.mapping,f=d===xh||d===yh,_=d===za||d===Ns;if(f||_){let v=t.get(l),M=v!==void 0?v.texture.pmremVersion:0;if(l.isRenderTargetTexture&&l.pmremVersion!==M)return n===null&&(n=new Fh(r)),v=f?n.fromEquirectangular(l,v):n.fromCubemap(l,v),v.texture.pmremVersion=l.pmremVersion,t.set(l,v),v.texture;if(v!==void 0)return v.texture;{let x=l.image;return f&&x&&x.height>0||_&&x&&function(u){let m=0,g=6;for(let S=0;S<g;S++)u[S]!==void 0&&m++;return m===g}(x)?(n===null&&(n=new Fh(r)),v=f?n.fromEquirectangular(l):n.fromCubemap(l),v.texture.pmremVersion=l.pmremVersion,t.set(l,v),l.addEventListener("dispose",a),v.texture):null}}}return l}(o):function(l){if(l&&l.isTexture){let d=l.mapping;if(d===xh||d===yh){if(e.has(l))return i(e.get(l).texture,l.mapping);{let f=l.image;if(f&&f.height>0){let _=new Bh(f.height);return _.fromEquirectangularTexture(r,l),e.set(l,_),l.addEventListener("dispose",s),i(_.texture,l.mapping)}return null}}}return l}(o)},dispose:function(){e=new WeakMap,t=new WeakMap,n!==null&&(n.dispose(),n=null)}}}function p1(r){let e={};function t(n){if(e[n]!==void 0)return e[n];let i=r.getExtension(n);return e[n]=i,i}return{has:function(n){return t(n)!==null},init:function(){t("EXT_color_buffer_float"),t("WEBGL_clip_cull_distance"),t("OES_texture_float_linear"),t("EXT_color_buffer_half_float"),t("WEBGL_multisampled_render_to_texture"),t("WEBGL_render_shared_exponent")},get:function(n){let i=t(n);return i===null&&Fo("WebGLRenderer: "+n+" extension not supported."),i}}}function f1(r,e,t,n){let i={},s=new WeakMap;function a(h){let l=h.target;l.index!==null&&e.remove(l.index);for(let f in l.attributes)e.remove(l.attributes[f]);l.removeEventListener("dispose",a),delete i[l.id];let d=s.get(l);d&&(e.remove(d),s.delete(l)),n.releaseStatesOfGeometry(l),l.isInstancedBufferGeometry===!0&&delete l._maxInstanceCount,t.memory.geometries--}function o(h){let l=[],d=h.index,f=h.attributes.position,_=0;if(f===void 0)return;if(d!==null){let x=d.array;_=d.version;for(let u=0,m=x.length;u<m;u+=3){let g=x[u+0],S=x[u+1],T=x[u+2];l.push(g,S,S,T,T,g)}}else{let x=f.array;_=f.version;for(let u=0,m=x.length/3-1;u<m;u+=3){let g=u+0,S=u+1,T=u+2;l.push(g,S,S,T,T,g)}}let v=new(f.count>=65535?ko:zo)(l,1);v.version=_;let M=s.get(h);M&&e.remove(M),s.set(h,v)}return{get:function(h,l){return i[l.id]===!0||(l.addEventListener("dispose",a),i[l.id]=!0,t.memory.geometries++),l},update:function(h){let l=h.attributes;for(let d in l)e.update(l[d],r.ARRAY_BUFFER)},getWireframeAttribute:function(h){let l=s.get(h);if(l){let d=h.index;d!==null&&l.version<d.version&&o(h)}else o(h);return s.get(h)}}}function m1(r,e,t){let n,i,s;function a(o,h,l){l!==0&&(r.drawElementsInstanced(n,h,i,o*s,l),t.update(h,n,l))}this.setMode=function(o){n=o},this.setIndex=function(o){i=o.type,s=o.bytesPerElement},this.render=function(o,h){r.drawElements(n,h,i,o*s),t.update(h,n,1)},this.renderInstances=a,this.renderMultiDraw=function(o,h,l){if(l===0)return;e.get("WEBGL_multi_draw").multiDrawElementsWEBGL(n,h,0,i,o,0,l);let d=0;for(let f=0;f<l;f++)d+=h[f];t.update(d,n,1)},this.renderMultiDrawInstances=function(o,h,l,d){if(l===0)return;let f=e.get("WEBGL_multi_draw");if(f===null)for(let _=0;_<o.length;_++)a(o[_]/s,h[_],d[_]);else{f.multiDrawElementsInstancedWEBGL(n,h,0,i,o,0,d,0,l);let _=0;for(let v=0;v<l;v++)_+=h[v]*d[v];t.update(_,n,1)}}}function g1(r){let e={frame:0,calls:0,triangles:0,points:0,lines:0};return{memory:{geometries:0,textures:0},render:e,programs:null,autoReset:!0,reset:function(){e.calls=0,e.triangles=0,e.points=0,e.lines=0},update:function(t,n,i){switch(e.calls++,n){case r.TRIANGLES:e.triangles+=i*(t/3);break;case r.LINES:e.lines+=i*(t/2);break;case r.LINE_STRIP:e.lines+=i*(t-1);break;case r.LINE_LOOP:e.lines+=i*t;break;case r.POINTS:e.points+=i*t;break;default:bt("WebGLInfo: Unknown draw mode:",n)}}}}function v1(r,e,t){let n=new WeakMap,i=new an;return{update:function(s,a,o){let h=s.morphTargetInfluences,l=a.morphAttributes.position||a.morphAttributes.normal||a.morphAttributes.color,d=l!==void 0?l.length:0,f=n.get(a);if(f===void 0||f.count!==d){let H=function(){R.dispose(),n.delete(a),a.removeEventListener("dispose",H)};f!==void 0&&f.texture.dispose();let _=a.morphAttributes.position!==void 0,v=a.morphAttributes.normal!==void 0,M=a.morphAttributes.color!==void 0,x=a.morphAttributes.position||[],u=a.morphAttributes.normal||[],m=a.morphAttributes.color||[],g=0;_===!0&&(g=1),v===!0&&(g=2),M===!0&&(g=3);let S=a.attributes.position.count*g,T=1;S>e.maxTextureSize&&(T=Math.ceil(S/e.maxTextureSize),S=e.maxTextureSize);let A=new Float32Array(S*T*4*d),R=new Oo(A,S,T,d);R.type=Fi,R.needsUpdate=!0;let O=4*g;for(let U=0;U<d;U++){let q=x[U],se=u[U],te=m[U],Q=S*T*4*U;for(let ne=0;ne<q.count;ne++){let oe=ne*O;_===!0&&(i.fromBufferAttribute(q,ne),A[Q+oe+0]=i.x,A[Q+oe+1]=i.y,A[Q+oe+2]=i.z,A[Q+oe+3]=0),v===!0&&(i.fromBufferAttribute(se,ne),A[Q+oe+4]=i.x,A[Q+oe+5]=i.y,A[Q+oe+6]=i.z,A[Q+oe+7]=0),M===!0&&(i.fromBufferAttribute(te,ne),A[Q+oe+8]=i.x,A[Q+oe+9]=i.y,A[Q+oe+10]=i.z,A[Q+oe+11]=te.itemSize===4?i.w:1)}}f={count:d,texture:R,size:new Fe(S,T)},n.set(a,f),a.addEventListener("dispose",H)}if(s.isInstancedMesh===!0&&s.morphTexture!==null)o.getUniforms().setValue(r,"morphTexture",s.morphTexture,t);else{let _=0;for(let M=0;M<h.length;M++)_+=h[M];let v=a.morphTargetsRelative?1:1-_;o.getUniforms().setValue(r,"morphTargetBaseInfluence",v),o.getUniforms().setValue(r,"morphTargetInfluences",h)}o.getUniforms().setValue(r,"morphTargetsTexture",f.texture,t),o.getUniforms().setValue(r,"morphTargetsTextureSize",f.size)}}}function _1(r,e,t,n,i){let s=new WeakMap;function a(o){let h=o.target;h.removeEventListener("dispose",a),n.releaseStatesOfObject(h),t.remove(h.instanceMatrix),h.instanceColor!==null&&t.remove(h.instanceColor)}return{update:function(o){let h=i.render.frame,l=o.geometry,d=e.get(o,l);if(s.get(d)!==h&&(e.update(d),s.set(d,h)),o.isInstancedMesh&&(o.hasEventListener("dispose",a)===!1&&o.addEventListener("dispose",a),s.get(o)!==h&&(t.update(o.instanceMatrix,r.ARRAY_BUFFER),o.instanceColor!==null&&t.update(o.instanceColor,r.ARRAY_BUFFER),s.set(o,h))),o.isSkinnedMesh){let f=o.skeleton;s.get(f)!==h&&(f.update(),s.set(f,h))}return d},dispose:function(){s=new WeakMap}}}var x1={[bd]:"LINEAR_TONE_MAPPING",[Sd]:"REINHARD_TONE_MAPPING",[Ed]:"CINEON_TONE_MAPPING",[ll]:"ACES_FILMIC_TONE_MAPPING",[wd]:"AGX_TONE_MAPPING",[Ad]:"NEUTRAL_TONE_MAPPING",[Td]:"CUSTOM_TONE_MAPPING"};function y1(r,e,t,n,i){let s=new Vn(e,t,{type:r,depthBuffer:n,stencilBuffer:i}),a=new Vn(e,t,{type:Oi,depthBuffer:!1,stencilBuffer:!1}),o=new Nt;o.setAttribute("position",new it([-1,3,0,-1,-1,0,3,-1,0],3)),o.setAttribute("uv",new it([0,2,0,0,2,0],2));let h=new nh({uniforms:{tDiffuse:{value:null}},vertexShader:`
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
			}`,depthTest:!1,depthWrite:!1}),l=new Ht(o,h),d=new ss(-1,1,1,-1,0,1),f,_=null,v=null,M=!1,x=null,u=[],m=!1;this.setSize=function(g,S){s.setSize(g,S),a.setSize(g,S);for(let T=0;T<u.length;T++){let A=u[T];A.setSize&&A.setSize(g,S)}},this.setEffects=function(g){u=g,m=u.length>0&&u[0].isRenderPass===!0;let S=s.width,T=s.height;for(let A=0;A<u.length;A++){let R=u[A];R.setSize&&R.setSize(S,T)}},this.begin=function(g,S){if(M||g.toneMapping===Xi&&u.length===0)return!1;if(x=S,S!==null){let T=S.width,A=S.height;s.width===T&&s.height===A||this.setSize(T,A)}return m===!1&&g.setRenderTarget(s),f=g.toneMapping,g.toneMapping=Xi,!0},this.hasRenderPass=function(){return m},this.end=function(g,S){g.toneMapping=f,M=!0;let T=s,A=a;for(let R=0;R<u.length;R++){let O=u[R];if(O.enabled!==!1&&(O.render(g,A,T,S),O.needsSwap!==!1)){let H=T;T=A,A=H}}if(_!==g.outputColorSpace||v!==g.toneMapping){_=g.outputColorSpace,v=g.toneMapping,h.defines={},Xt.getTransfer(_)===tn&&(h.defines.SRGB_TRANSFER="");let R=x1[v];R&&(h.defines[R]=""),h.needsUpdate=!0}h.uniforms.tDiffuse.value=T.texture,g.setRenderTarget(x),g.render(l,d),x=null,M=!1},this.isCompositing=function(){return M},this.dispose=function(){s.dispose(),a.dispose(),o.dispose(),h.dispose()}}var A0=new $n,Tp=new ar(1,1),R0=new Oo,C0=new Cc,P0=new Wo,c0=[],h0=[],u0=new Float32Array(16),d0=new Float32Array(9),p0=new Float32Array(4);function Xa(r,e,t){let n=r[0];if(n<=0||n>0)return r;let i=e*t,s=c0[i];if(s===void 0&&(s=new Float32Array(i),c0[i]=s),e!==0){n.toArray(s,0);for(let a=1,o=0;a!==e;++a)o+=t,r[a].toArray(s,o)}return s}function Ln(r,e){if(r.length!==e.length)return!1;for(let t=0,n=r.length;t<n;t++)if(r[t]!==e[t])return!1;return!0}function Dn(r,e){for(let t=0,n=e.length;t<n;t++)r[t]=e[t]}function zh(r,e){let t=h0[e];t===void 0&&(t=new Int32Array(e),h0[e]=t);for(let n=0;n!==e;++n)t[n]=r.allocateTextureUnit();return t}function M1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1f(this.addr,e),t[0]=e)}function b1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2f(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2fv(this.addr,e),Dn(t,e)}}function S1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3f(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else if(e.r!==void 0)t[0]===e.r&&t[1]===e.g&&t[2]===e.b||(r.uniform3f(this.addr,e.r,e.g,e.b),t[0]=e.r,t[1]=e.g,t[2]=e.b);else{if(Ln(t,e))return;r.uniform3fv(this.addr,e),Dn(t,e)}}function E1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4f(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4fv(this.addr,e),Dn(t,e)}}function T1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix2fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;p0.set(n),r.uniformMatrix2fv(this.addr,!1,p0),Dn(t,n)}}function w1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix3fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;d0.set(n),r.uniformMatrix3fv(this.addr,!1,d0),Dn(t,n)}}function A1(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(Ln(t,e))return;r.uniformMatrix4fv(this.addr,!1,e),Dn(t,e)}else{if(Ln(t,n))return;u0.set(n),r.uniformMatrix4fv(this.addr,!1,u0),Dn(t,n)}}function R1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1i(this.addr,e),t[0]=e)}function C1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2i(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2iv(this.addr,e),Dn(t,e)}}function P1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3i(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(Ln(t,e))return;r.uniform3iv(this.addr,e),Dn(t,e)}}function I1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4i(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4iv(this.addr,e),Dn(t,e)}}function L1(r,e){let t=this.cache;t[0]!==e&&(r.uniform1ui(this.addr,e),t[0]=e)}function D1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2ui(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(Ln(t,e))return;r.uniform2uiv(this.addr,e),Dn(t,e)}}function U1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3ui(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(Ln(t,e))return;r.uniform3uiv(this.addr,e),Dn(t,e)}}function N1(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4ui(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(Ln(t,e))return;r.uniform4uiv(this.addr,e),Dn(t,e)}}function F1(r,e,t){let n=this.cache,i=t.allocateTextureUnit(),s;n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),this.type===r.SAMPLER_2D_SHADOW?(Tp.compareFunction=t.isReversedDepthBuffer()?Lh:Ih,s=Tp):s=A0,t.setTexture2D(e||s,i)}function O1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture3D(e||C0,i)}function B1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTextureCube(e||P0,i)}function z1(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture2DArray(e||R0,i)}function k1(r,e){r.uniform1fv(this.addr,e)}function H1(r,e){let t=Xa(e,this.size,2);r.uniform2fv(this.addr,t)}function G1(r,e){let t=Xa(e,this.size,3);r.uniform3fv(this.addr,t)}function V1(r,e){let t=Xa(e,this.size,4);r.uniform4fv(this.addr,t)}function W1(r,e){let t=Xa(e,this.size,4);r.uniformMatrix2fv(this.addr,!1,t)}function j1(r,e){let t=Xa(e,this.size,9);r.uniformMatrix3fv(this.addr,!1,t)}function X1(r,e){let t=Xa(e,this.size,16);r.uniformMatrix4fv(this.addr,!1,t)}function q1(r,e){r.uniform1iv(this.addr,e)}function Y1(r,e){r.uniform2iv(this.addr,e)}function Z1(r,e){r.uniform3iv(this.addr,e)}function J1(r,e){r.uniform4iv(this.addr,e)}function K1(r,e){r.uniform1uiv(this.addr,e)}function $1(r,e){r.uniform2uiv(this.addr,e)}function Q1(r,e){r.uniform3uiv(this.addr,e)}function ev(r,e){r.uniform4uiv(this.addr,e)}function tv(r,e,t){let n=this.cache,i=e.length,s=zh(t,i),a;Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s)),a=this.type===r.SAMPLER_2D_SHADOW?Tp:A0;for(let o=0;o!==i;++o)t.setTexture2D(e[o]||a,s[o])}function nv(r,e,t){let n=this.cache,i=e.length,s=zh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTexture3D(e[a]||C0,s[a])}function iv(r,e,t){let n=this.cache,i=e.length,s=zh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTextureCube(e[a]||P0,s[a])}function rv(r,e,t){let n=this.cache,i=e.length,s=zh(t,i);Ln(n,s)||(r.uniform1iv(this.addr,s),Dn(n,s));for(let a=0;a!==i;++a)t.setTexture2DArray(e[a]||R0,s[a])}var wp=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.setValue=function(i){switch(i){case 5126:return M1;case 35664:return b1;case 35665:return S1;case 35666:return E1;case 35674:return T1;case 35675:return w1;case 35676:return A1;case 5124:case 35670:return R1;case 35667:case 35671:return C1;case 35668:case 35672:return P1;case 35669:case 35673:return I1;case 5125:return L1;case 36294:return D1;case 36295:return U1;case 36296:return N1;case 35678:case 36198:case 36298:case 36306:case 35682:return F1;case 35679:case 36299:case 36307:return O1;case 35680:case 36300:case 36308:case 36293:return B1;case 36289:case 36303:case 36311:case 36292:return z1}}(t.type)}},Ap=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.size=t.size,this.setValue=function(i){switch(i){case 5126:return k1;case 35664:return H1;case 35665:return G1;case 35666:return V1;case 35674:return W1;case 35675:return j1;case 35676:return X1;case 5124:case 35670:return q1;case 35667:case 35671:return Y1;case 35668:case 35672:return Z1;case 35669:case 35673:return J1;case 5125:return K1;case 36294:return $1;case 36295:return Q1;case 36296:return ev;case 35678:case 36198:case 36298:case 36306:case 35682:return tv;case 35679:case 36299:case 36307:return nv;case 35680:case 36300:case 36308:case 36293:return iv;case 36289:case 36303:case 36311:case 36292:return rv}}(t.type)}},Rp=class{constructor(e){this.id=e,this.seq=[],this.map={}}setValue(e,t,n){let i=this.seq;for(let s=0,a=i.length;s!==a;++s){let o=i[s];o.setValue(e,t[o.id],n)}}},Sp=/(\w+)(\])?(\[|\.)?/g;function f0(r,e){r.seq.push(e),r.map[e.id]=e}function sv(r,e,t){let n=r.name,i=n.length;for(Sp.lastIndex=0;;){let s=Sp.exec(n),a=Sp.lastIndex,o=s[1],h=s[2]==="]",l=s[3];if(h&&(o|=0),l===void 0||l==="["&&a+2===i){f0(t,l===void 0?new wp(o,r,e):new Ap(o,r,e));break}{let d=t.map[o];d===void 0&&(d=new Rp(o),f0(t,d)),t=d}}}var Wa=class{constructor(e,t){this.seq=[],this.map={};let n=e.getProgramParameter(t,e.ACTIVE_UNIFORMS);for(let a=0;a<n;++a){let o=e.getActiveUniform(t,a);sv(o,e.getUniformLocation(t,o.name),this)}let i=[],s=[];for(let a of this.seq)a.type===e.SAMPLER_2D_SHADOW||a.type===e.SAMPLER_CUBE_SHADOW||a.type===e.SAMPLER_2D_ARRAY_SHADOW?i.push(a):s.push(a);i.length>0&&(this.seq=i.concat(s))}setValue(e,t,n,i){let s=this.map[t];s!==void 0&&s.setValue(e,n,i)}setOptional(e,t,n){let i=t[n];i!==void 0&&this.setValue(e,n,i)}static upload(e,t,n,i){for(let s=0,a=t.length;s!==a;++s){let o=t[s],h=n[o.id];h.needsUpdate!==!1&&o.setValue(e,h.value,i)}}static seqWithValue(e,t){let n=[];for(let i=0,s=e.length;i!==s;++i){let a=e[i];a.id in t&&n.push(a)}return n}};function m0(r,e,t){let n=r.createShader(e);return r.shaderSource(n,t),r.compileShader(n),n}var av=0,g0=new Dt;function v0(r,e,t){let n=r.getShaderParameter(e,r.COMPILE_STATUS),i=(r.getShaderInfoLog(e)||"").trim();if(n&&i==="")return"";let s=/ERROR: 0:(\d+)/.exec(i);if(s){let a=parseInt(s[1]);return t.toUpperCase()+`

`+i+`

`+function(o,h){let l=o.split(`
`),d=[],f=Math.max(h-6,0),_=Math.min(h+6,l.length);for(let v=f;v<_;v++){let M=v+1;d.push(`${M===h?">":" "} ${M}: ${l[v]}`)}return d.join(`
`)}(r.getShaderSource(e),a)}return i}function ov(r,e){let t=function(n){Xt._getMatrix(g0,Xt.workingColorSpace,n);let i=`mat3( ${g0.elements.map(s=>s.toFixed(4))} )`;switch(Xt.getTransfer(n)){case No:return[i,"LinearTransferOETF"];case tn:return[i,"sRGBTransferOETF"];default:return _t("WebGLProgram: Unsupported color space: ",n),[i,"LinearTransferOETF"]}}(e);return[`vec4 ${r}( vec4 value ) {`,`	return ${t[1]}( vec4( value.rgb * ${t[0]}, value.a ) );`,"}"].join(`
`)}var lv={[bd]:"Linear",[Sd]:"Reinhard",[Ed]:"Cineon",[ll]:"ACESFilmic",[wd]:"AgX",[Ad]:"Neutral",[Td]:"Custom"};function cv(r,e){let t=lv[e];return t===void 0?(_t("WebGLProgram: Unsupported toneMapping:",e),"vec3 "+r+"( vec3 color ) { return LinearToneMapping( color ); }"):"vec3 "+r+"( vec3 color ) { return "+t+"ToneMapping( color ); }"}var Nh=new P;function hv(){return Xt.getLuminanceCoefficients(Nh),["float luminance( const in vec3 rgb ) {",`	const vec3 weights = vec3( ${Nh.x.toFixed(4)}, ${Nh.y.toFixed(4)}, ${Nh.z.toFixed(4)} );`,"	return dot( weights, rgb );","}"].join(`
`)}function pl(r){return r!==""}function _0(r,e){let t=e.numSpotLightShadows+e.numSpotLightMaps-e.numSpotLightShadowsWithMaps;return r.replace(/NUM_DIR_LIGHTS/g,e.numDirLights).replace(/NUM_SPOT_LIGHTS/g,e.numSpotLights).replace(/NUM_SPOT_LIGHT_MAPS/g,e.numSpotLightMaps).replace(/NUM_SPOT_LIGHT_COORDS/g,t).replace(/NUM_RECT_AREA_LIGHTS/g,e.numRectAreaLights).replace(/NUM_POINT_LIGHTS/g,e.numPointLights).replace(/NUM_HEMI_LIGHTS/g,e.numHemiLights).replace(/NUM_DIR_LIGHT_SHADOWS/g,e.numDirLightShadows).replace(/NUM_SPOT_LIGHT_SHADOWS_WITH_MAPS/g,e.numSpotLightShadowsWithMaps).replace(/NUM_SPOT_LIGHT_SHADOWS/g,e.numSpotLightShadows).replace(/NUM_POINT_LIGHT_SHADOWS/g,e.numPointLightShadows)}function x0(r,e){return r.replace(/NUM_CLIPPING_PLANES/g,e.numClippingPlanes).replace(/UNION_CLIPPING_PLANES/g,e.numClippingPlanes-e.numClipIntersection)}var uv=/^[ \t]*#include +<([\w\d./]+)>/gm;function Cp(r){return r.replace(uv,pv)}var dv=new Map;function pv(r,e){let t=zt[e];if(t===void 0){let n=dv.get(e);if(n===void 0)throw new Error("Can not resolve #include <"+e+">");t=zt[n],_t('WebGLRenderer: Shader chunk "%s" has been deprecated. Use "%s" instead.',e,n)}return Cp(t)}var fv=/#pragma unroll_loop_start\s+for\s*\(\s*int\s+i\s*=\s*(\d+)\s*;\s*i\s*<\s*(\d+)\s*;\s*i\s*\+\+\s*\)\s*{([\s\S]+?)}\s+#pragma unroll_loop_end/g;function y0(r){return r.replace(fv,mv)}function mv(r,e,t,n){let i="";for(let s=parseInt(e);s<parseInt(t);s++)i+=n.replace(/\[\s*i\s*\]/g,"[ "+s+" ]").replace(/UNROLLED_LOOP_INDEX/g,s);return i}function M0(r){let e=`precision ${r.precision} float;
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
#define LOW_PRECISION`),e}var gv={[Ds]:"SHADOWMAP_TYPE_PCF",[Fa]:"SHADOWMAP_TYPE_VSM"},vv={[za]:"ENVMAP_TYPE_CUBE",[Ns]:"ENVMAP_TYPE_CUBE",[cl]:"ENVMAP_TYPE_CUBE_UV"},_v={[Ns]:"ENVMAP_MODE_REFRACTION"},xv={[Um]:"ENVMAP_BLENDING_MULTIPLY",[Nm]:"ENVMAP_BLENDING_MIX",[Fm]:"ENVMAP_BLENDING_ADD"};function yv(r,e,t,n){let i=r.getContext(),s=t.defines,a=t.vertexShader,o=t.fragmentShader,h=function(se){return gv[se.shadowMapType]||"SHADOWMAP_TYPE_BASIC"}(t),l=function(se){return se.envMap===!1?"ENVMAP_TYPE_CUBE":vv[se.envMapMode]||"ENVMAP_TYPE_CUBE"}(t),d=function(se){return se.envMap===!1?"ENVMAP_MODE_REFLECTION":_v[se.envMapMode]||"ENVMAP_MODE_REFLECTION"}(t),f=function(se){return se.envMap===!1?"ENVMAP_BLENDING_NONE":xv[se.combine]||"ENVMAP_BLENDING_NONE"}(t),_=function(se){let te=se.envMapCubeUVHeight;if(te===null)return null;let Q=Math.log2(te)-2,ne=1/te;return{texelWidth:1/(3*Math.max(Math.pow(2,Q),112)),texelHeight:ne,maxMip:Q}}(t),v=function(se){return[se.extensionClipCullDistance?"#extension GL_ANGLE_clip_cull_distance : require":"",se.extensionMultiDraw?"#extension GL_ANGLE_multi_draw : require":""].filter(pl).join(`
`)}(t),M=function(se){let te=[];for(let Q in se){let ne=se[Q];ne!==!1&&te.push("#define "+Q+" "+ne)}return te.join(`
`)}(s),x=i.createProgram(),u,m,g=t.glslVersion?"#version "+t.glslVersion+`
`:"";t.isRawShaderMaterial?(u=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M].filter(pl).join(`
`),u.length>0&&(u+=`
`),m=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M].filter(pl).join(`
`),m.length>0&&(m+=`
`)):(u=[M0(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M,t.extensionClipCullDistance?"#define USE_CLIP_DISTANCE":"",t.batching?"#define USE_BATCHING":"",t.batchingColor?"#define USE_BATCHING_COLOR":"",t.instancing?"#define USE_INSTANCING":"",t.instancingColor?"#define USE_INSTANCING_COLOR":"",t.instancingMorph?"#define USE_INSTANCING_MORPH":"",t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.map?"#define USE_MAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+d:"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.displacementMap?"#define USE_DISPLACEMENTMAP":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.mapUv?"#define MAP_UV "+t.mapUv:"",t.alphaMapUv?"#define ALPHAMAP_UV "+t.alphaMapUv:"",t.lightMapUv?"#define LIGHTMAP_UV "+t.lightMapUv:"",t.aoMapUv?"#define AOMAP_UV "+t.aoMapUv:"",t.emissiveMapUv?"#define EMISSIVEMAP_UV "+t.emissiveMapUv:"",t.bumpMapUv?"#define BUMPMAP_UV "+t.bumpMapUv:"",t.normalMapUv?"#define NORMALMAP_UV "+t.normalMapUv:"",t.displacementMapUv?"#define DISPLACEMENTMAP_UV "+t.displacementMapUv:"",t.metalnessMapUv?"#define METALNESSMAP_UV "+t.metalnessMapUv:"",t.roughnessMapUv?"#define ROUGHNESSMAP_UV "+t.roughnessMapUv:"",t.anisotropyMapUv?"#define ANISOTROPYMAP_UV "+t.anisotropyMapUv:"",t.clearcoatMapUv?"#define CLEARCOATMAP_UV "+t.clearcoatMapUv:"",t.clearcoatNormalMapUv?"#define CLEARCOAT_NORMALMAP_UV "+t.clearcoatNormalMapUv:"",t.clearcoatRoughnessMapUv?"#define CLEARCOAT_ROUGHNESSMAP_UV "+t.clearcoatRoughnessMapUv:"",t.iridescenceMapUv?"#define IRIDESCENCEMAP_UV "+t.iridescenceMapUv:"",t.iridescenceThicknessMapUv?"#define IRIDESCENCE_THICKNESSMAP_UV "+t.iridescenceThicknessMapUv:"",t.sheenColorMapUv?"#define SHEEN_COLORMAP_UV "+t.sheenColorMapUv:"",t.sheenRoughnessMapUv?"#define SHEEN_ROUGHNESSMAP_UV "+t.sheenRoughnessMapUv:"",t.specularMapUv?"#define SPECULARMAP_UV "+t.specularMapUv:"",t.specularColorMapUv?"#define SPECULAR_COLORMAP_UV "+t.specularColorMapUv:"",t.specularIntensityMapUv?"#define SPECULAR_INTENSITYMAP_UV "+t.specularIntensityMapUv:"",t.transmissionMapUv?"#define TRANSMISSIONMAP_UV "+t.transmissionMapUv:"",t.thicknessMapUv?"#define THICKNESSMAP_UV "+t.thicknessMapUv:"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors?"#define USE_COLOR":"",t.vertexAlphas?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.flatShading?"#define FLAT_SHADED":"",t.skinning?"#define USE_SKINNING":"",t.morphTargets?"#define USE_MORPHTARGETS":"",t.morphNormals&&t.flatShading===!1?"#define USE_MORPHNORMALS":"",t.morphColors?"#define USE_MORPHCOLORS":"",t.morphTargetsCount>0?"#define MORPHTARGETS_TEXTURE_STRIDE "+t.morphTextureStride:"",t.morphTargetsCount>0?"#define MORPHTARGETS_COUNT "+t.morphTargetsCount:"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+h:"",t.sizeAttenuation?"#define USE_SIZEATTENUATION":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 modelMatrix;","uniform mat4 modelViewMatrix;","uniform mat4 projectionMatrix;","uniform mat4 viewMatrix;","uniform mat3 normalMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;","#ifdef USE_INSTANCING","	attribute mat4 instanceMatrix;","#endif","#ifdef USE_INSTANCING_COLOR","	attribute vec3 instanceColor;","#endif","#ifdef USE_INSTANCING_MORPH","	uniform sampler2D morphTexture;","#endif","attribute vec3 position;","attribute vec3 normal;","attribute vec2 uv;","#ifdef USE_UV1","	attribute vec2 uv1;","#endif","#ifdef USE_UV2","	attribute vec2 uv2;","#endif","#ifdef USE_UV3","	attribute vec2 uv3;","#endif","#ifdef USE_TANGENT","	attribute vec4 tangent;","#endif","#if defined( USE_COLOR_ALPHA )","	attribute vec4 color;","#elif defined( USE_COLOR )","	attribute vec3 color;","#endif","#ifdef USE_SKINNING","	attribute vec4 skinIndex;","	attribute vec4 skinWeight;","#endif",`
`].filter(pl).join(`
`),m=[M0(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M,t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.alphaToCoverage?"#define ALPHA_TO_COVERAGE":"",t.map?"#define USE_MAP":"",t.matcap?"#define USE_MATCAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+l:"",t.envMap?"#define "+d:"",t.envMap?"#define "+f:"",_?"#define CUBEUV_TEXEL_WIDTH "+_.texelWidth:"",_?"#define CUBEUV_TEXEL_HEIGHT "+_.texelHeight:"",_?"#define CUBEUV_MAX_MIP "+_.maxMip+".0":"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoat?"#define USE_CLEARCOAT":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.dispersion?"#define USE_DISPERSION":"",t.iridescence?"#define USE_IRIDESCENCE":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaTest?"#define USE_ALPHATEST":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.sheen?"#define USE_SHEEN":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors||t.instancingColor?"#define USE_COLOR":"",t.vertexAlphas||t.batchingColor?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.gradientMap?"#define USE_GRADIENTMAP":"",t.flatShading?"#define FLAT_SHADED":"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+h:"",t.premultipliedAlpha?"#define PREMULTIPLIED_ALPHA":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.decodeVideoTexture?"#define DECODE_VIDEO_TEXTURE":"",t.decodeVideoTextureEmissive?"#define DECODE_VIDEO_TEXTURE_EMISSIVE":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 viewMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;",t.toneMapping!==Xi?"#define TONE_MAPPING":"",t.toneMapping!==Xi?zt.tonemapping_pars_fragment:"",t.toneMapping!==Xi?cv("toneMapping",t.toneMapping):"",t.dithering?"#define DITHERING":"",t.opaque?"#define OPAQUE":"",zt.colorspace_pars_fragment,ov("linearToOutputTexel",t.outputColorSpace),hv(),t.useDepthPacking?"#define DEPTH_PACKING "+t.depthPacking:"",`
`].filter(pl).join(`
`)),a=Cp(a),a=_0(a,t),a=x0(a,t),o=Cp(o),o=_0(o,t),o=x0(o,t),a=y0(a),o=y0(o),t.isRawShaderMaterial!==!0&&(g=`#version 300 es
`,u=[v,"#define attribute in","#define varying out","#define texture2D texture"].join(`
`)+`
`+u,m=["#define varying in",t.glslVersion===pp?"":"layout(location = 0) out highp vec4 pc_fragColor;",t.glslVersion===pp?"":"#define gl_FragColor pc_fragColor","#define gl_FragDepthEXT gl_FragDepth","#define texture2D texture","#define textureCube texture","#define texture2DProj textureProj","#define texture2DLodEXT textureLod","#define texture2DProjLodEXT textureProjLod","#define textureCubeLodEXT textureLod","#define texture2DGradEXT textureGrad","#define texture2DProjGradEXT textureProjGrad","#define textureCubeGradEXT textureGrad"].join(`
`)+`
`+m);let S=g+u+a,T=g+m+o,A=m0(i,i.VERTEX_SHADER,S),R=m0(i,i.FRAGMENT_SHADER,T);function O(se){if(r.debug.checkShaderErrors){let te=i.getProgramInfoLog(x)||"",Q=i.getShaderInfoLog(A)||"",ne=i.getShaderInfoLog(R)||"",oe=te.trim(),he=Q.trim(),K=ne.trim(),fe=!0,me=!0;if(i.getProgramParameter(x,i.LINK_STATUS)===!1)if(fe=!1,typeof r.debug.onShaderError=="function")r.debug.onShaderError(i,x,A,R);else{let ze=v0(i,A,"vertex"),Oe=v0(i,R,"fragment");bt("THREE.WebGLProgram: Shader Error "+i.getError()+" - VALIDATE_STATUS "+i.getProgramParameter(x,i.VALIDATE_STATUS)+`

Material Name: `+se.name+`
Material Type: `+se.type+`

Program Info Log: `+oe+`
`+ze+`
`+Oe)}else oe!==""?_t("WebGLProgram: Program Info Log:",oe):he!==""&&K!==""||(me=!1);me&&(se.diagnostics={runnable:fe,programLog:oe,vertexShader:{log:he,prefix:u},fragmentShader:{log:K,prefix:m}})}i.deleteShader(A),i.deleteShader(R),H=new Wa(i,x),U=function(te,Q){let ne={},oe=te.getProgramParameter(Q,te.ACTIVE_ATTRIBUTES);for(let he=0;he<oe;he++){let K=te.getActiveAttrib(Q,he),fe=K.name,me=1;K.type===te.FLOAT_MAT2&&(me=2),K.type===te.FLOAT_MAT3&&(me=3),K.type===te.FLOAT_MAT4&&(me=4),ne[fe]={type:K.type,location:te.getAttribLocation(Q,fe),locationSize:me}}return ne}(i,x)}let H,U;i.attachShader(x,A),i.attachShader(x,R),t.index0AttributeName!==void 0?i.bindAttribLocation(x,0,t.index0AttributeName):t.morphTargets===!0&&i.bindAttribLocation(x,0,"position"),i.linkProgram(x),this.getUniforms=function(){return H===void 0&&O(this),H},this.getAttributes=function(){return U===void 0&&O(this),U};let q=t.rendererExtensionParallelShaderCompile===!1;return this.isReady=function(){return q===!1&&(q=i.getProgramParameter(x,37297)),q},this.destroy=function(){n.releaseStatesOfProgram(this),i.deleteProgram(x),this.program=void 0},this.type=t.shaderType,this.name=t.shaderName,this.id=av++,this.cacheKey=e,this.usedTimes=1,this.program=x,this.vertexShader=A,this.fragmentShader=R,this}var Mv=0,Pp=class{constructor(){this.shaderCache=new Map,this.materialCache=new Map}update(e){let t=e.vertexShader,n=e.fragmentShader,i=this._getShaderStage(t),s=this._getShaderStage(n),a=this._getShaderCacheForMaterial(e);return a.has(i)===!1&&(a.add(i),i.usedTimes++),a.has(s)===!1&&(a.add(s),s.usedTimes++),this}remove(e){let t=this.materialCache.get(e);for(let n of t)n.usedTimes--,n.usedTimes===0&&this.shaderCache.delete(n.code);return this.materialCache.delete(e),this}getVertexShaderID(e){return this._getShaderStage(e.vertexShader).id}getFragmentShaderID(e){return this._getShaderStage(e.fragmentShader).id}dispose(){this.shaderCache.clear(),this.materialCache.clear()}_getShaderCacheForMaterial(e){let t=this.materialCache,n=t.get(e);return n===void 0&&(n=new Set,t.set(e,n)),n}_getShaderStage(e){let t=this.shaderCache,n=t.get(e);return n===void 0&&(n=new Ip(e),t.set(e,n)),n}},Ip=class{constructor(e){this.id=Mv++,this.code=e,this.usedTimes=0}};function bv(r,e,t,n,i,s){let a=new Ca,o=new Pp,h=new Set,l=[],d=new Map,f=n.logarithmicDepthBuffer,_=n.precision,v={MeshDepthMaterial:"depth",MeshDistanceMaterial:"distance",MeshNormalMaterial:"normal",MeshBasicMaterial:"basic",MeshLambertMaterial:"lambert",MeshPhongMaterial:"phong",MeshToonMaterial:"toon",MeshStandardMaterial:"physical",MeshPhysicalMaterial:"physical",MeshMatcapMaterial:"matcap",LineBasicMaterial:"basic",LineDashedMaterial:"dashed",PointsMaterial:"points",ShadowMaterial:"shadow",SpriteMaterial:"sprite"};function M(x){return h.add(x),x===0?"uv":`uv${x}`}return{getParameters:function(x,u,m,g,S){let T=g.fog,A=S.geometry,R=x.isMeshStandardMaterial||x.isMeshLambertMaterial||x.isMeshPhongMaterial?g.environment:null,O=x.isMeshStandardMaterial||x.isMeshLambertMaterial&&!x.envMap||x.isMeshPhongMaterial&&!x.envMap,H=e.get(x.envMap||R,O),U=H&&H.mapping===cl?H.image.height:null,q=v[x.type];x.precision!==null&&(_=n.getMaxPrecision(x.precision),_!==x.precision&&_t("WebGLProgram.getParameters:",x.precision,"not supported, using",_,"instead."));let se=A.morphAttributes.position||A.morphAttributes.normal||A.morphAttributes.color,te=se!==void 0?se.length:0,Q,ne,oe,he,K=0;if(A.morphAttributes.position!==void 0&&(K=1),A.morphAttributes.normal!==void 0&&(K=2),A.morphAttributes.color!==void 0&&(K=3),q){let be=cr[q];Q=be.vertexShader,ne=be.fragmentShader}else Q=x.vertexShader,ne=x.fragmentShader,o.update(x),oe=o.getVertexShaderID(x),he=o.getFragmentShaderID(x);let fe=r.getRenderTarget(),me=r.state.buffers.depth.getReversed(),ze=S.isInstancedMesh===!0,Oe=S.isBatchedMesh===!0,ue=!!x.map,xe=!!x.matcap,Re=!!H,Ue=!!x.aoMap,We=!!x.lightMap,je=!!x.bumpMap,D=!!x.normalMap,I=!!x.displacementMap,ie=!!x.emissiveMap,X=!!x.metalnessMap,C=!!x.roughnessMap,B=x.anisotropy>0,$=x.clearcoat>0,ee=x.dispersion>0,Te=x.iridescence>0,we=x.sheen>0,re=x.transmission>0,Me=B&&!!x.anisotropyMap,Se=$&&!!x.clearcoatMap,ge=$&&!!x.clearcoatNormalMap,Ee=$&&!!x.clearcoatRoughnessMap,Le=Te&&!!x.iridescenceMap,Ve=Te&&!!x.iridescenceThicknessMap,et=we&&!!x.sheenColorMap,tt=we&&!!x.sheenRoughnessMap,ht=!!x.specularMap,Xe=!!x.specularColorMap,L=!!x.specularIntensityMap,ve=re&&!!x.transmissionMap,j=re&&!!x.thicknessMap,V=!!x.gradientMap,Y=!!x.alphaMap,Z=x.alphaTest>0,le=!!x.alphaHash,J=!!x.extensions,Ne=Xi;x.toneMapped&&(fe!==null&&fe.isXRRenderTarget!==!0||(Ne=r.toneMapping));let De={shaderID:q,shaderType:x.type,shaderName:x.name,vertexShader:Q,fragmentShader:ne,defines:x.defines,customVertexShaderID:oe,customFragmentShaderID:he,isRawShaderMaterial:x.isRawShaderMaterial===!0,glslVersion:x.glslVersion,precision:_,batching:Oe,batchingColor:Oe&&S._colorsTexture!==null,instancing:ze,instancingColor:ze&&S.instanceColor!==null,instancingMorph:ze&&S.morphTexture!==null,outputColorSpace:fe===null?r.outputColorSpace:fe.isXRRenderTarget===!0?fe.texture.colorSpace:Es,alphaToCoverage:!!x.alphaToCoverage,map:ue,matcap:xe,envMap:Re,envMapMode:Re&&H.mapping,envMapCubeUVHeight:U,aoMap:Ue,lightMap:We,bumpMap:je,normalMap:D,displacementMap:I,emissiveMap:ie,normalMapObjectSpace:D&&x.normalMapType===Hm,normalMapTangentSpace:D&&x.normalMapType===km,metalnessMap:X,roughnessMap:C,anisotropy:B,anisotropyMap:Me,clearcoat:$,clearcoatMap:Se,clearcoatNormalMap:ge,clearcoatRoughnessMap:Ee,dispersion:ee,iridescence:Te,iridescenceMap:Le,iridescenceThicknessMap:Ve,sheen:we,sheenColorMap:et,sheenRoughnessMap:tt,specularMap:ht,specularColorMap:Xe,specularIntensityMap:L,transmission:re,transmissionMap:ve,thicknessMap:j,gradientMap:V,opaque:x.transparent===!1&&x.blending===ol&&x.alphaToCoverage===!1,alphaMap:Y,alphaTest:Z,alphaHash:le,combine:x.combine,mapUv:ue&&M(x.map.channel),aoMapUv:Ue&&M(x.aoMap.channel),lightMapUv:We&&M(x.lightMap.channel),bumpMapUv:je&&M(x.bumpMap.channel),normalMapUv:D&&M(x.normalMap.channel),displacementMapUv:I&&M(x.displacementMap.channel),emissiveMapUv:ie&&M(x.emissiveMap.channel),metalnessMapUv:X&&M(x.metalnessMap.channel),roughnessMapUv:C&&M(x.roughnessMap.channel),anisotropyMapUv:Me&&M(x.anisotropyMap.channel),clearcoatMapUv:Se&&M(x.clearcoatMap.channel),clearcoatNormalMapUv:ge&&M(x.clearcoatNormalMap.channel),clearcoatRoughnessMapUv:Ee&&M(x.clearcoatRoughnessMap.channel),iridescenceMapUv:Le&&M(x.iridescenceMap.channel),iridescenceThicknessMapUv:Ve&&M(x.iridescenceThicknessMap.channel),sheenColorMapUv:et&&M(x.sheenColorMap.channel),sheenRoughnessMapUv:tt&&M(x.sheenRoughnessMap.channel),specularMapUv:ht&&M(x.specularMap.channel),specularColorMapUv:Xe&&M(x.specularColorMap.channel),specularIntensityMapUv:L&&M(x.specularIntensityMap.channel),transmissionMapUv:ve&&M(x.transmissionMap.channel),thicknessMapUv:j&&M(x.thicknessMap.channel),alphaMapUv:Y&&M(x.alphaMap.channel),vertexTangents:!!A.attributes.tangent&&(D||B),vertexColors:x.vertexColors,vertexAlphas:x.vertexColors===!0&&!!A.attributes.color&&A.attributes.color.itemSize===4,pointsUvs:S.isPoints===!0&&!!A.attributes.uv&&(ue||Y),fog:!!T,useFog:x.fog===!0,fogExp2:!!T&&T.isFogExp2,flatShading:x.wireframe===!1&&(x.flatShading===!0||A.attributes.normal===void 0&&D===!1&&(x.isMeshLambertMaterial||x.isMeshPhongMaterial||x.isMeshStandardMaterial||x.isMeshPhysicalMaterial)),sizeAttenuation:x.sizeAttenuation===!0,logarithmicDepthBuffer:f,reversedDepthBuffer:me,skinning:S.isSkinnedMesh===!0,morphTargets:A.morphAttributes.position!==void 0,morphNormals:A.morphAttributes.normal!==void 0,morphColors:A.morphAttributes.color!==void 0,morphTargetsCount:te,morphTextureStride:K,numDirLights:u.directional.length,numPointLights:u.point.length,numSpotLights:u.spot.length,numSpotLightMaps:u.spotLightMap.length,numRectAreaLights:u.rectArea.length,numHemiLights:u.hemi.length,numDirLightShadows:u.directionalShadowMap.length,numPointLightShadows:u.pointShadowMap.length,numSpotLightShadows:u.spotShadowMap.length,numSpotLightShadowsWithMaps:u.numSpotLightShadowsWithMaps,numLightProbes:u.numLightProbes,numClippingPlanes:s.numPlanes,numClipIntersection:s.numIntersection,dithering:x.dithering,shadowMapEnabled:r.shadowMap.enabled&&m.length>0,shadowMapType:r.shadowMap.type,toneMapping:Ne,decodeVideoTexture:ue&&x.map.isVideoTexture===!0&&Xt.getTransfer(x.map.colorSpace)===tn,decodeVideoTextureEmissive:ie&&x.emissiveMap.isVideoTexture===!0&&Xt.getTransfer(x.emissiveMap.colorSpace)===tn,premultipliedAlpha:x.premultipliedAlpha,doubleSided:x.side===ci,flipSided:x.side===pi,useDepthPacking:x.depthPacking>=0,depthPacking:x.depthPacking||0,index0AttributeName:x.index0AttributeName,extensionClipCullDistance:J&&x.extensions.clipCullDistance===!0&&t.has("WEBGL_clip_cull_distance"),extensionMultiDraw:(J&&x.extensions.multiDraw===!0||Oe)&&t.has("WEBGL_multi_draw"),rendererExtensionParallelShaderCompile:t.has("KHR_parallel_shader_compile"),customProgramCacheKey:x.customProgramCacheKey()};return De.vertexUv1s=h.has(1),De.vertexUv2s=h.has(2),De.vertexUv3s=h.has(3),h.clear(),De},getProgramCacheKey:function(x){let u=[];if(x.shaderID?u.push(x.shaderID):(u.push(x.customVertexShaderID),u.push(x.customFragmentShaderID)),x.defines!==void 0)for(let m in x.defines)u.push(m),u.push(x.defines[m]);return x.isRawShaderMaterial===!1&&(function(m,g){m.push(g.precision),m.push(g.outputColorSpace),m.push(g.envMapMode),m.push(g.envMapCubeUVHeight),m.push(g.mapUv),m.push(g.alphaMapUv),m.push(g.lightMapUv),m.push(g.aoMapUv),m.push(g.bumpMapUv),m.push(g.normalMapUv),m.push(g.displacementMapUv),m.push(g.emissiveMapUv),m.push(g.metalnessMapUv),m.push(g.roughnessMapUv),m.push(g.anisotropyMapUv),m.push(g.clearcoatMapUv),m.push(g.clearcoatNormalMapUv),m.push(g.clearcoatRoughnessMapUv),m.push(g.iridescenceMapUv),m.push(g.iridescenceThicknessMapUv),m.push(g.sheenColorMapUv),m.push(g.sheenRoughnessMapUv),m.push(g.specularMapUv),m.push(g.specularColorMapUv),m.push(g.specularIntensityMapUv),m.push(g.transmissionMapUv),m.push(g.thicknessMapUv),m.push(g.combine),m.push(g.fogExp2),m.push(g.sizeAttenuation),m.push(g.morphTargetsCount),m.push(g.morphAttributeCount),m.push(g.numDirLights),m.push(g.numPointLights),m.push(g.numSpotLights),m.push(g.numSpotLightMaps),m.push(g.numHemiLights),m.push(g.numRectAreaLights),m.push(g.numDirLightShadows),m.push(g.numPointLightShadows),m.push(g.numSpotLightShadows),m.push(g.numSpotLightShadowsWithMaps),m.push(g.numLightProbes),m.push(g.shadowMapType),m.push(g.toneMapping),m.push(g.numClippingPlanes),m.push(g.numClipIntersection),m.push(g.depthPacking)}(u,x),function(m,g){a.disableAll(),g.instancing&&a.enable(0),g.instancingColor&&a.enable(1),g.instancingMorph&&a.enable(2),g.matcap&&a.enable(3),g.envMap&&a.enable(4),g.normalMapObjectSpace&&a.enable(5),g.normalMapTangentSpace&&a.enable(6),g.clearcoat&&a.enable(7),g.iridescence&&a.enable(8),g.alphaTest&&a.enable(9),g.vertexColors&&a.enable(10),g.vertexAlphas&&a.enable(11),g.vertexUv1s&&a.enable(12),g.vertexUv2s&&a.enable(13),g.vertexUv3s&&a.enable(14),g.vertexTangents&&a.enable(15),g.anisotropy&&a.enable(16),g.alphaHash&&a.enable(17),g.batching&&a.enable(18),g.dispersion&&a.enable(19),g.batchingColor&&a.enable(20),g.gradientMap&&a.enable(21),m.push(a.mask),a.disableAll(),g.fog&&a.enable(0),g.useFog&&a.enable(1),g.flatShading&&a.enable(2),g.logarithmicDepthBuffer&&a.enable(3),g.reversedDepthBuffer&&a.enable(4),g.skinning&&a.enable(5),g.morphTargets&&a.enable(6),g.morphNormals&&a.enable(7),g.morphColors&&a.enable(8),g.premultipliedAlpha&&a.enable(9),g.shadowMapEnabled&&a.enable(10),g.doubleSided&&a.enable(11),g.flipSided&&a.enable(12),g.useDepthPacking&&a.enable(13),g.dithering&&a.enable(14),g.transmission&&a.enable(15),g.sheen&&a.enable(16),g.opaque&&a.enable(17),g.pointsUvs&&a.enable(18),g.decodeVideoTexture&&a.enable(19),g.decodeVideoTextureEmissive&&a.enable(20),g.alphaToCoverage&&a.enable(21),m.push(a.mask)}(u,x),u.push(r.outputColorSpace)),u.push(x.customProgramCacheKey),u.join()},getUniforms:function(x){let u=v[x.type],m;if(u){let g=cr[u];m=n0.clone(g.uniforms)}else m=x.uniforms;return m},acquireProgram:function(x,u){let m=d.get(u);return m!==void 0?++m.usedTimes:(m=new yv(r,u,x,i),l.push(m),d.set(u,m)),m},releaseProgram:function(x){if(--x.usedTimes===0){let u=l.indexOf(x);l[u]=l[l.length-1],l.pop(),d.delete(x.cacheKey),x.destroy()}},releaseShaderCache:function(x){o.remove(x)},programs:l,dispose:function(){o.dispose()}}}function Sv(){let r=new WeakMap;return{has:function(e){return r.has(e)},get:function(e){let t=r.get(e);return t===void 0&&(t={},r.set(e,t)),t},remove:function(e){r.delete(e)},update:function(e,t,n){r.get(e)[t]=n},dispose:function(){r=new WeakMap}}}function Ev(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.material.id!==e.material.id?r.material.id-e.material.id:r.materialVariant!==e.materialVariant?r.materialVariant-e.materialVariant:r.z!==e.z?r.z-e.z:r.id-e.id}function b0(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.z!==e.z?e.z-r.z:r.id-e.id}function S0(){let r=[],e=0,t=[],n=[],i=[];function s(o){let h=0;return o.isInstancedMesh&&(h+=2),o.isSkinnedMesh&&(h+=1),h}function a(o,h,l,d,f,_){let v=r[e];return v===void 0?(v={id:o.id,object:o,geometry:h,material:l,materialVariant:s(o),groupOrder:d,renderOrder:o.renderOrder,z:f,group:_},r[e]=v):(v.id=o.id,v.object=o,v.geometry=h,v.material=l,v.materialVariant=s(o),v.groupOrder=d,v.renderOrder=o.renderOrder,v.z=f,v.group=_),e++,v}return{opaque:t,transmissive:n,transparent:i,init:function(){e=0,t.length=0,n.length=0,i.length=0},push:function(o,h,l,d,f,_){let v=a(o,h,l,d,f,_);l.transmission>0?n.push(v):l.transparent===!0?i.push(v):t.push(v)},unshift:function(o,h,l,d,f,_){let v=a(o,h,l,d,f,_);l.transmission>0?n.unshift(v):l.transparent===!0?i.unshift(v):t.unshift(v)},finish:function(){for(let o=e,h=r.length;o<h;o++){let l=r[o];if(l.id===null)break;l.id=null,l.object=null,l.geometry=null,l.material=null,l.group=null}},sort:function(o,h){t.length>1&&t.sort(o||Ev),n.length>1&&n.sort(h||b0),i.length>1&&i.sort(h||b0)}}}function Tv(){let r=new WeakMap;return{get:function(e,t){let n=r.get(e),i;return n===void 0?(i=new S0,r.set(e,[i])):t>=n.length?(i=new S0,n.push(i)):i=n[t],i},dispose:function(){r=new WeakMap}}}function wv(){let r={};return{get:function(e){if(r[e.id]!==void 0)return r[e.id];let t;switch(e.type){case"DirectionalLight":t={direction:new P,color:new Je};break;case"SpotLight":t={position:new P,direction:new P,color:new Je,distance:0,coneCos:0,penumbraCos:0,decay:0};break;case"PointLight":t={position:new P,color:new Je,distance:0,decay:0};break;case"HemisphereLight":t={direction:new P,skyColor:new Je,groundColor:new Je};break;case"RectAreaLight":t={color:new Je,position:new P,halfWidth:new P,halfHeight:new P}}return r[e.id]=t,t}}}var Av=0;function Rv(r,e){return(e.castShadow?2:0)-(r.castShadow?2:0)+(e.map?1:0)-(r.map?1:0)}function Cv(r){let e=new wv,t=function(){let o={};return{get:function(h){if(o[h.id]!==void 0)return o[h.id];let l;switch(h.type){case"DirectionalLight":case"SpotLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Fe};break;case"PointLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Fe,shadowCameraNear:1,shadowCameraFar:1e3}}return o[h.id]=l,l}}}(),n={version:0,hash:{directionalLength:-1,pointLength:-1,spotLength:-1,rectAreaLength:-1,hemiLength:-1,numDirectionalShadows:-1,numPointShadows:-1,numSpotShadows:-1,numSpotMaps:-1,numLightProbes:-1},ambient:[0,0,0],probe:[],directional:[],directionalShadow:[],directionalShadowMap:[],directionalShadowMatrix:[],spot:[],spotLightMap:[],spotShadow:[],spotShadowMap:[],spotLightMatrix:[],rectArea:[],rectAreaLTC1:null,rectAreaLTC2:null,point:[],pointShadow:[],pointShadowMap:[],pointShadowMatrix:[],hemi:[],numSpotLightShadowsWithMaps:0,numLightProbes:0};for(let o=0;o<9;o++)n.probe.push(new P);let i=new P,s=new ct,a=new ct;return{setup:function(o){let h=0,l=0,d=0;for(let O=0;O<9;O++)n.probe[O].set(0,0,0);let f=0,_=0,v=0,M=0,x=0,u=0,m=0,g=0,S=0,T=0,A=0;o.sort(Rv);for(let O=0,H=o.length;O<H;O++){let U=o[O],q=U.color,se=U.intensity,te=U.distance,Q=null;if(U.shadow&&U.shadow.map&&(Q=U.shadow.map.texture.format===Ga?U.shadow.map.texture:U.shadow.map.depthTexture||U.shadow.map.texture),U.isAmbientLight)h+=q.r*se,l+=q.g*se,d+=q.b*se;else if(U.isLightProbe){for(let ne=0;ne<9;ne++)n.probe[ne].addScaledVector(U.sh.coefficients[ne],se);A++}else if(U.isDirectionalLight){let ne=e.get(U);if(ne.color.copy(U.color).multiplyScalar(U.intensity),U.castShadow){let oe=U.shadow,he=t.get(U);he.shadowIntensity=oe.intensity,he.shadowBias=oe.bias,he.shadowNormalBias=oe.normalBias,he.shadowRadius=oe.radius,he.shadowMapSize=oe.mapSize,n.directionalShadow[f]=he,n.directionalShadowMap[f]=Q,n.directionalShadowMatrix[f]=U.shadow.matrix,u++}n.directional[f]=ne,f++}else if(U.isSpotLight){let ne=e.get(U);ne.position.setFromMatrixPosition(U.matrixWorld),ne.color.copy(q).multiplyScalar(se),ne.distance=te,ne.coneCos=Math.cos(U.angle),ne.penumbraCos=Math.cos(U.angle*(1-U.penumbra)),ne.decay=U.decay,n.spot[v]=ne;let oe=U.shadow;if(U.map&&(n.spotLightMap[S]=U.map,S++,oe.updateMatrices(U),U.castShadow&&T++),n.spotLightMatrix[v]=oe.matrix,U.castShadow){let he=t.get(U);he.shadowIntensity=oe.intensity,he.shadowBias=oe.bias,he.shadowNormalBias=oe.normalBias,he.shadowRadius=oe.radius,he.shadowMapSize=oe.mapSize,n.spotShadow[v]=he,n.spotShadowMap[v]=Q,g++}v++}else if(U.isRectAreaLight){let ne=e.get(U);ne.color.copy(q).multiplyScalar(se),ne.halfWidth.set(.5*U.width,0,0),ne.halfHeight.set(0,.5*U.height,0),n.rectArea[M]=ne,M++}else if(U.isPointLight){let ne=e.get(U);if(ne.color.copy(U.color).multiplyScalar(U.intensity),ne.distance=U.distance,ne.decay=U.decay,U.castShadow){let oe=U.shadow,he=t.get(U);he.shadowIntensity=oe.intensity,he.shadowBias=oe.bias,he.shadowNormalBias=oe.normalBias,he.shadowRadius=oe.radius,he.shadowMapSize=oe.mapSize,he.shadowCameraNear=oe.camera.near,he.shadowCameraFar=oe.camera.far,n.pointShadow[_]=he,n.pointShadowMap[_]=Q,n.pointShadowMatrix[_]=U.shadow.matrix,m++}n.point[_]=ne,_++}else if(U.isHemisphereLight){let ne=e.get(U);ne.skyColor.copy(U.color).multiplyScalar(se),ne.groundColor.copy(U.groundColor).multiplyScalar(se),n.hemi[x]=ne,x++}}M>0&&(r.has("OES_texture_float_linear")===!0?(n.rectAreaLTC1=Ze.LTC_FLOAT_1,n.rectAreaLTC2=Ze.LTC_FLOAT_2):(n.rectAreaLTC1=Ze.LTC_HALF_1,n.rectAreaLTC2=Ze.LTC_HALF_2)),n.ambient[0]=h,n.ambient[1]=l,n.ambient[2]=d;let R=n.hash;R.directionalLength===f&&R.pointLength===_&&R.spotLength===v&&R.rectAreaLength===M&&R.hemiLength===x&&R.numDirectionalShadows===u&&R.numPointShadows===m&&R.numSpotShadows===g&&R.numSpotMaps===S&&R.numLightProbes===A||(n.directional.length=f,n.spot.length=v,n.rectArea.length=M,n.point.length=_,n.hemi.length=x,n.directionalShadow.length=u,n.directionalShadowMap.length=u,n.pointShadow.length=m,n.pointShadowMap.length=m,n.spotShadow.length=g,n.spotShadowMap.length=g,n.directionalShadowMatrix.length=u,n.pointShadowMatrix.length=m,n.spotLightMatrix.length=g+S-T,n.spotLightMap.length=S,n.numSpotLightShadowsWithMaps=T,n.numLightProbes=A,R.directionalLength=f,R.pointLength=_,R.spotLength=v,R.rectAreaLength=M,R.hemiLength=x,R.numDirectionalShadows=u,R.numPointShadows=m,R.numSpotShadows=g,R.numSpotMaps=S,R.numLightProbes=A,n.version=Av++)},setupView:function(o,h){let l=0,d=0,f=0,_=0,v=0,M=h.matrixWorldInverse;for(let x=0,u=o.length;x<u;x++){let m=o[x];if(m.isDirectionalLight){let g=n.directional[l];g.direction.setFromMatrixPosition(m.matrixWorld),i.setFromMatrixPosition(m.target.matrixWorld),g.direction.sub(i),g.direction.transformDirection(M),l++}else if(m.isSpotLight){let g=n.spot[f];g.position.setFromMatrixPosition(m.matrixWorld),g.position.applyMatrix4(M),g.direction.setFromMatrixPosition(m.matrixWorld),i.setFromMatrixPosition(m.target.matrixWorld),g.direction.sub(i),g.direction.transformDirection(M),f++}else if(m.isRectAreaLight){let g=n.rectArea[_];g.position.setFromMatrixPosition(m.matrixWorld),g.position.applyMatrix4(M),a.identity(),s.copy(m.matrixWorld),s.premultiply(M),a.extractRotation(s),g.halfWidth.set(.5*m.width,0,0),g.halfHeight.set(0,.5*m.height,0),g.halfWidth.applyMatrix4(a),g.halfHeight.applyMatrix4(a),_++}else if(m.isPointLight){let g=n.point[d];g.position.setFromMatrixPosition(m.matrixWorld),g.position.applyMatrix4(M),d++}else if(m.isHemisphereLight){let g=n.hemi[v];g.direction.setFromMatrixPosition(m.matrixWorld),g.direction.transformDirection(M),v++}}},state:n}}function E0(r){let e=new Cv(r),t=[],n=[],i={lightsArray:t,shadowsArray:n,camera:null,lights:e,transmissionRenderTarget:{}};return{init:function(s){i.camera=s,t.length=0,n.length=0},state:i,setupLights:function(){e.setup(t)},setupLightsView:function(s){e.setupView(t,s)},pushLight:function(s){t.push(s)},pushShadow:function(s){n.push(s)}}}function Pv(r){let e=new WeakMap;return{get:function(t,n=0){let i=e.get(t),s;return i===void 0?(s=new E0(r),e.set(t,[s])):n>=i.length?(s=new E0(r),i.push(s)):s=i[n],s},dispose:function(){e=new WeakMap}}}var Iv=[new P(1,0,0),new P(-1,0,0),new P(0,1,0),new P(0,-1,0),new P(0,0,1),new P(0,0,-1)],Lv=[new P(0,-1,0),new P(0,-1,0),new P(0,0,1),new P(0,0,-1),new P(0,-1,0),new P(0,-1,0)],T0=new ct,fl=new P,Ep=new P;function Dv(r,e,t){let n=new $r,i=new Fe,s=new Fe,a=new an,o=new ih,h=new rh,l={},d=t.maxTextureSize,f={[Oa]:pi,[pi]:Oa,[ci]:ci},_=new li({defines:{VSM_SAMPLES:8},uniforms:{shadow_pass:{value:null},resolution:{value:new Fe},radius:{value:4}},vertexShader:`void main() {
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
}`}),v=_.clone();v.defines.HORIZONTAL_PASS=1;let M=new Nt;M.setAttribute("position",new on(new Float32Array([-1,-1,.5,3,-1,.5,-1,3,.5]),3));let x=new Ht(M,_),u=this;this.enabled=!1,this.autoUpdate=!0,this.needsUpdate=!1,this.type=Ds;let m=this.type;function g(R,O){let H=e.update(x);_.defines.VSM_SAMPLES!==R.blurSamples&&(_.defines.VSM_SAMPLES=R.blurSamples,v.defines.VSM_SAMPLES=R.blurSamples,_.needsUpdate=!0,v.needsUpdate=!0),R.mapPass===null&&(R.mapPass=new Vn(i.x,i.y,{format:Ga,type:Oi})),_.uniforms.shadow_pass.value=R.map.depthTexture,_.uniforms.resolution.value=R.mapSize,_.uniforms.radius.value=R.radius,r.setRenderTarget(R.mapPass),r.clear(),r.renderBufferDirect(O,null,H,_,x,null),v.uniforms.shadow_pass.value=R.mapPass.texture,v.uniforms.resolution.value=R.mapSize,v.uniforms.radius.value=R.radius,r.setRenderTarget(R.map),r.clear(),r.renderBufferDirect(O,null,H,v,x,null)}function S(R,O,H,U){let q=null,se=H.isPointLight===!0?R.customDistanceMaterial:R.customDepthMaterial;if(se!==void 0)q=se;else if(q=H.isPointLight===!0?h:o,r.localClippingEnabled&&O.clipShadows===!0&&Array.isArray(O.clippingPlanes)&&O.clippingPlanes.length!==0||O.displacementMap&&O.displacementScale!==0||O.alphaMap&&O.alphaTest>0||O.map&&O.alphaTest>0||O.alphaToCoverage===!0){let te=q.uuid,Q=O.uuid,ne=l[te];ne===void 0&&(ne={},l[te]=ne);let oe=ne[Q];oe===void 0&&(oe=q.clone(),ne[Q]=oe,O.addEventListener("dispose",A)),q=oe}return q.visible=O.visible,q.wireframe=O.wireframe,q.side=U===Fa?O.shadowSide!==null?O.shadowSide:O.side:O.shadowSide!==null?O.shadowSide:f[O.side],q.alphaMap=O.alphaMap,q.alphaTest=O.alphaToCoverage===!0?.5:O.alphaTest,q.map=O.map,q.clipShadows=O.clipShadows,q.clippingPlanes=O.clippingPlanes,q.clipIntersection=O.clipIntersection,q.displacementMap=O.displacementMap,q.displacementScale=O.displacementScale,q.displacementBias=O.displacementBias,q.wireframeLinewidth=O.wireframeLinewidth,q.linewidth=O.linewidth,H.isPointLight===!0&&q.isMeshDistanceMaterial===!0&&(r.properties.get(q).light=H),q}function T(R,O,H,U,q){if(R.visible===!1)return;if(R.layers.test(O.layers)&&(R.isMesh||R.isLine||R.isPoints)&&(R.castShadow||R.receiveShadow&&q===Fa)&&(!R.frustumCulled||n.intersectsObject(R))){R.modelViewMatrix.multiplyMatrices(H.matrixWorldInverse,R.matrixWorld);let te=e.update(R),Q=R.material;if(Array.isArray(Q)){let ne=te.groups;for(let oe=0,he=ne.length;oe<he;oe++){let K=ne[oe],fe=Q[K.materialIndex];if(fe&&fe.visible){let me=S(R,fe,U,q);R.onBeforeShadow(r,R,O,H,te,me,K),r.renderBufferDirect(H,null,te,me,R,K),R.onAfterShadow(r,R,O,H,te,me,K)}}}else if(Q.visible){let ne=S(R,Q,U,q);R.onBeforeShadow(r,R,O,H,te,ne,null),r.renderBufferDirect(H,null,te,ne,R,null),R.onAfterShadow(r,R,O,H,te,ne,null)}}let se=R.children;for(let te=0,Q=se.length;te<Q;te++)T(se[te],O,H,U,q)}function A(R){R.target.removeEventListener("dispose",A);for(let O in l){let H=l[O],U=R.target.uuid;U in H&&(H[U].dispose(),delete H[U])}}this.render=function(R,O,H){if(u.enabled===!1||u.autoUpdate===!1&&u.needsUpdate===!1||R.length===0)return;this.type===pm&&(_t("WebGLShadowMap: PCFSoftShadowMap has been deprecated. Using PCFShadowMap instead."),this.type=Ds);let U=r.getRenderTarget(),q=r.getActiveCubeFace(),se=r.getActiveMipmapLevel(),te=r.state;te.setBlending(or),te.buffers.depth.getReversed()===!0?te.buffers.color.setClear(0,0,0,0):te.buffers.color.setClear(1,1,1,1),te.buffers.depth.setTest(!0),te.setScissorTest(!1);let Q=m!==this.type;Q&&O.traverse(function(ne){ne.material&&(Array.isArray(ne.material)?ne.material.forEach(oe=>oe.needsUpdate=!0):ne.material.needsUpdate=!0)});for(let ne=0,oe=R.length;ne<oe;ne++){let he=R[ne],K=he.shadow;if(K===void 0){_t("WebGLShadowMap:",he,"has no shadow.");continue}if(K.autoUpdate===!1&&K.needsUpdate===!1)continue;i.copy(K.mapSize);let fe=K.getFrameExtents();i.multiply(fe),s.copy(K.mapSize),(i.x>d||i.y>d)&&(i.x>d&&(s.x=Math.floor(d/fe.x),i.x=s.x*fe.x,K.mapSize.x=s.x),i.y>d&&(s.y=Math.floor(d/fe.y),i.y=s.y*fe.y,K.mapSize.y=s.y));let me=r.state.buffers.depth.getReversed();if(K.camera._reversedDepth=me,K.map===null||Q===!0){if(K.map!==null&&(K.map.depthTexture!==null&&(K.map.depthTexture.dispose(),K.map.depthTexture=null),K.map.dispose()),this.type===Fa){if(he.isPointLight){_t("WebGLShadowMap: VSM shadow maps are not supported for PointLights. Use PCF or BasicShadowMap instead.");continue}K.map=new Vn(i.x,i.y,{format:Ga,type:Oi,minFilter:Bn,magFilter:Bn,generateMipmaps:!1}),K.map.texture.name=he.name+".shadowMap",K.map.depthTexture=new ar(i.x,i.y,Fi),K.map.depthTexture.name=he.name+".shadowMapDepth",K.map.depthTexture.format=ls,K.map.depthTexture.compareFunction=null,K.map.depthTexture.minFilter=di,K.map.depthTexture.magFilter=di}else he.isPointLight?(K.map=new Bh(i.x),K.map.depthTexture=new Dc(i.x,qi)):(K.map=new Vn(i.x,i.y),K.map.depthTexture=new ar(i.x,i.y,qi)),K.map.depthTexture.name=he.name+".shadowMap",K.map.depthTexture.format=ls,this.type===Ds?(K.map.depthTexture.compareFunction=me?Lh:Ih,K.map.depthTexture.minFilter=Bn,K.map.depthTexture.magFilter=Bn):(K.map.depthTexture.compareFunction=null,K.map.depthTexture.minFilter=di,K.map.depthTexture.magFilter=di);K.camera.updateProjectionMatrix()}let ze=K.map.isWebGLCubeRenderTarget?6:1;for(let Oe=0;Oe<ze;Oe++){if(K.map.isWebGLCubeRenderTarget)r.setRenderTarget(K.map,Oe),r.clear();else{Oe===0&&(r.setRenderTarget(K.map),r.clear());let ue=K.getViewport(Oe);a.set(s.x*ue.x,s.y*ue.y,s.x*ue.z,s.y*ue.w),te.viewport(a)}if(he.isPointLight){let ue=K.camera,xe=K.matrix,Re=he.distance||ue.far;Re!==ue.far&&(ue.far=Re,ue.updateProjectionMatrix()),fl.setFromMatrixPosition(he.matrixWorld),ue.position.copy(fl),Ep.copy(ue.position),Ep.add(Iv[Oe]),ue.up.copy(Lv[Oe]),ue.lookAt(Ep),ue.updateMatrixWorld(),xe.makeTranslation(-fl.x,-fl.y,-fl.z),T0.multiplyMatrices(ue.projectionMatrix,ue.matrixWorldInverse),K._frustum.setFromProjectionMatrix(T0,ue.coordinateSystem,ue.reversedDepth)}else K.updateMatrices(he);n=K.getFrustum(),T(O,H,K.camera,he,this.type)}K.isPointLightShadow!==!0&&this.type===Fa&&g(K,H),K.needsUpdate=!1}m=this.type,u.needsUpdate=!1,r.setRenderTarget(U,q,se)}}function Uv(r,e){let t=new function(){let C=!1,B=new an,$=null,ee=new an(0,0,0,0);return{setMask:function(Te){$===Te||C||(r.colorMask(Te,Te,Te,Te),$=Te)},setLocked:function(Te){C=Te},setClear:function(Te,we,re,Me,Se){Se===!0&&(Te*=Me,we*=Me,re*=Me),B.set(Te,we,re,Me),ee.equals(B)===!1&&(r.clearColor(Te,we,re,Me),ee.copy(B))},reset:function(){C=!1,$=null,ee.set(-1,0,0,0)}}},n=new function(){let C=!1,B=!1,$=null,ee=null,Te=null;return{setReversed:function(we){if(B!==we){let re=e.get("EXT_clip_control");we?re.clipControlEXT(re.LOWER_LEFT_EXT,re.ZERO_TO_ONE_EXT):re.clipControlEXT(re.LOWER_LEFT_EXT,re.NEGATIVE_ONE_TO_ONE_EXT),B=we;let Me=Te;Te=null,this.setClear(Me)}},getReversed:function(){return B},setTest:function(we){we?Re(r.DEPTH_TEST):Ue(r.DEPTH_TEST)},setMask:function(we){$===we||C||(r.depthMask(we),$=we)},setFunc:function(we){if(B&&(we=Km[we]),ee!==we){switch(we){case md:r.depthFunc(r.NEVER);break;case gd:r.depthFunc(r.ALWAYS);break;case vd:r.depthFunc(r.LESS);break;case _h:r.depthFunc(r.LEQUAL);break;case _d:r.depthFunc(r.EQUAL);break;case xd:r.depthFunc(r.GEQUAL);break;case yd:r.depthFunc(r.GREATER);break;case Md:r.depthFunc(r.NOTEQUAL);break;default:r.depthFunc(r.LEQUAL)}ee=we}},setLocked:function(we){C=we},setClear:function(we){Te!==we&&(Te=we,B&&(we=1-we),r.clearDepth(we))},reset:function(){C=!1,$=null,ee=null,Te=null,B=!1}}},i=new function(){let C=!1,B=null,$=null,ee=null,Te=null,we=null,re=null,Me=null,Se=null;return{setTest:function(ge){C||(ge?Re(r.STENCIL_TEST):Ue(r.STENCIL_TEST))},setMask:function(ge){B===ge||C||(r.stencilMask(ge),B=ge)},setFunc:function(ge,Ee,Le){$===ge&&ee===Ee&&Te===Le||(r.stencilFunc(ge,Ee,Le),$=ge,ee=Ee,Te=Le)},setOp:function(ge,Ee,Le){we===ge&&re===Ee&&Me===Le||(r.stencilOp(ge,Ee,Le),we=ge,re=Ee,Me=Le)},setLocked:function(ge){C=ge},setClear:function(ge){Se!==ge&&(r.clearStencil(ge),Se=ge)},reset:function(){C=!1,B=null,$=null,ee=null,Te=null,we=null,re=null,Me=null,Se=null}}},s=new WeakMap,a=new WeakMap,o={},h={},l=new WeakMap,d=[],f=null,_=!1,v=null,M=null,x=null,u=null,m=null,g=null,S=null,T=new Je(0,0,0),A=0,R=!1,O=null,H=null,U=null,q=null,se=null,te=r.getParameter(r.MAX_COMBINED_TEXTURE_IMAGE_UNITS),Q=!1,ne=0,oe=r.getParameter(r.VERSION);oe.indexOf("WebGL")!==-1?(ne=parseFloat(/^WebGL (\d)/.exec(oe)[1]),Q=ne>=1):oe.indexOf("OpenGL ES")!==-1&&(ne=parseFloat(/^OpenGL ES (\d)/.exec(oe)[1]),Q=ne>=2);let he=null,K={},fe=r.getParameter(r.SCISSOR_BOX),me=r.getParameter(r.VIEWPORT),ze=new an().fromArray(fe),Oe=new an().fromArray(me);function ue(C,B,$,ee){let Te=new Uint8Array(4),we=r.createTexture();r.bindTexture(C,we),r.texParameteri(C,r.TEXTURE_MIN_FILTER,r.NEAREST),r.texParameteri(C,r.TEXTURE_MAG_FILTER,r.NEAREST);for(let re=0;re<$;re++)C===r.TEXTURE_3D||C===r.TEXTURE_2D_ARRAY?r.texImage3D(B,0,r.RGBA,1,1,ee,0,r.RGBA,r.UNSIGNED_BYTE,Te):r.texImage2D(B+re,0,r.RGBA,1,1,0,r.RGBA,r.UNSIGNED_BYTE,Te);return we}let xe={};function Re(C){o[C]!==!0&&(r.enable(C),o[C]=!0)}function Ue(C){o[C]!==!1&&(r.disable(C),o[C]=!1)}xe[r.TEXTURE_2D]=ue(r.TEXTURE_2D,r.TEXTURE_2D,1),xe[r.TEXTURE_CUBE_MAP]=ue(r.TEXTURE_CUBE_MAP,r.TEXTURE_CUBE_MAP_POSITIVE_X,6),xe[r.TEXTURE_2D_ARRAY]=ue(r.TEXTURE_2D_ARRAY,r.TEXTURE_2D_ARRAY,1,1),xe[r.TEXTURE_3D]=ue(r.TEXTURE_3D,r.TEXTURE_3D,1,1),t.setClear(0,0,0,1),n.setClear(1),i.setClear(0),Re(r.DEPTH_TEST),n.setFunc(_h),I(!1),ie(dd),Re(r.CULL_FACE),D(or);let We={[Ba]:r.FUNC_ADD,[mm]:r.FUNC_SUBTRACT,[gm]:r.FUNC_REVERSE_SUBTRACT};We[vm]=r.MIN,We[_m]=r.MAX;let je={[xm]:r.ZERO,[ym]:r.ONE,[Mm]:r.SRC_COLOR,[Sm]:r.SRC_ALPHA,[Cm]:r.SRC_ALPHA_SATURATE,[Am]:r.DST_COLOR,[Tm]:r.DST_ALPHA,[bm]:r.ONE_MINUS_SRC_COLOR,[Em]:r.ONE_MINUS_SRC_ALPHA,[Rm]:r.ONE_MINUS_DST_COLOR,[wm]:r.ONE_MINUS_DST_ALPHA,[Pm]:r.CONSTANT_COLOR,[Im]:r.ONE_MINUS_CONSTANT_COLOR,[Lm]:r.CONSTANT_ALPHA,[Dm]:r.ONE_MINUS_CONSTANT_ALPHA};function D(C,B,$,ee,Te,we,re,Me,Se,ge){if(C!==or){if(_===!1&&(Re(r.BLEND),_=!0),C===fm)Te=Te||B,we=we||$,re=re||ee,B===M&&Te===m||(r.blendEquationSeparate(We[B],We[Te]),M=B,m=Te),$===x&&ee===u&&we===g&&re===S||(r.blendFuncSeparate(je[$],je[ee],je[we],je[re]),x=$,u=ee,g=we,S=re),Me.equals(T)!==!1&&Se===A||(r.blendColor(Me.r,Me.g,Me.b,Se),T.copy(Me),A=Se),v=C,R=!1;else if(C!==v||ge!==R){if(M===Ba&&m===Ba||(r.blendEquation(r.FUNC_ADD),M=Ba,m=Ba),ge)switch(C){case ol:r.blendFuncSeparate(r.ONE,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case Us:r.blendFunc(r.ONE,r.ONE);break;case pd:r.blendFuncSeparate(r.ZERO,r.ONE_MINUS_SRC_COLOR,r.ZERO,r.ONE);break;case fd:r.blendFuncSeparate(r.DST_COLOR,r.ONE_MINUS_SRC_ALPHA,r.ZERO,r.ONE);break;default:bt("WebGLState: Invalid blending: ",C)}else switch(C){case ol:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case Us:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE,r.ONE,r.ONE);break;case pd:bt("WebGLState: SubtractiveBlending requires material.premultipliedAlpha = true");break;case fd:bt("WebGLState: MultiplyBlending requires material.premultipliedAlpha = true");break;default:bt("WebGLState: Invalid blending: ",C)}x=null,u=null,g=null,S=null,T.set(0,0,0),A=0,v=C,R=ge}}else _===!0&&(Ue(r.BLEND),_=!1)}function I(C){O!==C&&(C?r.frontFace(r.CW):r.frontFace(r.CCW),O=C)}function ie(C){C!==um?(Re(r.CULL_FACE),C!==H&&(C===dd?r.cullFace(r.BACK):C===dm?r.cullFace(r.FRONT):r.cullFace(r.FRONT_AND_BACK))):Ue(r.CULL_FACE),H=C}function X(C,B,$){C?(Re(r.POLYGON_OFFSET_FILL),q===B&&se===$||(q=B,se=$,n.getReversed()&&(B=-B),r.polygonOffset(B,$))):Ue(r.POLYGON_OFFSET_FILL)}return{buffers:{color:t,depth:n,stencil:i},enable:Re,disable:Ue,bindFramebuffer:function(C,B){return h[C]!==B&&(r.bindFramebuffer(C,B),h[C]=B,C===r.DRAW_FRAMEBUFFER&&(h[r.FRAMEBUFFER]=B),C===r.FRAMEBUFFER&&(h[r.DRAW_FRAMEBUFFER]=B),!0)},drawBuffers:function(C,B){let $=d,ee=!1;if(C){$=l.get(B),$===void 0&&($=[],l.set(B,$));let Te=C.textures;if($.length!==Te.length||$[0]!==r.COLOR_ATTACHMENT0){for(let we=0,re=Te.length;we<re;we++)$[we]=r.COLOR_ATTACHMENT0+we;$.length=Te.length,ee=!0}}else $[0]!==r.BACK&&($[0]=r.BACK,ee=!0);ee&&r.drawBuffers($)},useProgram:function(C){return f!==C&&(r.useProgram(C),f=C,!0)},setBlending:D,setMaterial:function(C,B){C.side===ci?Ue(r.CULL_FACE):Re(r.CULL_FACE);let $=C.side===pi;B&&($=!$),I($),C.blending===ol&&C.transparent===!1?D(or):D(C.blending,C.blendEquation,C.blendSrc,C.blendDst,C.blendEquationAlpha,C.blendSrcAlpha,C.blendDstAlpha,C.blendColor,C.blendAlpha,C.premultipliedAlpha),n.setFunc(C.depthFunc),n.setTest(C.depthTest),n.setMask(C.depthWrite),t.setMask(C.colorWrite);let ee=C.stencilWrite;i.setTest(ee),ee&&(i.setMask(C.stencilWriteMask),i.setFunc(C.stencilFunc,C.stencilRef,C.stencilFuncMask),i.setOp(C.stencilFail,C.stencilZFail,C.stencilZPass)),X(C.polygonOffset,C.polygonOffsetFactor,C.polygonOffsetUnits),C.alphaToCoverage===!0?Re(r.SAMPLE_ALPHA_TO_COVERAGE):Ue(r.SAMPLE_ALPHA_TO_COVERAGE)},setFlipSided:I,setCullFace:ie,setLineWidth:function(C){C!==U&&(Q&&r.lineWidth(C),U=C)},setPolygonOffset:X,setScissorTest:function(C){C?Re(r.SCISSOR_TEST):Ue(r.SCISSOR_TEST)},activeTexture:function(C){C===void 0&&(C=r.TEXTURE0+te-1),he!==C&&(r.activeTexture(C),he=C)},bindTexture:function(C,B,$){$===void 0&&($=he===null?r.TEXTURE0+te-1:he);let ee=K[$];ee===void 0&&(ee={type:void 0,texture:void 0},K[$]=ee),ee.type===C&&ee.texture===B||(he!==$&&(r.activeTexture($),he=$),r.bindTexture(C,B||xe[C]),ee.type=C,ee.texture=B)},unbindTexture:function(){let C=K[he];C!==void 0&&C.type!==void 0&&(r.bindTexture(C.type,null),C.type=void 0,C.texture=void 0)},compressedTexImage2D:function(){try{r.compressedTexImage2D(...arguments)}catch(C){bt("WebGLState:",C)}},compressedTexImage3D:function(){try{r.compressedTexImage3D(...arguments)}catch(C){bt("WebGLState:",C)}},texImage2D:function(){try{r.texImage2D(...arguments)}catch(C){bt("WebGLState:",C)}},texImage3D:function(){try{r.texImage3D(...arguments)}catch(C){bt("WebGLState:",C)}},updateUBOMapping:function(C,B){let $=a.get(B);$===void 0&&($=new WeakMap,a.set(B,$));let ee=$.get(C);ee===void 0&&(ee=r.getUniformBlockIndex(B,C.name),$.set(C,ee))},uniformBlockBinding:function(C,B){let $=a.get(B).get(C);s.get(B)!==$&&(r.uniformBlockBinding(B,$,C.__bindingPointIndex),s.set(B,$))},texStorage2D:function(){try{r.texStorage2D(...arguments)}catch(C){bt("WebGLState:",C)}},texStorage3D:function(){try{r.texStorage3D(...arguments)}catch(C){bt("WebGLState:",C)}},texSubImage2D:function(){try{r.texSubImage2D(...arguments)}catch(C){bt("WebGLState:",C)}},texSubImage3D:function(){try{r.texSubImage3D(...arguments)}catch(C){bt("WebGLState:",C)}},compressedTexSubImage2D:function(){try{r.compressedTexSubImage2D(...arguments)}catch(C){bt("WebGLState:",C)}},compressedTexSubImage3D:function(){try{r.compressedTexSubImage3D(...arguments)}catch(C){bt("WebGLState:",C)}},scissor:function(C){ze.equals(C)===!1&&(r.scissor(C.x,C.y,C.z,C.w),ze.copy(C))},viewport:function(C){Oe.equals(C)===!1&&(r.viewport(C.x,C.y,C.z,C.w),Oe.copy(C))},reset:function(){r.disable(r.BLEND),r.disable(r.CULL_FACE),r.disable(r.DEPTH_TEST),r.disable(r.POLYGON_OFFSET_FILL),r.disable(r.SCISSOR_TEST),r.disable(r.STENCIL_TEST),r.disable(r.SAMPLE_ALPHA_TO_COVERAGE),r.blendEquation(r.FUNC_ADD),r.blendFunc(r.ONE,r.ZERO),r.blendFuncSeparate(r.ONE,r.ZERO,r.ONE,r.ZERO),r.blendColor(0,0,0,0),r.colorMask(!0,!0,!0,!0),r.clearColor(0,0,0,0),r.depthMask(!0),r.depthFunc(r.LESS),n.setReversed(!1),r.clearDepth(1),r.stencilMask(4294967295),r.stencilFunc(r.ALWAYS,0,4294967295),r.stencilOp(r.KEEP,r.KEEP,r.KEEP),r.clearStencil(0),r.cullFace(r.BACK),r.frontFace(r.CCW),r.polygonOffset(0,0),r.activeTexture(r.TEXTURE0),r.bindFramebuffer(r.FRAMEBUFFER,null),r.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),r.bindFramebuffer(r.READ_FRAMEBUFFER,null),r.useProgram(null),r.lineWidth(1),r.scissor(0,0,r.canvas.width,r.canvas.height),r.viewport(0,0,r.canvas.width,r.canvas.height),o={},he=null,K={},h={},l=new WeakMap,d=[],f=null,_=!1,v=null,M=null,x=null,u=null,m=null,g=null,S=null,T=new Je(0,0,0),A=0,R=!1,O=null,H=null,U=null,q=null,se=null,ze.set(0,0,r.canvas.width,r.canvas.height),Oe.set(0,0,r.canvas.width,r.canvas.height),t.reset(),n.reset(),i.reset()}}}function Nv(r,e,t,n,i,s,a){let o=e.has("WEBGL_multisampled_render_to_texture")?e.get("WEBGL_multisampled_render_to_texture"):null,h=typeof navigator<"u"&&/OculusBrowser/g.test(navigator.userAgent),l=new Fe,d=new WeakMap,f,_=new WeakMap,v=!1;try{v=typeof OffscreenCanvas<"u"&&new OffscreenCanvas(1,1).getContext("2d")!==null}catch{}function M(D,I){return v?new OffscreenCanvas(D,I):Ta("canvas")}function x(D,I,ie){let X=1,C=je(D);if((C.width>ie||C.height>ie)&&(X=ie/Math.max(C.width,C.height)),X<1){if(typeof HTMLImageElement<"u"&&D instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&D instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&D instanceof ImageBitmap||typeof VideoFrame<"u"&&D instanceof VideoFrame){let B=Math.floor(X*C.width),$=Math.floor(X*C.height);f===void 0&&(f=M(B,$));let ee=I?M(B,$):f;return ee.width=B,ee.height=$,ee.getContext("2d").drawImage(D,0,0,B,$),_t("WebGLRenderer: Texture has been resized from ("+C.width+"x"+C.height+") to ("+B+"x"+$+")."),ee}return"data"in D&&_t("WebGLRenderer: Image in DataTexture is too big ("+C.width+"x"+C.height+")."),D}return D}function u(D){return D.generateMipmaps}function m(D){r.generateMipmap(D)}function g(D){return D.isWebGLCubeRenderTarget?r.TEXTURE_CUBE_MAP:D.isWebGL3DRenderTarget?r.TEXTURE_3D:D.isWebGLArrayRenderTarget||D.isCompressedArrayTexture?r.TEXTURE_2D_ARRAY:r.TEXTURE_2D}function S(D,I,ie,X,C=!1){if(D!==null){if(r[D]!==void 0)return r[D];_t("WebGLRenderer: Attempt to use non-existing WebGL internal format '"+D+"'")}let B=I;if(I===r.RED&&(ie===r.FLOAT&&(B=r.R32F),ie===r.HALF_FLOAT&&(B=r.R16F),ie===r.UNSIGNED_BYTE&&(B=r.R8)),I===r.RED_INTEGER&&(ie===r.UNSIGNED_BYTE&&(B=r.R8UI),ie===r.UNSIGNED_SHORT&&(B=r.R16UI),ie===r.UNSIGNED_INT&&(B=r.R32UI),ie===r.BYTE&&(B=r.R8I),ie===r.SHORT&&(B=r.R16I),ie===r.INT&&(B=r.R32I)),I===r.RG&&(ie===r.FLOAT&&(B=r.RG32F),ie===r.HALF_FLOAT&&(B=r.RG16F),ie===r.UNSIGNED_BYTE&&(B=r.RG8)),I===r.RG_INTEGER&&(ie===r.UNSIGNED_BYTE&&(B=r.RG8UI),ie===r.UNSIGNED_SHORT&&(B=r.RG16UI),ie===r.UNSIGNED_INT&&(B=r.RG32UI),ie===r.BYTE&&(B=r.RG8I),ie===r.SHORT&&(B=r.RG16I),ie===r.INT&&(B=r.RG32I)),I===r.RGB_INTEGER&&(ie===r.UNSIGNED_BYTE&&(B=r.RGB8UI),ie===r.UNSIGNED_SHORT&&(B=r.RGB16UI),ie===r.UNSIGNED_INT&&(B=r.RGB32UI),ie===r.BYTE&&(B=r.RGB8I),ie===r.SHORT&&(B=r.RGB16I),ie===r.INT&&(B=r.RGB32I)),I===r.RGBA_INTEGER&&(ie===r.UNSIGNED_BYTE&&(B=r.RGBA8UI),ie===r.UNSIGNED_SHORT&&(B=r.RGBA16UI),ie===r.UNSIGNED_INT&&(B=r.RGBA32UI),ie===r.BYTE&&(B=r.RGBA8I),ie===r.SHORT&&(B=r.RGBA16I),ie===r.INT&&(B=r.RGBA32I)),I===r.RGB&&(ie===r.UNSIGNED_INT_5_9_9_9_REV&&(B=r.RGB9_E5),ie===r.UNSIGNED_INT_10F_11F_11F_REV&&(B=r.R11F_G11F_B10F)),I===r.RGBA){let $=C?No:Xt.getTransfer(X);ie===r.FLOAT&&(B=r.RGBA32F),ie===r.HALF_FLOAT&&(B=r.RGBA16F),ie===r.UNSIGNED_BYTE&&(B=$===tn?r.SRGB8_ALPHA8:r.RGBA8),ie===r.UNSIGNED_SHORT_4_4_4_4&&(B=r.RGBA4),ie===r.UNSIGNED_SHORT_5_5_5_1&&(B=r.RGB5_A1)}return B!==r.R16F&&B!==r.R32F&&B!==r.RG16F&&B!==r.RG32F&&B!==r.RGBA16F&&B!==r.RGBA32F||e.get("EXT_color_buffer_float"),B}function T(D,I){let ie;return D?I===null||I===qi||I===Ha?ie=r.DEPTH24_STENCIL8:I===Fi?ie=r.DEPTH32F_STENCIL8:I===ka&&(ie=r.DEPTH24_STENCIL8,_t("DepthTexture: 16 bit depth attachment is not supported with stencil. Using 24-bit attachment.")):I===null||I===qi||I===Ha?ie=r.DEPTH_COMPONENT24:I===Fi?ie=r.DEPTH_COMPONENT32F:I===ka&&(ie=r.DEPTH_COMPONENT16),ie}function A(D,I){return u(D)===!0||D.isFramebufferTexture&&D.minFilter!==di&&D.minFilter!==Bn?Math.log2(Math.max(I.width,I.height))+1:D.mipmaps!==void 0&&D.mipmaps.length>0?D.mipmaps.length:D.isCompressedTexture&&Array.isArray(D.image)?I.mipmaps.length:1}function R(D){let I=D.target;I.removeEventListener("dispose",R),function(ie){let X=n.get(ie);if(X.__webglInit===void 0)return;let C=ie.source,B=_.get(C);if(B){let $=B[X.__cacheKey];$.usedTimes--,$.usedTimes===0&&H(ie),Object.keys(B).length===0&&_.delete(C)}n.remove(ie)}(I),I.isVideoTexture&&d.delete(I)}function O(D){let I=D.target;I.removeEventListener("dispose",O),function(ie){let X=n.get(ie);if(ie.depthTexture&&(ie.depthTexture.dispose(),n.remove(ie.depthTexture)),ie.isWebGLCubeRenderTarget)for(let B=0;B<6;B++){if(Array.isArray(X.__webglFramebuffer[B]))for(let $=0;$<X.__webglFramebuffer[B].length;$++)r.deleteFramebuffer(X.__webglFramebuffer[B][$]);else r.deleteFramebuffer(X.__webglFramebuffer[B]);X.__webglDepthbuffer&&r.deleteRenderbuffer(X.__webglDepthbuffer[B])}else{if(Array.isArray(X.__webglFramebuffer))for(let B=0;B<X.__webglFramebuffer.length;B++)r.deleteFramebuffer(X.__webglFramebuffer[B]);else r.deleteFramebuffer(X.__webglFramebuffer);if(X.__webglDepthbuffer&&r.deleteRenderbuffer(X.__webglDepthbuffer),X.__webglMultisampledFramebuffer&&r.deleteFramebuffer(X.__webglMultisampledFramebuffer),X.__webglColorRenderbuffer)for(let B=0;B<X.__webglColorRenderbuffer.length;B++)X.__webglColorRenderbuffer[B]&&r.deleteRenderbuffer(X.__webglColorRenderbuffer[B]);X.__webglDepthRenderbuffer&&r.deleteRenderbuffer(X.__webglDepthRenderbuffer)}let C=ie.textures;for(let B=0,$=C.length;B<$;B++){let ee=n.get(C[B]);ee.__webglTexture&&(r.deleteTexture(ee.__webglTexture),a.memory.textures--),n.remove(C[B])}n.remove(ie)}(I)}function H(D){let I=n.get(D);r.deleteTexture(I.__webglTexture);let ie=D.source;delete _.get(ie)[I.__cacheKey],a.memory.textures--}let U=0;function q(D,I){let ie=n.get(D);if(D.isVideoTexture&&function(X){let C=a.render.frame;d.get(X)!==C&&(d.set(X,C),X.update())}(D),D.isRenderTargetTexture===!1&&D.isExternalTexture!==!0&&D.version>0&&ie.__version!==D.version){let X=D.image;if(X===null)_t("WebGLRenderer: Texture marked for update but no image data found.");else{if(X.complete!==!1)return void K(ie,D,I);_t("WebGLRenderer: Texture marked for update but image is incomplete")}}else D.isExternalTexture&&(ie.__webglTexture=D.sourceTexture?D.sourceTexture:null);t.bindTexture(r.TEXTURE_2D,ie.__webglTexture,r.TEXTURE0+I)}let se={[Sa]:r.REPEAT,[Kr]:r.CLAMP_TO_EDGE,[Tc]:r.MIRRORED_REPEAT},te={[di]:r.NEAREST,[Om]:r.NEAREST_MIPMAP_NEAREST,[hl]:r.NEAREST_MIPMAP_LINEAR,[Bn]:r.LINEAR,[Mh]:r.LINEAR_MIPMAP_NEAREST,[Fs]:r.LINEAR_MIPMAP_LINEAR},Q={[Gm]:r.NEVER,[qm]:r.ALWAYS,[Vm]:r.LESS,[Ih]:r.LEQUAL,[Wm]:r.EQUAL,[Lh]:r.GEQUAL,[jm]:r.GREATER,[Xm]:r.NOTEQUAL};function ne(D,I){if(I.type!==Fi||e.has("OES_texture_float_linear")!==!1||I.magFilter!==Bn&&I.magFilter!==Mh&&I.magFilter!==hl&&I.magFilter!==Fs&&I.minFilter!==Bn&&I.minFilter!==Mh&&I.minFilter!==hl&&I.minFilter!==Fs||_t("WebGLRenderer: Unable to use linear filtering with floating point textures. OES_texture_float_linear not supported on this device."),r.texParameteri(D,r.TEXTURE_WRAP_S,se[I.wrapS]),r.texParameteri(D,r.TEXTURE_WRAP_T,se[I.wrapT]),D!==r.TEXTURE_3D&&D!==r.TEXTURE_2D_ARRAY||r.texParameteri(D,r.TEXTURE_WRAP_R,se[I.wrapR]),r.texParameteri(D,r.TEXTURE_MAG_FILTER,te[I.magFilter]),r.texParameteri(D,r.TEXTURE_MIN_FILTER,te[I.minFilter]),I.compareFunction&&(r.texParameteri(D,r.TEXTURE_COMPARE_MODE,r.COMPARE_REF_TO_TEXTURE),r.texParameteri(D,r.TEXTURE_COMPARE_FUNC,Q[I.compareFunction])),e.has("EXT_texture_filter_anisotropic")===!0){if(I.magFilter===di||I.minFilter!==hl&&I.minFilter!==Fs||I.type===Fi&&e.has("OES_texture_float_linear")===!1)return;if(I.anisotropy>1||n.get(I).__currentAnisotropy){let ie=e.get("EXT_texture_filter_anisotropic");r.texParameterf(D,ie.TEXTURE_MAX_ANISOTROPY_EXT,Math.min(I.anisotropy,i.getMaxAnisotropy())),n.get(I).__currentAnisotropy=I.anisotropy}}}function oe(D,I){let ie=!1;D.__webglInit===void 0&&(D.__webglInit=!0,I.addEventListener("dispose",R));let X=I.source,C=_.get(X);C===void 0&&(C={},_.set(X,C));let B=function($){let ee=[];return ee.push($.wrapS),ee.push($.wrapT),ee.push($.wrapR||0),ee.push($.magFilter),ee.push($.minFilter),ee.push($.anisotropy),ee.push($.internalFormat),ee.push($.format),ee.push($.type),ee.push($.generateMipmaps),ee.push($.premultiplyAlpha),ee.push($.flipY),ee.push($.unpackAlignment),ee.push($.colorSpace),ee.join()}(I);if(B!==D.__cacheKey){C[B]===void 0&&(C[B]={texture:r.createTexture(),usedTimes:0},a.memory.textures++,ie=!0),C[B].usedTimes++;let $=C[D.__cacheKey];$!==void 0&&(C[D.__cacheKey].usedTimes--,$.usedTimes===0&&H(I)),D.__cacheKey=B,D.__webglTexture=C[B].texture}return ie}function he(D,I,ie){return Math.floor(Math.floor(D/ie)/I)}function K(D,I,ie){let X=r.TEXTURE_2D;(I.isDataArrayTexture||I.isCompressedArrayTexture)&&(X=r.TEXTURE_2D_ARRAY),I.isData3DTexture&&(X=r.TEXTURE_3D);let C=oe(D,I),B=I.source;t.bindTexture(X,D.__webglTexture,r.TEXTURE0+ie);let $=n.get(B);if(B.version!==$.__version||C===!0){t.activeTexture(r.TEXTURE0+ie);let ee=Xt.getPrimaries(Xt.workingColorSpace),Te=I.colorSpace===Bs?null:Xt.getPrimaries(I.colorSpace),we=I.colorSpace===Bs||ee===Te?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,I.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,I.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,I.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,we);let re=x(I.image,!1,i.maxTextureSize);re=We(I,re);let Me=s.convert(I.format,I.colorSpace),Se=s.convert(I.type),ge,Ee=S(I.internalFormat,Me,Se,I.colorSpace,I.isVideoTexture);ne(X,I);let Le=I.mipmaps,Ve=I.isVideoTexture!==!0,et=$.__version===void 0||C===!0,tt=B.dataReady,ht=A(I,re);if(I.isDepthTexture)Ee=T(I.format===Os,I.type),et&&(Ve?t.texStorage2D(r.TEXTURE_2D,1,Ee,re.width,re.height):t.texImage2D(r.TEXTURE_2D,0,Ee,re.width,re.height,0,Me,Se,null));else if(I.isDataTexture)if(Le.length>0){Ve&&et&&t.texStorage2D(r.TEXTURE_2D,ht,Ee,Le[0].width,Le[0].height);for(let Xe=0,L=Le.length;Xe<L;Xe++)ge=Le[Xe],Ve?tt&&t.texSubImage2D(r.TEXTURE_2D,Xe,0,0,ge.width,ge.height,Me,Se,ge.data):t.texImage2D(r.TEXTURE_2D,Xe,Ee,ge.width,ge.height,0,Me,Se,ge.data);I.generateMipmaps=!1}else Ve?(et&&t.texStorage2D(r.TEXTURE_2D,ht,Ee,re.width,re.height),tt&&function(Xe,L,ve,j){let V=Xe.updateRanges;if(V.length===0)t.texSubImage2D(r.TEXTURE_2D,0,0,0,L.width,L.height,ve,j,L.data);else{V.sort((Ne,De)=>Ne.start-De.start);let Y=0;for(let Ne=1;Ne<V.length;Ne++){let De=V[Y],be=V[Ne],_e=De.start+De.count,W=he(be.start,L.width,4),ut=he(De.start,L.width,4);be.start<=_e+1&&W===ut&&he(be.start+be.count-1,L.width,4)===W?De.count=Math.max(De.count,be.start+be.count-De.start):(++Y,V[Y]=be)}V.length=Y+1;let Z=r.getParameter(r.UNPACK_ROW_LENGTH),le=r.getParameter(r.UNPACK_SKIP_PIXELS),J=r.getParameter(r.UNPACK_SKIP_ROWS);r.pixelStorei(r.UNPACK_ROW_LENGTH,L.width);for(let Ne=0,De=V.length;Ne<De;Ne++){let be=V[Ne],_e=Math.floor(be.start/4),W=Math.ceil(be.count/4),ut=_e%L.width,Ft=Math.floor(_e/L.width),It=W;r.pixelStorei(r.UNPACK_SKIP_PIXELS,ut),r.pixelStorei(r.UNPACK_SKIP_ROWS,Ft),t.texSubImage2D(r.TEXTURE_2D,0,ut,Ft,It,1,ve,j,L.data)}Xe.clearUpdateRanges(),r.pixelStorei(r.UNPACK_ROW_LENGTH,Z),r.pixelStorei(r.UNPACK_SKIP_PIXELS,le),r.pixelStorei(r.UNPACK_SKIP_ROWS,J)}}(I,re,Me,Se)):t.texImage2D(r.TEXTURE_2D,0,Ee,re.width,re.height,0,Me,Se,re.data);else if(I.isCompressedTexture)if(I.isCompressedArrayTexture){Ve&&et&&t.texStorage3D(r.TEXTURE_2D_ARRAY,ht,Ee,Le[0].width,Le[0].height,re.depth);for(let Xe=0,L=Le.length;Xe<L;Xe++)if(ge=Le[Xe],I.format!==Yi)if(Me!==null)if(Ve){if(tt)if(I.layerUpdates.size>0){let ve=_p(ge.width,ge.height,I.format,I.type);for(let j of I.layerUpdates){let V=ge.data.subarray(j*ve/ge.data.BYTES_PER_ELEMENT,(j+1)*ve/ge.data.BYTES_PER_ELEMENT);t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,Xe,0,0,j,ge.width,ge.height,1,Me,V)}I.clearLayerUpdates()}else t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,Xe,0,0,0,ge.width,ge.height,re.depth,Me,ge.data)}else t.compressedTexImage3D(r.TEXTURE_2D_ARRAY,Xe,Ee,ge.width,ge.height,re.depth,0,ge.data,0,0);else _t("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()");else Ve?tt&&t.texSubImage3D(r.TEXTURE_2D_ARRAY,Xe,0,0,0,ge.width,ge.height,re.depth,Me,Se,ge.data):t.texImage3D(r.TEXTURE_2D_ARRAY,Xe,Ee,ge.width,ge.height,re.depth,0,Me,Se,ge.data)}else{Ve&&et&&t.texStorage2D(r.TEXTURE_2D,ht,Ee,Le[0].width,Le[0].height);for(let Xe=0,L=Le.length;Xe<L;Xe++)ge=Le[Xe],I.format!==Yi?Me!==null?Ve?tt&&t.compressedTexSubImage2D(r.TEXTURE_2D,Xe,0,0,ge.width,ge.height,Me,ge.data):t.compressedTexImage2D(r.TEXTURE_2D,Xe,Ee,ge.width,ge.height,0,ge.data):_t("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()"):Ve?tt&&t.texSubImage2D(r.TEXTURE_2D,Xe,0,0,ge.width,ge.height,Me,Se,ge.data):t.texImage2D(r.TEXTURE_2D,Xe,Ee,ge.width,ge.height,0,Me,Se,ge.data)}else if(I.isDataArrayTexture)if(Ve){if(et&&t.texStorage3D(r.TEXTURE_2D_ARRAY,ht,Ee,re.width,re.height,re.depth),tt)if(I.layerUpdates.size>0){let Xe=_p(re.width,re.height,I.format,I.type);for(let L of I.layerUpdates){let ve=re.data.subarray(L*Xe/re.data.BYTES_PER_ELEMENT,(L+1)*Xe/re.data.BYTES_PER_ELEMENT);t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,L,re.width,re.height,1,Me,Se,ve)}I.clearLayerUpdates()}else t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,0,re.width,re.height,re.depth,Me,Se,re.data)}else t.texImage3D(r.TEXTURE_2D_ARRAY,0,Ee,re.width,re.height,re.depth,0,Me,Se,re.data);else if(I.isData3DTexture)Ve?(et&&t.texStorage3D(r.TEXTURE_3D,ht,Ee,re.width,re.height,re.depth),tt&&t.texSubImage3D(r.TEXTURE_3D,0,0,0,0,re.width,re.height,re.depth,Me,Se,re.data)):t.texImage3D(r.TEXTURE_3D,0,Ee,re.width,re.height,re.depth,0,Me,Se,re.data);else if(I.isFramebufferTexture){if(et)if(Ve)t.texStorage2D(r.TEXTURE_2D,ht,Ee,re.width,re.height);else{let Xe=re.width,L=re.height;for(let ve=0;ve<ht;ve++)t.texImage2D(r.TEXTURE_2D,ve,Ee,Xe,L,0,Me,Se,null),Xe>>=1,L>>=1}}else if(Le.length>0){if(Ve&&et){let Xe=je(Le[0]);t.texStorage2D(r.TEXTURE_2D,ht,Ee,Xe.width,Xe.height)}for(let Xe=0,L=Le.length;Xe<L;Xe++)ge=Le[Xe],Ve?tt&&t.texSubImage2D(r.TEXTURE_2D,Xe,0,0,Me,Se,ge):t.texImage2D(r.TEXTURE_2D,Xe,Ee,Me,Se,ge);I.generateMipmaps=!1}else if(Ve){if(et){let Xe=je(re);t.texStorage2D(r.TEXTURE_2D,ht,Ee,Xe.width,Xe.height)}tt&&t.texSubImage2D(r.TEXTURE_2D,0,0,0,Me,Se,re)}else t.texImage2D(r.TEXTURE_2D,0,Ee,Me,Se,re);u(I)&&m(X),$.__version=B.version,I.onUpdate&&I.onUpdate(I)}D.__version=I.version}function fe(D,I,ie,X,C,B){let $=s.convert(ie.format,ie.colorSpace),ee=s.convert(ie.type),Te=S(ie.internalFormat,$,ee,ie.colorSpace),we=n.get(I),re=n.get(ie);if(re.__renderTarget=I,!we.__hasExternalTextures){let Me=Math.max(1,I.width>>B),Se=Math.max(1,I.height>>B);C===r.TEXTURE_3D||C===r.TEXTURE_2D_ARRAY?t.texImage3D(C,B,Te,Me,Se,I.depth,0,$,ee,null):t.texImage2D(C,B,Te,Me,Se,0,$,ee,null)}t.bindFramebuffer(r.FRAMEBUFFER,D),Ue(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,X,C,re.__webglTexture,0,Re(I)):(C===r.TEXTURE_2D||C>=r.TEXTURE_CUBE_MAP_POSITIVE_X&&C<=r.TEXTURE_CUBE_MAP_NEGATIVE_Z)&&r.framebufferTexture2D(r.FRAMEBUFFER,X,C,re.__webglTexture,B),t.bindFramebuffer(r.FRAMEBUFFER,null)}function me(D,I,ie){if(r.bindRenderbuffer(r.RENDERBUFFER,D),I.depthBuffer){let X=I.depthTexture,C=X&&X.isDepthTexture?X.type:null,B=T(I.stencilBuffer,C),$=I.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;Ue(I)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Re(I),B,I.width,I.height):ie?r.renderbufferStorageMultisample(r.RENDERBUFFER,Re(I),B,I.width,I.height):r.renderbufferStorage(r.RENDERBUFFER,B,I.width,I.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,$,r.RENDERBUFFER,D)}else{let X=I.textures;for(let C=0;C<X.length;C++){let B=X[C],$=s.convert(B.format,B.colorSpace),ee=s.convert(B.type),Te=S(B.internalFormat,$,ee,B.colorSpace);Ue(I)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Re(I),Te,I.width,I.height):ie?r.renderbufferStorageMultisample(r.RENDERBUFFER,Re(I),Te,I.width,I.height):r.renderbufferStorage(r.RENDERBUFFER,Te,I.width,I.height)}}r.bindRenderbuffer(r.RENDERBUFFER,null)}function ze(D,I,ie){let X=I.isWebGLCubeRenderTarget===!0;if(t.bindFramebuffer(r.FRAMEBUFFER,D),!I.depthTexture||!I.depthTexture.isDepthTexture)throw new Error("renderTarget.depthTexture must be an instance of THREE.DepthTexture");let C=n.get(I.depthTexture);if(C.__renderTarget=I,C.__webglTexture&&I.depthTexture.image.width===I.width&&I.depthTexture.image.height===I.height||(I.depthTexture.image.width=I.width,I.depthTexture.image.height=I.height,I.depthTexture.needsUpdate=!0),X){if(C.__webglInit===void 0&&(C.__webglInit=!0,I.depthTexture.addEventListener("dispose",R)),C.__webglTexture===void 0){C.__webglTexture=r.createTexture(),t.bindTexture(r.TEXTURE_CUBE_MAP,C.__webglTexture),ne(r.TEXTURE_CUBE_MAP,I.depthTexture);let we=s.convert(I.depthTexture.format),re=s.convert(I.depthTexture.type),Me;I.depthTexture.format===ls?Me=r.DEPTH_COMPONENT24:I.depthTexture.format===Os&&(Me=r.DEPTH24_STENCIL8);for(let Se=0;Se<6;Se++)r.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Se,0,Me,I.width,I.height,0,we,re,null)}}else q(I.depthTexture,0);let B=C.__webglTexture,$=Re(I),ee=X?r.TEXTURE_CUBE_MAP_POSITIVE_X+ie:r.TEXTURE_2D,Te=I.depthTexture.format===Os?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;if(I.depthTexture.format===ls)Ue(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,Te,ee,B,0,$):r.framebufferTexture2D(r.FRAMEBUFFER,Te,ee,B,0);else{if(I.depthTexture.format!==Os)throw new Error("Unknown depthTexture format");Ue(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,Te,ee,B,0,$):r.framebufferTexture2D(r.FRAMEBUFFER,Te,ee,B,0)}}function Oe(D){let I=n.get(D),ie=D.isWebGLCubeRenderTarget===!0;if(I.__boundDepthTexture!==D.depthTexture){let X=D.depthTexture;if(I.__depthDisposeCallback&&I.__depthDisposeCallback(),X){let C=()=>{delete I.__boundDepthTexture,delete I.__depthDisposeCallback,X.removeEventListener("dispose",C)};X.addEventListener("dispose",C),I.__depthDisposeCallback=C}I.__boundDepthTexture=X}if(D.depthTexture&&!I.__autoAllocateDepthBuffer)if(ie)for(let X=0;X<6;X++)ze(I.__webglFramebuffer[X],D,X);else{let X=D.texture.mipmaps;X&&X.length>0?ze(I.__webglFramebuffer[0],D,0):ze(I.__webglFramebuffer,D,0)}else if(ie){I.__webglDepthbuffer=[];for(let X=0;X<6;X++)if(t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer[X]),I.__webglDepthbuffer[X]===void 0)I.__webglDepthbuffer[X]=r.createRenderbuffer(),me(I.__webglDepthbuffer[X],D,!1);else{let C=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,B=I.__webglDepthbuffer[X];r.bindRenderbuffer(r.RENDERBUFFER,B),r.framebufferRenderbuffer(r.FRAMEBUFFER,C,r.RENDERBUFFER,B)}}else{let X=D.texture.mipmaps;if(X&&X.length>0?t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer[0]):t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer),I.__webglDepthbuffer===void 0)I.__webglDepthbuffer=r.createRenderbuffer(),me(I.__webglDepthbuffer,D,!1);else{let C=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,B=I.__webglDepthbuffer;r.bindRenderbuffer(r.RENDERBUFFER,B),r.framebufferRenderbuffer(r.FRAMEBUFFER,C,r.RENDERBUFFER,B)}}t.bindFramebuffer(r.FRAMEBUFFER,null)}let ue=[],xe=[];function Re(D){return Math.min(i.maxSamples,D.samples)}function Ue(D){let I=n.get(D);return D.samples>0&&e.has("WEBGL_multisampled_render_to_texture")===!0&&I.__useRenderToTexture!==!1}function We(D,I){let ie=D.colorSpace,X=D.format,C=D.type;return D.isCompressedTexture===!0||D.isVideoTexture===!0||ie!==Es&&ie!==Bs&&(Xt.getTransfer(ie)===tn?X===Yi&&C===Ti||_t("WebGLTextures: sRGB encoded textures have to use RGBAFormat and UnsignedByteType."):bt("WebGLTextures: Unsupported texture color space:",ie)),I}function je(D){return typeof HTMLImageElement<"u"&&D instanceof HTMLImageElement?(l.width=D.naturalWidth||D.width,l.height=D.naturalHeight||D.height):typeof VideoFrame<"u"&&D instanceof VideoFrame?(l.width=D.displayWidth,l.height=D.displayHeight):(l.width=D.width,l.height=D.height),l}this.allocateTextureUnit=function(){let D=U;return D>=i.maxTextures&&_t("WebGLTextures: Trying to use "+D+" texture units while this GPU supports only "+i.maxTextures),U+=1,D},this.resetTextureUnits=function(){U=0},this.setTexture2D=q,this.setTexture2DArray=function(D,I){let ie=n.get(D);D.isRenderTargetTexture===!1&&D.version>0&&ie.__version!==D.version?K(ie,D,I):(D.isExternalTexture&&(ie.__webglTexture=D.sourceTexture?D.sourceTexture:null),t.bindTexture(r.TEXTURE_2D_ARRAY,ie.__webglTexture,r.TEXTURE0+I))},this.setTexture3D=function(D,I){let ie=n.get(D);D.isRenderTargetTexture===!1&&D.version>0&&ie.__version!==D.version?K(ie,D,I):t.bindTexture(r.TEXTURE_3D,ie.__webglTexture,r.TEXTURE0+I)},this.setTextureCube=function(D,I){let ie=n.get(D);D.isCubeDepthTexture!==!0&&D.version>0&&ie.__version!==D.version?function(X,C,B){if(C.image.length!==6)return;let $=oe(X,C),ee=C.source;t.bindTexture(r.TEXTURE_CUBE_MAP,X.__webglTexture,r.TEXTURE0+B);let Te=n.get(ee);if(ee.version!==Te.__version||$===!0){t.activeTexture(r.TEXTURE0+B);let we=Xt.getPrimaries(Xt.workingColorSpace),re=C.colorSpace===Bs?null:Xt.getPrimaries(C.colorSpace),Me=C.colorSpace===Bs||we===re?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,C.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,C.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,C.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,Me);let Se=C.isCompressedTexture||C.image[0].isCompressedTexture,ge=C.image[0]&&C.image[0].isDataTexture,Ee=[];for(let V=0;V<6;V++)Ee[V]=Se||ge?ge?C.image[V].image:C.image[V]:x(C.image[V],!0,i.maxCubemapSize),Ee[V]=We(C,Ee[V]);let Le=Ee[0],Ve=s.convert(C.format,C.colorSpace),et=s.convert(C.type),tt=S(C.internalFormat,Ve,et,C.colorSpace),ht=C.isVideoTexture!==!0,Xe=Te.__version===void 0||$===!0,L=ee.dataReady,ve,j=A(C,Le);if(ne(r.TEXTURE_CUBE_MAP,C),Se){ht&&Xe&&t.texStorage2D(r.TEXTURE_CUBE_MAP,j,tt,Le.width,Le.height);for(let V=0;V<6;V++){ve=Ee[V].mipmaps;for(let Y=0;Y<ve.length;Y++){let Z=ve[Y];C.format!==Yi?Ve!==null?ht?L&&t.compressedTexSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,Y,0,0,Z.width,Z.height,Ve,Z.data):t.compressedTexImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,Y,tt,Z.width,Z.height,0,Z.data):_t("WebGLRenderer: Attempt to load unsupported compressed texture format in .setTextureCube()"):ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,Y,0,0,Z.width,Z.height,Ve,et,Z.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,Y,tt,Z.width,Z.height,0,Ve,et,Z.data)}}}else{if(ve=C.mipmaps,ht&&Xe){ve.length>0&&j++;let V=je(Ee[0]);t.texStorage2D(r.TEXTURE_CUBE_MAP,j,tt,V.width,V.height)}for(let V=0;V<6;V++)if(ge){ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,0,0,0,Ee[V].width,Ee[V].height,Ve,et,Ee[V].data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,0,tt,Ee[V].width,Ee[V].height,0,Ve,et,Ee[V].data);for(let Y=0;Y<ve.length;Y++){let Z=ve[Y].image[V].image;ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,Y+1,0,0,Z.width,Z.height,Ve,et,Z.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,Y+1,tt,Z.width,Z.height,0,Ve,et,Z.data)}}else{ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,0,0,0,Ve,et,Ee[V]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,0,tt,Ve,et,Ee[V]);for(let Y=0;Y<ve.length;Y++){let Z=ve[Y];ht?L&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,Y+1,0,0,Ve,et,Z.image[V]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+V,Y+1,tt,Ve,et,Z.image[V])}}}u(C)&&m(r.TEXTURE_CUBE_MAP),Te.__version=ee.version,C.onUpdate&&C.onUpdate(C)}X.__version=C.version}(ie,D,I):t.bindTexture(r.TEXTURE_CUBE_MAP,ie.__webglTexture,r.TEXTURE0+I)},this.rebindTextures=function(D,I,ie){let X=n.get(D);I!==void 0&&fe(X.__webglFramebuffer,D,D.texture,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,0),ie!==void 0&&Oe(D)},this.setupRenderTarget=function(D){let I=D.texture,ie=n.get(D),X=n.get(I);D.addEventListener("dispose",O);let C=D.textures,B=D.isWebGLCubeRenderTarget===!0,$=C.length>1;if($||(X.__webglTexture===void 0&&(X.__webglTexture=r.createTexture()),X.__version=I.version,a.memory.textures++),B){ie.__webglFramebuffer=[];for(let ee=0;ee<6;ee++)if(I.mipmaps&&I.mipmaps.length>0){ie.__webglFramebuffer[ee]=[];for(let Te=0;Te<I.mipmaps.length;Te++)ie.__webglFramebuffer[ee][Te]=r.createFramebuffer()}else ie.__webglFramebuffer[ee]=r.createFramebuffer()}else{if(I.mipmaps&&I.mipmaps.length>0){ie.__webglFramebuffer=[];for(let ee=0;ee<I.mipmaps.length;ee++)ie.__webglFramebuffer[ee]=r.createFramebuffer()}else ie.__webglFramebuffer=r.createFramebuffer();if($)for(let ee=0,Te=C.length;ee<Te;ee++){let we=n.get(C[ee]);we.__webglTexture===void 0&&(we.__webglTexture=r.createTexture(),a.memory.textures++)}if(D.samples>0&&Ue(D)===!1){ie.__webglMultisampledFramebuffer=r.createFramebuffer(),ie.__webglColorRenderbuffer=[],t.bindFramebuffer(r.FRAMEBUFFER,ie.__webglMultisampledFramebuffer);for(let ee=0;ee<C.length;ee++){let Te=C[ee];ie.__webglColorRenderbuffer[ee]=r.createRenderbuffer(),r.bindRenderbuffer(r.RENDERBUFFER,ie.__webglColorRenderbuffer[ee]);let we=s.convert(Te.format,Te.colorSpace),re=s.convert(Te.type),Me=S(Te.internalFormat,we,re,Te.colorSpace,D.isXRRenderTarget===!0),Se=Re(D);r.renderbufferStorageMultisample(r.RENDERBUFFER,Se,Me,D.width,D.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+ee,r.RENDERBUFFER,ie.__webglColorRenderbuffer[ee])}r.bindRenderbuffer(r.RENDERBUFFER,null),D.depthBuffer&&(ie.__webglDepthRenderbuffer=r.createRenderbuffer(),me(ie.__webglDepthRenderbuffer,D,!0)),t.bindFramebuffer(r.FRAMEBUFFER,null)}}if(B){t.bindTexture(r.TEXTURE_CUBE_MAP,X.__webglTexture),ne(r.TEXTURE_CUBE_MAP,I);for(let ee=0;ee<6;ee++)if(I.mipmaps&&I.mipmaps.length>0)for(let Te=0;Te<I.mipmaps.length;Te++)fe(ie.__webglFramebuffer[ee][Te],D,I,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+ee,Te);else fe(ie.__webglFramebuffer[ee],D,I,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+ee,0);u(I)&&m(r.TEXTURE_CUBE_MAP),t.unbindTexture()}else if($){for(let ee=0,Te=C.length;ee<Te;ee++){let we=C[ee],re=n.get(we),Me=r.TEXTURE_2D;(D.isWebGL3DRenderTarget||D.isWebGLArrayRenderTarget)&&(Me=D.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(Me,re.__webglTexture),ne(Me,we),fe(ie.__webglFramebuffer,D,we,r.COLOR_ATTACHMENT0+ee,Me,0),u(we)&&m(Me)}t.unbindTexture()}else{let ee=r.TEXTURE_2D;if((D.isWebGL3DRenderTarget||D.isWebGLArrayRenderTarget)&&(ee=D.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(ee,X.__webglTexture),ne(ee,I),I.mipmaps&&I.mipmaps.length>0)for(let Te=0;Te<I.mipmaps.length;Te++)fe(ie.__webglFramebuffer[Te],D,I,r.COLOR_ATTACHMENT0,ee,Te);else fe(ie.__webglFramebuffer,D,I,r.COLOR_ATTACHMENT0,ee,0);u(I)&&m(ee),t.unbindTexture()}D.depthBuffer&&Oe(D)},this.updateRenderTargetMipmap=function(D){let I=D.textures;for(let ie=0,X=I.length;ie<X;ie++){let C=I[ie];if(u(C)){let B=g(D),$=n.get(C).__webglTexture;t.bindTexture(B,$),m(B),t.unbindTexture()}}},this.updateMultisampleRenderTarget=function(D){if(D.samples>0){if(Ue(D)===!1){let I=D.textures,ie=D.width,X=D.height,C=r.COLOR_BUFFER_BIT,B=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,$=n.get(D),ee=I.length>1;if(ee)for(let we=0;we<I.length;we++)t.bindFramebuffer(r.FRAMEBUFFER,$.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+we,r.RENDERBUFFER,null),t.bindFramebuffer(r.FRAMEBUFFER,$.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+we,r.TEXTURE_2D,null,0);t.bindFramebuffer(r.READ_FRAMEBUFFER,$.__webglMultisampledFramebuffer);let Te=D.texture.mipmaps;Te&&Te.length>0?t.bindFramebuffer(r.DRAW_FRAMEBUFFER,$.__webglFramebuffer[0]):t.bindFramebuffer(r.DRAW_FRAMEBUFFER,$.__webglFramebuffer);for(let we=0;we<I.length;we++){if(D.resolveDepthBuffer&&(D.depthBuffer&&(C|=r.DEPTH_BUFFER_BIT),D.stencilBuffer&&D.resolveStencilBuffer&&(C|=r.STENCIL_BUFFER_BIT)),ee){r.framebufferRenderbuffer(r.READ_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.RENDERBUFFER,$.__webglColorRenderbuffer[we]);let re=n.get(I[we]).__webglTexture;r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,re,0)}r.blitFramebuffer(0,0,ie,X,0,0,ie,X,C,r.NEAREST),h===!0&&(ue.length=0,xe.length=0,ue.push(r.COLOR_ATTACHMENT0+we),D.depthBuffer&&D.resolveDepthBuffer===!1&&(ue.push(B),xe.push(B),r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,xe)),r.invalidateFramebuffer(r.READ_FRAMEBUFFER,ue))}if(t.bindFramebuffer(r.READ_FRAMEBUFFER,null),t.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),ee)for(let we=0;we<I.length;we++){t.bindFramebuffer(r.FRAMEBUFFER,$.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+we,r.RENDERBUFFER,$.__webglColorRenderbuffer[we]);let re=n.get(I[we]).__webglTexture;t.bindFramebuffer(r.FRAMEBUFFER,$.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+we,r.TEXTURE_2D,re,0)}t.bindFramebuffer(r.DRAW_FRAMEBUFFER,$.__webglMultisampledFramebuffer)}else if(D.depthBuffer&&D.resolveDepthBuffer===!1&&h){let I=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,[I])}}},this.setupDepthRenderbuffer=Oe,this.setupFrameBufferTexture=fe,this.useMultisampledRTT=Ue,this.isReversedDepthBuffer=function(){return t.buffers.depth.getReversed()}}function Fv(r,e){return{convert:function(t,n=Bs){let i,s=Xt.getTransfer(n);if(t===Ti)return r.UNSIGNED_BYTE;if(t===Sh)return r.UNSIGNED_SHORT_4_4_4_4;if(t===Eh)return r.UNSIGNED_SHORT_5_5_5_1;if(t===Id)return r.UNSIGNED_INT_5_9_9_9_REV;if(t===Ld)return r.UNSIGNED_INT_10F_11F_11F_REV;if(t===Cd)return r.BYTE;if(t===Pd)return r.SHORT;if(t===ka)return r.UNSIGNED_SHORT;if(t===bh)return r.INT;if(t===qi)return r.UNSIGNED_INT;if(t===Fi)return r.FLOAT;if(t===Oi)return r.HALF_FLOAT;if(t===Bm)return r.ALPHA;if(t===zm)return r.RGB;if(t===Yi)return r.RGBA;if(t===ls)return r.DEPTH_COMPONENT;if(t===Os)return r.DEPTH_STENCIL;if(t===Th)return r.RED;if(t===wh)return r.RED_INTEGER;if(t===Ga)return r.RG;if(t===Dd)return r.RG_INTEGER;if(t===Ud)return r.RGBA_INTEGER;if(t===Ah||t===Rh||t===Ch||t===Ph)if(s===tn){if(i=e.get("WEBGL_compressed_texture_s3tc_srgb"),i===null)return null;if(t===Ah)return i.COMPRESSED_SRGB_S3TC_DXT1_EXT;if(t===Rh)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT;if(t===Ch)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT;if(t===Ph)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT}else{if(i=e.get("WEBGL_compressed_texture_s3tc"),i===null)return null;if(t===Ah)return i.COMPRESSED_RGB_S3TC_DXT1_EXT;if(t===Rh)return i.COMPRESSED_RGBA_S3TC_DXT1_EXT;if(t===Ch)return i.COMPRESSED_RGBA_S3TC_DXT3_EXT;if(t===Ph)return i.COMPRESSED_RGBA_S3TC_DXT5_EXT}if(t===Nd||t===Fd||t===Od||t===Bd){if(i=e.get("WEBGL_compressed_texture_pvrtc"),i===null)return null;if(t===Nd)return i.COMPRESSED_RGB_PVRTC_4BPPV1_IMG;if(t===Fd)return i.COMPRESSED_RGB_PVRTC_2BPPV1_IMG;if(t===Od)return i.COMPRESSED_RGBA_PVRTC_4BPPV1_IMG;if(t===Bd)return i.COMPRESSED_RGBA_PVRTC_2BPPV1_IMG}if(t===zd||t===kd||t===Hd||t===Gd||t===Vd||t===Wd||t===jd){if(i=e.get("WEBGL_compressed_texture_etc"),i===null)return null;if(t===zd||t===kd)return s===tn?i.COMPRESSED_SRGB8_ETC2:i.COMPRESSED_RGB8_ETC2;if(t===Hd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ETC2_EAC:i.COMPRESSED_RGBA8_ETC2_EAC;if(t===Gd)return i.COMPRESSED_R11_EAC;if(t===Vd)return i.COMPRESSED_SIGNED_R11_EAC;if(t===Wd)return i.COMPRESSED_RG11_EAC;if(t===jd)return i.COMPRESSED_SIGNED_RG11_EAC}if(t===Xd||t===qd||t===Yd||t===Zd||t===Jd||t===Kd||t===$d||t===Qd||t===ep||t===tp||t===np||t===ip||t===rp||t===sp){if(i=e.get("WEBGL_compressed_texture_astc"),i===null)return null;if(t===Xd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_4x4_KHR:i.COMPRESSED_RGBA_ASTC_4x4_KHR;if(t===qd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x4_KHR:i.COMPRESSED_RGBA_ASTC_5x4_KHR;if(t===Yd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x5_KHR:i.COMPRESSED_RGBA_ASTC_5x5_KHR;if(t===Zd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x5_KHR:i.COMPRESSED_RGBA_ASTC_6x5_KHR;if(t===Jd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x6_KHR:i.COMPRESSED_RGBA_ASTC_6x6_KHR;if(t===Kd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x5_KHR:i.COMPRESSED_RGBA_ASTC_8x5_KHR;if(t===$d)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x6_KHR:i.COMPRESSED_RGBA_ASTC_8x6_KHR;if(t===Qd)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x8_KHR:i.COMPRESSED_RGBA_ASTC_8x8_KHR;if(t===ep)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x5_KHR:i.COMPRESSED_RGBA_ASTC_10x5_KHR;if(t===tp)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x6_KHR:i.COMPRESSED_RGBA_ASTC_10x6_KHR;if(t===np)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x8_KHR:i.COMPRESSED_RGBA_ASTC_10x8_KHR;if(t===ip)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x10_KHR:i.COMPRESSED_RGBA_ASTC_10x10_KHR;if(t===rp)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x10_KHR:i.COMPRESSED_RGBA_ASTC_12x10_KHR;if(t===sp)return s===tn?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x12_KHR:i.COMPRESSED_RGBA_ASTC_12x12_KHR}if(t===ap||t===op||t===lp){if(i=e.get("EXT_texture_compression_bptc"),i===null)return null;if(t===ap)return s===tn?i.COMPRESSED_SRGB_ALPHA_BPTC_UNORM_EXT:i.COMPRESSED_RGBA_BPTC_UNORM_EXT;if(t===op)return i.COMPRESSED_RGB_BPTC_SIGNED_FLOAT_EXT;if(t===lp)return i.COMPRESSED_RGB_BPTC_UNSIGNED_FLOAT_EXT}if(t===cp||t===hp||t===up||t===dp){if(i=e.get("EXT_texture_compression_rgtc"),i===null)return null;if(t===cp)return i.COMPRESSED_RED_RGTC1_EXT;if(t===hp)return i.COMPRESSED_SIGNED_RED_RGTC1_EXT;if(t===up)return i.COMPRESSED_RED_GREEN_RGTC2_EXT;if(t===dp)return i.COMPRESSED_SIGNED_RED_GREEN_RGTC2_EXT}return t===Ha?r.UNSIGNED_INT_24_8:r[t]!==void 0?r[t]:null}}}var Lp=class{constructor(){this.texture=null,this.mesh=null,this.depthNear=0,this.depthFar=0}init(e,t){if(this.texture===null){let n=new jo(e.texture);e.depthNear===t.depthNear&&e.depthFar===t.depthFar||(this.depthNear=e.depthNear,this.depthFar=e.depthFar),this.texture=n}}getMesh(e){if(this.texture!==null&&this.mesh===null){let t=e.cameras[0].viewport,n=new li({vertexShader:`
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

}`,uniforms:{depthColor:{value:this.texture},depthWidth:{value:t.z},depthHeight:{value:t.w}}});this.mesh=new Ht(new oi(20,20),n)}return this.mesh}reset(){this.texture=null,this.mesh=null}getDepthTexture(){return this.texture}},Dp=class extends rr{constructor(e,t){super();let n=this,i=null,s=1,a=null,o="local-floor",h=1,l=null,d=null,f=null,_=null,v=null,M=null,x=typeof XRWebGLBinding<"u",u=new Lp,m={},g=t.getContextAttributes(),S=null,T=null,A=[],R=[],O=new Fe,H=null,U=new Pn;U.viewport=new an;let q=new Pn;q.viewport=new an;let se=[U,q],te=new vh,Q=null,ne=null;function oe(xe){let Re=R.indexOf(xe.inputSource);if(Re===-1)return;let Ue=A[Re];Ue!==void 0&&(Ue.update(xe.inputSource,xe.frame,l||a),Ue.dispatchEvent({type:xe.type,data:xe.inputSource}))}function he(){i.removeEventListener("select",oe),i.removeEventListener("selectstart",oe),i.removeEventListener("selectend",oe),i.removeEventListener("squeeze",oe),i.removeEventListener("squeezestart",oe),i.removeEventListener("squeezeend",oe),i.removeEventListener("end",he),i.removeEventListener("inputsourceschange",K);for(let xe=0;xe<A.length;xe++){let Re=R[xe];Re!==null&&(R[xe]=null,A[xe].disconnect(Re))}Q=null,ne=null,u.reset();for(let xe in m)delete m[xe];e.setRenderTarget(S),v=null,_=null,f=null,i=null,T=null,ue.stop(),n.isPresenting=!1,e.setPixelRatio(H),e.setSize(O.width,O.height,!1),n.dispatchEvent({type:"sessionend"})}function K(xe){for(let Re=0;Re<xe.removed.length;Re++){let Ue=xe.removed[Re],We=R.indexOf(Ue);We>=0&&(R[We]=null,A[We].disconnect(Ue))}for(let Re=0;Re<xe.added.length;Re++){let Ue=xe.added[Re],We=R.indexOf(Ue);if(We===-1){for(let D=0;D<A.length;D++){if(D>=R.length){R.push(Ue),We=D;break}if(R[D]===null){R[D]=Ue,We=D;break}}if(We===-1)break}let je=A[We];je&&je.connect(Ue)}}this.cameraAutoUpdate=!0,this.enabled=!1,this.isPresenting=!1,this.getController=function(xe){let Re=A[xe];return Re===void 0&&(Re=new Pa,A[xe]=Re),Re.getTargetRaySpace()},this.getControllerGrip=function(xe){let Re=A[xe];return Re===void 0&&(Re=new Pa,A[xe]=Re),Re.getGripSpace()},this.getHand=function(xe){let Re=A[xe];return Re===void 0&&(Re=new Pa,A[xe]=Re),Re.getHandSpace()},this.setFramebufferScaleFactor=function(xe){s=xe,n.isPresenting===!0&&_t("WebXRManager: Cannot change framebuffer scale while presenting.")},this.setReferenceSpaceType=function(xe){o=xe,n.isPresenting===!0&&_t("WebXRManager: Cannot change reference space type while presenting.")},this.getReferenceSpace=function(){return l||a},this.setReferenceSpace=function(xe){l=xe},this.getBaseLayer=function(){return _!==null?_:v},this.getBinding=function(){return f===null&&x&&(f=new XRWebGLBinding(i,t)),f},this.getFrame=function(){return M},this.getSession=function(){return i},this.setSession=async function(xe){if(i=xe,i!==null){if(S=e.getRenderTarget(),i.addEventListener("select",oe),i.addEventListener("selectstart",oe),i.addEventListener("selectend",oe),i.addEventListener("squeeze",oe),i.addEventListener("squeezestart",oe),i.addEventListener("squeezeend",oe),i.addEventListener("end",he),i.addEventListener("inputsourceschange",K),g.xrCompatible!==!0&&await t.makeXRCompatible(),H=e.getPixelRatio(),e.getSize(O),x&&"createProjectionLayer"in XRWebGLBinding.prototype){let Re=null,Ue=null,We=null;g.depth&&(We=g.stencil?t.DEPTH24_STENCIL8:t.DEPTH_COMPONENT24,Re=g.stencil?Os:ls,Ue=g.stencil?Ha:qi);let je={colorFormat:t.RGBA8,depthFormat:We,scaleFactor:s};f=this.getBinding(),_=f.createProjectionLayer(je),i.updateRenderState({layers:[_]}),e.setPixelRatio(1),e.setSize(_.textureWidth,_.textureHeight,!1),T=new Vn(_.textureWidth,_.textureHeight,{format:Yi,type:Ti,depthTexture:new ar(_.textureWidth,_.textureHeight,Ue,void 0,void 0,void 0,void 0,void 0,void 0,Re),stencilBuffer:g.stencil,colorSpace:e.outputColorSpace,samples:g.antialias?4:0,resolveDepthBuffer:_.ignoreDepthValues===!1,resolveStencilBuffer:_.ignoreDepthValues===!1})}else{let Re={antialias:g.antialias,alpha:!0,depth:g.depth,stencil:g.stencil,framebufferScaleFactor:s};v=new XRWebGLLayer(i,t,Re),i.updateRenderState({baseLayer:v}),e.setPixelRatio(1),e.setSize(v.framebufferWidth,v.framebufferHeight,!1),T=new Vn(v.framebufferWidth,v.framebufferHeight,{format:Yi,type:Ti,colorSpace:e.outputColorSpace,stencilBuffer:g.stencil,resolveDepthBuffer:v.ignoreDepthValues===!1,resolveStencilBuffer:v.ignoreDepthValues===!1})}T.isXRRenderTarget=!0,this.setFoveation(h),l=null,a=await i.requestReferenceSpace(o),ue.setContext(i),ue.start(),n.isPresenting=!0,n.dispatchEvent({type:"sessionstart"})}},this.getEnvironmentBlendMode=function(){if(i!==null)return i.environmentBlendMode},this.getDepthTexture=function(){return u.getDepthTexture()};let fe=new P,me=new P;function ze(xe,Re){Re===null?xe.matrixWorld.copy(xe.matrix):xe.matrixWorld.multiplyMatrices(Re.matrixWorld,xe.matrix),xe.matrixWorldInverse.copy(xe.matrixWorld).invert()}this.updateCamera=function(xe){if(i===null)return;let Re=xe.near,Ue=xe.far;u.texture!==null&&(u.depthNear>0&&(Re=u.depthNear),u.depthFar>0&&(Ue=u.depthFar)),te.near=q.near=U.near=Re,te.far=q.far=U.far=Ue,Q===te.near&&ne===te.far||(i.updateRenderState({depthNear:te.near,depthFar:te.far}),Q=te.near,ne=te.far),te.layers.mask=6|xe.layers.mask,U.layers.mask=-5&te.layers.mask,q.layers.mask=-3&te.layers.mask;let We=xe.parent,je=te.cameras;ze(te,We);for(let D=0;D<je.length;D++)ze(je[D],We);je.length===2?function(D,I,ie){fe.setFromMatrixPosition(I.matrixWorld),me.setFromMatrixPosition(ie.matrixWorld);let X=fe.distanceTo(me),C=I.projectionMatrix.elements,B=ie.projectionMatrix.elements,$=C[14]/(C[10]-1),ee=C[14]/(C[10]+1),Te=(C[9]+1)/C[5],we=(C[9]-1)/C[5],re=(C[8]-1)/C[0],Me=(B[8]+1)/B[0],Se=$*re,ge=$*Me,Ee=X/(-re+Me),Le=Ee*-re;if(I.matrixWorld.decompose(D.position,D.quaternion,D.scale),D.translateX(Le),D.translateZ(Ee),D.matrixWorld.compose(D.position,D.quaternion,D.scale),D.matrixWorldInverse.copy(D.matrixWorld).invert(),C[10]===-1)D.projectionMatrix.copy(I.projectionMatrix),D.projectionMatrixInverse.copy(I.projectionMatrixInverse);else{let Ve=$+Ee,et=ee+Ee,tt=Se-Le,ht=ge+(X-Le),Xe=Te*ee/et*Ve,L=we*ee/et*Ve;D.projectionMatrix.makePerspective(tt,ht,Xe,L,Ve,et),D.projectionMatrixInverse.copy(D.projectionMatrix).invert()}}(te,U,q):te.projectionMatrix.copy(U.projectionMatrix),function(D,I,ie){ie===null?D.matrix.copy(I.matrixWorld):(D.matrix.copy(ie.matrixWorld),D.matrix.invert(),D.matrix.multiply(I.matrixWorld)),D.matrix.decompose(D.position,D.quaternion,D.scale),D.updateMatrixWorld(!0),D.projectionMatrix.copy(I.projectionMatrix),D.projectionMatrixInverse.copy(I.projectionMatrixInverse),D.isPerspectiveCamera&&(D.fov=2*Aa*Math.atan(1/D.projectionMatrix.elements[5]),D.zoom=1)}(xe,te,We)},this.getCamera=function(){return te},this.getFoveation=function(){if(_!==null||v!==null)return h},this.setFoveation=function(xe){h=xe,_!==null&&(_.fixedFoveation=xe),v!==null&&v.fixedFoveation!==void 0&&(v.fixedFoveation=xe)},this.hasDepthSensing=function(){return u.texture!==null},this.getDepthSensingMesh=function(){return u.getMesh(te)},this.getCameraTexture=function(xe){return m[xe]};let Oe=null,ue=new w0;ue.setAnimationLoop(function(xe,Re){if(d=Re.getViewerPose(l||a),M=Re,d!==null){let Ue=d.views;v!==null&&(e.setRenderTargetFramebuffer(T,v.framebuffer),e.setRenderTarget(T));let We=!1;Ue.length!==te.cameras.length&&(te.cameras.length=0,We=!0);for(let D=0;D<Ue.length;D++){let I=Ue[D],ie=null;if(v!==null)ie=v.getViewport(I);else{let C=f.getViewSubImage(_,I);ie=C.viewport,D===0&&(e.setRenderTargetTextures(T,C.colorTexture,C.depthStencilTexture),e.setRenderTarget(T))}let X=se[D];X===void 0&&(X=new Pn,X.layers.enable(D),X.viewport=new an,se[D]=X),X.matrix.fromArray(I.transform.matrix),X.matrix.decompose(X.position,X.quaternion,X.scale),X.projectionMatrix.fromArray(I.projectionMatrix),X.projectionMatrixInverse.copy(X.projectionMatrix).invert(),X.viewport.set(ie.x,ie.y,ie.width,ie.height),D===0&&(te.matrix.copy(X.matrix),te.matrix.decompose(te.position,te.quaternion,te.scale)),We===!0&&te.cameras.push(X)}let je=i.enabledFeatures;if(je&&je.includes("depth-sensing")&&i.depthUsage=="gpu-optimized"&&x){f=n.getBinding();let D=f.getDepthInformation(Ue[0]);D&&D.isValid&&D.texture&&u.init(D,i.renderState)}if(je&&je.includes("camera-access")&&x){e.state.unbindTexture(),f=n.getBinding();for(let D=0;D<Ue.length;D++){let I=Ue[D].camera;if(I){let ie=m[I];ie||(ie=new jo,m[I]=ie);let X=f.getCameraImage(I);ie.sourceTexture=X}}}}for(let Ue=0;Ue<A.length;Ue++){let We=R[Ue],je=A[Ue];We!==null&&je!==void 0&&je.update(We,Re,l||a)}Oe&&Oe(xe,Re),Re.detectedPlanes&&n.dispatchEvent({type:"planesdetected",data:Re}),M=null}),this.setAnimationLoop=function(xe){Oe=xe},this.dispose=function(){}}},Gs=new zn,Ov=new ct;function Bv(r,e){function t(i,s){i.matrixAutoUpdate===!0&&i.updateMatrix(),s.value.copy(i.matrix)}function n(i,s){i.opacity.value=s.opacity,s.color&&i.diffuse.value.copy(s.color),s.emissive&&i.emissive.value.copy(s.emissive).multiplyScalar(s.emissiveIntensity),s.map&&(i.map.value=s.map,t(s.map,i.mapTransform)),s.alphaMap&&(i.alphaMap.value=s.alphaMap,t(s.alphaMap,i.alphaMapTransform)),s.bumpMap&&(i.bumpMap.value=s.bumpMap,t(s.bumpMap,i.bumpMapTransform),i.bumpScale.value=s.bumpScale,s.side===pi&&(i.bumpScale.value*=-1)),s.normalMap&&(i.normalMap.value=s.normalMap,t(s.normalMap,i.normalMapTransform),i.normalScale.value.copy(s.normalScale),s.side===pi&&i.normalScale.value.negate()),s.displacementMap&&(i.displacementMap.value=s.displacementMap,t(s.displacementMap,i.displacementMapTransform),i.displacementScale.value=s.displacementScale,i.displacementBias.value=s.displacementBias),s.emissiveMap&&(i.emissiveMap.value=s.emissiveMap,t(s.emissiveMap,i.emissiveMapTransform)),s.specularMap&&(i.specularMap.value=s.specularMap,t(s.specularMap,i.specularMapTransform)),s.alphaTest>0&&(i.alphaTest.value=s.alphaTest);let a=e.get(s),o=a.envMap,h=a.envMapRotation;o&&(i.envMap.value=o,Gs.copy(h),Gs.x*=-1,Gs.y*=-1,Gs.z*=-1,o.isCubeTexture&&o.isRenderTargetTexture===!1&&(Gs.y*=-1,Gs.z*=-1),i.envMapRotation.value.setFromMatrix4(Ov.makeRotationFromEuler(Gs)),i.flipEnvMap.value=o.isCubeTexture&&o.isRenderTargetTexture===!1?-1:1,i.reflectivity.value=s.reflectivity,i.ior.value=s.ior,i.refractionRatio.value=s.refractionRatio),s.lightMap&&(i.lightMap.value=s.lightMap,i.lightMapIntensity.value=s.lightMapIntensity,t(s.lightMap,i.lightMapTransform)),s.aoMap&&(i.aoMap.value=s.aoMap,i.aoMapIntensity.value=s.aoMapIntensity,t(s.aoMap,i.aoMapTransform))}return{refreshFogUniforms:function(i,s){s.color.getRGB(i.fogColor.value,gp(r)),s.isFog?(i.fogNear.value=s.near,i.fogFar.value=s.far):s.isFogExp2&&(i.fogDensity.value=s.density)},refreshMaterialUniforms:function(i,s,a,o,h){s.isMeshBasicMaterial?n(i,s):s.isMeshLambertMaterial?(n(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshToonMaterial?(n(i,s),function(l,d){d.gradientMap&&(l.gradientMap.value=d.gradientMap)}(i,s)):s.isMeshPhongMaterial?(n(i,s),function(l,d){l.specular.value.copy(d.specular),l.shininess.value=Math.max(d.shininess,1e-4)}(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshStandardMaterial?(n(i,s),function(l,d){l.metalness.value=d.metalness,d.metalnessMap&&(l.metalnessMap.value=d.metalnessMap,t(d.metalnessMap,l.metalnessMapTransform)),l.roughness.value=d.roughness,d.roughnessMap&&(l.roughnessMap.value=d.roughnessMap,t(d.roughnessMap,l.roughnessMapTransform)),d.envMap&&(l.envMapIntensity.value=d.envMapIntensity)}(i,s),s.isMeshPhysicalMaterial&&function(l,d,f){l.ior.value=d.ior,d.sheen>0&&(l.sheenColor.value.copy(d.sheenColor).multiplyScalar(d.sheen),l.sheenRoughness.value=d.sheenRoughness,d.sheenColorMap&&(l.sheenColorMap.value=d.sheenColorMap,t(d.sheenColorMap,l.sheenColorMapTransform)),d.sheenRoughnessMap&&(l.sheenRoughnessMap.value=d.sheenRoughnessMap,t(d.sheenRoughnessMap,l.sheenRoughnessMapTransform))),d.clearcoat>0&&(l.clearcoat.value=d.clearcoat,l.clearcoatRoughness.value=d.clearcoatRoughness,d.clearcoatMap&&(l.clearcoatMap.value=d.clearcoatMap,t(d.clearcoatMap,l.clearcoatMapTransform)),d.clearcoatRoughnessMap&&(l.clearcoatRoughnessMap.value=d.clearcoatRoughnessMap,t(d.clearcoatRoughnessMap,l.clearcoatRoughnessMapTransform)),d.clearcoatNormalMap&&(l.clearcoatNormalMap.value=d.clearcoatNormalMap,t(d.clearcoatNormalMap,l.clearcoatNormalMapTransform),l.clearcoatNormalScale.value.copy(d.clearcoatNormalScale),d.side===pi&&l.clearcoatNormalScale.value.negate())),d.dispersion>0&&(l.dispersion.value=d.dispersion),d.iridescence>0&&(l.iridescence.value=d.iridescence,l.iridescenceIOR.value=d.iridescenceIOR,l.iridescenceThicknessMinimum.value=d.iridescenceThicknessRange[0],l.iridescenceThicknessMaximum.value=d.iridescenceThicknessRange[1],d.iridescenceMap&&(l.iridescenceMap.value=d.iridescenceMap,t(d.iridescenceMap,l.iridescenceMapTransform)),d.iridescenceThicknessMap&&(l.iridescenceThicknessMap.value=d.iridescenceThicknessMap,t(d.iridescenceThicknessMap,l.iridescenceThicknessMapTransform))),d.transmission>0&&(l.transmission.value=d.transmission,l.transmissionSamplerMap.value=f.texture,l.transmissionSamplerSize.value.set(f.width,f.height),d.transmissionMap&&(l.transmissionMap.value=d.transmissionMap,t(d.transmissionMap,l.transmissionMapTransform)),l.thickness.value=d.thickness,d.thicknessMap&&(l.thicknessMap.value=d.thicknessMap,t(d.thicknessMap,l.thicknessMapTransform)),l.attenuationDistance.value=d.attenuationDistance,l.attenuationColor.value.copy(d.attenuationColor)),d.anisotropy>0&&(l.anisotropyVector.value.set(d.anisotropy*Math.cos(d.anisotropyRotation),d.anisotropy*Math.sin(d.anisotropyRotation)),d.anisotropyMap&&(l.anisotropyMap.value=d.anisotropyMap,t(d.anisotropyMap,l.anisotropyMapTransform))),l.specularIntensity.value=d.specularIntensity,l.specularColor.value.copy(d.specularColor),d.specularColorMap&&(l.specularColorMap.value=d.specularColorMap,t(d.specularColorMap,l.specularColorMapTransform)),d.specularIntensityMap&&(l.specularIntensityMap.value=d.specularIntensityMap,t(d.specularIntensityMap,l.specularIntensityMapTransform))}(i,s,h)):s.isMeshMatcapMaterial?(n(i,s),function(l,d){d.matcap&&(l.matcap.value=d.matcap)}(i,s)):s.isMeshDepthMaterial?n(i,s):s.isMeshDistanceMaterial?(n(i,s),function(l,d){let f=e.get(d).light;l.referencePosition.value.setFromMatrixPosition(f.matrixWorld),l.nearDistance.value=f.shadow.camera.near,l.farDistance.value=f.shadow.camera.far}(i,s)):s.isMeshNormalMaterial?n(i,s):s.isLineBasicMaterial?(function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform))}(i,s),s.isLineDashedMaterial&&function(l,d){l.dashSize.value=d.dashSize,l.totalSize.value=d.dashSize+d.gapSize,l.scale.value=d.scale}(i,s)):s.isPointsMaterial?function(l,d,f,_){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.size.value=d.size*f,l.scale.value=.5*_,d.map&&(l.map.value=d.map,t(d.map,l.uvTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s,a,o):s.isSpriteMaterial?function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.rotation.value=d.rotation,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s):s.isShadowMaterial?(i.color.value.copy(s.color),i.opacity.value=s.opacity):s.isShaderMaterial&&(s.uniformsNeedUpdate=!1)}}}function zv(r,e,t,n){let i={},s={},a=[],o=r.getParameter(r.MAX_UNIFORM_BUFFER_BINDINGS);function h(f,_,v,M){let x=f.value,u=_+"_"+v;if(M[u]===void 0)return M[u]=typeof x=="number"||typeof x=="boolean"?x:x.clone(),!0;{let m=M[u];if(typeof x=="number"||typeof x=="boolean"){if(m!==x)return M[u]=x,!0}else if(m.equals(x)===!1)return m.copy(x),!0}return!1}function l(f){let _={boundary:0,storage:0};return typeof f=="number"||typeof f=="boolean"?(_.boundary=4,_.storage=4):f.isVector2?(_.boundary=8,_.storage=8):f.isVector3||f.isColor?(_.boundary=16,_.storage=12):f.isVector4?(_.boundary=16,_.storage=16):f.isMatrix3?(_.boundary=48,_.storage=48):f.isMatrix4?(_.boundary=64,_.storage=64):f.isTexture?_t("WebGLRenderer: Texture samplers can not be part of an uniforms group."):_t("WebGLRenderer: Unsupported uniform value type.",f),_}function d(f){let _=f.target;_.removeEventListener("dispose",d);let v=a.indexOf(_.__bindingPointIndex);a.splice(v,1),r.deleteBuffer(i[_.id]),delete i[_.id],delete s[_.id]}return{bind:function(f,_){let v=_.program;n.uniformBlockBinding(f,v)},update:function(f,_){let v=i[f.id];v===void 0&&(function(u){let m=u.uniforms,g=0,S=16;for(let A=0,R=m.length;A<R;A++){let O=Array.isArray(m[A])?m[A]:[m[A]];for(let H=0,U=O.length;H<U;H++){let q=O[H],se=Array.isArray(q.value)?q.value:[q.value];for(let te=0,Q=se.length;te<Q;te++){let ne=l(se[te]),oe=g%S,he=oe%ne.boundary,K=oe+he;g+=he,K!==0&&S-K<ne.storage&&(g+=S-K),q.__data=new Float32Array(ne.storage/Float32Array.BYTES_PER_ELEMENT),q.__offset=g,g+=ne.storage}}}let T=g%S;T>0&&(g+=S-T),u.__size=g,u.__cache={}}(f),v=function(u){let m=function(){for(let A=0;A<o;A++)if(a.indexOf(A)===-1)return a.push(A),A;return bt("WebGLRenderer: Maximum number of simultaneously usable uniforms groups reached."),0}();u.__bindingPointIndex=m;let g=r.createBuffer(),S=u.__size,T=u.usage;return r.bindBuffer(r.UNIFORM_BUFFER,g),r.bufferData(r.UNIFORM_BUFFER,S,T),r.bindBuffer(r.UNIFORM_BUFFER,null),r.bindBufferBase(r.UNIFORM_BUFFER,m,g),g}(f),i[f.id]=v,f.addEventListener("dispose",d));let M=_.program;n.updateUBOMapping(f,M);let x=e.render.frame;s[f.id]!==x&&(function(u){let m=i[u.id],g=u.uniforms,S=u.__cache;r.bindBuffer(r.UNIFORM_BUFFER,m);for(let T=0,A=g.length;T<A;T++){let R=Array.isArray(g[T])?g[T]:[g[T]];for(let O=0,H=R.length;O<H;O++){let U=R[O];if(h(U,T,O,S)===!0){let q=U.__offset,se=Array.isArray(U.value)?U.value:[U.value],te=0;for(let Q=0;Q<se.length;Q++){let ne=se[Q],oe=l(ne);typeof ne=="number"||typeof ne=="boolean"?(U.__data[0]=ne,r.bufferSubData(r.UNIFORM_BUFFER,q+te,U.__data)):ne.isMatrix3?(U.__data[0]=ne.elements[0],U.__data[1]=ne.elements[1],U.__data[2]=ne.elements[2],U.__data[3]=0,U.__data[4]=ne.elements[3],U.__data[5]=ne.elements[4],U.__data[6]=ne.elements[5],U.__data[7]=0,U.__data[8]=ne.elements[6],U.__data[9]=ne.elements[7],U.__data[10]=ne.elements[8],U.__data[11]=0):(ne.toArray(U.__data,te),te+=oe.storage/Float32Array.BYTES_PER_ELEMENT)}r.bufferSubData(r.UNIFORM_BUFFER,q,U.__data)}}}r.bindBuffer(r.UNIFORM_BUFFER,null)}(f),s[f.id]=x)},dispose:function(){for(let f in i)r.deleteBuffer(i[f]);a=[],i={},s={}}}}var kv=new Uint16Array([12469,15057,12620,14925,13266,14620,13807,14376,14323,13990,14545,13625,14713,13328,14840,12882,14931,12528,14996,12233,15039,11829,15066,11525,15080,11295,15085,10976,15082,10705,15073,10495,13880,14564,13898,14542,13977,14430,14158,14124,14393,13732,14556,13410,14702,12996,14814,12596,14891,12291,14937,11834,14957,11489,14958,11194,14943,10803,14921,10506,14893,10278,14858,9960,14484,14039,14487,14025,14499,13941,14524,13740,14574,13468,14654,13106,14743,12678,14818,12344,14867,11893,14889,11509,14893,11180,14881,10751,14852,10428,14812,10128,14765,9754,14712,9466,14764,13480,14764,13475,14766,13440,14766,13347,14769,13070,14786,12713,14816,12387,14844,11957,14860,11549,14868,11215,14855,10751,14825,10403,14782,10044,14729,9651,14666,9352,14599,9029,14967,12835,14966,12831,14963,12804,14954,12723,14936,12564,14917,12347,14900,11958,14886,11569,14878,11247,14859,10765,14828,10401,14784,10011,14727,9600,14660,9289,14586,8893,14508,8533,15111,12234,15110,12234,15104,12216,15092,12156,15067,12010,15028,11776,14981,11500,14942,11205,14902,10752,14861,10393,14812,9991,14752,9570,14682,9252,14603,8808,14519,8445,14431,8145,15209,11449,15208,11451,15202,11451,15190,11438,15163,11384,15117,11274,15055,10979,14994,10648,14932,10343,14871,9936,14803,9532,14729,9218,14645,8742,14556,8381,14461,8020,14365,7603,15273,10603,15272,10607,15267,10619,15256,10631,15231,10614,15182,10535,15118,10389,15042,10167,14963,9787,14883,9447,14800,9115,14710,8665,14615,8318,14514,7911,14411,7507,14279,7198,15314,9675,15313,9683,15309,9712,15298,9759,15277,9797,15229,9773,15166,9668,15084,9487,14995,9274,14898,8910,14800,8539,14697,8234,14590,7790,14479,7409,14367,7067,14178,6621,15337,8619,15337,8631,15333,8677,15325,8769,15305,8871,15264,8940,15202,8909,15119,8775,15022,8565,14916,8328,14804,8009,14688,7614,14569,7287,14448,6888,14321,6483,14088,6171,15350,7402,15350,7419,15347,7480,15340,7613,15322,7804,15287,7973,15229,8057,15148,8012,15046,7846,14933,7611,14810,7357,14682,7069,14552,6656,14421,6316,14251,5948,14007,5528,15356,5942,15356,5977,15353,6119,15348,6294,15332,6551,15302,6824,15249,7044,15171,7122,15070,7050,14949,6861,14818,6611,14679,6349,14538,6067,14398,5651,14189,5311,13935,4958,15359,4123,15359,4153,15356,4296,15353,4646,15338,5160,15311,5508,15263,5829,15188,6042,15088,6094,14966,6001,14826,5796,14678,5543,14527,5287,14377,4985,14133,4586,13869,4257,15360,1563,15360,1642,15358,2076,15354,2636,15341,3350,15317,4019,15273,4429,15203,4732,15105,4911,14981,4932,14836,4818,14679,4621,14517,4386,14359,4156,14083,3795,13808,3437,15360,122,15360,137,15358,285,15355,636,15344,1274,15322,2177,15281,2765,15215,3223,15120,3451,14995,3569,14846,3567,14681,3466,14511,3305,14344,3121,14037,2800,13753,2467,15360,0,15360,1,15359,21,15355,89,15346,253,15325,479,15287,796,15225,1148,15133,1492,15008,1749,14856,1882,14685,1886,14506,1783,14324,1608,13996,1398,13702,1183]),lr=null,ja=class{constructor(e={}){let{canvas:t=Ym(),context:n=null,depth:i=!0,stencil:s=!1,alpha:a=!1,antialias:o=!1,premultipliedAlpha:h=!0,preserveDrawingBuffer:l=!1,powerPreference:d="default",failIfMajorPerformanceCaveat:f=!1,reversedDepthBuffer:_=!1,outputBufferType:v=Ti}=e,M;if(this.isWebGLRenderer=!0,n!==null){if(typeof WebGLRenderingContext<"u"&&n instanceof WebGLRenderingContext)throw new Error("THREE.WebGLRenderer: WebGL 1 is not supported since r163.");M=n.getContextAttributes().alpha}else M=a;let x=v,u=new Set([Ud,Dd,wh]),m=new Set([Ti,qi,ka,Ha,Sh,Eh]),g=new Uint32Array(4),S=new Int32Array(4),T=null,A=null,R=[],O=[],H=null;this.domElement=t,this.debug={checkShaderErrors:!0,onShaderError:null},this.autoClear=!0,this.autoClearColor=!0,this.autoClearDepth=!0,this.autoClearStencil=!0,this.sortObjects=!0,this.clippingPlanes=[],this.localClippingEnabled=!1,this.toneMapping=Xi,this.toneMappingExposure=1,this.transmissionResolutionScale=1;let U=this,q=!1;this._outputColorSpace=Mn;let se=0,te=0,Q=null,ne=-1,oe=null,he=new an,K=new an,fe=null,me=new Je(0),ze=0,Oe=t.width,ue=t.height,xe=1,Re=null,Ue=null,We=new an(0,0,Oe,ue),je=new an(0,0,Oe,ue),D=!1,I=new $r,ie=!1,X=!1,C=new ct,B=new P,$=new an,ee={background:null,fog:null,environment:null,overrideMaterial:null,isScene:!0},Te=!1;function we(){return Q===null?xe:1}let re,Me,Se,ge,Ee,Le,Ve,et,tt,ht,Xe,L,ve,j,V,Y,Z,le,J,Ne,De,be,_e,W=n;function ut(F,de){return t.getContext(F,de)}try{let F={alpha:!0,depth:i,stencil:s,antialias:o,premultipliedAlpha:h,preserveDrawingBuffer:l,powerPreference:d,failIfMajorPerformanceCaveat:f};if("setAttribute"in t&&t.setAttribute("data-engine",`three.js r${Ec}`),t.addEventListener("webglcontextlost",ln,!1),t.addEventListener("webglcontextrestored",fn,!1),t.addEventListener("webglcontextcreationerror",qe,!1),W===null){let de="webgl2";if(W=ut(de,F),W===null)throw ut(de)?new Error("Error creating WebGL context with your selected attributes."):new Error("Error creating WebGL context.")}}catch(F){throw bt("WebGLRenderer: "+F.message),F}function Ft(){re=new p1(W),re.init(),De=new Fv(W,re),Me=new c1(W,re,e,De),Se=new Uv(W,re),Me.reversedDepthBuffer&&_&&Se.buffers.depth.setReversed(!0),ge=new g1(W),Ee=new Sv,Le=new Nv(W,re,Se,Ee,Me,De,ge),Ve=new d1(U),et=new r1(W),be=new o1(W,et),tt=new f1(W,et,ge,be),ht=new _1(W,tt,et,be,ge),le=new v1(W,Me,Le),V=new h1(Ee),Xe=new bv(U,Ve,re,Me,be,V),L=new Bv(U,Ee),ve=new Tv,j=new Pv(re),Z=new a1(U,Ve,Se,ht,M,h),Y=new Dv(U,ht,Me),_e=new zv(W,ge,Me,Se),J=new l1(W,re,ge),Ne=new m1(W,re,ge),ge.programs=Xe.programs,U.capabilities=Me,U.extensions=re,U.properties=Ee,U.renderLists=ve,U.shadowMap=Y,U.state=Se,U.info=ge}Ft(),x!==Ti&&(H=new y1(x,t.width,t.height,i,s));let It=new Dp(U,W);function ln(F){F.preventDefault(),fp("WebGLRenderer: Context Lost."),q=!0}function fn(){fp("WebGLRenderer: Context Restored."),q=!1;let F=ge.autoReset,de=Y.enabled,Ae=Y.autoUpdate,Pe=Y.needsUpdate,Ce=Y.type;Ft(),ge.autoReset=F,Y.enabled=de,Y.autoUpdate=Ae,Y.needsUpdate=Pe,Y.type=Ce}function qe(F){bt("WebGLRenderer: A WebGL context could not be created. Reason: ",F.statusMessage)}function $e(F){let de=F.target;de.removeEventListener("dispose",$e),function(Ae){(function(Pe){let Ce=Ee.get(Pe).programs;Ce!==void 0&&(Ce.forEach(function(ke){Xe.releaseProgram(ke)}),Pe.isShaderMaterial&&Xe.releaseShaderCache(Pe))})(Ae),Ee.remove(Ae)}(de)}function pe(F,de,Ae){F.transparent===!0&&F.side===ci&&F.forceSinglePass===!1?(F.side=pi,F.needsUpdate=!0,Kt(F,de,Ae),F.side=Oa,F.needsUpdate=!0,Kt(F,de,Ae),F.side=ci):Kt(F,de,Ae)}this.xr=It,this.getContext=function(){return W},this.getContextAttributes=function(){return W.getContextAttributes()},this.forceContextLoss=function(){let F=re.get("WEBGL_lose_context");F&&F.loseContext()},this.forceContextRestore=function(){let F=re.get("WEBGL_lose_context");F&&F.restoreContext()},this.getPixelRatio=function(){return xe},this.setPixelRatio=function(F){F!==void 0&&(xe=F,this.setSize(Oe,ue,!1))},this.getSize=function(F){return F.set(Oe,ue)},this.setSize=function(F,de,Ae=!0){It.isPresenting?_t("WebGLRenderer: Can't change size while VR device is presenting."):(Oe=F,ue=de,t.width=Math.floor(F*xe),t.height=Math.floor(de*xe),Ae===!0&&(t.style.width=F+"px",t.style.height=de+"px"),H!==null&&H.setSize(t.width,t.height),this.setViewport(0,0,F,de))},this.getDrawingBufferSize=function(F){return F.set(Oe*xe,ue*xe).floor()},this.setDrawingBufferSize=function(F,de,Ae){Oe=F,ue=de,xe=Ae,t.width=Math.floor(F*Ae),t.height=Math.floor(de*Ae),this.setViewport(0,0,F,de)},this.setEffects=function(F){if(x!==Ti){if(F){for(let de=0;de<F.length;de++)if(F[de].isOutputPass===!0){console.warn("THREE.WebGLRenderer: OutputPass is not needed in setEffects(). Tone mapping and color space conversion are applied automatically.");break}}H.setEffects(F||[])}else console.error("THREE.WebGLRenderer: setEffects() requires outputBufferType set to HalfFloatType or FloatType.")},this.getCurrentViewport=function(F){return F.copy(he)},this.getViewport=function(F){return F.copy(We)},this.setViewport=function(F,de,Ae,Pe){F.isVector4?We.set(F.x,F.y,F.z,F.w):We.set(F,de,Ae,Pe),Se.viewport(he.copy(We).multiplyScalar(xe).round())},this.getScissor=function(F){return F.copy(je)},this.setScissor=function(F,de,Ae,Pe){F.isVector4?je.set(F.x,F.y,F.z,F.w):je.set(F,de,Ae,Pe),Se.scissor(K.copy(je).multiplyScalar(xe).round())},this.getScissorTest=function(){return D},this.setScissorTest=function(F){Se.setScissorTest(D=F)},this.setOpaqueSort=function(F){Re=F},this.setTransparentSort=function(F){Ue=F},this.getClearColor=function(F){return F.copy(Z.getClearColor())},this.setClearColor=function(){Z.setClearColor(...arguments)},this.getClearAlpha=function(){return Z.getClearAlpha()},this.setClearAlpha=function(){Z.setClearAlpha(...arguments)},this.clear=function(F=!0,de=!0,Ae=!0){let Pe=0;if(F){let Ce=!1;if(Q!==null){let ke=Q.texture.format;Ce=u.has(ke)}if(Ce){let ke=Q.texture.type,Ke=m.has(ke),nt=Z.getClearColor(),rt=Z.getClearAlpha(),ft=nt.r,At=nt.g,Lt=nt.b;Ke?(g[0]=ft,g[1]=At,g[2]=Lt,g[3]=rt,W.clearBufferuiv(W.COLOR,0,g)):(S[0]=ft,S[1]=At,S[2]=Lt,S[3]=rt,W.clearBufferiv(W.COLOR,0,S))}else Pe|=W.COLOR_BUFFER_BIT}de&&(Pe|=W.DEPTH_BUFFER_BIT),Ae&&(Pe|=W.STENCIL_BUFFER_BIT,this.state.buffers.stencil.setMask(4294967295)),Pe!==0&&W.clear(Pe)},this.clearColor=function(){this.clear(!0,!1,!1)},this.clearDepth=function(){this.clear(!1,!0,!1)},this.clearStencil=function(){this.clear(!1,!1,!0)},this.dispose=function(){t.removeEventListener("webglcontextlost",ln,!1),t.removeEventListener("webglcontextrestored",fn,!1),t.removeEventListener("webglcontextcreationerror",qe,!1),Z.dispose(),ve.dispose(),j.dispose(),Ee.dispose(),Ve.dispose(),ht.dispose(),be.dispose(),_e.dispose(),Xe.dispose(),It.dispose(),It.removeEventListener("sessionstart",at),It.removeEventListener("sessionend",xt),Ie.stop()},this.renderBufferDirect=function(F,de,Ae,Pe,Ce,ke){de===null&&(de=ee);let Ke=Ce.isMesh&&Ce.matrixWorld.determinant()<0,nt=function(Bt,nn,cn,mt,St){nn.isScene!==!0&&(nn=ee),Le.resetTextureUnits();let Qt=nn.fog,Zt=mt.isMeshStandardMaterial||mt.isMeshLambertMaterial||mt.isMeshPhongMaterial?nn.environment:null,Bi=Q===null?U.outputColorSpace:Q.isXRRenderTarget===!0?Q.texture.colorSpace:Es,us=mt.isMeshStandardMaterial||mt.isMeshLambertMaterial&&!mt.envMap||mt.isMeshPhongMaterial&&!mt.envMap,mn=Ve.get(mt.envMap||Zt,us),Zi=mt.vertexColors===!0&&!!cn.attributes.color&&cn.attributes.color.itemSize===4,Ai=!!cn.attributes.tangent&&(!!mt.normalMap||mt.anisotropy>0),Vs=!!cn.morphAttributes.position,_n=!!cn.morphAttributes.normal,Za=!!cn.morphAttributes.color,Ws=Xi;mt.toneMapped&&(Q!==null&&Q.isXRRenderTarget!==!0||(Ws=U.toneMapping));let hr=cn.morphAttributes.position||cn.morphAttributes.normal||cn.morphAttributes.color,Fr=hr!==void 0?hr.length:0,yt=Ee.get(mt),hi=A.state.lights;if(ie===!0&&(X===!0||Bt!==oe)){let ei=Bt===oe&&mt.id===ne;V.setState(mt,Bt,ei)}let Xn=!1;mt.version===yt.__version?yt.needsLights&&yt.lightsStateVersion!==hi.state.version||yt.outputColorSpace!==Bi||St.isBatchedMesh&&yt.batching===!1?Xn=!0:St.isBatchedMesh||yt.batching!==!0?St.isBatchedMesh&&yt.batchingColor===!0&&St.colorTexture===null||St.isBatchedMesh&&yt.batchingColor===!1&&St.colorTexture!==null||St.isInstancedMesh&&yt.instancing===!1?Xn=!0:St.isInstancedMesh||yt.instancing!==!0?St.isSkinnedMesh&&yt.skinning===!1?Xn=!0:St.isSkinnedMesh||yt.skinning!==!0?St.isInstancedMesh&&yt.instancingColor===!0&&St.instanceColor===null||St.isInstancedMesh&&yt.instancingColor===!1&&St.instanceColor!==null||St.isInstancedMesh&&yt.instancingMorph===!0&&St.morphTexture===null||St.isInstancedMesh&&yt.instancingMorph===!1&&St.morphTexture!==null||yt.envMap!==mn||mt.fog===!0&&yt.fog!==Qt?Xn=!0:yt.numClippingPlanes===void 0||yt.numClippingPlanes===V.numPlanes&&yt.numIntersection===V.numIntersection?(yt.vertexAlphas!==Zi||yt.vertexTangents!==Ai||yt.morphTargets!==Vs||yt.morphNormals!==_n||yt.morphColors!==Za||yt.toneMapping!==Ws||yt.morphTargetsCount!==Fr)&&(Xn=!0):Xn=!0:Xn=!0:Xn=!0:Xn=!0:(Xn=!0,yt.__version=mt.version);let ui=yt.currentProgram;Xn===!0&&(ui=Kt(mt,nn,St));let Ja=!1,zi=!1,js=!1,hn=ui.getUniforms(),un=yt.uniforms;if(Se.useProgram(ui.program)&&(Ja=!0,zi=!0,js=!0),mt.id!==ne&&(ne=mt.id,zi=!0),Ja||oe!==Bt){Se.buffers.depth.getReversed()&&Bt.reversedDepth!==!0&&(Bt._reversedDepth=!0,Bt.updateProjectionMatrix()),hn.setValue(W,"projectionMatrix",Bt.projectionMatrix),hn.setValue(W,"viewMatrix",Bt.matrixWorldInverse);let ei=hn.map.cameraPosition;ei!==void 0&&ei.setValue(W,B.setFromMatrixPosition(Bt.matrixWorld)),Me.logarithmicDepthBuffer&&hn.setValue(W,"logDepthBufFC",2/(Math.log(Bt.far+1)/Math.LN2)),(mt.isMeshPhongMaterial||mt.isMeshToonMaterial||mt.isMeshLambertMaterial||mt.isMeshBasicMaterial||mt.isMeshStandardMaterial||mt.isShaderMaterial)&&hn.setValue(W,"isOrthographic",Bt.isOrthographicCamera===!0),oe!==Bt&&(oe=Bt,zi=!0,js=!0)}if(yt.needsLights&&(hi.state.directionalShadowMap.length>0&&hn.setValue(W,"directionalShadowMap",hi.state.directionalShadowMap,Le),hi.state.spotShadowMap.length>0&&hn.setValue(W,"spotShadowMap",hi.state.spotShadowMap,Le),hi.state.pointShadowMap.length>0&&hn.setValue(W,"pointShadowMap",hi.state.pointShadowMap,Le)),St.isSkinnedMesh){hn.setOptional(W,St,"bindMatrix"),hn.setOptional(W,St,"bindMatrixInverse");let ei=St.skeleton;ei&&(ei.boneTexture===null&&ei.computeBoneTexture(),hn.setValue(W,"boneTexture",ei.boneTexture,Le))}St.isBatchedMesh&&(hn.setOptional(W,St,"batchingTexture"),hn.setValue(W,"batchingTexture",St._matricesTexture,Le),hn.setOptional(W,St,"batchingIdTexture"),hn.setValue(W,"batchingIdTexture",St._indirectTexture,Le),hn.setOptional(W,St,"batchingColorTexture"),St._colorsTexture!==null&&hn.setValue(W,"batchingColorTexture",St._colorsTexture,Le));let Ri=cn.morphAttributes;Ri.position===void 0&&Ri.normal===void 0&&Ri.color===void 0||le.update(St,cn,ui),(zi||yt.receiveShadow!==St.receiveShadow)&&(yt.receiveShadow=St.receiveShadow,hn.setValue(W,"receiveShadow",St.receiveShadow)),(mt.isMeshStandardMaterial||mt.isMeshLambertMaterial||mt.isMeshPhongMaterial)&&mt.envMap===null&&nn.environment!==null&&(un.envMapIntensity.value=nn.environmentIntensity),un.dfgLUT!==void 0&&(un.dfgLUT.value=(lr===null&&(lr=new Ho(kv,16,16,Ga,Oi),lr.name="DFG_LUT",lr.minFilter=Bn,lr.magFilter=Bn,lr.wrapS=Kr,lr.wrapT=Kr,lr.generateMipmaps=!1,lr.needsUpdate=!0),lr)),zi&&(hn.setValue(W,"toneMappingExposure",U.toneMappingExposure),yt.needsLights&&(mi=js,(qn=un).ambientLightColor.needsUpdate=mi,qn.lightProbe.needsUpdate=mi,qn.directionalLights.needsUpdate=mi,qn.directionalLightShadows.needsUpdate=mi,qn.pointLights.needsUpdate=mi,qn.pointLightShadows.needsUpdate=mi,qn.spotLights.needsUpdate=mi,qn.spotLightShadows.needsUpdate=mi,qn.rectAreaLights.needsUpdate=mi,qn.hemisphereLights.needsUpdate=mi),Qt&&mt.fog===!0&&L.refreshFogUniforms(un,Qt),L.refreshMaterialUniforms(un,mt,xe,ue,A.state.transmissionRenderTarget[Bt.id]),Wa.upload(W,w(yt),un,Le));var qn,mi;if(mt.isShaderMaterial&&mt.uniformsNeedUpdate===!0&&(Wa.upload(W,w(yt),un,Le),mt.uniformsNeedUpdate=!1),mt.isSpriteMaterial&&hn.setValue(W,"center",St.center),hn.setValue(W,"modelViewMatrix",St.modelViewMatrix),hn.setValue(W,"normalMatrix",St.normalMatrix),hn.setValue(W,"modelMatrix",St.matrixWorld),mt.isShaderMaterial||mt.isRawShaderMaterial){let ei=mt.uniformsGroups;for(let ds=0,Nn=ei.length;ds<Nn;ds++){let Ka=ei[ds];_e.update(Ka,ui),_e.bind(Ka,ui)}}return ui}(F,de,Ae,Pe,Ce);Se.setMaterial(Pe,Ke);let rt=Ae.index,ft=1;if(Pe.wireframe===!0){if(rt=tt.getWireframeAttribute(Ae),rt===void 0)return;ft=2}let At=Ae.drawRange,Lt=Ae.attributes.position,pt=At.start*ft,Gt=(At.start+At.count)*ft;ke!==null&&(pt=Math.max(pt,ke.start*ft),Gt=Math.min(Gt,(ke.start+ke.count)*ft)),rt!==null?(pt=Math.max(pt,0),Gt=Math.min(Gt,rt.count)):Lt!=null&&(pt=Math.max(pt,0),Gt=Math.min(Gt,Lt.count));let vn=Gt-pt;if(vn<0||vn===1/0)return;let Ot;be.setup(Ce,Pe,nt,Ae,rt);let Ct=J;if(rt!==null&&(Ot=et.get(rt),Ct=Ne,Ct.setIndex(Ot)),Ce.isMesh)Pe.wireframe===!0?(Se.setLineWidth(Pe.wireframeLinewidth*we()),Ct.setMode(W.LINES)):Ct.setMode(W.TRIANGLES);else if(Ce.isLine){let Bt=Pe.linewidth;Bt===void 0&&(Bt=1),Se.setLineWidth(Bt*we()),Ce.isLineSegments?Ct.setMode(W.LINES):Ce.isLineLoop?Ct.setMode(W.LINE_LOOP):Ct.setMode(W.LINE_STRIP)}else Ce.isPoints?Ct.setMode(W.POINTS):Ce.isSprite&&Ct.setMode(W.TRIANGLES);if(Ce.isBatchedMesh)if(Ce._multiDrawInstances!==null)Fo("WebGLRenderer: renderMultiDrawInstances has been deprecated and will be removed in r184. Append to renderMultiDraw arguments and use indirection."),Ct.renderMultiDrawInstances(Ce._multiDrawStarts,Ce._multiDrawCounts,Ce._multiDrawCount,Ce._multiDrawInstances);else if(re.get("WEBGL_multi_draw"))Ct.renderMultiDraw(Ce._multiDrawStarts,Ce._multiDrawCounts,Ce._multiDrawCount);else{let Bt=Ce._multiDrawStarts,nn=Ce._multiDrawCounts,cn=Ce._multiDrawCount,mt=rt?et.get(rt).bytesPerElement:1,St=Ee.get(Pe).currentProgram.getUniforms();for(let Qt=0;Qt<cn;Qt++)St.setValue(W,"_gl_DrawID",Qt),Ct.render(Bt[Qt]/mt,nn[Qt])}else if(Ce.isInstancedMesh)Ct.renderInstances(pt,vn,Ce.count);else if(Ae.isInstancedBufferGeometry){let Bt=Ae._maxInstanceCount!==void 0?Ae._maxInstanceCount:1/0,nn=Math.min(Ae.instanceCount,Bt);Ct.renderInstances(pt,vn,nn)}else Ct.render(pt,vn)},this.compile=function(F,de,Ae=null){Ae===null&&(Ae=F),A=j.get(Ae),A.init(de),O.push(A),Ae.traverseVisible(function(Ce){Ce.isLight&&Ce.layers.test(de.layers)&&(A.pushLight(Ce),Ce.castShadow&&A.pushShadow(Ce))}),F!==Ae&&F.traverseVisible(function(Ce){Ce.isLight&&Ce.layers.test(de.layers)&&(A.pushLight(Ce),Ce.castShadow&&A.pushShadow(Ce))}),A.setupLights();let Pe=new Set;return F.traverse(function(Ce){if(!(Ce.isMesh||Ce.isPoints||Ce.isLine||Ce.isSprite))return;let ke=Ce.material;if(ke)if(Array.isArray(ke))for(let Ke=0;Ke<ke.length;Ke++){let nt=ke[Ke];pe(nt,Ae,Ce),Pe.add(nt)}else pe(ke,Ae,Ce),Pe.add(ke)}),A=O.pop(),Pe},this.compileAsync=function(F,de,Ae=null){let Pe=this.compile(F,de,Ae);return new Promise(Ce=>{function ke(){Pe.forEach(function(Ke){Ee.get(Ke).currentProgram.isReady()&&Pe.delete(Ke)}),Pe.size!==0?setTimeout(ke,10):Ce(F)}re.get("KHR_parallel_shader_compile")!==null?ke():setTimeout(ke,10)})};let He=null;function at(){Ie.stop()}function xt(){Ie.start()}let Ie=new w0;function Qe(F,de,Ae,Pe){if(F.visible===!1)return;if(F.layers.test(de.layers)){if(F.isGroup)Ae=F.renderOrder;else if(F.isLOD)F.autoUpdate===!0&&F.update(de);else if(F.isLight)A.pushLight(F),F.castShadow&&A.pushShadow(F);else if(F.isSprite){if(!F.frustumCulled||I.intersectsSprite(F)){Pe&&$.setFromMatrixPosition(F.matrixWorld).applyMatrix4(C);let ke=ht.update(F),Ke=F.material;Ke.visible&&T.push(F,ke,Ke,Ae,$.z,null)}}else if((F.isMesh||F.isLine||F.isPoints)&&(!F.frustumCulled||I.intersectsObject(F))){let ke=ht.update(F),Ke=F.material;if(Pe&&(F.boundingSphere!==void 0?(F.boundingSphere===null&&F.computeBoundingSphere(),$.copy(F.boundingSphere.center)):(ke.boundingSphere===null&&ke.computeBoundingSphere(),$.copy(ke.boundingSphere.center)),$.applyMatrix4(F.matrixWorld).applyMatrix4(C)),Array.isArray(Ke)){let nt=ke.groups;for(let rt=0,ft=nt.length;rt<ft;rt++){let At=nt[rt],Lt=Ke[At.materialIndex];Lt&&Lt.visible&&T.push(F,ke,Lt,Ae,$.z,At)}}else Ke.visible&&T.push(F,ke,Ke,Ae,$.z,null)}}let Ce=F.children;for(let ke=0,Ke=Ce.length;ke<Ke;ke++)Qe(Ce[ke],de,Ae,Pe)}function ot(F,de,Ae,Pe){let{opaque:Ce,transmissive:ke,transparent:Ke}=F;A.setupLightsView(Ae),ie===!0&&V.setGlobalState(U.clippingPlanes,Ae),Pe&&Se.viewport(he.copy(Pe)),Ce.length>0&&Rt(Ce,de,Ae),ke.length>0&&Rt(ke,de,Ae),Ke.length>0&&Rt(Ke,de,Ae),Se.buffers.depth.setTest(!0),Se.buffers.depth.setMask(!0),Se.buffers.color.setMask(!0),Se.setPolygonOffset(!1)}function qt(F,de,Ae,Pe){if((Ae.isScene===!0?Ae.overrideMaterial:null)!==null)return;if(A.state.transmissionRenderTarget[Pe.id]===void 0){let Lt=re.has("EXT_color_buffer_half_float")||re.has("EXT_color_buffer_float");A.state.transmissionRenderTarget[Pe.id]=new Vn(1,1,{generateMipmaps:!0,type:Lt?Oi:Ti,minFilter:Fs,samples:Me.samples,stencilBuffer:s,resolveDepthBuffer:!1,resolveStencilBuffer:!1,colorSpace:Xt.workingColorSpace})}let Ce=A.state.transmissionRenderTarget[Pe.id],ke=Pe.viewport||he;Ce.setSize(ke.z*U.transmissionResolutionScale,ke.w*U.transmissionResolutionScale);let Ke=U.getRenderTarget(),nt=U.getActiveCubeFace(),rt=U.getActiveMipmapLevel();U.setRenderTarget(Ce),U.getClearColor(me),ze=U.getClearAlpha(),ze<1&&U.setClearColor(16777215,.5),U.clear(),Te&&Z.render(Ae);let ft=U.toneMapping;U.toneMapping=Xi;let At=Pe.viewport;if(Pe.viewport!==void 0&&(Pe.viewport=void 0),A.setupLightsView(Pe),ie===!0&&V.setGlobalState(U.clippingPlanes,Pe),Rt(F,Ae,Pe),Le.updateMultisampleRenderTarget(Ce),Le.updateRenderTargetMipmap(Ce),re.has("WEBGL_multisampled_render_to_texture")===!1){let Lt=!1;for(let pt=0,Gt=de.length;pt<Gt;pt++){let vn=de[pt],{object:Ot,geometry:Ct,material:Bt,group:nn}=vn;if(Bt.side===ci&&Ot.layers.test(Pe.layers)){let cn=Bt.side;Bt.side=pi,Bt.needsUpdate=!0,Pt(Ot,Ae,Pe,Ct,Bt,nn),Bt.side=cn,Bt.needsUpdate=!0,Lt=!0}}Lt===!0&&(Le.updateMultisampleRenderTarget(Ce),Le.updateRenderTargetMipmap(Ce))}U.setRenderTarget(Ke,nt,rt),U.setClearColor(me,ze),At!==void 0&&(Pe.viewport=At),U.toneMapping=ft}function Rt(F,de,Ae){let Pe=de.isScene===!0?de.overrideMaterial:null;for(let Ce=0,ke=F.length;Ce<ke;Ce++){let Ke=F[Ce],{object:nt,geometry:rt,group:ft}=Ke,At=Ke.material;At.allowOverride===!0&&Pe!==null&&(At=Pe),nt.layers.test(Ae.layers)&&Pt(nt,de,Ae,rt,At,ft)}}function Pt(F,de,Ae,Pe,Ce,ke){F.onBeforeRender(U,de,Ae,Pe,Ce,ke),F.modelViewMatrix.multiplyMatrices(Ae.matrixWorldInverse,F.matrixWorld),F.normalMatrix.getNormalMatrix(F.modelViewMatrix),Ce.onBeforeRender(U,de,Ae,Pe,F,ke),Ce.transparent===!0&&Ce.side===ci&&Ce.forceSinglePass===!1?(Ce.side=pi,Ce.needsUpdate=!0,U.renderBufferDirect(Ae,de,Pe,Ce,F,ke),Ce.side=Oa,Ce.needsUpdate=!0,U.renderBufferDirect(Ae,de,Pe,Ce,F,ke),Ce.side=ci):U.renderBufferDirect(Ae,de,Pe,Ce,F,ke),F.onAfterRender(U,de,Ae,Pe,Ce,ke)}function Kt(F,de,Ae){de.isScene!==!0&&(de=ee);let Pe=Ee.get(F),Ce=A.state.lights,ke=A.state.shadowsArray,Ke=Ce.state.version,nt=Xe.getParameters(F,Ce.state,ke,de,Ae),rt=Xe.getProgramCacheKey(nt),ft=Pe.programs;Pe.environment=F.isMeshStandardMaterial||F.isMeshLambertMaterial||F.isMeshPhongMaterial?de.environment:null,Pe.fog=de.fog;let At=F.isMeshStandardMaterial||F.isMeshLambertMaterial&&!F.envMap||F.isMeshPhongMaterial&&!F.envMap;Pe.envMap=Ve.get(F.envMap||Pe.environment,At),Pe.envMapRotation=Pe.environment!==null&&F.envMap===null?de.environmentRotation:F.envMapRotation,ft===void 0&&(F.addEventListener("dispose",$e),ft=new Map,Pe.programs=ft);let Lt=ft.get(rt);if(Lt!==void 0){if(Pe.currentProgram===Lt&&Pe.lightsStateVersion===Ke)return dt(F,nt),Lt}else nt.uniforms=Xe.getUniforms(F),F.onBeforeCompile(nt,U),Lt=Xe.acquireProgram(nt,rt),ft.set(rt,Lt),Pe.uniforms=nt.uniforms;let pt=Pe.uniforms;return(F.isShaderMaterial||F.isRawShaderMaterial)&&F.clipping!==!0||(pt.clippingPlanes=V.uniform),dt(F,nt),Pe.needsLights=function(Gt){return Gt.isMeshLambertMaterial||Gt.isMeshToonMaterial||Gt.isMeshPhongMaterial||Gt.isMeshStandardMaterial||Gt.isShadowMaterial||Gt.isShaderMaterial&&Gt.lights===!0}(F),Pe.lightsStateVersion=Ke,Pe.needsLights&&(pt.ambientLightColor.value=Ce.state.ambient,pt.lightProbe.value=Ce.state.probe,pt.directionalLights.value=Ce.state.directional,pt.directionalLightShadows.value=Ce.state.directionalShadow,pt.spotLights.value=Ce.state.spot,pt.spotLightShadows.value=Ce.state.spotShadow,pt.rectAreaLights.value=Ce.state.rectArea,pt.ltc_1.value=Ce.state.rectAreaLTC1,pt.ltc_2.value=Ce.state.rectAreaLTC2,pt.pointLights.value=Ce.state.point,pt.pointLightShadows.value=Ce.state.pointShadow,pt.hemisphereLights.value=Ce.state.hemi,pt.directionalShadowMatrix.value=Ce.state.directionalShadowMatrix,pt.spotLightMatrix.value=Ce.state.spotLightMatrix,pt.spotLightMap.value=Ce.state.spotLightMap,pt.pointShadowMatrix.value=Ce.state.pointShadowMatrix),Pe.currentProgram=Lt,Pe.uniformsList=null,Lt}function w(F){if(F.uniformsList===null){let de=F.currentProgram.getUniforms();F.uniformsList=Wa.seqWithValue(de.seq,F.uniforms)}return F.uniformsList}function dt(F,de){let Ae=Ee.get(F);Ae.outputColorSpace=de.outputColorSpace,Ae.batching=de.batching,Ae.batchingColor=de.batchingColor,Ae.instancing=de.instancing,Ae.instancingColor=de.instancingColor,Ae.instancingMorph=de.instancingMorph,Ae.skinning=de.skinning,Ae.morphTargets=de.morphTargets,Ae.morphNormals=de.morphNormals,Ae.morphColors=de.morphColors,Ae.morphTargetsCount=de.morphTargetsCount,Ae.numClippingPlanes=de.numClippingPlanes,Ae.numIntersection=de.numClipIntersection,Ae.vertexAlphas=de.vertexAlphas,Ae.vertexTangents=de.vertexTangents,Ae.toneMapping=de.toneMapping}Ie.setAnimationLoop(function(F){He&&He(F)}),typeof self<"u"&&Ie.setContext(self),this.setAnimationLoop=function(F){He=F,It.setAnimationLoop(F),F===null?Ie.stop():Ie.start()},It.addEventListener("sessionstart",at),It.addEventListener("sessionend",xt),this.render=function(F,de){if(de!==void 0&&de.isCamera!==!0)return void bt("WebGLRenderer.render: camera is not an instance of THREE.Camera.");if(q===!0)return;let Ae=It.enabled===!0&&It.isPresenting===!0,Pe=H!==null&&(Q===null||Ae)&&H.begin(U,Q);if(F.matrixWorldAutoUpdate===!0&&F.updateMatrixWorld(),de.parent===null&&de.matrixWorldAutoUpdate===!0&&de.updateMatrixWorld(),It.enabled!==!0||It.isPresenting!==!0||H!==null&&H.isCompositing()!==!1||(It.cameraAutoUpdate===!0&&It.updateCamera(de),de=It.getCamera()),F.isScene===!0&&F.onBeforeRender(U,F,de,Q),A=j.get(F,O.length),A.init(de),O.push(A),C.multiplyMatrices(de.projectionMatrix,de.matrixWorldInverse),I.setFromProjectionMatrix(C,Lr,de.reversedDepth),X=this.localClippingEnabled,ie=V.init(this.clippingPlanes,X),T=ve.get(F,R.length),T.init(),R.push(T),It.enabled===!0&&It.isPresenting===!0){let ke=U.xr.getDepthSensingMesh();ke!==null&&Qe(ke,de,-1/0,U.sortObjects)}Qe(F,de,0,U.sortObjects),T.finish(),U.sortObjects===!0&&T.sort(Re,Ue),Te=It.enabled===!1||It.isPresenting===!1||It.hasDepthSensing()===!1,Te&&Z.addToRenderList(T,F),this.info.render.frame++,ie===!0&&V.beginShadows();let Ce=A.state.shadowsArray;if(Y.render(Ce,F,de),ie===!0&&V.endShadows(),this.info.autoReset===!0&&this.info.reset(),(Pe&&H.hasRenderPass())===!1){let ke=T.opaque,Ke=T.transmissive;if(A.setupLights(),de.isArrayCamera){let nt=de.cameras;if(Ke.length>0)for(let rt=0,ft=nt.length;rt<ft;rt++)qt(ke,Ke,F,nt[rt]);Te&&Z.render(F);for(let rt=0,ft=nt.length;rt<ft;rt++){let At=nt[rt];ot(T,F,At,At.viewport)}}else Ke.length>0&&qt(ke,Ke,F,de),Te&&Z.render(F),ot(T,F,de)}Q!==null&&te===0&&(Le.updateMultisampleRenderTarget(Q),Le.updateRenderTargetMipmap(Q)),Pe&&H.end(U),F.isScene===!0&&F.onAfterRender(U,F,de),be.resetDefaultState(),ne=-1,oe=null,O.pop(),O.length>0?(A=O[O.length-1],ie===!0&&V.setGlobalState(U.clippingPlanes,A.state.camera)):A=null,R.pop(),T=R.length>0?R[R.length-1]:null},this.getActiveCubeFace=function(){return se},this.getActiveMipmapLevel=function(){return te},this.getRenderTarget=function(){return Q},this.setRenderTargetTextures=function(F,de,Ae){let Pe=Ee.get(F);Pe.__autoAllocateDepthBuffer=F.resolveDepthBuffer===!1,Pe.__autoAllocateDepthBuffer===!1&&(Pe.__useRenderToTexture=!1),Ee.get(F.texture).__webglTexture=de,Ee.get(F.depthTexture).__webglTexture=Pe.__autoAllocateDepthBuffer?void 0:Ae,Pe.__hasExternalTextures=!0},this.setRenderTargetFramebuffer=function(F,de){let Ae=Ee.get(F);Ae.__webglFramebuffer=de,Ae.__useDefaultFramebuffer=de===void 0};let Et=W.createFramebuffer();this.setRenderTarget=function(F,de=0,Ae=0){Q=F,se=de,te=Ae;let Pe=null,Ce=!1,ke=!1;if(F){let Ke=Ee.get(F);if(Ke.__useDefaultFramebuffer!==void 0)return Se.bindFramebuffer(W.FRAMEBUFFER,Ke.__webglFramebuffer),he.copy(F.viewport),K.copy(F.scissor),fe=F.scissorTest,Se.viewport(he),Se.scissor(K),Se.setScissorTest(fe),void(ne=-1);if(Ke.__webglFramebuffer===void 0)Le.setupRenderTarget(F);else if(Ke.__hasExternalTextures)Le.rebindTextures(F,Ee.get(F.texture).__webglTexture,Ee.get(F.depthTexture).__webglTexture);else if(F.depthBuffer){let ft=F.depthTexture;if(Ke.__boundDepthTexture!==ft){if(ft!==null&&Ee.has(ft)&&(F.width!==ft.image.width||F.height!==ft.image.height))throw new Error("WebGLRenderTarget: Attached DepthTexture is initialized to the incorrect size.");Le.setupDepthRenderbuffer(F)}}let nt=F.texture;(nt.isData3DTexture||nt.isDataArrayTexture||nt.isCompressedArrayTexture)&&(ke=!0);let rt=Ee.get(F).__webglFramebuffer;F.isWebGLCubeRenderTarget?(Pe=Array.isArray(rt[de])?rt[de][Ae]:rt[de],Ce=!0):Pe=F.samples>0&&Le.useMultisampledRTT(F)===!1?Ee.get(F).__webglMultisampledFramebuffer:Array.isArray(rt)?rt[Ae]:rt,he.copy(F.viewport),K.copy(F.scissor),fe=F.scissorTest}else he.copy(We).multiplyScalar(xe).floor(),K.copy(je).multiplyScalar(xe).floor(),fe=D;if(Ae!==0&&(Pe=Et),Se.bindFramebuffer(W.FRAMEBUFFER,Pe)&&Se.drawBuffers(F,Pe),Se.viewport(he),Se.scissor(K),Se.setScissorTest(fe),Ce){let Ke=Ee.get(F.texture);W.framebufferTexture2D(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_CUBE_MAP_POSITIVE_X+de,Ke.__webglTexture,Ae)}else if(ke){let Ke=de;for(let nt=0;nt<F.textures.length;nt++){let rt=Ee.get(F.textures[nt]);W.framebufferTextureLayer(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0+nt,rt.__webglTexture,Ae,Ke)}}else if(F!==null&&Ae!==0){let Ke=Ee.get(F.texture);W.framebufferTexture2D(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,Ke.__webglTexture,Ae)}ne=-1},this.readRenderTargetPixels=function(F,de,Ae,Pe,Ce,ke,Ke,nt=0){if(!F||!F.isWebGLRenderTarget)return void bt("WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let rt=Ee.get(F).__webglFramebuffer;if(F.isWebGLCubeRenderTarget&&Ke!==void 0&&(rt=rt[Ke]),rt){Se.bindFramebuffer(W.FRAMEBUFFER,rt);try{let ft=F.textures[nt],At=ft.format,Lt=ft.type;if(F.textures.length>1&&W.readBuffer(W.COLOR_ATTACHMENT0+nt),!Me.textureFormatReadable(At))return void bt("WebGLRenderer.readRenderTargetPixels: renderTarget is not in RGBA or implementation defined format.");if(!Me.textureTypeReadable(Lt))return void bt("WebGLRenderer.readRenderTargetPixels: renderTarget is not in UnsignedByteType or implementation defined type.");de>=0&&de<=F.width-Pe&&Ae>=0&&Ae<=F.height-Ce&&W.readPixels(de,Ae,Pe,Ce,De.convert(At),De.convert(Lt),ke)}finally{let ft=Q!==null?Ee.get(Q).__webglFramebuffer:null;Se.bindFramebuffer(W.FRAMEBUFFER,ft)}}},this.readRenderTargetPixelsAsync=async function(F,de,Ae,Pe,Ce,ke,Ke,nt=0){if(!F||!F.isWebGLRenderTarget)throw new Error("THREE.WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let rt=Ee.get(F).__webglFramebuffer;if(F.isWebGLCubeRenderTarget&&Ke!==void 0&&(rt=rt[Ke]),rt){if(de>=0&&de<=F.width-Pe&&Ae>=0&&Ae<=F.height-Ce){Se.bindFramebuffer(W.FRAMEBUFFER,rt);let ft=F.textures[nt],At=ft.format,Lt=ft.type;if(F.textures.length>1&&W.readBuffer(W.COLOR_ATTACHMENT0+nt),!Me.textureFormatReadable(At))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in RGBA or implementation defined format.");if(!Me.textureTypeReadable(Lt))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in UnsignedByteType or implementation defined type.");let pt=W.createBuffer();W.bindBuffer(W.PIXEL_PACK_BUFFER,pt),W.bufferData(W.PIXEL_PACK_BUFFER,ke.byteLength,W.STREAM_READ),W.readPixels(de,Ae,Pe,Ce,De.convert(At),De.convert(Lt),0);let Gt=Q!==null?Ee.get(Q).__webglFramebuffer:null;Se.bindFramebuffer(W.FRAMEBUFFER,Gt);let vn=W.fenceSync(W.SYNC_GPU_COMMANDS_COMPLETE,0);return W.flush(),await Jm(W,vn,4),W.bindBuffer(W.PIXEL_PACK_BUFFER,pt),W.getBufferSubData(W.PIXEL_PACK_BUFFER,0,ke),W.deleteBuffer(pt),W.deleteSync(vn),ke}throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: requested read bounds are out of range.")}},this.copyFramebufferToTexture=function(F,de=null,Ae=0){let Pe=Math.pow(2,-Ae),Ce=Math.floor(F.image.width*Pe),ke=Math.floor(F.image.height*Pe),Ke=de!==null?de.x:0,nt=de!==null?de.y:0;Le.setTexture2D(F,0),W.copyTexSubImage2D(W.TEXTURE_2D,Ae,0,0,Ke,nt,Ce,ke),Se.unbindTexture()};let bn=W.createFramebuffer(),wi=W.createFramebuffer();this.copyTextureToTexture=function(F,de,Ae=null,Pe=null,Ce=0,ke=0){let Ke,nt,rt,ft,At,Lt,pt,Gt,vn,Ot=F.isCompressedTexture?F.mipmaps[ke]:F.image;if(Ae!==null)Ke=Ae.max.x-Ae.min.x,nt=Ae.max.y-Ae.min.y,rt=Ae.isBox3?Ae.max.z-Ae.min.z:1,ft=Ae.min.x,At=Ae.min.y,Lt=Ae.isBox3?Ae.min.z:0;else{let mn=Math.pow(2,-Ce);Ke=Math.floor(Ot.width*mn),nt=Math.floor(Ot.height*mn),rt=F.isDataArrayTexture?Ot.depth:F.isData3DTexture?Math.floor(Ot.depth*mn):1,ft=0,At=0,Lt=0}Pe!==null?(pt=Pe.x,Gt=Pe.y,vn=Pe.z):(pt=0,Gt=0,vn=0);let Ct=De.convert(de.format),Bt=De.convert(de.type),nn;de.isData3DTexture?(Le.setTexture3D(de,0),nn=W.TEXTURE_3D):de.isDataArrayTexture||de.isCompressedArrayTexture?(Le.setTexture2DArray(de,0),nn=W.TEXTURE_2D_ARRAY):(Le.setTexture2D(de,0),nn=W.TEXTURE_2D),W.pixelStorei(W.UNPACK_FLIP_Y_WEBGL,de.flipY),W.pixelStorei(W.UNPACK_PREMULTIPLY_ALPHA_WEBGL,de.premultiplyAlpha),W.pixelStorei(W.UNPACK_ALIGNMENT,de.unpackAlignment);let cn=W.getParameter(W.UNPACK_ROW_LENGTH),mt=W.getParameter(W.UNPACK_IMAGE_HEIGHT),St=W.getParameter(W.UNPACK_SKIP_PIXELS),Qt=W.getParameter(W.UNPACK_SKIP_ROWS),Zt=W.getParameter(W.UNPACK_SKIP_IMAGES);W.pixelStorei(W.UNPACK_ROW_LENGTH,Ot.width),W.pixelStorei(W.UNPACK_IMAGE_HEIGHT,Ot.height),W.pixelStorei(W.UNPACK_SKIP_PIXELS,ft),W.pixelStorei(W.UNPACK_SKIP_ROWS,At),W.pixelStorei(W.UNPACK_SKIP_IMAGES,Lt);let Bi=F.isDataArrayTexture||F.isData3DTexture,us=de.isDataArrayTexture||de.isData3DTexture;if(F.isDepthTexture){let mn=Ee.get(F),Zi=Ee.get(de),Ai=Ee.get(mn.__renderTarget),Vs=Ee.get(Zi.__renderTarget);Se.bindFramebuffer(W.READ_FRAMEBUFFER,Ai.__webglFramebuffer),Se.bindFramebuffer(W.DRAW_FRAMEBUFFER,Vs.__webglFramebuffer);for(let _n=0;_n<rt;_n++)Bi&&(W.framebufferTextureLayer(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,Ee.get(F).__webglTexture,Ce,Lt+_n),W.framebufferTextureLayer(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,Ee.get(de).__webglTexture,ke,vn+_n)),W.blitFramebuffer(ft,At,Ke,nt,pt,Gt,Ke,nt,W.DEPTH_BUFFER_BIT,W.NEAREST);Se.bindFramebuffer(W.READ_FRAMEBUFFER,null),Se.bindFramebuffer(W.DRAW_FRAMEBUFFER,null)}else if(Ce!==0||F.isRenderTargetTexture||Ee.has(F)){let mn=Ee.get(F),Zi=Ee.get(de);Se.bindFramebuffer(W.READ_FRAMEBUFFER,bn),Se.bindFramebuffer(W.DRAW_FRAMEBUFFER,wi);for(let Ai=0;Ai<rt;Ai++)Bi?W.framebufferTextureLayer(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,mn.__webglTexture,Ce,Lt+Ai):W.framebufferTexture2D(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,mn.__webglTexture,Ce),us?W.framebufferTextureLayer(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,Zi.__webglTexture,ke,vn+Ai):W.framebufferTexture2D(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,Zi.__webglTexture,ke),Ce!==0?W.blitFramebuffer(ft,At,Ke,nt,pt,Gt,Ke,nt,W.COLOR_BUFFER_BIT,W.NEAREST):us?W.copyTexSubImage3D(nn,ke,pt,Gt,vn+Ai,ft,At,Ke,nt):W.copyTexSubImage2D(nn,ke,pt,Gt,ft,At,Ke,nt);Se.bindFramebuffer(W.READ_FRAMEBUFFER,null),Se.bindFramebuffer(W.DRAW_FRAMEBUFFER,null)}else us?F.isDataTexture||F.isData3DTexture?W.texSubImage3D(nn,ke,pt,Gt,vn,Ke,nt,rt,Ct,Bt,Ot.data):de.isCompressedArrayTexture?W.compressedTexSubImage3D(nn,ke,pt,Gt,vn,Ke,nt,rt,Ct,Ot.data):W.texSubImage3D(nn,ke,pt,Gt,vn,Ke,nt,rt,Ct,Bt,Ot):F.isDataTexture?W.texSubImage2D(W.TEXTURE_2D,ke,pt,Gt,Ke,nt,Ct,Bt,Ot.data):F.isCompressedTexture?W.compressedTexSubImage2D(W.TEXTURE_2D,ke,pt,Gt,Ot.width,Ot.height,Ct,Ot.data):W.texSubImage2D(W.TEXTURE_2D,ke,pt,Gt,Ke,nt,Ct,Bt,Ot);W.pixelStorei(W.UNPACK_ROW_LENGTH,cn),W.pixelStorei(W.UNPACK_IMAGE_HEIGHT,mt),W.pixelStorei(W.UNPACK_SKIP_PIXELS,St),W.pixelStorei(W.UNPACK_SKIP_ROWS,Qt),W.pixelStorei(W.UNPACK_SKIP_IMAGES,Zt),ke===0&&de.generateMipmaps&&W.generateMipmap(nn),Se.unbindTexture()},this.initRenderTarget=function(F){Ee.get(F).__webglFramebuffer===void 0&&Le.setupRenderTarget(F)},this.initTexture=function(F){F.isCubeTexture?Le.setTextureCube(F,0):F.isData3DTexture?Le.setTexture3D(F,0):F.isDataArrayTexture||F.isCompressedArrayTexture?Le.setTexture2DArray(F,0):Le.setTexture2D(F,0),Se.unbindTexture()},this.resetState=function(){se=0,te=0,Q=null,Se.reset(),be.reset()},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}get coordinateSystem(){return Lr}get outputColorSpace(){return this._outputColorSpace}set outputColorSpace(e){this._outputColorSpace=e;let t=this.getContext();t.drawingBufferColorSpace=Xt._getDrawingBufferColorSpace(e),t.unpackColorSpace=Xt._getUnpackColorSpace()}};var I0={type:"change"},Np={type:"start"},D0={type:"end"},kh=new sr,L0=new Gn,Hv=Math.cos(70*lt.DEG2RAD),Un=new P,fi=2*Math.PI,rn={NONE:-1,ROTATE:0,DOLLY:1,PAN:2,TOUCH_ROTATE:3,TOUCH_PAN:4,TOUCH_DOLLY_PAN:5,TOUCH_DOLLY_ROTATE:6},Up=1e-6,qa=class extends al{constructor(e,t=null){super(e,t),this.state=rn.NONE,this.target=new P,this.cursor=new P,this.minDistance=0,this.maxDistance=1/0,this.minZoom=0,this.maxZoom=1/0,this.minTargetRadius=0,this.maxTargetRadius=1/0,this.minPolarAngle=0,this.maxPolarAngle=Math.PI,this.minAzimuthAngle=-1/0,this.maxAzimuthAngle=1/0,this.enableDamping=!1,this.dampingFactor=.05,this.enableZoom=!0,this.zoomSpeed=1,this.enableRotate=!0,this.rotateSpeed=1,this.keyRotateSpeed=1,this.enablePan=!0,this.panSpeed=1,this.screenSpacePanning=!0,this.keyPanSpeed=7,this.zoomToCursor=!1,this.autoRotate=!1,this.autoRotateSpeed=2,this.keys={LEFT:"ArrowLeft",UP:"ArrowUp",RIGHT:"ArrowRight",BOTTOM:"ArrowDown"},this.mouseButtons={LEFT:as.ROTATE,MIDDLE:as.DOLLY,RIGHT:as.PAN},this.touches={ONE:os.ROTATE,TWO:os.DOLLY_PAN},this.target0=this.target.clone(),this.position0=this.object.position.clone(),this.zoom0=this.object.zoom,this._cursorStyle="auto",this._domElementKeyEvents=null,this._lastPosition=new P,this._lastQuaternion=new pn,this._lastTargetPosition=new P,this._quat=new pn().setFromUnitVectors(e.up,new P(0,1,0)),this._quatInverse=this._quat.clone().invert(),this._spherical=new Na,this._sphericalDelta=new Na,this._scale=1,this._panOffset=new P,this._rotateStart=new Fe,this._rotateEnd=new Fe,this._rotateDelta=new Fe,this._panStart=new Fe,this._panEnd=new Fe,this._panDelta=new Fe,this._dollyStart=new Fe,this._dollyEnd=new Fe,this._dollyDelta=new Fe,this._dollyDirection=new P,this._mouse=new Fe,this._performCursorZoom=!1,this._pointers=[],this._pointerPositions={},this._controlActive=!1,this._onPointerMove=Vv.bind(this),this._onPointerDown=Gv.bind(this),this._onPointerUp=Wv.bind(this),this._onContextMenu=Kv.bind(this),this._onMouseWheel=qv.bind(this),this._onKeyDown=Yv.bind(this),this._onTouchStart=Zv.bind(this),this._onTouchMove=Jv.bind(this),this._onMouseDown=jv.bind(this),this._onMouseMove=Xv.bind(this),this._interceptControlDown=$v.bind(this),this._interceptControlUp=Qv.bind(this),this.domElement!==null&&this.connect(this.domElement),this.update()}set cursorStyle(e){this._cursorStyle=e,e==="grab"?this.domElement.style.cursor="grab":this.domElement.style.cursor="auto"}get cursorStyle(){return this._cursorStyle}connect(e){super.connect(e),this.domElement.addEventListener("pointerdown",this._onPointerDown),this.domElement.addEventListener("pointercancel",this._onPointerUp),this.domElement.addEventListener("contextmenu",this._onContextMenu),this.domElement.addEventListener("wheel",this._onMouseWheel,{passive:!1}),this.domElement.getRootNode().addEventListener("keydown",this._interceptControlDown,{passive:!0,capture:!0}),this.domElement.style.touchAction="none"}disconnect(){this.domElement.removeEventListener("pointerdown",this._onPointerDown),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.domElement.removeEventListener("pointercancel",this._onPointerUp),this.domElement.removeEventListener("wheel",this._onMouseWheel),this.domElement.removeEventListener("contextmenu",this._onContextMenu),this.stopListenToKeyEvents(),this.domElement.getRootNode().removeEventListener("keydown",this._interceptControlDown,{capture:!0}),this.domElement.style.touchAction="auto"}dispose(){this.disconnect()}getPolarAngle(){return this._spherical.phi}getAzimuthalAngle(){return this._spherical.theta}getDistance(){return this.object.position.distanceTo(this.target)}listenToKeyEvents(e){e.addEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=e}stopListenToKeyEvents(){this._domElementKeyEvents!==null&&(this._domElementKeyEvents.removeEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=null)}saveState(){this.target0.copy(this.target),this.position0.copy(this.object.position),this.zoom0=this.object.zoom}reset(){this.target.copy(this.target0),this.object.position.copy(this.position0),this.object.zoom=this.zoom0,this.object.updateProjectionMatrix(),this.dispatchEvent(I0),this.update(),this.state=rn.NONE}pan(e,t){this._pan(e,t),this.update()}dollyIn(e){this._dollyIn(e),this.update()}dollyOut(e){this._dollyOut(e),this.update()}rotateLeft(e){this._rotateLeft(e),this.update()}rotateUp(e){this._rotateUp(e),this.update()}update(e=null){let t=this.object.position;Un.copy(t).sub(this.target),Un.applyQuaternion(this._quat),this._spherical.setFromVector3(Un),this.autoRotate&&this.state===rn.NONE&&this._rotateLeft(this._getAutoRotationAngle(e)),this.enableDamping?(this._spherical.theta+=this._sphericalDelta.theta*this.dampingFactor,this._spherical.phi+=this._sphericalDelta.phi*this.dampingFactor):(this._spherical.theta+=this._sphericalDelta.theta,this._spherical.phi+=this._sphericalDelta.phi);let n=this.minAzimuthAngle,i=this.maxAzimuthAngle;isFinite(n)&&isFinite(i)&&(n<-Math.PI?n+=fi:n>Math.PI&&(n-=fi),i<-Math.PI?i+=fi:i>Math.PI&&(i-=fi),n<=i?this._spherical.theta=Math.max(n,Math.min(i,this._spherical.theta)):this._spherical.theta=this._spherical.theta>(n+i)/2?Math.max(n,this._spherical.theta):Math.min(i,this._spherical.theta)),this._spherical.phi=Math.max(this.minPolarAngle,Math.min(this.maxPolarAngle,this._spherical.phi)),this._spherical.makeSafe(),this.enableDamping===!0?this.target.addScaledVector(this._panOffset,this.dampingFactor):this.target.add(this._panOffset),this.target.sub(this.cursor),this.target.clampLength(this.minTargetRadius,this.maxTargetRadius),this.target.add(this.cursor);let s=!1;if(this.zoomToCursor&&this._performCursorZoom||this.object.isOrthographicCamera)this._spherical.radius=this._clampDistance(this._spherical.radius);else{let a=this._spherical.radius;this._spherical.radius=this._clampDistance(this._spherical.radius*this._scale),s=a!=this._spherical.radius}if(Un.setFromSpherical(this._spherical),Un.applyQuaternion(this._quatInverse),t.copy(this.target).add(Un),this.object.lookAt(this.target),this.enableDamping===!0?(this._sphericalDelta.theta*=1-this.dampingFactor,this._sphericalDelta.phi*=1-this.dampingFactor,this._panOffset.multiplyScalar(1-this.dampingFactor)):(this._sphericalDelta.set(0,0,0),this._panOffset.set(0,0,0)),this.zoomToCursor&&this._performCursorZoom){let a=null;if(this.object.isPerspectiveCamera){let o=Un.length();a=this._clampDistance(o*this._scale);let h=o-a;this.object.position.addScaledVector(this._dollyDirection,h),this.object.updateMatrixWorld(),s=!!h}else if(this.object.isOrthographicCamera){let o=new P(this._mouse.x,this._mouse.y,0);o.unproject(this.object);let h=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),this.object.updateProjectionMatrix(),s=h!==this.object.zoom;let l=new P(this._mouse.x,this._mouse.y,0);l.unproject(this.object),this.object.position.sub(l).add(o),this.object.updateMatrixWorld(),a=Un.length()}else console.warn("WARNING: OrbitControls.js encountered an unknown camera type - zoom to cursor disabled."),this.zoomToCursor=!1;a!==null&&(this.screenSpacePanning?this.target.set(0,0,-1).transformDirection(this.object.matrix).multiplyScalar(a).add(this.object.position):(kh.origin.copy(this.object.position),kh.direction.set(0,0,-1).transformDirection(this.object.matrix),Math.abs(this.object.up.dot(kh.direction))<Hv?this.object.lookAt(this.target):(L0.setFromNormalAndCoplanarPoint(this.object.up,this.target),kh.intersectPlane(L0,this.target))))}else if(this.object.isOrthographicCamera){let a=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),a!==this.object.zoom&&(this.object.updateProjectionMatrix(),s=!0)}return this._scale=1,this._performCursorZoom=!1,s||this._lastPosition.distanceToSquared(this.object.position)>Up||8*(1-this._lastQuaternion.dot(this.object.quaternion))>Up||this._lastTargetPosition.distanceToSquared(this.target)>Up?(this.dispatchEvent(I0),this._lastPosition.copy(this.object.position),this._lastQuaternion.copy(this.object.quaternion),this._lastTargetPosition.copy(this.target),!0):!1}_getAutoRotationAngle(e){return e!==null?fi/60*this.autoRotateSpeed*e:fi/60/60*this.autoRotateSpeed}_getZoomScale(e){let t=Math.abs(e*.01);return Math.pow(.95,this.zoomSpeed*t)}_rotateLeft(e){this._sphericalDelta.theta-=e}_rotateUp(e){this._sphericalDelta.phi-=e}_panLeft(e,t){Un.setFromMatrixColumn(t,0),Un.multiplyScalar(-e),this._panOffset.add(Un)}_panUp(e,t){this.screenSpacePanning===!0?Un.setFromMatrixColumn(t,1):(Un.setFromMatrixColumn(t,0),Un.crossVectors(this.object.up,Un)),Un.multiplyScalar(e),this._panOffset.add(Un)}_pan(e,t){let n=this.domElement;if(this.object.isPerspectiveCamera){let i=this.object.position;Un.copy(i).sub(this.target);let s=Un.length();s*=Math.tan(this.object.fov/2*Math.PI/180),this._panLeft(2*e*s/n.clientHeight,this.object.matrix),this._panUp(2*t*s/n.clientHeight,this.object.matrix)}else this.object.isOrthographicCamera?(this._panLeft(e*(this.object.right-this.object.left)/this.object.zoom/n.clientWidth,this.object.matrix),this._panUp(t*(this.object.top-this.object.bottom)/this.object.zoom/n.clientHeight,this.object.matrix)):(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - pan disabled."),this.enablePan=!1)}_dollyOut(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale/=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_dollyIn(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale*=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_updateZoomParameters(e,t){if(!this.zoomToCursor)return;this._performCursorZoom=!0;let n=this.domElement.getBoundingClientRect(),i=e-n.left,s=t-n.top,a=n.width,o=n.height;this._mouse.x=i/a*2-1,this._mouse.y=-(s/o)*2+1,this._dollyDirection.set(this._mouse.x,this._mouse.y,1).unproject(this.object).sub(this.object.position).normalize()}_clampDistance(e){return Math.max(this.minDistance,Math.min(this.maxDistance,e))}_handleMouseDownRotate(e){this._rotateStart.set(e.clientX,e.clientY)}_handleMouseDownDolly(e){this._updateZoomParameters(e.clientX,e.clientX),this._dollyStart.set(e.clientX,e.clientY)}_handleMouseDownPan(e){this._panStart.set(e.clientX,e.clientY)}_handleMouseMoveRotate(e){this._rotateEnd.set(e.clientX,e.clientY),this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(fi*this._rotateDelta.x/t.clientHeight),this._rotateUp(fi*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd),this.update()}_handleMouseMoveDolly(e){this._dollyEnd.set(e.clientX,e.clientY),this._dollyDelta.subVectors(this._dollyEnd,this._dollyStart),this._dollyDelta.y>0?this._dollyOut(this._getZoomScale(this._dollyDelta.y)):this._dollyDelta.y<0&&this._dollyIn(this._getZoomScale(this._dollyDelta.y)),this._dollyStart.copy(this._dollyEnd),this.update()}_handleMouseMovePan(e){this._panEnd.set(e.clientX,e.clientY),this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd),this.update()}_handleMouseWheel(e){this._updateZoomParameters(e.clientX,e.clientY),e.deltaY<0?this._dollyIn(this._getZoomScale(e.deltaY)):e.deltaY>0&&this._dollyOut(this._getZoomScale(e.deltaY)),this.update()}_handleKeyDown(e){let t=!1;switch(e.code){case this.keys.UP:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(fi*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,this.keyPanSpeed),t=!0;break;case this.keys.BOTTOM:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(-fi*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,-this.keyPanSpeed),t=!0;break;case this.keys.LEFT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(fi*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(this.keyPanSpeed,0),t=!0;break;case this.keys.RIGHT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(-fi*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(-this.keyPanSpeed,0),t=!0;break}t&&(e.preventDefault(),this.update())}_handleTouchStartRotate(e){if(this._pointers.length===1)this._rotateStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._rotateStart.set(n,i)}}_handleTouchStartPan(e){if(this._pointers.length===1)this._panStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panStart.set(n,i)}}_handleTouchStartDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyStart.set(0,s)}_handleTouchStartDollyPan(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enablePan&&this._handleTouchStartPan(e)}_handleTouchStartDollyRotate(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enableRotate&&this._handleTouchStartRotate(e)}_handleTouchMoveRotate(e){if(this._pointers.length==1)this._rotateEnd.set(e.pageX,e.pageY);else{let n=this._getSecondPointerPosition(e),i=.5*(e.pageX+n.x),s=.5*(e.pageY+n.y);this._rotateEnd.set(i,s)}this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(fi*this._rotateDelta.x/t.clientHeight),this._rotateUp(fi*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd)}_handleTouchMovePan(e){if(this._pointers.length===1)this._panEnd.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panEnd.set(n,i)}this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd)}_handleTouchMoveDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyEnd.set(0,s),this._dollyDelta.set(0,Math.pow(this._dollyEnd.y/this._dollyStart.y,this.zoomSpeed)),this._dollyOut(this._dollyDelta.y),this._dollyStart.copy(this._dollyEnd);let a=(e.pageX+t.x)*.5,o=(e.pageY+t.y)*.5;this._updateZoomParameters(a,o)}_handleTouchMoveDollyPan(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enablePan&&this._handleTouchMovePan(e)}_handleTouchMoveDollyRotate(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enableRotate&&this._handleTouchMoveRotate(e)}_addPointer(e){this._pointers.push(e.pointerId)}_removePointer(e){delete this._pointerPositions[e.pointerId];for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId){this._pointers.splice(t,1);return}}_isTrackingPointer(e){for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId)return!0;return!1}_trackPointer(e){let t=this._pointerPositions[e.pointerId];t===void 0&&(t=new Fe,this._pointerPositions[e.pointerId]=t),t.set(e.pageX,e.pageY)}_getSecondPointerPosition(e){let t=e.pointerId===this._pointers[0]?this._pointers[1]:this._pointers[0];return this._pointerPositions[t]}_customWheelEvent(e){let t=e.deltaMode,n={clientX:e.clientX,clientY:e.clientY,deltaY:e.deltaY};switch(t){case 1:n.deltaY*=16;break;case 2:n.deltaY*=100;break}return e.ctrlKey&&!this._controlActive&&(n.deltaY*=10),n}};function Gv(r){this.enabled!==!1&&(this._pointers.length===0&&(this.domElement.setPointerCapture(r.pointerId),this.domElement.ownerDocument.addEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.addEventListener("pointerup",this._onPointerUp)),!this._isTrackingPointer(r)&&(this._addPointer(r),r.pointerType==="touch"?this._onTouchStart(r):this._onMouseDown(r),this._cursorStyle==="grab"&&(this.domElement.style.cursor="grabbing")))}function Vv(r){this.enabled!==!1&&(r.pointerType==="touch"?this._onTouchMove(r):this._onMouseMove(r))}function Wv(r){switch(this._removePointer(r),this._pointers.length){case 0:this.domElement.releasePointerCapture(r.pointerId),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.dispatchEvent(D0),this.state=rn.NONE,this._cursorStyle==="grab"&&(this.domElement.style.cursor="grab");break;case 1:let e=this._pointers[0],t=this._pointerPositions[e];this._onTouchStart({pointerId:e,pageX:t.x,pageY:t.y});break}}function jv(r){let e;switch(r.button){case 0:e=this.mouseButtons.LEFT;break;case 1:e=this.mouseButtons.MIDDLE;break;case 2:e=this.mouseButtons.RIGHT;break;default:e=-1}switch(e){case as.DOLLY:if(this.enableZoom===!1)return;this._handleMouseDownDolly(r),this.state=rn.DOLLY;break;case as.ROTATE:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=rn.PAN}else{if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=rn.ROTATE}break;case as.PAN:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=rn.ROTATE}else{if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=rn.PAN}break;default:this.state=rn.NONE}this.state!==rn.NONE&&this.dispatchEvent(Np)}function Xv(r){switch(this.state){case rn.ROTATE:if(this.enableRotate===!1)return;this._handleMouseMoveRotate(r);break;case rn.DOLLY:if(this.enableZoom===!1)return;this._handleMouseMoveDolly(r);break;case rn.PAN:if(this.enablePan===!1)return;this._handleMouseMovePan(r);break}}function qv(r){this.enabled===!1||this.enableZoom===!1||this.state!==rn.NONE||(r.preventDefault(),this.dispatchEvent(Np),this._handleMouseWheel(this._customWheelEvent(r)),this.dispatchEvent(D0))}function Yv(r){this.enabled!==!1&&this._handleKeyDown(r)}function Zv(r){switch(this._trackPointer(r),this._pointers.length){case 1:switch(this.touches.ONE){case os.ROTATE:if(this.enableRotate===!1)return;this._handleTouchStartRotate(r),this.state=rn.TOUCH_ROTATE;break;case os.PAN:if(this.enablePan===!1)return;this._handleTouchStartPan(r),this.state=rn.TOUCH_PAN;break;default:this.state=rn.NONE}break;case 2:switch(this.touches.TWO){case os.DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchStartDollyPan(r),this.state=rn.TOUCH_DOLLY_PAN;break;case os.DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchStartDollyRotate(r),this.state=rn.TOUCH_DOLLY_ROTATE;break;default:this.state=rn.NONE}break;default:this.state=rn.NONE}this.state!==rn.NONE&&this.dispatchEvent(Np)}function Jv(r){switch(this._trackPointer(r),this.state){case rn.TOUCH_ROTATE:if(this.enableRotate===!1)return;this._handleTouchMoveRotate(r),this.update();break;case rn.TOUCH_PAN:if(this.enablePan===!1)return;this._handleTouchMovePan(r),this.update();break;case rn.TOUCH_DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchMoveDollyPan(r),this.update();break;case rn.TOUCH_DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchMoveDollyRotate(r),this.update();break;default:this.state=rn.NONE}}function Kv(r){this.enabled!==!1&&r.preventDefault()}function $v(r){r.key==="Control"&&(this._controlActive=!0,this.domElement.getRootNode().addEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}function Qv(r){r.key==="Control"&&(this._controlActive=!1,this.domElement.getRootNode().removeEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}function U0([r,e,t]=[0,0,0]){return new P(r,e,-t)}function N0([r,e,t]=[0,0,0]){let n=Math.PI/180;return new zn(r*n,-e*n,-t*n,"ZYX")}function e_(r,e,{texture_width:t,texture_height:n}){let i=[],s=[],a=[];for(let h of r){let H=function(U,q,se,te,Q){let ne=h.uv[U];if(!ne)return;let oe=i.length/3;for(let Re of[q,se,te,Q]){let Ue=new P(...Re).sub(R).applyQuaternion(O).add(R).sub(e);i.push(Ue.x,Ue.y,Ue.z)}let{uv:[he,K],uv_size:[fe,me]}=ne,ze=he/t,Oe=(he+fe)/t,ue=1-K/n,xe=1-(K+me)/n;s.push(ze,ue,Oe,ue,Oe,xe,ze,xe),a.push(oe,oe+2,oe+1,oe,oe+3,oe+2)},{origin:[l,d,f],size:[_,v,M],inflate:x=0}=h,u=l-x,m=l+_+x,g=d-x,S=d+v+x,T=-f+x,A=-f-M-x,R=U0(h.pivot||[l+_/2,d+v/2,f+M/2]),O=new pn().setFromEuler(N0(h.rotation));H("north",[u,S,T],[m,S,T],[m,g,T],[u,g,T]),H("south",[m,S,A],[u,S,A],[u,g,A],[m,g,A]),H("east",[u,S,A],[u,S,T],[u,g,T],[u,g,A]),H("west",[m,S,T],[m,S,A],[m,g,A],[m,g,T]),H("up",[u,S,A],[m,S,A],[m,S,T],[u,S,T]),H("down",[u,g,T],[m,g,T],[m,g,A],[u,g,A])}let o=new Nt;return o.setAttribute("position",new it(i,3)),o.setAttribute("uv",new it(s,2)),o.setIndex(a),o.computeVertexNormals(),o}function Fp(r,e){let t=new gn,n=[],i=new Map,{bones:s,description:a}=e.geometry,o=new Cs({alphaTest:.45});for(let R of s){let O=new gn;O.name=R.name;let H=N0(R.rotation);O.rotation.copy(H),i.set(R.name,{node:O,pivot:U0(R.pivot),rest:H})}for(let R of s){let{node:O,pivot:H}=i.get(R.name),U=i.get(R.parent);if(O.position.copy(H),U&&O.position.sub(U.pivot),(U?.node||t).add(O),!R.cubes?.length)continue;let q=new Ht(e_(R.cubes,H,a),o);q.userData.station="resident",q.castShadow=!0,n.push(q),O.add(q)}let h=new wn().setFromObject(t,!0),l=1.9/Math.max(.001,h.max.y-h.min.y),d=-h.min.y*l,f=i.get("Waist").node.getWorldPosition(new P),_=f.y*l+d;t.scale.setScalar(l),t.position.set(-f.x*l,d,-f.z*l),t.visible=!1,r.add(t);let v=!1,M=!1,x=!1,u=!1,m=new Ps().load(e.atlas,R=>{x||(o.map=R,o.needsUpdate=!0,t.visible=v=u=!0)},void 0,()=>{M=!0});m.colorSpace=Mn,m.minFilter=m.magFilter=di,m.generateMipmaps=!1;let g=0,S=0;function T(R,O,H=0,U=0){let q=i.get(R);if(!q)return;let{node:se,rest:te}=q;se.rotation.set(te.x+O,te.y+H,te.z+U,te.order)}function A(R,{distance:O=0,speed:H=0,sitting:U=0,attention:q=0,gazeYaw:se=0,gazePitch:te=0,reduced:Q=!1,reading:ne=!1}){g+=R,S+=O*6.6;let oe=Q?0:Math.min(1,H/.85)*(1-U),he=Q?0:Math.min(1,q*2),K=Math.sin(S)*oe,fe=Q?0:Math.sin(g*2)*.014,me=ne?U:0,ze=.54*K,Oe=_*(1-Math.cos(ze));t.position.y=d+U*(.76-_)+Math.abs(K)*.032-Oe,T("Body",me*.12+fe),T("AllHead",me*.19+te*he,lt.clamp(se,-.65,.65)*he),T("SkirtFront",-.75*U-.18*Math.abs(K)),T("SkirtRear",.21*U+.09*Math.abs(K));let ue=-2.32-(i.get("RightArm")?.rest.z||0)+Math.sin(g*7)*.21;for(let Re of["Right","Left"]){let Ue=Re==="Right"?K:-K,We=Re==="Right"?he:0;T(Re+"Leg",(Re==="Right"?-ze:ze)-U*1.46),T(Re+"Shin",.48*Math.max(0,-Ue)+U*1.38),T(Re+"Arm",(.48*Ue-U*.92)*(1-We)-We*.72,0,We*ue),T(Re+"Hand",-.22*me,0,We*Math.sin(g*7)*.22)}let xe=u||!Q;return u=!1,xe}return{meshes:n,pose:A,get ready(){return v},get failed(){return M},dispose(){x=!0,t.removeFromParent();for(let R of n)R.geometry.dispose();o.dispose(),m.dispose()}}}function F0(r,e,t){let n=new Wi,i=new ss(-1,1,1,-1,.01,24);i.position.set(1.8,1.5,5);let s=new Ur(16774885,1.65);s.position.set(3,6,5),n.add(s,new Ls(16777215,14937577,2.15));let a=new ja({canvas:r,alpha:!0,antialias:!0});a.setPixelRatio(Math.min(window.devicePixelRatio||1,2));let o=new qa(i,r);o.target.set(0,.97,0),o.enablePan=!1,o.minZoom=.55,o.maxZoom=3,o.update();let h=Fp(n,e),l="idle",d,f,_=!1,v=new ResizeObserver(()=>{let u=Math.max(1,r.clientWidth),m=Math.max(1,r.clientHeight),g=Math.max(1.21,m/u);i.left=-g*u/m,i.right=-i.left,i.top=g,i.bottom=-g,i.updateProjectionMatrix(),a.setSize(u,m,!1)});v.observe(r);let M=window.matchMedia("(prefers-reduced-motion: reduce)").matches;function x(u){if(h.failed){t(!1);return}if(d=requestAnimationFrame(x),!h.ready||u-f<32)return;let m=f?Math.min(.1,(u-f)/1e3):0;f=u;let g=l==="walk"?.85:0;h.pose(m,{speed:g,distance:g*m,sitting:+(l==="sit"),attention:+(l==="wave"),reduced:M&&l==="idle"}),a.render(n,i),_||(_=!0,t(!0))}return d=requestAnimationFrame(x),{setAction(u){l=u},dispose(){cancelAnimationFrame(d),v.disconnect(),o.dispose(),h.dispose(),a.dispose(),a.forceContextLoss()}}}var hs=lt.clamp,Hh=(r,e,t)=>lt.smoothstep(t,r,e),O0=(r,e,t=.35,n=.6)=>Hh(0,t,r)*(1-Hh(e-n,e,r));function B0(r,e){let t=new Wn(1,1,1),n=[],i=[],s=(re,Me,Se)=>new Je(re).lerp(new Je(Me),Se),a=re=>{let Me=new jn({color:re,roughness:.86});return n.push(Me),Me},o=a(e.skin),h=a(s(e.skin,"#d97778",.28)),l=a(e.hair),d=a(s(e.hair,"#e6c49a",.17)),f=a(e.top),_=a(s(e.top,"#263941",.2)),v=a(e.bottom),M=a(s(e.bottom,"#e9dfcf",.14)),x=a("#30323b"),u=a("#302a30"),m=a("#fff9e9");function g(re,Me,Se,ge){let Ee=new Ht(t,ge);return Ee.position.set(...Me),Ee.scale.set(...Se),Ee.castShadow=!0,Ee.receiveShadow=!0,Ee.userData.station="resident",re.add(Ee),i.push(Ee),Ee}function S(re,Me,Se){let ge=new gn;return ge.name=Me,ge.position.set(...Se),re.add(ge),ge}let T=S(r,"hips",[0,.76,0]);g(T,[0,.065,0],[.4,.19,.28],v);let A=S(T,"chest",[0,.12,0]);g(A,[0,.22,0],[.44,.43,.3],f),g(A,[0,.4,-.005],[.39,.1,.28],f),g(A,[0,.025,.002],[.46,.07,.32],_),g(A,[0,.45,.018],[.19,.08,.21],m),g(A,[0,.49,0],[.15,.1,.17],o),g(A,[.115,.255,.157],[.11,.1,.018],_),g(A,[.115,.3,.171],[.12,.022,.025],m);let R=S(A,"head",[0,.58,0]);g(R,[0,.11,0],[.55,.5,.46],o),g(R,[0,.105,.015],[.61,.36,.46],o),g(R,[0,-.15,.015],[.43,.075,.4],o),g(R,[0,.375,-.025],[.62,.1,.51],l),g(R,[-.025,.443,-.04],[.46,.06,.4],l),g(R,[0,.16,-.234],[.59,.4,.1],l);let O=[],H=[],U=[],q=[],se=[],te=(re,Me,Se,ge=l)=>{let Ee=S(R,"hair-lock",re);return Ee.userData.lean=Se,O.push(Ee),g(Ee,[0,-Me[1]/2,0],Me,ge),Ee};te([-.215,.345,.227],[.18,.18,.09],-.14),te([-.06,.38,.244],[.15,.12,.075],-.19,d),te([.075,.365,.24],[.12,.105,.07],-.12),te([.225,.34,.18],[.12,.23,.17],.12);for(let re of[-1,1]){g(R,[re*.32,.05,-.002],[.09,.12,.12],o),g(R,[re*.344,.05,.047],[.025,.06,.03],h),te([re*.286,.3,-.032],[.095,.29,.35],re*.035);let Me=S(R,"eye",[re*.124,.105,.253]);H.push(Me),g(Me,[0,0,0],[.11,.12,.018],m);let Se=S(Me,"pupil",[0,0,.014]);U.push(Se),g(Se,[0,-.003,0],[.063,.088,.02],u),g(Se,[-.014,.025,.013],[.022,.026,.01],m),g(Me,[0,.065,.004],[.115,.018,.02],l);let ge=S(R,"brow",[re*.125,.227,.256]);q.push(ge),g(ge,[0,0,0],[.106,.025,.021],l),g(R,[re*.212,-.032,.253],[.077,.035,.014],h);let Ee=g(R,[re*.045,-.092,.251],[.018,.018,.017],u);se.push(Ee)}if(g(R,[0,.013,.263],[.046,.048,.04],o),g(R,[0,-.105,.25],[.078,.018,.018],u),e.hair_style!=="short"){let re=e.hair_style==="long";for(let Me of[-1,1])te([Me*.285,.12,-.1],[.14,re?.7:.35,.28],Me*-.025),te([Me*.19,.07,-.262],[.23,re?.73:.31,.13],Me*.04)}if(e.accessory==="glasses"){for(let re of[-1,1]){for(let Me of[.02,.195])g(R,[re*.133,Me,.289],[.226,.022,.025],x);for(let Me of[.031,.235])g(R,[re*Me,.108,.289],[.022,.178,.025],x);g(R,[re*.285,.158,.115],[.025,.025,.34],x)}g(R,[0,.13,.289],[.065,.022,.025],x)}let Q=[],ne=[],oe=[],he=[],K=[],fe=[];for(let re of[-1,1]){let Me=S(A,"shoulder",[re*.29,.38,0]);Q.push(Me),g(Me,[0,-.105,0],[.17,.25,.23],f);let Se=S(Me,"elbow",[0,-.23,0]);ne.push(Se),g(Se,[0,-.095,0],[.145,.21,.18],f),g(Se,[0,-.19,0],[.15,.06,.185],_);let ge=S(Se,"hand",[0,-.245,.006]);oe.push(ge),g(ge,[0,0,0],[.13,.13,.155],o),g(ge,[-re*.064,.015,.029],[.045,.075,.08],o);let Ee=S(T,"hip",[re*.125,0,0]);he.push(Ee),g(Ee,[0,-.17,0],[.175,.35,.235],v);let Le=S(Ee,"knee",[0,-.37,0]);K.push(Le),g(Le,[0,-.135,0],[.155,.29,.215],v),g(Le,[0,-.27,0],[.165,.04,.225],M);let Ve=S(Le,"ankle",[0,-.33,0]);fe.push(Ve),g(Ve,[0,.005,.05],[.2,.11,.31],x),g(Ve,[0,-.045,.056],[.21,.032,.32],m),g(Ve,[0,.064,.11],[.12,.015,.07],m)}let me=0,ze=0,Oe=0,ue=2.1,xe=-10,Re=1.3,Ue=0,We=0,je=0,D=0,I=0,ie=6.5,X=-20,C=0,B=37,$=!1,ee=()=>(B=Math.imul(B,1664525)+1013904223>>>0,B/4294967296);function Te(re,Me,Se,ge,Ee){let et=ge-Se,tt=hs(Math.hypot(et,Me),.08,.37+.33-.001),ht=Math.acos(hs((tt*tt-.37*.37-.33*.33)/(2*.37*.33),-1,1)),Xe=Math.atan2(-Me,et)-Math.atan2(.33*Math.sin(ht),.37+.33*Math.cos(ht));he[re].rotation.x=lt.lerp(Xe,-Math.PI/2,Ee),K[re].rotation.x=lt.lerp(ht,Math.PI/2,Ee),fe[re].rotation.x=-(he[re].rotation.x+K[re].rotation.x)}function we(re,{distance:Me=0,speed:Se=0,sitting:ge=0,attention:Ee=0,gazeYaw:Le=0,gazePitch:Ve=0,turnRate:et=0,reduced:tt=!1}={}){tt||(me+=re),ze+=Me/(e.height||1)*Math.PI*2;let ht=(ut,Ft,It)=>tt?Ft:lt.damp(ut,Ft,It,re);Oe=tt?0:ht(Oe,hs(Se/.85,0,1),9),!tt&&me>=ue&&(xe=me,ue=me+2.6+ee()*3.6),!tt&&me>=Re&&(Ue=(ee()-.5)*.85,We=(ee()-.5)*.16,Re=me+2.4+ee()*3.8),!tt&&me>=ie&&(X=me,C=(C+1)%3,ie=me+7+ee()*5);let Xe=me-X,L=tt?0:O0(Xe,3.6,.8,1)*(1-Oe),ve=3.2-Ee,j=tt||Ee<=0?0:O0(ve,3.2,.3,.75),V=j*Hh(.12,.48,ve),Y=tt?0:Math.sin(me*2.15)*.006,Z=tt?0:Math.sin(me*.68)*.018*(1-Oe)*(1-ge),le=ge*(1-j),J=le*L*+(C===1),Ne=le*L*+(C===2),De=(1-ge)*L*+(C===0)*(1-j),be=tt?0:j;I=ht(I,hs(Le*.45,-.72,.72)*be+Math.sin(ze)*.045*Oe,5);let _e=tt?0:lt.lerp(Ue*(1-Oe*.65),hs(Le-I,-1.15,1.15),be);je=ht(je,_e,5),D=ht(D,tt?.12*ge:(.16+We)*le-J*.13+Ve*be+We*(1-ge)*(1-be),5),T.position.set(Z,.76-.048*Oe*(1-ge)+Math.cos(ze*2)*.01*Oe*(1-ge),.09*ge),A.position.y=.12+Y,A.rotation.set(.075*Oe+.14*le-.08*De,I,-Z*1.3+Math.sin(ze)*.025*Oe-hs(et,-2,2)*.025*Oe),A.scale.y=1+Y*.65,R.rotation.set(D,je,(tt?0:Math.sin(me*.71)*.025)+.095*j-.075*J),H.forEach((ut,Ft)=>{let It=me-xe-Ft*.012,ln=tt||It<0||It>.19?0:Math.sin(It/.19*Math.PI);ut.scale.y=Math.max(.07,1-ln*.97-j*.12),U[Ft].position.x=tt?0:hs(_e-je,-.6,.6)*.034+je*.014,U[Ft].position.y=tt?0:-D*.04,q[Ft].rotation.z=(Ft?-1:1)*(.035+j*.13+J*.1),q[Ft].position.y=.227+j*.018,se[Ft].position.y=-.09+j*.013});for(let ut=0;ut<2;ut++){let Ft=ut?1:-1,It=((ze/(Math.PI*2)+ut*.5)%1+1)%1,ln=It<.6,fn=(It-.6)/.4,qe=ln?.3-It/.6*.6:-.3+Hh(0,1,fn)*.6,$e=ln?0:Math.sin(fn*Math.PI)*.145;Te(ut,qe*Oe+Ft*.017*(1-Oe),.061+$e*Oe,T.position.y,ge),he[ut].rotation.z=Z*1.3*(1-ge);let pe=Math.sin(ze+ut*Math.PI+.25)*Oe,He=-1.37+((e.height||1)-1)*.9;Q[ut].rotation.set(pe*.48*(1-ge)+He*le-De*1.15,-Ft*.07*le,Ft*(.07+.06*Oe+.45*De)),ne[ut].rotation.set(-.12-Math.max(0,-pe)*.35-.55*le-De*.55,0,0),oe[ut].rotation.set(-.08*le,0,0)}Q[0].rotation.x+=J*.12,ne[0].rotation.x-=J*.72,Q[1].rotation.y-=Ne*.3,oe[1].rotation.z+=Ne*.12,Q[1].rotation.x=lt.lerp(Q[1].rotation.x,-.35,V),Q[1].rotation.z=lt.lerp(Q[1].rotation.z,1.05,V),ne[1].rotation.z=V*(1.35+Math.sin(ve*13)*.2),ne[1].rotation.x=lt.lerp(ne[1].rotation.x,-.3,V),oe[1].rotation.z+=V*Math.sin(ve*13-.45)*.2,O.forEach((ut,Ft)=>{ut.rotation.z=ut.userData.lean+(tt?0:Math.sin(me*2.15-Ft*.7)*.012+Math.sin(ze-.6)*Oe*.035),ut.rotation.x=tt?0:-D*.1+Math.sin(ze-.8)*Oe*.035+hs(et,-2,2)*(Ft%2?.025:-.025)});let W=!tt||!$;return $=tt,W}return{meshes:i,pose:we,dispose(){r.clear(),t.dispose(),n.forEach(re=>re.dispose())}}}function z0(r,e){let t=new gn;r.add(t);let n=new oi(2.4,2.4),i=new An({transparent:!0,alphaTest:.12,depthWrite:!0,side:ci,toneMapped:!1}),s=new Ht(n,i);t.add(s),s.position.y=(e.foot_y-128)*2.4/256,s.userData.station="resident";let a=!1,o=!1,h=!1,l=null,d=0,f="idle",_=-1,v=1,M=new Ps().load(e.atlas,u=>{if(a){u.dispose();return}let m=document.createElement("canvas");m.width=u.image.width,m.height=u.image.height;let g=m.getContext("2d",{willReadFrequently:!0});g.drawImage(u.image,0,0),l=g.getImageData(0,0,m.width,m.height),o=!0,i.map=u,i.needsUpdate=!0,_=-1},void 0,()=>{h=!0});M.colorSpace=Mn,M.generateMipmaps=!1,M.minFilter=M.magFilter=Bn,M.repeat.set(1/e.columns,1/e.rows),s.visible=!1;let x=s.raycast.bind(s);return s.raycast=(u,m)=>{if(!o||_<0)return;let g=[];x(u,g);for(let S of g){let T=_*256+Math.min(255,Math.floor(S.uv.x*256)),A=e.actions[f].row*256+Math.min(255,Math.floor((1-S.uv.y)*256));l.data[(A*l.width+T)*4+3]>32&&m.push(S)}},{meshes:[s],get ready(){return o},get failed(){return h},canGreet(u=!1){return!!e.actions?.[u?"wave_seated":"wave"]},pose(u,m){let g=m.sitting>.5?m.attention>.4?"wave_seated":m.reading?"read":"sit":m.attention>.4?"wave":m.speed>.04?"walk":"idle",S=e.actions[g]?g:e.actions.idle?"idle":f;S!==f&&(f=S,d=0),m.reduced||(d+=u);let T=e.actions[f],A=m.reduced?0:Math.floor(d*T.fps)%T.frames,R=t.rotation.y,O=v;t.rotation.y=m.gazeYaw||0,f==="walk"&&Math.abs(Math.sin(t.rotation.y))>.3&&(v=Math.sin(t.rotation.y)>0?-1:1),f!=="walk"&&(v=1),s.scale.x=v;let H=o&&(_!==A||M.offset.y!==1-(T.row+1)/e.rows);return H&&(_=A,M.offset.set(_/e.columns,1-(T.row+1)/e.rows),s.visible=!0),H||R!==t.rotation.y||O!==v},dispose(){a=!0,t.removeFromParent(),n.dispose(),i.dispose(),M.dispose(),l=null}}}function Nr(r,e,t=.25,n=[]){let{minX:i,maxX:s,minZ:a,maxZ:o}=e.bounds;return r.x-t<i||r.x+t>s||r.z-t<a||r.z+t>o?!1:!e.obstacles.some(h=>{if(n.includes(h.id))return!1;let l=r.x-h.x,d=r.z-h.z,f=Math.cos(h.angle)*l-Math.sin(h.angle)*d,_=Math.sin(h.angle)*l+Math.cos(h.angle)*d,v=Math.max(0,Math.abs(f)-h.halfX),M=Math.max(0,Math.abs(_)-h.halfZ);return v*v+M*M<=t*t})}function Ya(r,e,t,n=.25,i=[]){let s=Math.max(1,Math.ceil(Math.hypot(e.x-r.x,e.z-r.z)/.08));for(let a=0;a<=s;a++){let o=a/s;if(!Nr({x:r.x+(e.x-r.x)*o,z:r.z+(e.z-r.z)*o},t,n,i))return!1}return!0}function ml(r,e,t=.25){let n=null,i=1/0;for(let s=e.bounds.minX+t;s<=e.bounds.maxX-t;s+=.28)for(let a=e.bounds.minZ+t;a<=e.bounds.maxZ-t;a+=.28){let o=(s-r.x)**2+(a-r.z)**2;o<i&&Nr({x:s,z:a},e,t)&&(n={x:s,z:a},i=o)}return n}function Op(r,e,t,n=.25){if(!Nr(r,t,n)||!Nr(e,t,n))return[];if(Ya(r,e,t,n))return[{...e}];let i=.28,s=t.bounds.minX+n,a=t.bounds.minZ+n,o=Math.floor((t.bounds.maxX-n-s)/i)+1,h=Math.floor((t.bounds.maxZ-n-a)/i)+1,l=S=>({x:s+S%o*i,z:a+Math.floor(S/o)*i}),d=Array.from({length:o*h},(S,T)=>Nr(l(T),t,n));function f(S){return d.map((A,R)=>({ok:A,key:R,distance:Math.hypot(l(R).x-S.x,l(R).z-S.z)})).filter(A=>A.ok).sort((A,R)=>A.distance-R.distance).find(A=>Ya(S,l(A.key),t,n))?.key}let _=f(r),v=f(e);if(_===void 0||v===void 0)return[];let M=[_],x=new Map([[_,null]]);for(let S=0;S<M.length&&!x.has(v);S++){let T=M[S],A=T%o,R=Math.floor(T/o),O=[A>0?T-1:-1,A+1<o?T+1:-1,R>0?T-o:-1,R+1<h?T+o:-1];for(let H of O)H>=0&&d[H]&&!x.has(H)&&Ya(l(T),l(H),t,n)&&(x.set(H,T),M.push(H))}if(!x.has(v))return[];let u=[e];for(let S=v;S!==null;S=x.get(S))u.unshift(l(S));let m=[],g=r;for(let S=0;S<u.length;){let T=S;for(;T+1<u.length&&Ya(g,u[T+1],t,n);)T++;m.push(u[T]),g=u[T],S=T+1}return m}function k0(r,e,t){let n=new gn;r.add(n),n.visible=!1;let i=null,s="",a="",o=null,h="",l={x:.8,z:2},d=[],f="idle",_="idle",v=4,M=0,x=1,u=.25,m=0,g=!1,S=0,T=null,A=0,R=0,O=0,H=null,U="",q=!1,se=0,te=0,Q=0;function ne(ue){let xe=x;i?.dispose(),x=ue.height||1,u=.25*x,n.scale.setScalar(x);let Re=o.presentation;Re?.mode==="ysm"?i=Fp(n,Re.module):Re?.mode==="paper"?i=z0(n,Re.module):i=B0(n,ue),x!==xe&&(h="")}function oe(){return{phase:_,goal:f,blocked:g,facing:n.rotation.y,position:{...l},target:d.at(-1)||null,visible:n.visible,label:o?g?T?.desk?"在空处等一会儿，书桌前暂时过不去":"书桌收起了，先在小屋里歇一会儿":q?"被轻轻抱起了":_==="seated"?`在书桌旁翻看${o.work?"「"+o.work.title+"」":"手账"}`:_==="walking"?f==="desk"?"走向书桌":"在屋里走走":"在小屋里歇一会儿":"正在读取角色",ref:o?.work?.ref||null,appearance:s?JSON.parse(s):null,presentation:o?.presentation?.mode||"voxel",paperReady:i?.ready??null,paperFailed:i?.failed??!1}}function he(){let ue=oe(),xe=JSON.stringify([ue.phase,ue.goal,ue.blocked,ue.label,ue.visible]);xe!==U&&(U=xe,t?.(ue))}function K(){if(!(!o||!T)){if(g=!1,d=[],!Nr(l,T,u)&&(_==="seated"&&T.desk&&h||(l=ml(l,T,u)),!l)){l={x:.8,z:2},n.visible=!1,g=!0;return}if(f==="desk"&&T.desk){let ue=T.desk.approach,xe=T.desk.seat;if(Ya(ue,xe,T,u,["desk"])&&(d=Op(l,ue,T,u),d.length)){d.push({x:xe.x,z:xe.z,dock:!0}),_="walking";return}g=!0}else f==="desk"&&(g=!0);_="idle",v=12,M=0}}function fe(){let ue=e(),xe=JSON.stringify(ue);if(xe===h)return;let Re=_==="seated";T=ue,h=xe,Re&&(_="idle",l=ml(l,T,u)||l),K()}function me(ue){let xe=o,Re=ue?JSON.stringify(ue.appearance):"";if(o=ue,!ue&&xe?.presentation?.mode==="ysm"&&(i?.dispose(),i=null,a=""),!ue){q=!1,se=0,te=0,Q=0,n.rotation.z=0,n.visible=!1,d=[],_="idle",f="idle",h="",R=0,O=0,H=null,M=0,he();return}let Ue=ue.presentation?.mode==="ysm"?"ysm:"+ue.presentation.id:ue.presentation?.mode==="paper"?ue.presentation.id:"voxel";(Re!==s||Ue!==a)&&(s=Re,a=Ue,ne(ue.appearance)),f=ue.work?"desk":"idle";let We=f!==(xe?.work?"desk":"idle")||JSON.stringify(xe?.work?.ref)!==JSON.stringify(ue.work?.ref);fe(),We&&(_==="seated"&&(l=T.desk?.approach||ml(l,T,u)||l,_="idle"),K()),n.visible=!0,he()}function ze(ue,{paused:xe=!1,reduced:Re=!1,viewer:Ue=null}={}){if(!o)return!1;let We=n.visible;if(n.visible=!xe,xe)return We;let je=Math.min(1,Math.max(0,ue));A-=je,Ue&&(H=Ue),R=Re?0:Math.max(0,R-je),Re&&(Q=0);let D=0;if(A<=0&&(fe(),A=.5),g&&!Nr(l,T,u)&&(n.visible=!1),!n.visible)return he(),We;if(!q&&!Re&&Q>0&&(Q=Math.max(0,Q-je),Q===0&&Oe(_==="seated")&&(R=3.2)),_==="idle"&&f!=="desk"&&!Re&&!q&&(v-=je,v<=0)){let Se=[{x:.8,z:2.5},{x:1.8,z:-.5},{x:-.6,z:.3},{x:2.6,z:3.6}],ge=Se[S++%Se.length];d=Op(l,ge,T,u),d.length?_="walking":v=8}if(_==="walking"&&!q){if(Re)l={...d.at(-1)},d=[];else{let Se=0,ge=l;for(let Ve of d)Se+=Math.hypot(Ve.x-ge.x,Ve.z-ge.z),ge=Ve;let Ee=R>.4?0:.85*Math.min(1,.22+Se/.65),Le=Ee*je+(O-Ee)*(1-Math.exp(-6*je))/6;for(O=lt.damp(O,Ee,6,je);d.length&&Le>0;){let Ve=d[0],et=Math.hypot(Ve.x-l.x,Ve.z-l.z);m=Math.atan2(Ve.x-l.x,Ve.z-l.z),et<=Le?(l={x:Ve.x,z:Ve.z},d.shift(),Le-=et,D+=et):(l.x+=(Ve.x-l.x)/et*Le,l.z+=(Ve.z-l.z)/et*Le,D+=Le,Le=0)}}d.length||(_=f==="desk"&&T.desk?"seated":"idle",v=14)}let I=_==="seated",ie=M;(_!=="walking"||Re)&&(O=0),M=Re?Number(I):lt.damp(M,Number(I),6,je),I&&(m=T.desk.angle);let X=H?Math.atan2(H.x-l.x,H.z-l.z):m,C=R>.4&&!I?X:m,$=Math.atan2(Math.sin(C-n.rotation.y),Math.cos(C-n.rotation.y))*(Re?1:1-Math.exp(-5*je));n.rotation.y+=$;let ee=T.desk?(T.desk.seat.y-.76*x)*M:0;Re?(se=q?.82*x:0,te=0,n.rotation.z=q?-.11:0):(se=lt.damp(se,q?.82*x:0,q?10:11,je),te=Math.max(0,te-je),n.rotation.z=lt.damp(n.rotation.z,q?-.11:0,q?8:10,je));let Te=te>0?Math.sin((.46-te)/.46*Math.PI*3)*Math.sin((.46-te)/.46*Math.PI)*.045:0;n.scale.set(x*(1-Te),x*(1+Te),x*(1-Te)),n.position.set(l.x,ee+se+Math.max(0,Te),l.z);let we=Math.atan2(Math.sin(X-n.rotation.y),Math.cos(X-n.rotation.y)),re=H?-Math.atan2(H.y-(n.position.y+1.55*x),Math.hypot(H.x-l.x,H.z-l.z)):0,Me=i.pose(je,{distance:D,speed:je>0?D/je:O,sitting:M,attention:R,gazeYaw:we,gazePitch:lt.clamp(re,-.3,.3),turnRate:je>0?$/je:0,reduced:Re,reading:!!o.work});return he(),We!==n.visible||D>0||Me||ie!==M}function Oe(ue=!1){return o?o.presentation?.mode!=="paper"||!!o.presentation.module.actions?.[ue?"wave_seated":"wave"]:!1}return{setContext:me,tick:ze,getState:oe,get meshes(){return i?.meshes||[]},canPickUp(){return!!(o&&n.visible&&!g&&!q)},pickUp(){return!o||!n.visible||g||q?!1:(q=!0,Q=0,R=0,O=0,d=[],_="held",he(),!0)},moveHeld(ue){if(!q||!ue||!Number.isFinite(ue.x)||!Number.isFinite(ue.z))return!1;let xe={x:lt.clamp(ue.x,-5.25,5.25),z:lt.clamp(ue.z,-3.85,5.05)};return l=Nr(xe,T,u)?xe:ml(xe,T,u)||l,he(),!0},putDown(ue){return q?(q=!1,se=Math.max(se,.36*x),te=.46,_="idle",v=14,Q=Oe(!1)?.62:0,ue&&(H={x:ue.x,y:ue.y,z:ue.z}),f==="desk"&&K(),he(),!0):!1},greet(ue){ue&&(H={x:ue.x,y:ue.y,z:ue.z}),Oe(_==="seated")&&(R=3.2)},dispose(){n.removeFromParent(),i?.dispose()}}}function H0(r,e,t){let n="#354053",i="#b97548",s="#65728a";r.box(0,(-10.5+-.39)/2,.6,16.22,-.39- -10.5,14.18,"#584751"),r.box(0,-.39-.15,.6,16.6,.3,14.54,n);for(let m=0;m<26;m++){let g=(m-12.5)*.63;r.box(g,-.39+.034,.6,.615,.069,14.25,m%3?"#626074":"#716876");for(let S=0;S<4;S++){let T=-1.52-S*1.48;r.box(g,T,7.705,.53,1.04,.06,n);let A=e(m,S,6)>.48?m%4?"#c37748":"#749bb9":"#303d62";r.glowBox(g,T,7.75,.41,.76,.048,A,m%3?"#567e9d":"#7198ab")}}for(let m=0;m<19;m++){let g=(m-9)*.731+.6;for(let S=0;S<4;S++){let T=-1.52-S*1.48;r.box(8.132,T,g,.06,1.04,.618,n);let A=e(m,S,6)<.47?"#323c61":m%3?"#b47449":"#7598b2";r.glowBox(8.169,T,g,.03,.78,.49,A,"#5b799b")}}for(let m of[-.7,-2.21,-3.69,-5.17])r.box(0,m,7.8,16.38,.112,.29,s),r.box(8.16,m,.6,.27,.112,14.51,s);for(let m of[-1,1]){r.box(0,-.204,.6+m*7.08,16.4,.32,.26,"#8c5344",0,!0),r.box(m*8.06,-.204,.6,.26,.32,14.18,"#8c5344",0,!0);for(let g of[.036,.36])r.box(0,g,.6+m*7.08,16.38,.074,.101,n),r.box(m*8.06,g,.6,.101,.074,14.2,n)}function o(m,g){r.box(m,.12,g,.083,.83,.083,n),r.box(m,.542,g,.107,.068,.107,i)}for(let m=-10;m<=10;m++)for(let g of[-1,1])o(m*.806,.6+g*7.08),Math.abs(m)<10&&o(g*8.06,.6+m*.708);let h=[[-8.06,7.68],[0,7.68],[8.06,7.68],[8.06,.6],[8.06,-6.48]];for(let[m,g]of h)r.box(m,.5,g,.113,1.56,.113,n),r.box(m,1.29,g,.174,.095,.174,i);for(let m=1;m<h.length;m++){let[g,S]=h[m-1],[T,A]=h[m];for(let R=0;R<48;R++){let O=(R+.5)/48,H=g+(T-g)*O,U=S+(A-S)*O,q=1.21-1.37*O*(1-O);r.box(H,q,U,g===T?.035:.17,.034,S===A?.035:.15,"#202234"),R%8===4&&(r.box(H,q-.045,U,.069,.115,.069,i),r.glowBox(H,q-.175,U,.128,.152,.128,"#ffd382"),r.lanterns.push([H,q-.175,U]))}}for(let[m,g]of[[-7.2,.6],[-7.2,4.3],[7.04,4.7],[7.04,-2.68],[-5.72,6.74],[-3.36,6.74],[.7,6.74],[3.04,6.74],[5.4,6.74]]){r.box(m,-.052,g,1.98,.54,.75,"#8b4731");for(let S of[-.21,.2])r.box(m,S,g,2.08,.094,.81,S>0?i:n,0,!0);for(let S=-2;S<=2;S++){let T=m+.4*S,A=.53+e(m,S)*.33;if(r.shrub(T,g,A,S+5,.26,["#18343d","#296053","#388775","#90a956"]),S%2===0&&r.flowerCluster(T,g,.76,S+8,["#ffc454","#ff6a50","#eca39c"],.24+A*.28),!(g<6||S%2)){r.box(T,.27,7.39,.26,.15,.86,"#326e56");for(let R=0;R<3+e(S,m)*6;R++)r.box(T+R%2*.092,.25-R*.148,7.884,.205,.205,.185,R%3?"#44956a":"#8eb951")}}}r.windowBox(-3.6,-4.78,n,s,"#597b58","#74926c","#e49d6a","#eed29d");let l=[],d=[];function f(m,g,S,T,A,R){let O=["#51597a","#3e526d","#756378","#4f677f","#635c79"],H=O[A%O.length],U=A%2?"#2c374f":"#44506e",q=A%3===1,se=S*.86,te=Math.floor((T- -10.5-.28)/.99);r.box(m,(T+-10.5)/2,g,S,T- -10.5,se,H),r.box(m,T,g,S+.12,.18,se+.12,U,0,!0),r.box(m,T+.115,g,S-.21,.085,se-.21,"#697690",0,!0);for(let Q of[!0,!1]){let ne=Q?S:se,oe=Math.floor(ne/(q?.61:.76)),he=!Q&&m>0?-1:1,K=(fe,me,ze,Oe,ue,xe,Re,...Ue)=>{Q?fe(m+me,ze,g+he*(se/2+Oe),ue,xe,Re,...Ue):fe(m+he*(S/2+Oe),ze,g+me,Re,xe,ue,...Ue)};for(let fe=0;fe<te;fe++){let me=T-.59-fe*.99;K(r.box,0,me,.018,ne-.2,q?.73:.54,.055,U),R&&!q&&fe%2===0&&K(r.box,-.07,me-.319,.115,ne*.84,.096,.34,"#8b8291");for(let ze=0;ze<oe;ze++){let Oe=e(ze+A*19,fe,Q?3:8);if(!R&&Oe<.4)continue;let ue=((ze+.5)/oe-.5)*(ne-.22),xe=(ne-.22)/oe*(q?.86:.68),Re=Oe>.65?"#91bed5":Oe>.3?"#638baa":"#475d82",Ue=Oe>.9?"#ffe5a3":"#ffab64",We=Oe>.9?"#afeaf7":"#61a2cf",je=Oe>(q?.68:.51),D=q||(A+ze+fe)%5===0?We:Ue;K(r.glowBox,ue,me,.058,xe,q?.55:.405,.038,je?D:"#343962",Re)}}if(R&&q)for(let fe of[-1,1])K(r.glowBox,fe*(ne/2-.1),T-2.35,.09,.04,4.62,.03,"#4fe6ff",s)}if(A%7===0||A===5){for(let Q=0;Q<3;Q++){let ne=S*(.83-.195*Q);r.box(m,T+.45+Q*.58,g,ne,.61,ne*.81,U,0,!0),r.glowBox(m,T+.583+Q*.58,g,ne+.04,.088,ne*.81+.04,"#73defd","#a2c8db")}r.box(m,T+2.49,g,.091,1.32,.091,s),r.glowBox(m,T+3.2,g,.172,.17,.172,"#ff475a")}else if(r.box(m-.45,T+.51,g-.13,S*.44,.74,se*.48,"#626c85",0,!0),A%3===0&&(r.glowBox(m,T-.13,g,S+.06,.085,se+.065,"#ff6389",s),R&&d.push([m,T-.13,g+se/2])),R)for(let Q of[-.58,.35])r.box(m+.77,T+.41,g+Q,.63,.5,.63,"#9395a0"),r.box(m+.77,T+.674,g+Q,.46,.042,.46,n)}for(let m of[-9.43,9.43]){r.box(m,-10.5+.02,0,2.4,.04,42,"#262b43");for(let g=-14;g<=14;g++){r.box(m,-10.5+.05,g*1.4,.055,.02,.7,"#f7b264");let S=g%2?1:-1;r.glowBox(m+S*.64,-10.5+.24,g*1.4,.143,.116,.44,S>0?"#ff4757":"#ffde92")}}let _=0;for(let m of[12.72,17.68,23.5]){let g=m<13;for(let S=-2;S<=2;S++){let T=S*4.9,A=g?[-1.7,-3.1,.76,-2.36,-1.6][S+2]:e(S,m,7)*8.4-2.8;f(-m,T,3.8,A,_++,g),f(g&&S===-2?-8.72:T,-m+1.55,3.51,g?[-2.7,-.5,1.29,-2.7,1.24][S+2]:A+1.5,_++,g)}}for(let m=-2;m<=2;m++)f(14,m*4.7,3.84,-3+e(m,8)*2.85,_++,!0);let v=6.98,M=-7.94;r.box(v,-5.17,M,2.46,10.66,2.06,"#435470"),r.box(v,.19,M,2.74,.27,2.39,s,0,!0);for(let m=0;m<16;m++){let g=.81-.035*m,S=.43+m*.206,T=Math.floor(m/4)%2?"#ebd1bb":"#da5e49";for(let A of[-g,g])for(let R of[-g,g])r.glowBox(v+A,S,M+R,.135,.212,.135,"#d14735",T);m%4===2&&r.box(v,S,M,2*g+.21,.093,2*g+.21,s);for(let A=0;A<4;A++){let R=g*(1-(m%4*4+A)/8),O=S-.077+A*.052;for(let H of[-1,1])r.glowBox(v+R*H,O,M+g,.115,.067,.069,"#ad4933",T),r.glowBox(v+g,O,M+R*H,.069,.067,.115,"#ad4933",T)}}r.box(v,3.94,M,1.37,.65,1.37,n);for(let m of[3.67,4.21])r.glowBox(v,m,M,1.55,.115,1.55,"#ff8768","#de5e3d");r.glowBox(v,3.94,M,1.405,.224,1.405,"#ffdf8e","#658fa2");for(let m=0;m<7;m++){let g=.5-m*.062;r.glowBox(v,4.39+m*.271,M,g,.274,g,m%2?"#ffe3c0":"#ff6145",m%2?"#ecd2c0":"#ce3637")}l.push([v,6.02,M]);let x=-12.72,u=.07;for(let m of[-.64,.64])for(let g of[-.64,.64])r.box(x+m,1.46,u+g,.143,1.34,.143,n);r.box(x,2.17,u,2.24,.175,2.24,n);for(let m=-2;m<=2;m++){let g=Math.abs(m)===2?1.06:Math.abs(m)===1?1.82:2.02;r.box(x+m*.396,3.18,u,.396,1.89,g,m%2?"#ac6a44":"#c28756");for(let S of[2.49,3.2,3.92])r.box(x+m*.396,S,u,.428,.092,g+.053,n)}for(let m=0;m<4;m++)r.box(x,4.22+m*.15,u,2.2-m*.53,.16,2.2-m*.53,s,0,!0);r.glowBox(x,4.88,u,.15,.15,.15,"#ff6c43"),l.push([x,4.88,u]),t?.(r.group,l,3.6,"#ff4460"),t?.(r.group,d,5.3,"#ff4783")}var Gh=[-12.7,.1],zp=[[11.5,-11.8,1.4],[-14.2,-3.5,1.1],[15.5,9.8,1.2],[-10.5,10.5,1]];function kp(r,e){return(Math.hypot((r-.22)/8.67,(e-.27)/7.32)-1)*7.7+.19*Math.sin(1.46*r+.31*e)+.21*Math.cos(e*1.8)}function t_(r,e){let t=Math.min(kp(r,e),Math.hypot(r-Gh[0],e-Gh[1])-1.78);for(let[n,i,s]of zp)t=Math.min(t,Math.hypot(r-n,e-i)-s);return t}var Bp=[[-24,-10],[-9,-8.6],[2,-8.1],[7.4,-6.6],[9.88,-3.04],[9.22,1.35],[9.68,4.82],[7.34,8.33],[3.2,9.28],[.5,8.34],[-2.46,8.95],[-5.55,8.16],[-8.8,9.26],[-12.71,8.8],[-17.3,12.49],[-24,12.9]];function gl(r,e){let t=1/0;for(let n=1;n<Bp.length;n++){let[i,s]=Bp[n-1],[a,o]=Bp[n],h=a-i,l=o-s,d=lt.clamp(((r-i)*h+(e-s)*l)/(h*h+l*l),0,1),f=r-i-h*d,_=e-s-l*d;t=Math.min(t,f*f+_*_)}return 1.24+.14*Math.sin(r*1.27+e)-Math.sqrt(t)}function Hp(r,e){let t=2.26-Math.hypot((r+3.1)*.39,e-8.75),n=1.5-Math.hypot((r-1.84)*.34,e-8.64),i=2.64-Math.hypot((r-7.37)*.87,(e-7.37)*.8);return Math.max(t,n,i)+Math.sin(r*1.32-e*.71)*.15}function n_(r,e,t,n){let i=[],s=[],a=[],o=Math.ceil(t/e),h=o*2+1,l=f=>n&&Math.abs(f)===o?Math.sign(f)*105:f*e;for(let f=-o;f<=o;f++)for(let _=-o;_<=o;_++){let v=l(_),M=l(f),x=r(v,M);if(i.push(v,0,M),s.push(x),_===-o||f===-o)continue;let u=s.length-1,m=u-h-1;!n&&x+s[m]+s[u-1]+s[m+1]<0||a.push(m,u-1,u,m,u,m+1)}let d=new Nt;return d.setAttribute("position",new it(i,3)),d.setAttribute("shore",new it(s,1)),d.setIndex(a),d.computeVertexNormals(),d}var i_=`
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
`;function r_(r){let e=new Cs;return e.onBeforeCompile=t=>{Object.assign(t.uniforms,r),t.vertexShader=`attribute float shore; varying vec3 vWater; varying vec4 vMirror;
`+t.vertexShader.replace("#include <project_vertex>",`
        #include <project_vertex>
        vWater = vec3(position.xz, shore);
        vMirror = gl_Position;
      `),t.fragmentShader=t.fragmentShader.replace("#include <common>",`#include <common>
`+i_).replace("#include <color_fragment>",`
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
      `)},e}var G0={coastal:{depth:t_,step:.48,extent:23,deep:"#034a87",shallow:"#20c9b4",kind:0,speed:.81,chop:1.2},cabin:{depth:gl,step:.32,extent:24,deep:"#114658",shallow:"#45a897",kind:1,speed:.91,chop:.83},washitsu:{depth:Hp,step:.26,extent:12,deep:"#0c4346",shallow:"#398973",kind:2,speed:.48,chop:.52}};function V0(r,e){let t=new Vn(400,256),n={tide:{value:0},chop:{value:0},waterKind:{value:0},daylight:{value:1},sunset:{value:0},reflection:{value:t.texture},reflectionStrength:{value:1},deepWater:{value:new Je},shallowWater:{value:new Je},lamps:{value:Array.from({length:4},()=>new P)},koi:{value:Array.from({length:3},()=>new an)},rain:{value:0}},i=r_(n),s=new Pn,a=new ct().makeScale(1,-1,1).setPosition(0,2*e,0),o=new P(-1,1,1),h=new ct,l=new ct,d=new Je,f=new Je,_=new il("#ffffff",2.6);s.matrixAutoUpdate=!1,s.layers.set(1),_.layers.set(1),r.add(_);let v=!0,M=null,x=new Map;function u(g,S,T,A,R,O){let H=Math.sin(O),U=Math.cos(O),q=Math.hypot(A*H,R*U);n.koi.value[g].set(S+A*U,T+R*H,-A*H/q,R*U/q)}function m(g){return M?(n.tide.value=g*M.speed,M===G0.washitsu&&(u(0,-3.43,8.88,2.91,.87,g*.37+2.52),u(1,-3.05,8.41,2.7,-.72,g*.3+.13),u(2,7.19,7.33,1.43,1.74,g*.35+3.26)),!0):!1}return{setWorld(g,S,T,A,R){if(M=G0[g],!M)return;if(!x.has(g)){let U=n_(M.depth,M.step,M.extent,g==="coastal"),q=new Ht(U,i);q.position.y=e,q.receiveShadow=!0,S.mesh.layers.enable(1),S.glowMesh?.layers.enable(1),S.snowCaps.layers.enable(1),S.group.add(q),x.set(g,q)}let O=A==="rain"||A==="storm",H={night:0,dusk:.64,day:1,dawn:.78}[T];n.waterKind.value=M.kind,m(R),n.rain.value=A==="storm"?1:O?.65:0,n.lamps.value.forEach((U,q)=>{let se=S.lanterns[q];se?U.set(se[0],se[1]-e,se[2]):U.set(0,0,-200)}),n.deepWater.value.set(M.deep),n.shallowWater.value.set(M.shallow),n.daylight.value=H*(O?.57:1),n.sunset.value=T==="dusk"||T==="dawn"?1:0,n.chop.value=M.chop*(O?1.72:1),f.set({day:"#518dc5",dusk:"#c17585",dawn:"#fcaa95",night:"#293b63"}[T]),O&&f.multiplyScalar(.51),v=!0},tick:m,capture(g,S,T=1,A=!1){if(!M||(n.reflectionStrength.value=A?0:T,!n.reflectionStrength.value)||(S.updateMatrixWorld(),!v&&h.equals(S.matrixWorld)&&l.equals(S.projectionMatrix)))return;s.matrix.copy(a).multiply(S.matrixWorld).scale(o),s.projectionMatrix.copy(S.projectionMatrix),s.matrixWorldNeedsUpdate=!0;let R=g.getRenderTarget(),O=g.getClearAlpha(),H=g.shadowMap.needsUpdate;g.getClearColor(d);try{g.shadowMap.needsUpdate=!1,g.setRenderTarget(t),g.setClearColor(f,1),g.render(r,s),h.copy(S.matrixWorld),l.copy(S.projectionMatrix),v=!1}finally{g.setRenderTarget(R),g.setClearColor(d,O),g.shadowMap.needsUpdate=H}},dispose(){t.dispose(),i.dispose();for(let g of x.values())g.geometry.dispose()}}}function j0(r,e){let t=new gn;t.name="preview-courtyard",r.add(t);let n=new Wn(1,1,1),i=-.735,s=V0(t,i+.048),a=(L,ve,j=0)=>{let V=Math.sin(L*127.1+ve*311.7+j*73.9)*43758.5453;return V-Math.floor(V)},o=(L,ve,j=0)=>L>-6.12-j&&L<6.12+j&&ve>-4.72-j&&ve<5.92+j,h=[[7.25,1.25],[8.6,1.25],[9.15,3.6],[8.6,6.4],[9.8,9.2],[13.2,12.6],[18.5,15.2]];function l(L,ve){let j=1/0;for(let V=1;V<h.length;V++){let[Y,Z]=h[V-1],[le,J]=h[V],Ne=le-Y,De=J-Z,be=Math.max(0,Math.min(1,((L-Y)*Ne+(ve-Z)*De)/(Ne*Ne+De*De)));j=Math.min(j,Math.hypot(L-Y-Ne*be,ve-Z-De*be))}return j}let d=new Uint8Array(new Uint32Array([287454020]).buffer)[0]===68;function f(L,ve,j){return d?(4278190080|j<<16|ve<<8|L)>>>0:(L<<24|ve<<16|j<<8|255)>>>0}function _(L,ve){let j=new Je(L),V=new Je(ve),Y=new Je,Z=new Uint32Array(256);for(let le=0;le<256;le++){let J=Y.copy(j).lerp(V,le/255).getHex();Z[le]=f(J>>16&255,J>>8&255,J&255)}return Z}function v(L,ve,j,V,Y,Z,le){for(let J=0;J<Z;J++){let Ne=(V+J)*ve+j;for(let De=0;De<Y;De++)L[Ne+De]=le}}function M(L,ve,j=3){let V=document.createElement("canvas");V.width=V.height=L;let Y=V.getContext("2d"),Z=Y.createImageData(L,L);ve(new Uint32Array(Z.data.buffer),L),Y.putImageData(Z,0,0);let le=new Si(V);return le.colorSpace=Mn,le.wrapS=le.wrapT=Sa,le.repeat.set(j,j),le}let x={},u={meadow:()=>M(512,(L,ve)=>{let j=_("#285d4d","#83a854");for(let V=0;V<ve;V+=4)for(let Y=0;Y<ve;Y+=4){let Z=V/ve*54,le=Y/ve*54,J=.43+Math.sin(Z*.47+le*.16)*.18+Math.cos(le*.37-Z*.29)*.13+a(Z,le)*.14,Ne=J<=0?0:J>=1?255:J*255+.5|0;v(L,ve,V,Y,4,4,j[Ne])}},6),forest:()=>M(512,(L,ve)=>{let j=_("#3b5239","#677d50");for(let V=0;V<ve;V+=4)for(let Y=0;Y<ve;Y+=4){let Z=V/ve*64,le=Y/ve*64,J=.42+Math.sin(Z*.31+le*.25)*.22+Math.cos(Z*.18-le*.27)*.16+a(Z,le,2)*.14,Ne=J<=0?0:J>=1?255:J*255+.5|0;v(L,ve,V,Y,4,4,j[Ne])}},3),alpine:()=>M(512,(L,ve)=>{let j=_("#b4c4d0","#e8eff4");for(let V=0;V<ve;V+=4)for(let Y=0;Y<ve;Y+=4){let Z=V/ve*30,le=Y/ve*30,Ne=.5+Math.sin(Z*.28+le*.19)*.28+Math.cos(le*.31-Z*.14)*.18+a(Z,le,7)*.08,De=Ne<=0?0:Ne>=1?255:Ne*255+.5|0;v(L,ve,V,Y,4,4,j[De])}},2),city:()=>M(256,(L,ve)=>{let j=_("#3b414a","#525a66");for(let V=0;V<ve;V+=4)for(let Y=0;Y<ve;Y+=4){let Z=V%32===0||Y%32===0?.18:0,le=.35+a(V,Y,5)*.35+Z,J=le<=0?0:le>=1?255:le*255+.5|0;v(L,ve,V,Y,4,4,j[J])}},6),zen:()=>M(512,(L,ve)=>{let j=_("#cfc9b7","#e3decb");for(let V=0;V<ve;V+=2)for(let Y=0;Y<ve;Y+=4){let le=(Math.sin(Y/ve*Math.PI*36+Math.sin(V/ve*Math.PI*4)*1.4)*.5+.5)*.72+a(V,Y,9)*.22,J=le<=0?0:le>=1?255:le*255+.5|0;v(L,ve,V,Y,2,4,j[J])}},4),snow:()=>M(256,(L,ve)=>{let j=_("#d8e3e8","#f6f9f7");for(let V=0;V<ve;V+=4)for(let Y=0;Y<ve;Y+=4){let Z=.4+a(V,Y)*.6,le=Z<=0?0:Z>=1?255:Z*255+.5|0;v(L,ve,V,Y,4,4,j[le])}},3)},m=new oi(210,210),g=new jn({roughness:.96}),S=new Ht(m,g);S.rotation.x=-Math.PI/2,S.position.y=i,S.receiveShadow=!0,t.add(S);let T=[n,m],A=[g],R=[],O={};function H(L){let ve=new gn;ve.name=`world-${L}`,ve.visible=!1,t.add(ve);let j=[],V=[],Y=[],Z=[],le=(qe,$e,pe,He,at,xt,Ie,Qe=0,ot=!1)=>j.push({x:qe,y:$e,z:pe,w:He,h:at,d:xt,tint:Ie,angle:Qe,snowCap:ot}),J=(qe,$e,pe,He,at,xt,Ie="#ffe0a1",Qe)=>Y.push({x:qe,y:$e,z:pe,w:He,h:at,d:xt,tint:Ie,daylight:Qe});function Ne(qe,$e){for(let pe=-6.3;pe<=6.35;pe+=.5)for(let He of[-4.88,6.06])le(pe,i+.028,He,.48,.095,.44,a(pe,He)>.5?qe:$e);for(let pe=-4.4;pe<=5.8;pe+=.5)for(let He of[-6.32,6.32])He>0&&pe>-.3&&pe<2.75||le(He,i+.028,pe,.44,.095,.48,qe);le(7.32,-.632,1.25,.64,.19,2.6,$e,0,!0)}function De(qe,$e,pe="#8f7252",He="#6f563d",at="#779267",xt="#8aa376",Ie="#ddb2b0",Qe="#e7c7a0"){le(qe,1.42,$e,2.46,.21,.36,pe,0,!0),le(qe,1.54,$e,2.38,.04,.29,He,0,!0);for(let ot of[-.88,.88])le(qe+ot,1.2,$e+.02,.11,.44,.11,He,0,!0);for(let ot=0;ot<9;ot++){let qt=qe-1.04+ot*.26,Rt=$e+(a(ot,71)-.5)*.18,Pt=.22+a(ot,72)*.24;le(qt,1.58+Pt/2,Rt,.055,Pt,.055,ot%2?at:xt,0,!0),le(qt,1.62+Pt,Rt,.16,.13,.16,ot%3?Ie:Qe,0,!0),le(qt-.07,1.56+Pt*.45,Rt+.02,.1,.075,.085,ot%2?xt:at,0,!0)}le(qe+.56,1.56,$e+.21,.24,.04,.22,He,0,!0),le(qe+.56,1.65,$e+.28,.13,.15,.13,He,0,!0),J(qe+.56,1.76,$e+.28,.1,.13,.1,"#ffdfa0"),le(qe+.56,1.84,$e+.28,.19,.048,.19,He,0,!0)}function be(qe,$e,pe=1,He="#9d9a84",at="#5f4a35",xt="#ffe0a1"){let Ie=i;le(qe,Ie+.1*pe,$e,.49*pe,.2*pe,.49*pe,He,0,!0),le(qe,Ie+.4*pe,$e,.22*pe,.5*pe,.22*pe,at);for(let Qe of[.62,1.08])le(qe,Ie+Qe*pe,$e,.5*pe,.09*pe,.5*pe,at,0,!0);for(let Qe of[-.18,.18])for(let ot of[-.18,.18])le(qe+Qe*pe,Ie+.85*pe,$e+ot*pe,.055*pe,.42*pe,.055*pe,at);J(qe,Ie+.85*pe,$e,.33*pe,.39*pe,.33*pe,xt),V.push([qe,Ie+.85*pe,$e]),le(qe,Ie+1.17*pe,$e,.36*pe,.115*pe,.36*pe,He,0,!0),le(qe,Ie+1.27*pe,$e,.14*pe,.11*pe,.14*pe,at,0,!0)}let _e=["#214f41","#326946","#4a8654","#79a448","#a5bc5d"];function W(qe,$e,pe,He,at,xt){let Ie=xt.length-1;for(let Qe=0;Qe<3;Qe++){let ot=[.73,.92,.63][Qe]*He,qt=qe+(a(at,Qe)-.5)*He*.34,Rt=pe+(a(Qe,at)-.5)*He*.26,Pt=$e+Qe*.39*He,Kt=xt[Math.min(Ie,Qe+(at%3===0?1:0))];le(qt,Pt,Rt,ot*2,He*.49,ot*1.27,Kt,0,!0),le(qt,Pt+.014,Rt,ot*1.32,He*.47,ot*2,Kt,0,!0);for(let w=0;w<6;w++){let dt=w*Math.PI/3+at+Qe,Et=qt+Math.cos(dt)*ot,bn=Rt+Math.sin(dt)*ot,wi=(.29+a(at+w,Qe)*.33)*He,F=Math.min(Ie,Qe+Math.floor(a(at,w,Qe)*2.8));le(Et,Pt+He*(a(w,Qe,at)-.35)*.3,bn,wi,wi*.85,wi,xt[F],0,!0)}}le(qe,$e+He*1.05,pe,.86*He,.24*He,.92*He,xt[Ie-1],0,!0)}function ut(qe,$e,pe,He,at=_e,xt="#714733"){le(qe,i+1.47*pe,$e,.39*pe,2.94*pe,.39*pe,xt),le(qe,i+.37*pe,$e,.53*pe,.74*pe,.53*pe,xt);for(let Ie=0;Ie<4;Ie++){let Qe=Ie*Math.PI/2+He,ot=Math.cos(Qe)*pe,qt=Math.sin(Qe)*pe,Rt=i+(1.23+Ie*.26)*pe;for(let Pt=0;Pt<3;Pt++)le(qe+ot*(.15+Pt*.28),Rt+Pt*.29*pe,$e+qt*(.15+Pt*.28),.39*pe,.42*pe,.39*pe,xt);W(qe+ot*.92,Rt+pe*.87,$e+qt*.92,pe*(.68+a(He,Ie)*.42),He+Ie,at)}W(qe,i+3.02*pe,$e,1.14*pe,He+7,at)}function Ft(qe,$e,pe,He,at=["#2d4e3e","#386049","#477255","#244033","#568160"],xt="#5d4736"){le(qe,i+1.5*pe,$e,.26*pe,3*pe,.26*pe,xt);for(let Ie=0;Ie<7;Ie++){let Qe=(1.88-Ie*.244)*pe,ot=i+(1.22+Ie*.64)*pe,qt=at[Ie%3];le(qe,ot,$e,1.8*Qe,.82*pe,1.18*Qe,qt,0,!0),le(qe,ot+.048,$e,1.2*Qe,.78*pe,1.85*Qe,qt,0,!0);for(let Rt=0;Rt<10;Rt++){let Pt=Rt*Math.PI/5+He+Ie,Kt=qe+Math.cos(Pt)*Qe*.81,w=$e+Math.sin(Pt)*Qe*.81,dt=Qe*(.32+.3*a(Rt,He,Ie));le(Kt,ot-a(He,Ie,Rt)*.24,w,dt,.49*pe,dt,at[(Rt+Ie)%at.length],0,!0)}}le(qe,i+5.65*pe,$e,.32*pe,.65*pe,.32*pe,at[2],0,!0)}function It(qe,$e,pe=1,He=0,at=["#fff1c7","#ff9c84","#ffc342"],xt=i){for(let Ie=0;Ie<3;Ie++){let Qe=qe+(a(Ie,He,2)-.5)*.58*pe,ot=$e+(a(Ie,3,He)-.5)*.48*pe,qt=(.25+a(Ie,He,4)*.27)*pe,Rt=xt+qt;le(Qe,xt+qt/2,ot,.043*pe,qt,.043*pe,"#578446"),le(Qe-.058*pe,xt+qt*.44,ot,.17*pe,.08*pe,.103*pe,"#90b349",He+Ie);let Pt=at[(Ie+Math.floor(He))%at.length];le(Qe,Rt,ot,.23*pe,.1*pe,.1*pe,Pt,0,!0),le(Qe,Rt+.009,ot,.1*pe,.104*pe,.23*pe,Pt,0,!0),le(Qe,Rt+.068*pe,ot,.09*pe,.058*pe,.09*pe,"#f8ad2e")}}function ln(qe,$e,pe,He,at=i,xt=_e){let Ie=at+.11*pe;le(qe,Ie,$e,pe,.32*pe,.85*pe,xt[0],0,!0);for(let Qe=0;Qe<7;Qe++){let ot=Qe*2.4+He,qt=Qe*pe*.082,Rt=(.28+a(He,Qe)*.28)*pe,Pt=(1.18-Qe*.105)*Rt;le(qe+Math.sin(ot)*qt,Ie+Pt*.55,$e+Math.cos(ot)*qt,Rt,Pt,.89*Rt,xt[1+Math.floor(a(Qe,He)*(xt.length-1))],0,!0)}}function fn(qe){V.length&&e?.(ve,V,L==="loft"?4.25:5.6);let $e=new jn({roughness:qe.roughness??.96,metalness:qe.metalness??.02});A.push($e);let pe=new In(n,$e,Math.max(1,j.length)),He=new ct,at=new P,xt=new pn,Ie=new P,Qe=new Je;j.forEach((Et,bn)=>{at.set(Et.x,Et.y,Et.z),Ie.set(Et.w,Et.h,Et.d),xt.setFromAxisAngle(Tn.DEFAULT_UP,Et.angle),pe.setMatrixAt(bn,He.compose(at,xt,Ie)),pe.setColorAt(bn,Qe.set(Et.tint))}),pe.count=j.length,pe.castShadow=!0,pe.receiveShadow=!0,pe.computeBoundingSphere(),ve.add(pe),R.push(pe);let ot=null,qt=null,Rt=null;if(Y.length&&(qt=new An({color:"#ffffff",toneMapped:!1}),A.push(qt),ot=new In(n,qt,Y.length),Y.forEach((Et,bn)=>{at.set(Et.x,Et.y,Et.z),Ie.set(Et.w,Et.h,Et.d),xt.identity(),ot.setMatrixAt(bn,He.compose(at,xt,Ie)),ot.setColorAt(bn,Qe.set(Et.tint))}),ot.computeBoundingSphere(),ve.add(ot),R.push(ot),L==="loft")){let Et=ot.instanceColor,bn=Et.array.slice();Y.forEach((de,Ae)=>{de.daylight&&ot.setColorAt(Ae,Qe.set(de.daylight))});let wi=Et.array.slice(),F;Rt=de=>{if(F===de)return;F=de;let Ae={day:0,dawn:.28,dusk:.73,night:1}[de];for(let Pe=0;Pe<wi.length;Pe++)Et.array[Pe]=lt.lerp(wi[Pe],bn[Pe],Ae);Et.needsUpdate=!0}}let Pt=new Map;j.filter(Et=>Et.snowCap).forEach(Et=>{let bn=`${Et.x.toFixed(1)}:${Et.z.toFixed(1)}`;(!Pt.has(bn)||Pt.get(bn).y<Et.y)&&Pt.set(bn,Et)});let Kt=new jn({color:"#ffffff",roughness:.96});A.push(Kt);let w=new Je("#edf4f6"),dt=new In(n,Kt,Math.max(1,Pt.size));Pt.size===0&&dt.setColorAt(0,w),[...Pt.values()].forEach((Et,bn)=>{at.set(Et.x,Et.y+Et.h/2+.026,Et.z),Ie.set(Et.w*1.01,.064,Et.d*1.01),xt.identity(),dt.setMatrixAt(bn,He.compose(at,xt,Ie)),dt.setColorAt(bn,w)}),dt.count=Pt.size,dt.receiveShadow=!0,dt.computeBoundingSphere(),dt.visible=!1,ve.add(dt),R.push(dt),O[L]={group:ve,mesh:pe,material:$e,glowMesh:ot,glowMat:qt,setWindows:Rt,lanterns:V,snowCaps:dt,animated:Z,textureKey:qe.textureKey,roughness:qe.roughness??.96,lawnTint:qe.lawnTint||"#ffffff",ambientParticleColor:qe.ambientParticleColor||"#ffe4a2",ambientAlwaysOn:!!qe.ambientAlwaysOn}}return{group:ve,box:le,glowBox:J,lanterns:V,animated:Z,foundationBorder:Ne,windowBox:De,stoneLantern:be,broadleafTree:ut,pineTree:Ft,flowerCluster:It,shrub:ln,finalize:fn}}function U(){let L=H("classic");L.foundationBorder("#a09579","#8a836d");let ve=["#d3b998","#e5cda8","#b3aaa0","#d9c8ac"];for(let J=7.2;J<19.5;J+=.54)for(let Ne=-.2;Ne<17;Ne+=.49){let De=l(J,Ne);if(De>1.24||o(J,Ne,.1))continue;let _e=De>.96?.15+a(J,Ne)*.21:.48+a(J,Ne)*.05,W=ve[Math.floor(a(J,Ne,1)*ve.length)];L.box(J,i+.028,Ne,_e,.076,_e*.91,W,(a(J,Ne,23)-.5)*.18,!0)}for(let J of[-1.25,1.25])L.box(9.2+J,i+1.35,3.3,.18,2.7,.18,"#7e5e40",0,!0),L.box(9.2+J,i+1.35,4.4,.18,2.7,.18,"#7e5e40",0,!0),L.box(9.2+J,i+2.72,3.85,.18,.18,1.5,"#8f6c49",0,!0);for(let J=0;J<5;J++)L.box(9.2,i+2.86,3.15+J*.35,3.1,.12,.14,"#9d7954",0,!0);for(let J=0;J<27;J++){let Ne=7.84+J%9*.34,De=3.24+Math.floor(J/9)*.54,be=.33+a(J,78)*.29;if(L.box(Ne,i+2.94,De,be,.21+be*.23,be,J%3?"#598342":"#87ae4b",0,!0),J%3!==0&&L.box(Ne,i+3.16,De,.21,.16,.21,J%2?"#db6883":"#ffa19e",0,!0),!(J<17))for(let _e=0;_e<2+a(J,2)*4;_e++)L.box(Ne+Math.sin(_e)*.056,i+2.92-_e*.17,De+.22,.17,.21,.16,_e%3?"#538044":"#d77796")}L.box(9.2,i+2.54,3.85,.05,.32,.05,"#4b3b2d"),L.glowBox(9.2,i+2.34,3.85,.21,.27,.21,"#ffe2a2"),L.lanterns.push([9.2,i+2.34,3.85]),L.box(9.2,i+2.46,3.85,.24,.05,.24,"#5d4834");let j=["#914852","#c55e77","#e78389","#f7aba1","#ffd1b2"],V=["#765a2f","#b5722b","#e9a735","#ffca49","#ffda72"],Y=["#174144","#235852","#286957","#438567","#60965e"];for(let J=0;J<16;J++){let Ne=-20+J%8*4.75,De=-15-a(J,91)*6;L.broadleafTree(J<8?Ne:De,J<8?De:Ne,1.35+a(J,73)*.82,J+14,Y)}for(let[J,Ne,De,be,_e]of[[-9.7,-4.8,1.22,1],[-5.7,-10.8,1.32,2],[-9.1,-9.2,1.55,11,Y],[.3,-10.4,1.26,8],[5.7,-10.5,1.36,3,Y],[8.9,-5.5,1.56,4],[-10.7,1.5,1.62,6,j],[-13.1,6.2,1.24,5],[13.1,-.4,1.58,9],[-8.8,4.6,.91,10],[7.8,-6.4,1.05,41,V],[-8.6,-1.1,1.06,42]])L.broadleafTree(J,Ne,De,be,_e);for(let J=0;J<72;J++){let Ne=-10+J%24*.91,De=7.72+a(J,44)*3.5,be=J<24?Ne:J<48?-De:De,_e=J<24?-De:Ne;l(be,_e)<1.5||be<-6&&_e>5||L.shrub(be,_e,1.1+a(J,61)*1.75,J,i,J%3?void 0:Y)}for(let J=0;J<55;J++){let Ne=J<28,De=Ne?-6.38+J*.47:J<42?-6.72:6.73,be=Ne?6.59:-4.71+(J<42?J-28:J-42)*.8;if(!Ne&&De>0&&be>-.9&&be<3.23)continue;let _e=.54+a(J,37)*.79,W=De+(a(J,6)-.5)*.36,ut=be+(a(J,2)-.5)*.29;L.shrub(W,ut,_e,J),L.flowerCluster(W,ut,.84+a(J,53)*.35,J,J%4?void 0:["#8f79d9","#e3c8ff","#b38bde"],i+.28*_e),Ne&&J%3===0&&L.shrub(De,be+.6,.54+a(J,52)*.6,J+30,i,Y)}for(let[J,Ne,De]of[[-4.2,9.4,1.38],[.4,11.1,1.25],[5.3,8.68,.8],[11.56,6.4,1.48]])for(let be=0;be<12;be++){let _e=J+(a(be,73)-.5)*3.7,W=Ne+(a(be,74)-.5)*2.3;L.shrub(_e,W,De*(.6+a(be,47)),be,i,be%2?Y:void 0),L.flowerCluster(_e,W,1.15,be,void 0,i+De*.33)}for(let J=0;J<320;J++){let Ne=a(J,1)*26-12,De=a(J,2)*22-9;if(!(o(Ne,De,.62)||l(Ne,De)<1.25)){J%4===0&&L.flowerCluster(Ne,De,.61,J);for(let be=0;be<3;be++){let _e=.08+a(Ne,De,be)*.15;L.box(Ne+be*.1,i+_e/2,De+be%2*.09,.075,_e,.088,be%2?"#92ad58":"#577f48")}}}let Z=-7.63,le=6.94;L.box(Z,i+.025,le,2.45,.055,1.42,"#aaa58f",0,!0);for(let J=0;J<3;J++)L.box(Z,i+.5,le+(J-1)*.31,2.11,.095,.29,J%2?"#ad7550":"#cb9463",0,!0);for(let J of[-.91,.91])L.box(Z+J,i+.65,le-.41,.13,1.3,.13,"#674132"),L.box(Z+J,i+.39,le+.38,.13,.74,.13,"#674132"),L.box(Z+J,i+.79,le,.18,.09,.98,"#bd8453",0,!0);for(let J=0;J<3;J++)L.box(Z,i+.86+J*.18,le-.42,2.12,.136,.11,"#c58b5b",0,!0);L.box(Z+.45,i+.63,le,.58,.16,.61,"#cc6c4a",0,!0),L.stoneLantern(-5.64,7.24,1.24),L.stoneLantern(.05,7.16,1.04),L.stoneLantern(5.68,6.55,1.08),L.stoneLantern(7.24,-1.1,1.2),L.stoneLantern(-7.1,3.6,1.3),L.stoneLantern(-10.55,4.05,1),L.stoneLantern(8.55,2.1,.92),L.stoneLantern(11.95,11.45,.88),L.stoneLantern(-4.55,-5.35,.82),L.windowBox(-3.6,-4.78);for(let J of[-1,1]){let Ne=J<0?-5.1:-2.05;for(let De=0;De<8;De++){let be=1.75+De*.3,_e=-4.65+(a(De,J+80)-.5)*.05;L.box(Ne+J*.03,be,_e,.15,.11,.07,De%2?"#6f8b60":"#7e9a69",0,!0),De%3===1&&L.box(Ne+J*.02,be+.06,_e+.02,.11,.08,.06,"#d9b47e",0,!0)}}for(let J=0;J<13;J++){let Ne=-10.5+J*1.48;if(L.box(Ne,i+.54,-7.1,.11,1.08,.11,"#c2bfa6"),J<12)for(let De of[.36,.77])L.box(Ne+.74,i+De,-7.1,1.47,.095,.085,"#d2ceb5",0,De>.5)}L.finalize({textureKey:"meadow",roughness:.96,ambientParticleColor:"#ffe4a2"})}function q(){let L=H("cabin");L.foundationBorder("#73795e","#5b624b");for(let j=-40;j<=40;j++)for(let V=-35;V<=35;V++){let Y=j*.41,Z=V*.41,le=gl(Y,Z);if(le<-.36||le>.21||Y>6&&Math.abs(Z-1.25)<1.2)continue;let J=a(j,V,12);if(J<.18)continue;let Ne=.12+J*.32,De=J>.75?"#747d6c":"#515f55";L.box(Y,i+Ne/2,Z,.435,Ne,.435,De,0,!0),le<=0&&J>.57&&(L.box(Y,i+Ne,Z,.407,.085,.414,"#779a41",0,!0),J>.78&&L.shrub(Y,Z,.46,j,i+Ne))}for(let[j,V]of[[-5.68,8.33],[-3.91,9.54],[-1.9,8.26],[.45,9],[9.15,4.47],[9.22,-.75]])for(let Y=0;Y<3;Y++){let Z=.51-Y*.109;L.box(j+Y*.28,i+.07,V-Y*.18,Z,Z*.63,Z,Y?"#586460":"#8d968b",0,!0),L.box(j+Y*.28,i+.054,V-Y*.18+Z*.49,Z*1.1,.024,.065,"#c8f5e6")}for(let j=0;j<15;j++){let V=7.09+j*.337,Y=i+.18+Math.sin(j/14*Math.PI)*.41;L.box(V,Y,1.25,.324,.15,1.93,j%3?"#aa6a3e":"#bb8551",0,!0);for(let Z of[.35,2.15])j%2===0&&(L.box(V,Y+.236,Z,.111,.829,.116,"#633c2a"),L.box(V,Y+.67,Z,.163,.088,.171,"#cc8944",0,!0)),L.box(V,Y+.52,Z,.349,.114,.128,"#864a2c",0,!0)}for(let[j,V,Y,Z]of[[-9.5,-5.2,1.35,1],[-6.2,-9.6,1.5,2],[-3.2,-10.8,1.3,3],[.8,-9.8,1.45,4],[5.2,-9.2,1.55,5],[9.8,-8.5,1.4,6],[-12.5,-1.8,1.45,7],[-11.2,3.8,1.25,8],[-14.8,8.2,1.35,9],[14.8,-3.5,1.45,10],[16.2,2.8,1.55,11],[14.5,8.5,1.35,12],[-16.5,-11.5,2,13],[-8.5,-16.5,2.1,14],[2.5,-17.5,2.2,15],[13.5,-14.5,2,16],[-19.5,1.5,1.85,17],[19.8,-7.2,1.9,18]])L.pineTree(j,V,Y,Z);L.broadleafTree(-7.6,-7.8,1.05,21,["#658852","#88a45c","#c8a45a","#527345","#a99953"],"#d7d0be"),L.broadleafTree(7.8,-6.2,.95,22,["#587d4b","#779759","#bd9852","#47693f"],"#d7d0be");let ve=["#203d35","#2e5b40","#4a743f","#6d8e45","#8ba44d"];for(let j=0;j<38;j++){let V=-7.5+j*.41,Y=6.25+a(j,7)*.68;L.shrub(V,Y,.6+a(j,93)*.49,j,i,ve),j%3===0&&L.flowerCluster(V,Y,.76,j,["#ecc16b","#d7ddac","#ffa57b"],i+.25)}for(let j=0;j<32;j++){let V=j%2?-7.8:7.83,Y=j*.46-8;V>0&&Y>-.6&&Y<2.97||gl(V,Y)>-.33||L.shrub(V,Y,(V>0?.67:1.24)+a(j,117)*.72,j,i,ve)}for(let[j,V]of[[-7.2,3.2],[-6.8,3.6],[-4.4,6.61],[2.4,6.97],[7.4,4.4],[-7.4,-3.2]])for(let Y=0;Y<3;Y++){let Z=j+Y*.31,le=V+Y%2*.29,J=.47+a(Y,V)*.43;L.box(Z,i+J/2,le,.112,J,.12,"#e6dec8"),L.box(Z,i+J,le,.38,.16,.38,"#d33e28",0,!0),L.box(Z,i+J+.116,le,.256,.112,.256,"#ef6941",0,!0),L.box(Z+.054,i+J+.18,le+.048,.082,.045,.071,"#fff3d8")}for(let j=0;j<3;j++)for(let V=0;V<5-j;V++){let Y=-7.69+(V+j*.5)*.32,Z=i+.17+j*.32;L.box(Y,Z,5.1,.315,.31,1.41,"#774332",0,!0),L.box(Y,Z,5.817,.25,.25,.035,"#c19961"),L.box(Y,Z,5.849,.108,.12,.033,"#965933")}L.stoneLantern(-3.1,6.81,1.23,"#64513a","#322824","#ffb147"),L.stoneLantern(4.7,6.89,1.3,"#64513a","#322824","#ffb147"),L.stoneLantern(-7.4,6.2,.95,"#7d8274","#4f4030","#ffd98a"),L.stoneLantern(7.7,-.4,.9,"#7d8274","#4f4030","#ffd98a"),L.stoneLantern(12.6,2.7,.9,"#7d8274","#4f4030","#ffd98a"),L.stoneLantern(-4.4,-5.6,.85,"#7d8274","#4f4030","#ffd98a"),L.windowBox(-3.6,-4.78,"#6f5036","#4c3624","#4c7548","#6f925b","#e8c488","#d78b72");for(let j=0;j<160;j++){let V=a(j,41)*30-15,Y=a(j,42)*28-13;if(o(V,Y,.7)||gl(V,Y)>-.18)continue;let Z=.2+a(j,43)*.28;L.box(V,i+Z/2,Y,.22,Z,.22,j%3?"#4b6f47":"#648653",a(j,44),!0),j%9===0&&L.flowerCluster(V,Y,.65,j,["#f0dca8","#e5c19c","#d8e5b8"])}L.finalize({textureKey:"forest",roughness:.98,ambientParticleColor:"#c8f09c",ambientAlwaysOn:!0})}function se(){let L=H("coastal");for(let Z=-19;Z<=19;Z++)for(let le=-16;le<=16;le++){let J=Z*.49,Ne=le*.49,De=kp(J,Ne),be=o(J,Ne,.32)||J<-5&&J>-8.16&&Ne>4.18&&Ne<6.77;if(De>.18&&!be)continue;let _e=be||De<-.95?.42:De<-.24?.235:.133,W=De<-.24?"#ebd19e":"#d3ac79";L.box(J,i+_e/2,Ne,.49,_e,.49,_e<.4?W:a(J,Ne)>.5?"#e6e3d3":"#d6d4c3",0,!0)}L.foundationBorder("#dcdad0","#c9cfc7");for(let Z=0;Z<14;Z++){let le=7.1+Z*.62;if(L.box(le,i+.44,1.25,.52,.1,2.35,Z%2?"#cbb28c":"#bfa37a",0,!0),Z%3===0)for(let J of[-1.05,1.05])L.box(le,i+.46,1.25+J,.16,1.12,.16,"#856a4c",0,!0),L.box(le,i+1.04,1.25+J,.2,.08,.2,"#f4f2e8",0,!0)}for(let Z of[-1.05,1.05])L.box(11.1,i+.86,1.25+Z,8.2,.05,.05,"#dfd3b8");for(let Z=-4.35;Z<=4.4;Z+=1.45)L.box(Z,i+.78,-6.2,.24,.76,.24,"#f4f3ea",0,!0),Z<4.2&&L.box(Z+.72,i+1.12,-6.2,1.46,.12,.22,"#4e869c",0,!0);let[ve,j]=Gh;for(let Z=-2;Z<=2;Z++)for(let le=-2;le<=2;le++){let J=Math.hypot(Z,le);if(J>2.35)continue;let Ne=.3+(2.5-J)*.34;L.box(ve+Z*.73,i+Ne/2,j+le*.73,.747,Ne,.747,(Z+le)%2?"#7f8689":"#6c757a",0,!0)}for(let Z=0;Z<7;Z++){let le=1.3-Z*.074;L.box(ve,i+1.04+Z*.526,j,le,.53,le,Z%2?"#ca3935":"#fff2d5"),(Z===2||Z===4)&&L.box(ve,i+1.04+Z*.526,j+le/2,.22,.3,.04,"#344e5c")}L.box(ve,i+4.49,j,1.46,.143,1.46,"#34536a",0,!0),L.glowBox(ve,i+4.89,j,.75,.64,.75,"#ffe898"),L.lanterns.push([ve,i+4.89,j]);for(let Z of[-1,1])for(let le of[-.39,.39])L.box(ve+Z*.39,i+4.89,j+le,.068,.68,.068,"#22455a");L.box(ve,i+5.31,j,1.21,.23,1.21,"#bd3b35",0,!0),L.box(ve,i+5.53,j,.74,.26,.74,"#d94d3b",0,!0),L.box(ve,i+5.81,j,.19,.36,.19,"#34536a",0,!0);for(let[Z,le,J]of zp)L.box(Z,i+.65*J,le,2.2*J,1.3*J,1.8*J,"#818a8e",.3,!0),L.box(Z+.4*J,i+1.2*J,le-.3*J,1.2*J,.9*J,1.2*J,"#949ca0",.2,!0);for(let[Z,le,J,Ne]of[[-6.76,-3.62,.95,31],[-7.5,4.8,.9,32],[6.6,-4.24,1,33]])L.broadleafTree(Z,le,J,Ne,["#58856d","#6e9a81","#85ab92","#476e5c"],"#9c8d74");let V=["#21535c","#328478","#54a17d","#76b092"];for(let Z=0;Z<23;Z++){let le=Z*.49-5.27,J=6.57-.018*le*le;L.box(le,i+.192,J,.49,.384,.61,"#dab988",0,!0),L.shrub(le,J,.56+.32*a(Z,74),Z,i+.426,V),L.flowerCluster(le,J,.86,Z+70,["#ee4973","#fff0dd","#ee778e"],i+.58)}for(let Z of[-3.67,3.92,6.8]){let le=Z>5?-1.42:6.37-.018*Z*Z;L.stoneLantern(Z,le,1.34,"#f3ebda","#28566a","#ffe5a2")}L.box(-7.1,i+.55,6.2,1.9,.12,.9,"#f3eee2",-.22,!0),L.box(-7.8,i+.78,6.05,.5,.42,.88,"#568fa4",-.22,!0),L.box(-6.6,i+1.45,6.36,.1,2.3,.1,"#c7ab82");for(let Z=-3;Z<=3;Z++)for(let le=-3;le<=3;le++){if(Math.hypot(Z,le)>3.3)continue;let J=Math.hypot(Z,le)*.08;L.box(-6.6+Z*.34,i+2.65-J,6.36+le*.34,.34,.1,.34,(Math.abs(Z)+Math.abs(le))%2?"#f6f2e8":"#4b8ea4",0,!0)}L.stoneLantern(7.8,-.35,.9,"#ebe8dc","#4a7f94","#ffe7a8"),L.stoneLantern(14.5,2.4,.85,"#ebe8dc","#4a7f94","#ffe7a8"),L.windowBox(-3.6,-4.78,"#5e8d9b","#3d6f84","#5c8c72","#7aa68d","#e37c8b","#f6f2e8");function Y(Z,le,J,Ne,De="#e7e2d5",be="#ffffff"){let _e=new gn;_e.position.set(Z,i+.12,le);let W=new jn({roughness:.7});A.push(W);let ut=[[0,.12,0,1.76,.35,.71,De],[0,.28,0,1.99,.2,.74,"#a44332"],[0,.42,0,1.63,.1,.68,"#efd3a0"],[.035,1.5,0,.074,2.25,.074,"#8b6d4c"],[.24,2.54,0,.39,.139,.08,"#e6502c"]];for(let pe=0;pe<8;pe++){let He=.89-pe*.107;ut.push([.119+He/2,.643+pe*.239,0,He,.24,.088,be]),pe<6&&ut.push([-.06-He*.44,.642+pe*.239,0,He*.88,.24,.088,pe===1?"#297d98":"#f3cc87"])}let Ft=new In(n,W,ut.length),It=new ct,ln=new P,fn=new pn,qe=new P,$e=new Je;ut.forEach((pe,He)=>{ln.set(pe[0]*J,pe[1]*J,pe[2]*J),qe.set(pe[3]*J,pe[4]*J,pe[5]*J),Ft.setMatrixAt(He,It.compose(ln,fn,qe)),Ft.setColorAt(He,$e.set(pe[6]))}),Ft.castShadow=!0,_e.add(Ft),L.group.add(_e),R.push(Ft),L.animated.push({update(pe){_e.position.y=i+.034+Math.sin(pe*1.4+Ne)*.043,_e.rotation.z=Math.sin(pe*1.1+Ne)*.06,_e.rotation.y=Math.sin(pe*.25+Ne)*.15+.27}})}Y(-18.7,-9.35,.97,.4),Y(5.46,-15.71,1.18,2.2,"#c86c5a","#faf5ea"),Y(9.5,13.8,.92,4.1),L.finalize({roughness:.72,ambientParticleColor:"#e8fbff",ambientAlwaysOn:!0})}function te(){let L=H("french");for(let be=-8.2;be<=9.2;be+=.92)for(let _e=-7;_e<=8.2;_e+=.92){let W=Math.hypot((be-.4)/8.8,(_e-.5)/7.8)+(a(be,_e,25)-.5)*.14;if(W>1.03)continue;let ut=W>.84?.28:.48,Ft=W>.88?"#8e96a1":a(be,_e)>.5?"#d8d1c2":"#cbc4b4";L.box(be,i+ut/2,_e,.94,ut,.94,Ft,0,!0)}L.foundationBorder("#d9d2c3","#c8c0b0");let ve=["#243858","#2e515b","#447075","#6c9895"];for(let be of[-4.8,-3.51,-.35,.94,2.23,3.52,4.81]){let _e=6.57-be*be*.017;L.box(be,i+.67,_e,.18,.77,.23,"#ded4ba",0,!0),L.box(be,i+1.086,_e,.289,.107,.31,"#b19568",0,!0),L.shrub(be+.164,_e+.171,.82,be,i+.33,ve),L.flowerCluster(be,_e+.174,.867,be+8,["#ffeaec","#cf80a3","#9898ff"],i+.56),!(be===-3.51||be===4.81)&&L.box(be+.645,i+.963,_e-.022*be,1.31,.112,.169,"#eae0c8",.034*be,!0)}for(let be of[-2.72,3.43])L.stoneLantern(be,6.94,1.52,"#e6dfd0","#7f684d","#ffe390");for(let be=-7.2;be<=7.4;be+=1.2)L.box(be,i+.82,-5.9,.22,.84,.22,"#eee7d8",0,!0),be<7&&L.box(be+.6,i+1.24,-5.9,1.22,.12,.26,"#f4ede0",0,!0);for(let be=-5.4;be<=6.2;be+=1.25)L.box(-7.2,i+.82,be,.22,.84,.22,"#eee7d8",0,!0),be<5.6&&L.box(-7.2,i+1.24,be+.62,.26,.12,1.26,"#f4ede0",0,!0);for(let be=0;be<6;be++)L.box(7.2+be*.55,i+.46,1.25,.5,.14,2.5,be%2?"#ded7c7":"#d0c8b8",0,!0);L.box(9.6,i+.92,.45,.12,.95,.12,"#5c4b3c"),L.box(9.6,i+1.46,.45,.18,.18,.95,"#cfa75f",-.45),L.box(9.6,i+1.48,.9,.24,.24,.2,"#a98142",-.45);function j(be,_e,W,ut,Ft){let ln=Math.floor(ut/1.15);for(let fn=0;fn<ln;fn++){let qe=1-fn/ln,$e=W*qe,pe=i+.55+fn*1.12,He=fn>ln*.58;for(let at=-$e;at<=$e;at+=1.65)for(let xt=-$e;xt<=$e;xt+=1.65){if(Math.hypot(at,xt)>$e*(.85+a(at+Ft,xt,fn)*.28))continue;let Qe=He?a(at,xt,fn)>.35?"#edf3f7":"#dbe6ee":fn>ln*.32?a(at,xt,fn)>.5?"#7b8796":"#6a7788":a(at,xt,fn)>.5?"#5b7167":"#4d635b";L.box(be+at,pe,_e+xt,1.65*1.04,1.18,1.65*1.04,Qe,0,He)}}}j(-16.5,-18.5,8.2,7.5,1),j(-3.2,-23.5,9.8,10.4,2),j(12.8,-19.5,8.8,12.5,3),j(-19.6,-3.25,7.2,7.32,4),j(15.7,-7.2,7.6,9.47,5);for(let[be,_e,W,ut]of[[-7.2,-4.8,1.05,51],[-7.5,4.6,.95,52],[7.2,-5.2,1.1,53],[-5.2,-8.2,.85,54]])L.pineTree(be,_e,W,ut,["#3a5a52","#4c6d63","#608174","#2f4a44"],"#675748");L.stoneLantern(-6.8,6.2,.95,"#e6dfd0","#9c876a","#ffe6b0"),L.stoneLantern(8.6,2.4,.9,"#e6dfd0","#9c876a","#ffe6b0"),L.stoneLantern(-4.2,-5.6,.85,"#e6dfd0","#9c876a","#ffe6b0"),L.windowBox(-3.6,-4.78,"#d9c7a9","#b59b77","#678572","#84a08b","#f3e8d8","#d7a6ab");let V=new jn({color:"#f5f8fb",roughness:1,transparent:!0,opacity:.78,depthWrite:!1});A.push(V);let Y=[];for(let be=0;be<42;be++){let _e=be/42*Math.PI*2,W=10.8+a(be,101)*14;Y.push({x:Math.cos(_e)*W,y:i+.08+(a(be,102)-.37)*(Math.sin(_e)>0?.94:2.2),z:Math.sin(_e)*W,sx:3.4+a(be,103)*3.8,sy:.7+a(be,104)*.8,sz:2.2+a(be,105)*2.6,speed:.2+a(be,106)*.35,phase:a(be,107)*6.28})}let Z=new In(n,V,Y.length);L.group.add(Z),R.push(Z);let le=new ct,J=new P,Ne=new pn,De=new P;L.animated.push({update(be,_e){V.color.set(_e==="night"?"#5a7290":_e==="dusk"?"#f4c8b6":_e==="dawn"?"#f5e3d6":"#f5f8fb"),Y.forEach((W,ut)=>{J.set(W.x+Math.sin(be*W.speed+W.phase)*1.4,W.y+Math.cos(be*.3+W.phase)*.18,W.z),De.set(W.sx,W.sy,W.sz),Z.setMatrixAt(ut,le.compose(J,Ne,De))}),Z.instanceMatrix.needsUpdate=!0}}),L.finalize({textureKey:"alpine",roughness:.92,ambientParticleColor:"#fff2d2",ambientAlwaysOn:!0})}function Q(){let L=H("loft");H0(L,a,e),L.finalize({textureKey:"city",roughness:.88,metalness:.06,ambientParticleColor:"#ffd892",ambientAlwaysOn:!0})}function ne(){let L=H("washitsu");L.foundationBorder("#9c9884","#8c8875");for(let j=0;j<11;j++){let V=7.4+j*.72,Y=1.25+Math.sin(j*.55)*.9;L.box(V,i+.04,Y,.58,.09,.48,j%2?"#8b8d83":"#7c7f76",j*.2,!0)}for(let j=-22;j<=26;j++)for(let V=10;V<=27;V++){let Y=j*.405,Z=V*.405,le=Hp(Y,Z);if(le<-.42||le>.142||o(Y,Z,.3)||Y>.79&&Y<2.89)continue;let J=a(j,V,31),Ne=.12+J*.29;L.box(Y,i+Ne/2,Z,.401,Ne,.399,J<.48?"#757e76":"#565e59",0,!0),le<-.13&&J>.56&&L.shrub(Y,Z,.67,j,i+Ne)}for(let[j,V,Y]of[[-6.36,8.4,.97],[-5.79,8.07,.65],[-2.98,7.61,1.06],[-2.36,7.37,.62],[-1.05,9.25,.92],[3.8,8.4,.84],[7.85,6.96,1.24],[8.51,6.51,.85],[6.67,8.72,1]]){for(let Z=-1;Z<=1;Z++){let le=(Z?.37:.57)*Y;L.box(j,i+.063,V+Z*.175*Y,le,.024,.182*Y,"#619747")}if(!(Y<.9)){for(let Z of[-1,1])L.box(j+Z*.087,i+.135,V,.129,.11,.13,"#f57d91"),L.box(j,i+.152,V+Z*.09,.129,.122,.109,"#ffc0bb");L.box(j,i+.19,V,.1,.082,.096,"#ffcf5c")}}for(let j=0;j<=16;j++){let V=j/16,Y=6.31+V*4.76,Z=i+.237+2.03*V*(1-V);(j===0||j===16)&&L.box(1.82,i+.098,Y,1.84,.196,.61,"#767569",0,!0),L.box(1.82,Z,Y,1.61,.159,.287,j%3?"#ac3723":"#c64628",0,!0);for(let le of[1.06,2.58])j%4===0&&(L.box(le,Z+.255,Y,.113,.817,.118,"#982f25"),L.box(le,Z+.688,Y,.164,.126,.164,"#332e30",0,!0),L.box(le,Z+.776,Y,.078,.077,.078,"#e7b451")),L.box(le,Z+.475,Y,.127,.142,.324,"#d8502a",0,!0)}for(let j=0;j<30;j++){let V=-10.2+j%15*1.35,Y=j<15?-7.21:-10.5;L.shrub(V,Y,2.37,j)}for(let j=0;j<17;j++){let V=j*.701-6.9;(V<.5||V>3.14)&&L.shrub(V,6.14,.56+.44*a(j,29),j)}function ve(j,V,Y,Z){let le=Math.floor(Y/.65);for(let J=0;J<le;J++)if(L.box(j,i+.32+J*.65,V,.14,.61,.14,J%2?"#698a52":"#77995e"),L.box(j,i+.62+J*.65,V,.17,.05,.17,"#93ad76"),J>le-5)for(let Ne=0;Ne<4;Ne++){let De=Z+Ne*Math.PI/2+J;for(let be of[.24,.52,.81])L.box(j+Math.cos(De)*be,i+.52+J*.65-be*.32,V+Math.sin(De)*be,.437,.137,be<.8?.315:.197,Ne%2?"#588044":"#96ae50",-De,!0)}}for(let j=0;j<42;j++){let V=j%3,Y,Z;V===0?(Y=-10.5+a(j,61)*20,Z=-7.2-a(j,62)*5.2):V===1?(Y=-8.2-a(j,63)*4.6,Z=-6+a(j,64)*13.5):(Y=8.4+a(j,65)*4.5,Z=-6.5+a(j,66)*5.2),ve(Y,Z,3.8+a(j,67)*3.4,j)}L.broadleafTree(-10.7,1.23,1.34,77,["#b84f3f","#cc664b","#d98256","#9a3f34","#e3a26b"],"#5c4738"),L.broadleafTree(8.2,-5.56,1.38,78,["#b84f3f","#cc664b","#d98256","#9a3f34"],"#5c4738");for(let[j,V,Y]of[[-3.34,6.25,.64],[-7.1,7.02,.9],[-8.2,7.2,1.15]])L.box(j,i+.36*Y,V,1.1*Y,.72*Y,.85*Y,"#777b74",.3,!0),L.box(j,i+.74*Y,V,.8*Y,.1*Y,.62*Y,"#658454",.3,!0);L.stoneLantern(-4.19,6.35,1.17,"#969688","#55564d","#ffdaa0"),L.stoneLantern(3.35,6.71,1.3,"#969688","#55564d","#ffdaa0"),L.stoneLantern(8.5,4.6,.95,"#a8a596","#7a796e","#ffdfa2"),L.stoneLantern(-7.4,5.4,1,"#a8a596","#7a796e","#ffdfa2"),L.stoneLantern(-4.5,-5.6,.88,"#a8a596","#7a796e","#ffdfa2"),L.windowBox(-3.6,-4.78,"#997b4c","#635b3e","#5d7d4b","#789862","#d96b52","#f0e2c6"),L.finalize({textureKey:"zen",roughness:.97,ambientParticleColor:"#ffdca0"})}let oe=document.createElement("canvas");oe.width=oe.height=32;let he=oe.getContext("2d"),K=he.createRadialGradient(16,16,1,16,16,15);K.addColorStop(0,"rgba(255,255,230,1)"),K.addColorStop(.35,"rgba(255,232,165,0.85)"),K.addColorStop(1,"rgba(255,210,120,0)"),he.fillStyle=K,he.fillRect(0,0,32,32);let fe=new Si(oe),me=42,ze=[],Oe=[],ue=new Float32Array(me*3);for(let L=0;L<me;L++){let ve,j,V=0;do L<18?(ve=-7+a(L,61)*16,j=6.8+a(L,62)*6.5):L<30?(ve=-14+a(L,63)*8,j=-5+a(L,64)*14):(ve=6.8+a(L,65)*8,j=-4+a(L,66)*14);while(o(ve,j,.5)&&++V<12);let Y=i+.55+a(L,67)*2.1;ze.push(ve,Y,j),Oe.push(a(L,68)*Math.PI*2),ue[L*3]=ve,ue[L*3+1]=Y,ue[L*3+2]=j}let xe=new Nt;xe.setAttribute("position",new on(ue,3).setUsage(Dh));let Re=new Qr({map:fe,color:"#ffe4a2",size:4.8,sizeAttenuation:!1,transparent:!0,opacity:.85,depthWrite:!1,blending:Us}),Ue=new es(xe,Re);Ue.frustumCulled=!1,Ue.visible=!1,t.add(Ue),T.push(xe),A.push(Re);function We(L){let ve=xe.attributes.position;for(let j=0;j<me;j++){let V=Oe[j];ve.array[j*3]=ze[j*3]+Math.sin(L*.45+V)*.42,ve.array[j*3+1]=ze[j*3+1]+Math.sin(L*.62+V*1.7)*.24,ve.array[j*3+2]=ze[j*3+2]+Math.cos(L*.38+V*2.1)*.36}ve.needsUpdate=!0,Re.opacity=.55+.3*Math.sin(L*.9)}let je=new jn({color:"#9fbcc3",roughness:.18,metalness:.12,transparent:!0,opacity:.58});A.push(je);let D=[[8.7,6.5,.8],[10.9,10.6,1.1],[7.7,3.2,.7],[-8.2,6.9,1.2],[3.8,8.8,.7],[-4.5,9.8,.9],[11.8,-.7,1.1],[-8.7,-.9,.8],[13,7.6,.9],[5.2,-6.2,.8]],I=new In(n,je,D.length*3),ie=new ct,X=new P,C=new pn,B=new P;D.forEach(([L,ve,j],V)=>{for(let Y=0;Y<3;Y++)X.set(L+(Y-1)*.23*j,i+(l(L,ve)<1.1?.064:.015),ve+Y%2*.17),B.set((Y===1?1.25:.75)*j,.01,.42*j),I.setMatrixAt(V*3+Y,ie.compose(X,C,B))}),I.computeBoundingSphere(),t.add(I),R.push(I);let $=new jn({color:"#edf3ef",roughness:1,transparent:!0,opacity:.66,depthWrite:!1});A.push($);let ee=new In(n,$,15);[[-19,9.5,-27],[-3,12.5,-32],[19,11.2,-25]].forEach(([L,ve,j],V)=>{for(let Y=0;Y<5;Y++)X.set(L+(Y-2)*1.7,ve+Y%2*.55,j+Y%3*.35),B.set(3,.58+a(V,Y)*.55,1.6),ee.setMatrixAt(V*5+Y,ie.compose(X,C,B))}),ee.computeBoundingSphere(),t.add(ee),R.push(ee);let Te=new An({color:"#d6e7f1",transparent:!0,opacity:.6,depthWrite:!1});A.push(Te);let we=new In(n,Te,640);we.instanceMatrix.setUsage(Dh),we.frustumCulled=!1,t.add(we),R.push(we);let re=new P(0,0,1),Me=Array.from({length:640},(L,ve)=>{let j,V,Y=0;do j=a(ve,11,Y)*40-19,V=a(ve,12,Y++)*40-17;while(o(j,V,.8));return{x:j,z:V,phase:a(ve,13),size:.72+a(ve,14)*.55}}),Se={classic:U,cabin:q,coastal:se,french:te,loft:Q,washitsu:ne},ge="clear",Ee="day",Le="",Ve=0,et=0;function tt(L){let ve=ge==="snow",j=ve?.072:ge==="storm"?.94:.66;for(let V=0;V<et;V++){let Y=Me[V],Z=(Y.phase+L*j)%1;X.set(Y.x+(ve?Math.sin(L*.8+V)*.18:0),i+.06+(1-Z)*10.5,Y.z),ve?(B.setScalar(.066*Y.size),C.setFromAxisAngle(Tn.DEFAULT_UP,L*.22+V)):(B.set(.017,(ge==="storm"?.52:.35)*Y.size,.017),C.setFromAxisAngle(re,-.12)),we.setMatrixAt(V,ie.compose(X,C,B))}we.instanceMatrix.needsUpdate=!0}function ht(){let L=O[Le]||O.classic;for(let[be,_e]of Object.entries(O))_e.group.visible=be===Le;let ve=ge==="snow",j=["rain","storm"].includes(ge),V=Ee==="night",Y=["cloudy","rain","storm","snow","mist"].includes(ge),Z=Le==="coastal",le=Le==="loft";S.position.y=le?-10.5:i,s.setWorld(Le,L,Ee,ge,Ve),S.visible=!Z;let J=ve?"snow":L.textureKey;S.visible&&u[J]&&(x[J]??(x[J]=u[J]()),g.map||(g.needsUpdate=!0),g.map=x[J]);let Ne=ve?"#ffffff":j?"#a2b9bc":ge==="mist"?"#d7e2db":V&&Le==="french"?"#6c7f99":V&&le?"#4e5663":L.lawnTint;g.color.set(Ne),g.roughness=j?.62:.96,L.material.color.set(j?"#b5c5ca":"#ffffff"),L.material.roughness=j?Math.max(.55,L.roughness-.25):L.roughness,L.snowCaps.visible=ve,L.glowMesh&&(L.glowMesh.visible=!0,L.glowMat.color.set(V||le?"#ffffff":Ee==="dusk"?"#fff2d8":"#d8d0be"),L.setWindows?.(Ee)),I.visible=j&&!Z,I.position.y=le?-10.5-i:0,ee.visible=Y||Le==="french",$.color.set(V?"#748799":ge==="storm"?"#8c9da7":ge==="rain"?"#becdd2":Ee==="dusk"?"#f2cfc0":"#e9f0f0"),$.opacity=ge==="mist"?.35:.68,et=ve?240:ge==="storm"?640:j?430:0,we.visible=et>0,we.count=et,Te.color.set(ve?"#ffffff":V?"#b1c5df":"#d6e7f1"),Te.opacity=ve?.9:ge==="storm"?.63:.5,Re.color.set(L.ambientParticleColor);let De=!["rain","storm","snow"].includes(ge);Ue.visible=De&&(Ee==="night"||Ee==="dusk"||L.ambientAlwaysOn),L.animated.forEach(be=>be.update(Ve,Ee)),tt(Ve)}function Xe(L,ve,j){let V=Object.hasOwn(Se,L)?L:"classic";Le===V&&ge===ve&&Ee===j||(O[V]||Se[V](),Le=V,ge=ve,Ee=j,ht())}return{setEnvironment:Xe,captureWater:s.capture,tick(L){let ve=O[Le]||O.classic,j=ve.animated.length>0,V=s.tick(L);return!et&&!Ue.visible&&!j&&!V?!1:(Ve=L,et&&tt(L),Ue.visible&&We(L),j&&ve.animated.forEach(Y=>Y.update(L,Ee)),!0)},getState(){let L=O[Le]||O.classic;return{worldStyle:Le,condition:ge,light:Ee,particles:et,elapsed:Ve,snowCover:L.snowCaps.visible,wetGround:I.visible,clouds:ee.visible,fireflies:Ue.visible}},dispose(){t.removeFromParent(),s.dispose(),R.forEach(L=>L.dispose()),T.forEach(L=>L.dispose()),A.forEach(L=>L.dispose()),Object.values(x).forEach(L=>L.dispose()),fe.dispose()}}}function X0(r,e){let t=r.getContext();if(!r.extensions.has("EXT_color_buffer_float"))return null;let n=v=>t.getInternalformatParameter(t.RENDERBUFFER,v,t.SAMPLES)?.includes(4);if(!n(t.RGBA16F)||!n(t.DEPTH_COMPONENT24))return null;let i=new Vn(1,1,{type:Oi,samples:4,depthTexture:new ar(1,1,qi)}),s=new Nt;s.setAttribute("position",new it([-1,-1,0,3,-1,0,-1,3,0],3));let a=new Fe,o=new li({depthWrite:!1,depthTest:!1,uniforms:{frameColor:{value:i.texture},frameDepth:{value:i.depthTexture},pixels:{value:a},viewToWorld:{value:e.matrixWorld},invProjection:{value:e.projectionMatrixInverse},focus:{value:1},aperture:{value:1}},vertexShader:`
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
    `}),h=new Ht(s,o);h.frustumCulled=!1;let l=new Wi;l.add(h);let d=new Wi,f=new is;function _(v,M,x){r.getDrawingBufferSize(a),a.x>0&&a.y>0&&i.setSize(a.x,a.y),o.uniforms.focus.value=v;let u=["loft","coastal","cabin","washitsu"].includes(x);o.uniforms.aperture.value=M?0:u?.59:1}return{async compileAsync(v){r.getDrawingBufferSize(a),a.x>0&&a.y>0&&i.setSize(a.x,a.y);let M=r.getRenderTarget(),x=r.shadowMap.needsUpdate;r.shadowMap.needsUpdate=!1,r.setRenderTarget(i);try{r.render(d,e)}finally{r.shadowMap.needsUpdate=x,r.setRenderTarget(M)}let u=Promise.resolve();if(v){r.setRenderTarget(i);try{typeof r.compileAsync=="function"?u=r.compileAsync(v,e):r.compile(v,e)}finally{r.setRenderTarget(M)}}let m=Promise.resolve();typeof r.compileAsync=="function"?m=r.compileAsync(l,f):r.compile(l,f),await Promise.all([u,m])},prebake(v,M,x,u){_(M,x,u),r.setRenderTarget(i);try{r.render(v,e)}finally{r.setRenderTarget(null)}},render(v,M,x,u){_(M,x,u),r.setRenderTarget(i);try{r.render(v,e)}finally{r.setRenderTarget(null)}r.render(l,f)},dispose(){i.dispose(),s.dispose(),o.dispose()}}}window.PrivateCompanionHomeRoom3D=(()=>{let r=new WeakMap,e={calendar:{label:"生活日历",target:[-5.2,2.4,-2.85],position:[3.1,5.4,5.1],fov:38},desk:{label:"日记与便签",target:[-3.7,1.35,-3.25],position:[2.3,6.4,4.5],fov:36},shelf:{label:"故事书架",target:[-4.8,1.9,-.3],position:[5.2,4.8,5.8],fov:37},wardrobe:{label:"衣柜 · 房间陈设",target:[-.25,1.9,-3.2],position:[5.9,4.6,6.3],fov:35},bed:{label:"睡眠与梦境",target:[3.8,.9,-2.1],position:[9.4,6.1,6.3],fov:36},radio:{label:"见闻电台",target:[-4.8,1,3],position:[3.5,3.7,9.1],fov:36},garden:{label:"慢慢成长",target:[4.35,.9,2.95],position:[9.9,4.3,10.5],fov:34},game:{label:"游戏伴侣"},image:{label:"生图工作室"},together:{label:"在一起"},art:{label:"相框与照片"}},t={desk:"窗边书桌",shelf:"故事书架",wardrobe:"衣柜",bed:"床与床头柜",radio:"电台边柜",garden:"阶梯花架",lounge:"阅读扶手椅",readingLamp:"落地灯",stool:"茶几",rug:"编织地毯",game:"游戏伴侣摆件",image:"生图摆件",together:"在一起电话",calendar:"生活挂历",art:"植物装饰画"},n={floor:"地面","back-wall":"后墙","left-wall":"左墙"},i=["back-wall","left-wall"],s={game:{chess:{label:"双人棋桌",surfaces:["floor"]},arcade:{label:"复古街机",surfaces:["floor"]},console:{label:"游戏挂屏",surfaces:i}},image:{camera:{label:"三脚架相机",surfaces:["floor"]},instant:{label:"拍立得展台",surfaces:["floor"]},gallery:{label:"照片挂架",surfaces:i}},together:{telephone:{label:"转盘电话柜",surfaces:["floor"]},wallPhone:{label:"壁挂电话",surfaces:i}},calendar:{calendar:{label:"便签挂历",surfaces:i}},art:{botanical:{label:"植物装饰画",surfaces:i}}},a={minX:-5.62,maxX:5.7,minZ:-4.2,maxZ:5.46,wallTop:4.65,lowWallTop:1.38,lowWallStart:1.62},o={oak:"原木日常",cream:"奶油轻居",ink:"墨蓝复古",rattan:"日式藤编",walnut:"胡桃中古",loft:"工业拼搭",blossom:"樱色软装",nordic:"北欧几何"},h=["rattan","walnut","loft","blossom","nordic"],l={oak:{note:"温润木色，保留熟悉的生活细节。",models:["窗边书桌","开放书格","竖纹双门柜","木栅床头","格栅边柜","阶梯花架","木扶手阅读椅","层叠布罩灯","编织矮茶几","椭圆织毯"]},cream:{note:"浅色饰面和饱满轮廓，让角落更轻柔。",models:["浅木围板桌","错层书格","素面分格柜","三片软包床","浅色包边柜","方柱花架","宽背软椅","方筒布罩灯","奶油方茶几","奶油条纹毯"]},ink:{note:"墨蓝与暖金搭配，点缀复古细节。",models:["金属脚书桌","宽檐书架","金线双门柜","高低栅格床","金边收音柜","细脚花架","高背阅读椅","锥形层叠灯","金脚矮茶几","墨蓝织纹毯"]},rattan:{note:"藤编格纹、细木框与竹节，带一点庭院气息。",models:["藤编抽屉桌","竹格书架","藤芯双门柜","藤编屏风床","藤编唱片柜","竹梯花架","藤背休闲椅","竹编宫灯","藤篮茶几","流苏草编毯"]},walnut:{note:"深胡桃木、收分轮廓与黄铜细节。",models:["中古抽屉桌","胡桃分区书柜","雕线胡桃柜","翼形木床头","中古唱片柜","胡桃陈列架","翼背扶手椅","琥珀蘑菇灯","椭圆双层茶几","复古菱格毯"]},loft:{note:"深色钢架、铆钉和交叉撑杆，结构清晰利落。",models:["钢架工作台","桁架书架","铆钉储物柜","钢管框架床","铆钉器材柜","钢架植物台","悬臂框架椅","折臂工作灯","框架工作茶几","拼色方格毯"]},blossom:{note:"樱粉软包和花瓣轮廓，配细腻的浅色木脚。",models:["樱色梳写桌","花瓣顶书架","花窗双门柜","花瓣软包床","樱色小边柜","花瓣托盘架","花瓣靠背椅","花苞落地灯","花瓣矮茶几","花朵簇绒毯"]},nordic:{note:"白蜡木、鼠尾草绿与几何留白，轻巧通透。",models:["A 字支架桌","几何分格架","拼色平板柜","三角拼板床","拼色几何柜","A 字花架","曲折木框椅","三脚折纸灯","三脚圆茶几","山形几何毯"]}},d={rattan:{wood:"#c6a16a",edge:"#876740",accent:"#91a17a",dark:"#596d4d",light:"#d6c59c",fabric:"#cebd92",rose:"#bb8765"},walnut:{wood:"#76503a",edge:"#48392f",accent:"#986d46",dark:"#543f34",light:"#bc996e",fabric:"#ad845f",rose:"#ba754f"},loft:{wood:"#b49a79",edge:"#38474b",accent:"#72888a",dark:"#3d4e53",light:"#b9c4bf",fabric:"#879b98",rose:"#c68a50"},blossom:{wood:"#e1c6ad",edge:"#a48a7c",accent:"#d99fac",dark:"#9c6c80",light:"#f0c6ca",fabric:"#e2b1bc",rose:"#b66f89"},nordic:{wood:"#d0b589",edge:"#786e58",accent:"#91a899",dark:"#506b63",light:"#e4eadb",fabric:"#adc2b5",rose:"#c29569"}},f={classic:{label:"庭院木屋",materials:"暖木花庭 · 绿墙裙 · 拱架花园",note:"熟悉且温润的原木小屋，窗外是花架、石径与漫步的阳光。"},cabin:{label:"森林木屋",materials:"深林松杉 · 溪流木桥 · 外露木梁",note:"隐于深林松涛与林间溪畔的横木小屋，窗外萤光点点。"},coastal:{label:"海畔白屋",materials:"碧海灯塔 · 蓝白花砖 · 百叶窗",note:"坐落海角崖边的白灰小屋，木栈道伸向波光粼粼的海面。"},french:{label:"山巅云屋",materials:"雪峰云海 · 法式线板 · 拱形观景窗",note:"云海与雪峰环绕的山巅石台，晨昏时分云雾在窗沿流动。"},loft:{label:"城市天台",materials:"天际霓虹 · 红砖原木 · 钢格窗",note:"从花栏边望向街区，水塔和信号塔之间，写字楼的灯随着暮色亮起。"},washitsu:{label:"竹林和室",materials:"竹影红枫 · 枯山水 · 榻榻米纸窗",note:"细木格与柔光纸窗，窗外是竹林、锦鲤池与静谧枯山水。"}},_={washitsu:{wall:"#e4dfc9",lower:"#d2c9aa",wood:"#a88855",edge:"#635b3e",accent:"#788369",floor:["#b7b185","#c9c39a","#c1bb90"]},loft:{wall:"#ad5f47",lower:"#994d3a",wood:"#99694b",edge:"#313c4c",accent:"#ba8152",floor:["#b18a68","#be936d","#a87955"]},french:{wall:"#f2e9da",lower:"#e4d8c2",wood:"#d9c7a9",edge:"#b59b77",accent:"#b8b89e",floor:["#bf9870","#d1b18b","#c8a67f"]},coastal:{wall:"#f0f0df",lower:"#e3e9dd",wood:"#5e8d9b",edge:"#3d6f84",accent:"#74a0ad",floor:["#e5dfc7","#f0e9d6","#dcd5bd"]},cabin:{wall:"#b28b60",lower:"#ac8056",wood:"#7e5c3f",edge:"#543f30",accent:"#799079",floor:["#b88d5f","#c6a173","#ac8257"]}},v={classic:{sky:{day:"#c7d6d8",dawn:"#e0dacc",dusk:"#dcc8bb",night:"#253a49"},fog:[27,66],hemiSky:{day:"#e9f2ef",dawn:"#e9e2d9",dusk:"#f0d8cf",night:"#b6cce6"},hemiGround:{day:"#6d5c46",dawn:"#6b5a4a",dusk:"#6d5347",night:"#4d4a55"},sunColor:{day:"#ffe0b0",dawn:"#ffd9a3",dusk:"#ffb27a",night:"#a8c9ef"},sunScale:1,hemiScale:1,fillTint:"#cfe3e7",rimTint:"#c9e0e2",lampBoost:1,exposure:1.05},cabin:{sky:{day:"#9cb5a4",dawn:"#c8d0be",dusk:"#9e9888",night:"#172926"},fog:[18,50],hemiSky:{day:"#c5ded0",dawn:"#dbe2ce",dusk:"#d7c9b3",night:"#82ada2"},hemiGround:{day:"#44543c",dawn:"#4c5640",dusk:"#4d4234",night:"#29352b"},sunColor:{day:"#f3e7b8",dawn:"#ffe0a8",dusk:"#f4a86e",night:"#8ec4be"},sunScale:.78,hemiScale:.94,fillTint:"#9ec2b0",rimTint:"#a8cfba",lampBoost:1.42,exposure:1.02},coastal:{sky:{day:"#a6d4e6",dawn:"#ebd9cd",dusk:"#e6b39c",night:"#1c334b"},fog:[30,82],hemiSky:{day:"#dff4ff",dawn:"#f7e5d9",dusk:"#f7cbb6",night:"#9ec4ea"},hemiGround:{day:"#528a99",dawn:"#6d7b85",dusk:"#78696c",night:"#2c4c63"},sunColor:{day:"#fff0cb",dawn:"#ffdbad",dusk:"#ff9b6b",night:"#b4d6ff"},sunScale:1.12,hemiScale:1.08,fillTint:"#a6dce8",rimTint:"#b8e6f2",lampBoost:.95,exposure:1.08},french:{sky:{day:"#bed4e8",dawn:"#e9d7d3",dusk:"#d8b4bc",night:"#1d2942"},fog:[24,72],hemiSky:{day:"#e8f2fc",dawn:"#f7e4df",dusk:"#efd0d5",night:"#a8bee6"},hemiGround:{day:"#8e99a6",dawn:"#8f848c",dusk:"#827380",night:"#434c63"},sunColor:{day:"#fff4dc",dawn:"#ffd8c2",dusk:"#ffab8f",night:"#bfd4ff"},sunScale:1.08,hemiScale:1.04,fillTint:"#d4e3f5",rimTint:"#e2eeff",lampBoost:1.08,exposure:1.07},loft:{sky:{day:"#88b7e4",dawn:"#f2b2aa",dusk:"#875fa5",night:"#463877"},fog:[21,53],hemiSky:{day:"#d4dde6",dawn:"#e8d6d8",dusk:"#b6a9cf",night:"#7b91c4"},hemiGround:{day:"#585a64",dawn:"#625861",dusk:"#5a4d5c",night:"#33364a"},sunColor:{day:"#ffe2be",dawn:"#ffcaa6",dusk:"#ff8c66",night:"#8cb3e8"},sunScale:.95,hemiScale:1.04,fillTint:"#adc1ef",rimTint:"#f694ad",lampBoost:1.28,exposure:1.08},washitsu:{sky:{day:"#c7d4ca",dawn:"#e3dcd0",dusk:"#d5bfb2",night:"#1e2e30"},fog:[20,56],hemiSky:{day:"#e5eee6",dawn:"#eee6d8",dusk:"#ebd4c4",night:"#9ab8be"},hemiGround:{day:"#6b6e56",dawn:"#6c6554",dusk:"#67574c",night:"#3b4340"},sunColor:{day:"#ffebc4",dawn:"#ffe0b2",dusk:"#f5aa7a",night:"#a6c5cc"},sunScale:.88,hemiScale:1,fillTint:"#c8ddd2",rimTint:"#d5e4d8",lampBoost:1.25,exposure:1.03}},M={classic:"classic",courtyard:"classic",forest:"cabin",cabin:"cabin",ocean:"coastal",sea:"coastal",coastal:"coastal",mountain:"french",peak:"french",french:"french",city:"loft",urban:"loft",loft:"loft",zen:"washitsu",bamboo:"washitsu",washitsu:"washitsu"},x=[{label:"01 / 越过屋檐 · 俯冲入室",points:[[0,18,2],[8,12,10],[6,5,9],[3,2.3,6]],target:[0,1,0],fovs:[46,50,58,64],bank:-.075,seconds:8},{label:"02 / 桌沿掠影 · 推拉变焦",anchor:"desk",points:[[2.5,2.1,4.1],[1.2,1.8,2.8],[-.4,2.7,2.9],[-1,4.6,4.8]],target:[0,1.4,.1],fovs:[50,67,54,36],bank:.045,seconds:8},{label:"03 / 书脊长廊 · 横移掠过",anchor:"shelf",points:[[-2,2.5,4.3],[0,1.85,3.6],[2.3,2.7,4]],target:[0,1.8,.1],fovs:[55,62,49],bank:-.035,seconds:7},{label:"04 / 床边低语 · 半环绕升起",anchor:"bed",points:[[-.7,1.8,4.5],[-1.8,2.4,4.1],[-2.8,3.5,2.8],[-1.6,6,1.4]],target:[0,.9,0],fovs:[59,57,50,43],bank:.075,seconds:8},{label:"05 / 叶间光线 · 低位环绕",anchor:"garden",points:[[2.4,1.7,3],[0,2.1,3.1],[-2.1,1.7,2.2],[-2.4,3.8,.6]],target:[0,1,0],fovs:[55,63,58,46],bank:-.06,seconds:7},{label:"06 / 一间生活 · 螺旋拉远",points:[[0,8,7],[-1,16,9],[12.9,12.2,15.1]],target:[0,1.15,0],fovs:[48,44,38],bank:.06,seconds:7}],u={wood:"#ad6a40",edge:"#684032",oak:"#cea06b",cream:"#f6e7ca",paper:"#fff4d8",teal:"#397c79",tealLight:"#8ab6a1",tealDark:"#234c4c",rose:"#d15b42",mustard:"#eca638",navy:"#384969",green:"#458052",leaf:"#a6bf5d",dark:"#2b3036",brass:"#efb754"},m=(S,T,A)=>{let R=parseInt(S.slice(1),16),O=parseInt(T.slice(1),16),H=U=>Math.round((R>>U&255)*(1-A)+(O>>U&255)*A);return"#"+(H(16)<<16|H(8)<<8|H(0)).toString(16).padStart(6,"0")};function g(S,T={}){let A=structuredClone(e),R={...t},O=structuredClone(s),H=new Map,U=new Map,q=new Map,se={},te=new Set,Q=new Set,ne=0,oe=0,he=null,K=new Wi,fe=new Pn(38,1,.1,110),me=new ja({antialias:!0,powerPreference:"high-performance"});me.debug.checkShaderErrors=!!T.debug;let ze=me.getContext();me.setPixelRatio(Math.min(window.devicePixelRatio||1,1.65)),me.shadowMap.enabled=!0,me.shadowMap.type=Ds,me.shadowMap.autoUpdate=!1,me.shadowMap.needsUpdate=!0,me.outputColorSpace=Mn,me.toneMapping=ll,me.toneMappingExposure=1.05;let Oe=X0(me,fe);S.replaceChildren(me.domElement),me.domElement.setAttribute("aria-label","体素小屋。可拖动旋转、滚轮缩放，也可使用下方家具按钮浏览内容。");let ue=new qa(fe,me.domElement);ue.enableDamping=!0,ue.dampingFactor=.085,ue.enablePan=!1,ue.minDistance=1.5,ue.maxDistance=36,ue.minPolarAngle=.06,ue.maxPolarAngle=Math.PI*.49,ue.minAzimuthAngle=-.17,ue.maxAzimuthAngle=Math.PI*.59;let xe=new Wn(1,1,1),Re=new jn({roughness:.79,metalness:.015,fog:!1}),Ue=new jn({roughness:1,emissive:"#ffad45",fog:!1}),We=new An({color:"#fff2be",toneMapped:!1,fog:!1}),je=document.createElement("canvas");je.width=je.height=64;let D=je.getContext("2d"),I=D.createRadialGradient(32,32,0,32,32,32);for(let[c,p]of[[0,1],[.12,.7],[.32,.28],[.65,.06],[1,0]])I.addColorStop(c,`rgba(255,255,255,${p})`);D.fillStyle=I,D.fillRect(0,0,64,64);let ie=new Si(je),X=[],C=[],B=null;function $(){let c=new Qr({map:ie,color:"#ffffff",vertexColors:!0,size:1,transparent:!0,opacity:0,blending:Us,depthWrite:!1,toneMapped:!1,fog:!1});return c.customProgramCacheKey=()=>"room-halo-vc-v1",c.onBeforeCompile=p=>{p.vertexShader=`attribute float aSize;
attribute float aHaloOffset;
`+p.vertexShader.replace("#include <project_vertex>",`
            vec4 mvPosition = modelViewMatrix * vec4(transformed, 1.0);
            mvPosition.xyz -= normalize(mvPosition.xyz) * aHaloOffset;
            gl_Position = projectionMatrix * mvPosition;
          `).replace("gl_PointSize = size;","gl_PointSize = aSize;")},c}function ee(c,p,b,y="#ff9d40"){let E=new Je(y);for(let k of p)C.push({parent:c,local:new P(k[0],k[1],k[2]),diameter:b,r:E.r,g:E.g,b:E.b})}function Te(c,p,b,y="#ff9d40"){let E=p.length,k=new Nt,z=new Float32Array(E*3),N=new Float32Array(E),ae=new Float32Array(E),ye=new Float32Array(E*3),G=new Je(y);for(let Ge=0;Ge<E;Ge++)z[Ge*3]=p[Ge][0],z[Ge*3+1]=p[Ge][1],z[Ge*3+2]=p[Ge][2],N[Ge]=b,ae[Ge]=b*.07,ye[Ge*3]=G.r,ye[Ge*3+1]=G.g,ye[Ge*3+2]=G.b;k.setAttribute("position",new on(z,3)),k.setAttribute("aSize",new on(N,1)),k.setAttribute("aHaloOffset",new on(ae,1)),k.setAttribute("color",new on(ye,3));let ce=new es(k,$());ce.renderOrder=4,c.add(ce),X.push(ce)}function we(c){for(let p=c;p;p=p.parent)if(!p.visible)return!1;return!0}function re(){if(!C.length)return;let c=C.length,p=new Nt,b=new Float32Array(c*3),y=new Float32Array(c),E=new Float32Array(c),k=new Float32Array(c*3);for(let z=0;z<c;z++){let N=C[z];y[z]=N.diameter,E[z]=N.diameter*.07,k[z*3]=N.r,k[z*3+1]=N.g,k[z*3+2]=N.b}p.setAttribute("position",new on(b,3)),p.setAttribute("aSize",new on(y,1)),p.setAttribute("aHaloOffset",new on(E,1)),p.setAttribute("color",new on(k,3)),B=new es(p,$()),B.renderOrder=4,B.frustumCulled=!1,K.add(B),X.push(B)}let Me=new P;function Se(){if(!B)return;let c=B.geometry.attributes.position,p=B.geometry.attributes.aSize;for(let b=0;b<C.length;b++){let y=C[b];we(y.parent)?(Me.copy(y.local).applyMatrix4(y.parent.matrixWorld),c.array[b*3]=Me.x,c.array[b*3+1]=Me.y,c.array[b*3+2]=Me.z,p.array[b]=y.diameter):p.array[b]=0}c.needsUpdate=!0,p.needsUpdate=!0}let ge=document.createElement("canvas");ge.width=ge.height=128;let Ee=ge.getContext("2d"),Le=Ee.createRadialGradient(64,64,5,64,64,64);Le.addColorStop(0,"rgba(0,0,0,.97)"),Le.addColorStop(.48,"rgba(0,0,0,.81)"),Le.addColorStop(.75,"rgba(0,0,0,.32)"),Le.addColorStop(1,"rgba(0,0,0,0)"),Ee.fillStyle=Le,Ee.fillRect(0,0,128,128);let Ve=new Si(ge),et=new An({map:Ve,color:"#2c2118",transparent:!0,depthWrite:!1,toneMapped:!1,fog:!1}),tt=new oi(1,1),ht=new In(tt,et,64);ht.count=0,ht.renderOrder=2,ht.frustumCulled=!1,K.add(ht);let Xe=new Map,L=new pn().setFromAxisAngle(new P(1,0,0),-Math.PI/2),ve=new ct,j=new ct,V=new Gn(new P(0,-1,0),1e6),Y=[...me.clippingPlanes,V];me.clippingPlanes=Y;let Z=1,le=!1,J=!1,Ne=!1,De=new Map,be=[],_e={},W=[],ut={},Ft={},It={},ln={},fn=[],qe=new ct,$e=new pn,pe=new P,He=new P,at=new Je,xt=0;function Ie(c,p=0,b=0,y=0,E=0,k=K){let z=new gn;return z.position.set(p,b,y),z.rotation.y=E,z.userData.station=c,k.add(z),z}function Qe(c){let p=c.userData.station,b=Ie(p,0,0,0,0,c);return(Ft[p]||(Ft[p]=[])).push(b),b}let ot=Ie(""),qt=Ie(""),Rt=Ie(""),Pt=Ie(""),Kt=Ie("");function w(c,p,b,y,E,k,z,N=u.oak,ae=0,ye=0){De.has(c)||De.set(c,[]),De.get(c).push({x:p,y:b,z:y,w:E,h:k,d:z,tint:N,ry:ae,rz:ye}),xt++}function dt(c,p,b,y,E,k){w(c,p,b,y,E,E,E,k)}function Et(c,p,b,y,E=1,k=u.rose,z=null){for(let N=0;N<4;N++){let ae=(.36+N*.055)*E;w(c,p,b+(.08+N*.13)*E,y,ae,.13*E,ae,N===3?u.cream:k)}w(c,p,b+.54*E,y,.43*E,.024*E,.43*E,u.edge);for(let N=0;N<7;N++){let ae=N*2.4,ye=.72+N%3*.22,G=Math.cos(ae)*.34,ce=Math.sin(ae)*.34;for(let st=0;st<5;st++){let gt=st/4;w(c,p+G*gt*E,b+(.57+ye*gt*.51)*E,y+ce*gt*E,.086*E,.18*E,.088*E,u.tealDark)}let Ge=b+(.48+ye*.64)*E;for(let st=0;st<3;st++){let gt=p+G*E,Tt=y+(ce+.025)*E;if(w(c,gt,Ge+st*.085*E,Tt,.205*E,.13*E,.18*E,st===2?u.leaf:u.green),st===1)for(let wt of[-1,1])dt(c,p+(G+wt*.1)*E,Ge+.085*E,Tt,.13*E,u.green)}!z||N%3===0||(w(c,p+G*E,Ge+.18*E,y+(ce+.025)*E,.26*E,.088*E,.177*E,z),w(c,p+G*E,Ge+.206*E,y+(ce+.025)*E,.1*E,.058*E,.1*E,u.mustard))}}function bn(c,p,b,y,E,k=.64,z=.16){w(c,p,b+k/2,y,z,k,.43,E),w(c,p,b+k/2,y+.221,z*.62,.024,.012,u.brass),w(c,p,b+k-.09,y+.221,z*.72,.022,.012,u.paper),w(c,p,b+k-.015,y,z*.7,.018,.38,u.paper)}function wi(c,p,b,y,E=1){w(c,p,b+.06*E,y,.48*E,.12*E,.48*E,u.brass),w(c,p,b+.4*E,y,.075*E,.65*E,.075*E,u.edge);let k=Ie(c.userData.station,p,b,y,0,c);k.userData.material=Ue;for(let z=0;z<5;z++){let N=(.68-z*.075)*E;w(k,0,(.6+z*.085)*E,0,N,.087*E,N,z===0?"#e59342":"#ffe4a7")}w(c,p,b+.968*E,y,.26*E,.029*E,.26*E,u.brass),ee(c,[[p,b+.8*E,y]],5.3*E)}function F(c,p,b=u.cream,y=u.teal,E=u.oak){w(c,0,1.48,p,3.96,.068,.075,E);for(let k of[-1,1]){dt(c,k*1.99,1.48,p,.14,u.brass);for(let z=0;z<6;z++){dt(c,k*(1.12+z*.15),1.45,p,.072,u.brass);for(let N=0;N<13;N++){let ae=.34+.57*Math.pow(Math.abs(N-9)/9,1.4),ye=k*(1.91-ae*(z+.5)/6),G=p+(z%2?.1:.05),ce=z%2?b:m(b,E,.24);w(c,ye,1.28-N*.212,G,ae/6+.012,.215,.09,N===12?y:ce)}}w(c,k*1.73,-.59,p+.1,.44,.13,.2,y),w(c,k*1.73,-.59,p+.21,.45,.034,.025,u.brass),w(c,k*1.56,-.78,p+.18,.052,.31,.052,u.brass),dt(c,k*1.56,-.95,p+.18,.11,y)}}function de(c,p,b,y,E){w(c,0,4.67,0,p,.16,.4,b),w(c,0,4.77,0,p+.06,.065,.49,E),w(c,0,4.86,0,p+.16,.13,.56,b);let k=Math.round(p/.36),z=p/k;for(let N=0;N<k;N++){let ae=(N-(k-1)/2)*z;w(c,ae,4.967,-.045,z-.009,.12,.55,N%3?y:m(y,E,.15)),w(c,ae,4.88,-.38,z-.009,.11,.22,y),N%3===1&&w(c,ae,4.57,.07,.13,.17,.32,b)}}function Ae(c,p,b,y){let E=Ie("",0,0,0,0,c),k=[];E.userData.material=We,fn.push(E);let z=p/b,N=ae=>-y*4*ae*(1-ae);for(let ae=0;ae<b;ae++){let ye=(ae+.5)*z-p/2,G=N((ae+.5)/b),ce=N((ae+1)/b)-N(ae/b);w(c,ye,G,0,Math.hypot(z,ce)+.012,.025,.025,u.edge,0,Math.atan2(ce,z)),w(c,ye,G-.054,0,.065,.115,.065,u.brass),w(E,ye,G-.16,0,.12,.13,.12,u.paper),k.push([ye,G-.16,0])}return ee(c,k,2.55),c}function Pe(c,p,b,y,E){for(let k=0;k<E;k++){let z=Math.sin(k*1.24)*.063,N=k%2?1:-1;w(c,p+z,b-k*.128,y,.071,.17,.074,"#365442"),w(c,p+z+N*.077,b-k*.128,y+.04,.162,.126,.117,["#488052","#659646","#a6b741","#377358"][k%4],0,.37*N)}}w(ot,0,-.49,.6,12.05,.44,10.45,u.tealDark),w(ot,0,-.23,.6,12.14,.31,10.52,u.edge),w(ot,0,-.33,.6,12.19,.055,10.57,u.oak),w(ot,0,-.112,.6,12.23,.086,10.61,u.wood);for(let c of[-5.88,5.88])for(let p of[-4.45,5.65])w(ot,c,-.43,p,.46,.59,.46,u.edge),w(ot,c,-.26,p,.48,.13,.48,u.brass);let Ce=["#be8156","#cf9561","#dca675","#dfa969","#d19b69","#cf8f60","#d99d6b"];for(let c=0;c<27;c++)for(let p=0;p<7;p++){let b=-5.98+p*2.15-c*.85%2.15,y=Math.max(-5.98,b),E=Math.min(5.98,b+2.14);if(E<=y)continue;let k=-4.39+c*.378,z=E-y,N=c*37+p*11+c*p,ae=Ce[N%Ce.length];w(qt,(y+E)/2,-.043,k,z,.065,.369,ae);for(let ye=0;ye<3;ye++){let G=(N+ye*7)%19/19;w(qt,y+(.24+G*.52)*z,-.009,k+(ye-1)*.081,z*(.18+G*.27),.003,.013,m(ae,ye===1?u.edge:u.cream,.18))}}w(Rt,0,.79,-4.47,12,1.58,.22,"#598578"),w(Rt,-5.62,3.16,-4.47,.76,3.2,.22,"#f0d6ae"),w(Rt,2.02,3.16,-4.47,7.96,3.2,.22,"#f0d6ae"),w(Rt,-3.6,4.49,-4.47,3.29,.53,.22,"#f0d6ae"),w(Pt,-5.9,.78,.6,.22,1.56,10.18,"#598578"),w(Pt,-5.9,3.15,-1.35,.22,3.2,6.3,"#ebcda7");for(let c=-5.5;c<5.8;c+=.52)w(Rt,c,.83,-4.31,.065,1.28,.1,"#92afa0");for(let c=-4.2;c<5.7;c+=.52)w(Pt,-5.74,.83,c,.1,1.28,.065,"#92afa0");for(let[c,p]of[[.19,u.tealDark],[1.45,u.tealDark],[1.55,u.oak]])w(Rt,0,c,-4.29,12,.1,.19,p),w(Pt,-5.72,c,.6,.19,.1,10.2,p);for(let c of[-5.8,-1.65,5.84])w(Rt,c,2.39,-4.36,.22,4.76,.38,u.wood);for(let[c,p]of[[1.72,4.7],[5.62,1.55]])w(Pt,-5.87,p/2,c,.4,p,.21,u.wood);w(Pt,-5.85,1.59,3.72,.47,.1,4.04,u.wood);for(let c=0;c<6;c++)for(let p=0;p<12;p++){let b=-1.25+p*.59+c%2*.295;w(Rt,b,1.9+c*.47,-4.353,.085,.085,.016,"#dbb688",0,Math.PI/4)}let ke=Ie("",0,0,-4.46,0,Rt),Ke=Ie("",-5.9,0,-1.27,Math.PI/2,Pt);de(ke,12.24,u.edge,u.tealDark,u.oak),de(Ke,6.14,u.edge,u.tealDark,u.oak);let nt=Ae(Ie("",3.59,4.58,-4.04),4.36,9,.42),rt=Ae(Ie("",-5.52,4.55,-1.35,Math.PI/2),5.86,11,.34);for(let[c,p]of[[5.73,9],[5.4,5],[-1.82,6],[-5.38,8]])Pe(Kt,c,4.65,-4.03,p);for(let[c,p]of[[1.56,9],[1.25,5]])Pe(Kt,-5.52,4.62,c,p);let ft=Ie("",-3.6,2.94,-4.45),At=Ie("",0,0,0,0,ft);for(let c of[-1.65,1.65])w(At,c,0,.06,.16,2.83,.32,u.wood);for(let c of[-1.39,1.39])w(At,0,c,.07,3.49,.14,.34,u.wood);for(let c of[-.54,.54])w(At,c,0,.13,.074,2.72,.14,u.cream);for(let c of[-.31,.72])w(At,0,c,.13,3.24,.078,.14,u.cream);w(At,0,-1.48,.29,3.78,.14,.68,u.oak);for(let c of[-1.08,0,1.08])w(At,c,1.03,.17,.35,.35,.045,u.brass,0,Math.PI/4),w(At,c,1.03,.197,.23,.23,.022,u.teal,0,Math.PI/4);F(At,.34,"#fff0d1",u.rose,u.edge),Et(ft,-1.05,-1.4,.33,.48);let Lt=Ie("",0,0,0,0,ft);w(Lt,.7,-1.38,.41,.16,.3,.12,u.brass),w(Lt,.7,-1.24,.41,.1,.06,.1,u.mustard),w(Lt,.94,-1.38,.41,.06,.22,.06,u.cream),w(Lt,1.18,-1.39,.41,.32,.035,.23,u.teal),w(Lt,1.18,-1.355,.41,.29,.03,.2,u.rose),w(Lt,1.18,-1.32,.41,.24,.03,.16,u.paper);let pt=new jn({color:"#d7e9e7",roughness:.16,metalness:0,transparent:!0,fog:!1,opacity:.13,depthWrite:!1,side:ci,forceSinglePass:!0}),Gt=new oi(3.16,2.62),vn=new Ht(Gt,pt);vn.position.set(-3.6,2.93,-4.415),vn.renderOrder=0,K.add(vn);for(let[c,p,b,y,E,k,z]of[[0,.075,-4.325,11.86,.13,.07,u.cream],[-5.755,.075,.62,.07,.13,10.02,u.cream],[0,.148,-4.325,11.86,.022,.082,u.edge],[-5.755,.148,.62,.082,.022,10.02,u.edge],[0,4.735,-4.325,11.86,.055,.06,u.cream],[-5.76,2.4,-4.33,.055,4.55,.055,u.cream],[-5.17,2.93,-4.47,.072,2.7,.22,u.cream],[-1.98,2.93,-4.47,.072,2.7,.22,u.cream],[-3.575,4.235,-4.47,3.26,.075,.22,u.cream],[-3.575,1.61,-4.47,3.26,.075,.22,u.cream],[-5.16,2.93,-4.345,.018,2.74,.028,u.edge],[-1.99,2.93,-4.345,.018,2.74,.028,u.edge],[-3.575,4.242,-4.345,3.26,.018,.028,u.edge]])w(Kt,c,p,b,y,E,k,z);let Ot={x:1.38,y:3.36,z:-4.31,cell:.071};for(let c=-3;c<=3;c++)for(let p=-3;p<=3;p++){let b=Math.hypot(p,c);b>3.22||w(Kt,Ot.x+p*Ot.cell,Ot.y+c*Ot.cell,Ot.z,Ot.cell-.006,Ot.cell-.006,.035,b>2.55?u.edge:u.paper)}w(Kt,Ot.x,Ot.y+.035,Ot.z+.022,.022,.16,.018,u.dark),w(Kt,Ot.x+.045,Ot.y,Ot.z+.022,.12,.022,.018,u.dark),dt(Kt,Ot.x,Ot.y,Ot.z+.028,.034,u.brass),w(Kt,Ot.x,Ot.y+.25,Ot.z,.026,.09,.022,u.brass);for(let[c,p,b]of[[2.12,.4,u.rose],[4.46,.57,u.teal],[5.32,.41,u.oak]])Et(Kt,-5.77,1.63,c,p,b,c===4.46?u.cream:u.rose);for(let[c,p]of[[2.42,1.37],[5.12,1.04]]){w(Kt,c,3.005,-4.195,p,.104,.326,u.oak);for(let b of[-1,1])w(Kt,c+b*(p/2-.115),2.847,-4.25,.076,.22,.164,u.edge)}for(let c=0;c<4;c++)bn(Kt,1.943+c*.145,3.055,-4.21,[u.teal,u.rose,u.mustard,u.navy][c],.478-c*.043,.124);Et(Kt,2.866,3.052,-4.178,.434,u.teal),Et(Kt,4.963,3.052,-4.178,.52,u.rose,u.cream),Pe(Kt,4.782,3.17,-3.974,5),w(Kt,5.385,3.221,-4.16,.156,.321,.176,u.cream),dt(Kt,5.385,3.42,-4.16,.085,u.mustard);let Ct=_e.desk=Ie("desk",-3.7,0,-3.45),Bt=Qe(Ct);w(Ct,0,1.22,0,3.3,.18,1.3,u.oak);for(let c=0;c<11;c++)w(Ct,-1.49+c*.298,1.318,0,.285,.017,1.27,c%3?"#d8b68b":"#c9a779");for(let c of[-1.42,1.42])for(let p of[-.46,.46])w(Bt,c,.58,p,.14,1.16,.14,u.edge);for(let c=0;c<3;c++)w(Bt,1.03,.43+c*.25,.02,.68,.235,1,u.teal),w(Bt,1.03,.43+c*.25,.55,.19,.05,.06,u.brass);for(let c of[-1,1]){w(Ct,c*.3-.12,1.365,.07,.59,.055,.76,u.rose,0,c*.045);for(let p=0;p<4;p++)w(Ct,c*.29-.12,1.397+p*.009,.07,.54,.008,.7,u.paper,0,c*.035);for(let p=0;p<6;p++)w(Ct,c*.29-.12,1.442,-.17+p*.073,.38,.007,.012,"#acb3a0")}w(Ct,.5,1.37,.28,.04,.045,.57,u.navy,-.26),wi(Ct,-1.13,1.32,-.24,.76),w(Ct,.77,1.49,-.36,.26,.34,.26,u.cream);for(let c=0;c<4;c++)w(Ct,.69+c*.05,1.76,-.37,.027,.41,.03,c%2?u.rose:u.navy,0,(c-1)*.1);for(let c=0;c<3;c++)w(Ct,.34+c*.02,1.35+c*.028,-.42,.3,.023,.23,[u.mustard,u.rose,u.tealLight][c]);w(Ct,-1.34,1.42,.32,.17,.22,.17,u.cream),w(Ct,-1.45,1.47,.32,.05,.08,.05,u.cream),w(Ct,-1.34,1.53,.32,.12,.02,.12,u.edge),w(Ct,1.34,1.38,-.5,.38,.055,.29,u.teal),w(Ct,1.34,1.435,-.5,.34,.045,.26,u.rose),w(Ct,1.34,1.49,-.5,.28,.045,.22,u.paper);let nn=Ie("desk",-.4,0,1.27,-.18,Ct);w(nn,0,.7,0,.87,.17,.82,u.teal);for(let c of[-.34,.34])for(let p of[-.29,.29])w(nn,c,.34,p,.1,.68,.1,u.edge);for(let c=0;c<5;c++)w(nn,-.35+c*.176,1.18,.33,.12,.86,.12,u.teal);w(nn,0,1.59,.33,.9,.13,.16,u.tealDark),w(nn,0,.8,.02,.78,.065,.72,u.rose);let cn=_e.calendar=Ie("calendar",-5.69,2.84,-2.98,Math.PI/2);w(cn,0,0,0,1.9,1.72,.09,u.edge),w(cn,0,0,.06,1.72,1.54,.08,"#b59265"),w(cn,-.25,.11,.12,1,1.23,.07,u.paper),w(cn,-.25,.63,.17,1.01,.23,.05,u.rose);for(let c=0;c<7;c++)for(let p=0;p<4;p++)w(cn,-.65+c*.128,.34-p*.18,.17,.065,.064,.012,p===1&&c===3?u.rose:"#b6b5a2");for(let c=0;c<3;c++)w(cn,.58,.46-c*.43,.16,.4,.32,.03,[u.mustard,u.tealLight,u.cream][c],0,(c-1)*.08),dt(cn,.58,.56-c*.43,.19,.043,u.rose);let mt=_e.shelf=Ie("shelf",-5.19,0,-.1,Math.PI/2),St=Qe(mt);w(St,0,1.74,-.32,2.68,3.45,.09,u.edge);for(let c of[-1.37,1.37])w(St,c,1.77,0,.16,3.54,.78,u.oak);for(let c=0;c<5;c++)if(w(mt,0,.18+c*.84,0,2.9,.12,.85,u.oak),c!==4){for(let p=0;p<(c===2?6:11);p++)bn(mt,-1.17+p*.228,.245+c*.84,.035,[u.teal,u.rose,u.navy,u.mustard,u.cream][(p+c*2)%5],.49+(p*7+c)%4*.065,.15+p%2*.025);if(c===2){for(let p=0;p<3;p++)w(mt,.7,1.99+p*.12,.1,.65,.1,.42,p%2?u.tealLight:u.cream);w(mt,.7,2.42,.1,.35,.13,.3,u.brass)}}Et(mt,.87,3.6,0,.68,u.teal);for(let c of[-1,1]){for(let p of[.19,3.54])w(St,c*1.36,p,0,.17,.18,.84,u.wood);for(let p of[.18,1.02,1.86,2.7,3.54])dt(St,c*1.363,p,.382,.081,u.brass)}for(let c=0;c<5;c++)w(St,0,.128+c*.84,.395,2.79,.053,.059,u.wood);for(let c=0;c<3;c++)w(mt,-.67,3.67+c*.12,0,.66,.1,.47,[u.teal,u.paper,u.rose][c]);let Qt=_e.wardrobe=Ie("wardrobe",-.25,0,-3.63);w(Qt,0,1.68,-.39,2.55,3.25,.1,u.tealDark);for(let c of[-1.32,1.32])w(Qt,c,1.7,0,.16,3.4,1.05,u.teal);for(let c of[.2,3.4])w(Qt,0,c,0,2.85,.18,1.15,u.teal);w(Qt,0,2.83,0,2.53,.06,.06,u.brass);for(let c=0;c<6;c++){let p=-.91+c*.36;w(Qt,p,2.67,0,.04,.28,.04,u.brass);for(let b=0;b<9;b++)w(Qt,p,2.48-b*.125,.04,.21+(b<2?.1:b*.009),.122,.51,[u.rose,u.cream,u.navy,u.mustard,u.tealLight,u.paper][c])}for(let c of[-.67,.67])w(Qt,c,.51,0,1.15,.5,.89,u.oak),w(Qt,c,.54,.48,.26,.06,.06,u.brass);for(let c of[-1,1]){let p=Ie("wardrobe",c*1.31,0,.56,0,Qt);W.push({group:p,side:c});let b=Qe(p);w(b,-c*.647,1.84,0,1.28,2.92,.095,u.teal);let y=-c*.647;for(let E of[-.538,.538])w(b,y+E,1.84,.078,.082,2.69,.056,u.tealDark);for(let E of[.51,1.17,3.16])w(b,y,E,.078,1.12,.082,.06,u.tealDark);for(let[E,k]of[[.84,.465],[2.165,1.806]]){w(b,y,E,.065,.918,k,.06,"#498985");for(let z of[-.415,.415])w(b,y+z,E,.099,.021,k-.08,.018,u.tealLight);for(let z of[-1,1])w(b,y,E+z*(k/2-.04),.1,.85,.023,.018,u.tealLight)}w(b,y,2.42,.104,.313,.313,.022,u.tealDark,0,Math.PI/4),w(b,y,2.42,.12,.212,.212,.02,u.brass,0,Math.PI/4);for(let E=0;E<8;E++){let k=E*Math.PI/4;w(b,y+Math.cos(k)*.298,2.42+Math.sin(k)*.298,.11,E%2?.079:.112,.03,.021,u.brass,0,k)}for(let E of[1.56,1.91])w(p,-c*1.142,E,.102,.112,.091,.073,u.brass);w(p,-c*1.142,1.74,.117,.054,.37,.056,u.brass)}for(let[c,p,b]of[[-.58,1.04,u.wood],[.56,.88,u.mustard]]){w(Qt,c,3.69,-.05,p,.38,.73,b),w(Qt,c,3.88,-.05,p+.042,.073,.774,m(b,u.cream,.3));for(let y of[-.28,.28])w(Qt,c+y*p,3.71,-.05,.067,.439,.79,u.edge);w(Qt,c,3.78,.34,.14,.14,.048,u.brass)}w(Qt,.88,3.99,.18,.18,.16,.18,u.edge),w(Qt,.88,4.1,.18,.23,.045,.23,u.brass);for(let c=0;c<4;c++)w(Qt,.8+c*.055,4.15+c*.055,.18,.12,.1,.12,c%2?u.leaf:u.tealDark);Pe(Qt,.89,4.09,.444,5),Pe(Qt,1.136,3.92,.45,3);let Zt=_e.bed=Ie("bed",3.9,0,-2.2);for(let c of[-1.18,1.18])for(let p of[-1.64,1.64])w(Zt,c,.21,p,.17,.43,.17,u.edge);w(Zt,0,.43,0,2.81,.24,3.78,u.oak);let Bi=Qe(Zt);w(Bi,0,1.01,-1.89,2.7,1.18,.09,u.edge);for(let c=-6;c<=6;c++){let p=1.34-Math.abs(c)*.035;w(Bi,c*.198,.39+p/2,-1.82,.193,p,.15,u.teal),w(Bi,c*.198,.39+p,-1.82,.196,.07,.18,u.oak),c%2===0&&dt(Bi,c*.198,1.22,-1.739,.04,u.brass)}for(let c of[-1,1])w(Bi,c*1.317,1.06,-1.83,.15,1.37,.2,u.wood),w(Bi,c*1.317,1.74,-1.83,.17,.08,.21,u.brass);w(Zt,0,.325,0,2.72,.075,3.64,u.edge),w(Zt,0,.68,0,2.65,.28,3.59,u.paper),w(Zt,0,.645,0,2.68,.048,3.61,"#dabd98");for(let c=-11;c<=11;c++)for(let p=0;p<24;p++){let b=-.87+p*.115,y=Math.abs(c)===11,E=.995-(y?.06:0)+.019*Math.cos(c*1.19)-(p===23?.055:0),k=y||p===23?.57:.805,z=Math.abs((c+15)%6-3),N=Math.abs((p+2)%6-3),ye=p===0||p===1||p===22||z+N===3?"#a9c3ac":z+N===0?u.paper:z+N<3?"#6e9990":u.teal;w(Zt,c*.12,(k+E)/2,b,.12,E-k,.115,ye)}for(let c of[-1,1]){let p=c*.67;w(Zt,p,.93,-1.38,1.12,.17,.61,u.cream),w(Zt,p,1.03,-1.38,.98,.16,.55,u.paper),w(Zt,p,1.12,-1.38,.74,.055,.44,u.paper);for(let b of[-1,1])w(Zt,p+b*.47,1.04,-1.38,.05,.15,.58,u.tealLight)}w(Zt,.02,1.19,-1.16,.55,.5,.22,u.mustard,0,-.13),w(Zt,.02,1.2,-1.04,.22,.22,.03,u.cream,0,.68);for(let c=0;c<24;c++){let p=-1.39+c*.12,b=c%6===2,y=c===23?.115:.12,E=1.056+Math.sin(c*1.45)*.014;w(Zt,p,E,1.26,y,.106,.76,b?"#dc9b79":u.rose);for(let k of[-1,1])w(Zt,p,E+.056,1.26+k*.27,y,.016,.039,u.cream);c%2&&w(Zt,p,E-.045,1.712,.056,.045,.16,u.cream),(c===0||c===23)&&w(Zt,p,.82,1.26,y,.48,.76,u.rose)}w(Zt,.62,1.058,.28,.41,.062,.53,u.navy,-.26),w(Zt,.62,1.097,.28,.33,.036,.47,u.paper,-.26),w(Zt,.62,1.128,.28,.41,.026,.53,u.tealDark,-.26),w(Zt,.62,1.145,.24,.23,.012,.092,u.brass,-.26);for(let c of[-2.25,-1.71])for(let p of[-1.4,-.78])w(Zt,c,.12,p,.09,.24,.09,u.edge);w(Zt,-1.98,.535,-1.09,.69,.76,.76,u.wood),w(Zt,-1.98,.953,-1.09,.75,.102,.85,u.oak);for(let c of[.36,.707])w(Zt,-1.98,c,-.687,.59,.297,.076,u.cream),w(Zt,-1.98,c,-.606,.17,.052,.09,u.brass);wi(Zt,-1.98,1.01,-1.09,.79);let us=Qe(_e.rug=Ie("rug",-1.65,0,1.62));for(let c=-22;c<=22;c++)for(let p=-16;p<=16;p++){let b=Math.hypot(c/23,p/17);if(b>1)continue;let y=Math.cos(Math.atan2(p,c)*10),E=Math.abs((c+27)%9-4)+Math.abs((p+18)%9-4),k="#e5d8b8";b>.951?k=u.tealDark:b>.845?k=y>.46?u.mustard:u.rose:b>.78?k=u.paper:b>.725+y*.038?k=u.teal:E===2?k="#dbcaab":E===0&&(k=u.rose),w(us,c*.115,.025,p*.115,.112,.036,.112,k)}let mn=_e.radio=Ie("radio",-5.12,0,3,Math.PI/2),Zi=Qe(mn);for(let c of[-.94,.94])for(let p of[-.34,.34])w(Zi,c,.17,p,.12,.34,.12,u.edge);w(Zi,0,.64,0,2.34,.78,.95,u.oak);for(let c=0;c<16;c++)w(Zi,-.97+c*.129,.65,.495,.06,.58,.07,u.edge);w(mn,-.35,1.37,-.02,1.3,.64,.5,u.tealDark),w(mn,-.55,1.38,.25,.69,.44,.035,u.cream);for(let c=0;c<7;c++)for(let p=0;p<4;p++)dt(mn,-.81+c*.088,1.24+p*.091,.278,.027,u.edge);w(mn,.055,1.45,.253,.24,.15,.04,u.mustard);for(let c=0;c<6;c++)w(mn,-.036+c*.036,1.46,.278,.012,c%2?.042:.081,.018,u.edge);w(mn,-.35,1.667,-.02,1.3,.06,.5,u.wood);for(let c of[-.68,-.021])w(mn,c,1.767,-.039,.078,.171,.086,u.brass);w(mn,-.35,1.84,-.039,.736,.083,.103,u.edge);for(let c of[-.01,.13])dt(mn,c,1.23,.29,.09,u.brass);w(mn,-.86,1.99,-.09,.027,.72,.027,u.brass,0,-.22);for(let c=0;c<4;c++)w(mn,.73,1.09+c*.075,.04,.49,.057,.51,c%2?u.paper:u.rose);Et(mn,.71,1.35,-.03,.47);let Ai=_e.garden=Ie("garden",4.4,0,3.4),Vs=Qe(Ai);for(let c=0;c<3;c++){let p=.18+c*.26,b=-.62+c*.55;w(Vs,b,p,-.13,.62,.09,.8,u.oak);for(let y of[-.45,.17])w(Vs,b,p/2,y,.07,p,.07,u.edge);Et(Ai,b,p+.05,-.11,[.73,.92,1.15][c],[u.teal,u.rose,u.oak][c],[u.cream,"#e9605c","#faf2cb"][c])}let _n=Qe(_e.lounge=Ie("lounge",-2.85,0,1.3,Math.PI/2));for(let c of[-.57,.57])for(let p of[-.5,.5])w(_n,c,.17,p,.13,.34,.13,u.edge);w(_n,0,.46,0,1.44,.25,1.5,u.oak);for(let c=0;c<10;c++)for(let p=0;p<9;p++)dt(_n,-.58+c*.13,.69+(c>0&&c<9&&p>0&&p<8?.04:0),-.48+p*.13,.132,(c+p)%4?"#c89669":"#d4a87a");for(let c=-5;c<=5;c++){let p=1.24-Math.abs(c)*.039;w(_n,c*.13,.53+p/2,-.64,.129,p,.2,c%2?u.rose:"#c97149")}for(let c of[-1,1]){let p=c*.76;w(_n,p,.8,0,.2,.75,1.45,u.wood),w(_n,p,1.2,.02,.24,.11,1.51,u.edge),w(_n,p,1.234,.02,.2,.067,1.45,u.oak),w(_n,c*.862,.823,.03,.023,.47,1.08,u.oak);for(let b=0;b<8;b++)w(_n,c*.875,.82,-.435+b*.134,.008,.37,.038,u.wood)}for(let c=-2;c<=2;c++)for(let p=-2;p<=2;p++){let b=Math.abs(c)+Math.abs(p);w(_n,c*.125,1.12+p*.125,-.397,.125,.125,b>=3?.16:.238,b===2?u.cream:u.mustard)}w(_n,0,1.668,-.64,1.304,.133,.217,u.wood),w(_n,-.36,1.811,-.6,.46,.153,.28,u.teal);for(let c=0;c<6;c++)w(_n,-.55+c*.078,1.47,-.47,.076,.55,.09,c%3?u.teal:u.tealLight),w(_n,-.55+c*.078,1.16,-.47,.035,.096,.06,u.paper);w(_n,.19,.833,.26,.42,.06,.45,u.paper,.26),w(_n,.19,.874,.26,.45,.021,.47,u.tealDark,.26);let Za=Qe(_e.readingLamp=Ie("readingLamp",-4.1,0,.16));wi(Za,0,1.13,0,1.08),w(Za,0,.61,0,.07,1.25,.07,u.edge),w(Za,0,.065,0,.5,.13,.5,u.brass);let Ws=Qe(_e.stool=Ie("stool",-.95,0,1.6));for(let c=0;c<5;c++)w(Ws,0,.16+c*.095,0,.95-Math.abs(c-2)*.09,.095,.83,c%2?"#c89963":"#d9b486");w(Ws,0,.67,0,1.25,.1,1,u.edge),w(Ws,-.14,.75,.03,.74,.045,.56,u.oak);for(let c of[-.32,.02])w(_e.stool,c,.796,.02,.256,.032,.258,u.cream),w(_e.stool,c,.85,.02,.17,.102,.17,u.paper),w(_e.stool,c,.9,.02,.13,.015,.13,u.edge),w(_e.stool,c+.104,.87,.02,.067,.066,.041,u.paper);w(_e.stool,.343,.801,-.106,.244,.055,.263,u.teal);for(let c=0;c<3;c++)w(_e.stool,.343,.837+c*.027,-.106,.166,.027,.185,u.mustard,c*.4);let hr=_e.art=Ie("art",3.92,2.99,-4.25);w(hr,0,0,0,.58,.82,.08,u.edge),w(hr,0,0,.05,.46,.68,.04,u.paper),w(hr,0,-.03,.074,.024,.41,.014,u.tealDark,0,-.13);for(let c=0;c<4;c++){let p=c%2?-1:1;w(hr,p*.067,-.136+c*.068,.084,.153,.069,.022,c%2?u.green:u.teal,0,p*.55)}w(hr,.038,.185,.097,.142,.142,.032,u.rose),w(hr,.038,.185,.118,.067,.067,.028,u.mustard);let Fr=_e.entrance=Ie("entrance",5.89,0,1.25,-Math.PI/2),yt=Ie("entrance",0,0,0,0,Fr);for(let c of[-1,1]){w(yt,c*1.21,1.72,0,.29,3.45,.35,u.edge),w(yt,c*1.22,1.72,-.18,.17,3.42,.08,u.oak);for(let p of[.22,3.14])w(yt,c*1.21,p,0,.37,.19,.52,u.tealDark)}w(yt,0,3.33,0,2.82,.22,.52,u.edge),w(yt,0,3.43,0,3,.092,.64,u.oak);for(let c=-5;c<=5;c++)w(yt,c*.28,3.53,-.06,.273,.12,.66,u.tealDark),w(yt,c*.28,3.45,-.49,.273,.11,.24,u.tealDark);w(yt,0,.025,-.16,2.2,.05,.58,u.edge);for(let c=0;c<3;c++){let p=-.13-c*.17,b=-.54-c*.36;w(yt,0,p,b,2.48,.17,.4,"#c6cab9"),w(yt,0,p+.061,b,2.56,.06,.43,u.oak)}let hi=Ie("entrance",1.2,2.6,-.48,0,yt);w(hi,0,.38,.14,.08,.08,.54,u.edge),w(hi,0,.25,0,.045,.29,.045,u.brass);for(let c of[-.21,.21])w(hi,0,c,0,.37,.065,.37,u.edge);let Xn=Ie("entrance",0,0,0,0,hi);Xn.userData.material=Ue,w(Xn,0,0,0,.28,.37,.28,"#ffe095"),ee(hi,[[0,0,0]],5.1);let ui=Ie("entrance",-1.04,0,.03,0,Fr),Ja=Ie("entrance",0,0,0,0,ui),zi=new Ht(Gt,pt);zi.scale.set(1.65/3.16,1.86/2.62,1),zi.position.set(1.025,2.065,0),zi.userData.station="entrance",ui.add(zi);function js(c,p,b,y,E=3,k=2){w(c,1.025,.59,0,2.03,1.12,.13,p),w(c,1.025,3.11,0,2.03,.24,.13,p);for(let z of[.11,1.94])w(c,z,2.07,0,.2,1.86,.13,p);for(let z=1;z<E;z++)w(c,.21+z*1.63/E,2.07,0,.052,1.87,.075,y);for(let z=1;z<k;z++)w(c,1.025,1.15+z*1.84/k,0,1.65,.058,.081,y);for(let z of[-1,1]){for(let N of[.18,1.87])w(c,N,1.62,z*.08,.067,2.91,.046,b);for(let N of[.19,1.14,3.02])w(c,1.025,N,z*.08,1.76,.076,.052,b);for(let N=0;N<7;N++)w(c,.34+N*.228,.66,z*.075,.185,.77,.04,m(p,b,.19));w(c,1.85,1.54,z*.14,.105,.31,.07,u.brass),w(c,1.73,1.6,z*.19,.31,.064,.087,u.brass)}}js(Ja,u.tealDark,u.oak,u.tealDark),w(Fr,0,.06,.63,1.76,.045,.66,u.rose);for(let c=0;c<10;c++)w(Fr,-.76+c*.169,.086,.63,.02,.006,.54,u.cream);for(let c of Object.keys(_e))R[c]&&(ut[c]={});function hn(c,p){var z;let b=_e[c],y=Ie(c,0,0,0,0,b);y.visible=!1,ut[c][p]=y;let E=p==="cream",k=E?u.cream:u.navy;if(c==="bed"){for(let N=0;N<(E?3:9);N++)w(y,E?-.84+N*.84:-1.2+N*.3,1.18,-1.73,E?.8:.2,E?1.45:1.65-Math.abs(N-4)*.1,.23,k);w(y,0,.26,0,2.64,.24,3.58,E?u.paper:u.navy)}else if(c==="lounge"){w(y,0,1.17,-.49,1.23,E?1.12:1.48,.25,k);for(let N of[-.76,.76])w(y,N,.93,.05,.25,E?.62:.34,1.48,k)}else if(c==="desk")if(w(y,0,.95,-.47,2.64,.36,.12,k),E)w(y,1.04,1.17,.02,.74,.13,1.07,u.cream);else for(let N of[-1.43,1.43])w(y,N,.32,0,.16,.07,1.14,u.brass);else if(c==="shelf"){for(let N=0;N<4;N++)w(y,(N%2?1:-1)*.27,.59+N*.84,.05,.075,.72,.72,k);w(y,0,3.64,0,E?2.9:3.12,.13,E?.87:1,k)}else if(c==="wardrobe"){w(y,0,3.51,0,E?2.86:3.06,E?.1:.18,1.2,k);for(let N of W){let ae=Ie(c,0,0,0,0,N.group);ae.visible=!1,((z=y.userData).doorPanels||(z.doorPanels=[])).push(ae);for(let ye=0;ye<3;ye++)w(ae,-N.side*.65,.98+ye*.87,.077,1.08,E?.71:.025,.035,k)}}else if(c==="stool"){w(y,0,.7,0,E?1.38:1.27,.12,E?1.1:1.04,k);for(let N of[-.5,.5])w(y,N,.28,0,.09,.53,.78,E?u.cream:u.brass)}else if(c==="radio"){w(y,0,1.04,0,2.5,.12,1.06,k);for(let N of[-1.06,1.06])w(y,N,.63,.55,.07,.7,.1,E?u.cream:u.brass)}else if(c==="readingLamp")for(let N=0;N<3;N++)w(y,0,1.95+N*.1,0,E?.62:.8-N*.18,.1,E?.62:.8-N*.18,k);else if(c==="garden")for(let N=0;N<3;N++)w(y,-.62+N*.55,.1+N*.13,-.13,E?.42:.08,.18+N*.26,.56,k);else if(c==="rug")for(let N=-15;N<=15;N++)w(y,N*.14,.05,0,.06,.014,2.4*Math.sqrt(1-(N/18)**2),E?u.paper:N%3?u.navy:u.brass)}function un(c,p,b,y,E){let k=new P(...p),z=new P(...b),N=k.distanceTo(z),ae=Math.ceil(N/(y*.7));for(let ye=0;ye<=ae;ye++){let G=k.clone().lerp(z,ye/ae);dt(c,G.x,G.y,G.z,y,E)}}function Ri(c,p,b,y,E,k,z){for(let N=0;N<=Math.floor(E/.13);N++)w(c,p-E/2+N*.13,b,y,.035,k,.038,z);for(let N=0;N<=Math.floor(k/.13);N++)w(c,p,b-k/2+N*.13,y+.021,E,.035,.025,z)}function qn(c,p,b,y,E,k,z,N,ae=0){for(let ye=-E;ye<=E;ye+=.11)for(let G=-k;G<=k;G+=.11){let ce=Math.hypot(ye/E,G/k),Ge=ae?.88+.12*Math.cos(Math.atan2(G/k,ye/E)*ae):1;ce<=Ge&&w(c,p+ye,b,y+G,.113,z,.113,N)}}function mi(c,p){var ye;let b=_e[c],y=d[p],E=Ie(c,0,0,0,0,b);E.visible=!1,E.userData.variant=p,ut[c][p]=E;let k=p==="rattan",z=p==="walnut",N=p==="loft",ae=p==="blossom";if(c==="desk"){for(let G of[-1.39,1.39])if(N){for(let ce of[-.46,.46])w(E,G,.58,ce,.1,1.16,.1,y.edge);w(E,G,.08,0,.11,.1,1.02,y.edge),un(E,[G,.14,-.4],[G,1.13,.4],.07,y.edge)}else if(p==="nordic"){for(let ce of[-.48,.48])un(E,[G,.08,ce],[G,1.17,0],.11,y.wood);w(E,G,.43,0,.09,.09,.69,y.edge)}else for(let ce of[-.43,.43])un(E,[G,.07,ce],[G*.95,1.17,ce*.85],ae?.14:.11,y.edge);if(w(E,z||ae?0:.99,1,.03,z||ae?2.55:.81,.33,.98,y.wood),k)Ri(E,.99,1,.54,.69,.25,y.light);else for(let G=0;G<(z||ae?3:1);G++){let ce=z||ae?-.85+G*.85:.99;w(E,ce,1,.535,z||ae?.79:.68,.27,.05,y.accent),w(E,ce,1,.58,ae?.09:.2,.045,.05,ae?u.cream:u.brass)}N&&un(E,[-1.28,.18,-.47],[1.28,1.12,-.47],.065,y.edge)}else if(c==="shelf"){for(let G of[-1.36,1.36])for(let ce of[-.31,.3])w(E,G,1.77,ce,N?.085:.12,3.54,.12,y.edge);if(k)Ri(E,0,1.81,-.35,2.59,3.25,y.wood);else if(N)un(E,[-1.27,.26,-.35],[1.27,3.5,-.35],.06,y.edge),un(E,[1.27,.26,-.35],[-1.27,3.5,-.35],.06,y.edge);else{w(E,0,1.78,-.36,2.63,3.38,.075,z?y.dark:y.light);for(let G=0;G<4;G++)w(E,(G%2?1:-1)*.52,.6+G*.84,.04,.09,.73,.68,y.wood)}if(ae)for(let G=-6;G<=6;G++)w(E,G*.21,3.5+.22*Math.sqrt(1-(G/7)**2),0,.205,.18,.79,y.accent);z&&(w(E,0,3.52,0,2.85,.15,.9,y.wood),w(E,0,.06,0,2.7,.12,.8,y.dark))}else if(c==="wardrobe"){for(let G of W){let ce=Ie(c,0,0,0,0,G.group),Ge=-G.side*.647;ce.visible=!1,ce.userData.variant=p,((ye=E.userData).doorPanels||(ye.doorPanels=[])).push(ce),w(ce,Ge,1.84,-.015,1.28,2.92,.08,k?y.dark:y.accent);for(let st of[-.59,.59])w(ce,Ge+st,1.84,.045,.075,2.92,.07,y.wood);for(let st of[.43,3.25])w(ce,Ge,st,.045,1.22,.08,.07,y.wood);if(k)Ri(ce,Ge,1.84,.052,1.1,2.66,y.light);else if(z)for(let st=0;st<8;st++)w(ce,Ge-.49+st*.14,1.84,.06,.06,2.6,.04,st%2?y.wood:y.dark);else if(N){for(let st of[-.53,.53])for(let gt of[.62,1.4,2.22,3.06])dt(ce,Ge+st,gt,.087,.06,u.brass);for(let st=0;st<6;st++)w(ce,Ge,2.36+st*.11,.042,.72,.035,.026,y.dark)}else if(ae){for(let st=-4;st<=4;st++)w(ce,Ge+st*.11,2.01+.12*Math.sqrt(1-(st/5)**2),.05,.105,1.84+.24*Math.sqrt(1-(st/5)**2),.04,y.light);for(let st=0;st<4;st++)dt(ce,Ge+Math.cos(st*Math.PI/2)*.1,2.66+Math.sin(st*Math.PI/2)*.1,.09,.12,u.cream)}else w(ce,Ge-G.side*.23,1.84,.045,.53,2.74,.04,y.light),w(ce,Ge,.97,.075,1.12,.06,.03,y.wood)}(z||ae)&&w(E,0,3.49,0,2.92,.12,1.16,y.wood)}else if(c==="bed"){if(k){w(E,0,1.22,-1.87,2.65,1.68,.08,y.dark),Ri(E,0,1.26,-1.8,2.42,1.38,y.light);for(let G of[-1.3,1.3])w(E,G,1.14,-1.83,.11,1.94,.15,y.wood);for(let G of[.53,2.03])w(E,0,G,-1.8,2.7,.1,.13,y.wood)}else if(N){for(let G of[-1.27,1.27])w(E,G,1.05,-1.86,.1,1.91,.1,y.edge);for(let G of[.8,1.98])w(E,0,G,-1.86,2.58,.08,.1,y.edge);for(let G=-5;G<=5;G++)w(E,G*.22,1.4,-1.86,.055,1.12,.055,y.edge)}else for(let G=-7;G<=7;G++){let ce=ae?1.22+.6*Math.sqrt(1-(G/8)**2):z?1.25+.35*Math.abs(G/7):1.12+.5*(1-Math.abs(G/7));w(E,G*.175,.43+ce/2,-1.84,.17,ce,ae?.26:.16,ae?G%3?y.accent:y.light:z?y.wood:G<0?y.accent:y.light)}if(z)for(let G of[-1.35,1.35])w(E,G,1.18,-1.68,.12,1.5,.4,y.wood)}else if(c==="radio"){w(E,0,.98,0,2.36,.12,.98,y.wood),w(E,0,.37,0,2.2,.1,.88,y.wood);for(let G of[-1.06,1.06]){w(E,G,.68,0,.11,.56,.9,y.wood);for(let ce of[-.32,.32])un(E,[G,.03,ce],[G*.94,.38,ce*.9],.095,y.edge)}for(let G of[-.54,.54])if(k)w(E,G,.67,.39,.98,.47,.045,y.dark),Ri(E,G,.67,.43,.93,.43,y.light);else{if(w(E,G,.67,.43,.97,.47,.05,z?y.wood:G<0?y.accent:y.light),w(E,G+.32,.7,.49,.09,.055,.04,u.brass),N)for(let ce of[-.4,.4])for(let Ge of[.5,.84])dt(E,G+ce,Ge,.48,.05,y.edge);if(z)for(let ce=0;ce<7;ce++)w(E,G-.41+ce*.137,.67,.47,.025,.42,.025,y.light)}}else if(c==="garden"){for(let G=0;G<3;G++){let ce=-.62+G*.55,Ge=.18+G*.26;ae?qn(E,ce,Ge,-.13,.4,.43,.08,G%2?y.light:y.accent,5):w(E,ce,Ge,-.13,.66,.08,.79,y.wood);for(let st of[-.43,.16])p==="nordic"&&un(E,[ce-.24,.04,st],[ce,Ge,st],.065,y.edge),w(E,ce+(p==="nordic"?.24:0),Ge/2,st,N?.06:.09,Ge,.07,y.edge)}(k||N)&&(un(E,[-.88,.1,-.48],[.78,.94,-.48],.065,y.edge),un(E,[-.88,.08,-.48],[-.88,.6,-.48],.07,y.edge))}else if(c==="lounge"){for(let G of[-.55,.55])for(let ce of[-.49,.49])un(E,[G,.05,ce],[G*.9,.63,ce*.83],N?.075:.1,y.edge);if(w(E,0,.56,0,1.36,.18,1.35,y.wood),w(E,0,.71,.02,1.25,.19,1.19,y.fabric),k){Ri(E,0,1.27,-.59,1.25,1.02,y.light);for(let G of[-.66,.66])w(E,G,1.26,-.6,.09,1.2,.11,y.wood);w(E,0,1.85,-.6,1.42,.08,.13,y.wood)}else if(ae||z){for(let G=-4;G<=4;G++){let ce=.83+.45*Math.sqrt(1-(G/5)**2);w(E,G*.15,.65+ce/2,-.55,.145,ce,.22,ae&&G%2?y.light:y.accent)}for(let G of[-.7,.7])w(E,G,1.32,-.38,.16,.88,.48,y.accent)}else{w(E,0,1.24,-.58,1.23,.98,.16,y.accent);for(let G of[-.68,.68])un(E,[G,.12,.6],[G,1.8,-.6],N?.08:.12,y.edge)}for(let G of[-.75,.75])w(E,G,.98,.1,.13,.47,.12,y.edge),w(E,G,1.19,0,.2,.1,1.43,z?y.wood:y.light);w(E,.12,1.01,-.31,.57,.49,.18,ae?u.cream:y.light,0,-.13)}else if(c==="readingLamp"){if(p==="nordic")for(let G=0;G<3;G++){let ce=G*Math.PI*2/3;un(E,[Math.cos(ce)*.36,.06,Math.sin(ce)*.36],[0,1.78,0],.07,y.wood)}else qn(E,0,.07,0,.3,.3,.12,y.edge),w(E,0,.91,0,.07,1.76,.07,y.edge);if(k){for(let G of[1.7,2.31])w(E,0,G,0,.64,.08,.64,y.wood);for(let G of[-.29,.29])for(let ce=-.27;ce<.3;ce+=.09)w(E,G,2,ce,.045,.59,.045,y.wood);for(let G of[-.29,.29])for(let ce=-.27;ce<.3;ce+=.09)w(E,ce,2,G,.045,.59,.045,y.wood);w(E,0,2,0,.42,.49,.42,"#ffdfa0")}else if(N){un(E,[0,1.7,0],[.35,2.16,0],.08,y.edge),dt(E,0,1.7,0,.15,u.brass);for(let G=0;G<4;G++)w(E,.29,1.98+G*.09,0,.56-G*.1,.095,.47-G*.075,y.accent)}else for(let G=0;G<7;G++){let ce=z?.44*Math.sqrt(1-(G/8)**2):ae?.16+Math.sin(G/6*Math.PI)*.19:.43-G*.039;qn(E,0,1.78+G*.077,0,ce,ce,.079,G===0?"#ffe2a6":ae?G%2?y.light:y.accent:z?"#c58d49":y.light,ae?5:0)}}else if(c==="stool")if(k){for(let G of[-.39,.39])Ri(E,0,.35,G,.91,.48,y.light);for(let G of[-.47,.47])w(E,G,.34,0,.07,.55,.8,y.wood);w(E,0,.69,0,1.25,.12,1.02,y.wood)}else{if(N){w(E,0,.69,0,1.29,.12,1.02,y.wood);for(let G of[-.52,.52]){for(let ce of[-.39,.39])w(E,G,.33,ce,.07,.59,.07,y.edge);w(E,G,.08,0,.075,.075,.86,y.edge)}}else{qn(E,0,.69,0,z?.76:.7,.56,.11,ae?y.light:y.wood,ae?5:0);for(let G=0;G<3;G++){let ce=G*Math.PI*2/3;un(E,[Math.cos(ce)*.49,.04,Math.sin(ce)*.4],[Math.cos(ce)*.31,.66,Math.sin(ce)*.3],.095,y.edge)}}z&&qn(E,0,.23,0,.61,.43,.07,y.wood)}else if(c==="rug"){for(let G=-22;G<=22;G++)for(let ce=-16;ce<=16;ce++){let Ge=G/22,st=ce/16,gt=Math.hypot(Ge,st);if(!(ae?gt<=.87+.13*Math.cos(Math.atan2(st,Ge)*6):N?!0:gt<=1))continue;let wt=k?ce%3?y.light:y.wood:z?(Math.abs(G)+Math.abs(ce))%9<3?y.accent:y.light:N?(Math.floor((G+22)/6)+Math.floor((ce+16)/6))%2?y.dark:y.fabric:ae?gt<.24?u.mustard:gt>.68?y.accent:y.light:ce+16<Math.abs(G)*.8?y.light:ce%9<3?y.dark:y.fabric;w(E,G*.113,.027,ce*.113,.111,.04,.111,wt)}if(k)for(let G=-11;G<=11;G++)for(let ce of[-1,1])w(E,G*.14,.023,ce*(1.76-Math.abs(G)*.038),.045,.028,.24,y.light)}}function ei(c){let p=_[c],b=Ie("");b.visible=!1,It[c]=b;let y=Ie("",0,0,0,0,ft),E=Ie("entrance",0,0,0,0,ui);y.visible=!1,E.visible=!1,b.userData.parts=[y,E];let k=c==="washitsu",z=c==="loft",N=c==="french",ae=c==="coastal",ye=c==="cabin",G=ye?.28:z?.23:.3,ce=z?.59:ye?1.47:.6;for(let Be=0,Ye=G/2;Ye<4.8;Be++,Ye+=G){for(let vt=-5.98+(z&&Be%2?-ce/2:0);vt<5.99;vt+=ce){let Wt=Math.max(-5.98,vt),kt=Math.min(5.99,vt+ce),yn=Ye-G/2,Hn=Ye+G/2>1.6&&yn<4.29?[[Wt,Math.min(kt,-5.25)],[Math.max(Wt,-1.93),kt]]:[[Wt,kt]];for(let[Gr,aa]of Hn)if(aa-Gr>.018){let Wl=z?[p.wall,p.lower,"#c17a56","#a95947"][Math.abs(Be+Math.round(vt*10+60))%4]:ye?[p.wall,p.lower,"#bc956e"][(Be+60+Math.round(vt))%3]:Ye<1.48?p.lower:p.wall;w(b,(Gr+aa)/2,Ye,-4.47,aa-Gr-.012,G-.012,ye?.27:.22,Wl)}}for(let vt=-4.5+(z&&Be%2?-ce/2:0);vt<5.7;vt+=ce){let Wt=Math.max(-4.5,vt),kt=Math.min(5.7,vt+ce);if(Ye>1.48&&(Wt+kt)/2>1.7)continue;let yn=z?[p.wall,p.lower,"#ba704d"][(Be+Math.round(vt*10+60))%3]:Ye<1.48?p.lower:p.wall;w(b,-5.9,Ye,(Wt+kt)/2,ye?.27:.22,G-.012,kt-Wt-.012,yn)}}for(let Be of[.13,4.8])w(b,0,Be,-4.29,12,ye?.2:.09,ye?.3:.14,p.edge);if(w(b,-5.72,.13,.6,.14,.09,10.2,p.edge),w(b,-5.86,4.8,-1.35,ye?.35:.2,ye?.23:.1,6.1,p.edge),k||ye||z){for(let Be of[-5.77,-1.73,5.79])w(b,Be,2.43,-4.25,ye?.22:.13,4.8,ye?.28:.14,p.edge);for(let Be of[-4.36,1.62])w(b,-5.7,2.41,Be,.16,4.7,ye?.22:.14,p.edge)}if(z){for(let Be of[-5.78,-1.73,5.78])for(let Ye=.35;Ye<4.65;Ye+=.52)dt(b,Be,Ye,-4.16,.065,"#a1a69c");w(b,0,.76,-4.47,11.96,1.52,.16,"#67433e");for(let[Be,Ye]of[[-5.62,.72],[2.03,7.91]])w(b,Be,3.12,-4.47,Ye,3.2,.16,"#67433e");w(b,-3.6,4.53,-4.47,3.32,.46,.16,"#67433e"),w(b,-5.9,.76,.59,.16,1.52,10.17,"#67433e"),w(b,-5.9,3.1,-1.4,.16,3.2,6.2,"#67433e");for(let Be of[4.44,4.65])w(b,0,Be,-4.29,11.84,.055,.18,Be>4.5?p.edge:p.accent);for(let Be of[-5.77,-1.73,5.79]){w(b,Be,2.44,-4.15,.059,4.75,.047,p.accent);for(let Ye of[.24,1.65,3.01,4.6])w(b,Be,Ye,-4.137,.118,.081,.09,p.edge)}}if(N){for(let Be of[.25,1.48,4.54,4.7])w(b,0,Be,-4.28,11.85,.07,.08,"#fff4df"),w(b,-5.71,Math.min(Be,1.48),.6,.08,.07,10.06,"#fff4df");for(let Be=-5.23;Be<5.6;Be+=1.32){for(let Ye of[-.5,.5])w(b,Be+Ye,.86,-4.23,.032,.97,.026,"#fff3db");for(let Ye of[.37,1.34])w(b,Be,Ye,-4.23,1.03,.03,.026,"#fff3db")}for(let Be of[2.35,4.68]){for(let Ye of[-.96,.96])w(b,Be+Ye,3.07,-4.26,.04,2.17,.05,"#fff5e3");for(let Ye of[1.97,4.17])w(b,Be,Ye,-4.26,1.96,.04,.05,"#fff5e3")}}if(ae){w(b,0,1.5,-4.26,11.85,.075,.12,p.wood),w(b,-5.7,1.5,.6,.12,.075,10.09,p.wood);for(let Be=-5.7;Be<5.9;Be+=.36)w(b,Be,.78,-4.27,.026,1.3,.03,"#bccdc2")}if(k)for(let Be=0;Be<7;Be++)for(let Ye=0;Ye<4;Ye++){let vt=-4.47+Ye*2.98,Wt=-3.75+Be*1.455;w(b,vt,-.038,Wt,2.96,.065,1.435,p.edge),w(b,vt,-.006,Wt,2.81,.012,1.285,p.floor[(Be+Ye)%3]);for(let kt=0;kt<11;kt++)w(b,vt,.001,Wt-.55+kt*.11,2.76,.004,.018,"#a9a578")}else if(z){for(let Be=0;Be<21;Be++){let Ye=-4.47+(Be+.5)*.483;for(let vt=0;vt<=5;vt++){let Wt=-5.94+vt*2.38-Be%3*.793,kt=Math.max(-5.94,Wt),yn=Math.min(5.94,Wt+2.364);if(yn<=kt)continue;let xi=(kt+yn)/2;w(b,xi,-.032,Ye,yn-kt,.054,.472,p.floor[(Be*7+vt*5)%3]),w(b,xi,-.004,Ye+.103,(yn-kt)*.62,.003,.017,p.wood)}}for(let Be of[-5.98,5.98])w(b,Be,-.03,.6,.138,.063,10.35,p.edge);for(let Be of[-4.51,5.72])w(b,0,-.03,Be,12.02,.063,.14,p.edge)}else if(ae)for(let Ye=0;Ye<17;Ye++)for(let vt=0;vt<20;vt++){let Wt=-5.662+vt*.596,kt=-4.47+.596/2+Ye*.596,yn=Ye===0||Ye===16||vt===0||vt===19,xi=Math.min(.596,5.68-(kt-.596/2));w(b,Wt,-.032,kt-(.596-xi)/2,.596-.017,.05,xi-.017,yn?p.edge:p.floor[(Ye*2+vt)%3]),yn&&w(b,Wt,-.004,kt,.2,.006,.2,"#eee9d5",Math.PI/4)}else for(let Be=0;Be<23;Be++)for(let Ye=0;Ye<8;Ye++){let vt=-5.96+Ye*1.49,Wt=-4.46+Be*.442;if(N){let kt=(Be+Ye)%2===0;for(let yn=0;yn<3;yn++)w(b,vt+.745+(kt?(yn-1)*.49:0),-.032,Wt+.223+(kt?0:(yn-1)*.145),kt?.48:1.47,.05,kt?.432:.139,p.floor[yn])}else{w(b,vt+.745,-.032,Wt+.223,1.474,.05,.432,p.floor[(Be+Ye)%3]);for(let kt of[-.12,.12])w(b,vt+.745,-.005,Wt+.223+kt,1.2,.004,.009,p.wood)}}for(let Be of[-1.65,1.65])w(y,Be,0,.1,ye?.2:.12,2.9,.28,p.wood);for(let Be of[-1.4,1.4])w(y,0,Be,.1,3.5,ye?.18:.12,.28,p.wood);if(w(y,0,-1.48,.24,3.7,.14,.68,p.wood),k)w(y,0,0,.014,3.19,2.67,.03,"#eee9cb"),Ri(y,0,0,.11,3.15,2.62,p.wood);else if(N){for(let Be of[-.52,.52])w(y,Be,-.22,.15,.055,2.25,.08,"#fff5df");for(let Be=-14;Be<=14;Be++){let Ye=Be/14,vt=.62+.72*Math.sqrt(Math.max(0,1-Ye*Ye));w(y,Ye*1.53,vt,.17,.117,.12,.12,"#fff6e2"),vt<1.28&&w(y,Ye*1.53,(vt+1.36)/2,.06,.114,1.36-vt,.1,p.wall)}w(y,0,-.24,.15,3.16,.055,.08,"#fff5df")}else{for(let Be=1;Be<(z?5:3);Be++)w(y,-1.65+Be*3.3/(z?5:3),0,.14,z?.05:.07,2.7,.09,p.edge);for(let Be of z?[-.68,0,.68]:[0])w(y,0,Be,.14,3.24,.06,.09,p.edge)}if(ae)for(let Be of[-1,1]){w(y,Be*1.85,0,.25,.38,2.88,.11,p.edge);for(let Ye=0;Ye<19;Ye++)w(y,Be*1.85,-1.29+Ye*.143,.33,.34,.065,.1,p.accent)}if(ye){w(y,0,1.52,.05,3.96,.21,.45,p.edge);for(let Be of[-1.74,1.74])for(let Ye of[-1.32,1.32])dt(y,Be,Ye,.27,.09,"#343f37")}k||F(y,.34,N?"#fff6e6":ae?"#f3f0dd":ye?"#d8c29f":z?"#d8cbb7":p.wall,ae?p.wood:p.accent,p.wood);let Ge=k?"#e2ddbe":z?p.edge:N?p.wall:p.wood;js(E,Ge,p.edge,k?p.wood:p.edge,k?6:z?4:3,k?6:N?3:2);let st=z?"#485464":N?"#688080":ae?"#477f98":ye?"#3c594c":"#595455",gt=Ie("",0,0,-4.46,0,b),Tt=Ie("",-5.9,0,-1.27,Math.PI/2,b);de(gt,12.24,p.edge,st,p.wood),de(Tt,6.14,p.edge,st,p.wood),w(b,-5.85,1.59,3.72,.47,.1,4.04,p.wood),K.updateMatrixWorld(!0);let wt=[b,y,gt,Tt],sn=0;for(let Be of wt)sn+=De.get(Be)?.length||0;if(sn>0){let Be=new In(xe,Re,sn),Ye=0,vt=new zn;for(let Wt of wt){let kt=De.get(Wt);if(!kt)continue;let yn=Wt.matrixWorld;for(let xi=0;xi<kt.length;xi++){let Hn=kt[xi];pe.set(Hn.x,Hn.y,Hn.z),He.set(Hn.w,Hn.h,Hn.d),$e.setFromEuler(vt.set(0,Hn.ry,Hn.rz)),qe.compose(pe,$e,He),qe.premultiply(yn),Be.setMatrixAt(Ye,qe),Be.setColorAt(Ye,at.set(Hn.tint)),Ye++}De.delete(Wt)}Be.castShadow=!0,Be.receiveShadow=!0,Be.userData.station="",Be.computeBoundingSphere(),b.add(Be),be.push(Be)}b.userData.parts=[E],Xs()}function ds(c,p){let b=_e[c],y=Ie(c,0,0,0,0,b);(ln[c]||(ln[c]={}))[p]=y;let E=(N=1.15)=>{w(y,0,.76,0,N,.12,.8,u.oak),w(y,0,.694,0,N-.038,.045,.777,u.wood),(p==="telephone"||p==="instant")&&(w(y,0,.479,0,N-.265,.42,.61,u.wood),w(y,0,.49,.32,N-.338,.329,.05,u.cream),w(y,0,.533,.367,.168,.04,.046,u.brass));for(let ae of[-1,1])for(let ye of[-1,1])w(y,ae*(N/2-.12),.37,ye*.28,.12,.74,.12,u.edge)},k=(N,ae,ye=1.45,G=.9)=>{w(y,0,N,ae,ye+.16,G+.16,.16,u.dark),w(y,0,N,ae+.09,ye,G,.035,u.tealDark);for(let ce=0;ce<8;ce++)dt(y,-.52+ce*.14,N-.25+ce%3*.15,ae+.115,.1,ce%2?u.mustard:u.tealLight)},z=(N,ae)=>{w(y,0,N,0,.8,ae?.94:.19,ae?.22:.57,u.teal),ae||(w(y,0,N-.143,0,.74,.108,.52,u.tealDark),w(y,0,N+.097,.07,.41,.036,.37,u.cream),w(y,0,N+.12,.07,.17,.028,.16,u.tealDark));for(let G=0;G<10;G++){let ce=G*Math.PI/5;dt(y,Math.cos(ce)*.16,ae?N-.07+Math.sin(ce)*.16:N+.13,ae?.14:.07+Math.sin(ce)*.16,.065,u.brass)}let ye=ae?.23:-.146;w(y,0,N+(ae?.3:.23),ye,.72,.11,.125,u.rose);for(let G of[-.34,.34])w(y,G,N+(ae?.25:.19),ae?.25:ye,.184,.23,.225,u.rose),w(y,G,N+(ae?.223:.105),ae?.25:ye,.2,.042,.24,u.edge);for(let G=0;G<16;G++)dt(y,.44+G%2*.06,N-.04-G*.035,.1,.06,u.dark)};if(p==="chess"){E(1.55),w(y,0,.87,0,1.5,.12,1.3,u.edge);for(let N=0;N<8;N++)for(let ae=0;ae<8;ae++)w(y,-.56+N*.16,.94,-.56+ae*.16,.155,.025,.155,(N+ae)%2?u.cream:u.tealDark);for(let N=0;N<8;N++)for(let ae of[-1,1]){let ye=-.56+N*.16,G=ae*.56,ce=ae<0?u.cream:u.rose;w(y,ye,.978,G,.122,.049,.122,ce),w(y,ye,1.044,G,.07,.12,.07,ce),dt(y,ye,1.1+N%3*.015,G,.08,ce),w(y,ye,.982,ae*.4,.093,.058,.093,ce),dt(y,ye,1.046,ae*.4,.072,ce)}for(let N of[-1,1])w(y,N*.689,.933,0,.032,.018,1.27,u.brass),w(y,0,.627,N*.292,1.25,.183,.072,u.wood),w(y,0,.612,N*.358,.217,.051,.093,u.brass)}else if(p==="arcade"){w(y,0,.64,0,1.14,1.28,.95,u.teal),w(y,0,1.43,-.26,1.14,1.62,.44,u.teal),k(1.62,.005,.88,.66),w(y,0,2.25,-.06,1.2,.27,.8,u.rose),w(y,0,1.22,.31,1.2,.13,.62,u.dark),w(y,-.3,1.38,.37,.055,.22,.055,u.edge),dt(y,-.3,1.5,.37,.13,u.rose);for(let N=0;N<3;N++)dt(y,.13+N*.17,1.31,.39,.1,N%2?u.mustard:u.tealLight);for(let N=0;N<6;N++)dt(y,-.4+N*.16,2.25,.35,.08,u.cream)}else if(p==="console"){k(.1,.03),w(y,0,-.63,.16,1.62,.1,.45,u.oak),w(y,0,-.51,.19,.7,.15,.28,u.cream);for(let N of[-.22,.22])dt(y,N,-.42,.3,.1,u.rose)}else if(p==="camera"||p==="instant"){let N=p==="camera"?1.65:1.08;if(p==="instant")E();else{w(y,0,.95,0,.07,1.18,.07,u.edge);for(let[ae,ye]of[[-.5,.32],[.5,.32],[0,-.5]])un(y,[0,1.25,0],[ae,.07,ye],.065,u.edge)}w(y,0,N,0,.88,.57,.37,p==="instant"?u.cream:u.teal);for(let ae of[-1,1])w(y,0,N+ae*.222,0,.88,.078,.38,u.oak);w(y,-.06,N,.225,.412,.412,.131,u.dark),w(y,-.06,N,.305,.352,.352,.056,u.brass),w(y,-.06,N,.356,.286,.286,.079,u.navy),w(y,-.06,N,.395,.183,.183,.035,u.tealDark),w(y,-.108,N+.053,.409,.057,.057,.007,u.paper),w(y,.286,N+.103,.203,.133,.098,.048,u.cream),p==="camera"&&(w(y,0,1.319,0,.387,.106,.295,u.brass),w(y,0,1.225,0,.192,.083,.161,u.navy)),w(y,-.21,N+.33,-.02,.28,.11,.2,u.dark),dt(y,.28,N+.3,0,.12,u.rose),p==="instant"&&(w(y,0,N-.36,.23,.6,.025,.45,u.paper),w(y,0,N-.34,.23,.45,.012,.29,u.tealLight))}else if(p==="gallery"){w(y,0,.48,0,1.75,.065,.1,u.edge);for(let N=-1;N<=1;N++)w(y,N*.57,.07-N%2*.1,.04,.49,.67,.07,u.cream),w(y,N*.57,.12-N%2*.1,.085,.37,.43,.02,N===0?u.tealLight:u.rose),dt(y,N*.57,.44,.08,.09,u.brass)}else if(p==="telephone")E(),z(1.02,!1);else if(p==="wallPhone")z(0,!0),w(y,0,0,-.15,1.08,1.44,.1,u.oak);else if(p==="monitor")E(.9),w(y,0,1.08,0,.14,.35,.15,u.navy),w(y,0,1.48,0,1.13,.73,.12,u.navy),w(y,0,1.48,.071,.97,.57,.025,u.teal),w(y,-.18,1.56,.09,.47,.04,.025,u.paper),w(y,-.25,1.44,.09,.33,.04,.025,u.tealLight),w(y,0,.955,.32,.63,.04,.2,u.cream);else if(p==="pedestal")E(.8),w(y,0,.99,0,.52,.34,.44,u.teal),w(y,0,1.18,0,.58,.045,.5,u.paper),dt(y,0,1.28,0,.16,u.brass);else if(p==="globe"){w(y,0,.78,0,.86,.08,.86,u.oak),w(y,0,.72,0,.76,.05,.76,u.wood),w(y,0,.23,0,.66,.055,.66,u.wood);for(let Tt of[-.3,.3])for(let wt of[-.3,.3])w(y,Tt,.38,wt,.09,.76,.09,u.edge);w(y,-.09,.29,.08,.36,.065,.075,u.paper),w(y,-.09,.295,.08,.045,.072,.082,u.brass),w(y,.17,.28,-.08,.13,.045,.13,u.brass),w(y,.17,.305,-.08,.08,.016,.08,u.tealDark),w(y,0,.85,0,.44,.06,.44,u.edge),w(y,0,.905,0,.3,.05,.3,u.wood),w(y,0,.97,0,.1,.09,.1,u.brass);let N=Ie(c,0,1.42,0,0,y);N.rotation.z=lt.degToRad(-23.5);for(let Tt=-7;Tt<=7;Tt++){let wt=Tt/7*(Math.PI*.52);dt(N,Math.cos(wt)*.44,Math.sin(wt)*.44,0,.055,u.brass)}w(N,0,.41,0,.05,.12,.05,u.brass),w(N,0,-.41,0,.05,.12,.05,u.brass),dt(N,0,.48,0,.078,u.brass),dt(N,0,-.475,0,.066,u.brass);let ae=Ie(c,0,0,0,0,N);ae.userData.variant="globe";let ye=.078,G=(Tt,wt)=>Tt>.14&&Tt<.78&&wt>.2&&wt<2.25||Tt>-.48&&Tt<.24&&wt>-.22&&wt<.75||Tt>.18&&Tt<.76&&wt>-2.35&&wt<-1.05||Tt>-.58&&Tt<.14&&wt>-1.38&&wt<-.58||Tt>-.52&&Tt<-.18&&wt>1.85&&wt<2.65,ce=[[.55,2.08],[.69,2.03],[.39,1.99],[.84,.28],[.89,.01],[.71,-.06],[.71,-1.29],[.6,-2.06],[.34,1.27],[-.41,-.81],[-.59,2.64],[.52,.54]],Ge=[];for(let Tt=-4;Tt<=4;Tt++)for(let wt=-4;wt<=4;wt++)for(let sn=-4;sn<=4;sn++){let Be=Tt*Tt+wt*wt+sn*sn;if(Be>18.2||Be<10.2)continue;let Ye=Math.sqrt(Be)||1,vt=Tt/Ye,Wt=wt/Ye,kt=sn/Ye,yn=Math.asin(Wt),xi=Math.atan2(kt,vt),Hn,Gr,aa=!1;if(Math.abs(wt)>=4||Math.abs(wt)===3&&(Tt+sn&1)===0)Hn="#edf4f6",Gr="#6a8198";else if(G(yn,xi)){let Wl=(Tt+wt+sn&3)===0;Hn=Wl?"#cfa96c":(Tt^sn)&1?"#6aa063":"#87b575",Gr=Wl?"#49493f":"#274142",aa=ce.some(([Mg,bg])=>Math.abs(yn-Mg)<.19&&Math.abs(xi-bg)<.24)}else Hn=Tt+wt+sn&1?"#3b7ea4":"#2f6a8d",Gr=Tt+wt+sn&1?"#193550":"#142a40";dt(ae,Tt*ye,wt*ye,sn*ye,ye*1.03,Hn),Ge.push({nx:vt,ny:Wt,nz:kt,dayTint:Hn,nightTint:Gr,isCity:aa})}Xs();let st=ae.children.find(Tt=>Tt.isInstancedMesh)||null,gt=new gn;gt.userData.station=c,ae.add(gt),U.set(c,{spinner:ae,earthMesh:st,voxelMeta:Ge,overlay:gt,overlayDisposables:[],beacons:[],traveler:null,arcCurve:null,spinSpeed:.38,hoverLift:0}),Ol(c),af(c,q.get(c)||null);return}Xs()}let Nn=null,Ka=0,$a=0,Vh=new wn;function q0(){K.updateMatrixWorld(!0);let c=new zn,p=[{g:ot,recolor:!0,station:""},{g:yt,recolor:!0,station:"entrance",measureEntrance:!0},{g:hi,recolor:!1,station:"entrance",measureEntrance:!0},{g:Fr,recolor:!1,station:"entrance",measureEntrance:!0},{g:Kt,recolor:!1,station:""},{g:nt,recolor:!1,station:""},{g:rt,recolor:!1,station:""},{g:ft,recolor:!1,station:""},{g:Lt,recolor:!1,station:""}],b=[{g:qt,recolor:!1,station:""},{g:Rt,recolor:!1,station:""},{g:ke,recolor:!1,station:""},{g:Pt,recolor:!1,station:""},{g:Ke,recolor:!1,station:""},{g:At,recolor:!1,station:""}],y=[...p,...b];if(Ka=p.reduce((k,z)=>k+(De.get(z.g)?.length||0),0),$a=y.reduce((k,z)=>k+(De.get(z.g)?.length||0),0),$a>0){let k=new Array($a),z=[],N=new wn(new P(-.5,-.5,-.5),new P(.5,.5,.5)),ae=new wn;Nn=new In(xe,Re,$a);let ye=0;for(let G of y){let ce=De.get(G.g);if(!ce)continue;let Ge=G.g.matrixWorld;for(let st=0;st<ce.length;st++){let gt=ce[st];pe.set(gt.x,gt.y,gt.z),He.set(gt.w,gt.h,gt.d),$e.setFromEuler(c.set(0,gt.ry,gt.rz)),qe.compose(pe,$e,He),qe.premultiply(Ge),Nn.setMatrixAt(ye,qe),Nn.setColorAt(ye,at.set(gt.tint)),k[ye]=G.station,G.recolor&&z.push({index:ye,base:gt.tint}),G.measureEntrance&&(ae.copy(N).applyMatrix4(qe),Vh.union(ae)),ye++}De.delete(G.g)}Nn.castShadow=!0,Nn.receiveShadow=!0,Nn.userData={station:"",instanceStations:k,recolorIndices:z},Nn.computeBoundingSphere(),K.add(Nn),be.push(Nn)}let E=fn.reduce((k,z)=>k+(De.get(z)?.length||0),0);if(E>0){let k=new In(xe,We,E),z=0;for(let N of fn){let ae=De.get(N);if(!ae)continue;let ye=N.matrixWorld;for(let G=0;G<ae.length;G++){let ce=ae[G];pe.set(ce.x,ce.y,ce.z),He.set(ce.w,ce.h,ce.d),$e.setFromEuler(c.set(0,ce.ry,ce.rz)),qe.compose(pe,$e,He),qe.premultiply(ye),k.setMatrixAt(z,qe),k.setColorAt(z,at.set(ce.tint)),z++}De.delete(N)}k.castShadow=!1,k.receiveShadow=!1,k.userData.station="",k.computeBoundingSphere(),K.add(k),be.push(k)}}q0();for(let[c,p,b]of[["game",.6,3.5],["image",2.9,4.65],["together",-2.2,4.5]])_e[c]=Ie(c,p,0,b),ut[c]={},ds(c,Object.keys(O[c])[0]);function Xs(){for(let[c,p]of De){let b=c.userData.material||Re,y=new In(xe,b,p.length);p.forEach((k,z)=>{pe.set(k.x,k.y,k.z),He.set(k.w,k.h,k.d),$e.setFromEuler(new zn(0,k.ry,k.rz)),qe.compose(pe,$e,He),y.setMatrixAt(z,qe),y.setColorAt(z,at.set(k.tint))});let E=b===We;y.castShadow=!E,y.receiveShadow=!E,y.userData.station=c.userData.station,y.userData.baseColors=p.map(k=>k.tint),y.userData.variant=c.userData.variant||"",c.add(y),be.push(y)}De.clear(),S.dataset.voxelCount=String(xt)}Xs(),re();let vl=new Ls,ti=new Ur;ti.castShadow=!0,ti.shadow.mapSize.set(2048,2048),Object.assign(ti.shadow.camera,{left:-15,right:15,top:15,bottom:-15,near:.5,far:52}),ti.shadow.normalBias=.023,ti.shadow.bias=-12e-5,ti.shadow.radius=3.5;let _l=new Ur;_l.position.set(5,6,10);let xl=new Ur;xl.position.set(-8,3,3),K.add(vl,ti,_l,xl);let Wh=new rs("#ffad5f",1,6,1.6);Wh.position.set(-1.98,1.78,-.97),Zt.add(Wh);let jh=new rs("#ffb663",1,5,1.6);jh.position.set(-1.13,2.07,-.11),Ct.add(jh);let Xh=new rs("#ffb459",1,6,1.6);Xh.position.set(.15,2,.12),_e.readingLamp.add(Xh);let qh=new rs("#ffb05b",1,6.75,1.7);qh.position.set(1.13,2.65,-.37),Fr.add(qh);let yl=document.createElement("canvas");yl.width=yl.height=64;let Yh=yl.getContext("2d"),Zh=Yh.createLinearGradient(0,0,0,64);Zh.addColorStop(0,"rgba(0,0,0,.34)"),Zh.addColorStop(1,"rgba(0,0,0,0)"),Yh.fillStyle=Zh,Yh.fillRect(0,0,64,64);let Gp=new Si(yl),Ml=document.createElement("canvas");Ml.width=Ml.height=64;let Jh=Ml.getContext("2d"),Kh=Jh.createLinearGradient(0,0,64,0);Kh.addColorStop(0,"rgba(0,0,0,.34)"),Kh.addColorStop(1,"rgba(0,0,0,0)"),Jh.fillStyle=Kh,Jh.fillRect(0,0,64,64);let Vp=new Si(Ml),$h=new oi(1,1),Qh=new An({map:Gp,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1,fog:!1}),eu=new An({map:Vp,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1,fog:!1}),Qa=new Ht($h,Qh);Qa.rotation.x=-Math.PI/2,Qa.position.set(0,.012,-3.86),Qa.scale.set(11.86,1.05,1),Qa.renderOrder=1;let eo=new Ht($h,eu);eo.rotation.x=-Math.PI/2,eo.position.set(-5.29,.012,.62),eo.scale.set(1.05,10.02,1),eo.renderOrder=1,K.add(Qa,eo);let ps=j0(K,Te);S.dataset.environment="courtyard";let Yn=new sl(new wn,"#dfb55d");Yn.material.depthTest=!0,Yn.material.transparent=!0,Yn.material.opacity=.32,Yn.visible=!1,Yn.renderOrder=8,K.add(Yn);let en=document.createElement("div");en.className="home-room-hover-title",en.hidden=!0,en.setAttribute("role","tooltip"),S.appendChild(en);let ur=!1,Ci="",tu="",qs=0,bl=()=>{qs&&(clearTimeout(qs),qs=0)},dr=()=>{bl(),ur=!1,Ci="",tu="",en.hidden=!0,en.classList.remove("is-interactive")},Wp=()=>{qs||!Ci||(qs=setTimeout(()=>{qs=0,!ur&&En!==Ci&&dr()},180))},jp=()=>{Ci&&(ur=!0,bl())},Xp=()=>{Ci&&!ur&&(ur=!0,bl())},qp=()=>{ur=!1,En!==Ci&&Wp()},Yp=c=>{c.stopPropagation()},Zp=c=>{if(!c.target?.closest?.("[data-globe-tip-action]")||!Ci)return;c.preventDefault(),c.stopPropagation();let b=Ci;dr(),T.onSelect?.(b)};en.addEventListener("pointerenter",jp),en.addEventListener("pointermove",Xp),en.addEventListener("pointerleave",qp),en.addEventListener("pointerdown",Yp),en.addEventListener("click",Zp),Yn.material.fog=!1;let Ji=new rl(12,48,"#547d71","#8ba698");Ji.material.fog=!1,Ji.position.set(0,.04,.6),Ji.scale.z=.85,Ji.visible=!1,Ji.material.transparent=!0,Ji.material.opacity=.3,K.add(Ji);let Sn=!1,ni=!1,ki=0,ii="overview",En="",Vt=!0,pr=!0,to=!0,Or=null,no=0,Sl=!1,El=0,Pi=!1,io=-1,jt=null,nu=0,fr=!1,Br=0,fs=0,Ys=0,mr=!1,zr=0,Mt=!1,Zn="lounge",kr=[],Zs=[],ri=null,gi="classic",Jt=null,Ki={},gr={},vi={},$i={},vr={},Js={},Ii="",_r=!1,ro=[],Tl=!!T.reducedMotion,kn=Tl||!!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,iu=window.matchMedia?.("(prefers-reduced-motion: reduce)"),so=new Ua,ru=new Ua,wl=new Fe,Al={x:0,y:0},$t=null,xr=null,ao={},oo={photo:null,work:null},su=0,Fn=k0(K,()=>({bounds:a,obstacles:[{id:"door-sweep",x:4.8,z:1.365,halfX:1.18,halfZ:1.285,angle:0},...Object.keys(R).filter(c=>c!=="rug"&&_e[c]?.visible&&vi[c]==="floor").map(c=>{let p=uu(c);return{id:c,x:p.center.x,z:p.center.z,halfX:p.half.x,halfZ:p.half.z,angle:_e[c].rotation.y}})],desk:_e.desk.visible?{approach:_e.desk.localToWorld(new P(-.4,0,2.28)),seat:_e.desk.localToWorld(new P(-.4,.795,1.27)),angle:_e.desk.rotation.y+Math.PI-.18}:null}),c=>T.onResidentChange?.(c)),au=0,Jp=new Gn(new P(0,1,0),0);for(let c of Object.keys(R)){let p=_e[c];p.updateWorldMatrix(!0,!0);let b=p.matrixWorld.clone().invert(),y=new wn;p.traverse(E=>{E.isInstancedMesh&&(E.computeBoundingBox(),y.union(E.boundingBox.clone().applyMatrix4(b.clone().multiply(E.matrixWorld))))}),vr[c]=y,Js[c]={legacy:y.clone()},gr[c]=O[c]?Object.keys(O[c])[0]:"default",vi[c]=c==="calendar"?"left-wall":c==="art"?"back-wall":"floor",$i[c]={x:p.position.x,y:p.position.y,z:p.position.z,rotation:p.rotation.y*180/Math.PI,style:"oak",model:gr[c],surface:vi[c]},Ki[c]="oak"}function Y0(c,p){if(c==="rug")return;if(p!=="floor"){Xe.delete(c);return}let b=vr[c];if(b.isEmpty()){Xe.delete(c);return}let y=b.getCenter(pe),E=b.getSize(He);Xe.set(c,{cx:y.x,cz:y.z,sx:E.x*1.33+.46,sz:E.z*1.33+.46})}function Ks(){let c=0;for(let[p,b]of Xe){if(c>=64)break;let y=_e[p];!y?.visible||vi[p]!=="floor"||(pe.set(b.cx,.053,b.cz),He.set(b.sx,b.sz,1),ve.compose(pe,L,He),j.multiplyMatrices(y.matrixWorld,ve),ht.setMatrixAt(c++,j))}ht.count=c,ht.visible=c>0,c>0&&(ht.instanceMatrix.needsUpdate=!0)}let Z0=new Set(W.map(c=>c.group)),Rl=new Set,yr=null,Mr=null,lo=!1,co=!0;function ms(){co=!0}function $s(){if(lo){for(let c of Rl)c.visible=!0;Rl.clear(),yr&&(yr.visible=!1),Mr&&(Mr.visible=!1),lo=!1}}function Kp(c,p,b){b&&(b.removeFromParent(),b.dispose());let y=0;for(let ye of c)y+=ye.count;if(!y)return null;let E=new In(xe,p,y),k=new Array(y),z=new ct,N=new Je,ae=0;for(let ye of c){let G=ye.matrixWorld,ce=ye.userData.station||"";for(let Ge=0;Ge<ye.count;Ge++)ye.getMatrixAt(Ge,z),z.premultiply(G),E.setMatrixAt(ae,z),ye.instanceColor?ye.getColorAt(Ge,N):N.set("#ffffff"),E.setColorAt(ae,N),k[ae]=ce,ae++;ye.visible=!1,Rl.add(ye)}return E.castShadow=!0,E.receiveShadow=!0,E.userData={station:"",instanceStations:k},E.computeBoundingSphere(),K.add(E),E}function ou(){if(Mt){$s(),co=!1;return}if(!co&&lo)return;$s(),K.updateMatrixWorld(!0);let c=[],p=[],b=y=>{if(!(!y.visible||Z0.has(y))){if(y.isInstancedMesh&&y.count>0){y.material===Re?c.push(y):y.material===Ue&&p.push(y);return}for(let E of y.children)b(E)}};for(let y of Object.keys(R))U.has(y)||!_e[y]||b(_e[y]);Xn&&b(Xn),yr=Kp(c,Re,yr),Mr=Kp(p,Ue,Mr),lo=!!(yr||Mr),co=!1}let $p=[];function Li(c,p,b,y,E=1){let k=new An({color:y,transparent:E<1,opacity:E,depthWrite:E===1,fog:!1});$p.push(k);let z=new Ht(xe,k);return z.position.set(...p),z.scale.set(...b),c.add(z),z}let Qp=Ie("",-.32,.94,.02,0,_e.stool),ef=Array.from({length:7},(c,p)=>Li(Qp,[0,p*.1,0],[.08,.07,.07],"#f9eee0",.35)),ho=Ie("",0,1.8,0,0,_e.garden);Li(ho,[0,0,0],[.07,.2,.07],"#6b533c");let J0=[-1,1].map(c=>{let p=Ie("",c*.04,0,0,0,ho);return Li(p,[c*.11,.045,0],[.22,.21,.045],"#e3b15e"),Li(p,[c*.08,-.09,0],[.15,.11,.045],"#e6d5a3"),Li(p,[c*.16,.08,.025],[.06,.07,.025],"#825f4e"),p}),Hr=Ie("",.86,-1.23,.41,0,ft);Li(Hr,[0,0,0],[.3,.25,.23],"#8c9e9a"),Li(Hr,[.14,.13,0],[.19,.2,.2],"#cabca0"),Li(Hr,[.24,.11,0],[.12,.065,.1],"#cb9a4c"),Li(Hr,[.19,.17,.105],[.035,.035,.02],"#344a47"),Li(Hr,[-.18,-.01,0],[.18,.08,.14],"#607d78");for(let c of[-.07,.07])Li(Hr,[c,-.15,.01],[.045,.1,.05],"#b08b52");let tf=Ie("",0,1.4,0,0,_e.garden),K0=Array.from({length:8},(c,p)=>Li(tf,[Math.sin(p*2.4)*.6,p%3*.24,Math.cos(p*2.4)*.6],[.06,.06,.06],"#e6f4ae")),Cl={steam:Qp,butterfly:ho,bird:Hr,fireflies:tf};Object.values(Cl).forEach(c=>{c.visible=!1});let $0={steam:"杯口升起一缕热气，慢慢散在小屋里。",butterfly:"一只小蝴蝶绕着绿植，轻轻停了一会儿。",bird:"窗沿落下一只小鸟，歪着脑袋看了看。",fireflies:"叶片间亮起几粒萤火，像藏起来的小星星。"},si=T.light||"day",br=T.weather||"unknown",Qs=!0,ea=!0,Pl=0,ta=0,Il=0,Cn="",lu="",uo=40+Math.random()*35;function cu(){return!ni||Mt||Pi}function Q0(){return{condition:br,light:si,motion:Qs&&!kn,events:ea,paused:cu(),weatherPaused:!ni||Mt||!Qs||kn,event:Cn||null,eventElapsed:ta,nextIn:uo,elapsed:Pl,precipitation:ps.getState().particles>0,courtyard:ps.getState(),fog:{near:K.fog?.near,far:K.fog?.far}}}function po(){Object.values(Cl).forEach(c=>{c.visible=!1}),Cn="",ta=0,Il=0,uo=90+Math.random()*150,Vt=!0,T.onMoment?.(null)}function nf(c=!1){if(Sn||cu()||Cn||c&&!ea)return!1;let p=!["rain","snow","storm","mist"].includes(br),b=["steam"];si==="night"&&p&&b.push("fireflies"),si!=="night"&&p&&b.push("bird"),si!=="night"&&["clear","cloudy"].includes(br)&&b.push("butterfly");let y=b.filter(E=>E!==lu);return Cn=(y.length?y:b)[Math.floor(Math.random()*(y.length||b.length))],lu=Cn,ta=0,Il=12,Cl[Cn].visible=!0,Ll(0),Vt=!0,Yt(),T.onMoment?.({id:Cn,caption:$0[Cn]}),!0}function Ll(c){Cn==="steam"&&ef.forEach((p,b)=>{let y=(b/ef.length+c*.2)%1;p.position.set(Math.sin(y*7+b)*.08,y*.72,Math.cos(y*6)*.025),p.material.opacity=Math.sin(y*Math.PI)*.46}),Cn==="butterfly"&&(ho.position.set(Math.sin(c*.7)*.52,1.85+Math.sin(c*.9)*.18,Math.cos(c*.7)*.42),ho.rotation.y=-c*.7,J0.forEach((p,b)=>{p.rotation.y=(b?1:-1)*(.4+Math.sin(c*9)*.55)})),Cn==="bird"&&(Hr.rotation.y=Math.sin(c*.6)*.25),Cn==="fireflies"&&K0.forEach((p,b)=>{p.position.set(Math.sin(b*2.4+c*.3)*.65,b%3*.24+Math.sin(c*.6+b)*.1,Math.cos(b*2.4+c*.3)*.6)})}function Dl(c,p=!1){let b=cu();for(let[E,k]of Object.entries(Cl)){let z=E===Cn&&!b;k.visible!==z&&(k.visible=z,Vt=!0)}if(!ni||Mt)return;let y=Math.min(c,kn?.5:.1);Cn&&!b?(Il-=y,Il<=0&&po()):!b&&ea&&!$t&&!jt&&(uo-=y,uo<=0&&nf(!0)),!(!Qs||kn)&&(Pl+=y,Cn&&!b&&(ta+=y),p&&(ps.tick(Pl)&&(Vt=!0),Cn&&!b&&(Ll(ta),Vt=!0)))}function eg(c={}){let p=["clear","cloudy","rain","snow","storm","mist"].includes(c.condition)?c.condition:"unknown",b=Qs!==(c.motion!==!1),y=ea!==(c.events!==!1);Qs=c.motion!==!1,ea=c.events!==!1,p!==br&&(br=p,Cn&&po(),Mo(si,!0)),y&&!ea&&Cn&&po(),b&&(Qs||Ll(0),Vt=!0,Yt()),T.onAtmosphereChange?.()}function tg(){po(),lu="",Pl=0,ta=0,uo=40+Math.random()*35,br="unknown",Mo(si,!0)}let gs=c=>Math.round(c*100)/100;function _i(){return{version:1,houseStyle:Jt?.target||gi,items:{...structuredClone(se),...Object.fromEntries(Object.keys(R).map(c=>[c,{x:gs(_e[c].position.x),y:gs(_e[c].position.y),z:gs(_e[c].position.z),rotation:gs(lt.radToDeg(_e[c].rotation.y)),style:Ki[c],model:gr[c],surface:vi[c],...Q.has(c)?{stored:!0}:{}}]))}}}function Ul(c){return _e[c].updateWorldMatrix(!0,!0),vr[c].clone().applyMatrix4(_e[c].matrixWorld)}function ng(){return Ii||(Q.has(Zn)?"已收纳。位置与外观仍保留，功能可以从清单打开。":vi[Zn]!=="floor"?"沿墙拖动；方向键左右移动、上下调高低。挂件会避开窗户和家具。":Zn==="rug"?"地毯可铺在家具下。拖动摆放，空白处旋转视角。":"拖动摆放，重叠时保留上一个位置。方向键微调，R 旋转，Ctrl / ⌘ Z 撤销。")}function vs(){S.dataset.placementBlocked=String(_r),T.onEditorChange?.({editing:Mt,houseStyle:gi,id:Zn,label:R[Zn],item:_i().items[Zn],canUndo:kr.length>0,canRedo:Zs.length>0,hint:ng(),blocked:_r})}function na(c){JSON.stringify(c)!==JSON.stringify(_i())&&(kr.push(c),kr.length>60&&kr.shift(),Zs=[]),vs()}function Nl(c){if(typeof c!="string")return"classic";let p=M[c]||c;return Object.hasOwn(f,p)?p:"classic"}function fo(c){let p=Nl(c);if(S.dataset.houseStyle=p,p===gi){Mo(si,!0);return}p!=="classic"&&!It[p]&&ei(p),gi=p,Nn&&(Nn.count=p==="classic"?$a:Ka),Ja.visible=p==="classic";for(let[E,k]of Object.entries(It))k.visible=E===p,k.userData.parts.forEach(z=>{z.visible=k.visible});let b=_[p],y=b?{[u.tealDark]:b.edge,[u.edge]:b.edge,[u.wood]:b.wood,[u.oak]:b.wood,"#c6cab9":b.floor[1]}:{};if(Nn?.userData?.recolorIndices?.length){for(let E of Nn.userData.recolorIndices)Nn.setColorAt(E.index,at.set(y[E.base]||E.base));Nn.instanceColor&&(Nn.instanceColor.needsUpdate=!0)}if(K.updateMatrixWorld(!0),En="",Vt=!0,me.shadowMap.needsUpdate=!0,fr&&ii==="overview"&&!Mt&&!Pi&&!jt&&Qi===null){let E=vo();fe.position.fromArray(E.position),ue.target.fromArray(E.target),fe.fov=E.fov,fe.updateProjectionMatrix()}Mo(si,!0)}function hu(c,p){let b=Nl(c);if(b===gi&&!Jt){p?.();return}if(b!=="classic"&&!It[b]&&ei(b),kn||!ni){Jt=null,Er(1),fo(b),p?.(),Yt();return}let y=Jt?Z:1;Jt={target:b,phase:"degrade",elapsed:0,degradeDuration:Math.max(.18,.44*y),growDuration:.62,startProgress:y,onCommitted:p},Yt()}function ig(c){if(!Jt)return;Jt.elapsed+=Math.min(c,.06);let p=b=>b<.5?2*b*b:1-Math.pow(-2*b+2,2)/2;if(Jt.phase==="degrade"){let b=Math.min(1,Jt.elapsed/Jt.degradeDuration),y=lt.lerp(Jt.startProgress,0,p(b));Er(y),b>=1&&(fo(Jt.target),Jt.onCommitted?.(),Jt.onCommitted=null,Jt.phase="grow",Jt.elapsed=0,Er(0))}else{let b=Math.min(1,Jt.elapsed/Jt.growDuration),y=1-Math.pow(1-b,3);Er(y),b>=1&&(Jt=null,Er(1),me.shadowMap.needsUpdate=!0)}Vt=!0}function rg(c){if(!Mt)return;let p=_i(),b=Nl(c);b===gi&&!Jt||hu(b,()=>na(p))}function rf(c,p){if(Ki[c]===p)return;$s();let b=!O[c]&&h.includes(p),y=d[p];!O[c]&&(p==="cream"||p==="ink")&&!ut[c][p]&&(hn(c,p),Xs()),b&&!ut[c][p]&&(mi(c,p),Xs()),Ki[c]=p;let E=p==="cream"?{[u.oak]:"#e6ddc6",[u.wood]:"#c8b696",[u.edge]:"#ab987d",[u.teal]:"#d5cdb5",[u.tealDark]:"#879287",[u.tealLight]:"#e8dcc5",[u.rose]:"#cfa796"}:p==="ink"?{[u.oak]:"#78654f",[u.wood]:"#675541",[u.edge]:"#3f464b",[u.teal]:"#3f546c",[u.tealDark]:"#293b50",[u.tealLight]:"#74899b",[u.rose]:"#bc794f"}:y?{[u.oak]:y.wood,[u.wood]:y.wood,[u.edge]:y.edge,[u.teal]:y.accent,[u.tealDark]:y.dark,[u.tealLight]:y.light,[u.rose]:y.rose,"#d8b68b":y.wood,"#c9a779":y.light,"#dc9b79":y.rose}:{};p==="oak"&&H.has(c)&&(E[u.teal]=H.get(c).accent);let k=["#6e9990","#82a89a","#a9c3ac","#c89669","#d4a87a","#bd895d","#e5d8b8","#dbcaab","#6b9890","#498985","#c97149"];_e[c].traverse(z=>{!z.isInstancedMesh||z.userData.variant||(z.userData.baseColors.forEach((N,ae)=>{let ye=p!=="oak"&&k.includes(N)?y?.fabric||(p==="cream"?"#e1d7c4":"#546c85"):N;z.setColorAt(ae,at.set(E[N]||ye))}),z.instanceColor.needsUpdate=!0)});for(let[z,N]of Object.entries(ut[c])){N.visible=z===p;for(let ae of N.userData.doorPanels||[])ae.visible=N.visible}for(let z of Ft[c]||[])z.visible=!b;ms()}function sg(c){let p=`${gr[c]}:${Ki[c]}`;if(!Js[c][p]){let b=W.map(z=>z.group.rotation.y);for(let z of W)z.group.rotation.y=0;let y=_e[c];y.updateWorldMatrix(!0,!0);let E=y.matrixWorld.clone().invert(),k=new wn;y.traverse(z=>{if(z.isInstancedMesh){for(let N=z;N!==y;N=N.parent)if(!N.visible&&!Rl.has(N))return;z.boundingBox||z.computeBoundingBox(),k.union(z.boundingBox.clone().applyMatrix4(E.clone().multiply(z.matrixWorld)))}}),Js[c][p]=k,W.forEach((z,N)=>{z.group.rotation.y=b[N]})}vr[c]=Js[c][p].clone()}function ag(c){return O[c]?.[gr[c]]?.surfaces||["floor"]}function Sr(c,p={}){$s();let b=_e[c],y=$i[c],E=(ce,Ge)=>typeof ce=="number"&&Number.isFinite(ce)?ce:Ge,k=O[c]&&typeof p.model=="string"&&Object.hasOwn(O[c],p.model)?p.model:y.model;if(k!==gr[c]){(H.has(c)||["game","image","together"].includes(c))&&!ln[c]?.[k]&&ds(c,k);for(let[ce,Ge]of Object.entries(ln[c]||{}))Ge.visible=ce===k;gr[c]=k,Ki[c]=""}rf(c,typeof p.style=="string"&&Object.hasOwn(o,p.style)?p.style:"oak"),sg(c);let z=ag(c);vi[c]=z.includes(p.surface)?p.surface:z.includes(y.surface)?y.surface:z[0];let N=vi[c],ae=N!=="floor";Y0(c,N),b.rotation.y=ae?N==="left-wall"?Math.PI/2:0:lt.degToRad((E(p.rotation,y.rotation)%360+360)%360);let ye=vr[c].clone().applyMatrix4(new ct().makeRotationY(b.rotation.y));b.position.x=gs(lt.clamp(E(p.x,y.x),a.minX-ye.min.x,a.maxX-ye.max.x)),b.position.z=gs(lt.clamp(E(p.z,y.z),a.minZ-ye.min.z,a.maxZ-ye.max.z)),N==="back-wall"&&(b.position.z=a.minZ-ye.min.z),N==="left-wall"&&(b.position.x=a.minX-ye.min.x);let G=N==="left-wall"&&b.position.z+ye.max.z>a.lowWallStart?a.lowWallTop:a.wallTop;b.position.y=ae?gs(lt.clamp(E(p.y,y.y||2.8),.22-ye.min.y,G-ye.max.y)):0,b.updateWorldMatrix(!0,!0),Ks(),Se(),ms(),Vt=!0,me.shadowMap.needsUpdate=!0}function uu(c){let p=_e[c],b=vr[c],y=b.getCenter(new P),E=b.getSize(new P).multiplyScalar(.5),k=p.localToWorld(y),z=p.rotation.y;return{center:k,half:E,axes:[new P(Math.cos(z),0,-Math.sin(z)),new P(Math.sin(z),0,Math.cos(z))]}}function og(c,p){let b=p.center.clone().sub(c.center);return Math.abs(b.y)>=c.half.y+p.half.y-.025?!1:[...c.axes,...p.axes].every(y=>{let E=k=>k.half.x*Math.abs(k.axes[0].dot(y))+k.half.z*Math.abs(k.axes[1].dot(y));return Math.abs(b.dot(y))<E(c)+E(p)-.025})}function mo(c,p=Object.keys(R)){let b=Ul(c),y=vi[c];if(b.min.x<a.minX-.015||b.max.x>a.maxX+.015||b.min.z<a.minZ-.015||b.max.z>a.maxZ+.015||b.min.y<-.1||b.max.y>a.wallTop+.015)return"超出房间边界";if(y==="left-wall"&&b.max.z>a.lowWallStart&&b.max.y>a.lowWallTop+.015)return"此处是矮墙，挂件需要降低或移向里侧";if(y==="back-wall"&&b.max.x>-5.55&&b.min.x<-1.55&&b.max.y>1.38&&b.min.y<4.55)return"这里是窗户，请移到窗边的实墙";if(c!=="rug"&&b.max.x>3.62&&b.max.z>.08&&b.min.z<2.65&&b.min.y<3.48)return"请给房门留出开合空间";if(c==="rug")return"";let E=uu(c),k=p.find(z=>z!==c&&z!=="rug"&&_e[z]?.visible&&og(E,uu(z)));return k?`与${R[k]}重叠`:""}function Fl(c,p,b){if(Sr(c,p),!mo(c,b))return!0;let y=_e[c].position.clone(),E=vi[c],k=[],z=E!=="floor";for(let N=-48;N<=48;N++)for(let ae=z?-19:-40;ae<=(z?19:40);ae++)k.push([N,ae]);k.sort((N,ae)=>N[0]**2+N[1]**2-ae[0]**2-ae[1]**2);for(let[N,ae]of k){let ye=E==="left-wall"?y.x:y.x+N*.25,G=E==="back-wall"?y.z:y.z+(z?-N:ae)*.25;if(Sr(c,{...p,x:ye,z:G,y:z?y.y+ae*.25:0}),!mo(c,b))return!0}return!1}function du(c,p,b=!1){let y=_i().items[c];if(Q.has(c))return Sr(c,p),!0;Sr(c,p);let E=mo(c);return _r=!1,Ii="",E&&!(b&&Fl(c,p))?(Sr(c,y),_r=!0,Ii=`${E}，已保留原位。可先移动家具再切换外观。`,!1):(E&&(Ii="已放到附近的空位，可继续拖动微调。"),_e[c].visible=!0,te.delete(c),!0)}function ia(c){let p=c?.version===1&&c.items&&typeof c.items=="object"?c.items:$i;for(let y of Object.keys(se))delete se[y];for(let[y,E]of Object.entries(p))/^ext-[0-9a-f]{24}$/.test(y)&&!R[y]&&E&&typeof E=="object"&&(se[y]=structuredClone(E));fo(c?.version===1?c.houseStyle:"classic"),Ii="",_r=!1,ro=[];let b=[];for(let y of Object.keys(R)){_e[y].visible=!0,te.delete(y),Q.delete(y);let E=p[y]&&typeof p[y]=="object"?p[y]:$i[y];if(Sr(y,E),E.stored===!0){Q.add(y),_e[y].visible=!1;continue}if(mo(y,b)&&(ro.push(y),!Fl(y,E,b)&&!Fl(y,$i[y],b))){if(H.has(y)){Sr(y,E),_e[y].visible=!1,te.add(y);continue}if(p!==$i){ia(null),Ii="原布局没有足够空位，已恢复默认布置；浏览器中的原记录仍保留。",vs();return}}b.push(y)}ro.length&&(Ii=`已为${ro.map(y=>R[y]).join("、")}避让重叠或门窗；保存后记住新位置。`),K.updateMatrixWorld(!0),Ks(),Se(),ms(),vs(),Yt()}function pu(c){if(c){for(let p of c.overlayDisposables||[])try{p.dispose?.()}catch{}c.overlayDisposables=[],c.beacons=[],c.traveler=null,c.arcCurve=null,c.overlay&&c.overlay.clear()}}function sf(c,p,b=.355){let y=lt.degToRad(lt.clamp(Number(c)||0,-90,90)),E=lt.degToRad(lt.clamp(Number(p)||0,-180,180));return new P(b*Math.cos(y)*Math.cos(E),b*Math.sin(y),b*Math.cos(y)*Math.sin(E))}function lg(){let c=new Date,p=Date.UTC(c.getUTCFullYear(),0,0),b=Math.floor((c.getTime()-p)/864e5),y=lt.degToRad(-23.44*Math.cos(2*Math.PI*(b+10)/365)),E=c.getUTCHours()+c.getUTCMinutes()/60,k=lt.degToRad((12-E)*15);return new P(Math.cos(y)*Math.cos(k),Math.sin(y),Math.cos(y)*Math.sin(k)).normalize()}function Ol(c){let p=U.get(c);if(!p?.earthMesh||!p.voxelMeta?.length)return;let b=lg(),y=si==="night"?1:si==="dusk"?.72:.42,E=new Je,k=new Je,z=new Je("#efb468"),N=new Je("#f6d67a"),ae=p.voxelMeta;for(let ye=0;ye<ae.length;ye++){let G=ae[ye],ce=G.nx*b.x+G.ny*b.y+G.nz*b.z;if(ce>.14)E.set(G.dayTint);else if(ce>=-.14){let Ge=(ce+.14)/.28;E.set(G.nightTint).lerp(k.set(G.dayTint),Ge).lerp(z,(1-Math.abs(Ge*2-1))*.34)}else G.isCity?E.set(G.nightTint).lerp(N,.55+y*.42):E.set(G.nightTint);p.earthMesh.setColorAt(ye,E)}p.earthMesh.instanceColor&&(p.earthMesh.instanceColor.needsUpdate=!0),Vt=!0}function af(c,p){let b=U.get(c);if(!b?.overlay)return;pu(b);let y=b.overlay,E=gt=>(b.overlayDisposables.push(gt),gt),k=gt=>gt&&Number.isFinite(Number(gt.lat))&&Number.isFinite(Number(gt.lon)),z=E(new Wn(.038,.062,.038)),N=E(new Wn(.056,.056,.056)),ae=new P(0,1,0),ye=(gt,Tt,wt,sn,Be=.355)=>{let Ye=sf(gt,Tt,1).normalize(),vt=new gn;vt.userData={station:c,baseRadius:Be,dir:Ye};let Wt=new Ht(z,E(new An({color:wt,toneMapped:!1,fog:!1})));Wt.position.y=.028,Wt.userData.station=c;let kt=new Ht(N,E(new An({color:sn,toneMapped:!1,fog:!1})));return kt.position.y=.074,kt.userData.station=c,vt.add(Wt,kt),vt.position.copy(Ye).multiplyScalar(Be),vt.quaternion.setFromUnitVectors(ae,Ye),y.add(vt),b.beacons.push(vt),vt.position.clone()},G=p?.primary;if(!k(G)){ye(35,118,"#d97a58","#f4ca64",.345),Vt=!0;return}let ce=ye(Number(G.lat),Number(G.lon),"#e06d53","#f4ca64"),Ge=Array.isArray(p?.waypoints)?p.waypoints.slice(0,6).filter(k):[];if(Ge.length){let gt=E(new Wn(.028,.028,.028)),Tt=E(new An({color:"#fff6df",toneMapped:!1,fog:!1}));for(let wt of Ge){let sn=new Ht(gt,Tt);sn.position.copy(sf(Number(wt.lat),Number(wt.lon),.362)),sn.userData.station=c,y.add(sn)}}let st=p?.companion_peer;if(p?.arc?.same_city||st?.co_present){let gt=ce.clone().normalize(),Tt=new P().crossVectors(gt,Math.abs(gt.y)<.9?ae:new P(1,0,0)).normalize(),wt=new P().crossVectors(gt,Tt).normalize(),sn=Array.from({length:25},(Ye,vt)=>{let Wt=vt/24*Math.PI*2;return ce.clone().addScaledVector(gt,.042).addScaledVector(Tt,Math.cos(Wt)*.085).addScaledVector(wt,Math.sin(Wt)*.085)}),Be=new Ts(E(new Nt().setFromPoints(sn)),E(new Dr({color:"#f6d67a",transparent:!0,opacity:.9,toneMapped:!1,fog:!1})));Be.userData.station=c,y.add(Be)}else if(k(st)){let gt=ye(Number(st.lat),Number(st.lon),"#4f9d95","#a7e6dc"),Tt=ce.distanceTo(gt);if(Tt>.03){let wt=ce.clone().add(gt).multiplyScalar(.5);wt.lengthSq()<1e-4&&wt.set(0,1,0),wt.normalize().multiplyScalar(.355*(1.34+Math.min(.32,Tt*.35)));let sn=new As(ce.clone().multiplyScalar(1.06),wt,gt.clone().multiplyScalar(1.06)),Be=new Ts(E(new Nt().setFromPoints(sn.getPoints(22))),E(new Dr({color:"#f4ca64",transparent:!0,opacity:.82,toneMapped:!1,fog:!1})));Be.userData.station=c;let Ye=new Ht(E(new Wn(.036,.036,.036)),E(new An({color:"#fff6df",toneMapped:!1,fog:!1})));Ye.position.copy(sn.getPoint(0)),Ye.userData.station=c,y.add(Be,Ye),b.arcCurve=sn,b.traveler=Ye}}Vt=!0}function cg(c,p){Sn||!c||!p&&!q.get(c)||(q.set(c,p?structuredClone(p):null),U.has(c)&&(af(c,p||null),Ol(c),Yt()))}function of(c){$s(),se[c]=_i().items[c],Xe.delete(c),pu(U.get(c)),_e[c].traverse(p=>{if(!p.isInstancedMesh)return;let b=be.indexOf(p);b>=0&&be.splice(b,1),xt-=p.count,p.dispose()}),_e[c].removeFromParent();for(let p of[_e,R,A,O,ut,ln,Ki,gr,vi,$i,vr,Js])delete p[c];H.delete(c),U.delete(c),te.delete(c),Q.delete(c),Ks(),ms()}function lf(c){if(Sn||!Array.isArray(c))return;if(Mt){he=structuredClone(c);return}let p=c.filter(y=>/^ext-[0-9a-f]{24}$/.test(y?.id)),b=new Set(p.map(y=>y.id));for(let y of H.keys())b.has(y)||of(y);for(let y of p){let E=y.id,k=["pedestal","camera","telephone","chess","gallery","monitor","globe"].includes(y.model)?y.model:"pedestal",z={...y,model:k,accent:/^#[0-9a-f]{6}$/i.test(y.accent)?y.accent:u.teal},N=H.get(E);if(N&&N.model!==k&&of(E),H.set(E,z),R[E]=String(z.label||"拓展家具"),A[E]={...A[E]||{},label:R[E],...z.richTooltip?{richTooltip:z.richTooltip}:{}},_e[E]){if(N.accent!==z.accent){let ce=Ki[E];Ki[E]="",rf(E,ce)}continue}let ae=k==="gallery"?i:["floor"];O[E]={[k]:{label:R[E],surfaces:ae}},_e[E]=Ie(E),ut[E]={},Js[E]={},gr[E]=k,Ki[E]="",vi[E]=ae[0];let ye=k==="globe"?{x:2.1,z:1.2}:{x:0,z:.5};$i[E]={x:ye.x,y:k==="gallery"?3.4:0,z:k==="gallery"?-4.2:ye.z,rotation:0,style:"oak",model:k,surface:ae[0]},ds(E,k);let G=se[E]||$i[E];G.stored===!0?(Sr(E,G),_e[E].visible=!1,Q.add(E)):Fl(E,G,Object.keys(R).filter(ce=>ce!==E))||(Sr(E,G),_e[E].visible=!1,te.add(E)),delete se[E]}R[Zn]||(Zn="lounge"),A[ii]||(ii="overview"),En="",xr=null,Ks(),Se(),ms(),me.shadowMap.needsUpdate=!0,Vt=!0,S.dataset.voxelCount=String(xt),vs(),Yt()}function go(c){let p=ao[c];p&&(p.removeFromParent(),p.geometry.dispose(),p.material.map?.dispose(),p.material.dispose(),delete ao[c])}function cf(c,p,b){go(c),p.colorSpace=Mn;let y=c==="photo",E=new Ht(new oi(y?.47:.78,y?.69:.62),new An({map:p,side:ci,fog:!1}));E.userData={station:y?"art":"desk",roomObject:structuredClone(b.ref),title:b.title},y?(E.position.set(0,0,.16),_e.art.add(E)):(E.rotation.x=-Math.PI/2,E.rotation.z=-.12,E.position.set(.96,1.45,.27),_e.desk.add(E)),ao[c]=E,Vt=!0,Yt()}function Bl(c){let p=c?.ref;return p?[p.kind,p.id,p.revision,p.scope].join("\0"):""}function hg(c){if(!(Sn||!c)){if(Object.hasOwn(c,"work")&&Bl(c.work)!==Bl(oo.work)&&(oo.work=c.work,go("work"),c.work)){let p=document.createElement("canvas");p.width=520,p.height=410;let b=p.getContext("2d");b.fillStyle="#fff4d8",b.fillRect(0,0,520,410),b.fillStyle="#3e514a",b.font="bold 30px sans-serif",b.fillText(String(c.work.title||"原稿").slice(0,14),32,62),b.font="24px sans-serif";let y=[...String(c.work.summary||"")];for(let E=0;E<5;E++)b.fillText(y.slice(E*17,E*17+17).join(""),32,125+E*46);cf("work",new Si(p),c.work)}if(Object.hasOwn(c,"photo")&&(Bl(c.photo)!==Bl(oo.photo)||c.photo?.image!==oo.photo?.image)){let p=++au;oo.photo=c.photo,go("photo");let b=c.photo;if(b&&/^data:image\/(jpeg|png);base64,/.test(b.image||"")){let y=new Image;y.onload=()=>{if(Sn||p!==au)return;let E=document.createElement("canvas");E.width=470,E.height=690;let k=E.getContext("2d"),z=Math.min(450/y.width,670/y.height);k.fillStyle="#fff4d8",k.fillRect(0,0,470,690),k.drawImage(y,(470-y.width*z)/2,(690-y.height*z)/2,y.width*z,y.height*z),cf("photo",new Si(E),b)},y.src=b.image}}Vt=!0,Yt()}}function ug(c){if(!Mt)return;let p=_i(),b={...p.items[Zn],...c};c.model&&c.model!==p.items[Zn].model&&(delete b.surface,b.y=2.8),du(Zn,b,!!(c.model||c.surface||c.style)),na(p),Yt()}function dg(c){if(!Mt||!R[Zn])return;let p=_i(),b=Zn;_r=!1,Ii="",c?(Q.add(b),te.delete(b),_e[b].visible=!1):(Q.delete(b),du(b,p.items[b],!0)||(p.items[b].stored&&Q.add(b),_e[b].visible=!1,Ii="房间暂时没有合适空位，仍保留在收纳中。可先移动或收纳其他家具。")),En="",Ks(),Se(),ms(),me.shadowMap.needsUpdate=!0,Vt=!0,na(p),Yt()}function fu(c){!Mt||!R[c]||(Zn=c,En="",Ii="",_r=!1,vs(),Yt())}function pg(c){if(bo(),!c&&Jt){let p=Jt;Jt=null,Er(1),fo(p.target),p.onCommitted?.()}if(Mt=!!c,Ji.visible=Mt,kr=[],Zs=[],Mt?$s():ms(),ii="overview",En="",dr(),_o("overview"),vs(),!Mt&&he){let p=he;he=null,lf(p)}Dl(0),T.onAtmosphereChange?.(),Yt()}function fg(c=!1){if(!Mt)return;let p=c?Zs:kr,b=c?kr:Zs;p.length&&(b.push(_i()),ia(p.pop()))}function vo(){let c=Math.max(1,1.23/fe.aspect),p=["coastal","washitsu","cabin"].includes(gi),b=p?17.34:15.6,y=lt.radToDeg(2*Math.atan(Math.tan(lt.degToRad(b))*c));return{position:[11.6,14.7,20.43],target:[0,.72,p?1.86:.63],fov:y,framed:!0}}let Qi=null,mu=.7;function mg(){return Jt?Z<1:Z<mu}function Er(c){if(Sn)return;let p=lt.clamp(Number(c)||0,0,1),b=Jt?p:Math.min(1,p/mu);if(b>=1)V.constant=1e6,le&&(me.shadowMap.needsUpdate=!0,le=!1);else{let E=Jt?p:b;V.constant=E<.78?lt.lerp(.06,5.05,E/.78):lt.lerp(5.05,18.5,(E-.78)/(1-.78))}Z=p,_f(),Vt=!0}function gu(c){if(Sn)return;let p=lt.clamp(Number(c)||0,0,1);Pi&&ra(),Qi=p<1?p:null,ii="overview",En="",jt=null,vu(),fr=!0;let b=zl(vo()),y=Z<1?.66:.38;fe.position.copy(b.t).lerp(b.p,y+(1-y)*p),ue.target.copy(b.t),fe.fov=b.fov,fe.updateProjectionMatrix(),Yt()}function hf(c){if(c==="overview")return Mt?{position:[7.8,17,12.8],target:[0,0,0],fov:40}:vo();let p=_e[c];if(!p||!p.visible)return vo();let b=vr[c]?.getCenter(new P)||new P(0,1.6,0),y=p.localToWorld(b),E=new P(c==="bed"?-2.55:2.7,3.4,7.2).applyAxisAngle(new P(0,1,0),p.rotation.y);return{position:xo(y.clone().add(E)).toArray(),target:y.toArray(),fov:40,focusId:c}}function uf(){return!Mt&&co&&ou(),[...lo?[yr,Mr].filter(Boolean):[],...be,zi,...Object.values(ao),...Mt?[]:Fn.meshes].filter(p=>{for(let b=p;b;b=b.parent)if(!b.visible)return!1;return!0})}function df(c){if(!c)return"";let p=c.object?.userData;return p?.instanceStations&&Number.isInteger(c.instanceId)?p.instanceStations[c.instanceId]||"":p?.station||""}function zl(c){let p=new P(...c.position),b=new P(...c.target);if(!c.framed&&fe.aspect<1.25&&p.sub(b).multiplyScalar(1+(1.25-fe.aspect)*.64).add(b),c.focusId){K.updateMatrixWorld(!0);let y=uf(),E=p.clone().sub(b),k=[[0,0],[-.5,0],[.5,0],[-.9,1],[.9,1],[0,4]],z=Ul(c.focusId).getSize(new P).multiplyScalar(.37),N=[b,b.clone().add(new P(z.x,0,0)),b.clone().add(new P(-z.x,0,0)),b.clone().add(new P(0,0,z.z)),b.clone().add(new P(0,0,-z.z)),b.clone().add(new P(0,z.y,0))],ae=-1;for(let[ye,G]of k){let ce=xo(E.clone().applyAxisAngle(new P(0,1,0),ye).add(b));ce.y+=G;let Ge=0;for(let st of N){ru.set(ce,st.clone().sub(ce).normalize()),ru.far=ce.distanceTo(st)+.1;let gt=ru.intersectObjects(y,!1)[0];(!gt||df(gt)===c.focusId)&&Ge++}if(Ge>ae&&(ae=Ge,p.copy(ce)),Ge===N.length)break}}return{p,t:b,fov:c.fov||38}}function vu(){fr||(ue.enableDamping=!1,ue.update(),ue.enableDamping=!0),fe.up.set(0,1,0)}function pf(c,p=1.45){let b=zl(c);if(vu(),fr=!0,En="",kn||fe.position.distanceToSquared(b.p)<1e-5)fe.position.copy(b.p),ue.target.copy(b.t),fe.fov=b.fov,fe.updateProjectionMatrix(),jt=null;else{let y=fe.position.clone(),E=ue.target.clone(),k=y.clone().lerp(b.p,.5),z=y.distanceTo(b.p);k.y+=Math.min(4,z*.26),k.x+=Math.min(2.8,z*.18),jt={curve:new ws([y,k,b.p]),start:E,end:b.t,fov:fe.fov,endFov:b.fov,duration:p,time:0}}Yt()}function ra(){Pi=!1,Vt=!0,T.onTourChange?.(!1),T.onShotChange?.("自由观察"),T.onAtmosphereChange?.()}function _o(c,p={}){Qi=null,ra(),En="",ii=A[c]?c:"overview",T.onFocusChange?.(ii);let b=typeof p?.duration=="number"&&Number.isFinite(p.duration)&&p.duration>=0?p.duration:1.45;pf(hf(ii),b)}function ff(c){if(c==="resident"&&!Mt){Fn.greet(fe.position),T.onResidentSelect?.();return}if(c==="entrance"){Ef();return}if(Mt){fu(c);return}A[c]&&(_o(c),T.onSelect?.(c==="art"?"album":c))}function xo(c){c.x=Math.max(-5.25,c.x),c.z=Math.max(-3.85,c.z),c.y=Math.max(1.35,c.y);for(let p of Object.keys(R).filter(b=>b!=="rug"&&_e[b].visible)){let b=Ul(p).expandByScalar(.3);c.x>b.min.x&&c.x<b.max.x&&c.z>b.min.z&&c.z<b.max.z&&(c.y=Math.max(c.y,b.max.y+.3))}return c}function _u(){io=(io+1)%x.length;let c=x[io],p=_e[c.anchor],b=new P(...c.target);p&&p.localToWorld(b);let y=c.points.map(z=>{let N=new P(...z);return p&&p.localToWorld(N),xo(N)});vu(),fr=!0;let E=fe.position.clone(),k=E.clone().lerp(y[0],.5);k.y=Math.max(E.y,y[0].y)+1,jt={curve:new ws([E,k,...y],!1,"centripetal"),start:ue.target.clone(),end:b,fov:fe.fov,fovs:[fe.fov,fe.fov,...c.fovs],endFov:c.fovs.at(-1),duration:c.seconds,time:0,bank:c.bank,cinematic:!0},T.onShotChange?.(c.label),Dl(0),T.onAtmosphereChange?.()}function gg(){return Pi?(ra(),jt=null,!1):Mt?!1:kn?(T.onShotChange?.("已开启减少动态效果 · 可手动选择家具"),!1):(Pi=!0,En="",ii="overview",io=-1,T.onTourChange?.(!0),T.onFocusChange?.("overview"),_u(),!0)}function vg(c,p,b,y,E,k){let N=Math.max(1,E),ae=Math.max(1,k),ye=Math.min(b,Math.max(120,N-10*2)),G=Math.min(y,Math.max(28,ae-10*2)),ce=c+14,Ge=p-G-12;return(ce+ye>N-10||Ge<58&&ce+ye>N-148)&&(ce=c-ye-14),Ge<10&&(Ge=p+18),ce<248&&Ge+G>ae-54&&(Ge=Math.min(Ge,ae-54-G-6)),{left:Math.round(lt.clamp(ce,10,Math.max(10,N-ye-10))),top:Math.round(lt.clamp(Ge,10,Math.max(10,ae-G-10)))}}function xu(){if(Pi||$t||jt){dr();return}let c=En||(ur?Ci:""),p=c==="resident"?{label:Fn.getState().label+" · 查看角色"}:c==="entrance"?{label:mr?"关上房门":"打开房门"}:Mt&&R[c]?{label:R[c]}:A[c];if(!p){if(Ci&&!Mt){Wp();return}dr();return}bl();let b=!Mt&&!xr?.title&&p.richTooltip&&typeof p.richTooltip=="object"?p.richTooltip:null,y=!!(b&&b.connected&&b.actionLabel);y?(Ci=c,en.classList.add("is-interactive")):(Ci="",ur=!1,en.classList.remove("is-interactive")),en.hidden=!1,en.classList.toggle("is-rich-globe",!!b);let E=b?JSON.stringify([c,b.title,b.line1,b.line2,b.weatherText,b.actionLabel,b.connected]):`p:${c}:${!Mt&&xr?.title?xr.title:p.label}`;if(E!==tu)if(tu=E,b){let k=(N,ae,ye)=>{let G=document.createElement(N);return ae&&(G.className=ae),ye&&(G.textContent=String(ye)),G};en.replaceChildren();let z=k("div","globe-tip-head");if(b.connected){let N=k("span","globe-tip-dot");N.setAttribute("aria-hidden","true"),z.appendChild(N)}if(z.appendChild(k("strong","",b.title||p.label||"")),en.appendChild(z),b.line1&&en.appendChild(k("div","globe-tip-line",b.line1)),y){let N=k("div","globe-tip-foot");b.weatherText&&N.appendChild(k("span","globe-tip-weather",b.weatherText));let ae=k("button","globe-tip-action",`${b.actionLabel} ↗`);ae.type="button",ae.setAttribute("data-globe-tip-action","1"),N.appendChild(ae),en.appendChild(N)}else b.line2&&en.appendChild(k("div","globe-tip-meta",b.line2))}else en.textContent=!Mt&&xr?.title?xr.title:p.label;if(!ur){let k=en.offsetWidth||(b?236:138),z=en.offsetHeight||(b?74:34),N=vg(Al.x,Al.y,k,z,Br,fs);en.style.left=`${N.left}px`,en.style.top=`${N.top}px`}}function _s(){Sn||Ne||!Br||ki||document.hidden||!ni&&!pr||(clearTimeout(El),ki=requestAnimationFrame(mf))}function Yt(){Vt=!0,_s()}let kl=null;async function _g(){if(!Sn)return kl||(Ne=!0,ki&&(cancelAnimationFrame(ki),ki=0),kl=(async()=>{try{if(Sn||(await new Promise(E=>setTimeout(E,0)),Sn))return;ou(),Ks(),Se(),yo(),Br>0&&fs>0&&to&&(me.setSize(Br,fs,!1),to=!1);let c=V.constant,p=K.fog?.near,b=K.fog?.far;V.constant=1e6,K.updateMatrixWorld(!0),fe.updateMatrixWorld(!0);let y=fe.position.distanceTo(ue.target);if(K.fog&&(K.fog.near=Math.max(.1,y+Mu),K.fog.far=K.fog.near+bu),Oe?.compileAsync)await Oe.compileAsync(K);else if(typeof me.compileAsync=="function"){let E=me.shadowMap.needsUpdate;me.shadowMap.needsUpdate=!1,me.render(new Wi,fe),me.shadowMap.needsUpdate=E,await me.compileAsync(K,fe)}if(Sn)return;me.shadowMap.needsUpdate=!0,le=!1;try{ps.captureWater(me,fe,1,!1),Oe?.prebake?Oe.prebake(K,y,Mt,gi):me.render(K,fe),J=!0}catch(E){console.warn("小屋预热失败",E)}if(Sn)return;me.shadowMap.needsUpdate=!1,V.constant=c,K.fog&&Number.isFinite(p)&&Number.isFinite(b)&&(K.fog.near=p,K.fog.far=b),Vt=!0}finally{Ne=!1}Sn||(yu(),ni&&_s())})(),kl)}function yu(){if(Sl=!fr&&ue.enabled&&ue.update(),!Sl&&!Vt)return;if(Or){if(ze.clientWaitSync(Or,0,0)===ze.TIMEOUT_EXPIRED){Vt=!0;return}ze.deleteSync(Or),Or=null}to&&(me.setSize(Br,fs,!1),to=!1),ou(),Vt=!1;let c=Mt?Zn:En,p=_e[c];Yn.visible=!!p?.visible&&!Pi&&!jt&&(Mt||!$t),Yn.material.opacity=Mt?.85:.32,Yn.material.color.set(_r&&Mt?"#ca6859":"#dfb55d"),p&&(vr[c]?Yn.box.copy(Ul(c)):c==="entrance"&&!Vh.isEmpty()?Yn.box.copy(Vh):Yn.box.setFromObject(p),Yn.box.expandByScalar(.035)),fr&&fe.lookAt(ue.target);let b=fe.position.distanceTo(ue.target);K.fog&&(K.fog.near=Math.max(.1,b+Mu),K.fog.far=K.fog.near+bu);let y=mg();J?y&&me.shadowMap.needsUpdate?(le=!0,me.shadowMap.needsUpdate=!1):!y&&le&&(le=!1,me.shadowMap.needsUpdate=!0):me.shadowMap.needsUpdate=!0;let E=me.shadowMap.needsUpdate;try{ps.captureWater(me,fe,ti.shadow.intensity,y),Oe?Oe.render(K,b,Mt,gi):me.render(K,fe),E&&(J=!0)}catch(k){console.warn("小屋绘制失败",k),pr=!1,Hl(!1),T.onError?.("小屋绘制失败，请重试加载");return}Or=ze.fenceSync(ze.SYNC_GPU_COMMANDS_COMPLETE,0),pr=ni&&Qi!==null,xu()}function mf(c){if(Sn||document.hidden||!ni){ki=0,!Sn&&!document.hidden&&pr&&(yu(),Vt&&_s());return}let p=jt||Jt||$t||Sl||Qi!==null||Math.abs(zr-Number(mr))>.001||Math.abs(Ys-+(ii==="wardrobe"))>.001,b=c>=no-.5;if(!p&&!Vt&&!b){ki=requestAnimationFrame(mf);return}if(b){let z=41.666666666666664;no=(c-no>=z?c:no)+z}let y=Math.max(0,(c-nu)/1e3);if(nu=c,jt){Vt=!0,jt.time+=y;let z=Math.min(1,jt.time/jt.duration),N=jt.cinematic?z:lt.clamp(z*z*z*(z*(z*6-15)+10),0,1);if(fe.position.copy(jt.curve.getPointAt(N)),jt.cinematic&&xo(fe.position),ue.target.lerpVectors(jt.start,jt.end,jt.cinematic?Math.min(1,z*2.6)**.7:N),jt.fovs){let ae=z*(jt.fovs.length-1),ye=Math.min(jt.fovs.length-2,Math.floor(ae));fe.fov=lt.lerp(jt.fovs[ye],jt.fovs[ye+1],ae-ye)}else fe.fov=lt.lerp(jt.fov,jt.endFov,N);fe.up.set(Math.sin(Math.PI*z)*(jt.bank||0),1,0).normalize(),fe.updateProjectionMatrix(),z>=1&&(jt=null,Pi&&_u())}let E=Ys;Ys=kn?ii==="wardrobe"?1:0:lt.damp(Ys,ii==="wardrobe"?1:0,5,y),Math.abs(E-Ys)>1e-4&&(Vt=!0,me.shadowMap.needsUpdate=!0);for(let z of W)z.group.rotation.y=z.side*Ys*1.65;let k=zr;if(zr=kn?Number(mr):lt.damp(zr,Number(mr),4.5,y),ui.rotation.y=zr===0?0:-zr*Math.PI*.55,Math.abs(k-zr)>1e-4&&(Vt=!0,me.shadowMap.needsUpdate=!0),ig(y),Dl(y,b),su+=y,Fn.tick(y,{paused:Mt,reduced:kn,viewer:fe.position})&&(Vt=!0,su>=.16&&ti.shadow.intensity>.01&&(me.shadowMap.needsUpdate=!0,su=0)),!Mt&&U.size){if(ne+=y,oe+=y,oe>=60){oe=0;for(let z of U.keys())Ol(z)}if(!kn){let z=!1;for(let[N,ae]of U){if(!_e[N]?.visible||!ae.spinner?.parent?.visible)continue;let ye=En===N;if(ae.spinSpeed=lt.damp(ae.spinSpeed,ye?.105:.38,6,y),ae.hoverLift=lt.damp(ae.hoverLift,ye?.028:0,8,y),ae.spinner.rotation.y=(ae.spinner.rotation.y+y*ae.spinSpeed)%(Math.PI*2),ae.spinner.position.y=ae.hoverLift,ae.traveler&&ae.arcCurve){let G=ne*.22%1;ae.traveler.position.copy(ae.arcCurve.getPoint(G))}if(ae.beacons.length){let G=Math.sin(ne*2.6)*.009;for(let ce of ae.beacons)ce.position.copy(ce.userData.dir).multiplyScalar(ce.userData.baseRadius+G)}z=!0}z&&(Vt=!0)}}yu(),ki=0,!(!ni||Sn)&&((kn||Mt)&&!p&&!Sl&&!Vt?El=setTimeout(_s,250):_s())}function yo(){if(Sn||!ni&&!pr)return;let c=Math.max(1,S.clientWidth),p=Math.max(1,S.clientHeight);if(!(c===Br&&p===fs)){if(Br=c,fs=p,to=!0,fe.aspect=Br/fs,fe.updateProjectionMatrix(),Qi!==null){gu(Qi);return}if(!Pi){let b=zl(hf(ii));fe.position.copy(b.p),ue.target.copy(b.t),fe.up.set(0,1,0),fe.fov=b.fov,fe.updateProjectionMatrix(),fr=!0,jt=null}Yt()}}function Hl(c){let p=!!c&&!document.hidden;if(!Sn){if(p===ni){!ni&&pr&&_s();return}ni=p,ni?(yo(),nu=performance.now(),no=0,Yt()):(bo(),dr(),clearTimeout(El),cancelAnimationFrame(ki),ki=0,pr&&_s()),Dl(0),T.onAtmosphereChange?.()}}let Mu=0,bu=24,gf={clear:{hemi:1,sun:1,fog:1,tint:"#ffffff",mix:0,lamp:0},cloudy:{hemi:1.1,sun:.54,fog:.7,tint:"#c2d8f0",mix:.3,lamp:.1},rain:{hemi:.9,sun:.32,fog:.48,tint:"#92abc8",mix:.45,lamp:.4},storm:{hemi:.66,sun:.16,fog:.38,tint:"#6577a4",mix:.55,lamp:.6},snow:{hemi:1.06,sun:.61,fog:.6,tint:"#d3e6fa",mix:.47,lamp:.24},mist:{hemi:1.05,sun:.4,fog:.29,tint:"#c0d9db",mix:.55,lamp:.28}},vf=0,Gl=0;function _f(){let c=Jt?1:Z,p=lt.smoothstep(c,mu,1),b=lt.smoothstep(c,.24,.91);ti.shadow.intensity=p,ti.intensity=vf*(.56+.44*p);let y=Gl*(.42+.58*b),E=y*v[gi].lampBoost;Wh.intensity=8.6*E,jh.intensity=6.4*E,Xh.intensity=8*E,qh.intensity=8.45*E,Ue.emissiveIntensity=.23+y*2.65;for(let k of X)k.material.opacity=y*.88,k.visible=Gl>.12}function Mo(c,p=!1){let b=["night","dusk","dawn"].includes(c)?c:"day";if(!p&&b===si&&K.background)return;b!==si&&Cn&&po(),si=b;let y=b==="night",E=b==="dusk",k=b==="dawn",z=v[gi],N=gf[br]||gf.clear,ae=new Je(N.tint),ye=new Je(z.sky[b]);ye.lerp(new Je(y?"#1e2351":E?"#ea8475":k?"#f8beb1":"#99dbeb"),.46),ye.lerp(ae,N.mix*(y?.08:E?.47:.9)),K.background=ye,K.fog=new Bo(ye),Mu=(z.fog[0]-24)*.55-4*(1-N.fog),bu=(z.fog[1]-z.fog[0])*.63*N.fog+5,me.toneMappingExposure=z.exposure*(y?.96:.91),vl.intensity=(y?1.32:E?1.67:k?1.82:2.04)*z.hemiScale*N.hemi,vl.color.set(z.hemiSky[b]).lerp(new Je(y?"#7086e8":"#cadbff"),y?.83:.42),vl.groundColor.set(z.hemiGround[b]),vf=(y?1.22:E?5.3:k?4.6:5.25)*z.sunScale*N.sun,ti.position.set(...k?[14,10,-11]:E?[-12,8,-14]:y?[12,17,-9]:[-10,16,-14]),ti.color.set(z.sunColor[b]).lerp(ae,N.mix),y&&ti.color.set("#889aff"),_l.intensity=(y?.93:E?1.19:1.54)*N.hemi,_l.color.set(z.fillTint).lerp(new Je(y?"#c1b5f9":E?"#ff9762":"#ffe1c7"),.8),xl.intensity=(y?.46:.62)*N.hemi,xl.color.set(z.rimTint),Gl=Math.max(N.lamp,y?1:E?.76:k?.42:.08),_f(),We.color.set(Gl>.35?"#fff2bb":"#ffdb8b"),et.opacity=Oe?.61:.47,Qh.opacity=eu.opacity=.92,pt.opacity=y?.08:.13,ps.setEnvironment(gi,br,si);for(let G of U.keys())Ol(G);S.dataset.weather=br,S.dataset.light=si,me.shadowMap.needsUpdate=!0,Yt()}function sa(c){let p=me.domElement.getBoundingClientRect();wl.set((c.clientX-p.left)/p.width*2-1,-(c.clientY-p.top)/p.height*2+1),so.setFromCamera(wl,fe),K.updateMatrixWorld(!0);let b=so.intersectObjects(uf(),!1)[0],y=b?.object?.userData;xr=!Mt&&y?.roomObject?{ref:y.roomObject,title:y.title}:null;let E=df(b);return A[E]||E==="entrance"||!Mt&&E==="resident"||Mt&&R[E]?E:""}function xf(c,p){sa(c);let b=vi[p],y=_e[p],E=b==="back-wall"?new Gn(new P(0,0,1),-y.position.z):b==="left-wall"?new Gn(new P(1,0,0),-y.position.x):Jp;return so.ray.intersectPlane(E,new P)}function xg(c){let p=me.domElement.getBoundingClientRect();wl.set((c.clientX-p.left)/p.width*2-1,-(c.clientY-p.top)/p.height*2+1),so.setFromCamera(wl,fe);let b=so.ray.intersectPlane(Jp,new P);return b?{x:b.x,z:b.z}:null}function yg(c){$t!==c||c.moved||!Fn.canPickUp()||(c.residentHeld=Fn.pickUp(),c.residentHeld&&(ue.enabled=!1,me.domElement.style.cursor="grabbing",me.domElement.hasPointerCapture(c.id)||me.domElement.setPointerCapture(c.id),Yt()))}function yf(c){if(c.button!==0)return;if(Mt){let y=sa(c),E=R[y]?xf(c,y):null;R[y]&&E&&(c.stopImmediatePropagation(),c.preventDefault(),jt=null,fu(y),ue.enabled=!1,ri={id:y,before:_i(),offset:_e[y].position.clone().sub(E),pointerId:c.pointerId},me.domElement.setPointerCapture(c.pointerId))}let p=Mt?"":sa(c),b=$t={x:c.clientX,y:c.clientY,id:c.pointerId,moved:!1,residentPress:p==="resident"&&Fn.canPickUp(),residentHeld:!1,pickupTimer:null};b.residentPress&&(me.domElement.style.cursor="grab",b.pickupTimer=setTimeout(()=>yg(b),440)),En="",dr(),Yt()}function Mf(c){if($t&&Math.hypot(c.clientX-$t.x,c.clientY-$t.y)>7&&($t.moved=!0,!$t.residentHeld&&$t.pickupTimer&&(clearTimeout($t.pickupTimer),$t.pickupTimer=null)),$t?.residentHeld&&c.pointerId===$t.id){let p=xg(c);p&&Fn.moveHeld(p),Yt();return}if(ri&&c.pointerId===ri.pointerId){let p=xf(c,ri.id);p&&$t?.moved&&(p.add(ri.offset),du(ri.id,{..._i().items[ri.id],x:Math.round(p.x*4)/4,y:Math.round(p.y*4)/4,z:Math.round(p.z*4)/4}),vs(),Yt());return}if(!$t&&c.pointerType!=="touch"){let p=me.domElement.getBoundingClientRect();Al.x=c.clientX-p.left,Al.y=c.clientY-p.top;let b=sa(c);En!==b&&Yt(),En=b,me.domElement.style.cursor=En?"pointer":"grab",xu()}}function bf(c){if(ri&&c.pointerId===ri.pointerId){let p=ri.before;ri=null,$t=null,ue.enabled=!0,me.domElement.hasPointerCapture(c.pointerId)&&me.domElement.releasePointerCapture(c.pointerId),na(p),Yt();return}if($t?.residentPress&&$t.id===c.pointerId){let p=$t;if(p.pickupTimer&&clearTimeout(p.pickupTimer),$t=null,p.residentHeld){Fn.putDown(fe.position),setTimeout(()=>{ue.enabled=!Mt,Yt()},0),Yt();return}!p.moved&&sa(c)==="resident"&&ff("resident");return}if($t&&$t.id===c.pointerId&&!$t.moved){let p=sa(c);!Mt&&xr?T.onObjectSelect?.(structuredClone(xr.ref)):p&&ff(p)}$t=null}function bo(){if(ri){let{before:c,pointerId:p}=ri;ri=null,ue.enabled=!0,ia(c),me.domElement.hasPointerCapture(p)&&me.domElement.releasePointerCapture(p)}$t=null}function Vl(c){if(!(ri&&c.type==="pointerleave")){if($t?.residentPress){let p=$t;p.pickupTimer&&clearTimeout(p.pickupTimer),$t=null,p.residentHeld&&(Fn.putDown(fe.position),setTimeout(()=>{ue.enabled=!Mt,Yt()},0))}bo(),En="",Yt(),xu()}}function Sf(){ra(),jt=null,fr=!1,fe.up.set(0,1,0),En="",dr(),Yt()}function Ef(c,p=!0){let b=typeof c=="boolean"?c:!mr;return b===mr?mr:(mr=b,S.dataset.doorOpen=String(b),Vt=!0,kn&&(zr=Number(b),ui.rotation.y=b?-Math.PI*.55:0,me.shadowMap.needsUpdate=!0,Yt()),p&&T.onDoorChange?.(b),b)}function Su(c){if(kn=Tl||c.matches,kn){if(ra(),jt=null,Jt){let p=Jt;Jt=null,Er(1),fo(p.target),p.onCommitted?.()}_o(ii),Ll(0)}Vt=!0,Yt(),T.onAtmosphereChange?.()}function Tf(c){c.preventDefault(),Or=null,pr=!1,Hl(!1),T.onError?.("显卡连接中断，请重试加载小屋")}let Di=me.domElement;Di.addEventListener("pointerdown",yf,!0),Di.addEventListener("pointermove",Mf),Di.addEventListener("pointerup",bf),Di.addEventListener("pointercancel",Vl),Di.addEventListener("pointerleave",Vl),Di.addEventListener("webglcontextlost",Tf),ue.addEventListener("start",Sf),iu?.addEventListener?.("change",Su);let wf=new ResizeObserver(yo);wf.observe(S);let Af=zl(vo());return fe.position.copy(Af.p),ue.target.copy(Af.t),ia(T.layout),yo(),T.onTourChange?.(!1),T.onShotChange?.("自由观察"),S.dataset.doorOpen="false",{setTheme(c){let p=Nl(c);if(Mt){let b=_i();hu(p,()=>na(b))}else hu(p)},focus:_o,resize:yo,setActive:Hl,setLight:Mo,toggleTour:gg,setEntranceProgress:gu,setConstructionProgress:Er,warmup:_g,setStationLabels(c){for(let[p,b]of Object.entries(c||{}))if(R[p]){if(typeof b=="string")A[p]={...A[p],label:b,richTooltip:null};else if(b&&typeof b=="object"){let y=typeof b.label=="string"&&b.label?b.label:A[p]?.label||R[p];A[p]={...A[p],label:y,richTooltip:b.richTooltip||null}}}Vt=!0,Yt()},setGlobeTelemetry:cg,setReducedMotion(c){Tl!==!!c&&(Tl=!!c,Su({matches:!!iu?.matches}))},setAtmosphere:eg,getAmbientState:Q0,resetAtmosphere:tg,encounter:nf,nextShot(){return Mt||kn?!1:(Pi=!0,ii="overview",En="",T.onTourChange?.(!0),_u(),!0)},getLayout:_i,setEditing:pg,selectFurniture:fu,updateFurniture:ug,setFurnitureStored:dg,updateHouseStyle:rg,undoEdit:fg,toggleDoor:Ef,setFurnitureCatalog:lf,setRoomTraces:hg,setResident(c){Fn.setContext(c);for(let p of Fn.meshes)p.material.fog=!1;Fn.tick(0,{paused:Mt,reduced:kn}),Vt=!0,me.shadowMap.needsUpdate=!0,Yt()},getResidentState(){return Fn.getState()},focusResident(){if(Mt||!Fn.getState().visible)return;let c=Fn.getState(),{x:p,z:b}=c.position,y=c.appearance?.height||1,E=c.phase==="seated"?c.facing-1.05:c.facing+.6,k=c.phase==="seated"?2.25:3,z=xo(new P(p+Math.sin(E)*k,2.2*y,b+Math.cos(E)*k));ra(),pf({position:z.toArray(),target:[p,1.35*y,b],fov:42}),Fn.greet(z)},getCatalog(){return{furniture:{...R},styles:{...o},surfaces:{...n},objectModels:structuredClone(O),houseStyles:Object.fromEntries(Object.entries(f).map(([c,p])=>[c,{...p}])),styleDetails:Object.fromEntries(Object.entries(l).map(([c,p])=>[c,{note:p.note,models:Object.fromEntries(Object.keys(R).map((b,y)=>[b,p.models[y]]))}]))}},setLayout(c){bo(),Jt=null,kr=[],Zs=[],Qi===null&&Er(1),ni||(pr=!0),ia(c),Qi!==null&&gu(Qi)},restoreDefaults(){if(!Mt)return;let c=_i();ia({version:1,items:$i}),na(c)},reset(){bo(),_o("overview")},getState(){return{editing:Mt,editId:Zn,houseStyle:gi,placementBlocked:_r,placementMessage:Ii,storedFurniture:[...Q,...te],roomTraces:Object.fromEntries(Object.entries(ao).map(([c,p])=>[c,structuredClone(p.userData.roomObject)])),layoutRepairs:[...ro],placementIssues:Object.fromEntries(Object.keys(R).filter(c=>_e[c].visible).map(c=>[c,mo(c)]).filter(([,c])=>c)),doorOpen:mr,doorAngle:ui.rotation.y,tourRunning:Pi,shotIndex:io,moving:!!jt,constructionProgress:Z,camera:{position:fe.position.toArray(),target:ue.target.toArray(),fov:fe.fov,up:fe.up.toArray()}}},dispose(){if(!Sn){Hl(!1),Sn=!0,wf.disconnect(),iu?.removeEventListener?.("change",Su),cancelAnimationFrame(ki),clearTimeout(El),Or&&ze.deleteSync(Or),au++,go("photo"),go("work"),Fn.dispose(),ps.dispose(),ue.removeEventListener("start",Sf),ue.dispose(),Di.removeEventListener("pointerdown",yf,!0),Di.removeEventListener("pointermove",Mf),Di.removeEventListener("pointerup",bf),Di.removeEventListener("pointercancel",Vl),Di.removeEventListener("pointerleave",Vl),Di.removeEventListener("webglcontextlost",Tf),dr(),en.removeEventListener("pointerenter",jp),en.removeEventListener("pointermove",Xp),en.removeEventListener("pointerleave",qp),en.removeEventListener("pointerdown",Yp),en.removeEventListener("click",Zp),be.forEach(c=>c.dispose()),xe.dispose(),Re.dispose(),yr&&(yr.removeFromParent(),yr.dispose()),Mr&&(Mr.removeFromParent(),Mr.dispose()),ht.dispose(),X.forEach(c=>{c.geometry.dispose(),c.material.dispose()}),ie.dispose(),We.dispose(),Ue.dispose(),ti.shadow.dispose();for(let c of U.values())pu(c);U.clear(),q.clear(),$p.forEach(c=>c.dispose()),tt.dispose(),et.dispose(),Ve.dispose(),$h.dispose(),Qh.dispose(),eu.dispose(),Gp.dispose(),Vp.dispose(),Gt.dispose(),pt.dispose(),Yn.geometry.dispose(),Yn.material.dispose(),Ji.geometry.dispose(),Ji.material.dispose(),Oe?.dispose(),me.dispose(),ze.isContextLost()||me.forceContextLoss(),S.replaceChildren(),r.delete(S)}}}}return{previewYsm:F0,mount(S,T={}){if(r.has(S))return r.get(S);let A=g(S,T);return r.set(S,A),A}}})();})();
/**
 * @license
 * Copyright 2010-2026 Three.js Authors
 * SPDX-License-Identifier: MIT
 */
