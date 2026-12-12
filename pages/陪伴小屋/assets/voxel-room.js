(()=>{var kl="183",Fr={LEFT:0,MIDDLE:1,RIGHT:2,ROTATE:0,DOLLY:1,PAN:2},Br={ROTATE:0,PAN:1,DOLLY_PAN:2,DOLLY_ROTATE:3},mf=0,_u=1,gf=2;var ls=1,vf=2,fa=3,ma=0,Jn=1,Gn=2,ji=0,Do=1,cs=2,xu=3,yu=4,_f=5;var ga=100,xf=101,yf=102,Mf=103,bf=104,Sf=200,Ef=201,Tf=202,wf=203,Af=204,Cf=205,Rf=206,Pf=207,If=208,Lf=209,Df=210,Uf=211,Nf=212,Of=213,Ff=214,Mu=0,bu=1,Su=2,Uc=3,Eu=4,Tu=5,wu=6,Au=7,Bf=0,zf=1,kf=2,Pi=0,Cu=1,Ru=2,Pu=3,Uo=4,Iu=5,Lu=6,Du=7;var Uu=300,va=301,hs=302,Nc=303,Oc=304,No=306,ea=1e3,Pr=1001,Hl=1002,gi=1003,Hf=1004;var Oo=1005;var xn=1006,Fc=1007;var us=1008;var si=1009,Nu=1010,Ou=1011,_a=1012,Bc=1013,Ii=1014,_i=1015,xi=1016,zc=1017,kc=1018,xa=1020,Fu=35902,Bu=35899,Gf=1021,Vf=1022,Li=1023,zr=1026,ds=1027,Hc=1028,Gc=1029,ya=1030,zu=1031;var ku=1033,Vc=33776,Wc=33777,jc=33778,Xc=33779,Hu=35840,Gu=35841,Vu=35842,Wu=35843,ju=36196,Xu=37492,qu=37496,Yu=37488,Zu=37489,Ju=37490,Ku=37491,$u=37808,Qu=37809,ed=37810,td=37811,nd=37812,id=37813,rd=37814,sd=37815,ad=37816,od=37817,ld=37818,cd=37819,hd=37820,ud=37821,dd=36492,pd=36494,fd=36495,md=36283,gd=36284,vd=36285,_d=36286;var to=2300,Gl=2301,Bl=2302,ru=2303,su=2400,au=2401,ou=2402;var Wf=0,jf=1,ps="",on="srgb",es="srgb-linear",no="linear",Ot="srgb";var Qr=7680;var Xf=512,qf=513,Yf=514,qc=515,Zf=516,Jf=517,Yc=518,Kf=519,lu=35044,Zc=35048;var xd="300 es",gr=2e3,ta=2001;function x0(r){return ArrayBuffer.isView(r)&&!(r instanceof DataView)}function na(r){return document.createElementNS("http://www.w3.org/1999/xhtml",r)}function $f(){let r=na("canvas");return r.style.display="block",r}var Ip={},ia=null;function yd(...r){let e="THREE."+r.shift();ia?ia("log",e,...r):console.log(e,...r)}function Qf(r){let e=r[0];if(typeof e=="string"&&e.startsWith("TSL:")){let t=r[1];t&&t.isStackTrace?r[0]+=" "+t.getLocation():r[1]='Stack trace not available. Enable "THREE.Node.captureStackTrace" to capture stack traces.'}return r}function ct(...r){let e="THREE."+(r=Qf(r)).shift();if(ia)ia("warn",e,...r);else{let t=r[0];t&&t.isStackTrace?console.warn(t.getError(e)):console.warn(e,...r)}}function ut(...r){let e="THREE."+(r=Qf(r)).shift();if(ia)ia("error",e,...r);else{let t=r[0];t&&t.isStackTrace?console.error(t.getError(e)):console.error(e,...r)}}function io(...r){let e=r.join(" ");e in Ip||(Ip[e]=!0,ct(...r))}function em(r,e,t){return new Promise(function(n,i){setTimeout(function s(){switch(r.clientWaitSync(e,r.SYNC_FLUSH_COMMANDS_BIT,0)){case r.WAIT_FAILED:i();break;case r.TIMEOUT_EXPIRED:setTimeout(s,t);break;default:n()}},t)})}var tm={[Mu]:1,[Su]:6,[Eu]:7,[Uc]:5,[bu]:0,[wu]:2,[Au]:4,[Tu]:3},Gi=class{addEventListener(e,t){this._listeners===void 0&&(this._listeners={});let n=this._listeners;n[e]===void 0&&(n[e]=[]),n[e].indexOf(t)===-1&&n[e].push(t)}hasEventListener(e,t){let n=this._listeners;return n!==void 0&&n[e]!==void 0&&n[e].indexOf(t)!==-1}removeEventListener(e,t){let n=this._listeners;if(n===void 0)return;let i=n[e];if(i!==void 0){let s=i.indexOf(t);s!==-1&&i.splice(s,1)}}dispatchEvent(e){let t=this._listeners;if(t===void 0)return;let n=t[e.type];if(n!==void 0){e.target=this;let i=n.slice(0);for(let s=0,a=i.length;s<a;s++)i[s].call(this,e);e.target=null}}},Pn=["00","01","02","03","04","05","06","07","08","09","0a","0b","0c","0d","0e","0f","10","11","12","13","14","15","16","17","18","19","1a","1b","1c","1d","1e","1f","20","21","22","23","24","25","26","27","28","29","2a","2b","2c","2d","2e","2f","30","31","32","33","34","35","36","37","38","39","3a","3b","3c","3d","3e","3f","40","41","42","43","44","45","46","47","48","49","4a","4b","4c","4d","4e","4f","50","51","52","53","54","55","56","57","58","59","5a","5b","5c","5d","5e","5f","60","61","62","63","64","65","66","67","68","69","6a","6b","6c","6d","6e","6f","70","71","72","73","74","75","76","77","78","79","7a","7b","7c","7d","7e","7f","80","81","82","83","84","85","86","87","88","89","8a","8b","8c","8d","8e","8f","90","91","92","93","94","95","96","97","98","99","9a","9b","9c","9d","9e","9f","a0","a1","a2","a3","a4","a5","a6","a7","a8","a9","aa","ab","ac","ad","ae","af","b0","b1","b2","b3","b4","b5","b6","b7","b8","b9","ba","bb","bc","bd","be","bf","c0","c1","c2","c3","c4","c5","c6","c7","c8","c9","ca","cb","cc","cd","ce","cf","d0","d1","d2","d3","d4","d5","d6","d7","d8","d9","da","db","dc","dd","de","df","e0","e1","e2","e3","e4","e5","e6","e7","e8","e9","ea","eb","ec","ed","ee","ef","f0","f1","f2","f3","f4","f5","f6","f7","f8","f9","fa","fb","fc","fd","fe","ff"],Lp=1234567,$s=Math.PI/180,ra=180/Math.PI;function fs(){let r=4294967295*Math.random()|0,e=4294967295*Math.random()|0,t=4294967295*Math.random()|0,n=4294967295*Math.random()|0;return(Pn[255&r]+Pn[r>>8&255]+Pn[r>>16&255]+Pn[r>>24&255]+"-"+Pn[255&e]+Pn[e>>8&255]+"-"+Pn[e>>16&15|64]+Pn[e>>24&255]+"-"+Pn[63&t|128]+Pn[t>>8&255]+"-"+Pn[t>>16&255]+Pn[t>>24&255]+Pn[255&n]+Pn[n>>8&255]+Pn[n>>16&255]+Pn[n>>24&255]).toLowerCase()}function _t(r,e,t){return Math.max(e,Math.min(t,r))}function cu(r,e){return(r%e+e)%e}function $a(r,e,t){return(1-t)*r+t*e}function Ks(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return r/4294967295;case Uint16Array:return r/65535;case Uint8Array:return r/255;case Int32Array:return Math.max(r/2147483647,-1);case Int16Array:return Math.max(r/32767,-1);case Int8Array:return Math.max(r/127,-1);default:throw new Error("Invalid component type.")}}function zn(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return Math.round(4294967295*r);case Uint16Array:return Math.round(65535*r);case Uint8Array:return Math.round(255*r);case Int32Array:return Math.round(2147483647*r);case Int16Array:return Math.round(32767*r);case Int8Array:return Math.round(127*r);default:throw new Error("Invalid component type.")}}var at={DEG2RAD:$s,RAD2DEG:ra,generateUUID:fs,clamp:_t,euclideanModulo:cu,mapLinear:function(r,e,t,n,i){return n+(r-e)*(i-n)/(t-e)},inverseLerp:function(r,e,t){return r!==e?(t-r)/(e-r):0},lerp:$a,damp:function(r,e,t,n){return $a(r,e,1-Math.exp(-t*n))},pingpong:function(r,e=1){return e-Math.abs(cu(r,2*e)-e)},smoothstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*(3-2*r)},smootherstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*r*(r*(6*r-15)+10)},randInt:function(r,e){return r+Math.floor(Math.random()*(e-r+1))},randFloat:function(r,e){return r+Math.random()*(e-r)},randFloatSpread:function(r){return r*(.5-Math.random())},seededRandom:function(r){r!==void 0&&(Lp=r);let e=Lp+=1831565813;return e=Math.imul(e^e>>>15,1|e),e^=e+Math.imul(e^e>>>7,61|e),((e^e>>>14)>>>0)/4294967296},degToRad:function(r){return r*$s},radToDeg:function(r){return r*ra},isPowerOfTwo:function(r){return!(r&r-1)&&r!==0},ceilPowerOfTwo:function(r){return Math.pow(2,Math.ceil(Math.log(r)/Math.LN2))},floorPowerOfTwo:function(r){return Math.pow(2,Math.floor(Math.log(r)/Math.LN2))},setQuaternionFromProperEuler:function(r,e,t,n,i){let s=Math.cos,a=Math.sin,o=s(t/2),c=a(t/2),l=s((e+n)/2),d=a((e+n)/2),p=s((e-n)/2),_=a((e-n)/2),v=s((n-e)/2),y=a((n-e)/2);switch(i){case"XYX":r.set(o*d,c*p,c*_,o*l);break;case"YZY":r.set(c*_,o*d,c*p,o*l);break;case"ZXZ":r.set(c*p,c*_,o*d,o*l);break;case"XZX":r.set(o*d,c*y,c*v,o*l);break;case"YXY":r.set(c*v,o*d,c*y,o*l);break;case"ZYZ":r.set(c*y,c*v,o*d,o*l);break;default:ct("MathUtils: .setQuaternionFromProperEuler() encountered an unknown order: "+i)}},normalize:zn,denormalize:Ks},Re=class r{constructor(e=0,t=0){r.prototype.isVector2=!0,this.x=e,this.y=t}get width(){return this.x}set width(e){this.x=e}get height(){return this.y}set height(e){this.y=e}set(e,t){return this.x=e,this.y=t,this}setScalar(e){return this.x=e,this.y=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y)}copy(e){return this.x=e.x,this.y=e.y,this}add(e){return this.x+=e.x,this.y+=e.y,this}addScalar(e){return this.x+=e,this.y+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this}subScalar(e){return this.x-=e,this.y-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this}multiply(e){return this.x*=e.x,this.y*=e.y,this}multiplyScalar(e){return this.x*=e,this.y*=e,this}divide(e){return this.x/=e.x,this.y/=e.y,this}divideScalar(e){return this.multiplyScalar(1/e)}applyMatrix3(e){let t=this.x,n=this.y,i=e.elements;return this.x=i[0]*t+i[3]*n+i[6],this.y=i[1]*t+i[4]*n+i[7],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this}clamp(e,t){return this.x=_t(this.x,e.x,t.x),this.y=_t(this.y,e.y,t.y),this}clampScalar(e,t){return this.x=_t(this.x,e,t),this.y=_t(this.y,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(_t(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this}negate(){return this.x=-this.x,this.y=-this.y,this}dot(e){return this.x*e.x+this.y*e.y}cross(e){return this.x*e.y-this.y*e.x}lengthSq(){return this.x*this.x+this.y*this.y}length(){return Math.sqrt(this.x*this.x+this.y*this.y)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)}normalize(){return this.divideScalar(this.length()||1)}angle(){return Math.atan2(-this.y,-this.x)+Math.PI}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(_t(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y;return t*t+n*n}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this}equals(e){return e.x===this.x&&e.y===this.y}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this}rotateAround(e,t){let n=Math.cos(t),i=Math.sin(t),s=this.x-e.x,a=this.y-e.y;return this.x=s*n-a*i+e.x,this.y=s*i+a*n+e.y,this}random(){return this.x=Math.random(),this.y=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y}},Kt=class{constructor(e=0,t=0,n=0,i=1){this.isQuaternion=!0,this._x=e,this._y=t,this._z=n,this._w=i}static slerpFlat(e,t,n,i,s,a,o){let c=n[i+0],l=n[i+1],d=n[i+2],p=n[i+3],_=s[a+0],v=s[a+1],y=s[a+2],x=s[a+3];if(p!==x||c!==_||l!==v||d!==y){let h=c*_+l*v+d*y+p*x;h<0&&(_=-_,v=-v,y=-y,x=-x,h=-h);let f=1-o;if(h<.9995){let g=Math.acos(h),S=Math.sin(g);f=Math.sin(f*g)/S,c=c*f+_*(o=Math.sin(o*g)/S),l=l*f+v*o,d=d*f+y*o,p=p*f+x*o}else{c=c*f+_*o,l=l*f+v*o,d=d*f+y*o,p=p*f+x*o;let g=1/Math.sqrt(c*c+l*l+d*d+p*p);c*=g,l*=g,d*=g,p*=g}}e[t]=c,e[t+1]=l,e[t+2]=d,e[t+3]=p}static multiplyQuaternionsFlat(e,t,n,i,s,a){let o=n[i],c=n[i+1],l=n[i+2],d=n[i+3],p=s[a],_=s[a+1],v=s[a+2],y=s[a+3];return e[t]=o*y+d*p+c*v-l*_,e[t+1]=c*y+d*_+l*p-o*v,e[t+2]=l*y+d*v+o*_-c*p,e[t+3]=d*y-o*p-c*_-l*v,e}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get w(){return this._w}set w(e){this._w=e,this._onChangeCallback()}set(e,t,n,i){return this._x=e,this._y=t,this._z=n,this._w=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._w)}copy(e){return this._x=e.x,this._y=e.y,this._z=e.z,this._w=e.w,this._onChangeCallback(),this}setFromEuler(e,t=!0){let n=e._x,i=e._y,s=e._z,a=e._order,o=Math.cos,c=Math.sin,l=o(n/2),d=o(i/2),p=o(s/2),_=c(n/2),v=c(i/2),y=c(s/2);switch(a){case"XYZ":this._x=_*d*p+l*v*y,this._y=l*v*p-_*d*y,this._z=l*d*y+_*v*p,this._w=l*d*p-_*v*y;break;case"YXZ":this._x=_*d*p+l*v*y,this._y=l*v*p-_*d*y,this._z=l*d*y-_*v*p,this._w=l*d*p+_*v*y;break;case"ZXY":this._x=_*d*p-l*v*y,this._y=l*v*p+_*d*y,this._z=l*d*y+_*v*p,this._w=l*d*p-_*v*y;break;case"ZYX":this._x=_*d*p-l*v*y,this._y=l*v*p+_*d*y,this._z=l*d*y-_*v*p,this._w=l*d*p+_*v*y;break;case"YZX":this._x=_*d*p+l*v*y,this._y=l*v*p+_*d*y,this._z=l*d*y-_*v*p,this._w=l*d*p-_*v*y;break;case"XZY":this._x=_*d*p-l*v*y,this._y=l*v*p-_*d*y,this._z=l*d*y+_*v*p,this._w=l*d*p+_*v*y;break;default:ct("Quaternion: .setFromEuler() encountered an unknown order: "+a)}return t===!0&&this._onChangeCallback(),this}setFromAxisAngle(e,t){let n=t/2,i=Math.sin(n);return this._x=e.x*i,this._y=e.y*i,this._z=e.z*i,this._w=Math.cos(n),this._onChangeCallback(),this}setFromRotationMatrix(e){let t=e.elements,n=t[0],i=t[4],s=t[8],a=t[1],o=t[5],c=t[9],l=t[2],d=t[6],p=t[10],_=n+o+p;if(_>0){let v=.5/Math.sqrt(_+1);this._w=.25/v,this._x=(d-c)*v,this._y=(s-l)*v,this._z=(a-i)*v}else if(n>o&&n>p){let v=2*Math.sqrt(1+n-o-p);this._w=(d-c)/v,this._x=.25*v,this._y=(i+a)/v,this._z=(s+l)/v}else if(o>p){let v=2*Math.sqrt(1+o-n-p);this._w=(s-l)/v,this._x=(i+a)/v,this._y=.25*v,this._z=(c+d)/v}else{let v=2*Math.sqrt(1+p-n-o);this._w=(a-i)/v,this._x=(s+l)/v,this._y=(c+d)/v,this._z=.25*v}return this._onChangeCallback(),this}setFromUnitVectors(e,t){let n=e.dot(t)+1;return n<1e-8?(n=0,Math.abs(e.x)>Math.abs(e.z)?(this._x=-e.y,this._y=e.x,this._z=0,this._w=n):(this._x=0,this._y=-e.z,this._z=e.y,this._w=n)):(this._x=e.y*t.z-e.z*t.y,this._y=e.z*t.x-e.x*t.z,this._z=e.x*t.y-e.y*t.x,this._w=n),this.normalize()}angleTo(e){return 2*Math.acos(Math.abs(_t(this.dot(e),-1,1)))}rotateTowards(e,t){let n=this.angleTo(e);if(n===0)return this;let i=Math.min(1,t/n);return this.slerp(e,i),this}identity(){return this.set(0,0,0,1)}invert(){return this.conjugate()}conjugate(){return this._x*=-1,this._y*=-1,this._z*=-1,this._onChangeCallback(),this}dot(e){return this._x*e._x+this._y*e._y+this._z*e._z+this._w*e._w}lengthSq(){return this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w}length(){return Math.sqrt(this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w)}normalize(){let e=this.length();return e===0?(this._x=0,this._y=0,this._z=0,this._w=1):(e=1/e,this._x=this._x*e,this._y=this._y*e,this._z=this._z*e,this._w=this._w*e),this._onChangeCallback(),this}multiply(e){return this.multiplyQuaternions(this,e)}premultiply(e){return this.multiplyQuaternions(e,this)}multiplyQuaternions(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=t._x,c=t._y,l=t._z,d=t._w;return this._x=n*d+a*o+i*l-s*c,this._y=i*d+a*c+s*o-n*l,this._z=s*d+a*l+n*c-i*o,this._w=a*d-n*o-i*c-s*l,this._onChangeCallback(),this}slerp(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=this.dot(e);o<0&&(n=-n,i=-i,s=-s,a=-a,o=-o);let c=1-t;if(o<.9995){let l=Math.acos(o),d=Math.sin(l);c=Math.sin(c*l)/d,t=Math.sin(t*l)/d,this._x=this._x*c+n*t,this._y=this._y*c+i*t,this._z=this._z*c+s*t,this._w=this._w*c+a*t,this._onChangeCallback()}else this._x=this._x*c+n*t,this._y=this._y*c+i*t,this._z=this._z*c+s*t,this._w=this._w*c+a*t,this.normalize();return this}slerpQuaternions(e,t,n){return this.copy(e).slerp(t,n)}random(){let e=2*Math.PI*Math.random(),t=2*Math.PI*Math.random(),n=Math.random(),i=Math.sqrt(1-n),s=Math.sqrt(n);return this.set(i*Math.sin(e),i*Math.cos(e),s*Math.sin(t),s*Math.cos(t))}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._w===this._w}fromArray(e,t=0){return this._x=e[t],this._y=e[t+1],this._z=e[t+2],this._w=e[t+3],this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._w,e}fromBufferAttribute(e,t){return this._x=e.getX(t),this._y=e.getY(t),this._z=e.getZ(t),this._w=e.getW(t),this._onChangeCallback(),this}toJSON(){return this.toArray()}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._w}},L=class r{constructor(e=0,t=0,n=0){r.prototype.isVector3=!0,this.x=e,this.y=t,this.z=n}set(e,t,n){return n===void 0&&(n=this.z),this.x=e,this.y=t,this.z=n,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this}multiplyVectors(e,t){return this.x=e.x*t.x,this.y=e.y*t.y,this.z=e.z*t.z,this}applyEuler(e){return this.applyQuaternion(Dp.setFromEuler(e))}applyAxisAngle(e,t){return this.applyQuaternion(Dp.setFromAxisAngle(e,t))}applyMatrix3(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[3]*n+s[6]*i,this.y=s[1]*t+s[4]*n+s[7]*i,this.z=s[2]*t+s[5]*n+s[8]*i,this}applyNormalMatrix(e){return this.applyMatrix3(e).normalize()}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=e.elements,a=1/(s[3]*t+s[7]*n+s[11]*i+s[15]);return this.x=(s[0]*t+s[4]*n+s[8]*i+s[12])*a,this.y=(s[1]*t+s[5]*n+s[9]*i+s[13])*a,this.z=(s[2]*t+s[6]*n+s[10]*i+s[14])*a,this}applyQuaternion(e){let t=this.x,n=this.y,i=this.z,s=e.x,a=e.y,o=e.z,c=e.w,l=2*(a*i-o*n),d=2*(o*t-s*i),p=2*(s*n-a*t);return this.x=t+c*l+a*p-o*d,this.y=n+c*d+o*l-s*p,this.z=i+c*p+s*d-a*l,this}project(e){return this.applyMatrix4(e.matrixWorldInverse).applyMatrix4(e.projectionMatrix)}unproject(e){return this.applyMatrix4(e.projectionMatrixInverse).applyMatrix4(e.matrixWorld)}transformDirection(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[4]*n+s[8]*i,this.y=s[1]*t+s[5]*n+s[9]*i,this.z=s[2]*t+s[6]*n+s[10]*i,this.normalize()}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this}divideScalar(e){return this.multiplyScalar(1/e)}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this}clamp(e,t){return this.x=_t(this.x,e.x,t.x),this.y=_t(this.y,e.y,t.y),this.z=_t(this.z,e.z,t.z),this}clampScalar(e,t){return this.x=_t(this.x,e,t),this.y=_t(this.y,e,t),this.z=_t(this.z,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(_t(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this}cross(e){return this.crossVectors(this,e)}crossVectors(e,t){let n=e.x,i=e.y,s=e.z,a=t.x,o=t.y,c=t.z;return this.x=i*c-s*o,this.y=s*a-n*c,this.z=n*o-i*a,this}projectOnVector(e){let t=e.lengthSq();if(t===0)return this.set(0,0,0);let n=e.dot(this)/t;return this.copy(e).multiplyScalar(n)}projectOnPlane(e){return Ph.copy(this).projectOnVector(e),this.sub(Ph)}reflect(e){return this.sub(Ph.copy(e).multiplyScalar(2*this.dot(e)))}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(_t(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y,i=this.z-e.z;return t*t+n*n+i*i}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)+Math.abs(this.z-e.z)}setFromSpherical(e){return this.setFromSphericalCoords(e.radius,e.phi,e.theta)}setFromSphericalCoords(e,t,n){let i=Math.sin(t)*e;return this.x=i*Math.sin(n),this.y=Math.cos(t)*e,this.z=i*Math.cos(n),this}setFromCylindrical(e){return this.setFromCylindricalCoords(e.radius,e.theta,e.y)}setFromCylindricalCoords(e,t,n){return this.x=e*Math.sin(t),this.y=n,this.z=e*Math.cos(t),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this}setFromMatrixScale(e){let t=this.setFromMatrixColumn(e,0).length(),n=this.setFromMatrixColumn(e,1).length(),i=this.setFromMatrixColumn(e,2).length();return this.x=t,this.y=n,this.z=i,this}setFromMatrixColumn(e,t){return this.fromArray(e.elements,4*t)}setFromMatrix3Column(e,t){return this.fromArray(e.elements,3*t)}setFromEuler(e){return this.x=e._x,this.y=e._y,this.z=e._z,this}setFromColor(e){return this.x=e.r,this.y=e.g,this.z=e.b,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this}randomDirection(){let e=Math.random()*Math.PI*2,t=2*Math.random()-1,n=Math.sqrt(1-t*t);return this.x=n*Math.cos(e),this.y=t,this.z=n*Math.sin(e),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z}},Ph=new L,Dp=new Kt,gt=class r{constructor(e,t,n,i,s,a,o,c,l){r.prototype.isMatrix3=!0,this.elements=[1,0,0,0,1,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,c,l)}set(e,t,n,i,s,a,o,c,l){let d=this.elements;return d[0]=e,d[1]=i,d[2]=o,d[3]=t,d[4]=s,d[5]=c,d[6]=n,d[7]=a,d[8]=l,this}identity(){return this.set(1,0,0,0,1,0,0,0,1),this}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],this}extractBasis(e,t,n){return e.setFromMatrix3Column(this,0),t.setFromMatrix3Column(this,1),n.setFromMatrix3Column(this,2),this}setFromMatrix4(e){let t=e.elements;return this.set(t[0],t[4],t[8],t[1],t[5],t[9],t[2],t[6],t[10]),this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[3],c=n[6],l=n[1],d=n[4],p=n[7],_=n[2],v=n[5],y=n[8],x=i[0],h=i[3],f=i[6],g=i[1],S=i[4],w=i[7],C=i[2],P=i[5],H=i[8];return s[0]=a*x+o*g+c*C,s[3]=a*h+o*S+c*P,s[6]=a*f+o*w+c*H,s[1]=l*x+d*g+p*C,s[4]=l*h+d*S+p*P,s[7]=l*f+d*w+p*H,s[2]=_*x+v*g+y*C,s[5]=_*h+v*S+y*P,s[8]=_*f+v*w+y*H,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[3]*=e,t[6]*=e,t[1]*=e,t[4]*=e,t[7]*=e,t[2]*=e,t[5]*=e,t[8]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8];return t*a*d-t*o*l-n*s*d+n*o*c+i*s*l-i*a*c}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8],p=d*a-o*l,_=o*c-d*s,v=l*s-a*c,y=t*p+n*_+i*v;if(y===0)return this.set(0,0,0,0,0,0,0,0,0);let x=1/y;return e[0]=p*x,e[1]=(i*l-d*n)*x,e[2]=(o*n-i*a)*x,e[3]=_*x,e[4]=(d*t-i*c)*x,e[5]=(i*s-o*t)*x,e[6]=v*x,e[7]=(n*c-l*t)*x,e[8]=(a*t-n*s)*x,this}transpose(){let e,t=this.elements;return e=t[1],t[1]=t[3],t[3]=e,e=t[2],t[2]=t[6],t[6]=e,e=t[5],t[5]=t[7],t[7]=e,this}getNormalMatrix(e){return this.setFromMatrix4(e).invert().transpose()}transposeIntoArray(e){let t=this.elements;return e[0]=t[0],e[1]=t[3],e[2]=t[6],e[3]=t[1],e[4]=t[4],e[5]=t[7],e[6]=t[2],e[7]=t[5],e[8]=t[8],this}setUvTransform(e,t,n,i,s,a,o){let c=Math.cos(s),l=Math.sin(s);return this.set(n*c,n*l,-n*(c*a+l*o)+a+e,-i*l,i*c,-i*(-l*a+c*o)+o+t,0,0,1),this}scale(e,t){return this.premultiply(Ih.makeScale(e,t)),this}rotate(e){return this.premultiply(Ih.makeRotation(-e)),this}translate(e,t){return this.premultiply(Ih.makeTranslation(e,t)),this}makeTranslation(e,t){return e.isVector2?this.set(1,0,e.x,0,1,e.y,0,0,1):this.set(1,0,e,0,1,t,0,0,1),this}makeRotation(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,n,t,0,0,0,1),this}makeScale(e,t){return this.set(e,0,0,0,t,0,0,0,1),this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<9;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<9;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e}clone(){return new this.constructor().fromArray(this.elements)}},Ih=new gt,Up=new gt().set(.4123908,.3575843,.1804808,.212639,.7151687,.0721923,.0193308,.1191948,.9505322),Np=new gt().set(3.2409699,-1.5373832,-.4986108,-.9692436,1.8759675,.0415551,.0556301,-.203977,1.0569715);function y0(){let r={enabled:!0,workingColorSpace:es,spaces:{},convert:function(i,s,a){return this.enabled!==!1&&s!==a&&s&&a&&(this.spaces[s].transfer===Ot&&(i.r=mr(i.r),i.g=mr(i.g),i.b=mr(i.b)),this.spaces[s].primaries!==this.spaces[a].primaries&&(i.applyMatrix3(this.spaces[s].toXYZ),i.applyMatrix3(this.spaces[a].fromXYZ)),this.spaces[a].transfer===Ot&&(i.r=Qs(i.r),i.g=Qs(i.g),i.b=Qs(i.b))),i},workingToColorSpace:function(i,s){return this.convert(i,this.workingColorSpace,s)},colorSpaceToWorking:function(i,s){return this.convert(i,s,this.workingColorSpace)},getPrimaries:function(i){return this.spaces[i].primaries},getTransfer:function(i){return i===""?no:this.spaces[i].transfer},getToneMappingMode:function(i){return this.spaces[i].outputColorSpaceConfig.toneMappingMode||"standard"},getLuminanceCoefficients:function(i,s=this.workingColorSpace){return i.fromArray(this.spaces[s].luminanceCoefficients)},define:function(i){Object.assign(this.spaces,i)},_getMatrix:function(i,s,a){return i.copy(this.spaces[s].toXYZ).multiply(this.spaces[a].fromXYZ)},_getDrawingBufferColorSpace:function(i){return this.spaces[i].outputColorSpaceConfig.drawingBufferColorSpace},_getUnpackColorSpace:function(i=this.workingColorSpace){return this.spaces[i].workingColorSpaceConfig.unpackColorSpace},fromWorkingColorSpace:function(i,s){return io("ColorManagement: .fromWorkingColorSpace() has been renamed to .workingToColorSpace()."),r.workingToColorSpace(i,s)},toWorkingColorSpace:function(i,s){return io("ColorManagement: .toWorkingColorSpace() has been renamed to .colorSpaceToWorking()."),r.colorSpaceToWorking(i,s)}},e=[.64,.33,.3,.6,.15,.06],t=[.2126,.7152,.0722],n=[.3127,.329];return r.define({[es]:{primaries:e,whitePoint:n,transfer:no,toXYZ:Up,fromXYZ:Np,luminanceCoefficients:t,workingColorSpaceConfig:{unpackColorSpace:on},outputColorSpaceConfig:{drawingBufferColorSpace:on}},[on]:{primaries:e,whitePoint:n,transfer:Ot,toXYZ:Up,fromXYZ:Np,luminanceCoefficients:t,outputColorSpaceConfig:{drawingBufferColorSpace:on}}}),r}var Rt=y0();function mr(r){return r<.04045?.0773993808*r:Math.pow(.9478672986*r+.0521327014,2.4)}function Qs(r){return r<.0031308?12.92*r:1.055*Math.pow(r,.41666)-.055}var Bs,Vl=class{static getDataURL(e,t="image/png"){if(/^data:/i.test(e.src)||typeof HTMLCanvasElement>"u")return e.src;let n;if(e instanceof HTMLCanvasElement)n=e;else{Bs===void 0&&(Bs=na("canvas")),Bs.width=e.width,Bs.height=e.height;let i=Bs.getContext("2d");e instanceof ImageData?i.putImageData(e,0,0):i.drawImage(e,0,0,e.width,e.height),n=Bs}return n.toDataURL(t)}static sRGBToLinear(e){if(typeof HTMLImageElement<"u"&&e instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&e instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&e instanceof ImageBitmap){let t=na("canvas");t.width=e.width,t.height=e.height;let n=t.getContext("2d");n.drawImage(e,0,0,e.width,e.height);let i=n.getImageData(0,0,e.width,e.height),s=i.data;for(let a=0;a<s.length;a++)s[a]=255*mr(s[a]/255);return n.putImageData(i,0,0),t}if(e.data){let t=e.data.slice(0);for(let n=0;n<t.length;n++)t instanceof Uint8Array||t instanceof Uint8ClampedArray?t[n]=Math.floor(255*mr(t[n]/255)):t[n]=mr(t[n]);return{data:t,width:e.width,height:e.height}}return ct("ImageUtils.sRGBToLinear(): Unsupported image type. No color space conversion applied."),e}},M0=0,sa=class{constructor(e=null){this.isSource=!0,Object.defineProperty(this,"id",{value:M0++}),this.uuid=fs(),this.data=e,this.dataReady=!0,this.version=0}getSize(e){let t=this.data;return typeof HTMLVideoElement<"u"&&t instanceof HTMLVideoElement?e.set(t.videoWidth,t.videoHeight,0):typeof VideoFrame<"u"&&t instanceof VideoFrame?e.set(t.displayHeight,t.displayWidth,0):t!==null?e.set(t.width,t.height,t.depth||0):e.set(0,0,0),e}set needsUpdate(e){e===!0&&this.version++}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.images[this.uuid]!==void 0)return e.images[this.uuid];let n={uuid:this.uuid,url:""},i=this.data;if(i!==null){let s;if(Array.isArray(i)){s=[];for(let a=0,o=i.length;a<o;a++)i[a].isDataTexture?s.push(Lh(i[a].image)):s.push(Lh(i[a]))}else s=Lh(i);n.url=s}return t||(e.images[this.uuid]=n),n}};function Lh(r){return typeof HTMLImageElement<"u"&&r instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&r instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&r instanceof ImageBitmap?Vl.getDataURL(r):r.data?{data:Array.from(r.data),width:r.width,height:r.height,type:r.data.constructor.name}:(ct("Texture: Unable to serialize Texture."),{})}var b0=0,Dh=new L,Ln=class r extends Gi{constructor(e=r.DEFAULT_IMAGE,t=r.DEFAULT_MAPPING,n=1001,i=1001,s=1006,a=1008,o=1023,c=1009,l=r.DEFAULT_ANISOTROPY,d=""){super(),this.isTexture=!0,Object.defineProperty(this,"id",{value:b0++}),this.uuid=fs(),this.name="",this.source=new sa(e),this.mipmaps=[],this.mapping=t,this.channel=0,this.wrapS=n,this.wrapT=i,this.magFilter=s,this.minFilter=a,this.anisotropy=l,this.format=o,this.internalFormat=null,this.type=c,this.offset=new Re(0,0),this.repeat=new Re(1,1),this.center=new Re(0,0),this.rotation=0,this.matrixAutoUpdate=!0,this.matrix=new gt,this.generateMipmaps=!0,this.premultiplyAlpha=!1,this.flipY=!0,this.unpackAlignment=4,this.colorSpace=d,this.userData={},this.updateRanges=[],this.version=0,this.onUpdate=null,this.renderTarget=null,this.isRenderTargetTexture=!1,this.isArrayTexture=!!(e&&e.depth&&e.depth>1),this.pmremVersion=0}get width(){return this.source.getSize(Dh).x}get height(){return this.source.getSize(Dh).y}get depth(){return this.source.getSize(Dh).z}get image(){return this.source.data}set image(e=null){this.source.data=e}updateMatrix(){this.matrix.setUvTransform(this.offset.x,this.offset.y,this.repeat.x,this.repeat.y,this.rotation,this.center.x,this.center.y)}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}clone(){return new this.constructor().copy(this)}copy(e){return this.name=e.name,this.source=e.source,this.mipmaps=e.mipmaps.slice(0),this.mapping=e.mapping,this.channel=e.channel,this.wrapS=e.wrapS,this.wrapT=e.wrapT,this.magFilter=e.magFilter,this.minFilter=e.minFilter,this.anisotropy=e.anisotropy,this.format=e.format,this.internalFormat=e.internalFormat,this.type=e.type,this.offset.copy(e.offset),this.repeat.copy(e.repeat),this.center.copy(e.center),this.rotation=e.rotation,this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrix.copy(e.matrix),this.generateMipmaps=e.generateMipmaps,this.premultiplyAlpha=e.premultiplyAlpha,this.flipY=e.flipY,this.unpackAlignment=e.unpackAlignment,this.colorSpace=e.colorSpace,this.renderTarget=e.renderTarget,this.isRenderTargetTexture=e.isRenderTargetTexture,this.isArrayTexture=e.isArrayTexture,this.userData=JSON.parse(JSON.stringify(e.userData)),this.needsUpdate=!0,this}setValues(e){for(let t in e){let n=e[t];if(n===void 0){ct(`Texture.setValues(): parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&n&&i.isVector2&&n.isVector2||i&&n&&i.isVector3&&n.isVector3||i&&n&&i.isMatrix3&&n.isMatrix3?i.copy(n):this[t]=n:ct(`Texture.setValues(): property '${t}' does not exist.`)}}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.textures[this.uuid]!==void 0)return e.textures[this.uuid];let n={metadata:{version:4.7,type:"Texture",generator:"Texture.toJSON"},uuid:this.uuid,name:this.name,image:this.source.toJSON(e).uuid,mapping:this.mapping,channel:this.channel,repeat:[this.repeat.x,this.repeat.y],offset:[this.offset.x,this.offset.y],center:[this.center.x,this.center.y],rotation:this.rotation,wrap:[this.wrapS,this.wrapT],format:this.format,internalFormat:this.internalFormat,type:this.type,colorSpace:this.colorSpace,minFilter:this.minFilter,magFilter:this.magFilter,anisotropy:this.anisotropy,flipY:this.flipY,generateMipmaps:this.generateMipmaps,premultiplyAlpha:this.premultiplyAlpha,unpackAlignment:this.unpackAlignment};return Object.keys(this.userData).length>0&&(n.userData=this.userData),t||(e.textures[this.uuid]=n),n}dispose(){this.dispatchEvent({type:"dispose"})}transformUv(e){if(this.mapping!==Uu)return e;if(e.applyMatrix3(this.matrix),e.x<0||e.x>1)switch(this.wrapS){case ea:e.x=e.x-Math.floor(e.x);break;case Pr:e.x=e.x<0?0:1;break;case Hl:Math.abs(Math.floor(e.x)%2)===1?e.x=Math.ceil(e.x)-e.x:e.x=e.x-Math.floor(e.x)}if(e.y<0||e.y>1)switch(this.wrapT){case ea:e.y=e.y-Math.floor(e.y);break;case Pr:e.y=e.y<0?0:1;break;case Hl:Math.abs(Math.floor(e.y)%2)===1?e.y=Math.ceil(e.y)-e.y:e.y=e.y-Math.floor(e.y)}return this.flipY&&(e.y=1-e.y),e}set needsUpdate(e){e===!0&&(this.version++,this.source.needsUpdate=!0)}set needsPMREMUpdate(e){e===!0&&this.pmremVersion++}};Ln.DEFAULT_IMAGE=null,Ln.DEFAULT_MAPPING=Uu,Ln.DEFAULT_ANISOTROPY=1;var Ht=class r{constructor(e=0,t=0,n=0,i=1){r.prototype.isVector4=!0,this.x=e,this.y=t,this.z=n,this.w=i}get width(){return this.z}set width(e){this.z=e}get height(){return this.w}set height(e){this.w=e}set(e,t,n,i){return this.x=e,this.y=t,this.z=n,this.w=i,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this.w=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setW(e){return this.w=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;case 3:this.w=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;case 3:return this.w;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z,this.w)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this.w=e.w!==void 0?e.w:1,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this.w+=e.w,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this.w+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this.w=e.w+t.w,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this.w+=e.w*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this.w-=e.w,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this.w-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this.w=e.w-t.w,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this.w*=e.w,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this.w*=e,this}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=this.w,a=e.elements;return this.x=a[0]*t+a[4]*n+a[8]*i+a[12]*s,this.y=a[1]*t+a[5]*n+a[9]*i+a[13]*s,this.z=a[2]*t+a[6]*n+a[10]*i+a[14]*s,this.w=a[3]*t+a[7]*n+a[11]*i+a[15]*s,this}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this.w/=e.w,this}divideScalar(e){return this.multiplyScalar(1/e)}setAxisAngleFromQuaternion(e){this.w=2*Math.acos(e.w);let t=Math.sqrt(1-e.w*e.w);return t<1e-4?(this.x=1,this.y=0,this.z=0):(this.x=e.x/t,this.y=e.y/t,this.z=e.z/t),this}setAxisAngleFromRotationMatrix(e){let t,n,i,s,c=e.elements,l=c[0],d=c[4],p=c[8],_=c[1],v=c[5],y=c[9],x=c[2],h=c[6],f=c[10];if(Math.abs(d-_)<.01&&Math.abs(p-x)<.01&&Math.abs(y-h)<.01){if(Math.abs(d+_)<.1&&Math.abs(p+x)<.1&&Math.abs(y+h)<.1&&Math.abs(l+v+f-3)<.1)return this.set(1,0,0,0),this;t=Math.PI;let S=(l+1)/2,w=(v+1)/2,C=(f+1)/2,P=(d+_)/4,H=(p+x)/4,q=(y+h)/4;return S>w&&S>C?S<.01?(n=0,i=.707106781,s=.707106781):(n=Math.sqrt(S),i=P/n,s=H/n):w>C?w<.01?(n=.707106781,i=0,s=.707106781):(i=Math.sqrt(w),n=P/i,s=q/i):C<.01?(n=.707106781,i=.707106781,s=0):(s=Math.sqrt(C),n=H/s,i=q/s),this.set(n,i,s,t),this}let g=Math.sqrt((h-y)*(h-y)+(p-x)*(p-x)+(_-d)*(_-d));return Math.abs(g)<.001&&(g=1),this.x=(h-y)/g,this.y=(p-x)/g,this.z=(_-d)/g,this.w=Math.acos((l+v+f-1)/2),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this.w=t[15],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this.w=Math.min(this.w,e.w),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this.w=Math.max(this.w,e.w),this}clamp(e,t){return this.x=_t(this.x,e.x,t.x),this.y=_t(this.y,e.y,t.y),this.z=_t(this.z,e.z,t.z),this.w=_t(this.w,e.w,t.w),this}clampScalar(e,t){return this.x=_t(this.x,e,t),this.y=_t(this.y,e,t),this.z=_t(this.z,e,t),this.w=_t(this.w,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(_t(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this.w=Math.floor(this.w),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this.w=Math.ceil(this.w),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this.w=Math.round(this.w),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this.w=Math.trunc(this.w),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this.w=-this.w,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z+this.w*e.w}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)+Math.abs(this.w)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this.w+=(e.w-this.w)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this.w=e.w+(t.w-e.w)*n,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z&&e.w===this.w}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this.w=e[t+3],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e[t+3]=this.w,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this.w=e.getW(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this.w=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z,yield this.w}},Wl=class extends Gi{constructor(e=1,t=1,n={}){super(),n=Object.assign({generateMipmaps:!1,internalFormat:null,minFilter:xn,depthBuffer:!0,stencilBuffer:!1,resolveDepthBuffer:!0,resolveStencilBuffer:!0,depthTexture:null,samples:0,count:1,depth:1,multiview:!1},n),this.isRenderTarget=!0,this.width=e,this.height=t,this.depth=n.depth,this.scissor=new Ht(0,0,e,t),this.scissorTest=!1,this.viewport=new Ht(0,0,e,t),this.textures=[];let i={width:e,height:t,depth:n.depth},s=new Ln(i),a=n.count;for(let o=0;o<a;o++)this.textures[o]=s.clone(),this.textures[o].isRenderTargetTexture=!0,this.textures[o].renderTarget=this;this._setTextureOptions(n),this.depthBuffer=n.depthBuffer,this.stencilBuffer=n.stencilBuffer,this.resolveDepthBuffer=n.resolveDepthBuffer,this.resolveStencilBuffer=n.resolveStencilBuffer,this._depthTexture=null,this.depthTexture=n.depthTexture,this.samples=n.samples,this.multiview=n.multiview}_setTextureOptions(e={}){let t={minFilter:xn,generateMipmaps:!1,flipY:!1,internalFormat:null};e.mapping!==void 0&&(t.mapping=e.mapping),e.wrapS!==void 0&&(t.wrapS=e.wrapS),e.wrapT!==void 0&&(t.wrapT=e.wrapT),e.wrapR!==void 0&&(t.wrapR=e.wrapR),e.magFilter!==void 0&&(t.magFilter=e.magFilter),e.minFilter!==void 0&&(t.minFilter=e.minFilter),e.format!==void 0&&(t.format=e.format),e.type!==void 0&&(t.type=e.type),e.anisotropy!==void 0&&(t.anisotropy=e.anisotropy),e.colorSpace!==void 0&&(t.colorSpace=e.colorSpace),e.flipY!==void 0&&(t.flipY=e.flipY),e.generateMipmaps!==void 0&&(t.generateMipmaps=e.generateMipmaps),e.internalFormat!==void 0&&(t.internalFormat=e.internalFormat);for(let n=0;n<this.textures.length;n++)this.textures[n].setValues(t)}get texture(){return this.textures[0]}set texture(e){this.textures[0]=e}set depthTexture(e){this._depthTexture!==null&&(this._depthTexture.renderTarget=null),e!==null&&(e.renderTarget=this),this._depthTexture=e}get depthTexture(){return this._depthTexture}setSize(e,t,n=1){if(this.width!==e||this.height!==t||this.depth!==n){this.width=e,this.height=t,this.depth=n;for(let i=0,s=this.textures.length;i<s;i++)this.textures[i].image.width=e,this.textures[i].image.height=t,this.textures[i].image.depth=n,this.textures[i].isData3DTexture!==!0&&(this.textures[i].isArrayTexture=this.textures[i].image.depth>1);this.dispose()}this.viewport.set(0,0,e,t),this.scissor.set(0,0,e,t)}clone(){return new this.constructor().copy(this)}copy(e){this.width=e.width,this.height=e.height,this.depth=e.depth,this.scissor.copy(e.scissor),this.scissorTest=e.scissorTest,this.viewport.copy(e.viewport),this.textures.length=0;for(let t=0,n=e.textures.length;t<n;t++){this.textures[t]=e.textures[t].clone(),this.textures[t].isRenderTargetTexture=!0,this.textures[t].renderTarget=this;let i=Object.assign({},e.textures[t].image);this.textures[t].source=new sa(i)}return this.depthBuffer=e.depthBuffer,this.stencilBuffer=e.stencilBuffer,this.resolveDepthBuffer=e.resolveDepthBuffer,this.resolveStencilBuffer=e.resolveStencilBuffer,e.depthTexture!==null&&(this.depthTexture=e.depthTexture.clone()),this.samples=e.samples,this}dispose(){this.dispatchEvent({type:"dispose"})}},bn=class extends Wl{constructor(e=1,t=1,n={}){super(e,t,n),this.isWebGLRenderTarget=!0}},ro=class extends Ln{constructor(e=null,t=1,n=1,i=1){super(null),this.isDataArrayTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=gi,this.minFilter=gi,this.wrapR=Pr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1,this.layerUpdates=new Set}addLayerUpdate(e){this.layerUpdates.add(e)}clearLayerUpdates(){this.layerUpdates.clear()}};var jl=class extends Ln{constructor(e=null,t=1,n=1,i=1){super(null),this.isData3DTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=gi,this.minFilter=gi,this.wrapR=Pr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}};var ot=class r{constructor(e,t,n,i,s,a,o,c,l,d,p,_,v,y,x,h){r.prototype.isMatrix4=!0,this.elements=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,c,l,d,p,_,v,y,x,h)}set(e,t,n,i,s,a,o,c,l,d,p,_,v,y,x,h){let f=this.elements;return f[0]=e,f[4]=t,f[8]=n,f[12]=i,f[1]=s,f[5]=a,f[9]=o,f[13]=c,f[2]=l,f[6]=d,f[10]=p,f[14]=_,f[3]=v,f[7]=y,f[11]=x,f[15]=h,this}identity(){return this.set(1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1),this}clone(){return new r().fromArray(this.elements)}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],t[9]=n[9],t[10]=n[10],t[11]=n[11],t[12]=n[12],t[13]=n[13],t[14]=n[14],t[15]=n[15],this}copyPosition(e){let t=this.elements,n=e.elements;return t[12]=n[12],t[13]=n[13],t[14]=n[14],this}setFromMatrix3(e){let t=e.elements;return this.set(t[0],t[3],t[6],0,t[1],t[4],t[7],0,t[2],t[5],t[8],0,0,0,0,1),this}extractBasis(e,t,n){return this.determinant()===0?(e.set(1,0,0),t.set(0,1,0),n.set(0,0,1),this):(e.setFromMatrixColumn(this,0),t.setFromMatrixColumn(this,1),n.setFromMatrixColumn(this,2),this)}makeBasis(e,t,n){return this.set(e.x,t.x,n.x,0,e.y,t.y,n.y,0,e.z,t.z,n.z,0,0,0,0,1),this}extractRotation(e){if(e.determinant()===0)return this.identity();let t=this.elements,n=e.elements,i=1/zs.setFromMatrixColumn(e,0).length(),s=1/zs.setFromMatrixColumn(e,1).length(),a=1/zs.setFromMatrixColumn(e,2).length();return t[0]=n[0]*i,t[1]=n[1]*i,t[2]=n[2]*i,t[3]=0,t[4]=n[4]*s,t[5]=n[5]*s,t[6]=n[6]*s,t[7]=0,t[8]=n[8]*a,t[9]=n[9]*a,t[10]=n[10]*a,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromEuler(e){let t=this.elements,n=e.x,i=e.y,s=e.z,a=Math.cos(n),o=Math.sin(n),c=Math.cos(i),l=Math.sin(i),d=Math.cos(s),p=Math.sin(s);if(e.order==="XYZ"){let _=a*d,v=a*p,y=o*d,x=o*p;t[0]=c*d,t[4]=-c*p,t[8]=l,t[1]=v+y*l,t[5]=_-x*l,t[9]=-o*c,t[2]=x-_*l,t[6]=y+v*l,t[10]=a*c}else if(e.order==="YXZ"){let _=c*d,v=c*p,y=l*d,x=l*p;t[0]=_+x*o,t[4]=y*o-v,t[8]=a*l,t[1]=a*p,t[5]=a*d,t[9]=-o,t[2]=v*o-y,t[6]=x+_*o,t[10]=a*c}else if(e.order==="ZXY"){let _=c*d,v=c*p,y=l*d,x=l*p;t[0]=_-x*o,t[4]=-a*p,t[8]=y+v*o,t[1]=v+y*o,t[5]=a*d,t[9]=x-_*o,t[2]=-a*l,t[6]=o,t[10]=a*c}else if(e.order==="ZYX"){let _=a*d,v=a*p,y=o*d,x=o*p;t[0]=c*d,t[4]=y*l-v,t[8]=_*l+x,t[1]=c*p,t[5]=x*l+_,t[9]=v*l-y,t[2]=-l,t[6]=o*c,t[10]=a*c}else if(e.order==="YZX"){let _=a*c,v=a*l,y=o*c,x=o*l;t[0]=c*d,t[4]=x-_*p,t[8]=y*p+v,t[1]=p,t[5]=a*d,t[9]=-o*d,t[2]=-l*d,t[6]=v*p+y,t[10]=_-x*p}else if(e.order==="XZY"){let _=a*c,v=a*l,y=o*c,x=o*l;t[0]=c*d,t[4]=-p,t[8]=l*d,t[1]=_*p+x,t[5]=a*d,t[9]=v*p-y,t[2]=y*p-v,t[6]=o*d,t[10]=x*p+_}return t[3]=0,t[7]=0,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromQuaternion(e){return this.compose(S0,e,E0)}lookAt(e,t,n){let i=this.elements;return ei.subVectors(e,t),ei.lengthSq()===0&&(ei.z=1),ei.normalize(),br.crossVectors(n,ei),br.lengthSq()===0&&(Math.abs(n.z)===1?ei.x+=1e-4:ei.z+=1e-4,ei.normalize(),br.crossVectors(n,ei)),br.normalize(),ol.crossVectors(ei,br),i[0]=br.x,i[4]=ol.x,i[8]=ei.x,i[1]=br.y,i[5]=ol.y,i[9]=ei.y,i[2]=br.z,i[6]=ol.z,i[10]=ei.z,this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[4],c=n[8],l=n[12],d=n[1],p=n[5],_=n[9],v=n[13],y=n[2],x=n[6],h=n[10],f=n[14],g=n[3],S=n[7],w=n[11],C=n[15],P=i[0],H=i[4],q=i[8],F=i[12],ie=i[1],oe=i[5],ae=i[9],se=i[13],re=i[2],ce=i[6],ge=i[10],Q=i[14],de=i[3],_e=i[7],He=i[11],be=i[15];return s[0]=a*P+o*ie+c*re+l*de,s[4]=a*H+o*oe+c*ce+l*_e,s[8]=a*q+o*ae+c*ge+l*He,s[12]=a*F+o*se+c*Q+l*be,s[1]=d*P+p*ie+_*re+v*de,s[5]=d*H+p*oe+_*ce+v*_e,s[9]=d*q+p*ae+_*ge+v*He,s[13]=d*F+p*se+_*Q+v*be,s[2]=y*P+x*ie+h*re+f*de,s[6]=y*H+x*oe+h*ce+f*_e,s[10]=y*q+x*ae+h*ge+f*He,s[14]=y*F+x*se+h*Q+f*be,s[3]=g*P+S*ie+w*re+C*de,s[7]=g*H+S*oe+w*ce+C*_e,s[11]=g*q+S*ae+w*ge+C*He,s[15]=g*F+S*se+w*Q+C*be,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[4]*=e,t[8]*=e,t[12]*=e,t[1]*=e,t[5]*=e,t[9]*=e,t[13]*=e,t[2]*=e,t[6]*=e,t[10]*=e,t[14]*=e,t[3]*=e,t[7]*=e,t[11]*=e,t[15]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[4],i=e[8],s=e[12],a=e[1],o=e[5],c=e[9],l=e[13],d=e[2],p=e[6],_=e[10],v=e[14],y=e[3],x=e[7],h=e[11],f=e[15],g=c*v-l*_,S=o*v-l*p,w=o*_-c*p,C=a*v-l*d,P=a*_-c*d,H=a*p-o*d;return t*(x*g-h*S+f*w)-n*(y*g-h*C+f*P)+i*(y*S-x*C+f*H)-s*(y*w-x*P+h*H)}transpose(){let e=this.elements,t;return t=e[1],e[1]=e[4],e[4]=t,t=e[2],e[2]=e[8],e[8]=t,t=e[6],e[6]=e[9],e[9]=t,t=e[3],e[3]=e[12],e[12]=t,t=e[7],e[7]=e[13],e[13]=t,t=e[11],e[11]=e[14],e[14]=t,this}setPosition(e,t,n){let i=this.elements;return e.isVector3?(i[12]=e.x,i[13]=e.y,i[14]=e.z):(i[12]=e,i[13]=t,i[14]=n),this}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8],p=e[9],_=e[10],v=e[11],y=e[12],x=e[13],h=e[14],f=e[15],g=t*o-n*a,S=t*c-i*a,w=t*l-s*a,C=n*c-i*o,P=n*l-s*o,H=i*l-s*c,q=d*x-p*y,F=d*h-_*y,ie=d*f-v*y,oe=p*h-_*x,ae=p*f-v*x,se=_*f-v*h,re=g*se-S*ae+w*oe+C*ie-P*F+H*q;if(re===0)return this.set(0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0);let ce=1/re;return e[0]=(o*se-c*ae+l*oe)*ce,e[1]=(i*ae-n*se-s*oe)*ce,e[2]=(x*H-h*P+f*C)*ce,e[3]=(_*P-p*H-v*C)*ce,e[4]=(c*ie-a*se-l*F)*ce,e[5]=(t*se-i*ie+s*F)*ce,e[6]=(h*w-y*H-f*S)*ce,e[7]=(d*H-_*w+v*S)*ce,e[8]=(a*ae-o*ie+l*q)*ce,e[9]=(n*ie-t*ae-s*q)*ce,e[10]=(y*P-x*w+f*g)*ce,e[11]=(p*w-d*P-v*g)*ce,e[12]=(o*F-a*oe-c*q)*ce,e[13]=(t*oe-n*F+i*q)*ce,e[14]=(x*S-y*C-h*g)*ce,e[15]=(d*C-p*S+_*g)*ce,this}scale(e){let t=this.elements,n=e.x,i=e.y,s=e.z;return t[0]*=n,t[4]*=i,t[8]*=s,t[1]*=n,t[5]*=i,t[9]*=s,t[2]*=n,t[6]*=i,t[10]*=s,t[3]*=n,t[7]*=i,t[11]*=s,this}getMaxScaleOnAxis(){let e=this.elements,t=e[0]*e[0]+e[1]*e[1]+e[2]*e[2],n=e[4]*e[4]+e[5]*e[5]+e[6]*e[6],i=e[8]*e[8]+e[9]*e[9]+e[10]*e[10];return Math.sqrt(Math.max(t,n,i))}makeTranslation(e,t,n){return e.isVector3?this.set(1,0,0,e.x,0,1,0,e.y,0,0,1,e.z,0,0,0,1):this.set(1,0,0,e,0,1,0,t,0,0,1,n,0,0,0,1),this}makeRotationX(e){let t=Math.cos(e),n=Math.sin(e);return this.set(1,0,0,0,0,t,-n,0,0,n,t,0,0,0,0,1),this}makeRotationY(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,0,n,0,0,1,0,0,-n,0,t,0,0,0,0,1),this}makeRotationZ(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,0,n,t,0,0,0,0,1,0,0,0,0,1),this}makeRotationAxis(e,t){let n=Math.cos(t),i=Math.sin(t),s=1-n,a=e.x,o=e.y,c=e.z,l=s*a,d=s*o;return this.set(l*a+n,l*o-i*c,l*c+i*o,0,l*o+i*c,d*o+n,d*c-i*a,0,l*c-i*o,d*c+i*a,s*c*c+n,0,0,0,0,1),this}makeScale(e,t,n){return this.set(e,0,0,0,0,t,0,0,0,0,n,0,0,0,0,1),this}makeShear(e,t,n,i,s,a){return this.set(1,n,s,0,e,1,a,0,t,i,1,0,0,0,0,1),this}compose(e,t,n){let i=this.elements,s=t._x,a=t._y,o=t._z,c=t._w,l=s+s,d=a+a,p=o+o,_=s*l,v=s*d,y=s*p,x=a*d,h=a*p,f=o*p,g=c*l,S=c*d,w=c*p,C=n.x,P=n.y,H=n.z;return i[0]=(1-(x+f))*C,i[1]=(v+w)*C,i[2]=(y-S)*C,i[3]=0,i[4]=(v-w)*P,i[5]=(1-(_+f))*P,i[6]=(h+g)*P,i[7]=0,i[8]=(y+S)*H,i[9]=(h-g)*H,i[10]=(1-(_+x))*H,i[11]=0,i[12]=e.x,i[13]=e.y,i[14]=e.z,i[15]=1,this}decompose(e,t,n){let i=this.elements;e.x=i[12],e.y=i[13],e.z=i[14];let s=this.determinant();if(s===0)return n.set(1,1,1),t.identity(),this;let a=zs.set(i[0],i[1],i[2]).length(),o=zs.set(i[4],i[5],i[6]).length(),c=zs.set(i[8],i[9],i[10]).length();s<0&&(a=-a),wi.copy(this);let l=1/a,d=1/o,p=1/c;return wi.elements[0]*=l,wi.elements[1]*=l,wi.elements[2]*=l,wi.elements[4]*=d,wi.elements[5]*=d,wi.elements[6]*=d,wi.elements[8]*=p,wi.elements[9]*=p,wi.elements[10]*=p,t.setFromRotationMatrix(wi),n.x=a,n.y=o,n.z=c,this}makePerspective(e,t,n,i,s,a,o=2e3,c=!1){let l=this.elements,d=2*s/(t-e),p=2*s/(n-i),_=(t+e)/(t-e),v=(n+i)/(n-i),y,x;if(c)y=s/(a-s),x=a*s/(a-s);else if(o===gr)y=-(a+s)/(a-s),x=-2*a*s/(a-s);else{if(o!==ta)throw new Error("THREE.Matrix4.makePerspective(): Invalid coordinate system: "+o);y=-a/(a-s),x=-a*s/(a-s)}return l[0]=d,l[4]=0,l[8]=_,l[12]=0,l[1]=0,l[5]=p,l[9]=v,l[13]=0,l[2]=0,l[6]=0,l[10]=y,l[14]=x,l[3]=0,l[7]=0,l[11]=-1,l[15]=0,this}makeOrthographic(e,t,n,i,s,a,o=2e3,c=!1){let l=this.elements,d=2/(t-e),p=2/(n-i),_=-(t+e)/(t-e),v=-(n+i)/(n-i),y,x;if(c)y=1/(a-s),x=a/(a-s);else if(o===gr)y=-2/(a-s),x=-(a+s)/(a-s);else{if(o!==ta)throw new Error("THREE.Matrix4.makeOrthographic(): Invalid coordinate system: "+o);y=-1/(a-s),x=-s/(a-s)}return l[0]=d,l[4]=0,l[8]=0,l[12]=_,l[1]=0,l[5]=p,l[9]=0,l[13]=v,l[2]=0,l[6]=0,l[10]=y,l[14]=x,l[3]=0,l[7]=0,l[11]=0,l[15]=1,this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<16;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<16;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e[t+9]=n[9],e[t+10]=n[10],e[t+11]=n[11],e[t+12]=n[12],e[t+13]=n[13],e[t+14]=n[14],e[t+15]=n[15],e}},zs=new L,wi=new ot,S0=new L(0,0,0),E0=new L(1,1,1),br=new L,ol=new L,ei=new L,Op=new ot,Fp=new Kt,Yn=class r{constructor(e=0,t=0,n=0,i=r.DEFAULT_ORDER){this.isEuler=!0,this._x=e,this._y=t,this._z=n,this._order=i}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get order(){return this._order}set order(e){this._order=e,this._onChangeCallback()}set(e,t,n,i=this._order){return this._x=e,this._y=t,this._z=n,this._order=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._order)}copy(e){return this._x=e._x,this._y=e._y,this._z=e._z,this._order=e._order,this._onChangeCallback(),this}setFromRotationMatrix(e,t=this._order,n=!0){let i=e.elements,s=i[0],a=i[4],o=i[8],c=i[1],l=i[5],d=i[9],p=i[2],_=i[6],v=i[10];switch(t){case"XYZ":this._y=Math.asin(_t(o,-1,1)),Math.abs(o)<.9999999?(this._x=Math.atan2(-d,v),this._z=Math.atan2(-a,s)):(this._x=Math.atan2(_,l),this._z=0);break;case"YXZ":this._x=Math.asin(-_t(d,-1,1)),Math.abs(d)<.9999999?(this._y=Math.atan2(o,v),this._z=Math.atan2(c,l)):(this._y=Math.atan2(-p,s),this._z=0);break;case"ZXY":this._x=Math.asin(_t(_,-1,1)),Math.abs(_)<.9999999?(this._y=Math.atan2(-p,v),this._z=Math.atan2(-a,l)):(this._y=0,this._z=Math.atan2(c,s));break;case"ZYX":this._y=Math.asin(-_t(p,-1,1)),Math.abs(p)<.9999999?(this._x=Math.atan2(_,v),this._z=Math.atan2(c,s)):(this._x=0,this._z=Math.atan2(-a,l));break;case"YZX":this._z=Math.asin(_t(c,-1,1)),Math.abs(c)<.9999999?(this._x=Math.atan2(-d,l),this._y=Math.atan2(-p,s)):(this._x=0,this._y=Math.atan2(o,v));break;case"XZY":this._z=Math.asin(-_t(a,-1,1)),Math.abs(a)<.9999999?(this._x=Math.atan2(_,l),this._y=Math.atan2(o,s)):(this._x=Math.atan2(-d,v),this._y=0);break;default:ct("Euler: .setFromRotationMatrix() encountered an unknown order: "+t)}return this._order=t,n===!0&&this._onChangeCallback(),this}setFromQuaternion(e,t,n){return Op.makeRotationFromQuaternion(e),this.setFromRotationMatrix(Op,t,n)}setFromVector3(e,t=this._order){return this.set(e.x,e.y,e.z,t)}reorder(e){return Fp.setFromEuler(this),this.setFromQuaternion(Fp,e)}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._order===this._order}fromArray(e){return this._x=e[0],this._y=e[1],this._z=e[2],e[3]!==void 0&&(this._order=e[3]),this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._order,e}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._order}};Yn.DEFAULT_ORDER="XYZ";var aa=class{constructor(){this.mask=1}set(e){this.mask=1<<e>>>0}enable(e){this.mask|=1<<e}enableAll(){this.mask=-1}toggle(e){this.mask^=1<<e}disable(e){this.mask&=~(1<<e)}disableAll(){this.mask=0}test(e){return(this.mask&e.mask)!==0}isEnabled(e){return!!(this.mask&1<<e)}},T0=0,Bp=new L,ks=new Kt,cr=new ot,ll=new L,Wa=new L,w0=new L,A0=new Kt,zp=new L(1,0,0),kp=new L(0,1,0),Hp=new L(0,0,1),Gp={type:"added"},C0={type:"removed"},Hs={type:"childadded",child:null},Uh={type:"childremoved",child:null},tn=class r extends Gi{constructor(){super(),this.isObject3D=!0,Object.defineProperty(this,"id",{value:T0++}),this.uuid=fs(),this.name="",this.type="Object3D",this.parent=null,this.children=[],this.up=r.DEFAULT_UP.clone();let e=new L,t=new Yn,n=new Kt,i=new L(1,1,1);t._onChange(function(){n.setFromEuler(t,!1)}),n._onChange(function(){t.setFromQuaternion(n,void 0,!1)}),Object.defineProperties(this,{position:{configurable:!0,enumerable:!0,value:e},rotation:{configurable:!0,enumerable:!0,value:t},quaternion:{configurable:!0,enumerable:!0,value:n},scale:{configurable:!0,enumerable:!0,value:i},modelViewMatrix:{value:new ot},normalMatrix:{value:new gt}}),this.matrix=new ot,this.matrixWorld=new ot,this.matrixAutoUpdate=r.DEFAULT_MATRIX_AUTO_UPDATE,this.matrixWorldAutoUpdate=r.DEFAULT_MATRIX_WORLD_AUTO_UPDATE,this.matrixWorldNeedsUpdate=!1,this.layers=new aa,this.visible=!0,this.castShadow=!1,this.receiveShadow=!1,this.frustumCulled=!0,this.renderOrder=0,this.animations=[],this.customDepthMaterial=void 0,this.customDistanceMaterial=void 0,this.static=!1,this.userData={},this.pivot=null}onBeforeShadow(){}onAfterShadow(){}onBeforeRender(){}onAfterRender(){}applyMatrix4(e){this.matrixAutoUpdate&&this.updateMatrix(),this.matrix.premultiply(e),this.matrix.decompose(this.position,this.quaternion,this.scale)}applyQuaternion(e){return this.quaternion.premultiply(e),this}setRotationFromAxisAngle(e,t){this.quaternion.setFromAxisAngle(e,t)}setRotationFromEuler(e){this.quaternion.setFromEuler(e,!0)}setRotationFromMatrix(e){this.quaternion.setFromRotationMatrix(e)}setRotationFromQuaternion(e){this.quaternion.copy(e)}rotateOnAxis(e,t){return ks.setFromAxisAngle(e,t),this.quaternion.multiply(ks),this}rotateOnWorldAxis(e,t){return ks.setFromAxisAngle(e,t),this.quaternion.premultiply(ks),this}rotateX(e){return this.rotateOnAxis(zp,e)}rotateY(e){return this.rotateOnAxis(kp,e)}rotateZ(e){return this.rotateOnAxis(Hp,e)}translateOnAxis(e,t){return Bp.copy(e).applyQuaternion(this.quaternion),this.position.add(Bp.multiplyScalar(t)),this}translateX(e){return this.translateOnAxis(zp,e)}translateY(e){return this.translateOnAxis(kp,e)}translateZ(e){return this.translateOnAxis(Hp,e)}localToWorld(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(this.matrixWorld)}worldToLocal(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(cr.copy(this.matrixWorld).invert())}lookAt(e,t,n){e.isVector3?ll.copy(e):ll.set(e,t,n);let i=this.parent;this.updateWorldMatrix(!0,!1),Wa.setFromMatrixPosition(this.matrixWorld),this.isCamera||this.isLight?cr.lookAt(Wa,ll,this.up):cr.lookAt(ll,Wa,this.up),this.quaternion.setFromRotationMatrix(cr),i&&(cr.extractRotation(i.matrixWorld),ks.setFromRotationMatrix(cr),this.quaternion.premultiply(ks.invert()))}add(e){if(arguments.length>1){for(let t=0;t<arguments.length;t++)this.add(arguments[t]);return this}return e===this?(ut("Object3D.add: object can't be added as a child of itself.",e),this):(e&&e.isObject3D?(e.removeFromParent(),e.parent=this,this.children.push(e),e.dispatchEvent(Gp),Hs.child=e,this.dispatchEvent(Hs),Hs.child=null):ut("Object3D.add: object not an instance of THREE.Object3D.",e),this)}remove(e){if(arguments.length>1){for(let n=0;n<arguments.length;n++)this.remove(arguments[n]);return this}let t=this.children.indexOf(e);return t!==-1&&(e.parent=null,this.children.splice(t,1),e.dispatchEvent(C0),Uh.child=e,this.dispatchEvent(Uh),Uh.child=null),this}removeFromParent(){let e=this.parent;return e!==null&&e.remove(this),this}clear(){return this.remove(...this.children)}attach(e){return this.updateWorldMatrix(!0,!1),cr.copy(this.matrixWorld).invert(),e.parent!==null&&(e.parent.updateWorldMatrix(!0,!1),cr.multiply(e.parent.matrixWorld)),e.applyMatrix4(cr),e.removeFromParent(),e.parent=this,this.children.push(e),e.updateWorldMatrix(!1,!0),e.dispatchEvent(Gp),Hs.child=e,this.dispatchEvent(Hs),Hs.child=null,this}getObjectById(e){return this.getObjectByProperty("id",e)}getObjectByName(e){return this.getObjectByProperty("name",e)}getObjectByProperty(e,t){if(this[e]===t)return this;for(let n=0,i=this.children.length;n<i;n++){let s=this.children[n].getObjectByProperty(e,t);if(s!==void 0)return s}}getObjectsByProperty(e,t,n=[]){this[e]===t&&n.push(this);let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].getObjectsByProperty(e,t,n);return n}getWorldPosition(e){return this.updateWorldMatrix(!0,!1),e.setFromMatrixPosition(this.matrixWorld)}getWorldQuaternion(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(Wa,e,w0),e}getWorldScale(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose(Wa,A0,e),e}getWorldDirection(e){this.updateWorldMatrix(!0,!1);let t=this.matrixWorld.elements;return e.set(t[8],t[9],t[10]).normalize()}raycast(){}traverse(e){e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverse(e)}traverseVisible(e){if(this.visible===!1)return;e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverseVisible(e)}traverseAncestors(e){let t=this.parent;t!==null&&(e(t),t.traverseAncestors(e))}updateMatrix(){this.matrix.compose(this.position,this.quaternion,this.scale);let e=this.pivot;if(e!==null){let t=e.x,n=e.y,i=e.z,s=this.matrix.elements;s[12]+=t-s[0]*t-s[4]*n-s[8]*i,s[13]+=n-s[1]*t-s[5]*n-s[9]*i,s[14]+=i-s[2]*t-s[6]*n-s[10]*i}this.matrixWorldNeedsUpdate=!0}updateMatrixWorld(e){this.matrixAutoUpdate&&this.updateMatrix(),(this.matrixWorldNeedsUpdate||e)&&(this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),this.matrixWorldNeedsUpdate=!1,e=!0);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].updateMatrixWorld(e)}updateWorldMatrix(e,t){let n=this.parent;if(e===!0&&n!==null&&n.updateWorldMatrix(!0,!1),this.matrixAutoUpdate&&this.updateMatrix(),this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),t===!0){let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].updateWorldMatrix(!1,!0)}}toJSON(e){let t=e===void 0||typeof e=="string",n={};t&&(e={geometries:{},materials:{},textures:{},images:{},shapes:{},skeletons:{},animations:{},nodes:{}},n.metadata={version:4.7,type:"Object",generator:"Object3D.toJSON"});let i={};function s(o,c){return o[c.uuid]===void 0&&(o[c.uuid]=c.toJSON(e)),c.uuid}if(i.uuid=this.uuid,i.type=this.type,this.name!==""&&(i.name=this.name),this.castShadow===!0&&(i.castShadow=!0),this.receiveShadow===!0&&(i.receiveShadow=!0),this.visible===!1&&(i.visible=!1),this.frustumCulled===!1&&(i.frustumCulled=!1),this.renderOrder!==0&&(i.renderOrder=this.renderOrder),this.static!==!1&&(i.static=this.static),Object.keys(this.userData).length>0&&(i.userData=this.userData),i.layers=this.layers.mask,i.matrix=this.matrix.toArray(),i.up=this.up.toArray(),this.pivot!==null&&(i.pivot=this.pivot.toArray()),this.matrixAutoUpdate===!1&&(i.matrixAutoUpdate=!1),this.morphTargetDictionary!==void 0&&(i.morphTargetDictionary=Object.assign({},this.morphTargetDictionary)),this.morphTargetInfluences!==void 0&&(i.morphTargetInfluences=this.morphTargetInfluences.slice()),this.isInstancedMesh&&(i.type="InstancedMesh",i.count=this.count,i.instanceMatrix=this.instanceMatrix.toJSON(),this.instanceColor!==null&&(i.instanceColor=this.instanceColor.toJSON())),this.isBatchedMesh&&(i.type="BatchedMesh",i.perObjectFrustumCulled=this.perObjectFrustumCulled,i.sortObjects=this.sortObjects,i.drawRanges=this._drawRanges,i.reservedRanges=this._reservedRanges,i.geometryInfo=this._geometryInfo.map(o=>({...o,boundingBox:o.boundingBox?o.boundingBox.toJSON():void 0,boundingSphere:o.boundingSphere?o.boundingSphere.toJSON():void 0})),i.instanceInfo=this._instanceInfo.map(o=>({...o})),i.availableInstanceIds=this._availableInstanceIds.slice(),i.availableGeometryIds=this._availableGeometryIds.slice(),i.nextIndexStart=this._nextIndexStart,i.nextVertexStart=this._nextVertexStart,i.geometryCount=this._geometryCount,i.maxInstanceCount=this._maxInstanceCount,i.maxVertexCount=this._maxVertexCount,i.maxIndexCount=this._maxIndexCount,i.geometryInitialized=this._geometryInitialized,i.matricesTexture=this._matricesTexture.toJSON(e),i.indirectTexture=this._indirectTexture.toJSON(e),this._colorsTexture!==null&&(i.colorsTexture=this._colorsTexture.toJSON(e)),this.boundingSphere!==null&&(i.boundingSphere=this.boundingSphere.toJSON()),this.boundingBox!==null&&(i.boundingBox=this.boundingBox.toJSON())),this.isScene)this.background&&(this.background.isColor?i.background=this.background.toJSON():this.background.isTexture&&(i.background=this.background.toJSON(e).uuid)),this.environment&&this.environment.isTexture&&this.environment.isRenderTargetTexture!==!0&&(i.environment=this.environment.toJSON(e).uuid);else if(this.isMesh||this.isLine||this.isPoints){i.geometry=s(e.geometries,this.geometry);let o=this.geometry.parameters;if(o!==void 0&&o.shapes!==void 0){let c=o.shapes;if(Array.isArray(c))for(let l=0,d=c.length;l<d;l++){let p=c[l];s(e.shapes,p)}else s(e.shapes,c)}}if(this.isSkinnedMesh&&(i.bindMode=this.bindMode,i.bindMatrix=this.bindMatrix.toArray(),this.skeleton!==void 0&&(s(e.skeletons,this.skeleton),i.skeleton=this.skeleton.uuid)),this.material!==void 0)if(Array.isArray(this.material)){let o=[];for(let c=0,l=this.material.length;c<l;c++)o.push(s(e.materials,this.material[c]));i.material=o}else i.material=s(e.materials,this.material);if(this.children.length>0){i.children=[];for(let o=0;o<this.children.length;o++)i.children.push(this.children[o].toJSON(e).object)}if(this.animations.length>0){i.animations=[];for(let o=0;o<this.animations.length;o++){let c=this.animations[o];i.animations.push(s(e.animations,c))}}if(t){let o=a(e.geometries),c=a(e.materials),l=a(e.textures),d=a(e.images),p=a(e.shapes),_=a(e.skeletons),v=a(e.animations),y=a(e.nodes);o.length>0&&(n.geometries=o),c.length>0&&(n.materials=c),l.length>0&&(n.textures=l),d.length>0&&(n.images=d),p.length>0&&(n.shapes=p),_.length>0&&(n.skeletons=_),v.length>0&&(n.animations=v),y.length>0&&(n.nodes=y)}return n.object=i,n;function a(o){let c=[];for(let l in o){let d=o[l];delete d.metadata,c.push(d)}return c}}clone(e){return new this.constructor().copy(this,e)}copy(e,t=!0){if(this.name=e.name,this.up.copy(e.up),this.position.copy(e.position),this.rotation.order=e.rotation.order,this.quaternion.copy(e.quaternion),this.scale.copy(e.scale),e.pivot!==null&&(this.pivot=e.pivot.clone()),this.matrix.copy(e.matrix),this.matrixWorld.copy(e.matrixWorld),this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrixWorldAutoUpdate=e.matrixWorldAutoUpdate,this.matrixWorldNeedsUpdate=e.matrixWorldNeedsUpdate,this.layers.mask=e.layers.mask,this.visible=e.visible,this.castShadow=e.castShadow,this.receiveShadow=e.receiveShadow,this.frustumCulled=e.frustumCulled,this.renderOrder=e.renderOrder,this.static=e.static,this.animations=e.animations.slice(),this.userData=JSON.parse(JSON.stringify(e.userData)),t===!0)for(let n=0;n<e.children.length;n++){let i=e.children[n];this.add(i.clone())}return this}};tn.DEFAULT_UP=new L(0,1,0),tn.DEFAULT_MATRIX_AUTO_UPDATE=!0,tn.DEFAULT_MATRIX_WORLD_AUTO_UPDATE=!0;var en=class extends tn{constructor(){super(),this.isGroup=!0,this.type="Group"}},R0={type:"move"},oa=class{constructor(){this._targetRay=null,this._grip=null,this._hand=null}getHandSpace(){return this._hand===null&&(this._hand=new en,this._hand.matrixAutoUpdate=!1,this._hand.visible=!1,this._hand.joints={},this._hand.inputState={pinching:!1}),this._hand}getTargetRaySpace(){return this._targetRay===null&&(this._targetRay=new en,this._targetRay.matrixAutoUpdate=!1,this._targetRay.visible=!1,this._targetRay.hasLinearVelocity=!1,this._targetRay.linearVelocity=new L,this._targetRay.hasAngularVelocity=!1,this._targetRay.angularVelocity=new L),this._targetRay}getGripSpace(){return this._grip===null&&(this._grip=new en,this._grip.matrixAutoUpdate=!1,this._grip.visible=!1,this._grip.hasLinearVelocity=!1,this._grip.linearVelocity=new L,this._grip.hasAngularVelocity=!1,this._grip.angularVelocity=new L),this._grip}dispatchEvent(e){return this._targetRay!==null&&this._targetRay.dispatchEvent(e),this._grip!==null&&this._grip.dispatchEvent(e),this._hand!==null&&this._hand.dispatchEvent(e),this}connect(e){if(e&&e.hand){let t=this._hand;if(t)for(let n of e.hand.values())this._getHandJoint(t,n)}return this.dispatchEvent({type:"connected",data:e}),this}disconnect(e){return this.dispatchEvent({type:"disconnected",data:e}),this._targetRay!==null&&(this._targetRay.visible=!1),this._grip!==null&&(this._grip.visible=!1),this._hand!==null&&(this._hand.visible=!1),this}update(e,t,n){let i=null,s=null,a=null,o=this._targetRay,c=this._grip,l=this._hand;if(e&&t.session.visibilityState!=="visible-blurred"){if(l&&e.hand){a=!0;for(let x of e.hand.values()){let h=t.getJointPose(x,n),f=this._getHandJoint(l,x);h!==null&&(f.matrix.fromArray(h.transform.matrix),f.matrix.decompose(f.position,f.rotation,f.scale),f.matrixWorldNeedsUpdate=!0,f.jointRadius=h.radius),f.visible=h!==null}let d=l.joints["index-finger-tip"],p=l.joints["thumb-tip"],_=d.position.distanceTo(p.position),v=.02,y=.005;l.inputState.pinching&&_>v+y?(l.inputState.pinching=!1,this.dispatchEvent({type:"pinchend",handedness:e.handedness,target:this})):!l.inputState.pinching&&_<=v-y&&(l.inputState.pinching=!0,this.dispatchEvent({type:"pinchstart",handedness:e.handedness,target:this}))}else c!==null&&e.gripSpace&&(s=t.getPose(e.gripSpace,n),s!==null&&(c.matrix.fromArray(s.transform.matrix),c.matrix.decompose(c.position,c.rotation,c.scale),c.matrixWorldNeedsUpdate=!0,s.linearVelocity?(c.hasLinearVelocity=!0,c.linearVelocity.copy(s.linearVelocity)):c.hasLinearVelocity=!1,s.angularVelocity?(c.hasAngularVelocity=!0,c.angularVelocity.copy(s.angularVelocity)):c.hasAngularVelocity=!1));o!==null&&(i=t.getPose(e.targetRaySpace,n),i===null&&s!==null&&(i=s),i!==null&&(o.matrix.fromArray(i.transform.matrix),o.matrix.decompose(o.position,o.rotation,o.scale),o.matrixWorldNeedsUpdate=!0,i.linearVelocity?(o.hasLinearVelocity=!0,o.linearVelocity.copy(i.linearVelocity)):o.hasLinearVelocity=!1,i.angularVelocity?(o.hasAngularVelocity=!0,o.angularVelocity.copy(i.angularVelocity)):o.hasAngularVelocity=!1,this.dispatchEvent(R0)))}return o!==null&&(o.visible=i!==null),c!==null&&(c.visible=s!==null),l!==null&&(l.visible=a!==null),this}_getHandJoint(e,t){if(e.joints[t.jointName]===void 0){let n=new en;n.matrixAutoUpdate=!1,n.visible=!1,e.joints[t.jointName]=n,e.add(n)}return e.joints[t.jointName]}},nm={aliceblue:15792383,antiquewhite:16444375,aqua:65535,aquamarine:8388564,azure:15794175,beige:16119260,bisque:16770244,black:0,blanchedalmond:16772045,blue:255,blueviolet:9055202,brown:10824234,burlywood:14596231,cadetblue:6266528,chartreuse:8388352,chocolate:13789470,coral:16744272,cornflowerblue:6591981,cornsilk:16775388,crimson:14423100,cyan:65535,darkblue:139,darkcyan:35723,darkgoldenrod:12092939,darkgray:11119017,darkgreen:25600,darkgrey:11119017,darkkhaki:12433259,darkmagenta:9109643,darkolivegreen:5597999,darkorange:16747520,darkorchid:10040012,darkred:9109504,darksalmon:15308410,darkseagreen:9419919,darkslateblue:4734347,darkslategray:3100495,darkslategrey:3100495,darkturquoise:52945,darkviolet:9699539,deeppink:16716947,deepskyblue:49151,dimgray:6908265,dimgrey:6908265,dodgerblue:2003199,firebrick:11674146,floralwhite:16775920,forestgreen:2263842,fuchsia:16711935,gainsboro:14474460,ghostwhite:16316671,gold:16766720,goldenrod:14329120,gray:8421504,green:32768,greenyellow:11403055,grey:8421504,honeydew:15794160,hotpink:16738740,indianred:13458524,indigo:4915330,ivory:16777200,khaki:15787660,lavender:15132410,lavenderblush:16773365,lawngreen:8190976,lemonchiffon:16775885,lightblue:11393254,lightcoral:15761536,lightcyan:14745599,lightgoldenrodyellow:16448210,lightgray:13882323,lightgreen:9498256,lightgrey:13882323,lightpink:16758465,lightsalmon:16752762,lightseagreen:2142890,lightskyblue:8900346,lightslategray:7833753,lightslategrey:7833753,lightsteelblue:11584734,lightyellow:16777184,lime:65280,limegreen:3329330,linen:16445670,magenta:16711935,maroon:8388608,mediumaquamarine:6737322,mediumblue:205,mediumorchid:12211667,mediumpurple:9662683,mediumseagreen:3978097,mediumslateblue:8087790,mediumspringgreen:64154,mediumturquoise:4772300,mediumvioletred:13047173,midnightblue:1644912,mintcream:16121850,mistyrose:16770273,moccasin:16770229,navajowhite:16768685,navy:128,oldlace:16643558,olive:8421376,olivedrab:7048739,orange:16753920,orangered:16729344,orchid:14315734,palegoldenrod:15657130,palegreen:10025880,paleturquoise:11529966,palevioletred:14381203,papayawhip:16773077,peachpuff:16767673,peru:13468991,pink:16761035,plum:14524637,powderblue:11591910,purple:8388736,rebeccapurple:6697881,red:16711680,rosybrown:12357519,royalblue:4286945,saddlebrown:9127187,salmon:16416882,sandybrown:16032864,seagreen:3050327,seashell:16774638,sienna:10506797,silver:12632256,skyblue:8900331,slateblue:6970061,slategray:7372944,slategrey:7372944,snow:16775930,springgreen:65407,steelblue:4620980,tan:13808780,teal:32896,thistle:14204888,tomato:16737095,turquoise:4251856,violet:15631086,wheat:16113331,white:16777215,whitesmoke:16119285,yellow:16776960,yellowgreen:10145074},Sr={h:0,s:0,l:0},cl={h:0,s:0,l:0};function Nh(r,e,t){return t<0&&(t+=1),t>1&&(t-=1),t<1/6?r+6*(e-r)*t:t<.5?e:t<2/3?r+6*(e-r)*(2/3-t):r}var Ge=class{constructor(e,t,n){return this.isColor=!0,this.r=1,this.g=1,this.b=1,this.set(e,t,n)}set(e,t,n){if(t===void 0&&n===void 0){let i=e;i&&i.isColor?this.copy(i):typeof i=="number"?this.setHex(i):typeof i=="string"&&this.setStyle(i)}else this.setRGB(e,t,n);return this}setScalar(e){return this.r=e,this.g=e,this.b=e,this}setHex(e,t=on){return e=Math.floor(e),this.r=(e>>16&255)/255,this.g=(e>>8&255)/255,this.b=(255&e)/255,Rt.colorSpaceToWorking(this,t),this}setRGB(e,t,n,i=Rt.workingColorSpace){return this.r=e,this.g=t,this.b=n,Rt.colorSpaceToWorking(this,i),this}setHSL(e,t,n,i=Rt.workingColorSpace){if(e=cu(e,1),t=_t(t,0,1),n=_t(n,0,1),t===0)this.r=this.g=this.b=n;else{let s=n<=.5?n*(1+t):n+t-n*t,a=2*n-s;this.r=Nh(a,s,e+1/3),this.g=Nh(a,s,e),this.b=Nh(a,s,e-1/3)}return Rt.colorSpaceToWorking(this,i),this}setStyle(e,t=on){function n(s){s!==void 0&&parseFloat(s)<1&&ct("Color: Alpha component of "+e+" will be ignored.")}let i;if(i=/^(\w+)\(([^\)]*)\)/.exec(e)){let s,a=i[1],o=i[2];switch(a){case"rgb":case"rgba":if(s=/^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(255,parseInt(s[1],10))/255,Math.min(255,parseInt(s[2],10))/255,Math.min(255,parseInt(s[3],10))/255,t);if(s=/^\s*(\d+)\%\s*,\s*(\d+)\%\s*,\s*(\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(100,parseInt(s[1],10))/100,Math.min(100,parseInt(s[2],10))/100,Math.min(100,parseInt(s[3],10))/100,t);break;case"hsl":case"hsla":if(s=/^\s*(\d*\.?\d+)\s*,\s*(\d*\.?\d+)\%\s*,\s*(\d*\.?\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setHSL(parseFloat(s[1])/360,parseFloat(s[2])/100,parseFloat(s[3])/100,t);break;default:ct("Color: Unknown color model "+e)}}else if(i=/^\#([A-Fa-f\d]+)$/.exec(e)){let s=i[1],a=s.length;if(a===3)return this.setRGB(parseInt(s.charAt(0),16)/15,parseInt(s.charAt(1),16)/15,parseInt(s.charAt(2),16)/15,t);if(a===6)return this.setHex(parseInt(s,16),t);ct("Color: Invalid hex color "+e)}else if(e&&e.length>0)return this.setColorName(e,t);return this}setColorName(e,t=on){let n=nm[e.toLowerCase()];return n!==void 0?this.setHex(n,t):ct("Color: Unknown color "+e),this}clone(){return new this.constructor(this.r,this.g,this.b)}copy(e){return this.r=e.r,this.g=e.g,this.b=e.b,this}copySRGBToLinear(e){return this.r=mr(e.r),this.g=mr(e.g),this.b=mr(e.b),this}copyLinearToSRGB(e){return this.r=Qs(e.r),this.g=Qs(e.g),this.b=Qs(e.b),this}convertSRGBToLinear(){return this.copySRGBToLinear(this),this}convertLinearToSRGB(){return this.copyLinearToSRGB(this),this}getHex(e=on){return Rt.workingToColorSpace(In.copy(this),e),65536*Math.round(_t(255*In.r,0,255))+256*Math.round(_t(255*In.g,0,255))+Math.round(_t(255*In.b,0,255))}getHexString(e=on){return("000000"+this.getHex(e).toString(16)).slice(-6)}getHSL(e,t=Rt.workingColorSpace){Rt.workingToColorSpace(In.copy(this),t);let n=In.r,i=In.g,s=In.b,a=Math.max(n,i,s),o=Math.min(n,i,s),c,l,d=(o+a)/2;if(o===a)c=0,l=0;else{let p=a-o;switch(l=d<=.5?p/(a+o):p/(2-a-o),a){case n:c=(i-s)/p+(i<s?6:0);break;case i:c=(s-n)/p+2;break;case s:c=(n-i)/p+4}c/=6}return e.h=c,e.s=l,e.l=d,e}getRGB(e,t=Rt.workingColorSpace){return Rt.workingToColorSpace(In.copy(this),t),e.r=In.r,e.g=In.g,e.b=In.b,e}getStyle(e=on){Rt.workingToColorSpace(In.copy(this),e);let t=In.r,n=In.g,i=In.b;return e!==on?`color(${e} ${t.toFixed(3)} ${n.toFixed(3)} ${i.toFixed(3)})`:`rgb(${Math.round(255*t)},${Math.round(255*n)},${Math.round(255*i)})`}offsetHSL(e,t,n){return this.getHSL(Sr),this.setHSL(Sr.h+e,Sr.s+t,Sr.l+n)}add(e){return this.r+=e.r,this.g+=e.g,this.b+=e.b,this}addColors(e,t){return this.r=e.r+t.r,this.g=e.g+t.g,this.b=e.b+t.b,this}addScalar(e){return this.r+=e,this.g+=e,this.b+=e,this}sub(e){return this.r=Math.max(0,this.r-e.r),this.g=Math.max(0,this.g-e.g),this.b=Math.max(0,this.b-e.b),this}multiply(e){return this.r*=e.r,this.g*=e.g,this.b*=e.b,this}multiplyScalar(e){return this.r*=e,this.g*=e,this.b*=e,this}lerp(e,t){return this.r+=(e.r-this.r)*t,this.g+=(e.g-this.g)*t,this.b+=(e.b-this.b)*t,this}lerpColors(e,t,n){return this.r=e.r+(t.r-e.r)*n,this.g=e.g+(t.g-e.g)*n,this.b=e.b+(t.b-e.b)*n,this}lerpHSL(e,t){this.getHSL(Sr),e.getHSL(cl);let n=$a(Sr.h,cl.h,t),i=$a(Sr.s,cl.s,t),s=$a(Sr.l,cl.l,t);return this.setHSL(n,i,s),this}setFromVector3(e){return this.r=e.x,this.g=e.y,this.b=e.z,this}applyMatrix3(e){let t=this.r,n=this.g,i=this.b,s=e.elements;return this.r=s[0]*t+s[3]*n+s[6]*i,this.g=s[1]*t+s[4]*n+s[7]*i,this.b=s[2]*t+s[5]*n+s[8]*i,this}equals(e){return e.r===this.r&&e.g===this.g&&e.b===this.b}fromArray(e,t=0){return this.r=e[t],this.g=e[t+1],this.b=e[t+2],this}toArray(e=[],t=0){return e[t]=this.r,e[t+1]=this.g,e[t+2]=this.b,e}fromBufferAttribute(e,t){return this.r=e.getX(t),this.g=e.getY(t),this.b=e.getZ(t),this}toJSON(){return this.getHex()}*[Symbol.iterator](){yield this.r,yield this.g,yield this.b}},In=new Ge;Ge.NAMES=nm;var so=class r{constructor(e,t=1,n=1e3){this.isFog=!0,this.name="",this.color=new Ge(e),this.near=t,this.far=n}clone(){return new r(this.color,this.near,this.far)}toJSON(){return{type:"Fog",name:this.name,color:this.color.getHex(),near:this.near,far:this.far}}},ao=class extends tn{constructor(){super(),this.isScene=!0,this.type="Scene",this.background=null,this.environment=null,this.fog=null,this.backgroundBlurriness=0,this.backgroundIntensity=1,this.backgroundRotation=new Yn,this.environmentIntensity=1,this.environmentRotation=new Yn,this.overrideMaterial=null,typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}copy(e,t){return super.copy(e,t),e.background!==null&&(this.background=e.background.clone()),e.environment!==null&&(this.environment=e.environment.clone()),e.fog!==null&&(this.fog=e.fog.clone()),this.backgroundBlurriness=e.backgroundBlurriness,this.backgroundIntensity=e.backgroundIntensity,this.backgroundRotation.copy(e.backgroundRotation),this.environmentIntensity=e.environmentIntensity,this.environmentRotation.copy(e.environmentRotation),e.overrideMaterial!==null&&(this.overrideMaterial=e.overrideMaterial.clone()),this.matrixAutoUpdate=e.matrixAutoUpdate,this}toJSON(e){let t=super.toJSON(e);return this.fog!==null&&(t.object.fog=this.fog.toJSON()),this.backgroundBlurriness>0&&(t.object.backgroundBlurriness=this.backgroundBlurriness),this.backgroundIntensity!==1&&(t.object.backgroundIntensity=this.backgroundIntensity),t.object.backgroundRotation=this.backgroundRotation.toArray(),this.environmentIntensity!==1&&(t.object.environmentIntensity=this.environmentIntensity),t.object.environmentRotation=this.environmentRotation.toArray(),t}},Ai=new L,hr=new L,Oh=new L,ur=new L,Gs=new L,Vs=new L,Vp=new L,Fh=new L,Bh=new L,zh=new L,kh=new Ht,Hh=new Ht,Gh=new Ht,fr=class r{constructor(e=new L,t=new L,n=new L){this.a=e,this.b=t,this.c=n}static getNormal(e,t,n,i){i.subVectors(n,t),Ai.subVectors(e,t),i.cross(Ai);let s=i.lengthSq();return s>0?i.multiplyScalar(1/Math.sqrt(s)):i.set(0,0,0)}static getBarycoord(e,t,n,i,s){Ai.subVectors(i,t),hr.subVectors(n,t),Oh.subVectors(e,t);let a=Ai.dot(Ai),o=Ai.dot(hr),c=Ai.dot(Oh),l=hr.dot(hr),d=hr.dot(Oh),p=a*l-o*o;if(p===0)return s.set(0,0,0),null;let _=1/p,v=(l*c-o*d)*_,y=(a*d-o*c)*_;return s.set(1-v-y,y,v)}static containsPoint(e,t,n,i){return this.getBarycoord(e,t,n,i,ur)!==null&&ur.x>=0&&ur.y>=0&&ur.x+ur.y<=1}static getInterpolation(e,t,n,i,s,a,o,c){return this.getBarycoord(e,t,n,i,ur)===null?(c.x=0,c.y=0,"z"in c&&(c.z=0),"w"in c&&(c.w=0),null):(c.setScalar(0),c.addScaledVector(s,ur.x),c.addScaledVector(a,ur.y),c.addScaledVector(o,ur.z),c)}static getInterpolatedAttribute(e,t,n,i,s,a){return kh.setScalar(0),Hh.setScalar(0),Gh.setScalar(0),kh.fromBufferAttribute(e,t),Hh.fromBufferAttribute(e,n),Gh.fromBufferAttribute(e,i),a.setScalar(0),a.addScaledVector(kh,s.x),a.addScaledVector(Hh,s.y),a.addScaledVector(Gh,s.z),a}static isFrontFacing(e,t,n,i){return Ai.subVectors(n,t),hr.subVectors(e,t),Ai.cross(hr).dot(i)<0}set(e,t,n){return this.a.copy(e),this.b.copy(t),this.c.copy(n),this}setFromPointsAndIndices(e,t,n,i){return this.a.copy(e[t]),this.b.copy(e[n]),this.c.copy(e[i]),this}setFromAttributeAndIndices(e,t,n,i){return this.a.fromBufferAttribute(e,t),this.b.fromBufferAttribute(e,n),this.c.fromBufferAttribute(e,i),this}clone(){return new this.constructor().copy(this)}copy(e){return this.a.copy(e.a),this.b.copy(e.b),this.c.copy(e.c),this}getArea(){return Ai.subVectors(this.c,this.b),hr.subVectors(this.a,this.b),.5*Ai.cross(hr).length()}getMidpoint(e){return e.addVectors(this.a,this.b).add(this.c).multiplyScalar(1/3)}getNormal(e){return r.getNormal(this.a,this.b,this.c,e)}getPlane(e){return e.setFromCoplanarPoints(this.a,this.b,this.c)}getBarycoord(e,t){return r.getBarycoord(e,this.a,this.b,this.c,t)}getInterpolation(e,t,n,i,s){return r.getInterpolation(e,this.a,this.b,this.c,t,n,i,s)}containsPoint(e){return r.containsPoint(e,this.a,this.b,this.c)}isFrontFacing(e){return r.isFrontFacing(this.a,this.b,this.c,e)}intersectsBox(e){return e.intersectsTriangle(this)}closestPointToPoint(e,t){let n=this.a,i=this.b,s=this.c,a,o;Gs.subVectors(i,n),Vs.subVectors(s,n),Fh.subVectors(e,n);let c=Gs.dot(Fh),l=Vs.dot(Fh);if(c<=0&&l<=0)return t.copy(n);Bh.subVectors(e,i);let d=Gs.dot(Bh),p=Vs.dot(Bh);if(d>=0&&p<=d)return t.copy(i);let _=c*p-d*l;if(_<=0&&c>=0&&d<=0)return a=c/(c-d),t.copy(n).addScaledVector(Gs,a);zh.subVectors(e,s);let v=Gs.dot(zh),y=Vs.dot(zh);if(y>=0&&v<=y)return t.copy(s);let x=v*l-c*y;if(x<=0&&l>=0&&y<=0)return o=l/(l-y),t.copy(n).addScaledVector(Vs,o);let h=d*y-v*p;if(h<=0&&p-d>=0&&v-y>=0)return Vp.subVectors(s,i),o=(p-d)/(p-d+(v-y)),t.copy(i).addScaledVector(Vp,o);let f=1/(h+x+_);return a=x*f,o=_*f,t.copy(n).addScaledVector(Gs,a).addScaledVector(Vs,o)}equals(e){return e.a.equals(this.a)&&e.b.equals(this.b)&&e.c.equals(this.c)}},Sn=class{constructor(e=new L(1/0,1/0,1/0),t=new L(-1/0,-1/0,-1/0)){this.isBox3=!0,this.min=e,this.max=t}set(e,t){return this.min.copy(e),this.max.copy(t),this}setFromArray(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t+=3)this.expandByPoint(Ci.fromArray(e,t));return this}setFromBufferAttribute(e){this.makeEmpty();for(let t=0,n=e.count;t<n;t++)this.expandByPoint(Ci.fromBufferAttribute(e,t));return this}setFromPoints(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t++)this.expandByPoint(e[t]);return this}setFromCenterAndSize(e,t){let n=Ci.copy(t).multiplyScalar(.5);return this.min.copy(e).sub(n),this.max.copy(e).add(n),this}setFromObject(e,t=!1){return this.makeEmpty(),this.expandByObject(e,t)}clone(){return new this.constructor().copy(this)}copy(e){return this.min.copy(e.min),this.max.copy(e.max),this}makeEmpty(){return this.min.x=this.min.y=this.min.z=1/0,this.max.x=this.max.y=this.max.z=-1/0,this}isEmpty(){return this.max.x<this.min.x||this.max.y<this.min.y||this.max.z<this.min.z}getCenter(e){return this.isEmpty()?e.set(0,0,0):e.addVectors(this.min,this.max).multiplyScalar(.5)}getSize(e){return this.isEmpty()?e.set(0,0,0):e.subVectors(this.max,this.min)}expandByPoint(e){return this.min.min(e),this.max.max(e),this}expandByVector(e){return this.min.sub(e),this.max.add(e),this}expandByScalar(e){return this.min.addScalar(-e),this.max.addScalar(e),this}expandByObject(e,t=!1){e.updateWorldMatrix(!1,!1);let n=e.geometry;if(n!==void 0){let s=n.getAttribute("position");if(t===!0&&s!==void 0&&e.isInstancedMesh!==!0)for(let a=0,o=s.count;a<o;a++)e.isMesh===!0?e.getVertexPosition(a,Ci):Ci.fromBufferAttribute(s,a),Ci.applyMatrix4(e.matrixWorld),this.expandByPoint(Ci);else e.boundingBox!==void 0?(e.boundingBox===null&&e.computeBoundingBox(),hl.copy(e.boundingBox)):(n.boundingBox===null&&n.computeBoundingBox(),hl.copy(n.boundingBox)),hl.applyMatrix4(e.matrixWorld),this.union(hl)}let i=e.children;for(let s=0,a=i.length;s<a;s++)this.expandByObject(i[s],t);return this}containsPoint(e){return e.x>=this.min.x&&e.x<=this.max.x&&e.y>=this.min.y&&e.y<=this.max.y&&e.z>=this.min.z&&e.z<=this.max.z}containsBox(e){return this.min.x<=e.min.x&&e.max.x<=this.max.x&&this.min.y<=e.min.y&&e.max.y<=this.max.y&&this.min.z<=e.min.z&&e.max.z<=this.max.z}getParameter(e,t){return t.set((e.x-this.min.x)/(this.max.x-this.min.x),(e.y-this.min.y)/(this.max.y-this.min.y),(e.z-this.min.z)/(this.max.z-this.min.z))}intersectsBox(e){return e.max.x>=this.min.x&&e.min.x<=this.max.x&&e.max.y>=this.min.y&&e.min.y<=this.max.y&&e.max.z>=this.min.z&&e.min.z<=this.max.z}intersectsSphere(e){return this.clampPoint(e.center,Ci),Ci.distanceToSquared(e.center)<=e.radius*e.radius}intersectsPlane(e){let t,n;return e.normal.x>0?(t=e.normal.x*this.min.x,n=e.normal.x*this.max.x):(t=e.normal.x*this.max.x,n=e.normal.x*this.min.x),e.normal.y>0?(t+=e.normal.y*this.min.y,n+=e.normal.y*this.max.y):(t+=e.normal.y*this.max.y,n+=e.normal.y*this.min.y),e.normal.z>0?(t+=e.normal.z*this.min.z,n+=e.normal.z*this.max.z):(t+=e.normal.z*this.max.z,n+=e.normal.z*this.min.z),t<=-e.constant&&n>=-e.constant}intersectsTriangle(e){if(this.isEmpty())return!1;this.getCenter(ja),ul.subVectors(this.max,ja),Ws.subVectors(e.a,ja),js.subVectors(e.b,ja),Xs.subVectors(e.c,ja),Er.subVectors(js,Ws),Tr.subVectors(Xs,js),Zr.subVectors(Ws,Xs);let t=[0,-Er.z,Er.y,0,-Tr.z,Tr.y,0,-Zr.z,Zr.y,Er.z,0,-Er.x,Tr.z,0,-Tr.x,Zr.z,0,-Zr.x,-Er.y,Er.x,0,-Tr.y,Tr.x,0,-Zr.y,Zr.x,0];return!!Vh(t,Ws,js,Xs,ul)&&(t=[1,0,0,0,1,0,0,0,1],!!Vh(t,Ws,js,Xs,ul)&&(dl.crossVectors(Er,Tr),t=[dl.x,dl.y,dl.z],Vh(t,Ws,js,Xs,ul)))}clampPoint(e,t){return t.copy(e).clamp(this.min,this.max)}distanceToPoint(e){return this.clampPoint(e,Ci).distanceTo(e)}getBoundingSphere(e){return this.isEmpty()?e.makeEmpty():(this.getCenter(e.center),e.radius=.5*this.getSize(Ci).length()),e}intersect(e){return this.min.max(e.min),this.max.min(e.max),this.isEmpty()&&this.makeEmpty(),this}union(e){return this.min.min(e.min),this.max.max(e.max),this}applyMatrix4(e){return this.isEmpty()||(dr[0].set(this.min.x,this.min.y,this.min.z).applyMatrix4(e),dr[1].set(this.min.x,this.min.y,this.max.z).applyMatrix4(e),dr[2].set(this.min.x,this.max.y,this.min.z).applyMatrix4(e),dr[3].set(this.min.x,this.max.y,this.max.z).applyMatrix4(e),dr[4].set(this.max.x,this.min.y,this.min.z).applyMatrix4(e),dr[5].set(this.max.x,this.min.y,this.max.z).applyMatrix4(e),dr[6].set(this.max.x,this.max.y,this.min.z).applyMatrix4(e),dr[7].set(this.max.x,this.max.y,this.max.z).applyMatrix4(e),this.setFromPoints(dr)),this}translate(e){return this.min.add(e),this.max.add(e),this}equals(e){return e.min.equals(this.min)&&e.max.equals(this.max)}toJSON(){return{min:this.min.toArray(),max:this.max.toArray()}}fromJSON(e){return this.min.fromArray(e.min),this.max.fromArray(e.max),this}},dr=[new L,new L,new L,new L,new L,new L,new L,new L],Ci=new L,hl=new Sn,Ws=new L,js=new L,Xs=new L,Er=new L,Tr=new L,Zr=new L,ja=new L,ul=new L,dl=new L,Jr=new L;function Vh(r,e,t,n,i){for(let s=0,a=r.length-3;s<=a;s+=3){Jr.fromArray(r,s);let o=i.x*Math.abs(Jr.x)+i.y*Math.abs(Jr.y)+i.z*Math.abs(Jr.z),c=e.dot(Jr),l=t.dot(Jr),d=n.dot(Jr);if(Math.max(-Math.max(c,l,d),Math.min(c,l,d))>o)return!1}return!0}var ev=P0();function P0(){let r=new ArrayBuffer(4),e=new Float32Array(r),t=new Uint32Array(r),n=new Uint32Array(512),i=new Uint32Array(512);for(let c=0;c<256;++c){let l=c-127;l<-27?(n[c]=0,n[256|c]=32768,i[c]=24,i[256|c]=24):l<-14?(n[c]=1024>>-l-14,n[256|c]=1024>>-l-14|32768,i[c]=-l-1,i[256|c]=-l-1):l<=15?(n[c]=l+15<<10,n[256|c]=l+15<<10|32768,i[c]=13,i[256|c]=13):l<128?(n[c]=31744,n[256|c]=64512,i[c]=24,i[256|c]=24):(n[c]=31744,n[256|c]=64512,i[c]=13,i[256|c]=13)}let s=new Uint32Array(2048),a=new Uint32Array(64),o=new Uint32Array(64);for(let c=1;c<1024;++c){let l=c<<13,d=0;for(;!(8388608&l);)l<<=1,d-=8388608;l&=-8388609,d+=947912704,s[c]=l|d}for(let c=1024;c<2048;++c)s[c]=939524096+(c-1024<<13);for(let c=1;c<31;++c)a[c]=c<<23;a[31]=1199570944,a[32]=2147483648;for(let c=33;c<63;++c)a[c]=2147483648+(c-32<<23);a[63]=3347054592;for(let c=1;c<64;++c)c!==32&&(o[c]=1024);return{floatView:e,uint32View:t,baseTable:n,shiftTable:i,mantissaTable:s,exponentTable:a,offsetTable:o}}var an=new L,pl=new Re,I0=0,Mn=class{constructor(e,t,n=!1){if(Array.isArray(e))throw new TypeError("THREE.BufferAttribute: array should be a Typed Array.");this.isBufferAttribute=!0,Object.defineProperty(this,"id",{value:I0++}),this.name="",this.array=e,this.itemSize=t,this.count=e!==void 0?e.length/t:0,this.normalized=n,this.usage=lu,this.updateRanges=[],this.gpuType=_i,this.version=0}onUploadCallback(){}set needsUpdate(e){e===!0&&this.version++}setUsage(e){return this.usage=e,this}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}copy(e){return this.name=e.name,this.array=new e.array.constructor(e.array),this.itemSize=e.itemSize,this.count=e.count,this.normalized=e.normalized,this.usage=e.usage,this.gpuType=e.gpuType,this}copyAt(e,t,n){e*=this.itemSize,n*=t.itemSize;for(let i=0,s=this.itemSize;i<s;i++)this.array[e+i]=t.array[n+i];return this}copyArray(e){return this.array.set(e),this}applyMatrix3(e){if(this.itemSize===2)for(let t=0,n=this.count;t<n;t++)pl.fromBufferAttribute(this,t),pl.applyMatrix3(e),this.setXY(t,pl.x,pl.y);else if(this.itemSize===3)for(let t=0,n=this.count;t<n;t++)an.fromBufferAttribute(this,t),an.applyMatrix3(e),this.setXYZ(t,an.x,an.y,an.z);return this}applyMatrix4(e){for(let t=0,n=this.count;t<n;t++)an.fromBufferAttribute(this,t),an.applyMatrix4(e),this.setXYZ(t,an.x,an.y,an.z);return this}applyNormalMatrix(e){for(let t=0,n=this.count;t<n;t++)an.fromBufferAttribute(this,t),an.applyNormalMatrix(e),this.setXYZ(t,an.x,an.y,an.z);return this}transformDirection(e){for(let t=0,n=this.count;t<n;t++)an.fromBufferAttribute(this,t),an.transformDirection(e),this.setXYZ(t,an.x,an.y,an.z);return this}set(e,t=0){return this.array.set(e,t),this}getComponent(e,t){let n=this.array[e*this.itemSize+t];return this.normalized&&(n=Ks(n,this.array)),n}setComponent(e,t,n){return this.normalized&&(n=zn(n,this.array)),this.array[e*this.itemSize+t]=n,this}getX(e){let t=this.array[e*this.itemSize];return this.normalized&&(t=Ks(t,this.array)),t}setX(e,t){return this.normalized&&(t=zn(t,this.array)),this.array[e*this.itemSize]=t,this}getY(e){let t=this.array[e*this.itemSize+1];return this.normalized&&(t=Ks(t,this.array)),t}setY(e,t){return this.normalized&&(t=zn(t,this.array)),this.array[e*this.itemSize+1]=t,this}getZ(e){let t=this.array[e*this.itemSize+2];return this.normalized&&(t=Ks(t,this.array)),t}setZ(e,t){return this.normalized&&(t=zn(t,this.array)),this.array[e*this.itemSize+2]=t,this}getW(e){let t=this.array[e*this.itemSize+3];return this.normalized&&(t=Ks(t,this.array)),t}setW(e,t){return this.normalized&&(t=zn(t,this.array)),this.array[e*this.itemSize+3]=t,this}setXY(e,t,n){return e*=this.itemSize,this.normalized&&(t=zn(t,this.array),n=zn(n,this.array)),this.array[e+0]=t,this.array[e+1]=n,this}setXYZ(e,t,n,i){return e*=this.itemSize,this.normalized&&(t=zn(t,this.array),n=zn(n,this.array),i=zn(i,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this}setXYZW(e,t,n,i,s){return e*=this.itemSize,this.normalized&&(t=zn(t,this.array),n=zn(n,this.array),i=zn(i,this.array),s=zn(s,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this.array[e+3]=s,this}onUpload(e){return this.onUploadCallback=e,this}clone(){return new this.constructor(this.array,this.itemSize).copy(this)}toJSON(){let e={itemSize:this.itemSize,type:this.array.constructor.name,array:Array.from(this.array),normalized:this.normalized};return this.name!==""&&(e.name=this.name),this.usage!==lu&&(e.usage=this.usage),e}};var oo=class extends Mn{constructor(e,t,n){super(new Uint16Array(e),t,n)}};var lo=class extends Mn{constructor(e,t,n){super(new Uint32Array(e),t,n)}};var tt=class extends Mn{constructor(e,t,n){super(new Float32Array(e),t,n)}},L0=new Sn,Xa=new L,Wh=new L,vi=class{constructor(e=new L,t=-1){this.isSphere=!0,this.center=e,this.radius=t}set(e,t){return this.center.copy(e),this.radius=t,this}setFromPoints(e,t){let n=this.center;t!==void 0?n.copy(t):L0.setFromPoints(e).getCenter(n);let i=0;for(let s=0,a=e.length;s<a;s++)i=Math.max(i,n.distanceToSquared(e[s]));return this.radius=Math.sqrt(i),this}copy(e){return this.center.copy(e.center),this.radius=e.radius,this}isEmpty(){return this.radius<0}makeEmpty(){return this.center.set(0,0,0),this.radius=-1,this}containsPoint(e){return e.distanceToSquared(this.center)<=this.radius*this.radius}distanceToPoint(e){return e.distanceTo(this.center)-this.radius}intersectsSphere(e){let t=this.radius+e.radius;return e.center.distanceToSquared(this.center)<=t*t}intersectsBox(e){return e.intersectsSphere(this)}intersectsPlane(e){return Math.abs(e.distanceToPoint(this.center))<=this.radius}clampPoint(e,t){let n=this.center.distanceToSquared(e);return t.copy(e),n>this.radius*this.radius&&(t.sub(this.center).normalize(),t.multiplyScalar(this.radius).add(this.center)),t}getBoundingBox(e){return this.isEmpty()?(e.makeEmpty(),e):(e.set(this.center,this.center),e.expandByScalar(this.radius),e)}applyMatrix4(e){return this.center.applyMatrix4(e),this.radius=this.radius*e.getMaxScaleOnAxis(),this}translate(e){return this.center.add(e),this}expandByPoint(e){if(this.isEmpty())return this.center.copy(e),this.radius=0,this;Xa.subVectors(e,this.center);let t=Xa.lengthSq();if(t>this.radius*this.radius){let n=Math.sqrt(t),i=.5*(n-this.radius);this.center.addScaledVector(Xa,i/n),this.radius+=i}return this}union(e){return e.isEmpty()?this:this.isEmpty()?(this.copy(e),this):(this.center.equals(e.center)===!0?this.radius=Math.max(this.radius,e.radius):(Wh.subVectors(e.center,this.center).setLength(e.radius),this.expandByPoint(Xa.copy(e.center).add(Wh)),this.expandByPoint(Xa.copy(e.center).sub(Wh))),this)}equals(e){return e.center.equals(this.center)&&e.radius===this.radius}clone(){return new this.constructor().copy(this)}toJSON(){return{radius:this.radius,center:this.center.toArray()}}fromJSON(e){return this.radius=e.radius,this.center.fromArray(e.center),this}},D0=0,mi=new ot,jh=new tn,qs=new L,ti=new Sn,qa=new Sn,_n=new L,Tt=class r extends Gi{constructor(){super(),this.isBufferGeometry=!0,Object.defineProperty(this,"id",{value:D0++}),this.uuid=fs(),this.name="",this.type="BufferGeometry",this.index=null,this.indirect=null,this.indirectOffset=0,this.attributes={},this.morphAttributes={},this.morphTargetsRelative=!1,this.groups=[],this.boundingBox=null,this.boundingSphere=null,this.drawRange={start:0,count:1/0},this.userData={}}getIndex(){return this.index}setIndex(e){return Array.isArray(e)?this.index=new(function(t){for(let n=t.length-1;n>=0;--n)if(t[n]>=65535)return!0;return!1}(e)?lo:oo)(e,1):this.index=e,this}setIndirect(e,t=0){return this.indirect=e,this.indirectOffset=t,this}getIndirect(){return this.indirect}getAttribute(e){return this.attributes[e]}setAttribute(e,t){return this.attributes[e]=t,this}deleteAttribute(e){return delete this.attributes[e],this}hasAttribute(e){return this.attributes[e]!==void 0}addGroup(e,t,n=0){this.groups.push({start:e,count:t,materialIndex:n})}clearGroups(){this.groups=[]}setDrawRange(e,t){this.drawRange.start=e,this.drawRange.count=t}applyMatrix4(e){let t=this.attributes.position;t!==void 0&&(t.applyMatrix4(e),t.needsUpdate=!0);let n=this.attributes.normal;if(n!==void 0){let s=new gt().getNormalMatrix(e);n.applyNormalMatrix(s),n.needsUpdate=!0}let i=this.attributes.tangent;return i!==void 0&&(i.transformDirection(e),i.needsUpdate=!0),this.boundingBox!==null&&this.computeBoundingBox(),this.boundingSphere!==null&&this.computeBoundingSphere(),this}applyQuaternion(e){return mi.makeRotationFromQuaternion(e),this.applyMatrix4(mi),this}rotateX(e){return mi.makeRotationX(e),this.applyMatrix4(mi),this}rotateY(e){return mi.makeRotationY(e),this.applyMatrix4(mi),this}rotateZ(e){return mi.makeRotationZ(e),this.applyMatrix4(mi),this}translate(e,t,n){return mi.makeTranslation(e,t,n),this.applyMatrix4(mi),this}scale(e,t,n){return mi.makeScale(e,t,n),this.applyMatrix4(mi),this}lookAt(e){return jh.lookAt(e),jh.updateMatrix(),this.applyMatrix4(jh.matrix),this}center(){return this.computeBoundingBox(),this.boundingBox.getCenter(qs).negate(),this.translate(qs.x,qs.y,qs.z),this}setFromPoints(e){let t=this.getAttribute("position");if(t===void 0){let n=[];for(let i=0,s=e.length;i<s;i++){let a=e[i];n.push(a.x,a.y,a.z||0)}this.setAttribute("position",new tt(n,3))}else{let n=Math.min(e.length,t.count);for(let i=0;i<n;i++){let s=e[i];t.setXYZ(i,s.x,s.y,s.z||0)}e.length>t.count&&ct("BufferGeometry: Buffer size too small for points data. Use .dispose() and create a new geometry."),t.needsUpdate=!0}return this}computeBoundingBox(){this.boundingBox===null&&(this.boundingBox=new Sn);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return ut("BufferGeometry.computeBoundingBox(): GLBufferAttribute requires a manual bounding box.",this),void this.boundingBox.set(new L(-1/0,-1/0,-1/0),new L(1/0,1/0,1/0));if(e!==void 0){if(this.boundingBox.setFromBufferAttribute(e),t)for(let n=0,i=t.length;n<i;n++){let s=t[n];ti.setFromBufferAttribute(s),this.morphTargetsRelative?(_n.addVectors(this.boundingBox.min,ti.min),this.boundingBox.expandByPoint(_n),_n.addVectors(this.boundingBox.max,ti.max),this.boundingBox.expandByPoint(_n)):(this.boundingBox.expandByPoint(ti.min),this.boundingBox.expandByPoint(ti.max))}}else this.boundingBox.makeEmpty();(isNaN(this.boundingBox.min.x)||isNaN(this.boundingBox.min.y)||isNaN(this.boundingBox.min.z))&&ut('BufferGeometry.computeBoundingBox(): Computed min/max have NaN values. The "position" attribute is likely to have NaN values.',this)}computeBoundingSphere(){this.boundingSphere===null&&(this.boundingSphere=new vi);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return ut("BufferGeometry.computeBoundingSphere(): GLBufferAttribute requires a manual bounding sphere.",this),void this.boundingSphere.set(new L,1/0);if(e){let n=this.boundingSphere.center;if(ti.setFromBufferAttribute(e),t)for(let s=0,a=t.length;s<a;s++){let o=t[s];qa.setFromBufferAttribute(o),this.morphTargetsRelative?(_n.addVectors(ti.min,qa.min),ti.expandByPoint(_n),_n.addVectors(ti.max,qa.max),ti.expandByPoint(_n)):(ti.expandByPoint(qa.min),ti.expandByPoint(qa.max))}ti.getCenter(n);let i=0;for(let s=0,a=e.count;s<a;s++)_n.fromBufferAttribute(e,s),i=Math.max(i,n.distanceToSquared(_n));if(t)for(let s=0,a=t.length;s<a;s++){let o=t[s],c=this.morphTargetsRelative;for(let l=0,d=o.count;l<d;l++)_n.fromBufferAttribute(o,l),c&&(qs.fromBufferAttribute(e,l),_n.add(qs)),i=Math.max(i,n.distanceToSquared(_n))}this.boundingSphere.radius=Math.sqrt(i),isNaN(this.boundingSphere.radius)&&ut('BufferGeometry.computeBoundingSphere(): Computed radius is NaN. The "position" attribute is likely to have NaN values.',this)}}computeTangents(){let e=this.index,t=this.attributes;if(e===null||t.position===void 0||t.normal===void 0||t.uv===void 0)return void ut("BufferGeometry: .computeTangents() failed. Missing required attributes (index, position, normal or uv)");let n=t.position,i=t.normal,s=t.uv;this.hasAttribute("tangent")===!1&&this.setAttribute("tangent",new Mn(new Float32Array(4*n.count),4));let a=this.getAttribute("tangent"),o=[],c=[];for(let q=0;q<n.count;q++)o[q]=new L,c[q]=new L;let l=new L,d=new L,p=new L,_=new Re,v=new Re,y=new Re,x=new L,h=new L;function f(q,F,ie){l.fromBufferAttribute(n,q),d.fromBufferAttribute(n,F),p.fromBufferAttribute(n,ie),_.fromBufferAttribute(s,q),v.fromBufferAttribute(s,F),y.fromBufferAttribute(s,ie),d.sub(l),p.sub(l),v.sub(_),y.sub(_);let oe=1/(v.x*y.y-y.x*v.y);isFinite(oe)&&(x.copy(d).multiplyScalar(y.y).addScaledVector(p,-v.y).multiplyScalar(oe),h.copy(p).multiplyScalar(v.x).addScaledVector(d,-y.x).multiplyScalar(oe),o[q].add(x),o[F].add(x),o[ie].add(x),c[q].add(h),c[F].add(h),c[ie].add(h))}let g=this.groups;g.length===0&&(g=[{start:0,count:e.count}]);for(let q=0,F=g.length;q<F;++q){let ie=g[q],oe=ie.start;for(let ae=oe,se=oe+ie.count;ae<se;ae+=3)f(e.getX(ae+0),e.getX(ae+1),e.getX(ae+2))}let S=new L,w=new L,C=new L,P=new L;function H(q){C.fromBufferAttribute(i,q),P.copy(C);let F=o[q];S.copy(F),S.sub(C.multiplyScalar(C.dot(F))).normalize(),w.crossVectors(P,F);let ie=w.dot(c[q])<0?-1:1;a.setXYZW(q,S.x,S.y,S.z,ie)}for(let q=0,F=g.length;q<F;++q){let ie=g[q],oe=ie.start;for(let ae=oe,se=oe+ie.count;ae<se;ae+=3)H(e.getX(ae+0)),H(e.getX(ae+1)),H(e.getX(ae+2))}}computeVertexNormals(){let e=this.index,t=this.getAttribute("position");if(t!==void 0){let n=this.getAttribute("normal");if(n===void 0)n=new Mn(new Float32Array(3*t.count),3),this.setAttribute("normal",n);else for(let _=0,v=n.count;_<v;_++)n.setXYZ(_,0,0,0);let i=new L,s=new L,a=new L,o=new L,c=new L,l=new L,d=new L,p=new L;if(e)for(let _=0,v=e.count;_<v;_+=3){let y=e.getX(_+0),x=e.getX(_+1),h=e.getX(_+2);i.fromBufferAttribute(t,y),s.fromBufferAttribute(t,x),a.fromBufferAttribute(t,h),d.subVectors(a,s),p.subVectors(i,s),d.cross(p),o.fromBufferAttribute(n,y),c.fromBufferAttribute(n,x),l.fromBufferAttribute(n,h),o.add(d),c.add(d),l.add(d),n.setXYZ(y,o.x,o.y,o.z),n.setXYZ(x,c.x,c.y,c.z),n.setXYZ(h,l.x,l.y,l.z)}else for(let _=0,v=t.count;_<v;_+=3)i.fromBufferAttribute(t,_+0),s.fromBufferAttribute(t,_+1),a.fromBufferAttribute(t,_+2),d.subVectors(a,s),p.subVectors(i,s),d.cross(p),n.setXYZ(_+0,d.x,d.y,d.z),n.setXYZ(_+1,d.x,d.y,d.z),n.setXYZ(_+2,d.x,d.y,d.z);this.normalizeNormals(),n.needsUpdate=!0}}normalizeNormals(){let e=this.attributes.normal;for(let t=0,n=e.count;t<n;t++)_n.fromBufferAttribute(e,t),_n.normalize(),e.setXYZ(t,_n.x,_n.y,_n.z)}toNonIndexed(){function e(o,c){let l=o.array,d=o.itemSize,p=o.normalized,_=new l.constructor(c.length*d),v=0,y=0;for(let x=0,h=c.length;x<h;x++){v=o.isInterleavedBufferAttribute?c[x]*o.data.stride+o.offset:c[x]*d;for(let f=0;f<d;f++)_[y++]=l[v++]}return new Mn(_,d,p)}if(this.index===null)return ct("BufferGeometry.toNonIndexed(): BufferGeometry is already non-indexed."),this;let t=new r,n=this.index.array,i=this.attributes;for(let o in i){let c=e(i[o],n);t.setAttribute(o,c)}let s=this.morphAttributes;for(let o in s){let c=[],l=s[o];for(let d=0,p=l.length;d<p;d++){let _=e(l[d],n);c.push(_)}t.morphAttributes[o]=c}t.morphTargetsRelative=this.morphTargetsRelative;let a=this.groups;for(let o=0,c=a.length;o<c;o++){let l=a[o];t.addGroup(l.start,l.count,l.materialIndex)}return t}toJSON(){let e={metadata:{version:4.7,type:"BufferGeometry",generator:"BufferGeometry.toJSON"}};if(e.uuid=this.uuid,e.type=this.type,this.name!==""&&(e.name=this.name),Object.keys(this.userData).length>0&&(e.userData=this.userData),this.parameters!==void 0){let c=this.parameters;for(let l in c)c[l]!==void 0&&(e[l]=c[l]);return e}e.data={attributes:{}};let t=this.index;t!==null&&(e.data.index={type:t.array.constructor.name,array:Array.prototype.slice.call(t.array)});let n=this.attributes;for(let c in n){let l=n[c];e.data.attributes[c]=l.toJSON(e.data)}let i={},s=!1;for(let c in this.morphAttributes){let l=this.morphAttributes[c],d=[];for(let p=0,_=l.length;p<_;p++){let v=l[p];d.push(v.toJSON(e.data))}d.length>0&&(i[c]=d,s=!0)}s&&(e.data.morphAttributes=i,e.data.morphTargetsRelative=this.morphTargetsRelative);let a=this.groups;a.length>0&&(e.data.groups=JSON.parse(JSON.stringify(a)));let o=this.boundingSphere;return o!==null&&(e.data.boundingSphere=o.toJSON()),e}clone(){return new this.constructor().copy(this)}copy(e){this.index=null,this.attributes={},this.morphAttributes={},this.groups=[],this.boundingBox=null,this.boundingSphere=null;let t={};this.name=e.name;let n=e.index;n!==null&&this.setIndex(n.clone());let i=e.attributes;for(let l in i){let d=i[l];this.setAttribute(l,d.clone(t))}let s=e.morphAttributes;for(let l in s){let d=[],p=s[l];for(let _=0,v=p.length;_<v;_++)d.push(p[_].clone(t));this.morphAttributes[l]=d}this.morphTargetsRelative=e.morphTargetsRelative;let a=e.groups;for(let l=0,d=a.length;l<d;l++){let p=a[l];this.addGroup(p.start,p.count,p.materialIndex)}let o=e.boundingBox;o!==null&&(this.boundingBox=o.clone());let c=e.boundingSphere;return c!==null&&(this.boundingSphere=c.clone()),this.drawRange.start=e.drawRange.start,this.drawRange.count=e.drawRange.count,this.userData=e.userData,this}dispose(){this.dispatchEvent({type:"dispose"})}};var tv=new L;var U0=0,Ri=class extends Gi{constructor(){super(),this.isMaterial=!0,Object.defineProperty(this,"id",{value:U0++}),this.uuid=fs(),this.name="",this.type="Material",this.blending=1,this.side=0,this.vertexColors=!1,this.opacity=1,this.transparent=!1,this.alphaHash=!1,this.blendSrc=204,this.blendDst=205,this.blendEquation=100,this.blendSrcAlpha=null,this.blendDstAlpha=null,this.blendEquationAlpha=null,this.blendColor=new Ge(0,0,0),this.blendAlpha=0,this.depthFunc=3,this.depthTest=!0,this.depthWrite=!0,this.stencilWriteMask=255,this.stencilFunc=519,this.stencilRef=0,this.stencilFuncMask=255,this.stencilFail=Qr,this.stencilZFail=Qr,this.stencilZPass=Qr,this.stencilWrite=!1,this.clippingPlanes=null,this.clipIntersection=!1,this.clipShadows=!1,this.shadowSide=null,this.colorWrite=!0,this.precision=null,this.polygonOffset=!1,this.polygonOffsetFactor=0,this.polygonOffsetUnits=0,this.dithering=!1,this.alphaToCoverage=!1,this.premultipliedAlpha=!1,this.forceSinglePass=!1,this.allowOverride=!0,this.visible=!0,this.toneMapped=!0,this.userData={},this.version=0,this._alphaTest=0}get alphaTest(){return this._alphaTest}set alphaTest(e){this._alphaTest>0!=e>0&&this.version++,this._alphaTest=e}onBeforeRender(){}onBeforeCompile(){}customProgramCacheKey(){return this.onBeforeCompile.toString()}setValues(e){if(e!==void 0)for(let t in e){let n=e[t];if(n===void 0){ct(`Material: parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&i.isColor?i.set(n):i&&i.isVector3&&n&&n.isVector3?i.copy(n):this[t]=n:ct(`Material: '${t}' is not a property of THREE.${this.type}.`)}}toJSON(e){let t=e===void 0||typeof e=="string";t&&(e={textures:{},images:{}});let n={metadata:{version:4.7,type:"Material",generator:"Material.toJSON"}};function i(s){let a=[];for(let o in s){let c=s[o];delete c.metadata,a.push(c)}return a}if(n.uuid=this.uuid,n.type=this.type,this.name!==""&&(n.name=this.name),this.color&&this.color.isColor&&(n.color=this.color.getHex()),this.roughness!==void 0&&(n.roughness=this.roughness),this.metalness!==void 0&&(n.metalness=this.metalness),this.sheen!==void 0&&(n.sheen=this.sheen),this.sheenColor&&this.sheenColor.isColor&&(n.sheenColor=this.sheenColor.getHex()),this.sheenRoughness!==void 0&&(n.sheenRoughness=this.sheenRoughness),this.emissive&&this.emissive.isColor&&(n.emissive=this.emissive.getHex()),this.emissiveIntensity!==void 0&&this.emissiveIntensity!==1&&(n.emissiveIntensity=this.emissiveIntensity),this.specular&&this.specular.isColor&&(n.specular=this.specular.getHex()),this.specularIntensity!==void 0&&(n.specularIntensity=this.specularIntensity),this.specularColor&&this.specularColor.isColor&&(n.specularColor=this.specularColor.getHex()),this.shininess!==void 0&&(n.shininess=this.shininess),this.clearcoat!==void 0&&(n.clearcoat=this.clearcoat),this.clearcoatRoughness!==void 0&&(n.clearcoatRoughness=this.clearcoatRoughness),this.clearcoatMap&&this.clearcoatMap.isTexture&&(n.clearcoatMap=this.clearcoatMap.toJSON(e).uuid),this.clearcoatRoughnessMap&&this.clearcoatRoughnessMap.isTexture&&(n.clearcoatRoughnessMap=this.clearcoatRoughnessMap.toJSON(e).uuid),this.clearcoatNormalMap&&this.clearcoatNormalMap.isTexture&&(n.clearcoatNormalMap=this.clearcoatNormalMap.toJSON(e).uuid,n.clearcoatNormalScale=this.clearcoatNormalScale.toArray()),this.sheenColorMap&&this.sheenColorMap.isTexture&&(n.sheenColorMap=this.sheenColorMap.toJSON(e).uuid),this.sheenRoughnessMap&&this.sheenRoughnessMap.isTexture&&(n.sheenRoughnessMap=this.sheenRoughnessMap.toJSON(e).uuid),this.dispersion!==void 0&&(n.dispersion=this.dispersion),this.iridescence!==void 0&&(n.iridescence=this.iridescence),this.iridescenceIOR!==void 0&&(n.iridescenceIOR=this.iridescenceIOR),this.iridescenceThicknessRange!==void 0&&(n.iridescenceThicknessRange=this.iridescenceThicknessRange),this.iridescenceMap&&this.iridescenceMap.isTexture&&(n.iridescenceMap=this.iridescenceMap.toJSON(e).uuid),this.iridescenceThicknessMap&&this.iridescenceThicknessMap.isTexture&&(n.iridescenceThicknessMap=this.iridescenceThicknessMap.toJSON(e).uuid),this.anisotropy!==void 0&&(n.anisotropy=this.anisotropy),this.anisotropyRotation!==void 0&&(n.anisotropyRotation=this.anisotropyRotation),this.anisotropyMap&&this.anisotropyMap.isTexture&&(n.anisotropyMap=this.anisotropyMap.toJSON(e).uuid),this.map&&this.map.isTexture&&(n.map=this.map.toJSON(e).uuid),this.matcap&&this.matcap.isTexture&&(n.matcap=this.matcap.toJSON(e).uuid),this.alphaMap&&this.alphaMap.isTexture&&(n.alphaMap=this.alphaMap.toJSON(e).uuid),this.lightMap&&this.lightMap.isTexture&&(n.lightMap=this.lightMap.toJSON(e).uuid,n.lightMapIntensity=this.lightMapIntensity),this.aoMap&&this.aoMap.isTexture&&(n.aoMap=this.aoMap.toJSON(e).uuid,n.aoMapIntensity=this.aoMapIntensity),this.bumpMap&&this.bumpMap.isTexture&&(n.bumpMap=this.bumpMap.toJSON(e).uuid,n.bumpScale=this.bumpScale),this.normalMap&&this.normalMap.isTexture&&(n.normalMap=this.normalMap.toJSON(e).uuid,n.normalMapType=this.normalMapType,n.normalScale=this.normalScale.toArray()),this.displacementMap&&this.displacementMap.isTexture&&(n.displacementMap=this.displacementMap.toJSON(e).uuid,n.displacementScale=this.displacementScale,n.displacementBias=this.displacementBias),this.roughnessMap&&this.roughnessMap.isTexture&&(n.roughnessMap=this.roughnessMap.toJSON(e).uuid),this.metalnessMap&&this.metalnessMap.isTexture&&(n.metalnessMap=this.metalnessMap.toJSON(e).uuid),this.emissiveMap&&this.emissiveMap.isTexture&&(n.emissiveMap=this.emissiveMap.toJSON(e).uuid),this.specularMap&&this.specularMap.isTexture&&(n.specularMap=this.specularMap.toJSON(e).uuid),this.specularIntensityMap&&this.specularIntensityMap.isTexture&&(n.specularIntensityMap=this.specularIntensityMap.toJSON(e).uuid),this.specularColorMap&&this.specularColorMap.isTexture&&(n.specularColorMap=this.specularColorMap.toJSON(e).uuid),this.envMap&&this.envMap.isTexture&&(n.envMap=this.envMap.toJSON(e).uuid,this.combine!==void 0&&(n.combine=this.combine)),this.envMapRotation!==void 0&&(n.envMapRotation=this.envMapRotation.toArray()),this.envMapIntensity!==void 0&&(n.envMapIntensity=this.envMapIntensity),this.reflectivity!==void 0&&(n.reflectivity=this.reflectivity),this.refractionRatio!==void 0&&(n.refractionRatio=this.refractionRatio),this.gradientMap&&this.gradientMap.isTexture&&(n.gradientMap=this.gradientMap.toJSON(e).uuid),this.transmission!==void 0&&(n.transmission=this.transmission),this.transmissionMap&&this.transmissionMap.isTexture&&(n.transmissionMap=this.transmissionMap.toJSON(e).uuid),this.thickness!==void 0&&(n.thickness=this.thickness),this.thicknessMap&&this.thicknessMap.isTexture&&(n.thicknessMap=this.thicknessMap.toJSON(e).uuid),this.attenuationDistance!==void 0&&this.attenuationDistance!==1/0&&(n.attenuationDistance=this.attenuationDistance),this.attenuationColor!==void 0&&(n.attenuationColor=this.attenuationColor.getHex()),this.size!==void 0&&(n.size=this.size),this.shadowSide!==null&&(n.shadowSide=this.shadowSide),this.sizeAttenuation!==void 0&&(n.sizeAttenuation=this.sizeAttenuation),this.blending!==1&&(n.blending=this.blending),this.side!==0&&(n.side=this.side),this.vertexColors===!0&&(n.vertexColors=!0),this.opacity<1&&(n.opacity=this.opacity),this.transparent===!0&&(n.transparent=!0),this.blendSrc!==204&&(n.blendSrc=this.blendSrc),this.blendDst!==205&&(n.blendDst=this.blendDst),this.blendEquation!==100&&(n.blendEquation=this.blendEquation),this.blendSrcAlpha!==null&&(n.blendSrcAlpha=this.blendSrcAlpha),this.blendDstAlpha!==null&&(n.blendDstAlpha=this.blendDstAlpha),this.blendEquationAlpha!==null&&(n.blendEquationAlpha=this.blendEquationAlpha),this.blendColor&&this.blendColor.isColor&&(n.blendColor=this.blendColor.getHex()),this.blendAlpha!==0&&(n.blendAlpha=this.blendAlpha),this.depthFunc!==3&&(n.depthFunc=this.depthFunc),this.depthTest===!1&&(n.depthTest=this.depthTest),this.depthWrite===!1&&(n.depthWrite=this.depthWrite),this.colorWrite===!1&&(n.colorWrite=this.colorWrite),this.stencilWriteMask!==255&&(n.stencilWriteMask=this.stencilWriteMask),this.stencilFunc!==519&&(n.stencilFunc=this.stencilFunc),this.stencilRef!==0&&(n.stencilRef=this.stencilRef),this.stencilFuncMask!==255&&(n.stencilFuncMask=this.stencilFuncMask),this.stencilFail!==Qr&&(n.stencilFail=this.stencilFail),this.stencilZFail!==Qr&&(n.stencilZFail=this.stencilZFail),this.stencilZPass!==Qr&&(n.stencilZPass=this.stencilZPass),this.stencilWrite===!0&&(n.stencilWrite=this.stencilWrite),this.rotation!==void 0&&this.rotation!==0&&(n.rotation=this.rotation),this.polygonOffset===!0&&(n.polygonOffset=!0),this.polygonOffsetFactor!==0&&(n.polygonOffsetFactor=this.polygonOffsetFactor),this.polygonOffsetUnits!==0&&(n.polygonOffsetUnits=this.polygonOffsetUnits),this.linewidth!==void 0&&this.linewidth!==1&&(n.linewidth=this.linewidth),this.dashSize!==void 0&&(n.dashSize=this.dashSize),this.gapSize!==void 0&&(n.gapSize=this.gapSize),this.scale!==void 0&&(n.scale=this.scale),this.dithering===!0&&(n.dithering=!0),this.alphaTest>0&&(n.alphaTest=this.alphaTest),this.alphaHash===!0&&(n.alphaHash=!0),this.alphaToCoverage===!0&&(n.alphaToCoverage=!0),this.premultipliedAlpha===!0&&(n.premultipliedAlpha=!0),this.forceSinglePass===!0&&(n.forceSinglePass=!0),this.allowOverride===!1&&(n.allowOverride=!1),this.wireframe===!0&&(n.wireframe=!0),this.wireframeLinewidth>1&&(n.wireframeLinewidth=this.wireframeLinewidth),this.wireframeLinecap!=="round"&&(n.wireframeLinecap=this.wireframeLinecap),this.wireframeLinejoin!=="round"&&(n.wireframeLinejoin=this.wireframeLinejoin),this.flatShading===!0&&(n.flatShading=!0),this.visible===!1&&(n.visible=!1),this.toneMapped===!1&&(n.toneMapped=!1),this.fog===!1&&(n.fog=!1),Object.keys(this.userData).length>0&&(n.userData=this.userData),t){let s=i(e.textures),a=i(e.images);s.length>0&&(n.textures=s),a.length>0&&(n.images=a)}return n}clone(){return new this.constructor().copy(this)}copy(e){this.name=e.name,this.blending=e.blending,this.side=e.side,this.vertexColors=e.vertexColors,this.opacity=e.opacity,this.transparent=e.transparent,this.blendSrc=e.blendSrc,this.blendDst=e.blendDst,this.blendEquation=e.blendEquation,this.blendSrcAlpha=e.blendSrcAlpha,this.blendDstAlpha=e.blendDstAlpha,this.blendEquationAlpha=e.blendEquationAlpha,this.blendColor.copy(e.blendColor),this.blendAlpha=e.blendAlpha,this.depthFunc=e.depthFunc,this.depthTest=e.depthTest,this.depthWrite=e.depthWrite,this.stencilWriteMask=e.stencilWriteMask,this.stencilFunc=e.stencilFunc,this.stencilRef=e.stencilRef,this.stencilFuncMask=e.stencilFuncMask,this.stencilFail=e.stencilFail,this.stencilZFail=e.stencilZFail,this.stencilZPass=e.stencilZPass,this.stencilWrite=e.stencilWrite;let t=e.clippingPlanes,n=null;if(t!==null){let i=t.length;n=new Array(i);for(let s=0;s!==i;++s)n[s]=t[s].clone()}return this.clippingPlanes=n,this.clipIntersection=e.clipIntersection,this.clipShadows=e.clipShadows,this.shadowSide=e.shadowSide,this.colorWrite=e.colorWrite,this.precision=e.precision,this.polygonOffset=e.polygonOffset,this.polygonOffsetFactor=e.polygonOffsetFactor,this.polygonOffsetUnits=e.polygonOffsetUnits,this.dithering=e.dithering,this.alphaTest=e.alphaTest,this.alphaHash=e.alphaHash,this.alphaToCoverage=e.alphaToCoverage,this.premultipliedAlpha=e.premultipliedAlpha,this.forceSinglePass=e.forceSinglePass,this.allowOverride=e.allowOverride,this.visible=e.visible,this.toneMapped=e.toneMapped,this.userData=JSON.parse(JSON.stringify(e.userData)),this}dispose(){this.dispatchEvent({type:"dispose"})}set needsUpdate(e){e===!0&&this.version++}};var nv=new L,iv=new L,rv=new L,sv=new Re,av=new Re,ov=new ot,lv=new L,cv=new L,hv=new L,uv=new Re,dv=new Re,pv=new Re;var fv=new L,mv=new L;var pr=new L,Xh=new L,fl=new L,wr=new L,qh=new L,ml=new L,Yh=new L,Vi=class{constructor(e=new L,t=new L(0,0,-1)){this.origin=e,this.direction=t}set(e,t){return this.origin.copy(e),this.direction.copy(t),this}copy(e){return this.origin.copy(e.origin),this.direction.copy(e.direction),this}at(e,t){return t.copy(this.origin).addScaledVector(this.direction,e)}lookAt(e){return this.direction.copy(e).sub(this.origin).normalize(),this}recast(e){return this.origin.copy(this.at(e,pr)),this}closestPointToPoint(e,t){t.subVectors(e,this.origin);let n=t.dot(this.direction);return n<0?t.copy(this.origin):t.copy(this.origin).addScaledVector(this.direction,n)}distanceToPoint(e){return Math.sqrt(this.distanceSqToPoint(e))}distanceSqToPoint(e){let t=pr.subVectors(e,this.origin).dot(this.direction);return t<0?this.origin.distanceToSquared(e):(pr.copy(this.origin).addScaledVector(this.direction,t),pr.distanceToSquared(e))}distanceSqToSegment(e,t,n,i){Xh.copy(e).add(t).multiplyScalar(.5),fl.copy(t).sub(e).normalize(),wr.copy(this.origin).sub(Xh);let s=.5*e.distanceTo(t),a=-this.direction.dot(fl),o=wr.dot(this.direction),c=-wr.dot(fl),l=wr.lengthSq(),d=Math.abs(1-a*a),p,_,v,y;if(d>0)if(p=a*c-o,_=a*o-c,y=s*d,p>=0)if(_>=-y)if(_<=y){let x=1/d;p*=x,_*=x,v=p*(p+a*_+2*o)+_*(a*p+_+2*c)+l}else _=s,p=Math.max(0,-(a*_+o)),v=-p*p+_*(_+2*c)+l;else _=-s,p=Math.max(0,-(a*_+o)),v=-p*p+_*(_+2*c)+l;else _<=-y?(p=Math.max(0,-(-a*s+o)),_=p>0?-s:Math.min(Math.max(-s,-c),s),v=-p*p+_*(_+2*c)+l):_<=y?(p=0,_=Math.min(Math.max(-s,-c),s),v=_*(_+2*c)+l):(p=Math.max(0,-(a*s+o)),_=p>0?s:Math.min(Math.max(-s,-c),s),v=-p*p+_*(_+2*c)+l);else _=a>0?-s:s,p=Math.max(0,-(a*_+o)),v=-p*p+_*(_+2*c)+l;return n&&n.copy(this.origin).addScaledVector(this.direction,p),i&&i.copy(Xh).addScaledVector(fl,_),v}intersectSphere(e,t){pr.subVectors(e.center,this.origin);let n=pr.dot(this.direction),i=pr.dot(pr)-n*n,s=e.radius*e.radius;if(i>s)return null;let a=Math.sqrt(s-i),o=n-a,c=n+a;return c<0?null:o<0?this.at(c,t):this.at(o,t)}intersectsSphere(e){return!(e.radius<0)&&this.distanceSqToPoint(e.center)<=e.radius*e.radius}distanceToPlane(e){let t=e.normal.dot(this.direction);if(t===0)return e.distanceToPoint(this.origin)===0?0:null;let n=-(this.origin.dot(e.normal)+e.constant)/t;return n>=0?n:null}intersectPlane(e,t){let n=this.distanceToPlane(e);return n===null?null:this.at(n,t)}intersectsPlane(e){let t=e.distanceToPoint(this.origin);return t===0?!0:e.normal.dot(this.direction)*t<0}intersectBox(e,t){let n,i,s,a,o,c,l=1/this.direction.x,d=1/this.direction.y,p=1/this.direction.z,_=this.origin;return l>=0?(n=(e.min.x-_.x)*l,i=(e.max.x-_.x)*l):(n=(e.max.x-_.x)*l,i=(e.min.x-_.x)*l),d>=0?(s=(e.min.y-_.y)*d,a=(e.max.y-_.y)*d):(s=(e.max.y-_.y)*d,a=(e.min.y-_.y)*d),n>a||s>i?null:((s>n||isNaN(n))&&(n=s),(a<i||isNaN(i))&&(i=a),p>=0?(o=(e.min.z-_.z)*p,c=(e.max.z-_.z)*p):(o=(e.max.z-_.z)*p,c=(e.min.z-_.z)*p),n>c||o>i?null:((o>n||n!=n)&&(n=o),(c<i||i!=i)&&(i=c),i<0?null:this.at(n>=0?n:i,t)))}intersectsBox(e){return this.intersectBox(e,pr)!==null}intersectTriangle(e,t,n,i,s){qh.subVectors(t,e),ml.subVectors(n,e),Yh.crossVectors(qh,ml);let a,o=this.direction.dot(Yh);if(o>0){if(i)return null;a=1}else{if(!(o<0))return null;a=-1,o=-o}wr.subVectors(this.origin,e);let c=a*this.direction.dot(ml.crossVectors(wr,ml));if(c<0)return null;let l=a*this.direction.dot(qh.cross(wr));if(l<0||c+l>o)return null;let d=-a*wr.dot(Yh);return d<0?null:this.at(d/o,s)}applyMatrix4(e){return this.origin.applyMatrix4(e),this.direction.transformDirection(e),this}equals(e){return e.origin.equals(this.origin)&&e.direction.equals(this.direction)}clone(){return new this.constructor().copy(this)}},nn=class extends Ri{constructor(e){super(),this.isMeshBasicMaterial=!0,this.type="MeshBasicMaterial",this.color=new Ge(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Yn,this.combine=0,this.reflectivity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.fog=e.fog,this}},Wp=new ot,Kr=new Vi,gl=new vi,jp=new L,vl=new L,_l=new L,xl=new L,Zh=new L,yl=new L,Xp=new L,Ml=new L,At=class extends tn{constructor(e=new Tt,t=new nn){super(),this.isMesh=!0,this.type="Mesh",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.count=1,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),e.morphTargetInfluences!==void 0&&(this.morphTargetInfluences=e.morphTargetInfluences.slice()),e.morphTargetDictionary!==void 0&&(this.morphTargetDictionary=Object.assign({},e.morphTargetDictionary)),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}getVertexPosition(e,t){let n=this.geometry,i=n.attributes.position,s=n.morphAttributes.position,a=n.morphTargetsRelative;t.fromBufferAttribute(i,e);let o=this.morphTargetInfluences;if(s&&o){yl.set(0,0,0);for(let c=0,l=s.length;c<l;c++){let d=o[c],p=s[c];d!==0&&(Zh.fromBufferAttribute(p,e),a?yl.addScaledVector(Zh,d):yl.addScaledVector(Zh.sub(t),d))}t.add(yl)}return t}raycast(e,t){let n=this.geometry,i=this.material,s=this.matrixWorld;if(i!==void 0){if(n.boundingSphere===null&&n.computeBoundingSphere(),gl.copy(n.boundingSphere),gl.applyMatrix4(s),Kr.copy(e.ray).recast(e.near),gl.containsPoint(Kr.origin)===!1&&(Kr.intersectSphere(gl,jp)===null||Kr.origin.distanceToSquared(jp)>(e.far-e.near)**2))return;Wp.copy(s).invert(),Kr.copy(e.ray).applyMatrix4(Wp),n.boundingBox!==null&&Kr.intersectsBox(n.boundingBox)===!1||this._computeIntersections(e,t,Kr)}}_computeIntersections(e,t,n){let i,s=this.geometry,a=this.material,o=s.index,c=s.attributes.position,l=s.attributes.uv,d=s.attributes.uv1,p=s.attributes.normal,_=s.groups,v=s.drawRange;if(o!==null)if(Array.isArray(a))for(let y=0,x=_.length;y<x;y++){let h=_[y],f=a[h.materialIndex];for(let g=Math.max(h.start,v.start),S=Math.min(o.count,Math.min(h.start+h.count,v.start+v.count));g<S;g+=3)i=bl(this,f,e,n,l,d,p,o.getX(g),o.getX(g+1),o.getX(g+2)),i&&(i.faceIndex=Math.floor(g/3),i.face.materialIndex=h.materialIndex,t.push(i))}else for(let y=Math.max(0,v.start),x=Math.min(o.count,v.start+v.count);y<x;y+=3)i=bl(this,a,e,n,l,d,p,o.getX(y),o.getX(y+1),o.getX(y+2)),i&&(i.faceIndex=Math.floor(y/3),t.push(i));else if(c!==void 0)if(Array.isArray(a))for(let y=0,x=_.length;y<x;y++){let h=_[y],f=a[h.materialIndex];for(let g=Math.max(h.start,v.start),S=Math.min(c.count,Math.min(h.start+h.count,v.start+v.count));g<S;g+=3)i=bl(this,f,e,n,l,d,p,g,g+1,g+2),i&&(i.faceIndex=Math.floor(g/3),i.face.materialIndex=h.materialIndex,t.push(i))}else for(let y=Math.max(0,v.start),x=Math.min(c.count,v.start+v.count);y<x;y+=3)i=bl(this,a,e,n,l,d,p,y,y+1,y+2),i&&(i.faceIndex=Math.floor(y/3),t.push(i))}};function bl(r,e,t,n,i,s,a,o,c,l){r.getVertexPosition(o,vl),r.getVertexPosition(c,_l),r.getVertexPosition(l,xl);let d=function(p,_,v,y,x,h,f,g){let S;if(S=_.side===1?y.intersectTriangle(f,h,x,!0,g):y.intersectTriangle(x,h,f,_.side===0,g),S===null)return null;Ml.copy(g),Ml.applyMatrix4(p.matrixWorld);let w=v.ray.origin.distanceTo(Ml);return w<v.near||w>v.far?null:{distance:w,point:Ml.clone(),object:p}}(r,e,t,n,vl,_l,xl,Xp);if(d){let p=new L;fr.getBarycoord(Xp,vl,_l,xl,p),i&&(d.uv=fr.getInterpolatedAttribute(i,o,c,l,p,new Re)),s&&(d.uv1=fr.getInterpolatedAttribute(s,o,c,l,p,new Re)),a&&(d.normal=fr.getInterpolatedAttribute(a,o,c,l,p,new L),d.normal.dot(n.direction)>0&&d.normal.multiplyScalar(-1));let _={a:o,b:c,c:l,normal:new L,materialIndex:0};fr.getNormal(vl,_l,xl,_.normal),d.face=_,d.barycoord=p}return d}var gv=new L,vv=new Ht,_v=new Ht,xv=new L,yv=new ot,Mv=new L,bv=new vi,Sv=new ot,Ev=new Vi;var co=class extends Ln{constructor(e=null,t=1,n=1,i,s,a,o,c,l=1003,d=1003,p,_){super(null,a,o,c,l,d,i,s,p,_),this.isDataTexture=!0,this.image={data:e,width:t,height:n},this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}},Tv=new ot,wv=new ot;var ho=class extends Mn{constructor(e,t,n,i=1){super(e,t,n),this.isInstancedBufferAttribute=!0,this.meshPerAttribute=i}copy(e){return super.copy(e),this.meshPerAttribute=e.meshPerAttribute,this}toJSON(){let e=super.toJSON();return e.meshPerAttribute=this.meshPerAttribute,e.isInstancedBufferAttribute=!0,e}},Ys=new ot,qp=new ot,Sl=[],Yp=new Sn,N0=new ot,Ya=new At,Za=new vi,Zn=class extends At{constructor(e,t,n){super(e,t),this.isInstancedMesh=!0,this.instanceMatrix=new ho(new Float32Array(16*n),16),this.previousInstanceMatrix=null,this.instanceColor=null,this.morphTexture=null,this.count=n,this.boundingBox=null,this.boundingSphere=null;for(let i=0;i<n;i++)this.setMatrixAt(i,N0)}computeBoundingBox(){let e=this.geometry,t=this.count;this.boundingBox===null&&(this.boundingBox=new Sn),e.boundingBox===null&&e.computeBoundingBox(),this.boundingBox.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,Ys),Yp.copy(e.boundingBox).applyMatrix4(Ys),this.boundingBox.union(Yp)}computeBoundingSphere(){let e=this.geometry,t=this.count;this.boundingSphere===null&&(this.boundingSphere=new vi),e.boundingSphere===null&&e.computeBoundingSphere(),this.boundingSphere.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,Ys),Za.copy(e.boundingSphere).applyMatrix4(Ys),this.boundingSphere.union(Za)}copy(e,t){return super.copy(e,t),this.instanceMatrix.copy(e.instanceMatrix),e.previousInstanceMatrix!==null&&(this.previousInstanceMatrix=e.previousInstanceMatrix.clone()),e.morphTexture!==null&&(this.morphTexture=e.morphTexture.clone()),e.instanceColor!==null&&(this.instanceColor=e.instanceColor.clone()),this.count=e.count,e.boundingBox!==null&&(this.boundingBox=e.boundingBox.clone()),e.boundingSphere!==null&&(this.boundingSphere=e.boundingSphere.clone()),this}getColorAt(e,t){t.fromArray(this.instanceColor.array,3*e)}getMatrixAt(e,t){t.fromArray(this.instanceMatrix.array,16*e)}getMorphAt(e,t){let n=t.morphTargetInfluences,i=this.morphTexture.source.data.data,s=e*(n.length+1)+1;for(let a=0;a<n.length;a++)n[a]=i[s+a]}raycast(e,t){let n=this.matrixWorld,i=this.count;if(Ya.geometry=this.geometry,Ya.material=this.material,Ya.material!==void 0&&(this.boundingSphere===null&&this.computeBoundingSphere(),Za.copy(this.boundingSphere),Za.applyMatrix4(n),e.ray.intersectsSphere(Za)!==!1))for(let s=0;s<i;s++){this.getMatrixAt(s,Ys),qp.multiplyMatrices(n,Ys),Ya.matrixWorld=qp,Ya.raycast(e,Sl);for(let a=0,o=Sl.length;a<o;a++){let c=Sl[a];c.instanceId=s,c.object=this,t.push(c)}Sl.length=0}}setColorAt(e,t){this.instanceColor===null&&(this.instanceColor=new ho(new Float32Array(3*this.instanceMatrix.count).fill(1),3)),t.toArray(this.instanceColor.array,3*e)}setMatrixAt(e,t){t.toArray(this.instanceMatrix.array,16*e)}setMorphAt(e,t){let n=t.morphTargetInfluences,i=n.length+1;this.morphTexture===null&&(this.morphTexture=new co(new Float32Array(i*this.count),i,this.count,Hc,_i));let s=this.morphTexture.source.data.data,a=0;for(let l=0;l<n.length;l++)a+=n[l];let o=this.geometry.morphTargetsRelative?1:1-a,c=i*e;s[c]=o,s.set(n,c+1)}updateMorphTargets(){}dispose(){this.dispatchEvent({type:"dispose"}),this.morphTexture!==null&&(this.morphTexture.dispose(),this.morphTexture=null)}},Jh=new L,O0=new L,F0=new gt,yn=class{constructor(e=new L(1,0,0),t=0){this.isPlane=!0,this.normal=e,this.constant=t}set(e,t){return this.normal.copy(e),this.constant=t,this}setComponents(e,t,n,i){return this.normal.set(e,t,n),this.constant=i,this}setFromNormalAndCoplanarPoint(e,t){return this.normal.copy(e),this.constant=-t.dot(this.normal),this}setFromCoplanarPoints(e,t,n){let i=Jh.subVectors(n,t).cross(O0.subVectors(e,t)).normalize();return this.setFromNormalAndCoplanarPoint(i,e),this}copy(e){return this.normal.copy(e.normal),this.constant=e.constant,this}normalize(){let e=1/this.normal.length();return this.normal.multiplyScalar(e),this.constant*=e,this}negate(){return this.constant*=-1,this.normal.negate(),this}distanceToPoint(e){return this.normal.dot(e)+this.constant}distanceToSphere(e){return this.distanceToPoint(e.center)-e.radius}projectPoint(e,t){return t.copy(e).addScaledVector(this.normal,-this.distanceToPoint(e))}intersectLine(e,t){let n=e.delta(Jh),i=this.normal.dot(n);if(i===0)return this.distanceToPoint(e.start)===0?t.copy(e.start):null;let s=-(e.start.dot(this.normal)+this.constant)/i;return s<0||s>1?null:t.copy(e.start).addScaledVector(n,s)}intersectsLine(e){let t=this.distanceToPoint(e.start),n=this.distanceToPoint(e.end);return t<0&&n>0||n<0&&t>0}intersectsBox(e){return e.intersectsPlane(this)}intersectsSphere(e){return e.intersectsPlane(this)}coplanarPoint(e){return e.copy(this.normal).multiplyScalar(-this.constant)}applyMatrix4(e,t){let n=t||F0.getNormalMatrix(e),i=this.coplanarPoint(Jh).applyMatrix4(e),s=this.normal.applyMatrix3(n).normalize();return this.constant=-i.dot(s),this}translate(e){return this.constant-=e.dot(this.normal),this}equals(e){return e.normal.equals(this.normal)&&e.constant===this.constant}clone(){return new this.constructor().copy(this)}},$r=new vi,B0=new Re(.5,.5),El=new L,Ir=class{constructor(e=new yn,t=new yn,n=new yn,i=new yn,s=new yn,a=new yn){this.planes=[e,t,n,i,s,a]}set(e,t,n,i,s,a){let o=this.planes;return o[0].copy(e),o[1].copy(t),o[2].copy(n),o[3].copy(i),o[4].copy(s),o[5].copy(a),this}copy(e){let t=this.planes;for(let n=0;n<6;n++)t[n].copy(e.planes[n]);return this}setFromProjectionMatrix(e,t=2e3,n=!1){let i=this.planes,s=e.elements,a=s[0],o=s[1],c=s[2],l=s[3],d=s[4],p=s[5],_=s[6],v=s[7],y=s[8],x=s[9],h=s[10],f=s[11],g=s[12],S=s[13],w=s[14],C=s[15];if(i[0].setComponents(l-a,v-d,f-y,C-g).normalize(),i[1].setComponents(l+a,v+d,f+y,C+g).normalize(),i[2].setComponents(l+o,v+p,f+x,C+S).normalize(),i[3].setComponents(l-o,v-p,f-x,C-S).normalize(),n)i[4].setComponents(c,_,h,w).normalize(),i[5].setComponents(l-c,v-_,f-h,C-w).normalize();else if(i[4].setComponents(l-c,v-_,f-h,C-w).normalize(),t===gr)i[5].setComponents(l+c,v+_,f+h,C+w).normalize();else{if(t!==ta)throw new Error("THREE.Frustum.setFromProjectionMatrix(): Invalid coordinate system: "+t);i[5].setComponents(c,_,h,w).normalize()}return this}intersectsObject(e){if(e.boundingSphere!==void 0)e.boundingSphere===null&&e.computeBoundingSphere(),$r.copy(e.boundingSphere).applyMatrix4(e.matrixWorld);else{let t=e.geometry;t.boundingSphere===null&&t.computeBoundingSphere(),$r.copy(t.boundingSphere).applyMatrix4(e.matrixWorld)}return this.intersectsSphere($r)}intersectsSprite(e){$r.center.set(0,0,0);let t=B0.distanceTo(e.center);return $r.radius=.7071067811865476+t,$r.applyMatrix4(e.matrixWorld),this.intersectsSphere($r)}intersectsSphere(e){let t=this.planes,n=e.center,i=-e.radius;for(let s=0;s<6;s++)if(t[s].distanceToPoint(n)<i)return!1;return!0}intersectsBox(e){let t=this.planes;for(let n=0;n<6;n++){let i=t[n];if(El.x=i.normal.x>0?e.max.x:e.min.x,El.y=i.normal.y>0?e.max.y:e.min.y,El.z=i.normal.z>0?e.max.z:e.min.z,i.distanceToPoint(El)<0)return!1}return!0}containsPoint(e){let t=this.planes;for(let n=0;n<6;n++)if(t[n].distanceToPoint(e)<0)return!1;return!0}clone(){return new this.constructor().copy(this)}},Bi=new ot,zi=new Ir,Xl=class r{constructor(){this.coordinateSystem=gr}intersectsObject(e,t){if(!t.isArrayCamera||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Bi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),zi.setFromProjectionMatrix(Bi,i.coordinateSystem,i.reversedDepth),zi.intersectsObject(e))return!0}return!1}intersectsSprite(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Bi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),zi.setFromProjectionMatrix(Bi,i.coordinateSystem,i.reversedDepth),zi.intersectsSprite(e))return!0}return!1}intersectsSphere(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Bi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),zi.setFromProjectionMatrix(Bi,i.coordinateSystem,i.reversedDepth),zi.intersectsSphere(e))return!0}return!1}intersectsBox(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Bi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),zi.setFromProjectionMatrix(Bi,i.coordinateSystem,i.reversedDepth),zi.intersectsBox(e))return!0}return!1}containsPoint(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Bi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),zi.setFromProjectionMatrix(Bi,i.coordinateSystem,i.reversedDepth),zi.containsPoint(e))return!0}return!1}clone(){return new r}};var hu=class{constructor(){this.index=0,this.pool=[],this.list=[]}push(e,t,n,i){let s=this.pool,a=this.list;this.index>=s.length&&s.push({start:-1,count:-1,z:-1,index:-1});let o=s[this.index];a.push(o),this.index++,o.start=e,o.count=t,o.z=n,o.index=i}reset(){this.list.length=0,this.index=0}},Av=new ot,Cv=new Ge(1,1,1),Rv=new Ir,Pv=new Xl,Iv=new Sn,Lv=new vi,Dv=new L,Uv=new L,Nv=new L,Ov=new hu,Fv=new At;var vr=class extends Ri{constructor(e){super(),this.isLineBasicMaterial=!0,this.type="LineBasicMaterial",this.color=new Ge(16777215),this.map=null,this.linewidth=1,this.linecap="round",this.linejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.linewidth=e.linewidth,this.linecap=e.linecap,this.linejoin=e.linejoin,this.fog=e.fog,this}},ql=new L,Yl=new L,Zp=new ot,Ja=new Vi,Tl=new vi,Kh=new L,Jp=new L,ts=class extends tn{constructor(e=new Tt,t=new vr){super(),this.isLine=!0,this.type="Line",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[0];for(let i=1,s=t.count;i<s;i++)ql.fromBufferAttribute(t,i-1),Yl.fromBufferAttribute(t,i),n[i]=n[i-1],n[i]+=ql.distanceTo(Yl);e.setAttribute("lineDistance",new tt(n,1))}else ct("Line.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Line.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),Tl.copy(n.boundingSphere),Tl.applyMatrix4(i),Tl.radius+=s,e.ray.intersectsSphere(Tl)===!1)return;Zp.copy(i).invert(),Ja.copy(e.ray).applyMatrix4(Zp);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),c=o*o,l=this.isLineSegments?2:1,d=n.index,p=n.attributes.position;if(d!==null){let _=Math.max(0,a.start),v=Math.min(d.count,a.start+a.count);for(let y=_,x=v-1;y<x;y+=l){let h=d.getX(y),f=d.getX(y+1),g=wl(this,e,Ja,c,h,f,y);g&&t.push(g)}if(this.isLineLoop){let y=d.getX(v-1),x=d.getX(_),h=wl(this,e,Ja,c,y,x,v-1);h&&t.push(h)}}else{let _=Math.max(0,a.start),v=Math.min(p.count,a.start+a.count);for(let y=_,x=v-1;y<x;y+=l){let h=wl(this,e,Ja,c,y,y+1,y);h&&t.push(h)}if(this.isLineLoop){let y=wl(this,e,Ja,c,v-1,_,v-1);y&&t.push(y)}}}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function wl(r,e,t,n,i,s,a){let o=r.geometry.attributes.position;if(ql.fromBufferAttribute(o,i),Yl.fromBufferAttribute(o,s),t.distanceSqToSegment(ql,Yl,Kh,Jp)>n)return;Kh.applyMatrix4(r.matrixWorld);let c=e.ray.origin.distanceTo(Kh);return c<e.near||c>e.far?void 0:{distance:c,point:Jp.clone().applyMatrix4(r.matrixWorld),index:a,face:null,faceIndex:null,barycoord:null,object:r}}var Kp=new L,$p=new L,uo=class extends ts{constructor(e,t){super(e,t),this.isLineSegments=!0,this.type="LineSegments"}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[];for(let i=0,s=t.count;i<s;i+=2)Kp.fromBufferAttribute(t,i),$p.fromBufferAttribute(t,i+1),n[i]=i===0?0:n[i-1],n[i+1]=n[i]+Kp.distanceTo($p);e.setAttribute("lineDistance",new tt(n,1))}else ct("LineSegments.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}};var Lr=class extends Ri{constructor(e){super(),this.isPointsMaterial=!0,this.type="PointsMaterial",this.color=new Ge(16777215),this.map=null,this.alphaMap=null,this.size=1,this.sizeAttenuation=!0,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.alphaMap=e.alphaMap,this.size=e.size,this.sizeAttenuation=e.sizeAttenuation,this.fog=e.fog,this}},Qp=new ot,uu=new Vi,Al=new vi,Cl=new L,ns=class extends tn{constructor(e=new Tt,t=new Lr){super(),this.isPoints=!0,this.type="Points",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Points.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),Al.copy(n.boundingSphere),Al.applyMatrix4(i),Al.radius+=s,e.ray.intersectsSphere(Al)===!1)return;Qp.copy(i).invert(),uu.copy(e.ray).applyMatrix4(Qp);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),c=o*o,l=n.index,d=n.attributes.position;if(l!==null)for(let p=Math.max(0,a.start),_=Math.min(l.count,a.start+a.count);p<_;p++){let v=l.getX(p);Cl.fromBufferAttribute(d,v),ef(Cl,v,c,i,e,t,this)}else for(let p=Math.max(0,a.start),_=Math.min(d.count,a.start+a.count);p<_;p++)Cl.fromBufferAttribute(d,p),ef(Cl,p,c,i,e,t,this)}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function ef(r,e,t,n,i,s,a){let o=uu.distanceSqToPoint(r);if(o<t){let c=new L;uu.closestPointToPoint(r,c),c.applyMatrix4(n);let l=i.ray.origin.distanceTo(c);if(l<i.near||l>i.far)return;s.push({distance:l,distanceToRay:Math.sqrt(o),point:c,index:e,face:null,faceIndex:null,barycoord:null,object:a})}}var po=class extends Ln{constructor(e=[],t=301,n,i,s,a,o,c,l,d){super(e,t,n,i,s,a,o,c,l,d),this.isCubeTexture=!0,this.flipY=!1}get images(){return this.image}set images(e){this.image=e}},ii=class extends Ln{constructor(e,t,n,i,s,a,o,c,l){super(e,t,n,i,s,a,o,c,l),this.isCanvasTexture=!0,this.needsUpdate=!0}},Wi=class extends Ln{constructor(e,t,n=1014,i,s,a,o=1003,c=1003,l,d=1026,p=1){if(d!==zr&&d!==1027)throw new Error("DepthTexture format must be either THREE.DepthFormat or THREE.DepthStencilFormat");super({width:e,height:t,depth:p},i,s,a,o,c,d,n,l),this.isDepthTexture=!0,this.flipY=!1,this.generateMipmaps=!1,this.compareFunction=null}copy(e){return super.copy(e),this.source=new sa(Object.assign({},e.image)),this.compareFunction=e.compareFunction,this}toJSON(e){let t=super.toJSON(e);return this.compareFunction!==null&&(t.compareFunction=this.compareFunction),t}},Zl=class extends Wi{constructor(e,t=1014,n=301,i,s,a=1003,o=1003,c,l=1026){let d={width:e,height:e,depth:1},p=[d,d,d,d,d,d];super(e,e,t,n,i,s,a,o,c,l),this.image=p,this.isCubeDepthTexture=!0,this.isCubeTexture=!0}get images(){return this.image}set images(e){this.image=e}},fo=class extends Ln{constructor(e=null){super(),this.sourceTexture=e,this.isExternalTexture=!0}copy(e){return super.copy(e),this.sourceTexture=e.sourceTexture,this}},En=class r extends Tt{constructor(e=1,t=1,n=1,i=1,s=1,a=1){super(),this.type="BoxGeometry",this.parameters={width:e,height:t,depth:n,widthSegments:i,heightSegments:s,depthSegments:a};let o=this;i=Math.floor(i),s=Math.floor(s),a=Math.floor(a);let c=[],l=[],d=[],p=[],_=0,v=0;function y(x,h,f,g,S,w,C,P,H,q,F){let ie=w/H,oe=C/q,ae=w/2,se=C/2,re=P/2,ce=H+1,ge=q+1,Q=0,de=0,_e=new L;for(let He=0;He<ge;He++){let be=He*oe-se;for(let Ne=0;Ne<ce;Ne++){let Se=Ne*ie-ae;_e[x]=Se*g,_e[h]=be*S,_e[f]=re,l.push(_e.x,_e.y,_e.z),_e[x]=0,_e[h]=0,_e[f]=P>0?1:-1,d.push(_e.x,_e.y,_e.z),p.push(Ne/H),p.push(1-He/q),Q+=1}}for(let He=0;He<q;He++)for(let be=0;be<H;be++){let Ne=_+be+ce*He,Se=_+be+ce*(He+1),Pe=_+(be+1)+ce*(He+1),De=_+(be+1)+ce*He;c.push(Ne,Se,De),c.push(Se,Pe,De),de+=6}o.addGroup(v,de,F),v+=de,_+=Q}y("z","y","x",-1,-1,n,t,e,a,s,0),y("z","y","x",1,-1,n,t,-e,a,s,1),y("x","z","y",1,1,e,n,t,i,a,2),y("x","z","y",1,-1,e,n,-t,i,a,3),y("x","y","z",1,-1,e,t,n,i,s,4),y("x","y","z",-1,-1,e,t,-n,i,s,5),this.setIndex(c),this.setAttribute("position",new tt(l,3)),this.setAttribute("normal",new tt(d,3)),this.setAttribute("uv",new tt(p,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.depth,e.widthSegments,e.heightSegments,e.depthSegments)}},Jl=class r extends Tt{constructor(e=1,t=1,n=4,i=8,s=1){super(),this.type="CapsuleGeometry",this.parameters={radius:e,height:t,capSegments:n,radialSegments:i,heightSegments:s},t=Math.max(0,t),n=Math.max(1,Math.floor(n)),i=Math.max(3,Math.floor(i)),s=Math.max(1,Math.floor(s));let a=[],o=[],c=[],l=[],d=t/2,p=Math.PI/2*e,_=t,v=2*p+_,y=2*n+s,x=i+1,h=new L,f=new L;for(let g=0;g<=y;g++){let S=0,w=0,C=0,P=0;if(g<=n){let F=g/n,ie=F*Math.PI/2;w=-d-e*Math.cos(ie),C=e*Math.sin(ie),P=-e*Math.cos(ie),S=F*p}else if(g<=n+s){let F=(g-n)/s;w=F*t-d,C=e,P=0,S=p+F*_}else{let F=(g-n-s)/n,ie=F*Math.PI/2;w=d+e*Math.sin(ie),C=e*Math.cos(ie),P=e*Math.sin(ie),S=p+_+F*p}let H=Math.max(0,Math.min(1,S/v)),q=0;g===0?q=.5/i:g===y&&(q=-.5/i);for(let F=0;F<=i;F++){let ie=F/i,oe=ie*Math.PI*2,ae=Math.sin(oe),se=Math.cos(oe);f.x=-C*se,f.y=w,f.z=C*ae,o.push(f.x,f.y,f.z),h.set(-C*se,P,C*ae),h.normalize(),c.push(h.x,h.y,h.z),l.push(ie+q,H)}if(g>0){let F=(g-1)*x;for(let ie=0;ie<i;ie++){let oe=F+ie,ae=F+ie+1,se=g*x+ie,re=g*x+ie+1;a.push(oe,ae,se),a.push(ae,re,se)}}}this.setIndex(a),this.setAttribute("position",new tt(o,3)),this.setAttribute("normal",new tt(c,3)),this.setAttribute("uv",new tt(l,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.height,e.capSegments,e.radialSegments,e.heightSegments)}},Kl=class r extends Tt{constructor(e=1,t=32,n=0,i=2*Math.PI){super(),this.type="CircleGeometry",this.parameters={radius:e,segments:t,thetaStart:n,thetaLength:i},t=Math.max(3,t);let s=[],a=[],o=[],c=[],l=new L,d=new Re;a.push(0,0,0),o.push(0,0,1),c.push(.5,.5);for(let p=0,_=3;p<=t;p++,_+=3){let v=n+p/t*i;l.x=e*Math.cos(v),l.y=e*Math.sin(v),a.push(l.x,l.y,l.z),o.push(0,0,1),d.x=(a[_]/e+1)/2,d.y=(a[_+1]/e+1)/2,c.push(d.x,d.y)}for(let p=1;p<=t;p++)s.push(p,p+1,0);this.setIndex(s),this.setAttribute("position",new tt(a,3)),this.setAttribute("normal",new tt(o,3)),this.setAttribute("uv",new tt(c,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.segments,e.thetaStart,e.thetaLength)}},mo=class r extends Tt{constructor(e=1,t=1,n=1,i=32,s=1,a=!1,o=0,c=2*Math.PI){super(),this.type="CylinderGeometry",this.parameters={radiusTop:e,radiusBottom:t,height:n,radialSegments:i,heightSegments:s,openEnded:a,thetaStart:o,thetaLength:c};let l=this;i=Math.floor(i),s=Math.floor(s);let d=[],p=[],_=[],v=[],y=0,x=[],h=n/2,f=0;function g(S){let w=y,C=new Re,P=new L,H=0,q=S===!0?e:t,F=S===!0?1:-1;for(let oe=1;oe<=i;oe++)p.push(0,h*F,0),_.push(0,F,0),v.push(.5,.5),y++;let ie=y;for(let oe=0;oe<=i;oe++){let ae=oe/i*c+o,se=Math.cos(ae),re=Math.sin(ae);P.x=q*re,P.y=h*F,P.z=q*se,p.push(P.x,P.y,P.z),_.push(0,F,0),C.x=.5*se+.5,C.y=.5*re*F+.5,v.push(C.x,C.y),y++}for(let oe=0;oe<i;oe++){let ae=w+oe,se=ie+oe;S===!0?d.push(se,se+1,ae):d.push(se+1,se,ae),H+=3}l.addGroup(f,H,S===!0?1:2),f+=H}(function(){let S=new L,w=new L,C=0,P=(t-e)/n;for(let H=0;H<=s;H++){let q=[],F=H/s,ie=F*(t-e)+e;for(let oe=0;oe<=i;oe++){let ae=oe/i,se=ae*c+o,re=Math.sin(se),ce=Math.cos(se);w.x=ie*re,w.y=-F*n+h,w.z=ie*ce,p.push(w.x,w.y,w.z),S.set(re,P,ce).normalize(),_.push(S.x,S.y,S.z),v.push(ae,1-F),q.push(y++)}x.push(q)}for(let H=0;H<i;H++)for(let q=0;q<s;q++){let F=x[q][H],ie=x[q+1][H],oe=x[q+1][H+1],ae=x[q][H+1];(e>0||q!==0)&&(d.push(F,ie,ae),C+=3),(t>0||q!==s-1)&&(d.push(ie,oe,ae),C+=3)}l.addGroup(f,C,0),f+=C})(),a===!1&&(e>0&&g(!0),t>0&&g(!1)),this.setIndex(d),this.setAttribute("position",new tt(p,3)),this.setAttribute("normal",new tt(_,3)),this.setAttribute("uv",new tt(v,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radiusTop,e.radiusBottom,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},$l=class r extends mo{constructor(e=1,t=1,n=32,i=1,s=!1,a=0,o=2*Math.PI){super(0,e,t,n,i,s,a,o),this.type="ConeGeometry",this.parameters={radius:e,height:t,radialSegments:n,heightSegments:i,openEnded:s,thetaStart:a,thetaLength:o}}static fromJSON(e){return new r(e.radius,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},Dr=class r extends Tt{constructor(e=[],t=[],n=1,i=0){super(),this.type="PolyhedronGeometry",this.parameters={vertices:e,indices:t,radius:n,detail:i};let s=[],a=[];function o(v,y,x,h){let f=h+1,g=[];for(let S=0;S<=f;S++){g[S]=[];let w=v.clone().lerp(x,S/f),C=y.clone().lerp(x,S/f),P=f-S;for(let H=0;H<=P;H++)g[S][H]=H===0&&S===f?w:w.clone().lerp(C,H/P)}for(let S=0;S<f;S++)for(let w=0;w<2*(f-S)-1;w++){let C=Math.floor(w/2);w%2==0?(c(g[S][C+1]),c(g[S+1][C]),c(g[S][C])):(c(g[S][C+1]),c(g[S+1][C+1]),c(g[S+1][C]))}}function c(v){s.push(v.x,v.y,v.z)}function l(v,y){let x=3*v;y.x=e[x+0],y.y=e[x+1],y.z=e[x+2]}function d(v,y,x,h){h<0&&v.x===1&&(a[y]=v.x-1),x.x===0&&x.z===0&&(a[y]=h/2/Math.PI+.5)}function p(v){return Math.atan2(v.z,-v.x)}function _(v){return Math.atan2(-v.y,Math.sqrt(v.x*v.x+v.z*v.z))}(function(v){let y=new L,x=new L,h=new L;for(let f=0;f<t.length;f+=3)l(t[f+0],y),l(t[f+1],x),l(t[f+2],h),o(y,x,h,v)})(i),function(v){let y=new L;for(let x=0;x<s.length;x+=3)y.x=s[x+0],y.y=s[x+1],y.z=s[x+2],y.normalize().multiplyScalar(v),s[x+0]=y.x,s[x+1]=y.y,s[x+2]=y.z}(n),function(){let v=new L;for(let y=0;y<s.length;y+=3){v.x=s[y+0],v.y=s[y+1],v.z=s[y+2];let x=p(v)/2/Math.PI+.5,h=_(v)/Math.PI+.5;a.push(x,1-h)}(function(){let y=new L,x=new L,h=new L,f=new L,g=new Re,S=new Re,w=new Re;for(let C=0,P=0;C<s.length;C+=9,P+=6){y.set(s[C+0],s[C+1],s[C+2]),x.set(s[C+3],s[C+4],s[C+5]),h.set(s[C+6],s[C+7],s[C+8]),g.set(a[P+0],a[P+1]),S.set(a[P+2],a[P+3]),w.set(a[P+4],a[P+5]),f.copy(y).add(x).add(h).divideScalar(3);let H=p(f);d(g,P+0,y,H),d(S,P+2,x,H),d(w,P+4,h,H)}})(),function(){for(let y=0;y<a.length;y+=6){let x=a[y+0],h=a[y+2],f=a[y+4],g=Math.max(x,h,f),S=Math.min(x,h,f);g>.9&&S<.1&&(x<.2&&(a[y+0]+=1),h<.2&&(a[y+2]+=1),f<.2&&(a[y+4]+=1))}}()}(),this.setAttribute("position",new tt(s,3)),this.setAttribute("normal",new tt(s.slice(),3)),this.setAttribute("uv",new tt(a,2)),i===0?this.computeVertexNormals():this.normalizeNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.vertices,e.indices,e.radius,e.detail)}},Ql=class r extends Dr{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2,i=1/n;super([-1,-1,-1,-1,-1,1,-1,1,-1,-1,1,1,1,-1,-1,1,-1,1,1,1,-1,1,1,1,0,-i,-n,0,-i,n,0,i,-n,0,i,n,-i,-n,0,-i,n,0,i,-n,0,i,n,0,-n,0,-i,n,0,-i,-n,0,i,n,0,i],[3,11,7,3,7,15,3,15,13,7,19,17,7,17,6,7,6,15,17,4,8,17,8,10,17,10,6,8,0,16,8,16,2,8,2,10,0,12,1,0,1,18,0,18,16,6,10,2,6,2,13,6,13,15,2,16,18,2,18,3,2,3,13,18,1,9,18,9,11,18,11,3,4,14,12,4,12,0,4,0,8,11,9,5,11,5,19,11,19,7,19,5,14,19,14,4,19,4,17,1,12,14,1,14,5,1,5,9],e,t),this.type="DodecahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Rl=new L,Pl=new L,$h=new L,Il=new fr,ec=class extends Tt{constructor(e=null,t=1){if(super(),this.type="EdgesGeometry",this.parameters={geometry:e,thresholdAngle:t},e!==null){let i=Math.pow(10,4),s=Math.cos($s*t),a=e.getIndex(),o=e.getAttribute("position"),c=a?a.count:o.count,l=[0,0,0],d=["a","b","c"],p=new Array(3),_={},v=[];for(let y=0;y<c;y+=3){a?(l[0]=a.getX(y),l[1]=a.getX(y+1),l[2]=a.getX(y+2)):(l[0]=y,l[1]=y+1,l[2]=y+2);let{a:x,b:h,c:f}=Il;if(x.fromBufferAttribute(o,l[0]),h.fromBufferAttribute(o,l[1]),f.fromBufferAttribute(o,l[2]),Il.getNormal($h),p[0]=`${Math.round(x.x*i)},${Math.round(x.y*i)},${Math.round(x.z*i)}`,p[1]=`${Math.round(h.x*i)},${Math.round(h.y*i)},${Math.round(h.z*i)}`,p[2]=`${Math.round(f.x*i)},${Math.round(f.y*i)},${Math.round(f.z*i)}`,p[0]!==p[1]&&p[1]!==p[2]&&p[2]!==p[0])for(let g=0;g<3;g++){let S=(g+1)%3,w=p[g],C=p[S],P=Il[d[g]],H=Il[d[S]],q=`${w}_${C}`,F=`${C}_${w}`;F in _&&_[F]?($h.dot(_[F].normal)<=s&&(v.push(P.x,P.y,P.z),v.push(H.x,H.y,H.z)),_[F]=null):q in _||(_[q]={index0:l[g],index1:l[S],normal:$h.clone()})}}for(let y in _)if(_[y]){let{index0:x,index1:h}=_[y];Rl.fromBufferAttribute(o,x),Pl.fromBufferAttribute(o,h),v.push(Rl.x,Rl.y,Rl.z),v.push(Pl.x,Pl.y,Pl.z)}this.setAttribute("position",new tt(v,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}},ri=class{constructor(){this.type="Curve",this.arcLengthDivisions=200,this.needsUpdate=!1,this.cacheArcLengths=null}getPoint(){ct("Curve: .getPoint() not implemented.")}getPointAt(e,t){let n=this.getUtoTmapping(e);return this.getPoint(n,t)}getPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return t}getSpacedPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPointAt(n/e));return t}getLength(){let e=this.getLengths();return e[e.length-1]}getLengths(e=this.arcLengthDivisions){if(this.cacheArcLengths&&this.cacheArcLengths.length===e+1&&!this.needsUpdate)return this.cacheArcLengths;this.needsUpdate=!1;let t=[],n,i=this.getPoint(0),s=0;t.push(0);for(let a=1;a<=e;a++)n=this.getPoint(a/e),s+=n.distanceTo(i),t.push(s),i=n;return this.cacheArcLengths=t,t}updateArcLengths(){this.needsUpdate=!0,this.getLengths()}getUtoTmapping(e,t=null){let n=this.getLengths(),i=0,s=n.length,a;a=t||e*n[s-1];let o,c=0,l=s-1;for(;c<=l;)if(i=Math.floor(c+(l-c)/2),o=n[i]-a,o<0)c=i+1;else{if(!(o>0)){l=i;break}l=i-1}if(i=l,n[i]===a)return i/(s-1);let d=n[i];return(i+(a-d)/(n[i+1]-d))/(s-1)}getTangent(e,t){let i=e-1e-4,s=e+1e-4;i<0&&(i=0),s>1&&(s=1);let a=this.getPoint(i),o=this.getPoint(s),c=t||(a.isVector2?new Re:new L);return c.copy(o).sub(a).normalize(),c}getTangentAt(e,t){let n=this.getUtoTmapping(e);return this.getTangent(n,t)}computeFrenetFrames(e,t=!1){let n=new L,i=[],s=[],a=[],o=new L,c=new ot;for(let v=0;v<=e;v++){let y=v/e;i[v]=this.getTangentAt(y,new L)}s[0]=new L,a[0]=new L;let l=Number.MAX_VALUE,d=Math.abs(i[0].x),p=Math.abs(i[0].y),_=Math.abs(i[0].z);d<=l&&(l=d,n.set(1,0,0)),p<=l&&(l=p,n.set(0,1,0)),_<=l&&n.set(0,0,1),o.crossVectors(i[0],n).normalize(),s[0].crossVectors(i[0],o),a[0].crossVectors(i[0],s[0]);for(let v=1;v<=e;v++){if(s[v]=s[v-1].clone(),a[v]=a[v-1].clone(),o.crossVectors(i[v-1],i[v]),o.length()>Number.EPSILON){o.normalize();let y=Math.acos(_t(i[v-1].dot(i[v]),-1,1));s[v].applyMatrix4(c.makeRotationAxis(o,y))}a[v].crossVectors(i[v],s[v])}if(t===!0){let v=Math.acos(_t(s[0].dot(s[e]),-1,1));v/=e,i[0].dot(o.crossVectors(s[0],s[e]))>0&&(v=-v);for(let y=1;y<=e;y++)s[y].applyMatrix4(c.makeRotationAxis(i[y],v*y)),a[y].crossVectors(i[y],s[y])}return{tangents:i,normals:s,binormals:a}}clone(){return new this.constructor().copy(this)}copy(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}toJSON(){let e={metadata:{version:4.7,type:"Curve",generator:"Curve.toJSON"}};return e.arcLengthDivisions=this.arcLengthDivisions,e.type=this.type,e}fromJSON(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}},la=class extends ri{constructor(e=0,t=0,n=1,i=1,s=0,a=2*Math.PI,o=!1,c=0){super(),this.isEllipseCurve=!0,this.type="EllipseCurve",this.aX=e,this.aY=t,this.xRadius=n,this.yRadius=i,this.aStartAngle=s,this.aEndAngle=a,this.aClockwise=o,this.aRotation=c}getPoint(e,t=new Re){let n=t,i=2*Math.PI,s=this.aEndAngle-this.aStartAngle,a=Math.abs(s)<Number.EPSILON;for(;s<0;)s+=i;for(;s>i;)s-=i;s<Number.EPSILON&&(s=a?0:i),this.aClockwise!==!0||a||(s===i?s=-i:s-=i);let o=this.aStartAngle+e*s,c=this.aX+this.xRadius*Math.cos(o),l=this.aY+this.yRadius*Math.sin(o);if(this.aRotation!==0){let d=Math.cos(this.aRotation),p=Math.sin(this.aRotation),_=c-this.aX,v=l-this.aY;c=_*d-v*p+this.aX,l=_*p+v*d+this.aY}return n.set(c,l)}copy(e){return super.copy(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}toJSON(){let e=super.toJSON();return e.aX=this.aX,e.aY=this.aY,e.xRadius=this.xRadius,e.yRadius=this.yRadius,e.aStartAngle=this.aStartAngle,e.aEndAngle=this.aEndAngle,e.aClockwise=this.aClockwise,e.aRotation=this.aRotation,e}fromJSON(e){return super.fromJSON(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}},tc=class extends la{constructor(e,t,n,i,s,a){super(e,t,n,n,i,s,a),this.isArcCurve=!0,this.type="ArcCurve"}};function Md(){let r=0,e=0,t=0,n=0;function i(s,a,o,c){r=s,e=o,t=-3*s+3*a-2*o-c,n=2*s-2*a+o+c}return{initCatmullRom:function(s,a,o,c,l){i(a,o,l*(o-s),l*(c-a))},initNonuniformCatmullRom:function(s,a,o,c,l,d,p){let _=(a-s)/l-(o-s)/(l+d)+(o-a)/d,v=(o-a)/d-(c-a)/(d+p)+(c-o)/p;_*=d,v*=d,i(a,o,_,v)},calc:function(s){let a=s*s;return r+e*s+t*a+n*(a*s)}}}var Ll=new L,Qh=new Md,eu=new Md,tu=new Md,is=class extends ri{constructor(e=[],t=!1,n="centripetal",i=.5){super(),this.isCatmullRomCurve3=!0,this.type="CatmullRomCurve3",this.points=e,this.closed=t,this.curveType=n,this.tension=i}getPoint(e,t=new L){let n=t,i=this.points,s=i.length,a=(s-(this.closed?0:1))*e,o,c,l=Math.floor(a),d=a-l;this.closed?l+=l>0?0:(Math.floor(Math.abs(l)/s)+1)*s:d===0&&l===s-1&&(l=s-2,d=1),this.closed||l>0?o=i[(l-1)%s]:(Ll.subVectors(i[0],i[1]).add(i[0]),o=Ll);let p=i[l%s],_=i[(l+1)%s];if(this.closed||l+2<s?c=i[(l+2)%s]:(Ll.subVectors(i[s-1],i[s-2]).add(i[s-1]),c=Ll),this.curveType==="centripetal"||this.curveType==="chordal"){let v=this.curveType==="chordal"?.5:.25,y=Math.pow(o.distanceToSquared(p),v),x=Math.pow(p.distanceToSquared(_),v),h=Math.pow(_.distanceToSquared(c),v);x<1e-4&&(x=1),y<1e-4&&(y=x),h<1e-4&&(h=x),Qh.initNonuniformCatmullRom(o.x,p.x,_.x,c.x,y,x,h),eu.initNonuniformCatmullRom(o.y,p.y,_.y,c.y,y,x,h),tu.initNonuniformCatmullRom(o.z,p.z,_.z,c.z,y,x,h)}else this.curveType==="catmullrom"&&(Qh.initCatmullRom(o.x,p.x,_.x,c.x,this.tension),eu.initCatmullRom(o.y,p.y,_.y,c.y,this.tension),tu.initCatmullRom(o.z,p.z,_.z,c.z,this.tension));return n.set(Qh.calc(d),eu.calc(d),tu.calc(d)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e.closed=this.closed,e.curveType=this.curveType,e.tension=this.tension,e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new L().fromArray(i))}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}};function tf(r,e,t,n,i){let s=.5*(n-e),a=.5*(i-t),o=r*r;return(2*t-2*n+s+a)*(r*o)+(-3*t+3*n-2*s-a)*o+s*r+t}function Qa(r,e,t,n){return function(i,s){let a=1-i;return a*a*s}(r,e)+function(i,s){return 2*(1-i)*i*s}(r,t)+function(i,s){return i*i*s}(r,n)}function eo(r,e,t,n,i){return function(s,a){let o=1-s;return o*o*o*a}(r,e)+function(s,a){let o=1-s;return 3*o*o*s*a}(r,t)+function(s,a){return 3*(1-s)*s*s*a}(r,n)+function(s,a){return s*s*s*a}(r,i)}var go=class extends ri{constructor(e=new Re,t=new Re,n=new Re,i=new Re){super(),this.isCubicBezierCurve=!0,this.type="CubicBezierCurve",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new Re){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(eo(e,i.x,s.x,a.x,o.x),eo(e,i.y,s.y,a.y,o.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},nc=class extends ri{constructor(e=new L,t=new L,n=new L,i=new L){super(),this.isCubicBezierCurve3=!0,this.type="CubicBezierCurve3",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new L){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(eo(e,i.x,s.x,a.x,o.x),eo(e,i.y,s.y,a.y,o.y),eo(e,i.z,s.z,a.z,o.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},vo=class extends ri{constructor(e=new Re,t=new Re){super(),this.isLineCurve=!0,this.type="LineCurve",this.v1=e,this.v2=t}getPoint(e,t=new Re){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new Re){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},ic=class extends ri{constructor(e=new L,t=new L){super(),this.isLineCurve3=!0,this.type="LineCurve3",this.v1=e,this.v2=t}getPoint(e,t=new L){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new L){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},_o=class extends ri{constructor(e=new Re,t=new Re,n=new Re){super(),this.isQuadraticBezierCurve=!0,this.type="QuadraticBezierCurve",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new Re){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Qa(e,i.x,s.x,a.x),Qa(e,i.y,s.y,a.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},rs=class extends ri{constructor(e=new L,t=new L,n=new L){super(),this.isQuadraticBezierCurve3=!0,this.type="QuadraticBezierCurve3",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new L){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(Qa(e,i.x,s.x,a.x),Qa(e,i.y,s.y,a.y),Qa(e,i.z,s.z,a.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},xo=class extends ri{constructor(e=[]){super(),this.isSplineCurve=!0,this.type="SplineCurve",this.points=e}getPoint(e,t=new Re){let n=t,i=this.points,s=(i.length-1)*e,a=Math.floor(s),o=s-a,c=i[a===0?a:a-1],l=i[a],d=i[a>i.length-2?i.length-1:a+1],p=i[a>i.length-3?i.length-1:a+2];return n.set(tf(o,c.x,l.x,d.x,p.x),tf(o,c.y,l.y,d.y,p.y)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new Re().fromArray(i))}return this}},rc=Object.freeze({__proto__:null,ArcCurve:tc,CatmullRomCurve3:is,CubicBezierCurve:go,CubicBezierCurve3:nc,EllipseCurve:la,LineCurve:vo,LineCurve3:ic,QuadraticBezierCurve:_o,QuadraticBezierCurve3:rs,SplineCurve:xo}),sc=class extends ri{constructor(){super(),this.type="CurvePath",this.curves=[],this.autoClose=!1}add(e){this.curves.push(e)}closePath(){let e=this.curves[0].getPoint(0),t=this.curves[this.curves.length-1].getPoint(1);if(!e.equals(t)){let n=e.isVector2===!0?"LineCurve":"LineCurve3";this.curves.push(new rc[n](t,e))}return this}getPoint(e,t){let n=e*this.getLength(),i=this.getCurveLengths(),s=0;for(;s<i.length;){if(i[s]>=n){let a=i[s]-n,o=this.curves[s],c=o.getLength(),l=c===0?0:1-a/c;return o.getPointAt(l,t)}s++}return null}getLength(){let e=this.getCurveLengths();return e[e.length-1]}updateArcLengths(){this.needsUpdate=!0,this.cacheLengths=null,this.getCurveLengths()}getCurveLengths(){if(this.cacheLengths&&this.cacheLengths.length===this.curves.length)return this.cacheLengths;let e=[],t=0;for(let n=0,i=this.curves.length;n<i;n++)t+=this.curves[n].getLength(),e.push(t);return this.cacheLengths=e,e}getSpacedPoints(e=40){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return this.autoClose&&t.push(t[0]),t}getPoints(e=12){let t=[],n;for(let i=0,s=this.curves;i<s.length;i++){let a=s[i],o=a.isEllipseCurve?2*e:a.isLineCurve||a.isLineCurve3?1:a.isSplineCurve?e*a.points.length:e,c=a.getPoints(o);for(let l=0;l<c.length;l++){let d=c[l];n&&n.equals(d)||(t.push(d),n=d)}}return this.autoClose&&t.length>1&&!t[t.length-1].equals(t[0])&&t.push(t[0]),t}copy(e){super.copy(e),this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(i.clone())}return this.autoClose=e.autoClose,this}toJSON(){let e=super.toJSON();e.autoClose=this.autoClose,e.curves=[];for(let t=0,n=this.curves.length;t<n;t++){let i=this.curves[t];e.curves.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.autoClose=e.autoClose,this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(new rc[i.type]().fromJSON(i))}return this}},yo=class extends sc{constructor(e){super(),this.type="Path",this.currentPoint=new Re,e&&this.setFromPoints(e)}setFromPoints(e){this.moveTo(e[0].x,e[0].y);for(let t=1,n=e.length;t<n;t++)this.lineTo(e[t].x,e[t].y);return this}moveTo(e,t){return this.currentPoint.set(e,t),this}lineTo(e,t){let n=new vo(this.currentPoint.clone(),new Re(e,t));return this.curves.push(n),this.currentPoint.set(e,t),this}quadraticCurveTo(e,t,n,i){let s=new _o(this.currentPoint.clone(),new Re(e,t),new Re(n,i));return this.curves.push(s),this.currentPoint.set(n,i),this}bezierCurveTo(e,t,n,i,s,a){let o=new go(this.currentPoint.clone(),new Re(e,t),new Re(n,i),new Re(s,a));return this.curves.push(o),this.currentPoint.set(s,a),this}splineThru(e){let t=[this.currentPoint.clone()].concat(e),n=new xo(t);return this.curves.push(n),this.currentPoint.copy(e[e.length-1]),this}arc(e,t,n,i,s,a){let o=this.currentPoint.x,c=this.currentPoint.y;return this.absarc(e+o,t+c,n,i,s,a),this}absarc(e,t,n,i,s,a){return this.absellipse(e,t,n,n,i,s,a),this}ellipse(e,t,n,i,s,a,o,c){let l=this.currentPoint.x,d=this.currentPoint.y;return this.absellipse(e+l,t+d,n,i,s,a,o,c),this}absellipse(e,t,n,i,s,a,o,c){let l=new la(e,t,n,i,s,a,o,c);if(this.curves.length>0){let p=l.getPoint(0);p.equals(this.currentPoint)||this.lineTo(p.x,p.y)}this.curves.push(l);let d=l.getPoint(1);return this.currentPoint.copy(d),this}copy(e){return super.copy(e),this.currentPoint.copy(e.currentPoint),this}toJSON(){let e=super.toJSON();return e.currentPoint=this.currentPoint.toArray(),e}fromJSON(e){return super.fromJSON(e),this.currentPoint.fromArray(e.currentPoint),this}},Mo=class extends yo{constructor(e){super(e),this.uuid=fs(),this.type="Shape",this.holes=[]}getPointsHoles(e){let t=[];for(let n=0,i=this.holes.length;n<i;n++)t[n]=this.holes[n].getPoints(e);return t}extractPoints(e){return{shape:this.getPoints(e),holes:this.getPointsHoles(e)}}copy(e){super.copy(e),this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.uuid=this.uuid,e.holes=[];for(let t=0,n=this.holes.length;t<n;t++){let i=this.holes[t];e.holes.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.uuid=e.uuid,this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(new yo().fromJSON(i))}return this}};function z0(r,e,t=2){let n=e&&e.length,i=n?e[0]*t:r.length,s=nf(r,0,i,t,!0),a=[];if(!s||s.next===s.prev)return a;let o,c,l;if(n&&(s=function(d,p,_,v){let y=[];for(let x=0,h=p.length;x<h;x++){let f=nf(d,p[x]*v,x<h-1?p[x+1]*v:d.length,v,!1);f===f.next&&(f.steiner=!0),y.push(q0(f))}y.sort(W0);for(let x=0;x<y.length;x++)_=j0(y[x],_);return _}(r,e,s,t)),r.length>80*t){o=r[0],c=r[1];let d=o,p=c;for(let _=t;_<i;_+=t){let v=r[_],y=r[_+1];v<o&&(o=v),y<c&&(c=y),v>d&&(d=v),y>p&&(p=y)}l=Math.max(d-o,p-c),l=l!==0?32767/l:0}return bo(s,a,t,o,c,l,0),a}function nf(r,e,t,n,i){let s;if(i===function(a,o,c,l){let d=0;for(let p=o,_=c-l;p<c;p+=l)d+=(a[_]-a[p])*(a[p+1]+a[_+1]),_=p;return d}(r,e,t,n)>0)for(let a=e;a<t;a+=n)s=rf(a/n|0,r[a],r[a+1],s);else for(let a=t-n;a>=e;a-=n)s=rf(a/n|0,r[a],r[a+1],s);return s&&ca(s,s.next)&&(Eo(s),s=s.next),s}function ss(r,e){if(!r)return r;e||(e=r);let t,n=r;do if(t=!1,n.steiner||!ca(n,n.next)&&Zt(n.prev,n,n.next)!==0)n=n.next;else{if(Eo(n),n=e=n.prev,n===n.next)break;t=!0}while(t||n!==e);return e}function bo(r,e,t,n,i,s,a){if(!r)return;!a&&s&&function(c,l,d,p){let _=c;do _.z===0&&(_.z=du(_.x,_.y,l,d,p)),_.prevZ=_.prev,_.nextZ=_.next,_=_.next;while(_!==c);_.prevZ.nextZ=null,_.prevZ=null,function(v){let y,x=1;do{let h,f=v;v=null;let g=null;for(y=0;f;){y++;let S=f,w=0;for(let P=0;P<x&&(w++,S=S.nextZ,S);P++);let C=x;for(;w>0||C>0&&S;)w!==0&&(C===0||!S||f.z<=S.z)?(h=f,f=f.nextZ,w--):(h=S,S=S.nextZ,C--),g?g.nextZ=h:v=h,h.prevZ=g,g=h;f=S}g.nextZ=null,x*=2}while(y>1)}(_)}(r,n,i,s);let o=r;for(;r.prev!==r.next;){let c=r.prev,l=r.next;if(s?H0(r,n,i,s):k0(r))e.push(c.i,r.i,l.i),Eo(r),r=l.next,o=l.next;else if((r=l)===o){a?a===1?bo(r=G0(ss(r),e),e,t,n,i,s,2):a===2&&V0(r,e,t,n,i,s):bo(ss(r),e,t,n,i,s,1);break}}}function k0(r){let e=r.prev,t=r,n=r.next;if(Zt(e,t,n)>=0)return!1;let i=e.x,s=t.x,a=n.x,o=e.y,c=t.y,l=n.y,d=Math.min(i,s,a),p=Math.min(o,c,l),_=Math.max(i,s,a),v=Math.max(o,c,l),y=n.next;for(;y!==e;){if(y.x>=d&&y.x<=_&&y.y>=p&&y.y<=v&&Ka(i,o,s,c,a,l,y.x,y.y)&&Zt(y.prev,y,y.next)>=0)return!1;y=y.next}return!0}function H0(r,e,t,n){let i=r.prev,s=r,a=r.next;if(Zt(i,s,a)>=0)return!1;let o=i.x,c=s.x,l=a.x,d=i.y,p=s.y,_=a.y,v=Math.min(o,c,l),y=Math.min(d,p,_),x=Math.max(o,c,l),h=Math.max(d,p,_),f=du(v,y,e,t,n),g=du(x,h,e,t,n),S=r.prevZ,w=r.nextZ;for(;S&&S.z>=f&&w&&w.z<=g;){if(S.x>=v&&S.x<=x&&S.y>=y&&S.y<=h&&S!==i&&S!==a&&Ka(o,d,c,p,l,_,S.x,S.y)&&Zt(S.prev,S,S.next)>=0||(S=S.prevZ,w.x>=v&&w.x<=x&&w.y>=y&&w.y<=h&&w!==i&&w!==a&&Ka(o,d,c,p,l,_,w.x,w.y)&&Zt(w.prev,w,w.next)>=0))return!1;w=w.nextZ}for(;S&&S.z>=f;){if(S.x>=v&&S.x<=x&&S.y>=y&&S.y<=h&&S!==i&&S!==a&&Ka(o,d,c,p,l,_,S.x,S.y)&&Zt(S.prev,S,S.next)>=0)return!1;S=S.prevZ}for(;w&&w.z<=g;){if(w.x>=v&&w.x<=x&&w.y>=y&&w.y<=h&&w!==i&&w!==a&&Ka(o,d,c,p,l,_,w.x,w.y)&&Zt(w.prev,w,w.next)>=0)return!1;w=w.nextZ}return!0}function G0(r,e){let t=r;do{let n=t.prev,i=t.next.next;!ca(n,i)&&rm(n,t,t.next,i)&&So(n,i)&&So(i,n)&&(e.push(n.i,t.i,i.i),Eo(t),Eo(t.next),t=r=i),t=t.next}while(t!==r);return ss(t)}function V0(r,e,t,n,i,s){let a=r;do{let o=a.next.next;for(;o!==a.prev;){if(a.i!==o.i&&Y0(a,o)){let c=sm(a,o);return a=ss(a,a.next),c=ss(c,c.next),bo(a,e,t,n,i,s,0),void bo(c,e,t,n,i,s,0)}o=o.next}a=a.next}while(a!==r)}function W0(r,e){let t=r.x-e.x;return t===0&&(t=r.y-e.y,t===0)&&(t=(r.next.y-r.y)/(r.next.x-r.x)-(e.next.y-e.y)/(e.next.x-e.x)),t}function j0(r,e){let t=function(i,s){let a=s,o=i.x,c=i.y,l,d=-1/0;if(ca(i,a))return a;do{if(ca(i,a.next))return a.next;if(c<=a.y&&c>=a.next.y&&a.next.y!==a.y){let x=a.x+(c-a.y)*(a.next.x-a.x)/(a.next.y-a.y);if(x<=o&&x>d&&(d=x,l=a.x<a.next.x?a:a.next,x===o))return l}a=a.next}while(a!==s);if(!l)return null;let p=l,_=l.x,v=l.y,y=1/0;a=l;do{if(o>=a.x&&a.x>=_&&o!==a.x&&im(c<v?o:d,c,_,v,c<v?d:o,c,a.x,a.y)){let x=Math.abs(c-a.y)/(o-a.x);So(a,i)&&(x<y||x===y&&(a.x>l.x||a.x===l.x&&X0(l,a)))&&(l=a,y=x)}a=a.next}while(a!==p);return l}(r,e);if(!t)return e;let n=sm(t,r);return ss(n,n.next),ss(t,t.next)}function X0(r,e){return Zt(r.prev,r,e.prev)<0&&Zt(e.next,r,r.next)<0}function du(r,e,t,n,i){return(r=1431655765&((r=858993459&((r=252645135&((r=16711935&((r=(r-t)*i|0)|r<<8))|r<<4))|r<<2))|r<<1))|(e=1431655765&((e=858993459&((e=252645135&((e=16711935&((e=(e-n)*i|0)|e<<8))|e<<4))|e<<2))|e<<1))<<1}function q0(r){let e=r,t=r;do(e.x<t.x||e.x===t.x&&e.y<t.y)&&(t=e),e=e.next;while(e!==r);return t}function im(r,e,t,n,i,s,a,o){return(i-a)*(e-o)>=(r-a)*(s-o)&&(r-a)*(n-o)>=(t-a)*(e-o)&&(t-a)*(s-o)>=(i-a)*(n-o)}function Ka(r,e,t,n,i,s,a,o){return!(r===a&&e===o)&&im(r,e,t,n,i,s,a,o)}function Y0(r,e){return r.next.i!==e.i&&r.prev.i!==e.i&&!function(t,n){let i=t;do{if(i.i!==t.i&&i.next.i!==t.i&&i.i!==n.i&&i.next.i!==n.i&&rm(i,i.next,t,n))return!0;i=i.next}while(i!==t);return!1}(r,e)&&(So(r,e)&&So(e,r)&&function(t,n){let i=t,s=!1,a=(t.x+n.x)/2,o=(t.y+n.y)/2;do i.y>o!=i.next.y>o&&i.next.y!==i.y&&a<(i.next.x-i.x)*(o-i.y)/(i.next.y-i.y)+i.x&&(s=!s),i=i.next;while(i!==t);return s}(r,e)&&(Zt(r.prev,r,e.prev)||Zt(r,e.prev,e))||ca(r,e)&&Zt(r.prev,r,r.next)>0&&Zt(e.prev,e,e.next)>0)}function Zt(r,e,t){return(e.y-r.y)*(t.x-e.x)-(e.x-r.x)*(t.y-e.y)}function ca(r,e){return r.x===e.x&&r.y===e.y}function rm(r,e,t,n){let i=Ul(Zt(r,e,t)),s=Ul(Zt(r,e,n)),a=Ul(Zt(t,n,r)),o=Ul(Zt(t,n,e));return i!==s&&a!==o||!(i!==0||!Dl(r,t,e))||!(s!==0||!Dl(r,n,e))||!(a!==0||!Dl(t,r,n))||!(o!==0||!Dl(t,e,n))}function Dl(r,e,t){return e.x<=Math.max(r.x,t.x)&&e.x>=Math.min(r.x,t.x)&&e.y<=Math.max(r.y,t.y)&&e.y>=Math.min(r.y,t.y)}function Ul(r){return r>0?1:r<0?-1:0}function So(r,e){return Zt(r.prev,r,r.next)<0?Zt(r,e,r.next)>=0&&Zt(r,r.prev,e)>=0:Zt(r,e,r.prev)<0||Zt(r,r.next,e)<0}function sm(r,e){let t=pu(r.i,r.x,r.y),n=pu(e.i,e.x,e.y),i=r.next,s=e.prev;return r.next=e,e.prev=r,t.next=i,i.prev=t,n.next=t,t.prev=n,s.next=n,n.prev=s,n}function rf(r,e,t,n){let i=pu(r,e,t);return n?(i.next=n.next,i.prev=n,n.next.prev=i,n.next=i):(i.prev=i,i.next=i),i}function Eo(r){r.next.prev=r.prev,r.prev.next=r.next,r.prevZ&&(r.prevZ.nextZ=r.nextZ),r.nextZ&&(r.nextZ.prevZ=r.prevZ)}function pu(r,e,t){return{i:r,x:e,y:t,prev:null,next:null,z:0,prevZ:null,nextZ:null,steiner:!1}}var fu=class{static triangulate(e,t,n=2){return z0(e,t,n)}},Hi=class r{static area(e){let t=e.length,n=0;for(let i=t-1,s=0;s<t;i=s++)n+=e[i].x*e[s].y-e[s].x*e[i].y;return .5*n}static isClockWise(e){return r.area(e)<0}static triangulateShape(e,t){let n=[],i=[],s=[];sf(e),af(n,e);let a=e.length;t.forEach(sf);for(let c=0;c<t.length;c++)i.push(a),a+=t[c].length,af(n,t[c]);let o=fu.triangulate(n,i);for(let c=0;c<o.length;c+=3)s.push(o.slice(c,c+3));return s}};function sf(r){let e=r.length;e>2&&r[e-1].equals(r[0])&&r.pop()}function af(r,e){for(let t=0;t<e.length;t++)r.push(e[t].x),r.push(e[t].y)}var ac=class r extends Tt{constructor(e=new Mo([new Re(.5,.5),new Re(-.5,.5),new Re(-.5,-.5),new Re(.5,-.5)]),t={}){super(),this.type="ExtrudeGeometry",this.parameters={shapes:e,options:t},e=Array.isArray(e)?e:[e];let n=this,i=[],s=[];for(let o=0,c=e.length;o<c;o++)a(e[o]);function a(o){let c=[],l=t.curveSegments!==void 0?t.curveSegments:12,d=t.steps!==void 0?t.steps:1,p=t.depth!==void 0?t.depth:1,_=t.bevelEnabled===void 0||t.bevelEnabled,v=t.bevelThickness!==void 0?t.bevelThickness:.2,y=t.bevelSize!==void 0?t.bevelSize:v-.1,x=t.bevelOffset!==void 0?t.bevelOffset:0,h=t.bevelSegments!==void 0?t.bevelSegments:3,f=t.extrudePath,g=t.UVGenerator!==void 0?t.UVGenerator:Z0,S,w,C,P,H,q=!1;if(f){S=f.getSpacedPoints(d),q=!0,_=!1;let Y=!!f.isCatmullRomCurve3&&f.closed;w=f.computeFrenetFrames(d,Y),C=new L,P=new L,H=new L}_||(h=0,v=0,y=0,x=0);let F=o.extractPoints(l),ie=F.shape,oe=F.holes;if(!Hi.isClockWise(ie)){ie=ie.reverse();for(let Y=0,R=oe.length;Y<R;Y++){let z=oe[Y];Hi.isClockWise(z)&&(oe[Y]=z.reverse())}}function ae(Y){let R=10000000000000001e-36,z=Y[0];for(let K=1;K<=Y.length;K++){let ee=K%Y.length,xe=Y[ee],ve=xe.x-z.x,te=xe.y-z.y,A=ve*ve+te*te,X=Math.max(Math.abs(xe.x),Math.abs(xe.y),Math.abs(z.x),Math.abs(z.y));A<=R*X*X?(Y.splice(ee,1),K--):z=xe}}ae(ie),oe.forEach(ae);let se=oe.length,re=ie;for(let Y=0;Y<se;Y++){let R=oe[Y];ie=ie.concat(R)}function ce(Y,R,z){return R||ut("ExtrudeGeometry: vec does not exist"),Y.clone().addScaledVector(R,z)}let ge=ie.length;function Q(Y,R,z){let K,ee,xe,ve=Y.x-R.x,te=Y.y-R.y,A=z.x-Y.x,X=z.y-Y.y,I=ve*ve+te*te,k=ve*X-te*A;if(Math.abs(k)>Number.EPSILON){let V=Math.sqrt(I),O=Math.sqrt(A*A+X*X),ne=R.x-te/V,G=R.y+ve/V,Me=((z.x-X/O-ne)*X-(z.y+A/O-G)*A)/(ve*X-te*A);K=ne+ve*Me-Y.x,ee=G+te*Me-Y.y;let ye=K*K+ee*ee;if(ye<=2)return new Re(K,ee);xe=Math.sqrt(ye/2)}else{let V=!1;ve>Number.EPSILON?A>Number.EPSILON&&(V=!0):ve<-Number.EPSILON?A<-Number.EPSILON&&(V=!0):Math.sign(te)===Math.sign(X)&&(V=!0),V?(K=-te,ee=ve,xe=Math.sqrt(I)):(K=ve,ee=te,xe=Math.sqrt(I/2))}return new Re(K/xe,ee/xe)}let de=[];for(let Y=0,R=re.length,z=R-1,K=Y+1;Y<R;Y++,z++,K++)z===R&&(z=0),K===R&&(K=0),de[Y]=Q(re[Y],re[z],re[K]);let _e=[],He,be,Ne=de.concat();for(let Y=0,R=se;Y<R;Y++){let z=oe[Y];He=[];for(let K=0,ee=z.length,xe=ee-1,ve=K+1;K<ee;K++,xe++,ve++)xe===ee&&(xe=0),ve===ee&&(ve=0),He[K]=Q(z[K],z[xe],z[ve]);_e.push(He),Ne=Ne.concat(He)}if(h===0)be=Hi.triangulateShape(re,oe);else{let Y=[],R=[];for(let z=0;z<h;z++){let K=z/h,ee=v*Math.cos(K*Math.PI/2),xe=y*Math.sin(K*Math.PI/2)+x;for(let ve=0,te=re.length;ve<te;ve++){let A=ce(re[ve],de[ve],xe);qe(A.x,A.y,-ee),K===0&&Y.push(A)}for(let ve=0,te=se;ve<te;ve++){let A=oe[ve];He=_e[ve];let X=[];for(let I=0,k=A.length;I<k;I++){let V=ce(A[I],He[I],xe);qe(V.x,V.y,-ee),K===0&&X.push(V)}K===0&&R.push(X)}}be=Hi.triangulateShape(Y,R)}let Se=be.length,Pe=y+x;for(let Y=0;Y<ge;Y++){let R=_?ce(ie[Y],Ne[Y],Pe):ie[Y];q?(P.copy(w.normals[0]).multiplyScalar(R.x),C.copy(w.binormals[0]).multiplyScalar(R.y),H.copy(S[0]).add(P).add(C),qe(H.x,H.y,H.z)):qe(R.x,R.y,0)}for(let Y=1;Y<=d;Y++)for(let R=0;R<ge;R++){let z=_?ce(ie[R],Ne[R],Pe):ie[R];q?(P.copy(w.normals[Y]).multiplyScalar(z.x),C.copy(w.binormals[Y]).multiplyScalar(z.y),H.copy(S[Y]).add(P).add(C),qe(H.x,H.y,H.z)):qe(z.x,z.y,p/d*Y)}for(let Y=h-1;Y>=0;Y--){let R=Y/h,z=v*Math.cos(R*Math.PI/2),K=y*Math.sin(R*Math.PI/2)+x;for(let ee=0,xe=re.length;ee<xe;ee++){let ve=ce(re[ee],de[ee],K);qe(ve.x,ve.y,p+z)}for(let ee=0,xe=oe.length;ee<xe;ee++){let ve=oe[ee];He=_e[ee];for(let te=0,A=ve.length;te<A;te++){let X=ce(ve[te],He[te],K);q?qe(X.x,X.y+S[d-1].y,S[d-1].x+z):qe(X.x,X.y,p+z)}}}function De(Y,R){let z=Y.length;for(;--z>=0;){let K=z,ee=z-1;ee<0&&(ee=Y.length-1);for(let xe=0,ve=d+2*h;xe<ve;xe++){let te=ge*xe,A=ge*(xe+1);U(R+K+te,R+ee+te,R+ee+A,R+K+A)}}}function qe(Y,R,z){c.push(Y),c.push(R),c.push(z)}function Ze(Y,R,z){D(Y),D(R),D(z);let K=i.length/3,ee=g.generateTopUV(n,i,K-3,K-2,K-1);$(ee[0]),$(ee[1]),$(ee[2])}function U(Y,R,z,K){D(Y),D(R),D(K),D(R),D(z),D(K);let ee=i.length/3,xe=g.generateSideWallUV(n,i,ee-6,ee-3,ee-2,ee-1);$(xe[0]),$(xe[1]),$(xe[3]),$(xe[1]),$(xe[2]),$(xe[3])}function D(Y){i.push(c[3*Y+0]),i.push(c[3*Y+1]),i.push(c[3*Y+2])}function $(Y){s.push(Y.x),s.push(Y.y)}(function(){let Y=i.length/3;if(_){let R=0,z=ge*R;for(let K=0;K<Se;K++){let ee=be[K];Ze(ee[2]+z,ee[1]+z,ee[0]+z)}R=d+2*h,z=ge*R;for(let K=0;K<Se;K++){let ee=be[K];Ze(ee[0]+z,ee[1]+z,ee[2]+z)}}else{for(let R=0;R<Se;R++){let z=be[R];Ze(z[2],z[1],z[0])}for(let R=0;R<Se;R++){let z=be[R];Ze(z[0]+ge*d,z[1]+ge*d,z[2]+ge*d)}}n.addGroup(Y,i.length/3-Y,0)})(),function(){let Y=i.length/3,R=0;De(re,R),R+=re.length;for(let z=0,K=oe.length;z<K;z++){let ee=oe[z];De(ee,R),R+=ee.length}n.addGroup(Y,i.length/3-Y,1)}()}this.setAttribute("position",new tt(i,3)),this.setAttribute("uv",new tt(s,2)),this.computeVertexNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n,i){if(i.shapes=[],Array.isArray(t))for(let s=0,a=t.length;s<a;s++){let o=t[s];i.shapes.push(o.uuid)}else i.shapes.push(t.uuid);return i.options=Object.assign({},n),n.extrudePath!==void 0&&(i.options.extrudePath=n.extrudePath.toJSON()),i}(this.parameters.shapes,this.parameters.options,e)}static fromJSON(e,t){let n=[];for(let s=0,a=e.shapes.length;s<a;s++){let o=t[e.shapes[s]];n.push(o)}let i=e.options.extrudePath;return i!==void 0&&(e.options.extrudePath=new rc[i.type]().fromJSON(i)),new r(n,e.options)}},Z0={generateTopUV:function(r,e,t,n,i){let s=e[3*t],a=e[3*t+1],o=e[3*n],c=e[3*n+1],l=e[3*i],d=e[3*i+1];return[new Re(s,a),new Re(o,c),new Re(l,d)]},generateSideWallUV:function(r,e,t,n,i,s){let a=e[3*t],o=e[3*t+1],c=e[3*t+2],l=e[3*n],d=e[3*n+1],p=e[3*n+2],_=e[3*i],v=e[3*i+1],y=e[3*i+2],x=e[3*s],h=e[3*s+1],f=e[3*s+2];return Math.abs(o-d)<Math.abs(a-l)?[new Re(a,1-c),new Re(l,1-p),new Re(_,1-y),new Re(x,1-f)]:[new Re(o,1-c),new Re(d,1-p),new Re(v,1-y),new Re(h,1-f)]}},oc=class r extends Dr{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2;super([-1,n,0,1,n,0,-1,-n,0,1,-n,0,0,-1,n,0,1,n,0,-1,-n,0,1,-n,n,0,-1,n,0,1,-n,0,-1,-n,0,1],[0,11,5,0,5,1,0,1,7,0,7,10,0,10,11,1,5,9,5,11,4,11,10,2,10,7,6,7,1,8,3,9,4,3,4,2,3,2,6,3,6,8,3,8,9,4,9,5,2,4,11,6,2,10,8,6,7,9,8,1],e,t),this.type="IcosahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},lc=class r extends Tt{constructor(e=[new Re(0,-.5),new Re(.5,0),new Re(0,.5)],t=12,n=0,i=2*Math.PI){super(),this.type="LatheGeometry",this.parameters={points:e,segments:t,phiStart:n,phiLength:i},t=Math.floor(t),i=_t(i,0,2*Math.PI);let s=[],a=[],o=[],c=[],l=[],d=1/t,p=new L,_=new Re,v=new L,y=new L,x=new L,h=0,f=0;for(let g=0;g<=e.length-1;g++)switch(g){case 0:h=e[g+1].x-e[g].x,f=e[g+1].y-e[g].y,v.x=1*f,v.y=-h,v.z=0*f,x.copy(v),v.normalize(),c.push(v.x,v.y,v.z);break;case e.length-1:c.push(x.x,x.y,x.z);break;default:h=e[g+1].x-e[g].x,f=e[g+1].y-e[g].y,v.x=1*f,v.y=-h,v.z=0*f,y.copy(v),v.x+=x.x,v.y+=x.y,v.z+=x.z,v.normalize(),c.push(v.x,v.y,v.z),x.copy(y)}for(let g=0;g<=t;g++){let S=n+g*d*i,w=Math.sin(S),C=Math.cos(S);for(let P=0;P<=e.length-1;P++){p.x=e[P].x*w,p.y=e[P].y,p.z=e[P].x*C,a.push(p.x,p.y,p.z),_.x=g/t,_.y=P/(e.length-1),o.push(_.x,_.y);let H=c[3*P+0]*w,q=c[3*P+1],F=c[3*P+0]*C;l.push(H,q,F)}}for(let g=0;g<t;g++)for(let S=0;S<e.length-1;S++){let w=S+g*e.length,C=w,P=w+e.length,H=w+e.length+1,q=w+1;s.push(C,P,q),s.push(H,q,P)}this.setIndex(s),this.setAttribute("position",new tt(a,3)),this.setAttribute("uv",new tt(o,2)),this.setAttribute("normal",new tt(l,3))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.points,e.segments,e.phiStart,e.phiLength)}},cc=class r extends Dr{constructor(e=1,t=0){super([1,0,0,-1,0,0,0,1,0,0,-1,0,0,0,1,0,0,-1],[0,2,4,0,4,3,0,3,5,0,5,2,1,2,5,1,5,3,1,3,4,1,4,2],e,t),this.type="OctahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},kn=class r extends Tt{constructor(e=1,t=1,n=1,i=1){super(),this.type="PlaneGeometry",this.parameters={width:e,height:t,widthSegments:n,heightSegments:i};let s=e/2,a=t/2,o=Math.floor(n),c=Math.floor(i),l=o+1,d=c+1,p=e/o,_=t/c,v=[],y=[],x=[],h=[];for(let f=0;f<d;f++){let g=f*_-a;for(let S=0;S<l;S++){let w=S*p-s;y.push(w,-g,0),x.push(0,0,1),h.push(S/o),h.push(1-f/c)}}for(let f=0;f<c;f++)for(let g=0;g<o;g++){let S=g+l*f,w=g+l*(f+1),C=g+1+l*(f+1),P=g+1+l*f;v.push(S,w,P),v.push(w,C,P)}this.setIndex(v),this.setAttribute("position",new tt(y,3)),this.setAttribute("normal",new tt(x,3)),this.setAttribute("uv",new tt(h,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.widthSegments,e.heightSegments)}},hc=class r extends Tt{constructor(e=.5,t=1,n=32,i=1,s=0,a=2*Math.PI){super(),this.type="RingGeometry",this.parameters={innerRadius:e,outerRadius:t,thetaSegments:n,phiSegments:i,thetaStart:s,thetaLength:a},n=Math.max(3,n);let o=[],c=[],l=[],d=[],p=e,_=(t-e)/(i=Math.max(1,i)),v=new L,y=new Re;for(let x=0;x<=i;x++){for(let h=0;h<=n;h++){let f=s+h/n*a;v.x=p*Math.cos(f),v.y=p*Math.sin(f),c.push(v.x,v.y,v.z),l.push(0,0,1),y.x=(v.x/t+1)/2,y.y=(v.y/t+1)/2,d.push(y.x,y.y)}p+=_}for(let x=0;x<i;x++){let h=x*(n+1);for(let f=0;f<n;f++){let g=f+h,S=g,w=g+n+1,C=g+n+2,P=g+1;o.push(S,w,P),o.push(w,C,P)}}this.setIndex(o),this.setAttribute("position",new tt(c,3)),this.setAttribute("normal",new tt(l,3)),this.setAttribute("uv",new tt(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.innerRadius,e.outerRadius,e.thetaSegments,e.phiSegments,e.thetaStart,e.thetaLength)}},uc=class r extends Tt{constructor(e=new Mo([new Re(0,.5),new Re(-.5,-.5),new Re(.5,-.5)]),t=12){super(),this.type="ShapeGeometry",this.parameters={shapes:e,curveSegments:t};let n=[],i=[],s=[],a=[],o=0,c=0;if(Array.isArray(e)===!1)l(e);else for(let d=0;d<e.length;d++)l(e[d]),this.addGroup(o,c,d),o+=c,c=0;function l(d){let p=i.length/3,_=d.extractPoints(t),v=_.shape,y=_.holes;Hi.isClockWise(v)===!1&&(v=v.reverse());for(let h=0,f=y.length;h<f;h++){let g=y[h];Hi.isClockWise(g)===!0&&(y[h]=g.reverse())}let x=Hi.triangulateShape(v,y);for(let h=0,f=y.length;h<f;h++){let g=y[h];v=v.concat(g)}for(let h=0,f=v.length;h<f;h++){let g=v[h];i.push(g.x,g.y,0),s.push(0,0,1),a.push(g.x,g.y)}for(let h=0,f=x.length;h<f;h++){let g=x[h],S=g[0]+p,w=g[1]+p,C=g[2]+p;n.push(S,w,C),c+=3}}this.setIndex(n),this.setAttribute("position",new tt(i,3)),this.setAttribute("normal",new tt(s,3)),this.setAttribute("uv",new tt(a,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n){if(n.shapes=[],Array.isArray(t))for(let i=0,s=t.length;i<s;i++){let a=t[i];n.shapes.push(a.uuid)}else n.shapes.push(t.uuid);return n}(this.parameters.shapes,e)}static fromJSON(e,t){let n=[];for(let i=0,s=e.shapes.length;i<s;i++){let a=t[e.shapes[i]];n.push(a)}return new r(n,e.curveSegments)}},dc=class r extends Tt{constructor(e=1,t=32,n=16,i=0,s=2*Math.PI,a=0,o=Math.PI){super(),this.type="SphereGeometry",this.parameters={radius:e,widthSegments:t,heightSegments:n,phiStart:i,phiLength:s,thetaStart:a,thetaLength:o},t=Math.max(3,Math.floor(t)),n=Math.max(2,Math.floor(n));let c=Math.min(a+o,Math.PI),l=0,d=[],p=new L,_=new L,v=[],y=[],x=[],h=[];for(let f=0;f<=n;f++){let g=[],S=f/n,w=0;f===0&&a===0?w=.5/t:f===n&&c===Math.PI&&(w=-.5/t);for(let C=0;C<=t;C++){let P=C/t;p.x=-e*Math.cos(i+P*s)*Math.sin(a+S*o),p.y=e*Math.cos(a+S*o),p.z=e*Math.sin(i+P*s)*Math.sin(a+S*o),y.push(p.x,p.y,p.z),_.copy(p).normalize(),x.push(_.x,_.y,_.z),h.push(P+w,1-S),g.push(l++)}d.push(g)}for(let f=0;f<n;f++)for(let g=0;g<t;g++){let S=d[f][g+1],w=d[f][g],C=d[f+1][g],P=d[f+1][g+1];(f!==0||a>0)&&v.push(S,w,P),(f!==n-1||c<Math.PI)&&v.push(w,C,P)}this.setIndex(v),this.setAttribute("position",new tt(y,3)),this.setAttribute("normal",new tt(x,3)),this.setAttribute("uv",new tt(h,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.widthSegments,e.heightSegments,e.phiStart,e.phiLength,e.thetaStart,e.thetaLength)}},pc=class r extends Dr{constructor(e=1,t=0){super([1,1,1,-1,-1,1,-1,1,-1,1,-1,-1],[2,1,0,0,3,2,1,3,0,2,3,1],e,t),this.type="TetrahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},fc=class r extends Tt{constructor(e=1,t=.4,n=12,i=48,s=2*Math.PI,a=0,o=2*Math.PI){super(),this.type="TorusGeometry",this.parameters={radius:e,tube:t,radialSegments:n,tubularSegments:i,arc:s,thetaStart:a,thetaLength:o},n=Math.floor(n),i=Math.floor(i);let c=[],l=[],d=[],p=[],_=new L,v=new L,y=new L;for(let x=0;x<=n;x++){let h=a+x/n*o;for(let f=0;f<=i;f++){let g=f/i*s;v.x=(e+t*Math.cos(h))*Math.cos(g),v.y=(e+t*Math.cos(h))*Math.sin(g),v.z=t*Math.sin(h),l.push(v.x,v.y,v.z),_.x=e*Math.cos(g),_.y=e*Math.sin(g),y.subVectors(v,_).normalize(),d.push(y.x,y.y,y.z),p.push(f/i),p.push(x/n)}}for(let x=1;x<=n;x++)for(let h=1;h<=i;h++){let f=(i+1)*x+h-1,g=(i+1)*(x-1)+h-1,S=(i+1)*(x-1)+h,w=(i+1)*x+h;c.push(f,g,w),c.push(g,S,w)}this.setIndex(c),this.setAttribute("position",new tt(l,3)),this.setAttribute("normal",new tt(d,3)),this.setAttribute("uv",new tt(p,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.radialSegments,e.tubularSegments,e.arc)}},mc=class r extends Tt{constructor(e=1,t=.4,n=64,i=8,s=2,a=3){super(),this.type="TorusKnotGeometry",this.parameters={radius:e,tube:t,tubularSegments:n,radialSegments:i,p:s,q:a},n=Math.floor(n),i=Math.floor(i);let o=[],c=[],l=[],d=[],p=new L,_=new L,v=new L,y=new L,x=new L,h=new L,f=new L;for(let S=0;S<=n;++S){let w=S/n*s*Math.PI*2;g(w,s,a,e,v),g(w+.01,s,a,e,y),h.subVectors(y,v),f.addVectors(y,v),x.crossVectors(h,f),f.crossVectors(x,h),x.normalize(),f.normalize();for(let C=0;C<=i;++C){let P=C/i*Math.PI*2,H=-t*Math.cos(P),q=t*Math.sin(P);p.x=v.x+(H*f.x+q*x.x),p.y=v.y+(H*f.y+q*x.y),p.z=v.z+(H*f.z+q*x.z),c.push(p.x,p.y,p.z),_.subVectors(p,v).normalize(),l.push(_.x,_.y,_.z),d.push(S/n),d.push(C/i)}}for(let S=1;S<=n;S++)for(let w=1;w<=i;w++){let C=(i+1)*(S-1)+(w-1),P=(i+1)*S+(w-1),H=(i+1)*S+w,q=(i+1)*(S-1)+w;o.push(C,P,q),o.push(P,H,q)}function g(S,w,C,P,H){let q=Math.cos(S),F=Math.sin(S),ie=C/w*S,oe=Math.cos(ie);H.x=P*(2+oe)*.5*q,H.y=P*(2+oe)*F*.5,H.z=P*Math.sin(ie)*.5}this.setIndex(o),this.setAttribute("position",new tt(c,3)),this.setAttribute("normal",new tt(l,3)),this.setAttribute("uv",new tt(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.tubularSegments,e.radialSegments,e.p,e.q)}},gc=class r extends Tt{constructor(e=new rs(new L(-1,-1,0),new L(-1,1,0),new L(1,1,0)),t=64,n=1,i=8,s=!1){super(),this.type="TubeGeometry",this.parameters={path:e,tubularSegments:t,radius:n,radialSegments:i,closed:s};let a=e.computeFrenetFrames(t,s);this.tangents=a.tangents,this.normals=a.normals,this.binormals=a.binormals;let o=new L,c=new L,l=new Re,d=new L,p=[],_=[],v=[],y=[];function x(h){d=e.getPointAt(h/t,d);let f=a.normals[h],g=a.binormals[h];for(let S=0;S<=i;S++){let w=S/i*Math.PI*2,C=Math.sin(w),P=-Math.cos(w);c.x=P*f.x+C*g.x,c.y=P*f.y+C*g.y,c.z=P*f.z+C*g.z,c.normalize(),_.push(c.x,c.y,c.z),o.x=d.x+n*c.x,o.y=d.y+n*c.y,o.z=d.z+n*c.z,p.push(o.x,o.y,o.z)}}(function(){for(let h=0;h<t;h++)x(h);x(s===!1?t:0),function(){for(let h=0;h<=t;h++)for(let f=0;f<=i;f++)l.x=h/t,l.y=f/i,v.push(l.x,l.y)}(),function(){for(let h=1;h<=t;h++)for(let f=1;f<=i;f++){let g=(i+1)*(h-1)+(f-1),S=(i+1)*h+(f-1),w=(i+1)*h+f,C=(i+1)*(h-1)+f;y.push(g,S,C),y.push(S,w,C)}}()})(),this.setIndex(y),this.setAttribute("position",new tt(p,3)),this.setAttribute("normal",new tt(_,3)),this.setAttribute("uv",new tt(v,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return e.path=this.parameters.path.toJSON(),e}static fromJSON(e){return new r(new rc[e.path.type]().fromJSON(e.path),e.tubularSegments,e.radius,e.radialSegments,e.closed)}},vc=class extends Tt{constructor(e=null){if(super(),this.type="WireframeGeometry",this.parameters={geometry:e},e!==null){let t=[],n=new Set,i=new L,s=new L;if(e.index!==null){let a=e.attributes.position,o=e.index,c=e.groups;c.length===0&&(c=[{start:0,count:o.count,materialIndex:0}]);for(let l=0,d=c.length;l<d;++l){let p=c[l],_=p.start;for(let v=_,y=_+p.count;v<y;v+=3)for(let x=0;x<3;x++){let h=o.getX(v+x),f=o.getX(v+(x+1)%3);i.fromBufferAttribute(a,h),s.fromBufferAttribute(a,f),of(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}}else{let a=e.attributes.position;for(let o=0,c=a.count/3;o<c;o++)for(let l=0;l<3;l++){let d=3*o+l,p=3*o+(l+1)%3;i.fromBufferAttribute(a,d),s.fromBufferAttribute(a,p),of(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}this.setAttribute("position",new tt(t,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}};function of(r,e,t){let n=`${r.x},${r.y},${r.z}-${e.x},${e.y},${e.z}`,i=`${e.x},${e.y},${e.z}-${r.x},${r.y},${r.z}`;return t.has(n)!==!0&&t.has(i)!==!0&&(t.add(n),t.add(i),!0)}var Bv=Object.freeze({__proto__:null,BoxGeometry:En,CapsuleGeometry:Jl,CircleGeometry:Kl,ConeGeometry:$l,CylinderGeometry:mo,DodecahedronGeometry:Ql,EdgesGeometry:ec,ExtrudeGeometry:ac,IcosahedronGeometry:oc,LatheGeometry:lc,OctahedronGeometry:cc,PlaneGeometry:kn,PolyhedronGeometry:Dr,RingGeometry:hc,ShapeGeometry:uc,SphereGeometry:dc,TetrahedronGeometry:pc,TorusGeometry:fc,TorusKnotGeometry:mc,TubeGeometry:gc,WireframeGeometry:vc});function ms(r){let e={};for(let t in r){e[t]={};for(let n in r[t]){let i=r[t][n];i&&(i.isColor||i.isMatrix3||i.isMatrix4||i.isVector2||i.isVector3||i.isVector4||i.isTexture||i.isQuaternion)?i.isRenderTargetTexture?(ct("UniformsUtils: Textures of render targets cannot be cloned via cloneUniforms() or mergeUniforms()."),e[t][n]=null):e[t][n]=i.clone():Array.isArray(i)?e[t][n]=i.slice():e[t][n]=i}}return e}function Dn(r){let e={};for(let t=0;t<r.length;t++){let n=ms(r[t]);for(let i in n)e[i]=n[i]}return e}function bd(r){let e=r.getRenderTarget();return e===null?r.outputColorSpace:e.isXRRenderTarget===!0?e.texture.colorSpace:Rt.workingColorSpace}var am={clone:ms,merge:Dn},Hn=class extends Ri{constructor(e){super(),this.isShaderMaterial=!0,this.type="ShaderMaterial",this.defines={},this.uniforms={},this.uniformsGroups=[],this.vertexShader=`void main() {
	gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
}`,this.fragmentShader=`void main() {
	gl_FragColor = vec4( 1.0, 0.0, 0.0, 1.0 );
}`,this.linewidth=1,this.wireframe=!1,this.wireframeLinewidth=1,this.fog=!1,this.lights=!1,this.clipping=!1,this.forceSinglePass=!0,this.extensions={clipCullDistance:!1,multiDraw:!1},this.defaultAttributeValues={color:[1,1,1],uv:[0,0],uv1:[0,0]},this.index0AttributeName=void 0,this.uniformsNeedUpdate=!1,this.glslVersion=null,e!==void 0&&this.setValues(e)}copy(e){return super.copy(e),this.fragmentShader=e.fragmentShader,this.vertexShader=e.vertexShader,this.uniforms=ms(e.uniforms),this.uniformsGroups=function(t){let n=[];for(let i=0;i<t.length;i++)n.push(t[i].clone());return n}(e.uniformsGroups),this.defines=Object.assign({},e.defines),this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.fog=e.fog,this.lights=e.lights,this.clipping=e.clipping,this.extensions=Object.assign({},e.extensions),this.glslVersion=e.glslVersion,this.defaultAttributeValues=Object.assign({},e.defaultAttributeValues),this.index0AttributeName=e.index0AttributeName,this.uniformsNeedUpdate=e.uniformsNeedUpdate,this}toJSON(e){let t=super.toJSON(e);t.glslVersion=this.glslVersion,t.uniforms={};for(let i in this.uniforms){let s=this.uniforms[i].value;s&&s.isTexture?t.uniforms[i]={type:"t",value:s.toJSON(e).uuid}:s&&s.isColor?t.uniforms[i]={type:"c",value:s.getHex()}:s&&s.isVector2?t.uniforms[i]={type:"v2",value:s.toArray()}:s&&s.isVector3?t.uniforms[i]={type:"v3",value:s.toArray()}:s&&s.isVector4?t.uniforms[i]={type:"v4",value:s.toArray()}:s&&s.isMatrix3?t.uniforms[i]={type:"m3",value:s.toArray()}:s&&s.isMatrix4?t.uniforms[i]={type:"m4",value:s.toArray()}:t.uniforms[i]={value:s}}Object.keys(this.defines).length>0&&(t.defines=this.defines),t.vertexShader=this.vertexShader,t.fragmentShader=this.fragmentShader,t.lights=this.lights,t.clipping=this.clipping;let n={};for(let i in this.extensions)this.extensions[i]===!0&&(n[i]=!0);return Object.keys(n).length>0&&(t.extensions=n),t}},_c=class extends Hn{constructor(e){super(e),this.isRawShaderMaterial=!0,this.type="RawShaderMaterial"}},Tn=class extends Ri{constructor(e){super(),this.isMeshStandardMaterial=!0,this.type="MeshStandardMaterial",this.defines={STANDARD:""},this.color=new Ge(16777215),this.roughness=1,this.metalness=0,this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new Ge(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Re(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.roughnessMap=null,this.metalnessMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Yn,this.envMapIntensity=1,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.defines={STANDARD:""},this.color.copy(e.color),this.roughness=e.roughness,this.metalness=e.metalness,this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.roughnessMap=e.roughnessMap,this.metalnessMap=e.metalnessMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.envMapIntensity=e.envMapIntensity,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}};var To=class extends Ri{constructor(e){super(),this.isMeshLambertMaterial=!0,this.type="MeshLambertMaterial",this.color=new Ge(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new Ge(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Re(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Yn,this.combine=0,this.reflectivity=1,this.envMapIntensity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.envMapIntensity=e.envMapIntensity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}},xc=class extends Ri{constructor(e){super(),this.isMeshDepthMaterial=!0,this.type="MeshDepthMaterial",this.depthPacking=3200,this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.wireframe=!1,this.wireframeLinewidth=1,this.setValues(e)}copy(e){return super.copy(e),this.depthPacking=e.depthPacking,this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this}},yc=class extends Ri{constructor(e){super(),this.isMeshDistanceMaterial=!0,this.type="MeshDistanceMaterial",this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.setValues(e)}copy(e){return super.copy(e),this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this}};function Nl(r,e){return r&&r.constructor!==e?typeof e.BYTES_PER_ELEMENT=="number"?new e(r):Array.prototype.slice.call(r):r}var Ur=class{constructor(e,t,n,i){this.parameterPositions=e,this._cachedIndex=0,this.resultBuffer=i!==void 0?i:new t.constructor(n),this.sampleValues=t,this.valueSize=n,this.settings=null,this.DefaultSettings_={}}evaluate(e){let t=this.parameterPositions,n=this._cachedIndex,i=t[n],s=t[n-1];n:{e:{let a;t:{i:if(!(e<i)){for(let o=n+2;;){if(i===void 0){if(e<s)break i;return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}if(n===o)break;if(s=i,i=t[++n],e<i)break e}a=t.length;break t}if(!(e>=s)){let o=t[1];e<o&&(n=2,s=o);for(let c=n-2;;){if(s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(n===c)break;if(i=s,s=t[--n-1],e>=s)break e}a=n,n=0;break t}break n}for(;n<a;){let o=n+a>>>1;e<t[o]?a=o:n=o+1}if(i=t[n],s=t[n-1],s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(i===void 0)return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}this._cachedIndex=n,this.intervalChanged_(n,s,i)}return this.interpolate_(n,s,e,i)}getSettings_(){return this.settings||this.DefaultSettings_}copySampleValue_(e){let t=this.resultBuffer,n=this.sampleValues,i=this.valueSize,s=e*i;for(let a=0;a!==i;++a)t[a]=n[s+a];return t}interpolate_(){throw new Error("call to abstract method")}intervalChanged_(){}},Mc=class extends Ur{constructor(e,t,n,i){super(e,t,n,i),this._weightPrev=-0,this._offsetPrev=-0,this._weightNext=-0,this._offsetNext=-0,this.DefaultSettings_={endingStart:su,endingEnd:su}}intervalChanged_(e,t,n){let i=this.parameterPositions,s=e-2,a=e+1,o=i[s],c=i[a];if(o===void 0)switch(this.getSettings_().endingStart){case au:s=e,o=2*t-n;break;case ou:s=i.length-2,o=t+i[s]-i[s+1];break;default:s=e,o=n}if(c===void 0)switch(this.getSettings_().endingEnd){case au:a=e,c=2*n-t;break;case ou:a=1,c=n+i[1]-i[0];break;default:a=e-1,c=t}let l=.5*(n-t),d=this.valueSize;this._weightPrev=l/(t-o),this._weightNext=l/(c-n),this._offsetPrev=s*d,this._offsetNext=a*d}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=this._offsetPrev,p=this._offsetNext,_=this._weightPrev,v=this._weightNext,y=(n-t)/(i-t),x=y*y,h=x*y,f=-_*h+2*_*x-_*y,g=(1+_)*h+(-1.5-2*_)*x+(-.5+_)*y+1,S=(-1-v)*h+(1.5+v)*x+.5*y,w=v*h-v*x;for(let C=0;C!==o;++C)s[C]=f*a[d+C]+g*a[l+C]+S*a[c+C]+w*a[p+C];return s}},bc=class extends Ur{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=(n-t)/(i-t),p=1-d;for(let _=0;_!==o;++_)s[_]=a[l+_]*p+a[c+_]*d;return s}},Sc=class extends Ur{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e){return this.copySampleValue_(e-1)}},Ec=class extends Ur{interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=this.settings||this.DefaultSettings_,p=d.inTangents,_=d.outTangents;if(!p||!_){let x=(n-t)/(i-t),h=1-x;for(let f=0;f!==o;++f)s[f]=a[l+f]*h+a[c+f]*x;return s}let v=2*o,y=e-1;for(let x=0;x!==o;++x){let h=a[l+x],f=a[c+x],g=y*v+2*x,S=_[g],w=_[g+1],C=e*v+2*x,P=p[C],H=p[C+1],q,F,ie,oe,ae,se=(n-t)/(i-t);for(let re=0;re<8;re++){q=se*se,F=q*se,ie=1-se,oe=ie*ie,ae=oe*ie;let ce=ae*t+3*oe*se*S+3*ie*q*P+F*i-n;if(Math.abs(ce)<1e-10)break;let ge=3*oe*(S-t)+6*ie*se*(P-S)+3*q*(i-P);if(Math.abs(ge)<1e-10)break;se-=ce/ge,se=Math.max(0,Math.min(1,se))}s[x]=ae*h+3*oe*se*w+3*ie*q*H+F*f}return s}},ni=class{constructor(e,t,n,i){if(e===void 0)throw new Error("THREE.KeyframeTrack: track name is undefined");if(t===void 0||t.length===0)throw new Error("THREE.KeyframeTrack: no keyframes in track named "+e);this.name=e,this.times=Nl(t,this.TimeBufferType),this.values=Nl(n,this.ValueBufferType),this.setInterpolation(i||this.DefaultInterpolation)}static toJSON(e){let t=e.constructor,n;if(t.toJSON!==this.toJSON)n=t.toJSON(e);else{n={name:e.name,times:Nl(e.times,Array),values:Nl(e.values,Array)};let i=e.getInterpolation();i!==e.DefaultInterpolation&&(n.interpolation=i)}return n.type=e.ValueTypeName,n}InterpolantFactoryMethodDiscrete(e){return new Sc(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodLinear(e){return new bc(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodSmooth(e){return new Mc(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodBezier(e){let t=new Ec(this.times,this.values,this.getValueSize(),e);return this.settings&&(t.settings=this.settings),t}setInterpolation(e){let t;switch(e){case to:t=this.InterpolantFactoryMethodDiscrete;break;case Gl:t=this.InterpolantFactoryMethodLinear;break;case Bl:t=this.InterpolantFactoryMethodSmooth;break;case ru:t=this.InterpolantFactoryMethodBezier}if(t===void 0){let n="unsupported interpolation for "+this.ValueTypeName+" keyframe track named "+this.name;if(this.createInterpolant===void 0){if(e===this.DefaultInterpolation)throw new Error(n);this.setInterpolation(this.DefaultInterpolation)}return ct("KeyframeTrack:",n),this}return this.createInterpolant=t,this}getInterpolation(){switch(this.createInterpolant){case this.InterpolantFactoryMethodDiscrete:return to;case this.InterpolantFactoryMethodLinear:return Gl;case this.InterpolantFactoryMethodSmooth:return Bl;case this.InterpolantFactoryMethodBezier:return ru}}getValueSize(){return this.values.length/this.times.length}shift(e){if(e!==0){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]+=e}return this}scale(e){if(e!==1){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]*=e}return this}trim(e,t){let n=this.times,i=n.length,s=0,a=i-1;for(;s!==i&&n[s]<e;)++s;for(;a!==-1&&n[a]>t;)--a;if(++a,s!==0||a!==i){s>=a&&(a=Math.max(a,1),s=a-1);let o=this.getValueSize();this.times=n.slice(s,a),this.values=this.values.slice(s*o,a*o)}return this}validate(){let e=!0,t=this.getValueSize();t-Math.floor(t)!==0&&(ut("KeyframeTrack: Invalid value size in track.",this),e=!1);let n=this.times,i=this.values,s=n.length;s===0&&(ut("KeyframeTrack: Track is empty.",this),e=!1);let a=null;for(let o=0;o!==s;o++){let c=n[o];if(typeof c=="number"&&isNaN(c)){ut("KeyframeTrack: Time is not a valid number.",this,o,c),e=!1;break}if(a!==null&&a>c){ut("KeyframeTrack: Out of order keys.",this,o,c,a),e=!1;break}a=c}if(i!==void 0&&x0(i))for(let o=0,c=i.length;o!==c;++o){let l=i[o];if(isNaN(l)){ut("KeyframeTrack: Value is not a valid number.",this,o,l),e=!1;break}}return e}optimize(){let e=this.times.slice(),t=this.values.slice(),n=this.getValueSize(),i=this.getInterpolation()===Bl,s=e.length-1,a=1;for(let o=1;o<s;++o){let c=!1,l=e[o];if(l!==e[o+1]&&(o!==1||l!==e[0]))if(i)c=!0;else{let d=o*n,p=d-n,_=d+n;for(let v=0;v!==n;++v){let y=t[d+v];if(y!==t[p+v]||y!==t[_+v]){c=!0;break}}}if(c){if(o!==a){e[a]=e[o];let d=o*n,p=a*n;for(let _=0;_!==n;++_)t[p+_]=t[d+_]}++a}}if(s>0){e[a]=e[s];for(let o=s*n,c=a*n,l=0;l!==n;++l)t[c+l]=t[o+l];++a}return a!==e.length?(this.times=e.slice(0,a),this.values=t.slice(0,a*n)):(this.times=e,this.values=t),this}clone(){let e=this.times.slice(),t=this.values.slice(),n=new this.constructor(this.name,e,t);return n.createInterpolant=this.createInterpolant,n}};ni.prototype.ValueTypeName="",ni.prototype.TimeBufferType=Float32Array,ni.prototype.ValueBufferType=Float32Array,ni.prototype.DefaultInterpolation=Gl;var Cr=class extends ni{constructor(e,t,n){super(e,t,n)}};Cr.prototype.ValueTypeName="bool",Cr.prototype.ValueBufferType=Array,Cr.prototype.DefaultInterpolation=to,Cr.prototype.InterpolantFactoryMethodLinear=void 0,Cr.prototype.InterpolantFactoryMethodSmooth=void 0;var Tc=class extends ni{constructor(e,t,n,i){super(e,t,n,i)}};Tc.prototype.ValueTypeName="color";var wc=class extends ni{constructor(e,t,n,i){super(e,t,n,i)}};wc.prototype.ValueTypeName="number";var Ac=class extends Ur{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=(n-t)/(i-t),l=e*o;for(let d=l+o;l!==d;l+=4)Kt.slerpFlat(s,0,a,l-o,a,l,c);return s}},wo=class extends ni{constructor(e,t,n,i){super(e,t,n,i)}InterpolantFactoryMethodLinear(e){return new Ac(this.times,this.values,this.getValueSize(),e)}};wo.prototype.ValueTypeName="quaternion",wo.prototype.InterpolantFactoryMethodSmooth=void 0;var Rr=class extends ni{constructor(e,t,n){super(e,t,n)}};Rr.prototype.ValueTypeName="string",Rr.prototype.ValueBufferType=Array,Rr.prototype.DefaultInterpolation=to,Rr.prototype.InterpolantFactoryMethodLinear=void 0,Rr.prototype.InterpolantFactoryMethodSmooth=void 0;var Cc=class extends ni{constructor(e,t,n,i){super(e,t,n,i)}};Cc.prototype.ValueTypeName="vector";var zl={enabled:!1,files:{},add:function(r,e){this.enabled!==!1&&(lf(r)||(this.files[r]=e))},get:function(r){if(this.enabled!==!1&&!lf(r))return this.files[r]},remove:function(r){delete this.files[r]},clear:function(){this.files={}}};function lf(r){try{let e=r.slice(r.indexOf(":")+1);return new URL(e).protocol==="blob:"}catch{return!1}}var Rc=class{constructor(e,t,n){let i=this,s,a=!1,o=0,c=0,l=[];this.onStart=void 0,this.onLoad=e,this.onProgress=t,this.onError=n,this._abortController=null,this.itemStart=function(d){c++,a===!1&&i.onStart!==void 0&&i.onStart(d,o,c),a=!0},this.itemEnd=function(d){o++,i.onProgress!==void 0&&i.onProgress(d,o,c),o===c&&(a=!1,i.onLoad!==void 0&&i.onLoad())},this.itemError=function(d){i.onError!==void 0&&i.onError(d)},this.resolveURL=function(d){return s?s(d):d},this.setURLModifier=function(d){return s=d,this},this.addHandler=function(d,p){return l.push(d,p),this},this.removeHandler=function(d){let p=l.indexOf(d);return p!==-1&&l.splice(p,2),this},this.getHandler=function(d){for(let p=0,_=l.length;p<_;p+=2){let v=l[p],y=l[p+1];if(v.global&&(v.lastIndex=0),v.test(d))return y}return null},this.abort=function(){return this.abortController.abort(),this._abortController=null,this}}get abortController(){return this._abortController||(this._abortController=new AbortController),this._abortController}},om=new Rc,ha=class{constructor(e){this.manager=e!==void 0?e:om,this.crossOrigin="anonymous",this.withCredentials=!1,this.path="",this.resourcePath="",this.requestHeader={},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}load(){}loadAsync(e,t){let n=this;return new Promise(function(i,s){n.load(e,i,t,s)})}parse(){}setCrossOrigin(e){return this.crossOrigin=e,this}setWithCredentials(e){return this.withCredentials=e,this}setPath(e){return this.path=e,this}setResourcePath(e){return this.resourcePath=e,this}setRequestHeader(e){return this.requestHeader=e,this}abort(){return this}};ha.DEFAULT_MATERIAL_NAME="__DEFAULT";var Zs=new WeakMap,Pc=class extends ha{constructor(e){super(e)}load(e,t,n,i){this.path!==void 0&&(e=this.path+e),e=this.manager.resolveURL(e);let s=this,a=zl.get(`image:${e}`);if(a!==void 0){if(a.complete===!0)s.manager.itemStart(e),setTimeout(function(){t&&t(a),s.manager.itemEnd(e)},0);else{let p=Zs.get(a);p===void 0&&(p=[],Zs.set(a,p)),p.push({onLoad:t,onError:i})}return a}let o=na("img");function c(){d(),t&&t(this);let p=Zs.get(this)||[];for(let _=0;_<p.length;_++){let v=p[_];v.onLoad&&v.onLoad(this)}Zs.delete(this),s.manager.itemEnd(e)}function l(p){d(),i&&i(p),zl.remove(`image:${e}`);let _=Zs.get(this)||[];for(let v=0;v<_.length;v++){let y=_[v];y.onError&&y.onError(p)}Zs.delete(this),s.manager.itemError(e),s.manager.itemEnd(e)}function d(){o.removeEventListener("load",c,!1),o.removeEventListener("error",l,!1)}return o.addEventListener("load",c,!1),o.addEventListener("error",l,!1),e.slice(0,5)!=="data:"&&this.crossOrigin!==void 0&&(o.crossOrigin=this.crossOrigin),zl.add(`image:${e}`,o),s.manager.itemStart(e),o.src=e,o}};var Ao=class extends ha{constructor(e){super(e)}load(e,t,n,i){let s=new Ln,a=new Pc(this.manager);return a.setCrossOrigin(this.crossOrigin),a.setPath(this.path),a.load(e,function(o){s.image=o,s.needsUpdate=!0,t!==void 0&&t(s)},n,i),s}},as=class extends tn{constructor(e,t=1){super(),this.isLight=!0,this.type="Light",this.color=new Ge(e),this.intensity=t}dispose(){this.dispatchEvent({type:"dispose"})}copy(e,t){return super.copy(e,t),this.color.copy(e.color),this.intensity=e.intensity,this}toJSON(e){let t=super.toJSON(e);return t.object.color=this.color.getHex(),t.object.intensity=this.intensity,t}},Co=class extends as{constructor(e,t,n){super(e,n),this.isHemisphereLight=!0,this.type="HemisphereLight",this.position.copy(tn.DEFAULT_UP),this.updateMatrix(),this.groundColor=new Ge(t)}copy(e,t){return super.copy(e,t),this.groundColor.copy(e.groundColor),this}toJSON(e){let t=super.toJSON(e);return t.object.groundColor=this.groundColor.getHex(),t}},nu=new ot,cf=new L,hf=new L,Ic=class{constructor(e){this.camera=e,this.intensity=1,this.bias=0,this.biasNode=null,this.normalBias=0,this.radius=1,this.blurSamples=8,this.mapSize=new Re(512,512),this.mapType=si,this.map=null,this.mapPass=null,this.matrix=new ot,this.autoUpdate=!0,this.needsUpdate=!1,this._frustum=new Ir,this._frameExtents=new Re(1,1),this._viewportCount=1,this._viewports=[new Ht(0,0,1,1)]}getViewportCount(){return this._viewportCount}getFrustum(){return this._frustum}updateMatrices(e){let t=this.camera,n=this.matrix;cf.setFromMatrixPosition(e.matrixWorld),t.position.copy(cf),hf.setFromMatrixPosition(e.target.matrixWorld),t.lookAt(hf),t.updateMatrixWorld(),nu.multiplyMatrices(t.projectionMatrix,t.matrixWorldInverse),this._frustum.setFromProjectionMatrix(nu,t.coordinateSystem,t.reversedDepth),t.coordinateSystem===ta||t.reversedDepth?n.set(.5,0,0,.5,0,.5,0,.5,0,0,1,0,0,0,0,1):n.set(.5,0,0,.5,0,.5,0,.5,0,0,.5,.5,0,0,0,1),n.multiply(nu)}getViewport(e){return this._viewports[e]}getFrameExtents(){return this._frameExtents}dispose(){this.map&&this.map.dispose(),this.mapPass&&this.mapPass.dispose()}copy(e){return this.camera=e.camera.clone(),this.intensity=e.intensity,this.bias=e.bias,this.radius=e.radius,this.autoUpdate=e.autoUpdate,this.needsUpdate=e.needsUpdate,this.normalBias=e.normalBias,this.blurSamples=e.blurSamples,this.mapSize.copy(e.mapSize),this.biasNode=e.biasNode,this}clone(){return new this.constructor().copy(this)}toJSON(){let e={};return this.intensity!==1&&(e.intensity=this.intensity),this.bias!==0&&(e.bias=this.bias),this.normalBias!==0&&(e.normalBias=this.normalBias),this.radius!==1&&(e.radius=this.radius),this.mapSize.x===512&&this.mapSize.y===512||(e.mapSize=this.mapSize.toArray()),e.camera=this.camera.toJSON(!1).object,delete e.camera.matrix,e}},Ol=new L,Fl=new Kt,ki=new L,Nr=class extends tn{constructor(){super(),this.isCamera=!0,this.type="Camera",this.matrixWorldInverse=new ot,this.projectionMatrix=new ot,this.projectionMatrixInverse=new ot,this.coordinateSystem=gr,this._reversedDepth=!1}get reversedDepth(){return this._reversedDepth}copy(e,t){return super.copy(e,t),this.matrixWorldInverse.copy(e.matrixWorldInverse),this.projectionMatrix.copy(e.projectionMatrix),this.projectionMatrixInverse.copy(e.projectionMatrixInverse),this.coordinateSystem=e.coordinateSystem,this}getWorldDirection(e){return super.getWorldDirection(e).negate()}updateMatrixWorld(e){super.updateMatrixWorld(e),this.matrixWorld.decompose(Ol,Fl,ki),ki.x===1&&ki.y===1&&ki.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(Ol,Fl,ki.set(1,1,1)).invert()}updateWorldMatrix(e,t){super.updateWorldMatrix(e,t),this.matrixWorld.decompose(Ol,Fl,ki),ki.x===1&&ki.y===1&&ki.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(Ol,Fl,ki.set(1,1,1)).invert()}clone(){return new this.constructor().copy(this)}},Ar=new L,uf=new Re,df=new Re,hn=class extends Nr{constructor(e=50,t=1,n=.1,i=2e3){super(),this.isPerspectiveCamera=!0,this.type="PerspectiveCamera",this.fov=e,this.zoom=1,this.near=n,this.far=i,this.focus=10,this.aspect=t,this.view=null,this.filmGauge=35,this.filmOffset=0,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.fov=e.fov,this.zoom=e.zoom,this.near=e.near,this.far=e.far,this.focus=e.focus,this.aspect=e.aspect,this.view=e.view===null?null:Object.assign({},e.view),this.filmGauge=e.filmGauge,this.filmOffset=e.filmOffset,this}setFocalLength(e){let t=.5*this.getFilmHeight()/e;this.fov=2*ra*Math.atan(t),this.updateProjectionMatrix()}getFocalLength(){let e=Math.tan(.5*$s*this.fov);return .5*this.getFilmHeight()/e}getEffectiveFOV(){return 2*ra*Math.atan(Math.tan(.5*$s*this.fov)/this.zoom)}getFilmWidth(){return this.filmGauge*Math.min(this.aspect,1)}getFilmHeight(){return this.filmGauge/Math.max(this.aspect,1)}getViewBounds(e,t,n){Ar.set(-1,-1,.5).applyMatrix4(this.projectionMatrixInverse),t.set(Ar.x,Ar.y).multiplyScalar(-e/Ar.z),Ar.set(1,1,.5).applyMatrix4(this.projectionMatrixInverse),n.set(Ar.x,Ar.y).multiplyScalar(-e/Ar.z)}getViewSize(e,t){return this.getViewBounds(e,uf,df),t.subVectors(df,uf)}setViewOffset(e,t,n,i,s,a){this.aspect=e/t,this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=this.near,t=e*Math.tan(.5*$s*this.fov)/this.zoom,n=2*t,i=this.aspect*n,s=-.5*i,a=this.view;if(this.view!==null&&this.view.enabled){let c=a.fullWidth,l=a.fullHeight;s+=a.offsetX*i/c,t-=a.offsetY*n/l,i*=a.width/c,n*=a.height/l}let o=this.filmOffset;o!==0&&(s+=e*o/this.getFilmWidth()),this.projectionMatrix.makePerspective(s,s+i,t,t-n,e,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.fov=this.fov,t.object.zoom=this.zoom,t.object.near=this.near,t.object.far=this.far,t.object.focus=this.focus,t.object.aspect=this.aspect,this.view!==null&&(t.object.view=Object.assign({},this.view)),t.object.filmGauge=this.filmGauge,t.object.filmOffset=this.filmOffset,t}};var mu=class extends Ic{constructor(){super(new hn(90,1,.5,500)),this.isPointLightShadow=!0}},Or=class extends as{constructor(e,t,n=0,i=2){super(e,t),this.isPointLight=!0,this.type="PointLight",this.distance=n,this.decay=i,this.shadow=new mu}get power(){return 4*this.intensity*Math.PI}set power(e){this.intensity=e/(4*Math.PI)}dispose(){super.dispose(),this.shadow.dispose()}copy(e,t){return super.copy(e,t),this.distance=e.distance,this.decay=e.decay,this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.distance=this.distance,t.object.decay=this.decay,t.object.shadow=this.shadow.toJSON(),t}},ua=class extends Nr{constructor(e=-1,t=1,n=1,i=-1,s=.1,a=2e3){super(),this.isOrthographicCamera=!0,this.type="OrthographicCamera",this.zoom=1,this.view=null,this.left=e,this.right=t,this.top=n,this.bottom=i,this.near=s,this.far=a,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.left=e.left,this.right=e.right,this.top=e.top,this.bottom=e.bottom,this.near=e.near,this.far=e.far,this.zoom=e.zoom,this.view=e.view===null?null:Object.assign({},e.view),this}setViewOffset(e,t,n,i,s,a){this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=(this.right-this.left)/(2*this.zoom),t=(this.top-this.bottom)/(2*this.zoom),n=(this.right+this.left)/2,i=(this.top+this.bottom)/2,s=n-e,a=n+e,o=i+t,c=i-t;if(this.view!==null&&this.view.enabled){let l=(this.right-this.left)/this.view.fullWidth/this.zoom,d=(this.top-this.bottom)/this.view.fullHeight/this.zoom;s+=l*this.view.offsetX,a=s+l*this.view.width,o-=d*this.view.offsetY,c=o-d*this.view.height}this.projectionMatrix.makeOrthographic(s,a,o,c,this.near,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.zoom=this.zoom,t.object.left=this.left,t.object.right=this.right,t.object.top=this.top,t.object.bottom=this.bottom,t.object.near=this.near,t.object.far=this.far,this.view!==null&&(t.object.view=Object.assign({},this.view)),t}},gu=class extends Ic{constructor(){super(new ua(-5,5,5,-5,.5,500)),this.isDirectionalLightShadow=!0}},os=class extends as{constructor(e,t){super(e,t),this.isDirectionalLight=!0,this.type="DirectionalLight",this.position.copy(tn.DEFAULT_UP),this.updateMatrix(),this.target=new tn,this.shadow=new gu}dispose(){super.dispose(),this.shadow.dispose()}copy(e){return super.copy(e),this.target=e.target.clone(),this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.shadow=this.shadow.toJSON(),t.object.target=this.target.uuid,t}},Ro=class extends as{constructor(e,t){super(e,t),this.isAmbientLight=!0,this.type="AmbientLight"}};var zv=new ot,kv=new ot,Hv=new ot;var Js=-90,Lc=class extends tn{constructor(e,t,n){super(),this.type="CubeCamera",this.renderTarget=n,this.coordinateSystem=null,this.activeMipmapLevel=0;let i=new hn(Js,1,e,t);i.layers=this.layers,this.add(i);let s=new hn(Js,1,e,t);s.layers=this.layers,this.add(s);let a=new hn(Js,1,e,t);a.layers=this.layers,this.add(a);let o=new hn(Js,1,e,t);o.layers=this.layers,this.add(o);let c=new hn(Js,1,e,t);c.layers=this.layers,this.add(c);let l=new hn(Js,1,e,t);l.layers=this.layers,this.add(l)}updateCoordinateSystem(){let e=this.coordinateSystem,t=this.children.concat(),[n,i,s,a,o,c]=t;for(let l of t)this.remove(l);if(e===gr)n.up.set(0,1,0),n.lookAt(1,0,0),i.up.set(0,1,0),i.lookAt(-1,0,0),s.up.set(0,0,-1),s.lookAt(0,1,0),a.up.set(0,0,1),a.lookAt(0,-1,0),o.up.set(0,1,0),o.lookAt(0,0,1),c.up.set(0,1,0),c.lookAt(0,0,-1);else{if(e!==ta)throw new Error("THREE.CubeCamera.updateCoordinateSystem(): Invalid coordinate system: "+e);n.up.set(0,-1,0),n.lookAt(-1,0,0),i.up.set(0,-1,0),i.lookAt(1,0,0),s.up.set(0,0,1),s.lookAt(0,1,0),a.up.set(0,0,-1),a.lookAt(0,-1,0),o.up.set(0,-1,0),o.lookAt(0,0,1),c.up.set(0,-1,0),c.lookAt(0,0,-1)}for(let l of t)this.add(l),l.updateMatrixWorld()}update(e,t){this.parent===null&&this.updateMatrixWorld();let{renderTarget:n,activeMipmapLevel:i}=this;this.coordinateSystem!==e.coordinateSystem&&(this.coordinateSystem=e.coordinateSystem,this.updateCoordinateSystem());let[s,a,o,c,l,d]=this.children,p=e.getRenderTarget(),_=e.getActiveCubeFace(),v=e.getActiveMipmapLevel(),y=e.xr.enabled;e.xr.enabled=!1;let x=n.texture.generateMipmaps;n.texture.generateMipmaps=!1;let h=!1;h=e.isWebGLRenderer===!0?e.state.buffers.depth.getReversed():e.reversedDepthBuffer,e.setRenderTarget(n,0,i),h&&e.autoClear===!1&&e.clearDepth(),e.render(t,s),e.setRenderTarget(n,1,i),h&&e.autoClear===!1&&e.clearDepth(),e.render(t,a),e.setRenderTarget(n,2,i),h&&e.autoClear===!1&&e.clearDepth(),e.render(t,o),e.setRenderTarget(n,3,i),h&&e.autoClear===!1&&e.clearDepth(),e.render(t,c),e.setRenderTarget(n,4,i),h&&e.autoClear===!1&&e.clearDepth(),e.render(t,l),n.texture.generateMipmaps=x,e.setRenderTarget(n,5,i),h&&e.autoClear===!1&&e.clearDepth(),e.render(t,d),e.setRenderTarget(p,_,v),e.xr.enabled=y,n.texture.needsPMREMUpdate=!0}},Dc=class extends hn{constructor(e=[]){super(),this.isArrayCamera=!0,this.isMultiViewCamera=!1,this.cameras=e}};var Gv=new L,Vv=new Kt,Wv=new L,jv=new L,Xv=new L;var qv=new L,Yv=new Kt,Zv=new L,Jv=new L;var Sd="\\[\\]\\.:\\/",J0=new RegExp("["+Sd+"]","g"),iu="[^"+Sd+"]",K0="[^"+Sd.replace("\\.","")+"]",$0=new RegExp("^"+/((?:WC+[\/:])*)/.source.replace("WC",iu)+/(WCOD+)?/.source.replace("WCOD",K0)+/(?:\.(WC+)(?:\[(.+)\])?)?/.source.replace("WC",iu)+/\.(WC+)(?:\[(.+)\])?/.source.replace("WC",iu)+"$"),Q0=["material","materials","bones","map"],jt=class r{constructor(e,t,n){this.path=t,this.parsedPath=n||r.parseTrackName(t),this.node=r.findNode(e,this.parsedPath.nodeName),this.rootNode=e,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}static create(e,t,n){return e&&e.isAnimationObjectGroup?new r.Composite(e,t,n):new r(e,t,n)}static sanitizeNodeName(e){return e.replace(/\s/g,"_").replace(J0,"")}static parseTrackName(e){let t=$0.exec(e);if(t===null)throw new Error("PropertyBinding: Cannot parse trackName: "+e);let n={nodeName:t[2],objectName:t[3],objectIndex:t[4],propertyName:t[5],propertyIndex:t[6]},i=n.nodeName&&n.nodeName.lastIndexOf(".");if(i!==void 0&&i!==-1){let s=n.nodeName.substring(i+1);Q0.indexOf(s)!==-1&&(n.nodeName=n.nodeName.substring(0,i),n.objectName=s)}if(n.propertyName===null||n.propertyName.length===0)throw new Error("PropertyBinding: can not parse propertyName from trackName: "+e);return n}static findNode(e,t){if(t===void 0||t===""||t==="."||t===-1||t===e.name||t===e.uuid)return e;if(e.skeleton){let n=e.skeleton.getBoneByName(t);if(n!==void 0)return n}if(e.children){let n=function(s){for(let a=0;a<s.length;a++){let o=s[a];if(o.name===t||o.uuid===t)return o;let c=n(o.children);if(c)return c}return null},i=n(e.children);if(i)return i}return null}_getValue_unavailable(){}_setValue_unavailable(){}_getValue_direct(e,t){e[t]=this.targetObject[this.propertyName]}_getValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)e[t++]=n[i]}_getValue_arrayElement(e,t){e[t]=this.resolvedProperty[this.propertyIndex]}_getValue_toArray(e,t){this.resolvedProperty.toArray(e,t)}_setValue_direct(e,t){this.targetObject[this.propertyName]=e[t]}_setValue_direct_setNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.needsUpdate=!0}_setValue_direct_setMatrixWorldNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++]}_setValue_array_setNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.needsUpdate=!0}_setValue_array_setMatrixWorldNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_arrayElement(e,t){this.resolvedProperty[this.propertyIndex]=e[t]}_setValue_arrayElement_setNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.needsUpdate=!0}_setValue_arrayElement_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_fromArray(e,t){this.resolvedProperty.fromArray(e,t)}_setValue_fromArray_setNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.needsUpdate=!0}_setValue_fromArray_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.matrixWorldNeedsUpdate=!0}_getValue_unbound(e,t){this.bind(),this.getValue(e,t)}_setValue_unbound(e,t){this.bind(),this.setValue(e,t)}bind(){let e=this.node,t=this.parsedPath,n=t.objectName,i=t.propertyName,s=t.propertyIndex;if(e||(e=r.findNode(this.rootNode,t.nodeName),this.node=e),this.getValue=this._getValue_unavailable,this.setValue=this._setValue_unavailable,!e)return void ct("PropertyBinding: No target node found for track: "+this.path+".");if(n){let l=t.objectIndex;switch(n){case"materials":if(!e.material)return void ut("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.materials)return void ut("PropertyBinding: Can not bind to material.materials as node.material does not have a materials array.",this);e=e.material.materials;break;case"bones":if(!e.skeleton)return void ut("PropertyBinding: Can not bind to bones as node does not have a skeleton.",this);e=e.skeleton.bones;for(let d=0;d<e.length;d++)if(e[d].name===l){l=d;break}break;case"map":if("map"in e){e=e.map;break}if(!e.material)return void ut("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.map)return void ut("PropertyBinding: Can not bind to material.map as node.material does not have a map.",this);e=e.material.map;break;default:if(e[n]===void 0)return void ut("PropertyBinding: Can not bind to objectName of node undefined.",this);e=e[n]}if(l!==void 0){if(e[l]===void 0)return void ut("PropertyBinding: Trying to bind to objectIndex of objectName, but is undefined.",this,e);e=e[l]}}let a=e[i];if(a===void 0)return void ut("PropertyBinding: Trying to update property for track: "+t.nodeName+"."+i+" but it wasn't found.",e);let o=this.Versioning.None;this.targetObject=e,e.isMaterial===!0?o=this.Versioning.NeedsUpdate:e.isObject3D===!0&&(o=this.Versioning.MatrixWorldNeedsUpdate);let c=this.BindingType.Direct;if(s!==void 0){if(i==="morphTargetInfluences"){if(!e.geometry)return void ut("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.",this);if(!e.geometry.morphAttributes)return void ut("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.morphAttributes.",this);e.morphTargetDictionary[s]!==void 0&&(s=e.morphTargetDictionary[s])}c=this.BindingType.ArrayElement,this.resolvedProperty=a,this.propertyIndex=s}else a.fromArray!==void 0&&a.toArray!==void 0?(c=this.BindingType.HasFromToArray,this.resolvedProperty=a):Array.isArray(a)?(c=this.BindingType.EntireArray,this.resolvedProperty=a):this.propertyName=i;this.getValue=this.GetterByBindingType[c],this.setValue=this.SetterByBindingTypeAndVersioning[c][o]}unbind(){this.node=null,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}};jt.Composite=class{constructor(r,e,t){let n=t||jt.parseTrackName(e);this._targetGroup=r,this._bindings=r.subscribe_(e,n)}getValue(r,e){this.bind();let t=this._targetGroup.nCachedObjects_,n=this._bindings[t];n!==void 0&&n.getValue(r,e)}setValue(r,e){let t=this._bindings;for(let n=this._targetGroup.nCachedObjects_,i=t.length;n!==i;++n)t[n].setValue(r,e)}bind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].bind()}unbind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].unbind()}},jt.prototype.BindingType={Direct:0,EntireArray:1,ArrayElement:2,HasFromToArray:3},jt.prototype.Versioning={None:0,NeedsUpdate:1,MatrixWorldNeedsUpdate:2},jt.prototype.GetterByBindingType=[jt.prototype._getValue_direct,jt.prototype._getValue_array,jt.prototype._getValue_arrayElement,jt.prototype._getValue_toArray],jt.prototype.SetterByBindingTypeAndVersioning=[[jt.prototype._setValue_direct,jt.prototype._setValue_direct_setNeedsUpdate,jt.prototype._setValue_direct_setMatrixWorldNeedsUpdate],[jt.prototype._setValue_array,jt.prototype._setValue_array_setNeedsUpdate,jt.prototype._setValue_array_setMatrixWorldNeedsUpdate],[jt.prototype._setValue_arrayElement,jt.prototype._setValue_arrayElement_setNeedsUpdate,jt.prototype._setValue_arrayElement_setMatrixWorldNeedsUpdate],[jt.prototype._setValue_fromArray,jt.prototype._setValue_fromArray_setNeedsUpdate,jt.prototype._setValue_fromArray_setMatrixWorldNeedsUpdate]];var Kv=new Float32Array(1);var pf=new ot,da=class{constructor(e,t,n=0,i=1/0){this.ray=new Vi(e,t),this.near=n,this.far=i,this.camera=null,this.layers=new aa,this.params={Mesh:{},Line:{threshold:1},LOD:{},Points:{threshold:1},Sprite:{}}}set(e,t){this.ray.set(e,t)}setFromCamera(e,t){t.isPerspectiveCamera?(this.ray.origin.setFromMatrixPosition(t.matrixWorld),this.ray.direction.set(e.x,e.y,.5).unproject(t).sub(this.ray.origin).normalize(),this.camera=t):t.isOrthographicCamera?(this.ray.origin.set(e.x,e.y,(t.near+t.far)/(t.near-t.far)).unproject(t),this.ray.direction.set(0,0,-1).transformDirection(t.matrixWorld),this.camera=t):ut("Raycaster: Unsupported camera type: "+t.type)}setFromXRController(e){return pf.identity().extractRotation(e.matrixWorld),this.ray.origin.setFromMatrixPosition(e.matrixWorld),this.ray.direction.set(0,0,-1).applyMatrix4(pf),this}intersectObject(e,t=!0,n=[]){return vu(e,this,n,t),n.sort(ff),n}intersectObjects(e,t=!0,n=[]){for(let i=0,s=e.length;i<s;i++)vu(e[i],this,n,t);return n.sort(ff),n}};function ff(r,e){return r.distance-e.distance}function vu(r,e,t,n){let i=!0;if(r.layers.test(e.layers)&&r.raycast(e,t)===!1&&(i=!1),i===!0&&n===!0){let s=r.children;for(let a=0,o=s.length;a<o;a++)vu(s[a],e,t,!0)}}var pa=class{constructor(e=1,t=0,n=0){this.radius=e,this.phi=t,this.theta=n}set(e,t,n){return this.radius=e,this.phi=t,this.theta=n,this}copy(e){return this.radius=e.radius,this.phi=e.phi,this.theta=e.theta,this}makeSafe(){return this.phi=_t(this.phi,1e-6,Math.PI-1e-6),this}setFromVector3(e){return this.setFromCartesianCoords(e.x,e.y,e.z)}setFromCartesianCoords(e,t,n){return this.radius=Math.sqrt(e*e+t*t+n*n),this.radius===0?(this.theta=0,this.phi=0):(this.theta=Math.atan2(e,n),this.phi=Math.acos(_t(t/this.radius,-1,1))),this}clone(){return new this.constructor().copy(this)}};var $v=new Re;var Qv=new L,e_=new L,t_=new L,n_=new L,i_=new L,r_=new L,s_=new L;var a_=new L;var o_=new L,l_=new ot,c_=new ot;var h_=new L,u_=new Ge,d_=new Ge;var Po=class extends uo{constructor(e=10,t=10,n=4473924,i=8947848){n=new Ge(n),i=new Ge(i);let s=t/2,a=e/t,o=e/2,c=[],l=[];for(let p=0,_=0,v=-o;p<=t;p++,v+=a){c.push(-o,0,v,o,0,v),c.push(v,0,-o,v,0,o);let y=p===s?n:i;y.toArray(l,_),_+=3,y.toArray(l,_),_+=3,y.toArray(l,_),_+=3,y.toArray(l,_),_+=3}let d=new Tt;d.setAttribute("position",new tt(c,3)),d.setAttribute("color",new tt(l,3)),super(d,new vr({vertexColors:!0,toneMapped:!1})),this.type="GridHelper"}dispose(){this.geometry.dispose(),this.material.dispose()}};var p_=new L,f_=new L,m_=new L;var g_=new L,v_=new Nr;var __=new Sn;var Io=class extends uo{constructor(e,t=16776960){let n=new Uint16Array([0,1,1,2,2,3,3,0,4,5,5,6,6,7,7,4,0,4,1,5,2,6,3,7]),i=new Tt;i.setIndex(new Mn(n,1)),i.setAttribute("position",new tt([1,1,1,-1,1,1,-1,-1,1,1,-1,1,1,1,-1,-1,1,-1,-1,-1,-1,1,-1,-1],3)),super(i,new vr({color:t,toneMapped:!1})),this.box=e,this.type="Box3Helper",this.geometry.computeBoundingSphere()}updateMatrixWorld(e){let t=this.box;t.isEmpty()||(t.getCenter(this.position),t.getSize(this.scale),this.scale.multiplyScalar(.5),super.updateMatrixWorld(e))}dispose(){this.geometry.dispose(),this.material.dispose()}};var x_=new L;var Lo=class extends Gi{constructor(e,t=null){super(),this.object=e,this.domElement=t,this.enabled=!0,this.state=-1,this.keys={},this.mouseButtons={LEFT:null,MIDDLE:null,RIGHT:null},this.touches={ONE:null,TWO:null}}connect(e){e!==void 0?(this.domElement!==null&&this.disconnect(),this.domElement=e):ct("Controls: connect() now requires an element.")}disconnect(){}dispose(){}update(){}};function Ed(r,e,t,n){let i=function(s){switch(s){case si:case Nu:return{byteLength:1,components:1};case _a:case Ou:case xi:return{byteLength:2,components:1};case zc:case kc:return{byteLength:2,components:4};case Ii:case Bc:case _i:return{byteLength:4,components:1};case Fu:case Bu:return{byteLength:4,components:3}}throw new Error(`Unknown texture type ${s}.`)}(n);switch(t){case 1021:return r*e;case Hc:case Gc:return r*e/i.components*i.byteLength;case 1030:case 1031:return r*e*2/i.components*i.byteLength;case 1022:return r*e*3/i.components*i.byteLength;case Li:case 1033:return r*e*4/i.components*i.byteLength;case 33776:case 33777:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 33778:case 33779:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 35841:case 35843:return Math.max(r,16)*Math.max(e,8)/4;case 35840:case 35842:return Math.max(r,8)*Math.max(e,8)/2;case 36196:case 37492:case 37488:case 37489:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 37496:case 37490:case 37491:case 37808:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 37809:return Math.floor((r+4)/5)*Math.floor((e+3)/4)*16;case 37810:return Math.floor((r+4)/5)*Math.floor((e+4)/5)*16;case 37811:return Math.floor((r+5)/6)*Math.floor((e+4)/5)*16;case 37812:return Math.floor((r+5)/6)*Math.floor((e+5)/6)*16;case 37813:return Math.floor((r+7)/8)*Math.floor((e+4)/5)*16;case 37814:return Math.floor((r+7)/8)*Math.floor((e+5)/6)*16;case 37815:return Math.floor((r+7)/8)*Math.floor((e+7)/8)*16;case 37816:return Math.floor((r+9)/10)*Math.floor((e+4)/5)*16;case 37817:return Math.floor((r+9)/10)*Math.floor((e+5)/6)*16;case 37818:return Math.floor((r+9)/10)*Math.floor((e+7)/8)*16;case 37819:return Math.floor((r+9)/10)*Math.floor((e+9)/10)*16;case 37820:return Math.floor((r+11)/12)*Math.floor((e+9)/10)*16;case 37821:return Math.floor((r+11)/12)*Math.floor((e+11)/12)*16;case 36492:case 36494:case 36495:return Math.ceil(r/4)*Math.ceil(e/4)*16;case 36283:case 36284:return Math.ceil(r/4)*Math.ceil(e/4)*8;case 36285:case 36286:return Math.ceil(r/4)*Math.ceil(e/4)*16}throw new Error(`Unable to determine texture byte length for ${t} format.`)}typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("register",{detail:{revision:kl}})),typeof window<"u"&&(window.__THREE__?ct("WARNING: Multiple instances of Three.js being imported."):window.__THREE__=kl);function Pm(){let r=null,e=!1,t=null,n=null;function i(s,a){t(s,a),n=r.requestAnimationFrame(i)}return{start:function(){e!==!0&&t!==null&&(n=r.requestAnimationFrame(i),e=!0)},stop:function(){r.cancelAnimationFrame(n),e=!1},setAnimationLoop:function(s){t=s},setContext:function(s){r=s}}}function eg(r){let e=new WeakMap;return{get:function(t){return t.isInterleavedBufferAttribute&&(t=t.data),e.get(t)},remove:function(t){t.isInterleavedBufferAttribute&&(t=t.data);let n=e.get(t);n&&(r.deleteBuffer(n.buffer),e.delete(t))},update:function(t,n){if(t.isInterleavedBufferAttribute&&(t=t.data),t.isGLBufferAttribute){let s=e.get(t);return void((!s||s.version<t.version)&&e.set(t,{buffer:t.buffer,type:t.type,bytesPerElement:t.elementSize,version:t.version}))}let i=e.get(t);if(i===void 0)e.set(t,function(s,a){let o=s.array,c=s.usage,l=o.byteLength,d=r.createBuffer(),p;if(r.bindBuffer(a,d),r.bufferData(a,o,c),s.onUploadCallback(),o instanceof Float32Array)p=r.FLOAT;else if(typeof Float16Array<"u"&&o instanceof Float16Array)p=r.HALF_FLOAT;else if(o instanceof Uint16Array)p=s.isFloat16BufferAttribute?r.HALF_FLOAT:r.UNSIGNED_SHORT;else if(o instanceof Int16Array)p=r.SHORT;else if(o instanceof Uint32Array)p=r.UNSIGNED_INT;else if(o instanceof Int32Array)p=r.INT;else if(o instanceof Int8Array)p=r.BYTE;else if(o instanceof Uint8Array)p=r.UNSIGNED_BYTE;else{if(!(o instanceof Uint8ClampedArray))throw new Error("THREE.WebGLAttributes: Unsupported buffer data format: "+o);p=r.UNSIGNED_BYTE}return{buffer:d,type:p,bytesPerElement:o.BYTES_PER_ELEMENT,version:s.version,size:l}}(t,n));else if(i.version<t.version){if(i.size!==t.array.byteLength)throw new Error("THREE.WebGLAttributes: The size of the buffer attribute's array buffer does not match the original size. Resizing buffer attributes is not supported.");(function(s,a,o){let c=a.array,l=a.updateRanges;if(r.bindBuffer(o,s),l.length===0)r.bufferSubData(o,0,c);else{l.sort((p,_)=>p.start-_.start);let d=0;for(let p=1;p<l.length;p++){let _=l[d],v=l[p];v.start<=_.start+_.count+1?_.count=Math.max(_.count,v.start+v.count-_.start):(++d,l[d]=v)}l.length=d+1;for(let p=0,_=l.length;p<_;p++){let v=l[p];r.bufferSubData(o,v.start*c.BYTES_PER_ELEMENT,c,v.start,v.count)}a.clearUpdateRanges()}a.onUploadCallback()})(i.buffer,t,n),i.version=t.version}}}}var yt={alphahash_fragment:`#ifdef USE_ALPHAHASH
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
}`},je={common:{diffuse:{value:new Ge(16777215)},opacity:{value:1},map:{value:null},mapTransform:{value:new gt},alphaMap:{value:null},alphaMapTransform:{value:new gt},alphaTest:{value:0}},specularmap:{specularMap:{value:null},specularMapTransform:{value:new gt}},envmap:{envMap:{value:null},envMapRotation:{value:new gt},flipEnvMap:{value:-1},reflectivity:{value:1},ior:{value:1.5},refractionRatio:{value:.98},dfgLUT:{value:null}},aomap:{aoMap:{value:null},aoMapIntensity:{value:1},aoMapTransform:{value:new gt}},lightmap:{lightMap:{value:null},lightMapIntensity:{value:1},lightMapTransform:{value:new gt}},bumpmap:{bumpMap:{value:null},bumpMapTransform:{value:new gt},bumpScale:{value:1}},normalmap:{normalMap:{value:null},normalMapTransform:{value:new gt},normalScale:{value:new Re(1,1)}},displacementmap:{displacementMap:{value:null},displacementMapTransform:{value:new gt},displacementScale:{value:1},displacementBias:{value:0}},emissivemap:{emissiveMap:{value:null},emissiveMapTransform:{value:new gt}},metalnessmap:{metalnessMap:{value:null},metalnessMapTransform:{value:new gt}},roughnessmap:{roughnessMap:{value:null},roughnessMapTransform:{value:new gt}},gradientmap:{gradientMap:{value:null}},fog:{fogDensity:{value:25e-5},fogNear:{value:1},fogFar:{value:2e3},fogColor:{value:new Ge(16777215)}},lights:{ambientLightColor:{value:[]},lightProbe:{value:[]},directionalLights:{value:[],properties:{direction:{},color:{}}},directionalLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},directionalShadowMatrix:{value:[]},spotLights:{value:[],properties:{color:{},position:{},direction:{},distance:{},coneCos:{},penumbraCos:{},decay:{}}},spotLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},spotLightMap:{value:[]},spotLightMatrix:{value:[]},pointLights:{value:[],properties:{color:{},position:{},decay:{},distance:{}}},pointLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{},shadowCameraNear:{},shadowCameraFar:{}}},pointShadowMatrix:{value:[]},hemisphereLights:{value:[],properties:{direction:{},skyColor:{},groundColor:{}}},rectAreaLights:{value:[],properties:{color:{},position:{},width:{},height:{}}},ltc_1:{value:null},ltc_2:{value:null}},points:{diffuse:{value:new Ge(16777215)},opacity:{value:1},size:{value:1},scale:{value:1},map:{value:null},alphaMap:{value:null},alphaMapTransform:{value:new gt},alphaTest:{value:0},uvTransform:{value:new gt}},sprite:{diffuse:{value:new Ge(16777215)},opacity:{value:1},center:{value:new Re(.5,.5)},rotation:{value:0},map:{value:null},mapTransform:{value:new gt},alphaMap:{value:null},alphaMapTransform:{value:new gt},alphaTest:{value:0}}},qi={basic:{uniforms:Dn([je.common,je.specularmap,je.envmap,je.aomap,je.lightmap,je.fog]),vertexShader:yt.meshbasic_vert,fragmentShader:yt.meshbasic_frag},lambert:{uniforms:Dn([je.common,je.specularmap,je.envmap,je.aomap,je.lightmap,je.emissivemap,je.bumpmap,je.normalmap,je.displacementmap,je.fog,je.lights,{emissive:{value:new Ge(0)},envMapIntensity:{value:1}}]),vertexShader:yt.meshlambert_vert,fragmentShader:yt.meshlambert_frag},phong:{uniforms:Dn([je.common,je.specularmap,je.envmap,je.aomap,je.lightmap,je.emissivemap,je.bumpmap,je.normalmap,je.displacementmap,je.fog,je.lights,{emissive:{value:new Ge(0)},specular:{value:new Ge(1118481)},shininess:{value:30},envMapIntensity:{value:1}}]),vertexShader:yt.meshphong_vert,fragmentShader:yt.meshphong_frag},standard:{uniforms:Dn([je.common,je.envmap,je.aomap,je.lightmap,je.emissivemap,je.bumpmap,je.normalmap,je.displacementmap,je.roughnessmap,je.metalnessmap,je.fog,je.lights,{emissive:{value:new Ge(0)},roughness:{value:1},metalness:{value:0},envMapIntensity:{value:1}}]),vertexShader:yt.meshphysical_vert,fragmentShader:yt.meshphysical_frag},toon:{uniforms:Dn([je.common,je.aomap,je.lightmap,je.emissivemap,je.bumpmap,je.normalmap,je.displacementmap,je.gradientmap,je.fog,je.lights,{emissive:{value:new Ge(0)}}]),vertexShader:yt.meshtoon_vert,fragmentShader:yt.meshtoon_frag},matcap:{uniforms:Dn([je.common,je.bumpmap,je.normalmap,je.displacementmap,je.fog,{matcap:{value:null}}]),vertexShader:yt.meshmatcap_vert,fragmentShader:yt.meshmatcap_frag},points:{uniforms:Dn([je.points,je.fog]),vertexShader:yt.points_vert,fragmentShader:yt.points_frag},dashed:{uniforms:Dn([je.common,je.fog,{scale:{value:1},dashSize:{value:1},totalSize:{value:2}}]),vertexShader:yt.linedashed_vert,fragmentShader:yt.linedashed_frag},depth:{uniforms:Dn([je.common,je.displacementmap]),vertexShader:yt.depth_vert,fragmentShader:yt.depth_frag},normal:{uniforms:Dn([je.common,je.bumpmap,je.normalmap,je.displacementmap,{opacity:{value:1}}]),vertexShader:yt.meshnormal_vert,fragmentShader:yt.meshnormal_frag},sprite:{uniforms:Dn([je.sprite,je.fog]),vertexShader:yt.sprite_vert,fragmentShader:yt.sprite_frag},background:{uniforms:{uvTransform:{value:new gt},t2D:{value:null},backgroundIntensity:{value:1}},vertexShader:yt.background_vert,fragmentShader:yt.background_frag},backgroundCube:{uniforms:{envMap:{value:null},flipEnvMap:{value:-1},backgroundBlurriness:{value:0},backgroundIntensity:{value:1},backgroundRotation:{value:new gt}},vertexShader:yt.backgroundCube_vert,fragmentShader:yt.backgroundCube_frag},cube:{uniforms:{tCube:{value:null},tFlip:{value:-1},opacity:{value:1}},vertexShader:yt.cube_vert,fragmentShader:yt.cube_frag},equirect:{uniforms:{tEquirect:{value:null}},vertexShader:yt.equirect_vert,fragmentShader:yt.equirect_frag},distance:{uniforms:Dn([je.common,je.displacementmap,{referencePosition:{value:new L},nearDistance:{value:1},farDistance:{value:1e3}}]),vertexShader:yt.distance_vert,fragmentShader:yt.distance_frag},shadow:{uniforms:Dn([je.lights,je.fog,{color:{value:new Ge(0)},opacity:{value:1}}]),vertexShader:yt.shadow_vert,fragmentShader:yt.shadow_frag}};qi.physical={uniforms:Dn([qi.standard.uniforms,{clearcoat:{value:0},clearcoatMap:{value:null},clearcoatMapTransform:{value:new gt},clearcoatNormalMap:{value:null},clearcoatNormalMapTransform:{value:new gt},clearcoatNormalScale:{value:new Re(1,1)},clearcoatRoughness:{value:0},clearcoatRoughnessMap:{value:null},clearcoatRoughnessMapTransform:{value:new gt},dispersion:{value:0},iridescence:{value:0},iridescenceMap:{value:null},iridescenceMapTransform:{value:new gt},iridescenceIOR:{value:1.3},iridescenceThicknessMinimum:{value:100},iridescenceThicknessMaximum:{value:400},iridescenceThicknessMap:{value:null},iridescenceThicknessMapTransform:{value:new gt},sheen:{value:0},sheenColor:{value:new Ge(0)},sheenColorMap:{value:null},sheenColorMapTransform:{value:new gt},sheenRoughness:{value:1},sheenRoughnessMap:{value:null},sheenRoughnessMapTransform:{value:new gt},transmission:{value:0},transmissionMap:{value:null},transmissionMapTransform:{value:new gt},transmissionSamplerSize:{value:new Re},transmissionSamplerMap:{value:null},thickness:{value:0},thicknessMap:{value:null},thicknessMapTransform:{value:new gt},attenuationDistance:{value:0},attenuationColor:{value:new Ge(0)},specularColor:{value:new Ge(1,1,1)},specularColorMap:{value:null},specularColorMapTransform:{value:new gt},specularIntensity:{value:1},specularIntensityMap:{value:null},specularIntensityMapTransform:{value:new gt},anisotropyVector:{value:new Re},anisotropyMap:{value:null},anisotropyMapTransform:{value:new gt}}]),vertexShader:yt.meshphysical_vert,fragmentShader:yt.meshphysical_frag};var Jc={r:0,b:0,g:0},gs=new Yn,tg=new ot;function ng(r,e,t,n,i,s){let a=new Ge(0),o,c,l=i===!0?0:1,d=null,p=0,_=null;function v(x){let h=x.isScene===!0?x.background:null;if(h&&h.isTexture){let f=x.backgroundBlurriness>0;h=e.get(h,f)}return h}function y(x,h){x.getRGB(Jc,bd(r)),t.buffers.color.setClear(Jc.r,Jc.g,Jc.b,h,s)}return{getClearColor:function(){return a},setClearColor:function(x,h=1){a.set(x),l=h,y(a,l)},getClearAlpha:function(){return l},setClearAlpha:function(x){l=x,y(a,l)},render:function(x){let h=!1,f=v(x);f===null?y(a,l):f&&f.isColor&&(y(f,1),h=!0);let g=r.xr.getEnvironmentBlendMode();g==="additive"?t.buffers.color.setClear(0,0,0,1,s):g==="alpha-blend"&&t.buffers.color.setClear(0,0,0,0,s),(r.autoClear||h)&&(t.buffers.depth.setTest(!0),t.buffers.depth.setMask(!0),t.buffers.color.setMask(!0),r.clear(r.autoClearColor,r.autoClearDepth,r.autoClearStencil))},addToRenderList:function(x,h){let f=v(h);f&&(f.isCubeTexture||f.mapping===No)?(c===void 0&&(c=new At(new En(1,1,1),new Hn({name:"BackgroundCubeMaterial",uniforms:ms(qi.backgroundCube.uniforms),vertexShader:qi.backgroundCube.vertexShader,fragmentShader:qi.backgroundCube.fragmentShader,side:Jn,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),c.geometry.deleteAttribute("normal"),c.geometry.deleteAttribute("uv"),c.onBeforeRender=function(g,S,w){this.matrixWorld.copyPosition(w.matrixWorld)},Object.defineProperty(c.material,"envMap",{get:function(){return this.uniforms.envMap.value}}),n.update(c)),gs.copy(h.backgroundRotation),gs.x*=-1,gs.y*=-1,gs.z*=-1,f.isCubeTexture&&f.isRenderTargetTexture===!1&&(gs.y*=-1,gs.z*=-1),c.material.uniforms.envMap.value=f,c.material.uniforms.flipEnvMap.value=f.isCubeTexture&&f.isRenderTargetTexture===!1?-1:1,c.material.uniforms.backgroundBlurriness.value=h.backgroundBlurriness,c.material.uniforms.backgroundIntensity.value=h.backgroundIntensity,c.material.uniforms.backgroundRotation.value.setFromMatrix4(tg.makeRotationFromEuler(gs)),c.material.toneMapped=Rt.getTransfer(f.colorSpace)!==Ot,d===f&&p===f.version&&_===r.toneMapping||(c.material.needsUpdate=!0,d=f,p=f.version,_=r.toneMapping),c.layers.enableAll(),x.unshift(c,c.geometry,c.material,0,0,null)):f&&f.isTexture&&(o===void 0&&(o=new At(new kn(2,2),new Hn({name:"BackgroundMaterial",uniforms:ms(qi.background.uniforms),vertexShader:qi.background.vertexShader,fragmentShader:qi.background.fragmentShader,side:ma,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),o.geometry.deleteAttribute("normal"),Object.defineProperty(o.material,"map",{get:function(){return this.uniforms.t2D.value}}),n.update(o)),o.material.uniforms.t2D.value=f,o.material.uniforms.backgroundIntensity.value=h.backgroundIntensity,o.material.toneMapped=Rt.getTransfer(f.colorSpace)!==Ot,f.matrixAutoUpdate===!0&&f.updateMatrix(),o.material.uniforms.uvTransform.value.copy(f.matrix),d===f&&p===f.version&&_===r.toneMapping||(o.material.needsUpdate=!0,d=f,p=f.version,_=r.toneMapping),o.layers.enableAll(),x.unshift(o,o.geometry,o.material,0,0,null))},dispose:function(){c!==void 0&&(c.geometry.dispose(),c.material.dispose(),c=void 0),o!==void 0&&(o.geometry.dispose(),o.material.dispose(),o=void 0)}}}function ig(r,e){let t=r.getParameter(r.MAX_VERTEX_ATTRIBS),n={},i=l(null),s=i,a=!1;function o(f){return r.bindVertexArray(f)}function c(f){return r.deleteVertexArray(f)}function l(f){let g=[],S=[],w=[];for(let C=0;C<t;C++)g[C]=0,S[C]=0,w[C]=0;return{geometry:null,program:null,wireframe:!1,newAttributes:g,enabledAttributes:S,attributeDivisors:w,object:f,attributes:{},index:null}}function d(){let f=s.newAttributes;for(let g=0,S=f.length;g<S;g++)f[g]=0}function p(f){_(f,0)}function _(f,g){let S=s.newAttributes,w=s.enabledAttributes,C=s.attributeDivisors;S[f]=1,w[f]===0&&(r.enableVertexAttribArray(f),w[f]=1),C[f]!==g&&(r.vertexAttribDivisor(f,g),C[f]=g)}function v(){let f=s.newAttributes,g=s.enabledAttributes;for(let S=0,w=g.length;S<w;S++)g[S]!==f[S]&&(r.disableVertexAttribArray(S),g[S]=0)}function y(f,g,S,w,C,P,H){H===!0?r.vertexAttribIPointer(f,g,S,C,P):r.vertexAttribPointer(f,g,S,w,C,P)}function x(){h(),a=!0,s!==i&&(s=i,o(s.object))}function h(){i.geometry=null,i.program=null,i.wireframe=!1}return{setup:function(f,g,S,w,C){let P=!1,H=function(q,F,ie,oe){let ae=oe.wireframe===!0,se=n[F.id];se===void 0&&(se={},n[F.id]=se);let re=q.isInstancedMesh===!0?q.id:0,ce=se[re];ce===void 0&&(ce={},se[re]=ce);let ge=ce[ie.id];ge===void 0&&(ge={},ce[ie.id]=ge);let Q=ge[ae];return Q===void 0&&(Q=l(r.createVertexArray()),ge[ae]=Q),Q}(f,w,S,g);s!==H&&(s=H,o(s.object)),P=function(q,F,ie,oe){let ae=s.attributes,se=F.attributes,re=0,ce=ie.getAttributes();for(let ge in ce)if(ce[ge].location>=0){let Q=ae[ge],de=se[ge];if(de===void 0&&(ge==="instanceMatrix"&&q.instanceMatrix&&(de=q.instanceMatrix),ge==="instanceColor"&&q.instanceColor&&(de=q.instanceColor)),Q===void 0||Q.attribute!==de||de&&Q.data!==de.data)return!0;re++}return s.attributesNum!==re||s.index!==oe}(f,w,S,C),P&&function(q,F,ie,oe){let ae={},se=F.attributes,re=0,ce=ie.getAttributes();for(let ge in ce)if(ce[ge].location>=0){let Q=se[ge];Q===void 0&&(ge==="instanceMatrix"&&q.instanceMatrix&&(Q=q.instanceMatrix),ge==="instanceColor"&&q.instanceColor&&(Q=q.instanceColor));let de={};de.attribute=Q,Q&&Q.data&&(de.data=Q.data),ae[ge]=de,re++}s.attributes=ae,s.attributesNum=re,s.index=oe}(f,w,S,C),C!==null&&e.update(C,r.ELEMENT_ARRAY_BUFFER),(P||a)&&(a=!1,function(q,F,ie,oe){d();let ae=oe.attributes,se=ie.getAttributes(),re=F.defaultAttributeValues;for(let ce in se){let ge=se[ce];if(ge.location>=0){let Q=ae[ce];if(Q===void 0&&(ce==="instanceMatrix"&&q.instanceMatrix&&(Q=q.instanceMatrix),ce==="instanceColor"&&q.instanceColor&&(Q=q.instanceColor)),Q!==void 0){let de=Q.normalized,_e=Q.itemSize,He=e.get(Q);if(He===void 0)continue;let be=He.buffer,Ne=He.type,Se=He.bytesPerElement,Pe=Ne===r.INT||Ne===r.UNSIGNED_INT||Q.gpuType===Bc;if(Q.isInterleavedBufferAttribute){let De=Q.data,qe=De.stride,Ze=Q.offset;if(De.isInstancedInterleavedBuffer){for(let U=0;U<ge.locationSize;U++)_(ge.location+U,De.meshPerAttribute);q.isInstancedMesh!==!0&&oe._maxInstanceCount===void 0&&(oe._maxInstanceCount=De.meshPerAttribute*De.count)}else for(let U=0;U<ge.locationSize;U++)p(ge.location+U);r.bindBuffer(r.ARRAY_BUFFER,be);for(let U=0;U<ge.locationSize;U++)y(ge.location+U,_e/ge.locationSize,Ne,de,qe*Se,(Ze+_e/ge.locationSize*U)*Se,Pe)}else{if(Q.isInstancedBufferAttribute){for(let De=0;De<ge.locationSize;De++)_(ge.location+De,Q.meshPerAttribute);q.isInstancedMesh!==!0&&oe._maxInstanceCount===void 0&&(oe._maxInstanceCount=Q.meshPerAttribute*Q.count)}else for(let De=0;De<ge.locationSize;De++)p(ge.location+De);r.bindBuffer(r.ARRAY_BUFFER,be);for(let De=0;De<ge.locationSize;De++)y(ge.location+De,_e/ge.locationSize,Ne,de,_e*Se,_e/ge.locationSize*De*Se,Pe)}}else if(re!==void 0){let de=re[ce];if(de!==void 0)switch(de.length){case 2:r.vertexAttrib2fv(ge.location,de);break;case 3:r.vertexAttrib3fv(ge.location,de);break;case 4:r.vertexAttrib4fv(ge.location,de);break;default:r.vertexAttrib1fv(ge.location,de)}}}}v()}(f,g,S,w),C!==null&&r.bindBuffer(r.ELEMENT_ARRAY_BUFFER,e.get(C).buffer))},reset:x,resetDefaultState:h,dispose:function(){x();for(let f in n){let g=n[f];for(let S in g){let w=g[S];for(let C in w){let P=w[C];for(let H in P)c(P[H].object),delete P[H];delete w[C]}}delete n[f]}},releaseStatesOfGeometry:function(f){if(n[f.id]===void 0)return;let g=n[f.id];for(let S in g){let w=g[S];for(let C in w){let P=w[C];for(let H in P)c(P[H].object),delete P[H];delete w[C]}}delete n[f.id]},releaseStatesOfObject:function(f){for(let g in n){let S=n[g],w=f.isInstancedMesh===!0?f.id:0,C=S[w];if(C!==void 0){for(let P in C){let H=C[P];for(let q in H)c(H[q].object),delete H[q];delete C[P]}delete S[w],Object.keys(S).length===0&&delete n[g]}}},releaseStatesOfProgram:function(f){for(let g in n){let S=n[g];for(let w in S){let C=S[w];if(C[f.id]===void 0)continue;let P=C[f.id];for(let H in P)c(P[H].object),delete P[H];delete C[f.id]}}},initAttributes:d,enableAttribute:p,disableUnusedAttributes:v}}function rg(r,e,t){let n;function i(s,a,o){o!==0&&(r.drawArraysInstanced(n,s,a,o),t.update(a,n,o))}this.setMode=function(s){n=s},this.render=function(s,a){r.drawArrays(n,s,a),t.update(a,n,1)},this.renderInstances=i,this.renderMultiDraw=function(s,a,o){if(o===0)return;e.get("WEBGL_multi_draw").multiDrawArraysWEBGL(n,s,0,a,0,o);let c=0;for(let l=0;l<o;l++)c+=a[l];t.update(c,n,1)},this.renderMultiDrawInstances=function(s,a,o,c){if(o===0)return;let l=e.get("WEBGL_multi_draw");if(l===null)for(let d=0;d<s.length;d++)i(s[d],a[d],c[d]);else{l.multiDrawArraysInstancedWEBGL(n,s,0,a,0,c,0,o);let d=0;for(let p=0;p<o;p++)d+=a[p]*c[p];t.update(d,n,1)}}}function sg(r,e,t,n){let i;function s(c){if(c==="highp"){if(r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.HIGH_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.HIGH_FLOAT).precision>0)return"highp";c="mediump"}return c==="mediump"&&r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.MEDIUM_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.MEDIUM_FLOAT).precision>0?"mediump":"lowp"}let a=t.precision!==void 0?t.precision:"highp",o=s(a);return o!==a&&(ct("WebGLRenderer:",a,"not supported, using",o,"instead."),a=o),{isWebGL2:!0,getMaxAnisotropy:function(){if(i!==void 0)return i;if(e.has("EXT_texture_filter_anisotropic")===!0){let c=e.get("EXT_texture_filter_anisotropic");i=r.getParameter(c.MAX_TEXTURE_MAX_ANISOTROPY_EXT)}else i=0;return i},getMaxPrecision:s,textureFormatReadable:function(c){return c===Li||n.convert(c)===r.getParameter(r.IMPLEMENTATION_COLOR_READ_FORMAT)},textureTypeReadable:function(c){let l=c===xi&&(e.has("EXT_color_buffer_half_float")||e.has("EXT_color_buffer_float"));return!(c!==si&&n.convert(c)!==r.getParameter(r.IMPLEMENTATION_COLOR_READ_TYPE)&&c!==_i&&!l)},precision:a,logarithmicDepthBuffer:t.logarithmicDepthBuffer===!0,reversedDepthBuffer:t.reversedDepthBuffer===!0&&e.has("EXT_clip_control"),maxTextures:r.getParameter(r.MAX_TEXTURE_IMAGE_UNITS),maxVertexTextures:r.getParameter(r.MAX_VERTEX_TEXTURE_IMAGE_UNITS),maxTextureSize:r.getParameter(r.MAX_TEXTURE_SIZE),maxCubemapSize:r.getParameter(r.MAX_CUBE_MAP_TEXTURE_SIZE),maxAttributes:r.getParameter(r.MAX_VERTEX_ATTRIBS),maxVertexUniforms:r.getParameter(r.MAX_VERTEX_UNIFORM_VECTORS),maxVaryings:r.getParameter(r.MAX_VARYING_VECTORS),maxFragmentUniforms:r.getParameter(r.MAX_FRAGMENT_UNIFORM_VECTORS),maxSamples:r.getParameter(r.MAX_SAMPLES),samples:r.getParameter(r.SAMPLES)}}function ag(r){let e=this,t=null,n=0,i=!1,s=!1,a=new yn,o=new gt,c={value:null,needsUpdate:!1};function l(d,p,_,v){let y=d!==null?d.length:0,x=null;if(y!==0){if(x=c.value,v!==!0||x===null){let h=_+4*y,f=p.matrixWorldInverse;o.getNormalMatrix(f),(x===null||x.length<h)&&(x=new Float32Array(h));for(let g=0,S=_;g!==y;++g,S+=4)a.copy(d[g]).applyMatrix4(f,o),a.normal.toArray(x,S),x[S+3]=a.constant}c.value=x,c.needsUpdate=!0}return e.numPlanes=y,e.numIntersection=0,x}this.uniform=c,this.numPlanes=0,this.numIntersection=0,this.init=function(d,p){let _=d.length!==0||p||n!==0||i;return i=p,n=d.length,_},this.beginShadows=function(){s=!0,l(null)},this.endShadows=function(){s=!1},this.setGlobalState=function(d,p){t=l(d,p,0)},this.setState=function(d,p,_){let v=d.clippingPlanes,y=d.clipIntersection,x=d.clipShadows,h=r.get(d);if(!i||v===null||v.length===0||s&&!x)s?l(null):function(){c.value!==t&&(c.value=t,c.needsUpdate=n>0),e.numPlanes=n,e.numIntersection=0}();else{let f=s?0:n,g=4*f,S=h.clippingState||null;c.value=S,S=l(v,p,g,_);for(let w=0;w!==g;++w)S[w]=t[w];h.clippingState=S,this.numIntersection=y?this.numPlanes:0,this.numPlanes+=f}}}var lm=[.125,.215,.35,.446,.526,.582],Fo=20,Bo=new ua,cm=new Ge,Td=null,wd=0,Ad=0,Cd=!1,og=new L,$c=class{constructor(e){this._renderer=e,this._pingPongRenderTarget=null,this._lodMax=0,this._cubeSize=0,this._sizeLods=[],this._sigmas=[],this._lodMeshes=[],this._backgroundBox=null,this._cubemapMaterial=null,this._equirectMaterial=null,this._blurMaterial=null,this._ggxMaterial=null}fromScene(e,t=0,n=.1,i=100,s={}){let{size:a=256,position:o=og}=s;Td=this._renderer.getRenderTarget(),wd=this._renderer.getActiveCubeFace(),Ad=this._renderer.getActiveMipmapLevel(),Cd=this._renderer.xr.enabled,this._renderer.xr.enabled=!1,this._setSize(a);let c=this._allocateTargets();return c.depthBuffer=!0,this._sceneToCubeUV(e,n,i,c,o),t>0&&this._blur(c,0,0,t),this._applyPMREM(c),this._cleanup(c),c}fromEquirectangular(e,t=null){return this._fromTexture(e,t)}fromCubemap(e,t=null){return this._fromTexture(e,t)}compileCubemapShader(){this._cubemapMaterial===null&&(this._cubemapMaterial=dm(),this._compileMaterial(this._cubemapMaterial))}compileEquirectangularShader(){this._equirectMaterial===null&&(this._equirectMaterial=um(),this._compileMaterial(this._equirectMaterial))}dispose(){this._dispose(),this._cubemapMaterial!==null&&this._cubemapMaterial.dispose(),this._equirectMaterial!==null&&this._equirectMaterial.dispose(),this._backgroundBox!==null&&(this._backgroundBox.geometry.dispose(),this._backgroundBox.material.dispose())}_setSize(e){this._lodMax=Math.floor(Math.log2(e)),this._cubeSize=Math.pow(2,this._lodMax)}_dispose(){this._blurMaterial!==null&&this._blurMaterial.dispose(),this._ggxMaterial!==null&&this._ggxMaterial.dispose(),this._pingPongRenderTarget!==null&&this._pingPongRenderTarget.dispose();for(let e=0;e<this._lodMeshes.length;e++)this._lodMeshes[e].geometry.dispose()}_cleanup(e){this._renderer.setRenderTarget(Td,wd,Ad),this._renderer.xr.enabled=Cd,e.scissorTest=!1,Ma(e,0,0,e.width,e.height)}_fromTexture(e,t){e.mapping===va||e.mapping===hs?this._setSize(e.image.length===0?16:e.image[0].width||e.image[0].image.width):this._setSize(e.image.width/4),Td=this._renderer.getRenderTarget(),wd=this._renderer.getActiveCubeFace(),Ad=this._renderer.getActiveMipmapLevel(),Cd=this._renderer.xr.enabled,this._renderer.xr.enabled=!1;let n=t||this._allocateTargets();return this._textureToCubeUV(e,n),this._applyPMREM(n),this._cleanup(n),n}_allocateTargets(){let e=3*Math.max(this._cubeSize,112),t=4*this._cubeSize,n={magFilter:xn,minFilter:xn,generateMipmaps:!1,type:xi,format:Li,colorSpace:es,depthBuffer:!1},i=hm(e,t,n);if(this._pingPongRenderTarget===null||this._pingPongRenderTarget.width!==e||this._pingPongRenderTarget.height!==t){this._pingPongRenderTarget!==null&&this._dispose(),this._pingPongRenderTarget=hm(e,t,n);let{_lodMax:s}=this;({lodMeshes:this._lodMeshes,sizeLods:this._sizeLods,sigmas:this._sigmas}=function(a){let o=[],c=[],l=[],d=a,p=a-4+1+lm.length;for(let _=0;_<p;_++){let v=Math.pow(2,d);o.push(v);let y=1/v;_>a-4?y=lm[_-a+4-1]:_===0&&(y=0),c.push(y);let x=1/(v-2),h=-x,f=1+x,g=[h,h,f,h,f,f,h,h,f,f,h,f],S=6,w=6,C=3,P=2,H=1,q=new Float32Array(C*w*S),F=new Float32Array(P*w*S),ie=new Float32Array(H*w*S);for(let ae=0;ae<S;ae++){let se=ae%3*2/3-1,re=ae>2?0:-1,ce=[se,re,0,se+2/3,re,0,se+2/3,re+1,0,se,re,0,se+2/3,re+1,0,se,re+1,0];q.set(ce,C*w*ae),F.set(g,P*w*ae);let ge=[ae,ae,ae,ae,ae,ae];ie.set(ge,H*w*ae)}let oe=new Tt;oe.setAttribute("position",new Mn(q,C)),oe.setAttribute("uv",new Mn(F,P)),oe.setAttribute("faceIndex",new Mn(ie,H)),l.push(new At(oe,null)),d>4&&d--}return{lodMeshes:l,sizeLods:o,sigmas:c}}(s)),this._blurMaterial=function(a,o,c){let l=new Float32Array(Fo),d=new L(0,1,0);return new Hn({name:"SphericalGaussianBlur",defines:{n:Fo,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/c,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},samples:{value:1},weights:{value:l},latitudinal:{value:!1},dTheta:{value:0},mipInt:{value:0},poleAxis:{value:d}},vertexShader:Qc(),fragmentShader:`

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
		`,blending:ji,depthTest:!1,depthWrite:!1})}(s,e,t),this._ggxMaterial=function(a,o,c){return new Hn({name:"PMREMGGXConvolution",defines:{GGX_SAMPLES:256,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/c,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},roughness:{value:0},mipInt:{value:0}},vertexShader:Qc(),fragmentShader:`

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
		`,blending:ji,depthTest:!1,depthWrite:!1})}(s,e,t)}return i}_compileMaterial(e){let t=new At(new Tt,e);this._renderer.compile(t,Bo)}_sceneToCubeUV(e,t,n,i,s){let a=new hn(90,1,t,n),o=[1,-1,1,1,1,1],c=[1,1,1,-1,-1,-1],l=this._renderer,d=l.autoClear,p=l.toneMapping;l.getClearColor(cm),l.toneMapping=Pi,l.autoClear=!1,l.state.buffers.depth.getReversed()&&(l.setRenderTarget(i),l.clearDepth(),l.setRenderTarget(null)),this._backgroundBox===null&&(this._backgroundBox=new At(new En,new nn({name:"PMREM.Background",side:Jn,depthWrite:!1,depthTest:!1})));let _=this._backgroundBox,v=_.material,y=!1,x=e.background;x?x.isColor&&(v.color.copy(x),e.background=null,y=!0):(v.color.copy(cm),y=!0);for(let h=0;h<6;h++){let f=h%3;f===0?(a.up.set(0,o[h],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x+c[h],s.y,s.z)):f===1?(a.up.set(0,0,o[h]),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y+c[h],s.z)):(a.up.set(0,o[h],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y,s.z+c[h]));let g=this._cubeSize;Ma(i,f*g,h>2?g:0,g,g),l.setRenderTarget(i),y&&l.render(_,a),l.render(e,a)}l.toneMapping=p,l.autoClear=d,e.background=x}_textureToCubeUV(e,t){let n=this._renderer,i=e.mapping===va||e.mapping===hs;i?(this._cubemapMaterial===null&&(this._cubemapMaterial=dm()),this._cubemapMaterial.uniforms.flipEnvMap.value=e.isRenderTargetTexture===!1?-1:1):this._equirectMaterial===null&&(this._equirectMaterial=um());let s=i?this._cubemapMaterial:this._equirectMaterial,a=this._lodMeshes[0];a.material=s,s.uniforms.envMap.value=e;let o=this._cubeSize;Ma(t,0,0,3*o,2*o),n.setRenderTarget(t),n.render(a,Bo)}_applyPMREM(e){let t=this._renderer,n=t.autoClear;t.autoClear=!1;let i=this._lodMeshes.length;for(let s=1;s<i;s++)this._applyGGXFilter(e,s-1,s);t.autoClear=n}_applyGGXFilter(e,t,n){let i=this._renderer,s=this._pingPongRenderTarget,a=this._ggxMaterial,o=this._lodMeshes[n];o.material=a;let c=a.uniforms,l=n/(this._lodMeshes.length-1),d=t/(this._lodMeshes.length-1),p=Math.sqrt(l*l-d*d)*(0+1.25*l),{_lodMax:_}=this,v=this._sizeLods[n],y=3*v*(n>_-4?n-_+4:0),x=4*(this._cubeSize-v);c.envMap.value=e.texture,c.roughness.value=p,c.mipInt.value=_-t,Ma(s,y,x,3*v,2*v),i.setRenderTarget(s),i.render(o,Bo),c.envMap.value=s.texture,c.roughness.value=0,c.mipInt.value=_-n,Ma(e,y,x,3*v,2*v),i.setRenderTarget(e),i.render(o,Bo)}_blur(e,t,n,i,s){let a=this._pingPongRenderTarget;this._halfBlur(e,a,t,n,i,"latitudinal",s),this._halfBlur(a,e,n,n,i,"longitudinal",s)}_halfBlur(e,t,n,i,s,a,o){let c=this._renderer,l=this._blurMaterial;a!=="latitudinal"&&a!=="longitudinal"&&ut("blur direction must be either latitudinal or longitudinal!");let d=this._lodMeshes[i];d.material=l;let p=l.uniforms,_=this._sizeLods[n]-1,v=isFinite(s)?Math.PI/(2*_):2*Math.PI/39,y=s/v,x=isFinite(s)?1+Math.floor(3*y):Fo;x>Fo&&ct(`sigmaRadians, ${s}, is too large and will clip, as it requested ${x} samples when the maximum is set to 20`);let h=[],f=0;for(let w=0;w<Fo;++w){let C=w/y,P=Math.exp(-C*C/2);h.push(P),w===0?f+=P:w<x&&(f+=2*P)}for(let w=0;w<h.length;w++)h[w]=h[w]/f;p.envMap.value=e.texture,p.samples.value=x,p.weights.value=h,p.latitudinal.value=a==="latitudinal",o&&(p.poleAxis.value=o);let{_lodMax:g}=this;p.dTheta.value=v,p.mipInt.value=g-n;let S=this._sizeLods[i];Ma(t,3*S*(i>g-4?i-g+4:0),4*(this._cubeSize-S),3*S,2*S),c.setRenderTarget(t),c.render(d,Bo)}};function hm(r,e,t){let n=new bn(r,e,t);return n.texture.mapping=No,n.texture.name="PMREM.cubeUv",n.scissorTest=!0,n}function Ma(r,e,t,n,i){r.viewport.set(e,t,n,i),r.scissor.set(e,t,n,i)}function um(){return new Hn({name:"EquirectangularToCubeUV",uniforms:{envMap:{value:null}},vertexShader:Qc(),fragmentShader:`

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
		`,blending:ji,depthTest:!1,depthWrite:!1})}function dm(){return new Hn({name:"CubemapToCubeUV",uniforms:{envMap:{value:null},flipEnvMap:{value:-1}},vertexShader:Qc(),fragmentShader:`

			precision mediump float;
			precision mediump int;

			uniform float flipEnvMap;

			varying vec3 vOutputDirection;

			uniform samplerCube envMap;

			void main() {

				gl_FragColor = textureCube( envMap, vec3( flipEnvMap * vOutputDirection.x, vOutputDirection.yz ) );

			}
		`,blending:ji,depthTest:!1,depthWrite:!1})}function Qc(){return`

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
	`}var eh=class extends bn{constructor(e=1,t={}){super(e,e,t),this.isWebGLCubeRenderTarget=!0;let n={width:e,height:e,depth:1},i=[n,n,n,n,n,n];this.texture=new po(i),this._setTextureOptions(t),this.texture.isRenderTargetTexture=!0}fromEquirectangularTexture(e,t){this.texture.type=t.type,this.texture.colorSpace=t.colorSpace,this.texture.generateMipmaps=t.generateMipmaps,this.texture.minFilter=t.minFilter,this.texture.magFilter=t.magFilter;let n={uniforms:{tEquirect:{value:null}},vertexShader:`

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
			`},i=new En(5,5,5),s=new Hn({name:"CubemapFromEquirect",uniforms:ms(n.uniforms),vertexShader:n.vertexShader,fragmentShader:n.fragmentShader,side:Jn,blending:ji});s.uniforms.tEquirect.value=t;let a=new At(i,s),o=t.minFilter;return t.minFilter===us&&(t.minFilter=xn),new Lc(1,10,this).update(e,a),t.minFilter=o,a.geometry.dispose(),a.material.dispose(),this}clear(e,t=!0,n=!0,i=!0){let s=e.getRenderTarget();for(let a=0;a<6;a++)e.setRenderTarget(this,a),e.clear(t,n,i);e.setRenderTarget(s)}};function lg(r){let e=new WeakMap,t=new WeakMap,n=null;function i(o,c){return c===Nc?o.mapping=va:c===Oc&&(o.mapping=hs),o}function s(o){let c=o.target;c.removeEventListener("dispose",s);let l=e.get(c);l!==void 0&&(e.delete(c),l.dispose())}function a(o){let c=o.target;c.removeEventListener("dispose",a);let l=t.get(c);l!==void 0&&(t.delete(c),l.dispose())}return{get:function(o,c=!1){return o==null?null:c?function(l){if(l&&l.isTexture){let d=l.mapping,p=d===Nc||d===Oc,_=d===va||d===hs;if(p||_){let v=t.get(l),y=v!==void 0?v.texture.pmremVersion:0;if(l.isRenderTargetTexture&&l.pmremVersion!==y)return n===null&&(n=new $c(r)),v=p?n.fromEquirectangular(l,v):n.fromCubemap(l,v),v.texture.pmremVersion=l.pmremVersion,t.set(l,v),v.texture;if(v!==void 0)return v.texture;{let x=l.image;return p&&x&&x.height>0||_&&x&&function(h){let f=0,g=6;for(let S=0;S<g;S++)h[S]!==void 0&&f++;return f===g}(x)?(n===null&&(n=new $c(r)),v=p?n.fromEquirectangular(l):n.fromCubemap(l),v.texture.pmremVersion=l.pmremVersion,t.set(l,v),l.addEventListener("dispose",a),v.texture):null}}}return l}(o):function(l){if(l&&l.isTexture){let d=l.mapping;if(d===Nc||d===Oc){if(e.has(l))return i(e.get(l).texture,l.mapping);{let p=l.image;if(p&&p.height>0){let _=new eh(p.height);return _.fromEquirectangularTexture(r,l),e.set(l,_),l.addEventListener("dispose",s),i(_.texture,l.mapping)}return null}}}return l}(o)},dispose:function(){e=new WeakMap,t=new WeakMap,n!==null&&(n.dispose(),n=null)}}}function cg(r){let e={};function t(n){if(e[n]!==void 0)return e[n];let i=r.getExtension(n);return e[n]=i,i}return{has:function(n){return t(n)!==null},init:function(){t("EXT_color_buffer_float"),t("WEBGL_clip_cull_distance"),t("OES_texture_float_linear"),t("EXT_color_buffer_half_float"),t("WEBGL_multisampled_render_to_texture"),t("WEBGL_render_shared_exponent")},get:function(n){let i=t(n);return i===null&&io("WebGLRenderer: "+n+" extension not supported."),i}}}function hg(r,e,t,n){let i={},s=new WeakMap;function a(c){let l=c.target;l.index!==null&&e.remove(l.index);for(let p in l.attributes)e.remove(l.attributes[p]);l.removeEventListener("dispose",a),delete i[l.id];let d=s.get(l);d&&(e.remove(d),s.delete(l)),n.releaseStatesOfGeometry(l),l.isInstancedBufferGeometry===!0&&delete l._maxInstanceCount,t.memory.geometries--}function o(c){let l=[],d=c.index,p=c.attributes.position,_=0;if(p===void 0)return;if(d!==null){let x=d.array;_=d.version;for(let h=0,f=x.length;h<f;h+=3){let g=x[h+0],S=x[h+1],w=x[h+2];l.push(g,S,S,w,w,g)}}else{let x=p.array;_=p.version;for(let h=0,f=x.length/3-1;h<f;h+=3){let g=h+0,S=h+1,w=h+2;l.push(g,S,S,w,w,g)}}let v=new(p.count>=65535?lo:oo)(l,1);v.version=_;let y=s.get(c);y&&e.remove(y),s.set(c,v)}return{get:function(c,l){return i[l.id]===!0||(l.addEventListener("dispose",a),i[l.id]=!0,t.memory.geometries++),l},update:function(c){let l=c.attributes;for(let d in l)e.update(l[d],r.ARRAY_BUFFER)},getWireframeAttribute:function(c){let l=s.get(c);if(l){let d=c.index;d!==null&&l.version<d.version&&o(c)}else o(c);return s.get(c)}}}function ug(r,e,t){let n,i,s;function a(o,c,l){l!==0&&(r.drawElementsInstanced(n,c,i,o*s,l),t.update(c,n,l))}this.setMode=function(o){n=o},this.setIndex=function(o){i=o.type,s=o.bytesPerElement},this.render=function(o,c){r.drawElements(n,c,i,o*s),t.update(c,n,1)},this.renderInstances=a,this.renderMultiDraw=function(o,c,l){if(l===0)return;e.get("WEBGL_multi_draw").multiDrawElementsWEBGL(n,c,0,i,o,0,l);let d=0;for(let p=0;p<l;p++)d+=c[p];t.update(d,n,1)},this.renderMultiDrawInstances=function(o,c,l,d){if(l===0)return;let p=e.get("WEBGL_multi_draw");if(p===null)for(let _=0;_<o.length;_++)a(o[_]/s,c[_],d[_]);else{p.multiDrawElementsInstancedWEBGL(n,c,0,i,o,0,d,0,l);let _=0;for(let v=0;v<l;v++)_+=c[v]*d[v];t.update(_,n,1)}}}function dg(r){let e={frame:0,calls:0,triangles:0,points:0,lines:0};return{memory:{geometries:0,textures:0},render:e,programs:null,autoReset:!0,reset:function(){e.calls=0,e.triangles=0,e.points=0,e.lines=0},update:function(t,n,i){switch(e.calls++,n){case r.TRIANGLES:e.triangles+=i*(t/3);break;case r.LINES:e.lines+=i*(t/2);break;case r.LINE_STRIP:e.lines+=i*(t-1);break;case r.LINE_LOOP:e.lines+=i*t;break;case r.POINTS:e.points+=i*t;break;default:ut("WebGLInfo: Unknown draw mode:",n)}}}}function pg(r,e,t){let n=new WeakMap,i=new Ht;return{update:function(s,a,o){let c=s.morphTargetInfluences,l=a.morphAttributes.position||a.morphAttributes.normal||a.morphAttributes.color,d=l!==void 0?l.length:0,p=n.get(a);if(p===void 0||p.count!==d){let q=function(){P.dispose(),n.delete(a),a.removeEventListener("dispose",q)};p!==void 0&&p.texture.dispose();let _=a.morphAttributes.position!==void 0,v=a.morphAttributes.normal!==void 0,y=a.morphAttributes.color!==void 0,x=a.morphAttributes.position||[],h=a.morphAttributes.normal||[],f=a.morphAttributes.color||[],g=0;_===!0&&(g=1),v===!0&&(g=2),y===!0&&(g=3);let S=a.attributes.position.count*g,w=1;S>e.maxTextureSize&&(w=Math.ceil(S/e.maxTextureSize),S=e.maxTextureSize);let C=new Float32Array(S*w*4*d),P=new ro(C,S,w,d);P.type=_i,P.needsUpdate=!0;let H=4*g;for(let F=0;F<d;F++){let ie=x[F],oe=h[F],ae=f[F],se=S*w*4*F;for(let re=0;re<ie.count;re++){let ce=re*H;_===!0&&(i.fromBufferAttribute(ie,re),C[se+ce+0]=i.x,C[se+ce+1]=i.y,C[se+ce+2]=i.z,C[se+ce+3]=0),v===!0&&(i.fromBufferAttribute(oe,re),C[se+ce+4]=i.x,C[se+ce+5]=i.y,C[se+ce+6]=i.z,C[se+ce+7]=0),y===!0&&(i.fromBufferAttribute(ae,re),C[se+ce+8]=i.x,C[se+ce+9]=i.y,C[se+ce+10]=i.z,C[se+ce+11]=ae.itemSize===4?i.w:1)}}p={count:d,texture:P,size:new Re(S,w)},n.set(a,p),a.addEventListener("dispose",q)}if(s.isInstancedMesh===!0&&s.morphTexture!==null)o.getUniforms().setValue(r,"morphTexture",s.morphTexture,t);else{let _=0;for(let y=0;y<c.length;y++)_+=c[y];let v=a.morphTargetsRelative?1:1-_;o.getUniforms().setValue(r,"morphTargetBaseInfluence",v),o.getUniforms().setValue(r,"morphTargetInfluences",c)}o.getUniforms().setValue(r,"morphTargetsTexture",p.texture,t),o.getUniforms().setValue(r,"morphTargetsTextureSize",p.size)}}}function fg(r,e,t,n,i){let s=new WeakMap;function a(o){let c=o.target;c.removeEventListener("dispose",a),n.releaseStatesOfObject(c),t.remove(c.instanceMatrix),c.instanceColor!==null&&t.remove(c.instanceColor)}return{update:function(o){let c=i.render.frame,l=o.geometry,d=e.get(o,l);if(s.get(d)!==c&&(e.update(d),s.set(d,c)),o.isInstancedMesh&&(o.hasEventListener("dispose",a)===!1&&o.addEventListener("dispose",a),s.get(o)!==c&&(t.update(o.instanceMatrix,r.ARRAY_BUFFER),o.instanceColor!==null&&t.update(o.instanceColor,r.ARRAY_BUFFER),s.set(o,c))),o.isSkinnedMesh){let p=o.skeleton;s.get(p)!==c&&(p.update(),s.set(p,c))}return d},dispose:function(){s=new WeakMap}}}var mg={[Cu]:"LINEAR_TONE_MAPPING",[Ru]:"REINHARD_TONE_MAPPING",[Pu]:"CINEON_TONE_MAPPING",[Uo]:"ACES_FILMIC_TONE_MAPPING",[Lu]:"AGX_TONE_MAPPING",[Du]:"NEUTRAL_TONE_MAPPING",[Iu]:"CUSTOM_TONE_MAPPING"};function gg(r,e,t,n,i){let s=new bn(e,t,{type:r,depthBuffer:n,stencilBuffer:i}),a=new bn(e,t,{type:xi,depthBuffer:!1,stencilBuffer:!1}),o=new Tt;o.setAttribute("position",new tt([-1,3,0,-1,-1,0,3,-1,0],3)),o.setAttribute("uv",new tt([0,2,0,0,2,0],2));let c=new _c({uniforms:{tDiffuse:{value:null}},vertexShader:`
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
			}`,depthTest:!1,depthWrite:!1}),l=new At(o,c),d=new ua(-1,1,1,-1,0,1),p,_=null,v=null,y=!1,x=null,h=[],f=!1;this.setSize=function(g,S){s.setSize(g,S),a.setSize(g,S);for(let w=0;w<h.length;w++){let C=h[w];C.setSize&&C.setSize(g,S)}},this.setEffects=function(g){h=g,f=h.length>0&&h[0].isRenderPass===!0;let S=s.width,w=s.height;for(let C=0;C<h.length;C++){let P=h[C];P.setSize&&P.setSize(S,w)}},this.begin=function(g,S){if(y||g.toneMapping===Pi&&h.length===0)return!1;if(x=S,S!==null){let w=S.width,C=S.height;s.width===w&&s.height===C||this.setSize(w,C)}return f===!1&&g.setRenderTarget(s),p=g.toneMapping,g.toneMapping=Pi,!0},this.hasRenderPass=function(){return f},this.end=function(g,S){g.toneMapping=p,y=!0;let w=s,C=a;for(let P=0;P<h.length;P++){let H=h[P];if(H.enabled!==!1&&(H.render(g,C,w,S),H.needsSwap!==!1)){let q=w;w=C,C=q}}if(_!==g.outputColorSpace||v!==g.toneMapping){_=g.outputColorSpace,v=g.toneMapping,c.defines={},Rt.getTransfer(_)===Ot&&(c.defines.SRGB_TRANSFER="");let P=mg[v];P&&(c.defines[P]=""),c.needsUpdate=!0}c.uniforms.tDiffuse.value=w.texture,g.setRenderTarget(x),g.render(l,d),x=null,y=!1},this.isCompositing=function(){return y},this.dispose=function(){s.dispose(),a.dispose(),o.dispose(),c.dispose()}}var Im=new Ln,Id=new Wi(1,1),Lm=new ro,Dm=new jl,Um=new po,pm=[],fm=[],mm=new Float32Array(16),gm=new Float32Array(9),vm=new Float32Array(4);function Sa(r,e,t){let n=r[0];if(n<=0||n>0)return r;let i=e*t,s=pm[i];if(s===void 0&&(s=new Float32Array(i),pm[i]=s),e!==0){n.toArray(s,0);for(let a=1,o=0;a!==e;++a)o+=t,r[a].toArray(s,o)}return s}function un(r,e){if(r.length!==e.length)return!1;for(let t=0,n=r.length;t<n;t++)if(r[t]!==e[t])return!1;return!0}function dn(r,e){for(let t=0,n=e.length;t<n;t++)r[t]=e[t]}function nh(r,e){let t=fm[e];t===void 0&&(t=new Int32Array(e),fm[e]=t);for(let n=0;n!==e;++n)t[n]=r.allocateTextureUnit();return t}function vg(r,e){let t=this.cache;t[0]!==e&&(r.uniform1f(this.addr,e),t[0]=e)}function _g(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2f(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(un(t,e))return;r.uniform2fv(this.addr,e),dn(t,e)}}function xg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3f(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else if(e.r!==void 0)t[0]===e.r&&t[1]===e.g&&t[2]===e.b||(r.uniform3f(this.addr,e.r,e.g,e.b),t[0]=e.r,t[1]=e.g,t[2]=e.b);else{if(un(t,e))return;r.uniform3fv(this.addr,e),dn(t,e)}}function yg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4f(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(un(t,e))return;r.uniform4fv(this.addr,e),dn(t,e)}}function Mg(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(un(t,e))return;r.uniformMatrix2fv(this.addr,!1,e),dn(t,e)}else{if(un(t,n))return;vm.set(n),r.uniformMatrix2fv(this.addr,!1,vm),dn(t,n)}}function bg(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(un(t,e))return;r.uniformMatrix3fv(this.addr,!1,e),dn(t,e)}else{if(un(t,n))return;gm.set(n),r.uniformMatrix3fv(this.addr,!1,gm),dn(t,n)}}function Sg(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(un(t,e))return;r.uniformMatrix4fv(this.addr,!1,e),dn(t,e)}else{if(un(t,n))return;mm.set(n),r.uniformMatrix4fv(this.addr,!1,mm),dn(t,n)}}function Eg(r,e){let t=this.cache;t[0]!==e&&(r.uniform1i(this.addr,e),t[0]=e)}function Tg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2i(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(un(t,e))return;r.uniform2iv(this.addr,e),dn(t,e)}}function wg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3i(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(un(t,e))return;r.uniform3iv(this.addr,e),dn(t,e)}}function Ag(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4i(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(un(t,e))return;r.uniform4iv(this.addr,e),dn(t,e)}}function Cg(r,e){let t=this.cache;t[0]!==e&&(r.uniform1ui(this.addr,e),t[0]=e)}function Rg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2ui(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(un(t,e))return;r.uniform2uiv(this.addr,e),dn(t,e)}}function Pg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3ui(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(un(t,e))return;r.uniform3uiv(this.addr,e),dn(t,e)}}function Ig(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4ui(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(un(t,e))return;r.uniform4uiv(this.addr,e),dn(t,e)}}function Lg(r,e,t){let n=this.cache,i=t.allocateTextureUnit(),s;n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),this.type===r.SAMPLER_2D_SHADOW?(Id.compareFunction=t.isReversedDepthBuffer()?Yc:qc,s=Id):s=Im,t.setTexture2D(e||s,i)}function Dg(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture3D(e||Dm,i)}function Ug(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTextureCube(e||Um,i)}function Ng(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture2DArray(e||Lm,i)}function Og(r,e){r.uniform1fv(this.addr,e)}function Fg(r,e){let t=Sa(e,this.size,2);r.uniform2fv(this.addr,t)}function Bg(r,e){let t=Sa(e,this.size,3);r.uniform3fv(this.addr,t)}function zg(r,e){let t=Sa(e,this.size,4);r.uniform4fv(this.addr,t)}function kg(r,e){let t=Sa(e,this.size,4);r.uniformMatrix2fv(this.addr,!1,t)}function Hg(r,e){let t=Sa(e,this.size,9);r.uniformMatrix3fv(this.addr,!1,t)}function Gg(r,e){let t=Sa(e,this.size,16);r.uniformMatrix4fv(this.addr,!1,t)}function Vg(r,e){r.uniform1iv(this.addr,e)}function Wg(r,e){r.uniform2iv(this.addr,e)}function jg(r,e){r.uniform3iv(this.addr,e)}function Xg(r,e){r.uniform4iv(this.addr,e)}function qg(r,e){r.uniform1uiv(this.addr,e)}function Yg(r,e){r.uniform2uiv(this.addr,e)}function Zg(r,e){r.uniform3uiv(this.addr,e)}function Jg(r,e){r.uniform4uiv(this.addr,e)}function Kg(r,e,t){let n=this.cache,i=e.length,s=nh(t,i),a;un(n,s)||(r.uniform1iv(this.addr,s),dn(n,s)),a=this.type===r.SAMPLER_2D_SHADOW?Id:Im;for(let o=0;o!==i;++o)t.setTexture2D(e[o]||a,s[o])}function $g(r,e,t){let n=this.cache,i=e.length,s=nh(t,i);un(n,s)||(r.uniform1iv(this.addr,s),dn(n,s));for(let a=0;a!==i;++a)t.setTexture3D(e[a]||Dm,s[a])}function Qg(r,e,t){let n=this.cache,i=e.length,s=nh(t,i);un(n,s)||(r.uniform1iv(this.addr,s),dn(n,s));for(let a=0;a!==i;++a)t.setTextureCube(e[a]||Um,s[a])}function e1(r,e,t){let n=this.cache,i=e.length,s=nh(t,i);un(n,s)||(r.uniform1iv(this.addr,s),dn(n,s));for(let a=0;a!==i;++a)t.setTexture2DArray(e[a]||Lm,s[a])}var Ld=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.setValue=function(i){switch(i){case 5126:return vg;case 35664:return _g;case 35665:return xg;case 35666:return yg;case 35674:return Mg;case 35675:return bg;case 35676:return Sg;case 5124:case 35670:return Eg;case 35667:case 35671:return Tg;case 35668:case 35672:return wg;case 35669:case 35673:return Ag;case 5125:return Cg;case 36294:return Rg;case 36295:return Pg;case 36296:return Ig;case 35678:case 36198:case 36298:case 36306:case 35682:return Lg;case 35679:case 36299:case 36307:return Dg;case 35680:case 36300:case 36308:case 36293:return Ug;case 36289:case 36303:case 36311:case 36292:return Ng}}(t.type)}},Dd=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.size=t.size,this.setValue=function(i){switch(i){case 5126:return Og;case 35664:return Fg;case 35665:return Bg;case 35666:return zg;case 35674:return kg;case 35675:return Hg;case 35676:return Gg;case 5124:case 35670:return Vg;case 35667:case 35671:return Wg;case 35668:case 35672:return jg;case 35669:case 35673:return Xg;case 5125:return qg;case 36294:return Yg;case 36295:return Zg;case 36296:return Jg;case 35678:case 36198:case 36298:case 36306:case 35682:return Kg;case 35679:case 36299:case 36307:return $g;case 35680:case 36300:case 36308:case 36293:return Qg;case 36289:case 36303:case 36311:case 36292:return e1}}(t.type)}},Ud=class{constructor(e){this.id=e,this.seq=[],this.map={}}setValue(e,t,n){let i=this.seq;for(let s=0,a=i.length;s!==a;++s){let o=i[s];o.setValue(e,t[o.id],n)}}},Rd=/(\w+)(\])?(\[|\.)?/g;function _m(r,e){r.seq.push(e),r.map[e.id]=e}function t1(r,e,t){let n=r.name,i=n.length;for(Rd.lastIndex=0;;){let s=Rd.exec(n),a=Rd.lastIndex,o=s[1],c=s[2]==="]",l=s[3];if(c&&(o|=0),l===void 0||l==="["&&a+2===i){_m(t,l===void 0?new Ld(o,r,e):new Dd(o,r,e));break}{let d=t.map[o];d===void 0&&(d=new Ud(o),_m(t,d)),t=d}}}var ba=class{constructor(e,t){this.seq=[],this.map={};let n=e.getProgramParameter(t,e.ACTIVE_UNIFORMS);for(let a=0;a<n;++a){let o=e.getActiveUniform(t,a);t1(o,e.getUniformLocation(t,o.name),this)}let i=[],s=[];for(let a of this.seq)a.type===e.SAMPLER_2D_SHADOW||a.type===e.SAMPLER_CUBE_SHADOW||a.type===e.SAMPLER_2D_ARRAY_SHADOW?i.push(a):s.push(a);i.length>0&&(this.seq=i.concat(s))}setValue(e,t,n,i){let s=this.map[t];s!==void 0&&s.setValue(e,n,i)}setOptional(e,t,n){let i=t[n];i!==void 0&&this.setValue(e,n,i)}static upload(e,t,n,i){for(let s=0,a=t.length;s!==a;++s){let o=t[s],c=n[o.id];c.needsUpdate!==!1&&o.setValue(e,c.value,i)}}static seqWithValue(e,t){let n=[];for(let i=0,s=e.length;i!==s;++i){let a=e[i];a.id in t&&n.push(a)}return n}};function xm(r,e,t){let n=r.createShader(e);return r.shaderSource(n,t),r.compileShader(n),n}var n1=0,ym=new gt;function Mm(r,e,t){let n=r.getShaderParameter(e,r.COMPILE_STATUS),i=(r.getShaderInfoLog(e)||"").trim();if(n&&i==="")return"";let s=/ERROR: 0:(\d+)/.exec(i);if(s){let a=parseInt(s[1]);return t.toUpperCase()+`

`+i+`

`+function(o,c){let l=o.split(`
`),d=[],p=Math.max(c-6,0),_=Math.min(c+6,l.length);for(let v=p;v<_;v++){let y=v+1;d.push(`${y===c?">":" "} ${y}: ${l[v]}`)}return d.join(`
`)}(r.getShaderSource(e),a)}return i}function i1(r,e){let t=function(n){Rt._getMatrix(ym,Rt.workingColorSpace,n);let i=`mat3( ${ym.elements.map(s=>s.toFixed(4))} )`;switch(Rt.getTransfer(n)){case no:return[i,"LinearTransferOETF"];case Ot:return[i,"sRGBTransferOETF"];default:return ct("WebGLProgram: Unsupported color space: ",n),[i,"LinearTransferOETF"]}}(e);return[`vec4 ${r}( vec4 value ) {`,`	return ${t[1]}( vec4( value.rgb * ${t[0]}, value.a ) );`,"}"].join(`
`)}var r1={[Cu]:"Linear",[Ru]:"Reinhard",[Pu]:"Cineon",[Uo]:"ACESFilmic",[Lu]:"AgX",[Du]:"Neutral",[Iu]:"Custom"};function s1(r,e){let t=r1[e];return t===void 0?(ct("WebGLProgram: Unsupported toneMapping:",e),"vec3 "+r+"( vec3 color ) { return LinearToneMapping( color ); }"):"vec3 "+r+"( vec3 color ) { return "+t+"ToneMapping( color ); }"}var Kc=new L;function a1(){return Rt.getLuminanceCoefficients(Kc),["float luminance( const in vec3 rgb ) {",`	const vec3 weights = vec3( ${Kc.x.toFixed(4)}, ${Kc.y.toFixed(4)}, ${Kc.z.toFixed(4)} );`,"	return dot( weights, rgb );","}"].join(`
`)}function zo(r){return r!==""}function bm(r,e){let t=e.numSpotLightShadows+e.numSpotLightMaps-e.numSpotLightShadowsWithMaps;return r.replace(/NUM_DIR_LIGHTS/g,e.numDirLights).replace(/NUM_SPOT_LIGHTS/g,e.numSpotLights).replace(/NUM_SPOT_LIGHT_MAPS/g,e.numSpotLightMaps).replace(/NUM_SPOT_LIGHT_COORDS/g,t).replace(/NUM_RECT_AREA_LIGHTS/g,e.numRectAreaLights).replace(/NUM_POINT_LIGHTS/g,e.numPointLights).replace(/NUM_HEMI_LIGHTS/g,e.numHemiLights).replace(/NUM_DIR_LIGHT_SHADOWS/g,e.numDirLightShadows).replace(/NUM_SPOT_LIGHT_SHADOWS_WITH_MAPS/g,e.numSpotLightShadowsWithMaps).replace(/NUM_SPOT_LIGHT_SHADOWS/g,e.numSpotLightShadows).replace(/NUM_POINT_LIGHT_SHADOWS/g,e.numPointLightShadows)}function Sm(r,e){return r.replace(/NUM_CLIPPING_PLANES/g,e.numClippingPlanes).replace(/UNION_CLIPPING_PLANES/g,e.numClippingPlanes-e.numClipIntersection)}var o1=/^[ \t]*#include +<([\w\d./]+)>/gm;function Nd(r){return r.replace(o1,c1)}var l1=new Map;function c1(r,e){let t=yt[e];if(t===void 0){let n=l1.get(e);if(n===void 0)throw new Error("Can not resolve #include <"+e+">");t=yt[n],ct('WebGLRenderer: Shader chunk "%s" has been deprecated. Use "%s" instead.',e,n)}return Nd(t)}var h1=/#pragma unroll_loop_start\s+for\s*\(\s*int\s+i\s*=\s*(\d+)\s*;\s*i\s*<\s*(\d+)\s*;\s*i\s*\+\+\s*\)\s*{([\s\S]+?)}\s+#pragma unroll_loop_end/g;function Em(r){return r.replace(h1,u1)}function u1(r,e,t,n){let i="";for(let s=parseInt(e);s<parseInt(t);s++)i+=n.replace(/\[\s*i\s*\]/g,"[ "+s+" ]").replace(/UNROLLED_LOOP_INDEX/g,s);return i}function Tm(r){let e=`precision ${r.precision} float;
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
#define LOW_PRECISION`),e}var d1={[ls]:"SHADOWMAP_TYPE_PCF",[fa]:"SHADOWMAP_TYPE_VSM"},p1={[va]:"ENVMAP_TYPE_CUBE",[hs]:"ENVMAP_TYPE_CUBE",[No]:"ENVMAP_TYPE_CUBE_UV"},f1={[hs]:"ENVMAP_MODE_REFRACTION"},m1={[Bf]:"ENVMAP_BLENDING_MULTIPLY",[zf]:"ENVMAP_BLENDING_MIX",[kf]:"ENVMAP_BLENDING_ADD"};function g1(r,e,t,n){let i=r.getContext(),s=t.defines,a=t.vertexShader,o=t.fragmentShader,c=function(oe){return d1[oe.shadowMapType]||"SHADOWMAP_TYPE_BASIC"}(t),l=function(oe){return oe.envMap===!1?"ENVMAP_TYPE_CUBE":p1[oe.envMapMode]||"ENVMAP_TYPE_CUBE"}(t),d=function(oe){return oe.envMap===!1?"ENVMAP_MODE_REFLECTION":f1[oe.envMapMode]||"ENVMAP_MODE_REFLECTION"}(t),p=function(oe){return oe.envMap===!1?"ENVMAP_BLENDING_NONE":m1[oe.combine]||"ENVMAP_BLENDING_NONE"}(t),_=function(oe){let ae=oe.envMapCubeUVHeight;if(ae===null)return null;let se=Math.log2(ae)-2,re=1/ae;return{texelWidth:1/(3*Math.max(Math.pow(2,se),112)),texelHeight:re,maxMip:se}}(t),v=function(oe){return[oe.extensionClipCullDistance?"#extension GL_ANGLE_clip_cull_distance : require":"",oe.extensionMultiDraw?"#extension GL_ANGLE_multi_draw : require":""].filter(zo).join(`
`)}(t),y=function(oe){let ae=[];for(let se in oe){let re=oe[se];re!==!1&&ae.push("#define "+se+" "+re)}return ae.join(`
`)}(s),x=i.createProgram(),h,f,g=t.glslVersion?"#version "+t.glslVersion+`
`:"";t.isRawShaderMaterial?(h=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,y].filter(zo).join(`
`),h.length>0&&(h+=`
`),f=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,y].filter(zo).join(`
`),f.length>0&&(f+=`
`)):(h=[Tm(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,y,t.extensionClipCullDistance?"#define USE_CLIP_DISTANCE":"",t.batching?"#define USE_BATCHING":"",t.batchingColor?"#define USE_BATCHING_COLOR":"",t.instancing?"#define USE_INSTANCING":"",t.instancingColor?"#define USE_INSTANCING_COLOR":"",t.instancingMorph?"#define USE_INSTANCING_MORPH":"",t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.map?"#define USE_MAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+d:"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.displacementMap?"#define USE_DISPLACEMENTMAP":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.mapUv?"#define MAP_UV "+t.mapUv:"",t.alphaMapUv?"#define ALPHAMAP_UV "+t.alphaMapUv:"",t.lightMapUv?"#define LIGHTMAP_UV "+t.lightMapUv:"",t.aoMapUv?"#define AOMAP_UV "+t.aoMapUv:"",t.emissiveMapUv?"#define EMISSIVEMAP_UV "+t.emissiveMapUv:"",t.bumpMapUv?"#define BUMPMAP_UV "+t.bumpMapUv:"",t.normalMapUv?"#define NORMALMAP_UV "+t.normalMapUv:"",t.displacementMapUv?"#define DISPLACEMENTMAP_UV "+t.displacementMapUv:"",t.metalnessMapUv?"#define METALNESSMAP_UV "+t.metalnessMapUv:"",t.roughnessMapUv?"#define ROUGHNESSMAP_UV "+t.roughnessMapUv:"",t.anisotropyMapUv?"#define ANISOTROPYMAP_UV "+t.anisotropyMapUv:"",t.clearcoatMapUv?"#define CLEARCOATMAP_UV "+t.clearcoatMapUv:"",t.clearcoatNormalMapUv?"#define CLEARCOAT_NORMALMAP_UV "+t.clearcoatNormalMapUv:"",t.clearcoatRoughnessMapUv?"#define CLEARCOAT_ROUGHNESSMAP_UV "+t.clearcoatRoughnessMapUv:"",t.iridescenceMapUv?"#define IRIDESCENCEMAP_UV "+t.iridescenceMapUv:"",t.iridescenceThicknessMapUv?"#define IRIDESCENCE_THICKNESSMAP_UV "+t.iridescenceThicknessMapUv:"",t.sheenColorMapUv?"#define SHEEN_COLORMAP_UV "+t.sheenColorMapUv:"",t.sheenRoughnessMapUv?"#define SHEEN_ROUGHNESSMAP_UV "+t.sheenRoughnessMapUv:"",t.specularMapUv?"#define SPECULARMAP_UV "+t.specularMapUv:"",t.specularColorMapUv?"#define SPECULAR_COLORMAP_UV "+t.specularColorMapUv:"",t.specularIntensityMapUv?"#define SPECULAR_INTENSITYMAP_UV "+t.specularIntensityMapUv:"",t.transmissionMapUv?"#define TRANSMISSIONMAP_UV "+t.transmissionMapUv:"",t.thicknessMapUv?"#define THICKNESSMAP_UV "+t.thicknessMapUv:"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors?"#define USE_COLOR":"",t.vertexAlphas?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.flatShading?"#define FLAT_SHADED":"",t.skinning?"#define USE_SKINNING":"",t.morphTargets?"#define USE_MORPHTARGETS":"",t.morphNormals&&t.flatShading===!1?"#define USE_MORPHNORMALS":"",t.morphColors?"#define USE_MORPHCOLORS":"",t.morphTargetsCount>0?"#define MORPHTARGETS_TEXTURE_STRIDE "+t.morphTextureStride:"",t.morphTargetsCount>0?"#define MORPHTARGETS_COUNT "+t.morphTargetsCount:"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+c:"",t.sizeAttenuation?"#define USE_SIZEATTENUATION":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 modelMatrix;","uniform mat4 modelViewMatrix;","uniform mat4 projectionMatrix;","uniform mat4 viewMatrix;","uniform mat3 normalMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;","#ifdef USE_INSTANCING","	attribute mat4 instanceMatrix;","#endif","#ifdef USE_INSTANCING_COLOR","	attribute vec3 instanceColor;","#endif","#ifdef USE_INSTANCING_MORPH","	uniform sampler2D morphTexture;","#endif","attribute vec3 position;","attribute vec3 normal;","attribute vec2 uv;","#ifdef USE_UV1","	attribute vec2 uv1;","#endif","#ifdef USE_UV2","	attribute vec2 uv2;","#endif","#ifdef USE_UV3","	attribute vec2 uv3;","#endif","#ifdef USE_TANGENT","	attribute vec4 tangent;","#endif","#if defined( USE_COLOR_ALPHA )","	attribute vec4 color;","#elif defined( USE_COLOR )","	attribute vec3 color;","#endif","#ifdef USE_SKINNING","	attribute vec4 skinIndex;","	attribute vec4 skinWeight;","#endif",`
`].filter(zo).join(`
`),f=[Tm(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,y,t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.alphaToCoverage?"#define ALPHA_TO_COVERAGE":"",t.map?"#define USE_MAP":"",t.matcap?"#define USE_MATCAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+l:"",t.envMap?"#define "+d:"",t.envMap?"#define "+p:"",_?"#define CUBEUV_TEXEL_WIDTH "+_.texelWidth:"",_?"#define CUBEUV_TEXEL_HEIGHT "+_.texelHeight:"",_?"#define CUBEUV_MAX_MIP "+_.maxMip+".0":"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoat?"#define USE_CLEARCOAT":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.dispersion?"#define USE_DISPERSION":"",t.iridescence?"#define USE_IRIDESCENCE":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaTest?"#define USE_ALPHATEST":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.sheen?"#define USE_SHEEN":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors||t.instancingColor?"#define USE_COLOR":"",t.vertexAlphas||t.batchingColor?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.gradientMap?"#define USE_GRADIENTMAP":"",t.flatShading?"#define FLAT_SHADED":"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+c:"",t.premultipliedAlpha?"#define PREMULTIPLIED_ALPHA":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.decodeVideoTexture?"#define DECODE_VIDEO_TEXTURE":"",t.decodeVideoTextureEmissive?"#define DECODE_VIDEO_TEXTURE_EMISSIVE":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 viewMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;",t.toneMapping!==Pi?"#define TONE_MAPPING":"",t.toneMapping!==Pi?yt.tonemapping_pars_fragment:"",t.toneMapping!==Pi?s1("toneMapping",t.toneMapping):"",t.dithering?"#define DITHERING":"",t.opaque?"#define OPAQUE":"",yt.colorspace_pars_fragment,i1("linearToOutputTexel",t.outputColorSpace),a1(),t.useDepthPacking?"#define DEPTH_PACKING "+t.depthPacking:"",`
`].filter(zo).join(`
`)),a=Nd(a),a=bm(a,t),a=Sm(a,t),o=Nd(o),o=bm(o,t),o=Sm(o,t),a=Em(a),o=Em(o),t.isRawShaderMaterial!==!0&&(g=`#version 300 es
`,h=[v,"#define attribute in","#define varying out","#define texture2D texture"].join(`
`)+`
`+h,f=["#define varying in",t.glslVersion===xd?"":"layout(location = 0) out highp vec4 pc_fragColor;",t.glslVersion===xd?"":"#define gl_FragColor pc_fragColor","#define gl_FragDepthEXT gl_FragDepth","#define texture2D texture","#define textureCube texture","#define texture2DProj textureProj","#define texture2DLodEXT textureLod","#define texture2DProjLodEXT textureProjLod","#define textureCubeLodEXT textureLod","#define texture2DGradEXT textureGrad","#define texture2DProjGradEXT textureProjGrad","#define textureCubeGradEXT textureGrad"].join(`
`)+`
`+f);let S=g+h+a,w=g+f+o,C=xm(i,i.VERTEX_SHADER,S),P=xm(i,i.FRAGMENT_SHADER,w);function H(oe){if(r.debug.checkShaderErrors){let ae=i.getProgramInfoLog(x)||"",se=i.getShaderInfoLog(C)||"",re=i.getShaderInfoLog(P)||"",ce=ae.trim(),ge=se.trim(),Q=re.trim(),de=!0,_e=!0;if(i.getProgramParameter(x,i.LINK_STATUS)===!1)if(de=!1,typeof r.debug.onShaderError=="function")r.debug.onShaderError(i,x,C,P);else{let He=Mm(i,C,"vertex"),be=Mm(i,P,"fragment");ut("THREE.WebGLProgram: Shader Error "+i.getError()+" - VALIDATE_STATUS "+i.getProgramParameter(x,i.VALIDATE_STATUS)+`

Material Name: `+oe.name+`
Material Type: `+oe.type+`

Program Info Log: `+ce+`
`+He+`
`+be)}else ce!==""?ct("WebGLProgram: Program Info Log:",ce):ge!==""&&Q!==""||(_e=!1);_e&&(oe.diagnostics={runnable:de,programLog:ce,vertexShader:{log:ge,prefix:h},fragmentShader:{log:Q,prefix:f}})}i.deleteShader(C),i.deleteShader(P),q=new ba(i,x),F=function(ae,se){let re={},ce=ae.getProgramParameter(se,ae.ACTIVE_ATTRIBUTES);for(let ge=0;ge<ce;ge++){let Q=ae.getActiveAttrib(se,ge),de=Q.name,_e=1;Q.type===ae.FLOAT_MAT2&&(_e=2),Q.type===ae.FLOAT_MAT3&&(_e=3),Q.type===ae.FLOAT_MAT4&&(_e=4),re[de]={type:Q.type,location:ae.getAttribLocation(se,de),locationSize:_e}}return re}(i,x)}let q,F;i.attachShader(x,C),i.attachShader(x,P),t.index0AttributeName!==void 0?i.bindAttribLocation(x,0,t.index0AttributeName):t.morphTargets===!0&&i.bindAttribLocation(x,0,"position"),i.linkProgram(x),this.getUniforms=function(){return q===void 0&&H(this),q},this.getAttributes=function(){return F===void 0&&H(this),F};let ie=t.rendererExtensionParallelShaderCompile===!1;return this.isReady=function(){return ie===!1&&(ie=i.getProgramParameter(x,37297)),ie},this.destroy=function(){n.releaseStatesOfProgram(this),i.deleteProgram(x),this.program=void 0},this.type=t.shaderType,this.name=t.shaderName,this.id=n1++,this.cacheKey=e,this.usedTimes=1,this.program=x,this.vertexShader=C,this.fragmentShader=P,this}var v1=0,Od=class{constructor(){this.shaderCache=new Map,this.materialCache=new Map}update(e){let t=e.vertexShader,n=e.fragmentShader,i=this._getShaderStage(t),s=this._getShaderStage(n),a=this._getShaderCacheForMaterial(e);return a.has(i)===!1&&(a.add(i),i.usedTimes++),a.has(s)===!1&&(a.add(s),s.usedTimes++),this}remove(e){let t=this.materialCache.get(e);for(let n of t)n.usedTimes--,n.usedTimes===0&&this.shaderCache.delete(n.code);return this.materialCache.delete(e),this}getVertexShaderID(e){return this._getShaderStage(e.vertexShader).id}getFragmentShaderID(e){return this._getShaderStage(e.fragmentShader).id}dispose(){this.shaderCache.clear(),this.materialCache.clear()}_getShaderCacheForMaterial(e){let t=this.materialCache,n=t.get(e);return n===void 0&&(n=new Set,t.set(e,n)),n}_getShaderStage(e){let t=this.shaderCache,n=t.get(e);return n===void 0&&(n=new Fd(e),t.set(e,n)),n}},Fd=class{constructor(e){this.id=v1++,this.code=e,this.usedTimes=0}};function _1(r,e,t,n,i,s){let a=new aa,o=new Od,c=new Set,l=[],d=new Map,p=n.logarithmicDepthBuffer,_=n.precision,v={MeshDepthMaterial:"depth",MeshDistanceMaterial:"distance",MeshNormalMaterial:"normal",MeshBasicMaterial:"basic",MeshLambertMaterial:"lambert",MeshPhongMaterial:"phong",MeshToonMaterial:"toon",MeshStandardMaterial:"physical",MeshPhysicalMaterial:"physical",MeshMatcapMaterial:"matcap",LineBasicMaterial:"basic",LineDashedMaterial:"dashed",PointsMaterial:"points",ShadowMaterial:"shadow",SpriteMaterial:"sprite"};function y(x){return c.add(x),x===0?"uv":`uv${x}`}return{getParameters:function(x,h,f,g,S){let w=g.fog,C=S.geometry,P=x.isMeshStandardMaterial||x.isMeshLambertMaterial||x.isMeshPhongMaterial?g.environment:null,H=x.isMeshStandardMaterial||x.isMeshLambertMaterial&&!x.envMap||x.isMeshPhongMaterial&&!x.envMap,q=e.get(x.envMap||P,H),F=q&&q.mapping===No?q.image.height:null,ie=v[x.type];x.precision!==null&&(_=n.getMaxPrecision(x.precision),_!==x.precision&&ct("WebGLProgram.getParameters:",x.precision,"not supported, using",_,"instead."));let oe=C.morphAttributes.position||C.morphAttributes.normal||C.morphAttributes.color,ae=oe!==void 0?oe.length:0,se,re,ce,ge,Q=0;if(C.morphAttributes.position!==void 0&&(Q=1),C.morphAttributes.normal!==void 0&&(Q=2),C.morphAttributes.color!==void 0&&(Q=3),ie){let le=qi[ie];se=le.vertexShader,re=le.fragmentShader}else se=x.vertexShader,re=x.fragmentShader,o.update(x),ce=o.getVertexShaderID(x),ge=o.getFragmentShaderID(x);let de=r.getRenderTarget(),_e=r.state.buffers.depth.getReversed(),He=S.isInstancedMesh===!0,be=S.isBatchedMesh===!0,Ne=!!x.map,Se=!!x.matcap,Pe=!!q,De=!!x.aoMap,qe=!!x.lightMap,Ze=!!x.bumpMap,U=!!x.normalMap,D=!!x.displacementMap,$=!!x.emissiveMap,Y=!!x.metalnessMap,R=!!x.roughnessMap,z=x.anisotropy>0,K=x.clearcoat>0,ee=x.dispersion>0,xe=x.iridescence>0,ve=x.sheen>0,te=x.transmission>0,A=z&&!!x.anisotropyMap,X=K&&!!x.clearcoatMap,I=K&&!!x.clearcoatNormalMap,k=K&&!!x.clearcoatRoughnessMap,V=xe&&!!x.iridescenceMap,O=xe&&!!x.iridescenceThicknessMap,ne=ve&&!!x.sheenColorMap,G=ve&&!!x.sheenRoughnessMap,Me=!!x.specularMap,ye=!!x.specularColorMap,ue=!!x.specularIntensityMap,Ie=te&&!!x.transmissionMap,Ye=te&&!!x.thicknessMap,Ue=!!x.gradientMap,it=!!x.alphaMap,lt=x.alphaTest>0,Ut=!!x.alphaHash,Ve=!!x.extensions,ke=Pi;x.toneMapped&&(de!==null&&de.isXRRenderTarget!==!0||(ke=r.toneMapping));let Fe={shaderID:ie,shaderType:x.type,shaderName:x.name,vertexShader:se,fragmentShader:re,defines:x.defines,customVertexShaderID:ce,customFragmentShaderID:ge,isRawShaderMaterial:x.isRawShaderMaterial===!0,glslVersion:x.glslVersion,precision:_,batching:be,batchingColor:be&&S._colorsTexture!==null,instancing:He,instancingColor:He&&S.instanceColor!==null,instancingMorph:He&&S.morphTexture!==null,outputColorSpace:de===null?r.outputColorSpace:de.isXRRenderTarget===!0?de.texture.colorSpace:es,alphaToCoverage:!!x.alphaToCoverage,map:Ne,matcap:Se,envMap:Pe,envMapMode:Pe&&q.mapping,envMapCubeUVHeight:F,aoMap:De,lightMap:qe,bumpMap:Ze,normalMap:U,displacementMap:D,emissiveMap:$,normalMapObjectSpace:U&&x.normalMapType===jf,normalMapTangentSpace:U&&x.normalMapType===Wf,metalnessMap:Y,roughnessMap:R,anisotropy:z,anisotropyMap:A,clearcoat:K,clearcoatMap:X,clearcoatNormalMap:I,clearcoatRoughnessMap:k,dispersion:ee,iridescence:xe,iridescenceMap:V,iridescenceThicknessMap:O,sheen:ve,sheenColorMap:ne,sheenRoughnessMap:G,specularMap:Me,specularColorMap:ye,specularIntensityMap:ue,transmission:te,transmissionMap:Ie,thicknessMap:Ye,gradientMap:Ue,opaque:x.transparent===!1&&x.blending===Do&&x.alphaToCoverage===!1,alphaMap:it,alphaTest:lt,alphaHash:Ut,combine:x.combine,mapUv:Ne&&y(x.map.channel),aoMapUv:De&&y(x.aoMap.channel),lightMapUv:qe&&y(x.lightMap.channel),bumpMapUv:Ze&&y(x.bumpMap.channel),normalMapUv:U&&y(x.normalMap.channel),displacementMapUv:D&&y(x.displacementMap.channel),emissiveMapUv:$&&y(x.emissiveMap.channel),metalnessMapUv:Y&&y(x.metalnessMap.channel),roughnessMapUv:R&&y(x.roughnessMap.channel),anisotropyMapUv:A&&y(x.anisotropyMap.channel),clearcoatMapUv:X&&y(x.clearcoatMap.channel),clearcoatNormalMapUv:I&&y(x.clearcoatNormalMap.channel),clearcoatRoughnessMapUv:k&&y(x.clearcoatRoughnessMap.channel),iridescenceMapUv:V&&y(x.iridescenceMap.channel),iridescenceThicknessMapUv:O&&y(x.iridescenceThicknessMap.channel),sheenColorMapUv:ne&&y(x.sheenColorMap.channel),sheenRoughnessMapUv:G&&y(x.sheenRoughnessMap.channel),specularMapUv:Me&&y(x.specularMap.channel),specularColorMapUv:ye&&y(x.specularColorMap.channel),specularIntensityMapUv:ue&&y(x.specularIntensityMap.channel),transmissionMapUv:Ie&&y(x.transmissionMap.channel),thicknessMapUv:Ye&&y(x.thicknessMap.channel),alphaMapUv:it&&y(x.alphaMap.channel),vertexTangents:!!C.attributes.tangent&&(U||z),vertexColors:x.vertexColors,vertexAlphas:x.vertexColors===!0&&!!C.attributes.color&&C.attributes.color.itemSize===4,pointsUvs:S.isPoints===!0&&!!C.attributes.uv&&(Ne||it),fog:!!w,useFog:x.fog===!0,fogExp2:!!w&&w.isFogExp2,flatShading:x.wireframe===!1&&(x.flatShading===!0||C.attributes.normal===void 0&&U===!1&&(x.isMeshLambertMaterial||x.isMeshPhongMaterial||x.isMeshStandardMaterial||x.isMeshPhysicalMaterial)),sizeAttenuation:x.sizeAttenuation===!0,logarithmicDepthBuffer:p,reversedDepthBuffer:_e,skinning:S.isSkinnedMesh===!0,morphTargets:C.morphAttributes.position!==void 0,morphNormals:C.morphAttributes.normal!==void 0,morphColors:C.morphAttributes.color!==void 0,morphTargetsCount:ae,morphTextureStride:Q,numDirLights:h.directional.length,numPointLights:h.point.length,numSpotLights:h.spot.length,numSpotLightMaps:h.spotLightMap.length,numRectAreaLights:h.rectArea.length,numHemiLights:h.hemi.length,numDirLightShadows:h.directionalShadowMap.length,numPointLightShadows:h.pointShadowMap.length,numSpotLightShadows:h.spotShadowMap.length,numSpotLightShadowsWithMaps:h.numSpotLightShadowsWithMaps,numLightProbes:h.numLightProbes,numClippingPlanes:s.numPlanes,numClipIntersection:s.numIntersection,dithering:x.dithering,shadowMapEnabled:r.shadowMap.enabled&&f.length>0,shadowMapType:r.shadowMap.type,toneMapping:ke,decodeVideoTexture:Ne&&x.map.isVideoTexture===!0&&Rt.getTransfer(x.map.colorSpace)===Ot,decodeVideoTextureEmissive:$&&x.emissiveMap.isVideoTexture===!0&&Rt.getTransfer(x.emissiveMap.colorSpace)===Ot,premultipliedAlpha:x.premultipliedAlpha,doubleSided:x.side===Gn,flipSided:x.side===Jn,useDepthPacking:x.depthPacking>=0,depthPacking:x.depthPacking||0,index0AttributeName:x.index0AttributeName,extensionClipCullDistance:Ve&&x.extensions.clipCullDistance===!0&&t.has("WEBGL_clip_cull_distance"),extensionMultiDraw:(Ve&&x.extensions.multiDraw===!0||be)&&t.has("WEBGL_multi_draw"),rendererExtensionParallelShaderCompile:t.has("KHR_parallel_shader_compile"),customProgramCacheKey:x.customProgramCacheKey()};return Fe.vertexUv1s=c.has(1),Fe.vertexUv2s=c.has(2),Fe.vertexUv3s=c.has(3),c.clear(),Fe},getProgramCacheKey:function(x){let h=[];if(x.shaderID?h.push(x.shaderID):(h.push(x.customVertexShaderID),h.push(x.customFragmentShaderID)),x.defines!==void 0)for(let f in x.defines)h.push(f),h.push(x.defines[f]);return x.isRawShaderMaterial===!1&&(function(f,g){f.push(g.precision),f.push(g.outputColorSpace),f.push(g.envMapMode),f.push(g.envMapCubeUVHeight),f.push(g.mapUv),f.push(g.alphaMapUv),f.push(g.lightMapUv),f.push(g.aoMapUv),f.push(g.bumpMapUv),f.push(g.normalMapUv),f.push(g.displacementMapUv),f.push(g.emissiveMapUv),f.push(g.metalnessMapUv),f.push(g.roughnessMapUv),f.push(g.anisotropyMapUv),f.push(g.clearcoatMapUv),f.push(g.clearcoatNormalMapUv),f.push(g.clearcoatRoughnessMapUv),f.push(g.iridescenceMapUv),f.push(g.iridescenceThicknessMapUv),f.push(g.sheenColorMapUv),f.push(g.sheenRoughnessMapUv),f.push(g.specularMapUv),f.push(g.specularColorMapUv),f.push(g.specularIntensityMapUv),f.push(g.transmissionMapUv),f.push(g.thicknessMapUv),f.push(g.combine),f.push(g.fogExp2),f.push(g.sizeAttenuation),f.push(g.morphTargetsCount),f.push(g.morphAttributeCount),f.push(g.numDirLights),f.push(g.numPointLights),f.push(g.numSpotLights),f.push(g.numSpotLightMaps),f.push(g.numHemiLights),f.push(g.numRectAreaLights),f.push(g.numDirLightShadows),f.push(g.numPointLightShadows),f.push(g.numSpotLightShadows),f.push(g.numSpotLightShadowsWithMaps),f.push(g.numLightProbes),f.push(g.shadowMapType),f.push(g.toneMapping),f.push(g.numClippingPlanes),f.push(g.numClipIntersection),f.push(g.depthPacking)}(h,x),function(f,g){a.disableAll(),g.instancing&&a.enable(0),g.instancingColor&&a.enable(1),g.instancingMorph&&a.enable(2),g.matcap&&a.enable(3),g.envMap&&a.enable(4),g.normalMapObjectSpace&&a.enable(5),g.normalMapTangentSpace&&a.enable(6),g.clearcoat&&a.enable(7),g.iridescence&&a.enable(8),g.alphaTest&&a.enable(9),g.vertexColors&&a.enable(10),g.vertexAlphas&&a.enable(11),g.vertexUv1s&&a.enable(12),g.vertexUv2s&&a.enable(13),g.vertexUv3s&&a.enable(14),g.vertexTangents&&a.enable(15),g.anisotropy&&a.enable(16),g.alphaHash&&a.enable(17),g.batching&&a.enable(18),g.dispersion&&a.enable(19),g.batchingColor&&a.enable(20),g.gradientMap&&a.enable(21),f.push(a.mask),a.disableAll(),g.fog&&a.enable(0),g.useFog&&a.enable(1),g.flatShading&&a.enable(2),g.logarithmicDepthBuffer&&a.enable(3),g.reversedDepthBuffer&&a.enable(4),g.skinning&&a.enable(5),g.morphTargets&&a.enable(6),g.morphNormals&&a.enable(7),g.morphColors&&a.enable(8),g.premultipliedAlpha&&a.enable(9),g.shadowMapEnabled&&a.enable(10),g.doubleSided&&a.enable(11),g.flipSided&&a.enable(12),g.useDepthPacking&&a.enable(13),g.dithering&&a.enable(14),g.transmission&&a.enable(15),g.sheen&&a.enable(16),g.opaque&&a.enable(17),g.pointsUvs&&a.enable(18),g.decodeVideoTexture&&a.enable(19),g.decodeVideoTextureEmissive&&a.enable(20),g.alphaToCoverage&&a.enable(21),f.push(a.mask)}(h,x),h.push(r.outputColorSpace)),h.push(x.customProgramCacheKey),h.join()},getUniforms:function(x){let h=v[x.type],f;if(h){let g=qi[h];f=am.clone(g.uniforms)}else f=x.uniforms;return f},acquireProgram:function(x,h){let f=d.get(h);return f!==void 0?++f.usedTimes:(f=new g1(r,h,x,i),l.push(f),d.set(h,f)),f},releaseProgram:function(x){if(--x.usedTimes===0){let h=l.indexOf(x);l[h]=l[l.length-1],l.pop(),d.delete(x.cacheKey),x.destroy()}},releaseShaderCache:function(x){o.remove(x)},programs:l,dispose:function(){o.dispose()}}}function x1(){let r=new WeakMap;return{has:function(e){return r.has(e)},get:function(e){let t=r.get(e);return t===void 0&&(t={},r.set(e,t)),t},remove:function(e){r.delete(e)},update:function(e,t,n){r.get(e)[t]=n},dispose:function(){r=new WeakMap}}}function y1(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.material.id!==e.material.id?r.material.id-e.material.id:r.materialVariant!==e.materialVariant?r.materialVariant-e.materialVariant:r.z!==e.z?r.z-e.z:r.id-e.id}function wm(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.z!==e.z?e.z-r.z:r.id-e.id}function Am(){let r=[],e=0,t=[],n=[],i=[];function s(o){let c=0;return o.isInstancedMesh&&(c+=2),o.isSkinnedMesh&&(c+=1),c}function a(o,c,l,d,p,_){let v=r[e];return v===void 0?(v={id:o.id,object:o,geometry:c,material:l,materialVariant:s(o),groupOrder:d,renderOrder:o.renderOrder,z:p,group:_},r[e]=v):(v.id=o.id,v.object=o,v.geometry=c,v.material=l,v.materialVariant=s(o),v.groupOrder=d,v.renderOrder=o.renderOrder,v.z=p,v.group=_),e++,v}return{opaque:t,transmissive:n,transparent:i,init:function(){e=0,t.length=0,n.length=0,i.length=0},push:function(o,c,l,d,p,_){let v=a(o,c,l,d,p,_);l.transmission>0?n.push(v):l.transparent===!0?i.push(v):t.push(v)},unshift:function(o,c,l,d,p,_){let v=a(o,c,l,d,p,_);l.transmission>0?n.unshift(v):l.transparent===!0?i.unshift(v):t.unshift(v)},finish:function(){for(let o=e,c=r.length;o<c;o++){let l=r[o];if(l.id===null)break;l.id=null,l.object=null,l.geometry=null,l.material=null,l.group=null}},sort:function(o,c){t.length>1&&t.sort(o||y1),n.length>1&&n.sort(c||wm),i.length>1&&i.sort(c||wm)}}}function M1(){let r=new WeakMap;return{get:function(e,t){let n=r.get(e),i;return n===void 0?(i=new Am,r.set(e,[i])):t>=n.length?(i=new Am,n.push(i)):i=n[t],i},dispose:function(){r=new WeakMap}}}function b1(){let r={};return{get:function(e){if(r[e.id]!==void 0)return r[e.id];let t;switch(e.type){case"DirectionalLight":t={direction:new L,color:new Ge};break;case"SpotLight":t={position:new L,direction:new L,color:new Ge,distance:0,coneCos:0,penumbraCos:0,decay:0};break;case"PointLight":t={position:new L,color:new Ge,distance:0,decay:0};break;case"HemisphereLight":t={direction:new L,skyColor:new Ge,groundColor:new Ge};break;case"RectAreaLight":t={color:new Ge,position:new L,halfWidth:new L,halfHeight:new L}}return r[e.id]=t,t}}}var S1=0;function E1(r,e){return(e.castShadow?2:0)-(r.castShadow?2:0)+(e.map?1:0)-(r.map?1:0)}function T1(r){let e=new b1,t=function(){let o={};return{get:function(c){if(o[c.id]!==void 0)return o[c.id];let l;switch(c.type){case"DirectionalLight":case"SpotLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Re};break;case"PointLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Re,shadowCameraNear:1,shadowCameraFar:1e3}}return o[c.id]=l,l}}}(),n={version:0,hash:{directionalLength:-1,pointLength:-1,spotLength:-1,rectAreaLength:-1,hemiLength:-1,numDirectionalShadows:-1,numPointShadows:-1,numSpotShadows:-1,numSpotMaps:-1,numLightProbes:-1},ambient:[0,0,0],probe:[],directional:[],directionalShadow:[],directionalShadowMap:[],directionalShadowMatrix:[],spot:[],spotLightMap:[],spotShadow:[],spotShadowMap:[],spotLightMatrix:[],rectArea:[],rectAreaLTC1:null,rectAreaLTC2:null,point:[],pointShadow:[],pointShadowMap:[],pointShadowMatrix:[],hemi:[],numSpotLightShadowsWithMaps:0,numLightProbes:0};for(let o=0;o<9;o++)n.probe.push(new L);let i=new L,s=new ot,a=new ot;return{setup:function(o){let c=0,l=0,d=0;for(let H=0;H<9;H++)n.probe[H].set(0,0,0);let p=0,_=0,v=0,y=0,x=0,h=0,f=0,g=0,S=0,w=0,C=0;o.sort(E1);for(let H=0,q=o.length;H<q;H++){let F=o[H],ie=F.color,oe=F.intensity,ae=F.distance,se=null;if(F.shadow&&F.shadow.map&&(se=F.shadow.map.texture.format===ya?F.shadow.map.texture:F.shadow.map.depthTexture||F.shadow.map.texture),F.isAmbientLight)c+=ie.r*oe,l+=ie.g*oe,d+=ie.b*oe;else if(F.isLightProbe){for(let re=0;re<9;re++)n.probe[re].addScaledVector(F.sh.coefficients[re],oe);C++}else if(F.isDirectionalLight){let re=e.get(F);if(re.color.copy(F.color).multiplyScalar(F.intensity),F.castShadow){let ce=F.shadow,ge=t.get(F);ge.shadowIntensity=ce.intensity,ge.shadowBias=ce.bias,ge.shadowNormalBias=ce.normalBias,ge.shadowRadius=ce.radius,ge.shadowMapSize=ce.mapSize,n.directionalShadow[p]=ge,n.directionalShadowMap[p]=se,n.directionalShadowMatrix[p]=F.shadow.matrix,h++}n.directional[p]=re,p++}else if(F.isSpotLight){let re=e.get(F);re.position.setFromMatrixPosition(F.matrixWorld),re.color.copy(ie).multiplyScalar(oe),re.distance=ae,re.coneCos=Math.cos(F.angle),re.penumbraCos=Math.cos(F.angle*(1-F.penumbra)),re.decay=F.decay,n.spot[v]=re;let ce=F.shadow;if(F.map&&(n.spotLightMap[S]=F.map,S++,ce.updateMatrices(F),F.castShadow&&w++),n.spotLightMatrix[v]=ce.matrix,F.castShadow){let ge=t.get(F);ge.shadowIntensity=ce.intensity,ge.shadowBias=ce.bias,ge.shadowNormalBias=ce.normalBias,ge.shadowRadius=ce.radius,ge.shadowMapSize=ce.mapSize,n.spotShadow[v]=ge,n.spotShadowMap[v]=se,g++}v++}else if(F.isRectAreaLight){let re=e.get(F);re.color.copy(ie).multiplyScalar(oe),re.halfWidth.set(.5*F.width,0,0),re.halfHeight.set(0,.5*F.height,0),n.rectArea[y]=re,y++}else if(F.isPointLight){let re=e.get(F);if(re.color.copy(F.color).multiplyScalar(F.intensity),re.distance=F.distance,re.decay=F.decay,F.castShadow){let ce=F.shadow,ge=t.get(F);ge.shadowIntensity=ce.intensity,ge.shadowBias=ce.bias,ge.shadowNormalBias=ce.normalBias,ge.shadowRadius=ce.radius,ge.shadowMapSize=ce.mapSize,ge.shadowCameraNear=ce.camera.near,ge.shadowCameraFar=ce.camera.far,n.pointShadow[_]=ge,n.pointShadowMap[_]=se,n.pointShadowMatrix[_]=F.shadow.matrix,f++}n.point[_]=re,_++}else if(F.isHemisphereLight){let re=e.get(F);re.skyColor.copy(F.color).multiplyScalar(oe),re.groundColor.copy(F.groundColor).multiplyScalar(oe),n.hemi[x]=re,x++}}y>0&&(r.has("OES_texture_float_linear")===!0?(n.rectAreaLTC1=je.LTC_FLOAT_1,n.rectAreaLTC2=je.LTC_FLOAT_2):(n.rectAreaLTC1=je.LTC_HALF_1,n.rectAreaLTC2=je.LTC_HALF_2)),n.ambient[0]=c,n.ambient[1]=l,n.ambient[2]=d;let P=n.hash;P.directionalLength===p&&P.pointLength===_&&P.spotLength===v&&P.rectAreaLength===y&&P.hemiLength===x&&P.numDirectionalShadows===h&&P.numPointShadows===f&&P.numSpotShadows===g&&P.numSpotMaps===S&&P.numLightProbes===C||(n.directional.length=p,n.spot.length=v,n.rectArea.length=y,n.point.length=_,n.hemi.length=x,n.directionalShadow.length=h,n.directionalShadowMap.length=h,n.pointShadow.length=f,n.pointShadowMap.length=f,n.spotShadow.length=g,n.spotShadowMap.length=g,n.directionalShadowMatrix.length=h,n.pointShadowMatrix.length=f,n.spotLightMatrix.length=g+S-w,n.spotLightMap.length=S,n.numSpotLightShadowsWithMaps=w,n.numLightProbes=C,P.directionalLength=p,P.pointLength=_,P.spotLength=v,P.rectAreaLength=y,P.hemiLength=x,P.numDirectionalShadows=h,P.numPointShadows=f,P.numSpotShadows=g,P.numSpotMaps=S,P.numLightProbes=C,n.version=S1++)},setupView:function(o,c){let l=0,d=0,p=0,_=0,v=0,y=c.matrixWorldInverse;for(let x=0,h=o.length;x<h;x++){let f=o[x];if(f.isDirectionalLight){let g=n.directional[l];g.direction.setFromMatrixPosition(f.matrixWorld),i.setFromMatrixPosition(f.target.matrixWorld),g.direction.sub(i),g.direction.transformDirection(y),l++}else if(f.isSpotLight){let g=n.spot[p];g.position.setFromMatrixPosition(f.matrixWorld),g.position.applyMatrix4(y),g.direction.setFromMatrixPosition(f.matrixWorld),i.setFromMatrixPosition(f.target.matrixWorld),g.direction.sub(i),g.direction.transformDirection(y),p++}else if(f.isRectAreaLight){let g=n.rectArea[_];g.position.setFromMatrixPosition(f.matrixWorld),g.position.applyMatrix4(y),a.identity(),s.copy(f.matrixWorld),s.premultiply(y),a.extractRotation(s),g.halfWidth.set(.5*f.width,0,0),g.halfHeight.set(0,.5*f.height,0),g.halfWidth.applyMatrix4(a),g.halfHeight.applyMatrix4(a),_++}else if(f.isPointLight){let g=n.point[d];g.position.setFromMatrixPosition(f.matrixWorld),g.position.applyMatrix4(y),d++}else if(f.isHemisphereLight){let g=n.hemi[v];g.direction.setFromMatrixPosition(f.matrixWorld),g.direction.transformDirection(y),v++}}},state:n}}function Cm(r){let e=new T1(r),t=[],n=[],i={lightsArray:t,shadowsArray:n,camera:null,lights:e,transmissionRenderTarget:{}};return{init:function(s){i.camera=s,t.length=0,n.length=0},state:i,setupLights:function(){e.setup(t)},setupLightsView:function(s){e.setupView(t,s)},pushLight:function(s){t.push(s)},pushShadow:function(s){n.push(s)}}}function w1(r){let e=new WeakMap;return{get:function(t,n=0){let i=e.get(t),s;return i===void 0?(s=new Cm(r),e.set(t,[s])):n>=i.length?(s=new Cm(r),i.push(s)):s=i[n],s},dispose:function(){e=new WeakMap}}}var A1=[new L(1,0,0),new L(-1,0,0),new L(0,1,0),new L(0,-1,0),new L(0,0,1),new L(0,0,-1)],C1=[new L(0,-1,0),new L(0,-1,0),new L(0,0,1),new L(0,0,-1),new L(0,-1,0),new L(0,-1,0)],Rm=new ot,ko=new L,Pd=new L;function R1(r,e,t){let n=new Ir,i=new Re,s=new Re,a=new Ht,o=new xc,c=new yc,l={},d=t.maxTextureSize,p={[ma]:Jn,[Jn]:ma,[Gn]:Gn},_=new Hn({defines:{VSM_SAMPLES:8},uniforms:{shadow_pass:{value:null},resolution:{value:new Re},radius:{value:4}},vertexShader:`void main() {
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
}`}),v=_.clone();v.defines.HORIZONTAL_PASS=1;let y=new Tt;y.setAttribute("position",new Mn(new Float32Array([-1,-1,.5,3,-1,.5,-1,3,.5]),3));let x=new At(y,_),h=this;this.enabled=!1,this.autoUpdate=!0,this.needsUpdate=!1,this.type=ls;let f=this.type;function g(P,H){let q=e.update(x);_.defines.VSM_SAMPLES!==P.blurSamples&&(_.defines.VSM_SAMPLES=P.blurSamples,v.defines.VSM_SAMPLES=P.blurSamples,_.needsUpdate=!0,v.needsUpdate=!0),P.mapPass===null&&(P.mapPass=new bn(i.x,i.y,{format:ya,type:xi})),_.uniforms.shadow_pass.value=P.map.depthTexture,_.uniforms.resolution.value=P.mapSize,_.uniforms.radius.value=P.radius,r.setRenderTarget(P.mapPass),r.clear(),r.renderBufferDirect(H,null,q,_,x,null),v.uniforms.shadow_pass.value=P.mapPass.texture,v.uniforms.resolution.value=P.mapSize,v.uniforms.radius.value=P.radius,r.setRenderTarget(P.map),r.clear(),r.renderBufferDirect(H,null,q,v,x,null)}function S(P,H,q,F){let ie=null,oe=q.isPointLight===!0?P.customDistanceMaterial:P.customDepthMaterial;if(oe!==void 0)ie=oe;else if(ie=q.isPointLight===!0?c:o,r.localClippingEnabled&&H.clipShadows===!0&&Array.isArray(H.clippingPlanes)&&H.clippingPlanes.length!==0||H.displacementMap&&H.displacementScale!==0||H.alphaMap&&H.alphaTest>0||H.map&&H.alphaTest>0||H.alphaToCoverage===!0){let ae=ie.uuid,se=H.uuid,re=l[ae];re===void 0&&(re={},l[ae]=re);let ce=re[se];ce===void 0&&(ce=ie.clone(),re[se]=ce,H.addEventListener("dispose",C)),ie=ce}return ie.visible=H.visible,ie.wireframe=H.wireframe,ie.side=F===fa?H.shadowSide!==null?H.shadowSide:H.side:H.shadowSide!==null?H.shadowSide:p[H.side],ie.alphaMap=H.alphaMap,ie.alphaTest=H.alphaToCoverage===!0?.5:H.alphaTest,ie.map=H.map,ie.clipShadows=H.clipShadows,ie.clippingPlanes=H.clippingPlanes,ie.clipIntersection=H.clipIntersection,ie.displacementMap=H.displacementMap,ie.displacementScale=H.displacementScale,ie.displacementBias=H.displacementBias,ie.wireframeLinewidth=H.wireframeLinewidth,ie.linewidth=H.linewidth,q.isPointLight===!0&&ie.isMeshDistanceMaterial===!0&&(r.properties.get(ie).light=q),ie}function w(P,H,q,F,ie){if(P.visible===!1)return;if(P.layers.test(H.layers)&&(P.isMesh||P.isLine||P.isPoints)&&(P.castShadow||P.receiveShadow&&ie===fa)&&(!P.frustumCulled||n.intersectsObject(P))){P.modelViewMatrix.multiplyMatrices(q.matrixWorldInverse,P.matrixWorld);let ae=e.update(P),se=P.material;if(Array.isArray(se)){let re=ae.groups;for(let ce=0,ge=re.length;ce<ge;ce++){let Q=re[ce],de=se[Q.materialIndex];if(de&&de.visible){let _e=S(P,de,F,ie);P.onBeforeShadow(r,P,H,q,ae,_e,Q),r.renderBufferDirect(q,null,ae,_e,P,Q),P.onAfterShadow(r,P,H,q,ae,_e,Q)}}}else if(se.visible){let re=S(P,se,F,ie);P.onBeforeShadow(r,P,H,q,ae,re,null),r.renderBufferDirect(q,null,ae,re,P,null),P.onAfterShadow(r,P,H,q,ae,re,null)}}let oe=P.children;for(let ae=0,se=oe.length;ae<se;ae++)w(oe[ae],H,q,F,ie)}function C(P){P.target.removeEventListener("dispose",C);for(let H in l){let q=l[H],F=P.target.uuid;F in q&&(q[F].dispose(),delete q[F])}}this.render=function(P,H,q){if(h.enabled===!1||h.autoUpdate===!1&&h.needsUpdate===!1||P.length===0)return;this.type===vf&&(ct("WebGLShadowMap: PCFSoftShadowMap has been deprecated. Using PCFShadowMap instead."),this.type=ls);let F=r.getRenderTarget(),ie=r.getActiveCubeFace(),oe=r.getActiveMipmapLevel(),ae=r.state;ae.setBlending(ji),ae.buffers.depth.getReversed()===!0?ae.buffers.color.setClear(0,0,0,0):ae.buffers.color.setClear(1,1,1,1),ae.buffers.depth.setTest(!0),ae.setScissorTest(!1);let se=f!==this.type;se&&H.traverse(function(re){re.material&&(Array.isArray(re.material)?re.material.forEach(ce=>ce.needsUpdate=!0):re.material.needsUpdate=!0)});for(let re=0,ce=P.length;re<ce;re++){let ge=P[re],Q=ge.shadow;if(Q===void 0){ct("WebGLShadowMap:",ge,"has no shadow.");continue}if(Q.autoUpdate===!1&&Q.needsUpdate===!1)continue;i.copy(Q.mapSize);let de=Q.getFrameExtents();i.multiply(de),s.copy(Q.mapSize),(i.x>d||i.y>d)&&(i.x>d&&(s.x=Math.floor(d/de.x),i.x=s.x*de.x,Q.mapSize.x=s.x),i.y>d&&(s.y=Math.floor(d/de.y),i.y=s.y*de.y,Q.mapSize.y=s.y));let _e=r.state.buffers.depth.getReversed();if(Q.camera._reversedDepth=_e,Q.map===null||se===!0){if(Q.map!==null&&(Q.map.depthTexture!==null&&(Q.map.depthTexture.dispose(),Q.map.depthTexture=null),Q.map.dispose()),this.type===fa){if(ge.isPointLight){ct("WebGLShadowMap: VSM shadow maps are not supported for PointLights. Use PCF or BasicShadowMap instead.");continue}Q.map=new bn(i.x,i.y,{format:ya,type:xi,minFilter:xn,magFilter:xn,generateMipmaps:!1}),Q.map.texture.name=ge.name+".shadowMap",Q.map.depthTexture=new Wi(i.x,i.y,_i),Q.map.depthTexture.name=ge.name+".shadowMapDepth",Q.map.depthTexture.format=zr,Q.map.depthTexture.compareFunction=null,Q.map.depthTexture.minFilter=gi,Q.map.depthTexture.magFilter=gi}else ge.isPointLight?(Q.map=new eh(i.x),Q.map.depthTexture=new Zl(i.x,Ii)):(Q.map=new bn(i.x,i.y),Q.map.depthTexture=new Wi(i.x,i.y,Ii)),Q.map.depthTexture.name=ge.name+".shadowMap",Q.map.depthTexture.format=zr,this.type===ls?(Q.map.depthTexture.compareFunction=_e?Yc:qc,Q.map.depthTexture.minFilter=xn,Q.map.depthTexture.magFilter=xn):(Q.map.depthTexture.compareFunction=null,Q.map.depthTexture.minFilter=gi,Q.map.depthTexture.magFilter=gi);Q.camera.updateProjectionMatrix()}let He=Q.map.isWebGLCubeRenderTarget?6:1;for(let be=0;be<He;be++){if(Q.map.isWebGLCubeRenderTarget)r.setRenderTarget(Q.map,be),r.clear();else{be===0&&(r.setRenderTarget(Q.map),r.clear());let Ne=Q.getViewport(be);a.set(s.x*Ne.x,s.y*Ne.y,s.x*Ne.z,s.y*Ne.w),ae.viewport(a)}if(ge.isPointLight){let Ne=Q.camera,Se=Q.matrix,Pe=ge.distance||Ne.far;Pe!==Ne.far&&(Ne.far=Pe,Ne.updateProjectionMatrix()),ko.setFromMatrixPosition(ge.matrixWorld),Ne.position.copy(ko),Pd.copy(Ne.position),Pd.add(A1[be]),Ne.up.copy(C1[be]),Ne.lookAt(Pd),Ne.updateMatrixWorld(),Se.makeTranslation(-ko.x,-ko.y,-ko.z),Rm.multiplyMatrices(Ne.projectionMatrix,Ne.matrixWorldInverse),Q._frustum.setFromProjectionMatrix(Rm,Ne.coordinateSystem,Ne.reversedDepth)}else Q.updateMatrices(ge);n=Q.getFrustum(),w(H,q,Q.camera,ge,this.type)}Q.isPointLightShadow!==!0&&this.type===fa&&g(Q,q),Q.needsUpdate=!1}f=this.type,h.needsUpdate=!1,r.setRenderTarget(F,ie,oe)}}function P1(r,e){let t=new function(){let R=!1,z=new Ht,K=null,ee=new Ht(0,0,0,0);return{setMask:function(xe){K===xe||R||(r.colorMask(xe,xe,xe,xe),K=xe)},setLocked:function(xe){R=xe},setClear:function(xe,ve,te,A,X){X===!0&&(xe*=A,ve*=A,te*=A),z.set(xe,ve,te,A),ee.equals(z)===!1&&(r.clearColor(xe,ve,te,A),ee.copy(z))},reset:function(){R=!1,K=null,ee.set(-1,0,0,0)}}},n=new function(){let R=!1,z=!1,K=null,ee=null,xe=null;return{setReversed:function(ve){if(z!==ve){let te=e.get("EXT_clip_control");ve?te.clipControlEXT(te.LOWER_LEFT_EXT,te.ZERO_TO_ONE_EXT):te.clipControlEXT(te.LOWER_LEFT_EXT,te.NEGATIVE_ONE_TO_ONE_EXT),z=ve;let A=xe;xe=null,this.setClear(A)}},getReversed:function(){return z},setTest:function(ve){ve?Pe(r.DEPTH_TEST):De(r.DEPTH_TEST)},setMask:function(ve){K===ve||R||(r.depthMask(ve),K=ve)},setFunc:function(ve){if(z&&(ve=tm[ve]),ee!==ve){switch(ve){case Mu:r.depthFunc(r.NEVER);break;case bu:r.depthFunc(r.ALWAYS);break;case Su:r.depthFunc(r.LESS);break;case Uc:r.depthFunc(r.LEQUAL);break;case Eu:r.depthFunc(r.EQUAL);break;case Tu:r.depthFunc(r.GEQUAL);break;case wu:r.depthFunc(r.GREATER);break;case Au:r.depthFunc(r.NOTEQUAL);break;default:r.depthFunc(r.LEQUAL)}ee=ve}},setLocked:function(ve){R=ve},setClear:function(ve){xe!==ve&&(xe=ve,z&&(ve=1-ve),r.clearDepth(ve))},reset:function(){R=!1,K=null,ee=null,xe=null,z=!1}}},i=new function(){let R=!1,z=null,K=null,ee=null,xe=null,ve=null,te=null,A=null,X=null;return{setTest:function(I){R||(I?Pe(r.STENCIL_TEST):De(r.STENCIL_TEST))},setMask:function(I){z===I||R||(r.stencilMask(I),z=I)},setFunc:function(I,k,V){K===I&&ee===k&&xe===V||(r.stencilFunc(I,k,V),K=I,ee=k,xe=V)},setOp:function(I,k,V){ve===I&&te===k&&A===V||(r.stencilOp(I,k,V),ve=I,te=k,A=V)},setLocked:function(I){R=I},setClear:function(I){X!==I&&(r.clearStencil(I),X=I)},reset:function(){R=!1,z=null,K=null,ee=null,xe=null,ve=null,te=null,A=null,X=null}}},s=new WeakMap,a=new WeakMap,o={},c={},l=new WeakMap,d=[],p=null,_=!1,v=null,y=null,x=null,h=null,f=null,g=null,S=null,w=new Ge(0,0,0),C=0,P=!1,H=null,q=null,F=null,ie=null,oe=null,ae=r.getParameter(r.MAX_COMBINED_TEXTURE_IMAGE_UNITS),se=!1,re=0,ce=r.getParameter(r.VERSION);ce.indexOf("WebGL")!==-1?(re=parseFloat(/^WebGL (\d)/.exec(ce)[1]),se=re>=1):ce.indexOf("OpenGL ES")!==-1&&(re=parseFloat(/^OpenGL ES (\d)/.exec(ce)[1]),se=re>=2);let ge=null,Q={},de=r.getParameter(r.SCISSOR_BOX),_e=r.getParameter(r.VIEWPORT),He=new Ht().fromArray(de),be=new Ht().fromArray(_e);function Ne(R,z,K,ee){let xe=new Uint8Array(4),ve=r.createTexture();r.bindTexture(R,ve),r.texParameteri(R,r.TEXTURE_MIN_FILTER,r.NEAREST),r.texParameteri(R,r.TEXTURE_MAG_FILTER,r.NEAREST);for(let te=0;te<K;te++)R===r.TEXTURE_3D||R===r.TEXTURE_2D_ARRAY?r.texImage3D(z,0,r.RGBA,1,1,ee,0,r.RGBA,r.UNSIGNED_BYTE,xe):r.texImage2D(z+te,0,r.RGBA,1,1,0,r.RGBA,r.UNSIGNED_BYTE,xe);return ve}let Se={};function Pe(R){o[R]!==!0&&(r.enable(R),o[R]=!0)}function De(R){o[R]!==!1&&(r.disable(R),o[R]=!1)}Se[r.TEXTURE_2D]=Ne(r.TEXTURE_2D,r.TEXTURE_2D,1),Se[r.TEXTURE_CUBE_MAP]=Ne(r.TEXTURE_CUBE_MAP,r.TEXTURE_CUBE_MAP_POSITIVE_X,6),Se[r.TEXTURE_2D_ARRAY]=Ne(r.TEXTURE_2D_ARRAY,r.TEXTURE_2D_ARRAY,1,1),Se[r.TEXTURE_3D]=Ne(r.TEXTURE_3D,r.TEXTURE_3D,1,1),t.setClear(0,0,0,1),n.setClear(1),i.setClear(0),Pe(r.DEPTH_TEST),n.setFunc(Uc),D(!1),$(_u),Pe(r.CULL_FACE),U(ji);let qe={[ga]:r.FUNC_ADD,[xf]:r.FUNC_SUBTRACT,[yf]:r.FUNC_REVERSE_SUBTRACT};qe[Mf]=r.MIN,qe[bf]=r.MAX;let Ze={[Sf]:r.ZERO,[Ef]:r.ONE,[Tf]:r.SRC_COLOR,[Af]:r.SRC_ALPHA,[Df]:r.SRC_ALPHA_SATURATE,[If]:r.DST_COLOR,[Rf]:r.DST_ALPHA,[wf]:r.ONE_MINUS_SRC_COLOR,[Cf]:r.ONE_MINUS_SRC_ALPHA,[Lf]:r.ONE_MINUS_DST_COLOR,[Pf]:r.ONE_MINUS_DST_ALPHA,[Uf]:r.CONSTANT_COLOR,[Nf]:r.ONE_MINUS_CONSTANT_COLOR,[Of]:r.CONSTANT_ALPHA,[Ff]:r.ONE_MINUS_CONSTANT_ALPHA};function U(R,z,K,ee,xe,ve,te,A,X,I){if(R!==ji){if(_===!1&&(Pe(r.BLEND),_=!0),R===_f)xe=xe||z,ve=ve||K,te=te||ee,z===y&&xe===f||(r.blendEquationSeparate(qe[z],qe[xe]),y=z,f=xe),K===x&&ee===h&&ve===g&&te===S||(r.blendFuncSeparate(Ze[K],Ze[ee],Ze[ve],Ze[te]),x=K,h=ee,g=ve,S=te),A.equals(w)!==!1&&X===C||(r.blendColor(A.r,A.g,A.b,X),w.copy(A),C=X),v=R,P=!1;else if(R!==v||I!==P){if(y===ga&&f===ga||(r.blendEquation(r.FUNC_ADD),y=ga,f=ga),I)switch(R){case Do:r.blendFuncSeparate(r.ONE,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case cs:r.blendFunc(r.ONE,r.ONE);break;case xu:r.blendFuncSeparate(r.ZERO,r.ONE_MINUS_SRC_COLOR,r.ZERO,r.ONE);break;case yu:r.blendFuncSeparate(r.DST_COLOR,r.ONE_MINUS_SRC_ALPHA,r.ZERO,r.ONE);break;default:ut("WebGLState: Invalid blending: ",R)}else switch(R){case Do:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case cs:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE,r.ONE,r.ONE);break;case xu:ut("WebGLState: SubtractiveBlending requires material.premultipliedAlpha = true");break;case yu:ut("WebGLState: MultiplyBlending requires material.premultipliedAlpha = true");break;default:ut("WebGLState: Invalid blending: ",R)}x=null,h=null,g=null,S=null,w.set(0,0,0),C=0,v=R,P=I}}else _===!0&&(De(r.BLEND),_=!1)}function D(R){H!==R&&(R?r.frontFace(r.CW):r.frontFace(r.CCW),H=R)}function $(R){R!==mf?(Pe(r.CULL_FACE),R!==q&&(R===_u?r.cullFace(r.BACK):R===gf?r.cullFace(r.FRONT):r.cullFace(r.FRONT_AND_BACK))):De(r.CULL_FACE),q=R}function Y(R,z,K){R?(Pe(r.POLYGON_OFFSET_FILL),ie===z&&oe===K||(ie=z,oe=K,n.getReversed()&&(z=-z),r.polygonOffset(z,K))):De(r.POLYGON_OFFSET_FILL)}return{buffers:{color:t,depth:n,stencil:i},enable:Pe,disable:De,bindFramebuffer:function(R,z){return c[R]!==z&&(r.bindFramebuffer(R,z),c[R]=z,R===r.DRAW_FRAMEBUFFER&&(c[r.FRAMEBUFFER]=z),R===r.FRAMEBUFFER&&(c[r.DRAW_FRAMEBUFFER]=z),!0)},drawBuffers:function(R,z){let K=d,ee=!1;if(R){K=l.get(z),K===void 0&&(K=[],l.set(z,K));let xe=R.textures;if(K.length!==xe.length||K[0]!==r.COLOR_ATTACHMENT0){for(let ve=0,te=xe.length;ve<te;ve++)K[ve]=r.COLOR_ATTACHMENT0+ve;K.length=xe.length,ee=!0}}else K[0]!==r.BACK&&(K[0]=r.BACK,ee=!0);ee&&r.drawBuffers(K)},useProgram:function(R){return p!==R&&(r.useProgram(R),p=R,!0)},setBlending:U,setMaterial:function(R,z){R.side===Gn?De(r.CULL_FACE):Pe(r.CULL_FACE);let K=R.side===Jn;z&&(K=!K),D(K),R.blending===Do&&R.transparent===!1?U(ji):U(R.blending,R.blendEquation,R.blendSrc,R.blendDst,R.blendEquationAlpha,R.blendSrcAlpha,R.blendDstAlpha,R.blendColor,R.blendAlpha,R.premultipliedAlpha),n.setFunc(R.depthFunc),n.setTest(R.depthTest),n.setMask(R.depthWrite),t.setMask(R.colorWrite);let ee=R.stencilWrite;i.setTest(ee),ee&&(i.setMask(R.stencilWriteMask),i.setFunc(R.stencilFunc,R.stencilRef,R.stencilFuncMask),i.setOp(R.stencilFail,R.stencilZFail,R.stencilZPass)),Y(R.polygonOffset,R.polygonOffsetFactor,R.polygonOffsetUnits),R.alphaToCoverage===!0?Pe(r.SAMPLE_ALPHA_TO_COVERAGE):De(r.SAMPLE_ALPHA_TO_COVERAGE)},setFlipSided:D,setCullFace:$,setLineWidth:function(R){R!==F&&(se&&r.lineWidth(R),F=R)},setPolygonOffset:Y,setScissorTest:function(R){R?Pe(r.SCISSOR_TEST):De(r.SCISSOR_TEST)},activeTexture:function(R){R===void 0&&(R=r.TEXTURE0+ae-1),ge!==R&&(r.activeTexture(R),ge=R)},bindTexture:function(R,z,K){K===void 0&&(K=ge===null?r.TEXTURE0+ae-1:ge);let ee=Q[K];ee===void 0&&(ee={type:void 0,texture:void 0},Q[K]=ee),ee.type===R&&ee.texture===z||(ge!==K&&(r.activeTexture(K),ge=K),r.bindTexture(R,z||Se[R]),ee.type=R,ee.texture=z)},unbindTexture:function(){let R=Q[ge];R!==void 0&&R.type!==void 0&&(r.bindTexture(R.type,null),R.type=void 0,R.texture=void 0)},compressedTexImage2D:function(){try{r.compressedTexImage2D(...arguments)}catch(R){ut("WebGLState:",R)}},compressedTexImage3D:function(){try{r.compressedTexImage3D(...arguments)}catch(R){ut("WebGLState:",R)}},texImage2D:function(){try{r.texImage2D(...arguments)}catch(R){ut("WebGLState:",R)}},texImage3D:function(){try{r.texImage3D(...arguments)}catch(R){ut("WebGLState:",R)}},updateUBOMapping:function(R,z){let K=a.get(z);K===void 0&&(K=new WeakMap,a.set(z,K));let ee=K.get(R);ee===void 0&&(ee=r.getUniformBlockIndex(z,R.name),K.set(R,ee))},uniformBlockBinding:function(R,z){let K=a.get(z).get(R);s.get(z)!==K&&(r.uniformBlockBinding(z,K,R.__bindingPointIndex),s.set(z,K))},texStorage2D:function(){try{r.texStorage2D(...arguments)}catch(R){ut("WebGLState:",R)}},texStorage3D:function(){try{r.texStorage3D(...arguments)}catch(R){ut("WebGLState:",R)}},texSubImage2D:function(){try{r.texSubImage2D(...arguments)}catch(R){ut("WebGLState:",R)}},texSubImage3D:function(){try{r.texSubImage3D(...arguments)}catch(R){ut("WebGLState:",R)}},compressedTexSubImage2D:function(){try{r.compressedTexSubImage2D(...arguments)}catch(R){ut("WebGLState:",R)}},compressedTexSubImage3D:function(){try{r.compressedTexSubImage3D(...arguments)}catch(R){ut("WebGLState:",R)}},scissor:function(R){He.equals(R)===!1&&(r.scissor(R.x,R.y,R.z,R.w),He.copy(R))},viewport:function(R){be.equals(R)===!1&&(r.viewport(R.x,R.y,R.z,R.w),be.copy(R))},reset:function(){r.disable(r.BLEND),r.disable(r.CULL_FACE),r.disable(r.DEPTH_TEST),r.disable(r.POLYGON_OFFSET_FILL),r.disable(r.SCISSOR_TEST),r.disable(r.STENCIL_TEST),r.disable(r.SAMPLE_ALPHA_TO_COVERAGE),r.blendEquation(r.FUNC_ADD),r.blendFunc(r.ONE,r.ZERO),r.blendFuncSeparate(r.ONE,r.ZERO,r.ONE,r.ZERO),r.blendColor(0,0,0,0),r.colorMask(!0,!0,!0,!0),r.clearColor(0,0,0,0),r.depthMask(!0),r.depthFunc(r.LESS),n.setReversed(!1),r.clearDepth(1),r.stencilMask(4294967295),r.stencilFunc(r.ALWAYS,0,4294967295),r.stencilOp(r.KEEP,r.KEEP,r.KEEP),r.clearStencil(0),r.cullFace(r.BACK),r.frontFace(r.CCW),r.polygonOffset(0,0),r.activeTexture(r.TEXTURE0),r.bindFramebuffer(r.FRAMEBUFFER,null),r.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),r.bindFramebuffer(r.READ_FRAMEBUFFER,null),r.useProgram(null),r.lineWidth(1),r.scissor(0,0,r.canvas.width,r.canvas.height),r.viewport(0,0,r.canvas.width,r.canvas.height),o={},ge=null,Q={},c={},l=new WeakMap,d=[],p=null,_=!1,v=null,y=null,x=null,h=null,f=null,g=null,S=null,w=new Ge(0,0,0),C=0,P=!1,H=null,q=null,F=null,ie=null,oe=null,He.set(0,0,r.canvas.width,r.canvas.height),be.set(0,0,r.canvas.width,r.canvas.height),t.reset(),n.reset(),i.reset()}}}function I1(r,e,t,n,i,s,a){let o=e.has("WEBGL_multisampled_render_to_texture")?e.get("WEBGL_multisampled_render_to_texture"):null,c=typeof navigator<"u"&&/OculusBrowser/g.test(navigator.userAgent),l=new Re,d=new WeakMap,p,_=new WeakMap,v=!1;try{v=typeof OffscreenCanvas<"u"&&new OffscreenCanvas(1,1).getContext("2d")!==null}catch{}function y(U,D){return v?new OffscreenCanvas(U,D):na("canvas")}function x(U,D,$){let Y=1,R=Ze(U);if((R.width>$||R.height>$)&&(Y=$/Math.max(R.width,R.height)),Y<1){if(typeof HTMLImageElement<"u"&&U instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&U instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&U instanceof ImageBitmap||typeof VideoFrame<"u"&&U instanceof VideoFrame){let z=Math.floor(Y*R.width),K=Math.floor(Y*R.height);p===void 0&&(p=y(z,K));let ee=D?y(z,K):p;return ee.width=z,ee.height=K,ee.getContext("2d").drawImage(U,0,0,z,K),ct("WebGLRenderer: Texture has been resized from ("+R.width+"x"+R.height+") to ("+z+"x"+K+")."),ee}return"data"in U&&ct("WebGLRenderer: Image in DataTexture is too big ("+R.width+"x"+R.height+")."),U}return U}function h(U){return U.generateMipmaps}function f(U){r.generateMipmap(U)}function g(U){return U.isWebGLCubeRenderTarget?r.TEXTURE_CUBE_MAP:U.isWebGL3DRenderTarget?r.TEXTURE_3D:U.isWebGLArrayRenderTarget||U.isCompressedArrayTexture?r.TEXTURE_2D_ARRAY:r.TEXTURE_2D}function S(U,D,$,Y,R=!1){if(U!==null){if(r[U]!==void 0)return r[U];ct("WebGLRenderer: Attempt to use non-existing WebGL internal format '"+U+"'")}let z=D;if(D===r.RED&&($===r.FLOAT&&(z=r.R32F),$===r.HALF_FLOAT&&(z=r.R16F),$===r.UNSIGNED_BYTE&&(z=r.R8)),D===r.RED_INTEGER&&($===r.UNSIGNED_BYTE&&(z=r.R8UI),$===r.UNSIGNED_SHORT&&(z=r.R16UI),$===r.UNSIGNED_INT&&(z=r.R32UI),$===r.BYTE&&(z=r.R8I),$===r.SHORT&&(z=r.R16I),$===r.INT&&(z=r.R32I)),D===r.RG&&($===r.FLOAT&&(z=r.RG32F),$===r.HALF_FLOAT&&(z=r.RG16F),$===r.UNSIGNED_BYTE&&(z=r.RG8)),D===r.RG_INTEGER&&($===r.UNSIGNED_BYTE&&(z=r.RG8UI),$===r.UNSIGNED_SHORT&&(z=r.RG16UI),$===r.UNSIGNED_INT&&(z=r.RG32UI),$===r.BYTE&&(z=r.RG8I),$===r.SHORT&&(z=r.RG16I),$===r.INT&&(z=r.RG32I)),D===r.RGB_INTEGER&&($===r.UNSIGNED_BYTE&&(z=r.RGB8UI),$===r.UNSIGNED_SHORT&&(z=r.RGB16UI),$===r.UNSIGNED_INT&&(z=r.RGB32UI),$===r.BYTE&&(z=r.RGB8I),$===r.SHORT&&(z=r.RGB16I),$===r.INT&&(z=r.RGB32I)),D===r.RGBA_INTEGER&&($===r.UNSIGNED_BYTE&&(z=r.RGBA8UI),$===r.UNSIGNED_SHORT&&(z=r.RGBA16UI),$===r.UNSIGNED_INT&&(z=r.RGBA32UI),$===r.BYTE&&(z=r.RGBA8I),$===r.SHORT&&(z=r.RGBA16I),$===r.INT&&(z=r.RGBA32I)),D===r.RGB&&($===r.UNSIGNED_INT_5_9_9_9_REV&&(z=r.RGB9_E5),$===r.UNSIGNED_INT_10F_11F_11F_REV&&(z=r.R11F_G11F_B10F)),D===r.RGBA){let K=R?no:Rt.getTransfer(Y);$===r.FLOAT&&(z=r.RGBA32F),$===r.HALF_FLOAT&&(z=r.RGBA16F),$===r.UNSIGNED_BYTE&&(z=K===Ot?r.SRGB8_ALPHA8:r.RGBA8),$===r.UNSIGNED_SHORT_4_4_4_4&&(z=r.RGBA4),$===r.UNSIGNED_SHORT_5_5_5_1&&(z=r.RGB5_A1)}return z!==r.R16F&&z!==r.R32F&&z!==r.RG16F&&z!==r.RG32F&&z!==r.RGBA16F&&z!==r.RGBA32F||e.get("EXT_color_buffer_float"),z}function w(U,D){let $;return U?D===null||D===Ii||D===xa?$=r.DEPTH24_STENCIL8:D===_i?$=r.DEPTH32F_STENCIL8:D===_a&&($=r.DEPTH24_STENCIL8,ct("DepthTexture: 16 bit depth attachment is not supported with stencil. Using 24-bit attachment.")):D===null||D===Ii||D===xa?$=r.DEPTH_COMPONENT24:D===_i?$=r.DEPTH_COMPONENT32F:D===_a&&($=r.DEPTH_COMPONENT16),$}function C(U,D){return h(U)===!0||U.isFramebufferTexture&&U.minFilter!==gi&&U.minFilter!==xn?Math.log2(Math.max(D.width,D.height))+1:U.mipmaps!==void 0&&U.mipmaps.length>0?U.mipmaps.length:U.isCompressedTexture&&Array.isArray(U.image)?D.mipmaps.length:1}function P(U){let D=U.target;D.removeEventListener("dispose",P),function($){let Y=n.get($);if(Y.__webglInit===void 0)return;let R=$.source,z=_.get(R);if(z){let K=z[Y.__cacheKey];K.usedTimes--,K.usedTimes===0&&q($),Object.keys(z).length===0&&_.delete(R)}n.remove($)}(D),D.isVideoTexture&&d.delete(D)}function H(U){let D=U.target;D.removeEventListener("dispose",H),function($){let Y=n.get($);if($.depthTexture&&($.depthTexture.dispose(),n.remove($.depthTexture)),$.isWebGLCubeRenderTarget)for(let z=0;z<6;z++){if(Array.isArray(Y.__webglFramebuffer[z]))for(let K=0;K<Y.__webglFramebuffer[z].length;K++)r.deleteFramebuffer(Y.__webglFramebuffer[z][K]);else r.deleteFramebuffer(Y.__webglFramebuffer[z]);Y.__webglDepthbuffer&&r.deleteRenderbuffer(Y.__webglDepthbuffer[z])}else{if(Array.isArray(Y.__webglFramebuffer))for(let z=0;z<Y.__webglFramebuffer.length;z++)r.deleteFramebuffer(Y.__webglFramebuffer[z]);else r.deleteFramebuffer(Y.__webglFramebuffer);if(Y.__webglDepthbuffer&&r.deleteRenderbuffer(Y.__webglDepthbuffer),Y.__webglMultisampledFramebuffer&&r.deleteFramebuffer(Y.__webglMultisampledFramebuffer),Y.__webglColorRenderbuffer)for(let z=0;z<Y.__webglColorRenderbuffer.length;z++)Y.__webglColorRenderbuffer[z]&&r.deleteRenderbuffer(Y.__webglColorRenderbuffer[z]);Y.__webglDepthRenderbuffer&&r.deleteRenderbuffer(Y.__webglDepthRenderbuffer)}let R=$.textures;for(let z=0,K=R.length;z<K;z++){let ee=n.get(R[z]);ee.__webglTexture&&(r.deleteTexture(ee.__webglTexture),a.memory.textures--),n.remove(R[z])}n.remove($)}(D)}function q(U){let D=n.get(U);r.deleteTexture(D.__webglTexture);let $=U.source;delete _.get($)[D.__cacheKey],a.memory.textures--}let F=0;function ie(U,D){let $=n.get(U);if(U.isVideoTexture&&function(Y){let R=a.render.frame;d.get(Y)!==R&&(d.set(Y,R),Y.update())}(U),U.isRenderTargetTexture===!1&&U.isExternalTexture!==!0&&U.version>0&&$.__version!==U.version){let Y=U.image;if(Y===null)ct("WebGLRenderer: Texture marked for update but no image data found.");else{if(Y.complete!==!1)return void Q($,U,D);ct("WebGLRenderer: Texture marked for update but image is incomplete")}}else U.isExternalTexture&&($.__webglTexture=U.sourceTexture?U.sourceTexture:null);t.bindTexture(r.TEXTURE_2D,$.__webglTexture,r.TEXTURE0+D)}let oe={[ea]:r.REPEAT,[Pr]:r.CLAMP_TO_EDGE,[Hl]:r.MIRRORED_REPEAT},ae={[gi]:r.NEAREST,[Hf]:r.NEAREST_MIPMAP_NEAREST,[Oo]:r.NEAREST_MIPMAP_LINEAR,[xn]:r.LINEAR,[Fc]:r.LINEAR_MIPMAP_NEAREST,[us]:r.LINEAR_MIPMAP_LINEAR},se={[Xf]:r.NEVER,[Kf]:r.ALWAYS,[qf]:r.LESS,[qc]:r.LEQUAL,[Yf]:r.EQUAL,[Yc]:r.GEQUAL,[Zf]:r.GREATER,[Jf]:r.NOTEQUAL};function re(U,D){if(D.type!==_i||e.has("OES_texture_float_linear")!==!1||D.magFilter!==xn&&D.magFilter!==Fc&&D.magFilter!==Oo&&D.magFilter!==us&&D.minFilter!==xn&&D.minFilter!==Fc&&D.minFilter!==Oo&&D.minFilter!==us||ct("WebGLRenderer: Unable to use linear filtering with floating point textures. OES_texture_float_linear not supported on this device."),r.texParameteri(U,r.TEXTURE_WRAP_S,oe[D.wrapS]),r.texParameteri(U,r.TEXTURE_WRAP_T,oe[D.wrapT]),U!==r.TEXTURE_3D&&U!==r.TEXTURE_2D_ARRAY||r.texParameteri(U,r.TEXTURE_WRAP_R,oe[D.wrapR]),r.texParameteri(U,r.TEXTURE_MAG_FILTER,ae[D.magFilter]),r.texParameteri(U,r.TEXTURE_MIN_FILTER,ae[D.minFilter]),D.compareFunction&&(r.texParameteri(U,r.TEXTURE_COMPARE_MODE,r.COMPARE_REF_TO_TEXTURE),r.texParameteri(U,r.TEXTURE_COMPARE_FUNC,se[D.compareFunction])),e.has("EXT_texture_filter_anisotropic")===!0){if(D.magFilter===gi||D.minFilter!==Oo&&D.minFilter!==us||D.type===_i&&e.has("OES_texture_float_linear")===!1)return;if(D.anisotropy>1||n.get(D).__currentAnisotropy){let $=e.get("EXT_texture_filter_anisotropic");r.texParameterf(U,$.TEXTURE_MAX_ANISOTROPY_EXT,Math.min(D.anisotropy,i.getMaxAnisotropy())),n.get(D).__currentAnisotropy=D.anisotropy}}}function ce(U,D){let $=!1;U.__webglInit===void 0&&(U.__webglInit=!0,D.addEventListener("dispose",P));let Y=D.source,R=_.get(Y);R===void 0&&(R={},_.set(Y,R));let z=function(K){let ee=[];return ee.push(K.wrapS),ee.push(K.wrapT),ee.push(K.wrapR||0),ee.push(K.magFilter),ee.push(K.minFilter),ee.push(K.anisotropy),ee.push(K.internalFormat),ee.push(K.format),ee.push(K.type),ee.push(K.generateMipmaps),ee.push(K.premultiplyAlpha),ee.push(K.flipY),ee.push(K.unpackAlignment),ee.push(K.colorSpace),ee.join()}(D);if(z!==U.__cacheKey){R[z]===void 0&&(R[z]={texture:r.createTexture(),usedTimes:0},a.memory.textures++,$=!0),R[z].usedTimes++;let K=R[U.__cacheKey];K!==void 0&&(R[U.__cacheKey].usedTimes--,K.usedTimes===0&&q(D)),U.__cacheKey=z,U.__webglTexture=R[z].texture}return $}function ge(U,D,$){return Math.floor(Math.floor(U/$)/D)}function Q(U,D,$){let Y=r.TEXTURE_2D;(D.isDataArrayTexture||D.isCompressedArrayTexture)&&(Y=r.TEXTURE_2D_ARRAY),D.isData3DTexture&&(Y=r.TEXTURE_3D);let R=ce(U,D),z=D.source;t.bindTexture(Y,U.__webglTexture,r.TEXTURE0+$);let K=n.get(z);if(z.version!==K.__version||R===!0){t.activeTexture(r.TEXTURE0+$);let ee=Rt.getPrimaries(Rt.workingColorSpace),xe=D.colorSpace===ps?null:Rt.getPrimaries(D.colorSpace),ve=D.colorSpace===ps||ee===xe?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,D.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,D.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,D.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,ve);let te=x(D.image,!1,i.maxTextureSize);te=qe(D,te);let A=s.convert(D.format,D.colorSpace),X=s.convert(D.type),I,k=S(D.internalFormat,A,X,D.colorSpace,D.isVideoTexture);re(Y,D);let V=D.mipmaps,O=D.isVideoTexture!==!0,ne=K.__version===void 0||R===!0,G=z.dataReady,Me=C(D,te);if(D.isDepthTexture)k=w(D.format===ds,D.type),ne&&(O?t.texStorage2D(r.TEXTURE_2D,1,k,te.width,te.height):t.texImage2D(r.TEXTURE_2D,0,k,te.width,te.height,0,A,X,null));else if(D.isDataTexture)if(V.length>0){O&&ne&&t.texStorage2D(r.TEXTURE_2D,Me,k,V[0].width,V[0].height);for(let ye=0,ue=V.length;ye<ue;ye++)I=V[ye],O?G&&t.texSubImage2D(r.TEXTURE_2D,ye,0,0,I.width,I.height,A,X,I.data):t.texImage2D(r.TEXTURE_2D,ye,k,I.width,I.height,0,A,X,I.data);D.generateMipmaps=!1}else O?(ne&&t.texStorage2D(r.TEXTURE_2D,Me,k,te.width,te.height),G&&function(ye,ue,Ie,Ye){let Ue=ye.updateRanges;if(Ue.length===0)t.texSubImage2D(r.TEXTURE_2D,0,0,0,ue.width,ue.height,Ie,Ye,ue.data);else{Ue.sort((ke,Fe)=>ke.start-Fe.start);let it=0;for(let ke=1;ke<Ue.length;ke++){let Fe=Ue[it],le=Ue[ke],Be=Fe.start+Fe.count,W=ge(le.start,ue.width,4),ze=ge(Fe.start,ue.width,4);le.start<=Be+1&&W===ze&&ge(le.start+le.count-1,ue.width,4)===W?Fe.count=Math.max(Fe.count,le.start+le.count-Fe.start):(++it,Ue[it]=le)}Ue.length=it+1;let lt=r.getParameter(r.UNPACK_ROW_LENGTH),Ut=r.getParameter(r.UNPACK_SKIP_PIXELS),Ve=r.getParameter(r.UNPACK_SKIP_ROWS);r.pixelStorei(r.UNPACK_ROW_LENGTH,ue.width);for(let ke=0,Fe=Ue.length;ke<Fe;ke++){let le=Ue[ke],Be=Math.floor(le.start/4),W=Math.ceil(le.count/4),ze=Be%ue.width,b=Math.floor(Be/ue.width),Te=W;r.pixelStorei(r.UNPACK_SKIP_PIXELS,ze),r.pixelStorei(r.UNPACK_SKIP_ROWS,b),t.texSubImage2D(r.TEXTURE_2D,0,ze,b,Te,1,Ie,Ye,ue.data)}ye.clearUpdateRanges(),r.pixelStorei(r.UNPACK_ROW_LENGTH,lt),r.pixelStorei(r.UNPACK_SKIP_PIXELS,Ut),r.pixelStorei(r.UNPACK_SKIP_ROWS,Ve)}}(D,te,A,X)):t.texImage2D(r.TEXTURE_2D,0,k,te.width,te.height,0,A,X,te.data);else if(D.isCompressedTexture)if(D.isCompressedArrayTexture){O&&ne&&t.texStorage3D(r.TEXTURE_2D_ARRAY,Me,k,V[0].width,V[0].height,te.depth);for(let ye=0,ue=V.length;ye<ue;ye++)if(I=V[ye],D.format!==Li)if(A!==null)if(O){if(G)if(D.layerUpdates.size>0){let Ie=Ed(I.width,I.height,D.format,D.type);for(let Ye of D.layerUpdates){let Ue=I.data.subarray(Ye*Ie/I.data.BYTES_PER_ELEMENT,(Ye+1)*Ie/I.data.BYTES_PER_ELEMENT);t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,ye,0,0,Ye,I.width,I.height,1,A,Ue)}D.clearLayerUpdates()}else t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,ye,0,0,0,I.width,I.height,te.depth,A,I.data)}else t.compressedTexImage3D(r.TEXTURE_2D_ARRAY,ye,k,I.width,I.height,te.depth,0,I.data,0,0);else ct("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()");else O?G&&t.texSubImage3D(r.TEXTURE_2D_ARRAY,ye,0,0,0,I.width,I.height,te.depth,A,X,I.data):t.texImage3D(r.TEXTURE_2D_ARRAY,ye,k,I.width,I.height,te.depth,0,A,X,I.data)}else{O&&ne&&t.texStorage2D(r.TEXTURE_2D,Me,k,V[0].width,V[0].height);for(let ye=0,ue=V.length;ye<ue;ye++)I=V[ye],D.format!==Li?A!==null?O?G&&t.compressedTexSubImage2D(r.TEXTURE_2D,ye,0,0,I.width,I.height,A,I.data):t.compressedTexImage2D(r.TEXTURE_2D,ye,k,I.width,I.height,0,I.data):ct("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()"):O?G&&t.texSubImage2D(r.TEXTURE_2D,ye,0,0,I.width,I.height,A,X,I.data):t.texImage2D(r.TEXTURE_2D,ye,k,I.width,I.height,0,A,X,I.data)}else if(D.isDataArrayTexture)if(O){if(ne&&t.texStorage3D(r.TEXTURE_2D_ARRAY,Me,k,te.width,te.height,te.depth),G)if(D.layerUpdates.size>0){let ye=Ed(te.width,te.height,D.format,D.type);for(let ue of D.layerUpdates){let Ie=te.data.subarray(ue*ye/te.data.BYTES_PER_ELEMENT,(ue+1)*ye/te.data.BYTES_PER_ELEMENT);t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,ue,te.width,te.height,1,A,X,Ie)}D.clearLayerUpdates()}else t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,0,te.width,te.height,te.depth,A,X,te.data)}else t.texImage3D(r.TEXTURE_2D_ARRAY,0,k,te.width,te.height,te.depth,0,A,X,te.data);else if(D.isData3DTexture)O?(ne&&t.texStorage3D(r.TEXTURE_3D,Me,k,te.width,te.height,te.depth),G&&t.texSubImage3D(r.TEXTURE_3D,0,0,0,0,te.width,te.height,te.depth,A,X,te.data)):t.texImage3D(r.TEXTURE_3D,0,k,te.width,te.height,te.depth,0,A,X,te.data);else if(D.isFramebufferTexture){if(ne)if(O)t.texStorage2D(r.TEXTURE_2D,Me,k,te.width,te.height);else{let ye=te.width,ue=te.height;for(let Ie=0;Ie<Me;Ie++)t.texImage2D(r.TEXTURE_2D,Ie,k,ye,ue,0,A,X,null),ye>>=1,ue>>=1}}else if(V.length>0){if(O&&ne){let ye=Ze(V[0]);t.texStorage2D(r.TEXTURE_2D,Me,k,ye.width,ye.height)}for(let ye=0,ue=V.length;ye<ue;ye++)I=V[ye],O?G&&t.texSubImage2D(r.TEXTURE_2D,ye,0,0,A,X,I):t.texImage2D(r.TEXTURE_2D,ye,k,A,X,I);D.generateMipmaps=!1}else if(O){if(ne){let ye=Ze(te);t.texStorage2D(r.TEXTURE_2D,Me,k,ye.width,ye.height)}G&&t.texSubImage2D(r.TEXTURE_2D,0,0,0,A,X,te)}else t.texImage2D(r.TEXTURE_2D,0,k,A,X,te);h(D)&&f(Y),K.__version=z.version,D.onUpdate&&D.onUpdate(D)}U.__version=D.version}function de(U,D,$,Y,R,z){let K=s.convert($.format,$.colorSpace),ee=s.convert($.type),xe=S($.internalFormat,K,ee,$.colorSpace),ve=n.get(D),te=n.get($);if(te.__renderTarget=D,!ve.__hasExternalTextures){let A=Math.max(1,D.width>>z),X=Math.max(1,D.height>>z);R===r.TEXTURE_3D||R===r.TEXTURE_2D_ARRAY?t.texImage3D(R,z,xe,A,X,D.depth,0,K,ee,null):t.texImage2D(R,z,xe,A,X,0,K,ee,null)}t.bindFramebuffer(r.FRAMEBUFFER,U),De(D)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,Y,R,te.__webglTexture,0,Pe(D)):(R===r.TEXTURE_2D||R>=r.TEXTURE_CUBE_MAP_POSITIVE_X&&R<=r.TEXTURE_CUBE_MAP_NEGATIVE_Z)&&r.framebufferTexture2D(r.FRAMEBUFFER,Y,R,te.__webglTexture,z),t.bindFramebuffer(r.FRAMEBUFFER,null)}function _e(U,D,$){if(r.bindRenderbuffer(r.RENDERBUFFER,U),D.depthBuffer){let Y=D.depthTexture,R=Y&&Y.isDepthTexture?Y.type:null,z=w(D.stencilBuffer,R),K=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;De(D)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Pe(D),z,D.width,D.height):$?r.renderbufferStorageMultisample(r.RENDERBUFFER,Pe(D),z,D.width,D.height):r.renderbufferStorage(r.RENDERBUFFER,z,D.width,D.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,K,r.RENDERBUFFER,U)}else{let Y=D.textures;for(let R=0;R<Y.length;R++){let z=Y[R],K=s.convert(z.format,z.colorSpace),ee=s.convert(z.type),xe=S(z.internalFormat,K,ee,z.colorSpace);De(D)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Pe(D),xe,D.width,D.height):$?r.renderbufferStorageMultisample(r.RENDERBUFFER,Pe(D),xe,D.width,D.height):r.renderbufferStorage(r.RENDERBUFFER,xe,D.width,D.height)}}r.bindRenderbuffer(r.RENDERBUFFER,null)}function He(U,D,$){let Y=D.isWebGLCubeRenderTarget===!0;if(t.bindFramebuffer(r.FRAMEBUFFER,U),!D.depthTexture||!D.depthTexture.isDepthTexture)throw new Error("renderTarget.depthTexture must be an instance of THREE.DepthTexture");let R=n.get(D.depthTexture);if(R.__renderTarget=D,R.__webglTexture&&D.depthTexture.image.width===D.width&&D.depthTexture.image.height===D.height||(D.depthTexture.image.width=D.width,D.depthTexture.image.height=D.height,D.depthTexture.needsUpdate=!0),Y){if(R.__webglInit===void 0&&(R.__webglInit=!0,D.depthTexture.addEventListener("dispose",P)),R.__webglTexture===void 0){R.__webglTexture=r.createTexture(),t.bindTexture(r.TEXTURE_CUBE_MAP,R.__webglTexture),re(r.TEXTURE_CUBE_MAP,D.depthTexture);let ve=s.convert(D.depthTexture.format),te=s.convert(D.depthTexture.type),A;D.depthTexture.format===zr?A=r.DEPTH_COMPONENT24:D.depthTexture.format===ds&&(A=r.DEPTH24_STENCIL8);for(let X=0;X<6;X++)r.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+X,0,A,D.width,D.height,0,ve,te,null)}}else ie(D.depthTexture,0);let z=R.__webglTexture,K=Pe(D),ee=Y?r.TEXTURE_CUBE_MAP_POSITIVE_X+$:r.TEXTURE_2D,xe=D.depthTexture.format===ds?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;if(D.depthTexture.format===zr)De(D)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,xe,ee,z,0,K):r.framebufferTexture2D(r.FRAMEBUFFER,xe,ee,z,0);else{if(D.depthTexture.format!==ds)throw new Error("Unknown depthTexture format");De(D)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,xe,ee,z,0,K):r.framebufferTexture2D(r.FRAMEBUFFER,xe,ee,z,0)}}function be(U){let D=n.get(U),$=U.isWebGLCubeRenderTarget===!0;if(D.__boundDepthTexture!==U.depthTexture){let Y=U.depthTexture;if(D.__depthDisposeCallback&&D.__depthDisposeCallback(),Y){let R=()=>{delete D.__boundDepthTexture,delete D.__depthDisposeCallback,Y.removeEventListener("dispose",R)};Y.addEventListener("dispose",R),D.__depthDisposeCallback=R}D.__boundDepthTexture=Y}if(U.depthTexture&&!D.__autoAllocateDepthBuffer)if($)for(let Y=0;Y<6;Y++)He(D.__webglFramebuffer[Y],U,Y);else{let Y=U.texture.mipmaps;Y&&Y.length>0?He(D.__webglFramebuffer[0],U,0):He(D.__webglFramebuffer,U,0)}else if($){D.__webglDepthbuffer=[];for(let Y=0;Y<6;Y++)if(t.bindFramebuffer(r.FRAMEBUFFER,D.__webglFramebuffer[Y]),D.__webglDepthbuffer[Y]===void 0)D.__webglDepthbuffer[Y]=r.createRenderbuffer(),_e(D.__webglDepthbuffer[Y],U,!1);else{let R=U.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,z=D.__webglDepthbuffer[Y];r.bindRenderbuffer(r.RENDERBUFFER,z),r.framebufferRenderbuffer(r.FRAMEBUFFER,R,r.RENDERBUFFER,z)}}else{let Y=U.texture.mipmaps;if(Y&&Y.length>0?t.bindFramebuffer(r.FRAMEBUFFER,D.__webglFramebuffer[0]):t.bindFramebuffer(r.FRAMEBUFFER,D.__webglFramebuffer),D.__webglDepthbuffer===void 0)D.__webglDepthbuffer=r.createRenderbuffer(),_e(D.__webglDepthbuffer,U,!1);else{let R=U.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,z=D.__webglDepthbuffer;r.bindRenderbuffer(r.RENDERBUFFER,z),r.framebufferRenderbuffer(r.FRAMEBUFFER,R,r.RENDERBUFFER,z)}}t.bindFramebuffer(r.FRAMEBUFFER,null)}let Ne=[],Se=[];function Pe(U){return Math.min(i.maxSamples,U.samples)}function De(U){let D=n.get(U);return U.samples>0&&e.has("WEBGL_multisampled_render_to_texture")===!0&&D.__useRenderToTexture!==!1}function qe(U,D){let $=U.colorSpace,Y=U.format,R=U.type;return U.isCompressedTexture===!0||U.isVideoTexture===!0||$!==es&&$!==ps&&(Rt.getTransfer($)===Ot?Y===Li&&R===si||ct("WebGLTextures: sRGB encoded textures have to use RGBAFormat and UnsignedByteType."):ut("WebGLTextures: Unsupported texture color space:",$)),D}function Ze(U){return typeof HTMLImageElement<"u"&&U instanceof HTMLImageElement?(l.width=U.naturalWidth||U.width,l.height=U.naturalHeight||U.height):typeof VideoFrame<"u"&&U instanceof VideoFrame?(l.width=U.displayWidth,l.height=U.displayHeight):(l.width=U.width,l.height=U.height),l}this.allocateTextureUnit=function(){let U=F;return U>=i.maxTextures&&ct("WebGLTextures: Trying to use "+U+" texture units while this GPU supports only "+i.maxTextures),F+=1,U},this.resetTextureUnits=function(){F=0},this.setTexture2D=ie,this.setTexture2DArray=function(U,D){let $=n.get(U);U.isRenderTargetTexture===!1&&U.version>0&&$.__version!==U.version?Q($,U,D):(U.isExternalTexture&&($.__webglTexture=U.sourceTexture?U.sourceTexture:null),t.bindTexture(r.TEXTURE_2D_ARRAY,$.__webglTexture,r.TEXTURE0+D))},this.setTexture3D=function(U,D){let $=n.get(U);U.isRenderTargetTexture===!1&&U.version>0&&$.__version!==U.version?Q($,U,D):t.bindTexture(r.TEXTURE_3D,$.__webglTexture,r.TEXTURE0+D)},this.setTextureCube=function(U,D){let $=n.get(U);U.isCubeDepthTexture!==!0&&U.version>0&&$.__version!==U.version?function(Y,R,z){if(R.image.length!==6)return;let K=ce(Y,R),ee=R.source;t.bindTexture(r.TEXTURE_CUBE_MAP,Y.__webglTexture,r.TEXTURE0+z);let xe=n.get(ee);if(ee.version!==xe.__version||K===!0){t.activeTexture(r.TEXTURE0+z);let ve=Rt.getPrimaries(Rt.workingColorSpace),te=R.colorSpace===ps?null:Rt.getPrimaries(R.colorSpace),A=R.colorSpace===ps||ve===te?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,R.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,R.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,R.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,A);let X=R.isCompressedTexture||R.image[0].isCompressedTexture,I=R.image[0]&&R.image[0].isDataTexture,k=[];for(let Ue=0;Ue<6;Ue++)k[Ue]=X||I?I?R.image[Ue].image:R.image[Ue]:x(R.image[Ue],!0,i.maxCubemapSize),k[Ue]=qe(R,k[Ue]);let V=k[0],O=s.convert(R.format,R.colorSpace),ne=s.convert(R.type),G=S(R.internalFormat,O,ne,R.colorSpace),Me=R.isVideoTexture!==!0,ye=xe.__version===void 0||K===!0,ue=ee.dataReady,Ie,Ye=C(R,V);if(re(r.TEXTURE_CUBE_MAP,R),X){Me&&ye&&t.texStorage2D(r.TEXTURE_CUBE_MAP,Ye,G,V.width,V.height);for(let Ue=0;Ue<6;Ue++){Ie=k[Ue].mipmaps;for(let it=0;it<Ie.length;it++){let lt=Ie[it];R.format!==Li?O!==null?Me?ue&&t.compressedTexSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,it,0,0,lt.width,lt.height,O,lt.data):t.compressedTexImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,it,G,lt.width,lt.height,0,lt.data):ct("WebGLRenderer: Attempt to load unsupported compressed texture format in .setTextureCube()"):Me?ue&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,it,0,0,lt.width,lt.height,O,ne,lt.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,it,G,lt.width,lt.height,0,O,ne,lt.data)}}}else{if(Ie=R.mipmaps,Me&&ye){Ie.length>0&&Ye++;let Ue=Ze(k[0]);t.texStorage2D(r.TEXTURE_CUBE_MAP,Ye,G,Ue.width,Ue.height)}for(let Ue=0;Ue<6;Ue++)if(I){Me?ue&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,0,0,0,k[Ue].width,k[Ue].height,O,ne,k[Ue].data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,0,G,k[Ue].width,k[Ue].height,0,O,ne,k[Ue].data);for(let it=0;it<Ie.length;it++){let lt=Ie[it].image[Ue].image;Me?ue&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,it+1,0,0,lt.width,lt.height,O,ne,lt.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,it+1,G,lt.width,lt.height,0,O,ne,lt.data)}}else{Me?ue&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,0,0,0,O,ne,k[Ue]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,0,G,O,ne,k[Ue]);for(let it=0;it<Ie.length;it++){let lt=Ie[it];Me?ue&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,it+1,0,0,O,ne,lt.image[Ue]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+Ue,it+1,G,O,ne,lt.image[Ue])}}}h(R)&&f(r.TEXTURE_CUBE_MAP),xe.__version=ee.version,R.onUpdate&&R.onUpdate(R)}Y.__version=R.version}($,U,D):t.bindTexture(r.TEXTURE_CUBE_MAP,$.__webglTexture,r.TEXTURE0+D)},this.rebindTextures=function(U,D,$){let Y=n.get(U);D!==void 0&&de(Y.__webglFramebuffer,U,U.texture,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,0),$!==void 0&&be(U)},this.setupRenderTarget=function(U){let D=U.texture,$=n.get(U),Y=n.get(D);U.addEventListener("dispose",H);let R=U.textures,z=U.isWebGLCubeRenderTarget===!0,K=R.length>1;if(K||(Y.__webglTexture===void 0&&(Y.__webglTexture=r.createTexture()),Y.__version=D.version,a.memory.textures++),z){$.__webglFramebuffer=[];for(let ee=0;ee<6;ee++)if(D.mipmaps&&D.mipmaps.length>0){$.__webglFramebuffer[ee]=[];for(let xe=0;xe<D.mipmaps.length;xe++)$.__webglFramebuffer[ee][xe]=r.createFramebuffer()}else $.__webglFramebuffer[ee]=r.createFramebuffer()}else{if(D.mipmaps&&D.mipmaps.length>0){$.__webglFramebuffer=[];for(let ee=0;ee<D.mipmaps.length;ee++)$.__webglFramebuffer[ee]=r.createFramebuffer()}else $.__webglFramebuffer=r.createFramebuffer();if(K)for(let ee=0,xe=R.length;ee<xe;ee++){let ve=n.get(R[ee]);ve.__webglTexture===void 0&&(ve.__webglTexture=r.createTexture(),a.memory.textures++)}if(U.samples>0&&De(U)===!1){$.__webglMultisampledFramebuffer=r.createFramebuffer(),$.__webglColorRenderbuffer=[],t.bindFramebuffer(r.FRAMEBUFFER,$.__webglMultisampledFramebuffer);for(let ee=0;ee<R.length;ee++){let xe=R[ee];$.__webglColorRenderbuffer[ee]=r.createRenderbuffer(),r.bindRenderbuffer(r.RENDERBUFFER,$.__webglColorRenderbuffer[ee]);let ve=s.convert(xe.format,xe.colorSpace),te=s.convert(xe.type),A=S(xe.internalFormat,ve,te,xe.colorSpace,U.isXRRenderTarget===!0),X=Pe(U);r.renderbufferStorageMultisample(r.RENDERBUFFER,X,A,U.width,U.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+ee,r.RENDERBUFFER,$.__webglColorRenderbuffer[ee])}r.bindRenderbuffer(r.RENDERBUFFER,null),U.depthBuffer&&($.__webglDepthRenderbuffer=r.createRenderbuffer(),_e($.__webglDepthRenderbuffer,U,!0)),t.bindFramebuffer(r.FRAMEBUFFER,null)}}if(z){t.bindTexture(r.TEXTURE_CUBE_MAP,Y.__webglTexture),re(r.TEXTURE_CUBE_MAP,D);for(let ee=0;ee<6;ee++)if(D.mipmaps&&D.mipmaps.length>0)for(let xe=0;xe<D.mipmaps.length;xe++)de($.__webglFramebuffer[ee][xe],U,D,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+ee,xe);else de($.__webglFramebuffer[ee],U,D,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+ee,0);h(D)&&f(r.TEXTURE_CUBE_MAP),t.unbindTexture()}else if(K){for(let ee=0,xe=R.length;ee<xe;ee++){let ve=R[ee],te=n.get(ve),A=r.TEXTURE_2D;(U.isWebGL3DRenderTarget||U.isWebGLArrayRenderTarget)&&(A=U.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(A,te.__webglTexture),re(A,ve),de($.__webglFramebuffer,U,ve,r.COLOR_ATTACHMENT0+ee,A,0),h(ve)&&f(A)}t.unbindTexture()}else{let ee=r.TEXTURE_2D;if((U.isWebGL3DRenderTarget||U.isWebGLArrayRenderTarget)&&(ee=U.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(ee,Y.__webglTexture),re(ee,D),D.mipmaps&&D.mipmaps.length>0)for(let xe=0;xe<D.mipmaps.length;xe++)de($.__webglFramebuffer[xe],U,D,r.COLOR_ATTACHMENT0,ee,xe);else de($.__webglFramebuffer,U,D,r.COLOR_ATTACHMENT0,ee,0);h(D)&&f(ee),t.unbindTexture()}U.depthBuffer&&be(U)},this.updateRenderTargetMipmap=function(U){let D=U.textures;for(let $=0,Y=D.length;$<Y;$++){let R=D[$];if(h(R)){let z=g(U),K=n.get(R).__webglTexture;t.bindTexture(z,K),f(z),t.unbindTexture()}}},this.updateMultisampleRenderTarget=function(U){if(U.samples>0){if(De(U)===!1){let D=U.textures,$=U.width,Y=U.height,R=r.COLOR_BUFFER_BIT,z=U.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,K=n.get(U),ee=D.length>1;if(ee)for(let ve=0;ve<D.length;ve++)t.bindFramebuffer(r.FRAMEBUFFER,K.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+ve,r.RENDERBUFFER,null),t.bindFramebuffer(r.FRAMEBUFFER,K.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+ve,r.TEXTURE_2D,null,0);t.bindFramebuffer(r.READ_FRAMEBUFFER,K.__webglMultisampledFramebuffer);let xe=U.texture.mipmaps;xe&&xe.length>0?t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglFramebuffer[0]):t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglFramebuffer);for(let ve=0;ve<D.length;ve++){if(U.resolveDepthBuffer&&(U.depthBuffer&&(R|=r.DEPTH_BUFFER_BIT),U.stencilBuffer&&U.resolveStencilBuffer&&(R|=r.STENCIL_BUFFER_BIT)),ee){r.framebufferRenderbuffer(r.READ_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.RENDERBUFFER,K.__webglColorRenderbuffer[ve]);let te=n.get(D[ve]).__webglTexture;r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,te,0)}r.blitFramebuffer(0,0,$,Y,0,0,$,Y,R,r.NEAREST),c===!0&&(Ne.length=0,Se.length=0,Ne.push(r.COLOR_ATTACHMENT0+ve),U.depthBuffer&&U.resolveDepthBuffer===!1&&(Ne.push(z),Se.push(z),r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,Se)),r.invalidateFramebuffer(r.READ_FRAMEBUFFER,Ne))}if(t.bindFramebuffer(r.READ_FRAMEBUFFER,null),t.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),ee)for(let ve=0;ve<D.length;ve++){t.bindFramebuffer(r.FRAMEBUFFER,K.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+ve,r.RENDERBUFFER,K.__webglColorRenderbuffer[ve]);let te=n.get(D[ve]).__webglTexture;t.bindFramebuffer(r.FRAMEBUFFER,K.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+ve,r.TEXTURE_2D,te,0)}t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglMultisampledFramebuffer)}else if(U.depthBuffer&&U.resolveDepthBuffer===!1&&c){let D=U.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,[D])}}},this.setupDepthRenderbuffer=be,this.setupFrameBufferTexture=de,this.useMultisampledRTT=De,this.isReversedDepthBuffer=function(){return t.buffers.depth.getReversed()}}function L1(r,e){return{convert:function(t,n=ps){let i,s=Rt.getTransfer(n);if(t===si)return r.UNSIGNED_BYTE;if(t===zc)return r.UNSIGNED_SHORT_4_4_4_4;if(t===kc)return r.UNSIGNED_SHORT_5_5_5_1;if(t===Fu)return r.UNSIGNED_INT_5_9_9_9_REV;if(t===Bu)return r.UNSIGNED_INT_10F_11F_11F_REV;if(t===Nu)return r.BYTE;if(t===Ou)return r.SHORT;if(t===_a)return r.UNSIGNED_SHORT;if(t===Bc)return r.INT;if(t===Ii)return r.UNSIGNED_INT;if(t===_i)return r.FLOAT;if(t===xi)return r.HALF_FLOAT;if(t===Gf)return r.ALPHA;if(t===Vf)return r.RGB;if(t===Li)return r.RGBA;if(t===zr)return r.DEPTH_COMPONENT;if(t===ds)return r.DEPTH_STENCIL;if(t===Hc)return r.RED;if(t===Gc)return r.RED_INTEGER;if(t===ya)return r.RG;if(t===zu)return r.RG_INTEGER;if(t===ku)return r.RGBA_INTEGER;if(t===Vc||t===Wc||t===jc||t===Xc)if(s===Ot){if(i=e.get("WEBGL_compressed_texture_s3tc_srgb"),i===null)return null;if(t===Vc)return i.COMPRESSED_SRGB_S3TC_DXT1_EXT;if(t===Wc)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT;if(t===jc)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT;if(t===Xc)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT}else{if(i=e.get("WEBGL_compressed_texture_s3tc"),i===null)return null;if(t===Vc)return i.COMPRESSED_RGB_S3TC_DXT1_EXT;if(t===Wc)return i.COMPRESSED_RGBA_S3TC_DXT1_EXT;if(t===jc)return i.COMPRESSED_RGBA_S3TC_DXT3_EXT;if(t===Xc)return i.COMPRESSED_RGBA_S3TC_DXT5_EXT}if(t===Hu||t===Gu||t===Vu||t===Wu){if(i=e.get("WEBGL_compressed_texture_pvrtc"),i===null)return null;if(t===Hu)return i.COMPRESSED_RGB_PVRTC_4BPPV1_IMG;if(t===Gu)return i.COMPRESSED_RGB_PVRTC_2BPPV1_IMG;if(t===Vu)return i.COMPRESSED_RGBA_PVRTC_4BPPV1_IMG;if(t===Wu)return i.COMPRESSED_RGBA_PVRTC_2BPPV1_IMG}if(t===ju||t===Xu||t===qu||t===Yu||t===Zu||t===Ju||t===Ku){if(i=e.get("WEBGL_compressed_texture_etc"),i===null)return null;if(t===ju||t===Xu)return s===Ot?i.COMPRESSED_SRGB8_ETC2:i.COMPRESSED_RGB8_ETC2;if(t===qu)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ETC2_EAC:i.COMPRESSED_RGBA8_ETC2_EAC;if(t===Yu)return i.COMPRESSED_R11_EAC;if(t===Zu)return i.COMPRESSED_SIGNED_R11_EAC;if(t===Ju)return i.COMPRESSED_RG11_EAC;if(t===Ku)return i.COMPRESSED_SIGNED_RG11_EAC}if(t===$u||t===Qu||t===ed||t===td||t===nd||t===id||t===rd||t===sd||t===ad||t===od||t===ld||t===cd||t===hd||t===ud){if(i=e.get("WEBGL_compressed_texture_astc"),i===null)return null;if(t===$u)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_4x4_KHR:i.COMPRESSED_RGBA_ASTC_4x4_KHR;if(t===Qu)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x4_KHR:i.COMPRESSED_RGBA_ASTC_5x4_KHR;if(t===ed)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x5_KHR:i.COMPRESSED_RGBA_ASTC_5x5_KHR;if(t===td)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x5_KHR:i.COMPRESSED_RGBA_ASTC_6x5_KHR;if(t===nd)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x6_KHR:i.COMPRESSED_RGBA_ASTC_6x6_KHR;if(t===id)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x5_KHR:i.COMPRESSED_RGBA_ASTC_8x5_KHR;if(t===rd)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x6_KHR:i.COMPRESSED_RGBA_ASTC_8x6_KHR;if(t===sd)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x8_KHR:i.COMPRESSED_RGBA_ASTC_8x8_KHR;if(t===ad)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x5_KHR:i.COMPRESSED_RGBA_ASTC_10x5_KHR;if(t===od)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x6_KHR:i.COMPRESSED_RGBA_ASTC_10x6_KHR;if(t===ld)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x8_KHR:i.COMPRESSED_RGBA_ASTC_10x8_KHR;if(t===cd)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x10_KHR:i.COMPRESSED_RGBA_ASTC_10x10_KHR;if(t===hd)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x10_KHR:i.COMPRESSED_RGBA_ASTC_12x10_KHR;if(t===ud)return s===Ot?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x12_KHR:i.COMPRESSED_RGBA_ASTC_12x12_KHR}if(t===dd||t===pd||t===fd){if(i=e.get("EXT_texture_compression_bptc"),i===null)return null;if(t===dd)return s===Ot?i.COMPRESSED_SRGB_ALPHA_BPTC_UNORM_EXT:i.COMPRESSED_RGBA_BPTC_UNORM_EXT;if(t===pd)return i.COMPRESSED_RGB_BPTC_SIGNED_FLOAT_EXT;if(t===fd)return i.COMPRESSED_RGB_BPTC_UNSIGNED_FLOAT_EXT}if(t===md||t===gd||t===vd||t===_d){if(i=e.get("EXT_texture_compression_rgtc"),i===null)return null;if(t===md)return i.COMPRESSED_RED_RGTC1_EXT;if(t===gd)return i.COMPRESSED_SIGNED_RED_RGTC1_EXT;if(t===vd)return i.COMPRESSED_RED_GREEN_RGTC2_EXT;if(t===_d)return i.COMPRESSED_SIGNED_RED_GREEN_RGTC2_EXT}return t===xa?r.UNSIGNED_INT_24_8:r[t]!==void 0?r[t]:null}}}var Bd=class{constructor(){this.texture=null,this.mesh=null,this.depthNear=0,this.depthFar=0}init(e,t){if(this.texture===null){let n=new fo(e.texture);e.depthNear===t.depthNear&&e.depthFar===t.depthFar||(this.depthNear=e.depthNear,this.depthFar=e.depthFar),this.texture=n}}getMesh(e){if(this.texture!==null&&this.mesh===null){let t=e.cameras[0].viewport,n=new Hn({vertexShader:`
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

}`,uniforms:{depthColor:{value:this.texture},depthWidth:{value:t.z},depthHeight:{value:t.w}}});this.mesh=new At(new kn(20,20),n)}return this.mesh}reset(){this.texture=null,this.mesh=null}getDepthTexture(){return this.texture}},zd=class extends Gi{constructor(e,t){super();let n=this,i=null,s=1,a=null,o="local-floor",c=1,l=null,d=null,p=null,_=null,v=null,y=null,x=typeof XRWebGLBinding<"u",h=new Bd,f={},g=t.getContextAttributes(),S=null,w=null,C=[],P=[],H=new Re,q=null,F=new hn;F.viewport=new Ht;let ie=new hn;ie.viewport=new Ht;let oe=[F,ie],ae=new Dc,se=null,re=null;function ce(Se){let Pe=P.indexOf(Se.inputSource);if(Pe===-1)return;let De=C[Pe];De!==void 0&&(De.update(Se.inputSource,Se.frame,l||a),De.dispatchEvent({type:Se.type,data:Se.inputSource}))}function ge(){i.removeEventListener("select",ce),i.removeEventListener("selectstart",ce),i.removeEventListener("selectend",ce),i.removeEventListener("squeeze",ce),i.removeEventListener("squeezestart",ce),i.removeEventListener("squeezeend",ce),i.removeEventListener("end",ge),i.removeEventListener("inputsourceschange",Q);for(let Se=0;Se<C.length;Se++){let Pe=P[Se];Pe!==null&&(P[Se]=null,C[Se].disconnect(Pe))}se=null,re=null,h.reset();for(let Se in f)delete f[Se];e.setRenderTarget(S),v=null,_=null,p=null,i=null,w=null,Ne.stop(),n.isPresenting=!1,e.setPixelRatio(q),e.setSize(H.width,H.height,!1),n.dispatchEvent({type:"sessionend"})}function Q(Se){for(let Pe=0;Pe<Se.removed.length;Pe++){let De=Se.removed[Pe],qe=P.indexOf(De);qe>=0&&(P[qe]=null,C[qe].disconnect(De))}for(let Pe=0;Pe<Se.added.length;Pe++){let De=Se.added[Pe],qe=P.indexOf(De);if(qe===-1){for(let U=0;U<C.length;U++){if(U>=P.length){P.push(De),qe=U;break}if(P[U]===null){P[U]=De,qe=U;break}}if(qe===-1)break}let Ze=C[qe];Ze&&Ze.connect(De)}}this.cameraAutoUpdate=!0,this.enabled=!1,this.isPresenting=!1,this.getController=function(Se){let Pe=C[Se];return Pe===void 0&&(Pe=new oa,C[Se]=Pe),Pe.getTargetRaySpace()},this.getControllerGrip=function(Se){let Pe=C[Se];return Pe===void 0&&(Pe=new oa,C[Se]=Pe),Pe.getGripSpace()},this.getHand=function(Se){let Pe=C[Se];return Pe===void 0&&(Pe=new oa,C[Se]=Pe),Pe.getHandSpace()},this.setFramebufferScaleFactor=function(Se){s=Se,n.isPresenting===!0&&ct("WebXRManager: Cannot change framebuffer scale while presenting.")},this.setReferenceSpaceType=function(Se){o=Se,n.isPresenting===!0&&ct("WebXRManager: Cannot change reference space type while presenting.")},this.getReferenceSpace=function(){return l||a},this.setReferenceSpace=function(Se){l=Se},this.getBaseLayer=function(){return _!==null?_:v},this.getBinding=function(){return p===null&&x&&(p=new XRWebGLBinding(i,t)),p},this.getFrame=function(){return y},this.getSession=function(){return i},this.setSession=async function(Se){if(i=Se,i!==null){if(S=e.getRenderTarget(),i.addEventListener("select",ce),i.addEventListener("selectstart",ce),i.addEventListener("selectend",ce),i.addEventListener("squeeze",ce),i.addEventListener("squeezestart",ce),i.addEventListener("squeezeend",ce),i.addEventListener("end",ge),i.addEventListener("inputsourceschange",Q),g.xrCompatible!==!0&&await t.makeXRCompatible(),q=e.getPixelRatio(),e.getSize(H),x&&"createProjectionLayer"in XRWebGLBinding.prototype){let Pe=null,De=null,qe=null;g.depth&&(qe=g.stencil?t.DEPTH24_STENCIL8:t.DEPTH_COMPONENT24,Pe=g.stencil?ds:zr,De=g.stencil?xa:Ii);let Ze={colorFormat:t.RGBA8,depthFormat:qe,scaleFactor:s};p=this.getBinding(),_=p.createProjectionLayer(Ze),i.updateRenderState({layers:[_]}),e.setPixelRatio(1),e.setSize(_.textureWidth,_.textureHeight,!1),w=new bn(_.textureWidth,_.textureHeight,{format:Li,type:si,depthTexture:new Wi(_.textureWidth,_.textureHeight,De,void 0,void 0,void 0,void 0,void 0,void 0,Pe),stencilBuffer:g.stencil,colorSpace:e.outputColorSpace,samples:g.antialias?4:0,resolveDepthBuffer:_.ignoreDepthValues===!1,resolveStencilBuffer:_.ignoreDepthValues===!1})}else{let Pe={antialias:g.antialias,alpha:!0,depth:g.depth,stencil:g.stencil,framebufferScaleFactor:s};v=new XRWebGLLayer(i,t,Pe),i.updateRenderState({baseLayer:v}),e.setPixelRatio(1),e.setSize(v.framebufferWidth,v.framebufferHeight,!1),w=new bn(v.framebufferWidth,v.framebufferHeight,{format:Li,type:si,colorSpace:e.outputColorSpace,stencilBuffer:g.stencil,resolveDepthBuffer:v.ignoreDepthValues===!1,resolveStencilBuffer:v.ignoreDepthValues===!1})}w.isXRRenderTarget=!0,this.setFoveation(c),l=null,a=await i.requestReferenceSpace(o),Ne.setContext(i),Ne.start(),n.isPresenting=!0,n.dispatchEvent({type:"sessionstart"})}},this.getEnvironmentBlendMode=function(){if(i!==null)return i.environmentBlendMode},this.getDepthTexture=function(){return h.getDepthTexture()};let de=new L,_e=new L;function He(Se,Pe){Pe===null?Se.matrixWorld.copy(Se.matrix):Se.matrixWorld.multiplyMatrices(Pe.matrixWorld,Se.matrix),Se.matrixWorldInverse.copy(Se.matrixWorld).invert()}this.updateCamera=function(Se){if(i===null)return;let Pe=Se.near,De=Se.far;h.texture!==null&&(h.depthNear>0&&(Pe=h.depthNear),h.depthFar>0&&(De=h.depthFar)),ae.near=ie.near=F.near=Pe,ae.far=ie.far=F.far=De,se===ae.near&&re===ae.far||(i.updateRenderState({depthNear:ae.near,depthFar:ae.far}),se=ae.near,re=ae.far),ae.layers.mask=6|Se.layers.mask,F.layers.mask=-5&ae.layers.mask,ie.layers.mask=-3&ae.layers.mask;let qe=Se.parent,Ze=ae.cameras;He(ae,qe);for(let U=0;U<Ze.length;U++)He(Ze[U],qe);Ze.length===2?function(U,D,$){de.setFromMatrixPosition(D.matrixWorld),_e.setFromMatrixPosition($.matrixWorld);let Y=de.distanceTo(_e),R=D.projectionMatrix.elements,z=$.projectionMatrix.elements,K=R[14]/(R[10]-1),ee=R[14]/(R[10]+1),xe=(R[9]+1)/R[5],ve=(R[9]-1)/R[5],te=(R[8]-1)/R[0],A=(z[8]+1)/z[0],X=K*te,I=K*A,k=Y/(-te+A),V=k*-te;if(D.matrixWorld.decompose(U.position,U.quaternion,U.scale),U.translateX(V),U.translateZ(k),U.matrixWorld.compose(U.position,U.quaternion,U.scale),U.matrixWorldInverse.copy(U.matrixWorld).invert(),R[10]===-1)U.projectionMatrix.copy(D.projectionMatrix),U.projectionMatrixInverse.copy(D.projectionMatrixInverse);else{let O=K+k,ne=ee+k,G=X-V,Me=I+(Y-V),ye=xe*ee/ne*O,ue=ve*ee/ne*O;U.projectionMatrix.makePerspective(G,Me,ye,ue,O,ne),U.projectionMatrixInverse.copy(U.projectionMatrix).invert()}}(ae,F,ie):ae.projectionMatrix.copy(F.projectionMatrix),function(U,D,$){$===null?U.matrix.copy(D.matrixWorld):(U.matrix.copy($.matrixWorld),U.matrix.invert(),U.matrix.multiply(D.matrixWorld)),U.matrix.decompose(U.position,U.quaternion,U.scale),U.updateMatrixWorld(!0),U.projectionMatrix.copy(D.projectionMatrix),U.projectionMatrixInverse.copy(D.projectionMatrixInverse),U.isPerspectiveCamera&&(U.fov=2*ra*Math.atan(1/U.projectionMatrix.elements[5]),U.zoom=1)}(Se,ae,qe)},this.getCamera=function(){return ae},this.getFoveation=function(){if(_!==null||v!==null)return c},this.setFoveation=function(Se){c=Se,_!==null&&(_.fixedFoveation=Se),v!==null&&v.fixedFoveation!==void 0&&(v.fixedFoveation=Se)},this.hasDepthSensing=function(){return h.texture!==null},this.getDepthSensingMesh=function(){return h.getMesh(ae)},this.getCameraTexture=function(Se){return f[Se]};let be=null,Ne=new Pm;Ne.setAnimationLoop(function(Se,Pe){if(d=Pe.getViewerPose(l||a),y=Pe,d!==null){let De=d.views;v!==null&&(e.setRenderTargetFramebuffer(w,v.framebuffer),e.setRenderTarget(w));let qe=!1;De.length!==ae.cameras.length&&(ae.cameras.length=0,qe=!0);for(let U=0;U<De.length;U++){let D=De[U],$=null;if(v!==null)$=v.getViewport(D);else{let R=p.getViewSubImage(_,D);$=R.viewport,U===0&&(e.setRenderTargetTextures(w,R.colorTexture,R.depthStencilTexture),e.setRenderTarget(w))}let Y=oe[U];Y===void 0&&(Y=new hn,Y.layers.enable(U),Y.viewport=new Ht,oe[U]=Y),Y.matrix.fromArray(D.transform.matrix),Y.matrix.decompose(Y.position,Y.quaternion,Y.scale),Y.projectionMatrix.fromArray(D.projectionMatrix),Y.projectionMatrixInverse.copy(Y.projectionMatrix).invert(),Y.viewport.set($.x,$.y,$.width,$.height),U===0&&(ae.matrix.copy(Y.matrix),ae.matrix.decompose(ae.position,ae.quaternion,ae.scale)),qe===!0&&ae.cameras.push(Y)}let Ze=i.enabledFeatures;if(Ze&&Ze.includes("depth-sensing")&&i.depthUsage=="gpu-optimized"&&x){p=n.getBinding();let U=p.getDepthInformation(De[0]);U&&U.isValid&&U.texture&&h.init(U,i.renderState)}if(Ze&&Ze.includes("camera-access")&&x){e.state.unbindTexture(),p=n.getBinding();for(let U=0;U<De.length;U++){let D=De[U].camera;if(D){let $=f[D];$||($=new fo,f[D]=$);let Y=p.getCameraImage(D);$.sourceTexture=Y}}}}for(let De=0;De<C.length;De++){let qe=P[De],Ze=C[De];qe!==null&&Ze!==void 0&&Ze.update(qe,Pe,l||a)}be&&be(Se,Pe),Pe.detectedPlanes&&n.dispatchEvent({type:"planesdetected",data:Pe}),y=null}),this.setAnimationLoop=function(Se){be=Se},this.dispose=function(){}}},vs=new Yn,D1=new ot;function U1(r,e){function t(i,s){i.matrixAutoUpdate===!0&&i.updateMatrix(),s.value.copy(i.matrix)}function n(i,s){i.opacity.value=s.opacity,s.color&&i.diffuse.value.copy(s.color),s.emissive&&i.emissive.value.copy(s.emissive).multiplyScalar(s.emissiveIntensity),s.map&&(i.map.value=s.map,t(s.map,i.mapTransform)),s.alphaMap&&(i.alphaMap.value=s.alphaMap,t(s.alphaMap,i.alphaMapTransform)),s.bumpMap&&(i.bumpMap.value=s.bumpMap,t(s.bumpMap,i.bumpMapTransform),i.bumpScale.value=s.bumpScale,s.side===Jn&&(i.bumpScale.value*=-1)),s.normalMap&&(i.normalMap.value=s.normalMap,t(s.normalMap,i.normalMapTransform),i.normalScale.value.copy(s.normalScale),s.side===Jn&&i.normalScale.value.negate()),s.displacementMap&&(i.displacementMap.value=s.displacementMap,t(s.displacementMap,i.displacementMapTransform),i.displacementScale.value=s.displacementScale,i.displacementBias.value=s.displacementBias),s.emissiveMap&&(i.emissiveMap.value=s.emissiveMap,t(s.emissiveMap,i.emissiveMapTransform)),s.specularMap&&(i.specularMap.value=s.specularMap,t(s.specularMap,i.specularMapTransform)),s.alphaTest>0&&(i.alphaTest.value=s.alphaTest);let a=e.get(s),o=a.envMap,c=a.envMapRotation;o&&(i.envMap.value=o,vs.copy(c),vs.x*=-1,vs.y*=-1,vs.z*=-1,o.isCubeTexture&&o.isRenderTargetTexture===!1&&(vs.y*=-1,vs.z*=-1),i.envMapRotation.value.setFromMatrix4(D1.makeRotationFromEuler(vs)),i.flipEnvMap.value=o.isCubeTexture&&o.isRenderTargetTexture===!1?-1:1,i.reflectivity.value=s.reflectivity,i.ior.value=s.ior,i.refractionRatio.value=s.refractionRatio),s.lightMap&&(i.lightMap.value=s.lightMap,i.lightMapIntensity.value=s.lightMapIntensity,t(s.lightMap,i.lightMapTransform)),s.aoMap&&(i.aoMap.value=s.aoMap,i.aoMapIntensity.value=s.aoMapIntensity,t(s.aoMap,i.aoMapTransform))}return{refreshFogUniforms:function(i,s){s.color.getRGB(i.fogColor.value,bd(r)),s.isFog?(i.fogNear.value=s.near,i.fogFar.value=s.far):s.isFogExp2&&(i.fogDensity.value=s.density)},refreshMaterialUniforms:function(i,s,a,o,c){s.isMeshBasicMaterial?n(i,s):s.isMeshLambertMaterial?(n(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshToonMaterial?(n(i,s),function(l,d){d.gradientMap&&(l.gradientMap.value=d.gradientMap)}(i,s)):s.isMeshPhongMaterial?(n(i,s),function(l,d){l.specular.value.copy(d.specular),l.shininess.value=Math.max(d.shininess,1e-4)}(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshStandardMaterial?(n(i,s),function(l,d){l.metalness.value=d.metalness,d.metalnessMap&&(l.metalnessMap.value=d.metalnessMap,t(d.metalnessMap,l.metalnessMapTransform)),l.roughness.value=d.roughness,d.roughnessMap&&(l.roughnessMap.value=d.roughnessMap,t(d.roughnessMap,l.roughnessMapTransform)),d.envMap&&(l.envMapIntensity.value=d.envMapIntensity)}(i,s),s.isMeshPhysicalMaterial&&function(l,d,p){l.ior.value=d.ior,d.sheen>0&&(l.sheenColor.value.copy(d.sheenColor).multiplyScalar(d.sheen),l.sheenRoughness.value=d.sheenRoughness,d.sheenColorMap&&(l.sheenColorMap.value=d.sheenColorMap,t(d.sheenColorMap,l.sheenColorMapTransform)),d.sheenRoughnessMap&&(l.sheenRoughnessMap.value=d.sheenRoughnessMap,t(d.sheenRoughnessMap,l.sheenRoughnessMapTransform))),d.clearcoat>0&&(l.clearcoat.value=d.clearcoat,l.clearcoatRoughness.value=d.clearcoatRoughness,d.clearcoatMap&&(l.clearcoatMap.value=d.clearcoatMap,t(d.clearcoatMap,l.clearcoatMapTransform)),d.clearcoatRoughnessMap&&(l.clearcoatRoughnessMap.value=d.clearcoatRoughnessMap,t(d.clearcoatRoughnessMap,l.clearcoatRoughnessMapTransform)),d.clearcoatNormalMap&&(l.clearcoatNormalMap.value=d.clearcoatNormalMap,t(d.clearcoatNormalMap,l.clearcoatNormalMapTransform),l.clearcoatNormalScale.value.copy(d.clearcoatNormalScale),d.side===Jn&&l.clearcoatNormalScale.value.negate())),d.dispersion>0&&(l.dispersion.value=d.dispersion),d.iridescence>0&&(l.iridescence.value=d.iridescence,l.iridescenceIOR.value=d.iridescenceIOR,l.iridescenceThicknessMinimum.value=d.iridescenceThicknessRange[0],l.iridescenceThicknessMaximum.value=d.iridescenceThicknessRange[1],d.iridescenceMap&&(l.iridescenceMap.value=d.iridescenceMap,t(d.iridescenceMap,l.iridescenceMapTransform)),d.iridescenceThicknessMap&&(l.iridescenceThicknessMap.value=d.iridescenceThicknessMap,t(d.iridescenceThicknessMap,l.iridescenceThicknessMapTransform))),d.transmission>0&&(l.transmission.value=d.transmission,l.transmissionSamplerMap.value=p.texture,l.transmissionSamplerSize.value.set(p.width,p.height),d.transmissionMap&&(l.transmissionMap.value=d.transmissionMap,t(d.transmissionMap,l.transmissionMapTransform)),l.thickness.value=d.thickness,d.thicknessMap&&(l.thicknessMap.value=d.thicknessMap,t(d.thicknessMap,l.thicknessMapTransform)),l.attenuationDistance.value=d.attenuationDistance,l.attenuationColor.value.copy(d.attenuationColor)),d.anisotropy>0&&(l.anisotropyVector.value.set(d.anisotropy*Math.cos(d.anisotropyRotation),d.anisotropy*Math.sin(d.anisotropyRotation)),d.anisotropyMap&&(l.anisotropyMap.value=d.anisotropyMap,t(d.anisotropyMap,l.anisotropyMapTransform))),l.specularIntensity.value=d.specularIntensity,l.specularColor.value.copy(d.specularColor),d.specularColorMap&&(l.specularColorMap.value=d.specularColorMap,t(d.specularColorMap,l.specularColorMapTransform)),d.specularIntensityMap&&(l.specularIntensityMap.value=d.specularIntensityMap,t(d.specularIntensityMap,l.specularIntensityMapTransform))}(i,s,c)):s.isMeshMatcapMaterial?(n(i,s),function(l,d){d.matcap&&(l.matcap.value=d.matcap)}(i,s)):s.isMeshDepthMaterial?n(i,s):s.isMeshDistanceMaterial?(n(i,s),function(l,d){let p=e.get(d).light;l.referencePosition.value.setFromMatrixPosition(p.matrixWorld),l.nearDistance.value=p.shadow.camera.near,l.farDistance.value=p.shadow.camera.far}(i,s)):s.isMeshNormalMaterial?n(i,s):s.isLineBasicMaterial?(function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform))}(i,s),s.isLineDashedMaterial&&function(l,d){l.dashSize.value=d.dashSize,l.totalSize.value=d.dashSize+d.gapSize,l.scale.value=d.scale}(i,s)):s.isPointsMaterial?function(l,d,p,_){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.size.value=d.size*p,l.scale.value=.5*_,d.map&&(l.map.value=d.map,t(d.map,l.uvTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s,a,o):s.isSpriteMaterial?function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.rotation.value=d.rotation,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s):s.isShadowMaterial?(i.color.value.copy(s.color),i.opacity.value=s.opacity):s.isShaderMaterial&&(s.uniformsNeedUpdate=!1)}}}function N1(r,e,t,n){let i={},s={},a=[],o=r.getParameter(r.MAX_UNIFORM_BUFFER_BINDINGS);function c(p,_,v,y){let x=p.value,h=_+"_"+v;if(y[h]===void 0)return y[h]=typeof x=="number"||typeof x=="boolean"?x:x.clone(),!0;{let f=y[h];if(typeof x=="number"||typeof x=="boolean"){if(f!==x)return y[h]=x,!0}else if(f.equals(x)===!1)return f.copy(x),!0}return!1}function l(p){let _={boundary:0,storage:0};return typeof p=="number"||typeof p=="boolean"?(_.boundary=4,_.storage=4):p.isVector2?(_.boundary=8,_.storage=8):p.isVector3||p.isColor?(_.boundary=16,_.storage=12):p.isVector4?(_.boundary=16,_.storage=16):p.isMatrix3?(_.boundary=48,_.storage=48):p.isMatrix4?(_.boundary=64,_.storage=64):p.isTexture?ct("WebGLRenderer: Texture samplers can not be part of an uniforms group."):ct("WebGLRenderer: Unsupported uniform value type.",p),_}function d(p){let _=p.target;_.removeEventListener("dispose",d);let v=a.indexOf(_.__bindingPointIndex);a.splice(v,1),r.deleteBuffer(i[_.id]),delete i[_.id],delete s[_.id]}return{bind:function(p,_){let v=_.program;n.uniformBlockBinding(p,v)},update:function(p,_){let v=i[p.id];v===void 0&&(function(h){let f=h.uniforms,g=0,S=16;for(let C=0,P=f.length;C<P;C++){let H=Array.isArray(f[C])?f[C]:[f[C]];for(let q=0,F=H.length;q<F;q++){let ie=H[q],oe=Array.isArray(ie.value)?ie.value:[ie.value];for(let ae=0,se=oe.length;ae<se;ae++){let re=l(oe[ae]),ce=g%S,ge=ce%re.boundary,Q=ce+ge;g+=ge,Q!==0&&S-Q<re.storage&&(g+=S-Q),ie.__data=new Float32Array(re.storage/Float32Array.BYTES_PER_ELEMENT),ie.__offset=g,g+=re.storage}}}let w=g%S;w>0&&(g+=S-w),h.__size=g,h.__cache={}}(p),v=function(h){let f=function(){for(let C=0;C<o;C++)if(a.indexOf(C)===-1)return a.push(C),C;return ut("WebGLRenderer: Maximum number of simultaneously usable uniforms groups reached."),0}();h.__bindingPointIndex=f;let g=r.createBuffer(),S=h.__size,w=h.usage;return r.bindBuffer(r.UNIFORM_BUFFER,g),r.bufferData(r.UNIFORM_BUFFER,S,w),r.bindBuffer(r.UNIFORM_BUFFER,null),r.bindBufferBase(r.UNIFORM_BUFFER,f,g),g}(p),i[p.id]=v,p.addEventListener("dispose",d));let y=_.program;n.updateUBOMapping(p,y);let x=e.render.frame;s[p.id]!==x&&(function(h){let f=i[h.id],g=h.uniforms,S=h.__cache;r.bindBuffer(r.UNIFORM_BUFFER,f);for(let w=0,C=g.length;w<C;w++){let P=Array.isArray(g[w])?g[w]:[g[w]];for(let H=0,q=P.length;H<q;H++){let F=P[H];if(c(F,w,H,S)===!0){let ie=F.__offset,oe=Array.isArray(F.value)?F.value:[F.value],ae=0;for(let se=0;se<oe.length;se++){let re=oe[se],ce=l(re);typeof re=="number"||typeof re=="boolean"?(F.__data[0]=re,r.bufferSubData(r.UNIFORM_BUFFER,ie+ae,F.__data)):re.isMatrix3?(F.__data[0]=re.elements[0],F.__data[1]=re.elements[1],F.__data[2]=re.elements[2],F.__data[3]=0,F.__data[4]=re.elements[3],F.__data[5]=re.elements[4],F.__data[6]=re.elements[5],F.__data[7]=0,F.__data[8]=re.elements[6],F.__data[9]=re.elements[7],F.__data[10]=re.elements[8],F.__data[11]=0):(re.toArray(F.__data,ae),ae+=ce.storage/Float32Array.BYTES_PER_ELEMENT)}r.bufferSubData(r.UNIFORM_BUFFER,ie,F.__data)}}}r.bindBuffer(r.UNIFORM_BUFFER,null)}(p),s[p.id]=x)},dispose:function(){for(let p in i)r.deleteBuffer(i[p]);a=[],i={},s={}}}}var O1=new Uint16Array([12469,15057,12620,14925,13266,14620,13807,14376,14323,13990,14545,13625,14713,13328,14840,12882,14931,12528,14996,12233,15039,11829,15066,11525,15080,11295,15085,10976,15082,10705,15073,10495,13880,14564,13898,14542,13977,14430,14158,14124,14393,13732,14556,13410,14702,12996,14814,12596,14891,12291,14937,11834,14957,11489,14958,11194,14943,10803,14921,10506,14893,10278,14858,9960,14484,14039,14487,14025,14499,13941,14524,13740,14574,13468,14654,13106,14743,12678,14818,12344,14867,11893,14889,11509,14893,11180,14881,10751,14852,10428,14812,10128,14765,9754,14712,9466,14764,13480,14764,13475,14766,13440,14766,13347,14769,13070,14786,12713,14816,12387,14844,11957,14860,11549,14868,11215,14855,10751,14825,10403,14782,10044,14729,9651,14666,9352,14599,9029,14967,12835,14966,12831,14963,12804,14954,12723,14936,12564,14917,12347,14900,11958,14886,11569,14878,11247,14859,10765,14828,10401,14784,10011,14727,9600,14660,9289,14586,8893,14508,8533,15111,12234,15110,12234,15104,12216,15092,12156,15067,12010,15028,11776,14981,11500,14942,11205,14902,10752,14861,10393,14812,9991,14752,9570,14682,9252,14603,8808,14519,8445,14431,8145,15209,11449,15208,11451,15202,11451,15190,11438,15163,11384,15117,11274,15055,10979,14994,10648,14932,10343,14871,9936,14803,9532,14729,9218,14645,8742,14556,8381,14461,8020,14365,7603,15273,10603,15272,10607,15267,10619,15256,10631,15231,10614,15182,10535,15118,10389,15042,10167,14963,9787,14883,9447,14800,9115,14710,8665,14615,8318,14514,7911,14411,7507,14279,7198,15314,9675,15313,9683,15309,9712,15298,9759,15277,9797,15229,9773,15166,9668,15084,9487,14995,9274,14898,8910,14800,8539,14697,8234,14590,7790,14479,7409,14367,7067,14178,6621,15337,8619,15337,8631,15333,8677,15325,8769,15305,8871,15264,8940,15202,8909,15119,8775,15022,8565,14916,8328,14804,8009,14688,7614,14569,7287,14448,6888,14321,6483,14088,6171,15350,7402,15350,7419,15347,7480,15340,7613,15322,7804,15287,7973,15229,8057,15148,8012,15046,7846,14933,7611,14810,7357,14682,7069,14552,6656,14421,6316,14251,5948,14007,5528,15356,5942,15356,5977,15353,6119,15348,6294,15332,6551,15302,6824,15249,7044,15171,7122,15070,7050,14949,6861,14818,6611,14679,6349,14538,6067,14398,5651,14189,5311,13935,4958,15359,4123,15359,4153,15356,4296,15353,4646,15338,5160,15311,5508,15263,5829,15188,6042,15088,6094,14966,6001,14826,5796,14678,5543,14527,5287,14377,4985,14133,4586,13869,4257,15360,1563,15360,1642,15358,2076,15354,2636,15341,3350,15317,4019,15273,4429,15203,4732,15105,4911,14981,4932,14836,4818,14679,4621,14517,4386,14359,4156,14083,3795,13808,3437,15360,122,15360,137,15358,285,15355,636,15344,1274,15322,2177,15281,2765,15215,3223,15120,3451,14995,3569,14846,3567,14681,3466,14511,3305,14344,3121,14037,2800,13753,2467,15360,0,15360,1,15359,21,15355,89,15346,253,15325,479,15287,796,15225,1148,15133,1492,15008,1749,14856,1882,14685,1886,14506,1783,14324,1608,13996,1398,13702,1183]),Xi=null,th=class{constructor(e={}){let{canvas:t=$f(),context:n=null,depth:i=!0,stencil:s=!1,alpha:a=!1,antialias:o=!1,premultipliedAlpha:c=!0,preserveDrawingBuffer:l=!1,powerPreference:d="default",failIfMajorPerformanceCaveat:p=!1,reversedDepthBuffer:_=!1,outputBufferType:v=si}=e,y;if(this.isWebGLRenderer=!0,n!==null){if(typeof WebGLRenderingContext<"u"&&n instanceof WebGLRenderingContext)throw new Error("THREE.WebGLRenderer: WebGL 1 is not supported since r163.");y=n.getContextAttributes().alpha}else y=a;let x=v,h=new Set([ku,zu,Gc]),f=new Set([si,Ii,_a,xa,zc,kc]),g=new Uint32Array(4),S=new Int32Array(4),w=null,C=null,P=[],H=[],q=null;this.domElement=t,this.debug={checkShaderErrors:!0,onShaderError:null},this.autoClear=!0,this.autoClearColor=!0,this.autoClearDepth=!0,this.autoClearStencil=!0,this.sortObjects=!0,this.clippingPlanes=[],this.localClippingEnabled=!1,this.toneMapping=Pi,this.toneMappingExposure=1,this.transmissionResolutionScale=1;let F=this,ie=!1;this._outputColorSpace=on;let oe=0,ae=0,se=null,re=-1,ce=null,ge=new Ht,Q=new Ht,de=null,_e=new Ge(0),He=0,be=t.width,Ne=t.height,Se=1,Pe=null,De=null,qe=new Ht(0,0,be,Ne),Ze=new Ht(0,0,be,Ne),U=!1,D=new Ir,$=!1,Y=!1,R=new ot,z=new L,K=new Ht,ee={background:null,fog:null,environment:null,overrideMaterial:null,isScene:!0},xe=!1;function ve(){return se===null?Se:1}let te,A,X,I,k,V,O,ne,G,Me,ye,ue,Ie,Ye,Ue,it,lt,Ut,Ve,ke,Fe,le,Be,W=n;function ze(N,he){return t.getContext(N,he)}try{let N={alpha:!0,depth:i,stencil:s,antialias:o,premultipliedAlpha:c,preserveDrawingBuffer:l,powerPreference:d,failIfMajorPerformanceCaveat:p};if("setAttribute"in t&&t.setAttribute("data-engine",`three.js r${kl}`),t.addEventListener("webglcontextlost",Je,!1),t.addEventListener("webglcontextrestored",Ct,!1),t.addEventListener("webglcontextcreationerror",wt,!1),W===null){let he="webgl2";if(W=ze(he,N),W===null)throw ze(he)?new Error("Error creating WebGL context with your selected attributes."):new Error("Error creating WebGL context.")}}catch(N){throw ut("WebGLRenderer: "+N.message),N}function b(){te=new cg(W),te.init(),Fe=new L1(W,te),A=new sg(W,te,e,Fe),X=new P1(W,te),A.reversedDepthBuffer&&_&&X.buffers.depth.setReversed(!0),I=new dg(W),k=new x1,V=new I1(W,te,X,k,A,Fe,I),O=new lg(F),ne=new eg(W),le=new ig(W,ne),G=new hg(W,ne,I,le),Me=new fg(W,G,ne,le,I),Ut=new pg(W,A,V),Ue=new ag(k),ye=new _1(F,O,te,A,le,Ue),ue=new U1(F,k),Ie=new M1,Ye=new w1(te),lt=new ng(F,O,X,Me,y,c),it=new R1(F,Me,A),Be=new N1(W,I,A,X),Ve=new rg(W,te,I),ke=new ug(W,te,I),I.programs=ye.programs,F.capabilities=A,F.extensions=te,F.properties=k,F.renderLists=Ie,F.shadowMap=it,F.state=X,F.info=I}b(),x!==si&&(q=new gg(x,t.width,t.height,i,s));let Te=new zd(F,W);function Je(N){N.preventDefault(),yd("WebGLRenderer: Context Lost."),ie=!0}function Ct(){yd("WebGLRenderer: Context Restored."),ie=!1;let N=I.autoReset,he=it.enabled,pe=it.autoUpdate,Ce=it.needsUpdate,Ee=it.type;b(),I.autoReset=N,it.enabled=he,it.autoUpdate=pe,it.needsUpdate=Ce,it.type=Ee}function wt(N){ut("WebGLRenderer: A WebGL context could not be created. Reason: ",N.statusMessage)}function bt(N){let he=N.target;he.removeEventListener("dispose",bt),function(pe){(function(Ce){let Ee=k.get(Ce).programs;Ee!==void 0&&(Ee.forEach(function(Oe){ye.releaseProgram(Oe)}),Ce.isShaderMaterial&&ye.releaseShaderCache(Ce))})(pe),k.remove(pe)}(he)}function fn(N,he,pe){N.transparent===!0&&N.side===Gn&&N.forceSinglePass===!1?(N.side=Jn,N.needsUpdate=!0,Xt(N,he,pe),N.side=ma,N.needsUpdate=!0,Xt(N,he,pe),N.side=Gn):Xt(N,he,pe)}this.xr=Te,this.getContext=function(){return W},this.getContextAttributes=function(){return W.getContextAttributes()},this.forceContextLoss=function(){let N=te.get("WEBGL_lose_context");N&&N.loseContext()},this.forceContextRestore=function(){let N=te.get("WEBGL_lose_context");N&&N.restoreContext()},this.getPixelRatio=function(){return Se},this.setPixelRatio=function(N){N!==void 0&&(Se=N,this.setSize(be,Ne,!1))},this.getSize=function(N){return N.set(be,Ne)},this.setSize=function(N,he,pe=!0){Te.isPresenting?ct("WebGLRenderer: Can't change size while VR device is presenting."):(be=N,Ne=he,t.width=Math.floor(N*Se),t.height=Math.floor(he*Se),pe===!0&&(t.style.width=N+"px",t.style.height=he+"px"),q!==null&&q.setSize(t.width,t.height),this.setViewport(0,0,N,he))},this.getDrawingBufferSize=function(N){return N.set(be*Se,Ne*Se).floor()},this.setDrawingBufferSize=function(N,he,pe){be=N,Ne=he,Se=pe,t.width=Math.floor(N*pe),t.height=Math.floor(he*pe),this.setViewport(0,0,N,he)},this.setEffects=function(N){if(x!==si){if(N){for(let he=0;he<N.length;he++)if(N[he].isOutputPass===!0){console.warn("THREE.WebGLRenderer: OutputPass is not needed in setEffects(). Tone mapping and color space conversion are applied automatically.");break}}q.setEffects(N||[])}else console.error("THREE.WebGLRenderer: setEffects() requires outputBufferType set to HalfFloatType or FloatType.")},this.getCurrentViewport=function(N){return N.copy(ge)},this.getViewport=function(N){return N.copy(qe)},this.setViewport=function(N,he,pe,Ce){N.isVector4?qe.set(N.x,N.y,N.z,N.w):qe.set(N,he,pe,Ce),X.viewport(ge.copy(qe).multiplyScalar(Se).round())},this.getScissor=function(N){return N.copy(Ze)},this.setScissor=function(N,he,pe,Ce){N.isVector4?Ze.set(N.x,N.y,N.z,N.w):Ze.set(N,he,pe,Ce),X.scissor(Q.copy(Ze).multiplyScalar(Se).round())},this.getScissorTest=function(){return U},this.setScissorTest=function(N){X.setScissorTest(U=N)},this.setOpaqueSort=function(N){Pe=N},this.setTransparentSort=function(N){De=N},this.getClearColor=function(N){return N.copy(lt.getClearColor())},this.setClearColor=function(){lt.setClearColor(...arguments)},this.getClearAlpha=function(){return lt.getClearAlpha()},this.setClearAlpha=function(){lt.setClearAlpha(...arguments)},this.clear=function(N=!0,he=!0,pe=!0){let Ce=0;if(N){let Ee=!1;if(se!==null){let Oe=se.texture.format;Ee=h.has(Oe)}if(Ee){let Oe=se.texture.type,Xe=f.has(Oe),Ke=lt.getClearColor(),Qe=lt.getClearAlpha(),$e=Ke.r,Mt=Ke.g,St=Ke.b;Xe?(g[0]=$e,g[1]=Mt,g[2]=St,g[3]=Qe,W.clearBufferuiv(W.COLOR,0,g)):(S[0]=$e,S[1]=Mt,S[2]=St,S[3]=Qe,W.clearBufferiv(W.COLOR,0,S))}else Ce|=W.COLOR_BUFFER_BIT}he&&(Ce|=W.DEPTH_BUFFER_BIT),pe&&(Ce|=W.STENCIL_BUFFER_BIT,this.state.buffers.stencil.setMask(4294967295)),Ce!==0&&W.clear(Ce)},this.clearColor=function(){this.clear(!0,!1,!1)},this.clearDepth=function(){this.clear(!1,!0,!1)},this.clearStencil=function(){this.clear(!1,!1,!0)},this.dispose=function(){t.removeEventListener("webglcontextlost",Je,!1),t.removeEventListener("webglcontextrestored",Ct,!1),t.removeEventListener("webglcontextcreationerror",wt,!1),lt.dispose(),Ie.dispose(),Ye.dispose(),k.dispose(),O.dispose(),Me.dispose(),le.dispose(),Be.dispose(),ye.dispose(),Te.dispose(),Te.removeEventListener("sessionstart",ht),Te.removeEventListener("sessionend",$t),mn.stop()},this.renderBufferDirect=function(N,he,pe,Ce,Ee,Oe){he===null&&(he=ee);let Xe=Ee.isMesh&&Ee.matrixWorld.determinant()<0,Ke=function(ft,Wt,qt,dt,nt){Wt.isScene!==!0&&(Wt=ee),V.resetTextureUnits();let sn=Wt.fog,Ji=dt.isMeshStandardMaterial||dt.isMeshLambertMaterial||dt.isMeshPhongMaterial?Wt.environment:null,Ms=se===null?F.outputColorSpace:se.isXRRenderTarget===!0?se.texture.colorSpace:es,Vr=dt.isMeshStandardMaterial||dt.isMeshLambertMaterial&&!dt.envMap||dt.isMeshPhongMaterial&&!dt.envMap,Wn=O.get(dt.envMap||Ji,Vr),ai=dt.vertexColors===!0&&!!qt.attributes.color&&qt.attributes.color.itemSize===4,jn=!!qt.attributes.tangent&&(!!dt.normalMap||dt.anisotropy>0),wn=!!qt.morphAttributes.position,Mi=!!qt.morphAttributes.normal,bs=!!qt.morphAttributes.color,Ss=Pi;dt.toneMapped&&(se!==null&&se.isXRRenderTarget!==!0||(Ss=F.toneMapping));let Es=qt.morphAttributes.position||qt.morphAttributes.normal||qt.morphAttributes.color,Ta=Es!==void 0?Es.length:0,vt=k.get(dt),oi=C.state.lights;if($===!0&&(Y===!0||ft!==ce)){let vn=ft===ce&&dt.id===re;Ue.setState(dt,ft,vn)}let Un=!1;dt.version===vt.__version?vt.needsLights&&vt.lightsStateVersion!==oi.state.version||vt.outputColorSpace!==Ms||nt.isBatchedMesh&&vt.batching===!1?Un=!0:nt.isBatchedMesh||vt.batching!==!0?nt.isBatchedMesh&&vt.batchingColor===!0&&nt.colorTexture===null||nt.isBatchedMesh&&vt.batchingColor===!1&&nt.colorTexture!==null||nt.isInstancedMesh&&vt.instancing===!1?Un=!0:nt.isInstancedMesh||vt.instancing!==!0?nt.isSkinnedMesh&&vt.skinning===!1?Un=!0:nt.isSkinnedMesh||vt.skinning!==!0?nt.isInstancedMesh&&vt.instancingColor===!0&&nt.instanceColor===null||nt.isInstancedMesh&&vt.instancingColor===!1&&nt.instanceColor!==null||nt.isInstancedMesh&&vt.instancingMorph===!0&&nt.morphTexture===null||nt.isInstancedMesh&&vt.instancingMorph===!1&&nt.morphTexture!==null||vt.envMap!==Wn||dt.fog===!0&&vt.fog!==sn?Un=!0:vt.numClippingPlanes===void 0||vt.numClippingPlanes===Ue.numPlanes&&vt.numIntersection===Ue.numIntersection?(vt.vertexAlphas!==ai||vt.vertexTangents!==jn||vt.morphTargets!==wn||vt.morphNormals!==Mi||vt.morphColors!==bs||vt.toneMapping!==Ss||vt.morphTargetsCount!==Ta)&&(Un=!0):Un=!0:Un=!0:Un=!0:Un=!0:(Un=!0,vt.__version=dt.version);let bi=vt.currentProgram;Un===!0&&(bi=Xt(dt,Wt,nt));let wa=!1,Di=!1,Wr=!1,kt=bi.getUniforms(),Si=vt.uniforms;if(X.useProgram(bi.program)&&(wa=!0,Di=!0,Wr=!0),dt.id!==re&&(re=dt.id,Di=!0),wa||ce!==ft){X.buffers.depth.getReversed()&&ft.reversedDepth!==!0&&(ft._reversedDepth=!0,ft.updateProjectionMatrix()),kt.setValue(W,"projectionMatrix",ft.projectionMatrix),kt.setValue(W,"viewMatrix",ft.matrixWorldInverse);let vn=kt.map.cameraPosition;vn!==void 0&&vn.setValue(W,z.setFromMatrixPosition(ft.matrixWorld)),A.logarithmicDepthBuffer&&kt.setValue(W,"logDepthBufFC",2/(Math.log(ft.far+1)/Math.LN2)),(dt.isMeshPhongMaterial||dt.isMeshToonMaterial||dt.isMeshLambertMaterial||dt.isMeshBasicMaterial||dt.isMeshStandardMaterial||dt.isShaderMaterial)&&kt.setValue(W,"isOrthographic",ft.isOrthographicCamera===!0),ce!==ft&&(ce=ft,Di=!0,Wr=!0)}if(vt.needsLights&&(oi.state.directionalShadowMap.length>0&&kt.setValue(W,"directionalShadowMap",oi.state.directionalShadowMap,V),oi.state.spotShadowMap.length>0&&kt.setValue(W,"spotShadowMap",oi.state.spotShadowMap,V),oi.state.pointShadowMap.length>0&&kt.setValue(W,"pointShadowMap",oi.state.pointShadowMap,V)),nt.isSkinnedMesh){kt.setOptional(W,nt,"bindMatrix"),kt.setOptional(W,nt,"bindMatrixInverse");let vn=nt.skeleton;vn&&(vn.boneTexture===null&&vn.computeBoneTexture(),kt.setValue(W,"boneTexture",vn.boneTexture,V))}nt.isBatchedMesh&&(kt.setOptional(W,nt,"batchingTexture"),kt.setValue(W,"batchingTexture",nt._matricesTexture,V),kt.setOptional(W,nt,"batchingIdTexture"),kt.setValue(W,"batchingIdTexture",nt._indirectTexture,V),kt.setOptional(W,nt,"batchingColorTexture"),nt._colorsTexture!==null&&kt.setValue(W,"batchingColorTexture",nt._colorsTexture,V));let jr=qt.morphAttributes;jr.position===void 0&&jr.normal===void 0&&jr.color===void 0||Ut.update(nt,qt,bi),(Di||vt.receiveShadow!==nt.receiveShadow)&&(vt.receiveShadow=nt.receiveShadow,kt.setValue(W,"receiveShadow",nt.receiveShadow)),(dt.isMeshStandardMaterial||dt.isMeshLambertMaterial||dt.isMeshPhongMaterial)&&dt.envMap===null&&Wt.environment!==null&&(Si.envMapIntensity.value=Wt.environmentIntensity),Si.dfgLUT!==void 0&&(Si.dfgLUT.value=(Xi===null&&(Xi=new co(O1,16,16,ya,xi),Xi.name="DFG_LUT",Xi.minFilter=xn,Xi.magFilter=xn,Xi.wrapS=Pr,Xi.wrapT=Pr,Xi.generateMipmaps=!1,Xi.needsUpdate=!0),Xi)),Di&&(kt.setValue(W,"toneMappingExposure",F.toneMappingExposure),vt.needsLights&&(Nn=Wr,(Xn=Si).ambientLightColor.needsUpdate=Nn,Xn.lightProbe.needsUpdate=Nn,Xn.directionalLights.needsUpdate=Nn,Xn.directionalLightShadows.needsUpdate=Nn,Xn.pointLights.needsUpdate=Nn,Xn.pointLightShadows.needsUpdate=Nn,Xn.spotLights.needsUpdate=Nn,Xn.spotLightShadows.needsUpdate=Nn,Xn.rectAreaLights.needsUpdate=Nn,Xn.hemisphereLights.needsUpdate=Nn),sn&&dt.fog===!0&&ue.refreshFogUniforms(Si,sn),ue.refreshMaterialUniforms(Si,dt,Se,Ne,C.state.transmissionRenderTarget[ft.id]),ba.upload(W,Jt(vt),Si,V));var Xn,Nn;if(dt.isShaderMaterial&&dt.uniformsNeedUpdate===!0&&(ba.upload(W,Jt(vt),Si,V),dt.uniformsNeedUpdate=!1),dt.isSpriteMaterial&&kt.setValue(W,"center",nt.center),kt.setValue(W,"modelViewMatrix",nt.modelViewMatrix),kt.setValue(W,"normalMatrix",nt.normalMatrix),kt.setValue(W,"modelMatrix",nt.matrixWorld),dt.isShaderMaterial||dt.isRawShaderMaterial){let vn=dt.uniformsGroups;for(let Ki=0,$i=vn.length;Ki<$i;Ki++){let An=vn[Ki];Be.update(An,bi),Be.bind(An,bi)}}return bi}(N,he,pe,Ce,Ee);X.setMaterial(Ce,Xe);let Qe=pe.index,$e=1;if(Ce.wireframe===!0){if(Qe=G.getWireframeAttribute(pe),Qe===void 0)return;$e=2}let Mt=pe.drawRange,St=pe.attributes.position,rt=Mt.start*$e,Et=(Mt.start+Mt.count)*$e;Oe!==null&&(rt=Math.max(rt,Oe.start*$e),Et=Math.min(Et,(Oe.start+Oe.count)*$e)),Qe!==null?(rt=Math.max(rt,0),Et=Math.min(Et,Qe.count)):St!=null&&(rt=Math.max(rt,0),Et=Math.min(Et,St.count));let Lt=Et-rt;if(Lt<0||Lt===1/0)return;let Vt;le.setup(Ee,Ce,Ke,pe,Qe);let zt=Ve;if(Qe!==null&&(Vt=ne.get(Qe),zt=ke,zt.setIndex(Vt)),Ee.isMesh)Ce.wireframe===!0?(X.setLineWidth(Ce.wireframeLinewidth*ve()),zt.setMode(W.LINES)):zt.setMode(W.TRIANGLES);else if(Ee.isLine){let ft=Ce.linewidth;ft===void 0&&(ft=1),X.setLineWidth(ft*ve()),Ee.isLineSegments?zt.setMode(W.LINES):Ee.isLineLoop?zt.setMode(W.LINE_LOOP):zt.setMode(W.LINE_STRIP)}else Ee.isPoints?zt.setMode(W.POINTS):Ee.isSprite&&zt.setMode(W.TRIANGLES);if(Ee.isBatchedMesh)if(Ee._multiDrawInstances!==null)io("WebGLRenderer: renderMultiDrawInstances has been deprecated and will be removed in r184. Append to renderMultiDraw arguments and use indirection."),zt.renderMultiDrawInstances(Ee._multiDrawStarts,Ee._multiDrawCounts,Ee._multiDrawCount,Ee._multiDrawInstances);else if(te.get("WEBGL_multi_draw"))zt.renderMultiDraw(Ee._multiDrawStarts,Ee._multiDrawCounts,Ee._multiDrawCount);else{let ft=Ee._multiDrawStarts,Wt=Ee._multiDrawCounts,qt=Ee._multiDrawCount,dt=Qe?ne.get(Qe).bytesPerElement:1,nt=k.get(Ce).currentProgram.getUniforms();for(let sn=0;sn<qt;sn++)nt.setValue(W,"_gl_DrawID",sn),zt.render(ft[sn]/dt,Wt[sn])}else if(Ee.isInstancedMesh)zt.renderInstances(rt,Lt,Ee.count);else if(pe.isInstancedBufferGeometry){let ft=pe._maxInstanceCount!==void 0?pe._maxInstanceCount:1/0,Wt=Math.min(pe.instanceCount,ft);zt.renderInstances(rt,Lt,Wt)}else zt.render(rt,Lt)},this.compile=function(N,he,pe=null){pe===null&&(pe=N),C=Ye.get(pe),C.init(he),H.push(C),pe.traverseVisible(function(Ee){Ee.isLight&&Ee.layers.test(he.layers)&&(C.pushLight(Ee),Ee.castShadow&&C.pushShadow(Ee))}),N!==pe&&N.traverseVisible(function(Ee){Ee.isLight&&Ee.layers.test(he.layers)&&(C.pushLight(Ee),Ee.castShadow&&C.pushShadow(Ee))}),C.setupLights();let Ce=new Set;return N.traverse(function(Ee){if(!(Ee.isMesh||Ee.isPoints||Ee.isLine||Ee.isSprite))return;let Oe=Ee.material;if(Oe)if(Array.isArray(Oe))for(let Xe=0;Xe<Oe.length;Xe++){let Ke=Oe[Xe];fn(Ke,pe,Ee),Ce.add(Ke)}else fn(Oe,pe,Ee),Ce.add(Oe)}),C=H.pop(),Ce},this.compileAsync=function(N,he,pe=null){let Ce=this.compile(N,he,pe);return new Promise(Ee=>{function Oe(){Ce.forEach(function(Xe){k.get(Xe).currentProgram.isReady()&&Ce.delete(Xe)}),Ce.size!==0?setTimeout(Oe,10):Ee(N)}te.get("KHR_parallel_shader_compile")!==null?Oe():setTimeout(Oe,10)})};let Gt=null;function ht(){mn.stop()}function $t(){mn.start()}let mn=new Pm;function rn(N,he,pe,Ce){if(N.visible===!1)return;if(N.layers.test(he.layers)){if(N.isGroup)pe=N.renderOrder;else if(N.isLOD)N.autoUpdate===!0&&N.update(he);else if(N.isLight)C.pushLight(N),N.castShadow&&C.pushShadow(N);else if(N.isSprite){if(!N.frustumCulled||D.intersectsSprite(N)){Ce&&K.setFromMatrixPosition(N.matrixWorld).applyMatrix4(R);let Oe=Me.update(N),Xe=N.material;Xe.visible&&w.push(N,Oe,Xe,pe,K.z,null)}}else if((N.isMesh||N.isLine||N.isPoints)&&(!N.frustumCulled||D.intersectsObject(N))){let Oe=Me.update(N),Xe=N.material;if(Ce&&(N.boundingSphere!==void 0?(N.boundingSphere===null&&N.computeBoundingSphere(),K.copy(N.boundingSphere.center)):(Oe.boundingSphere===null&&Oe.computeBoundingSphere(),K.copy(Oe.boundingSphere.center)),K.applyMatrix4(N.matrixWorld).applyMatrix4(R)),Array.isArray(Xe)){let Ke=Oe.groups;for(let Qe=0,$e=Ke.length;Qe<$e;Qe++){let Mt=Ke[Qe],St=Xe[Mt.materialIndex];St&&St.visible&&w.push(N,Oe,St,pe,K.z,Mt)}}else Xe.visible&&w.push(N,Oe,Xe,pe,K.z,null)}}let Ee=N.children;for(let Oe=0,Xe=Ee.length;Oe<Xe;Oe++)rn(Ee[Oe],he,pe,Ce)}function gn(N,he,pe,Ce){let{opaque:Ee,transmissive:Oe,transparent:Xe}=N;C.setupLightsView(pe),$===!0&&Ue.setGlobalState(F.clippingPlanes,pe),Ce&&X.viewport(ge.copy(Ce)),Ee.length>0&&Vn(Ee,he,pe),Oe.length>0&&Vn(Oe,he,pe),Xe.length>0&&Vn(Xe,he,pe),X.buffers.depth.setTest(!0),X.buffers.depth.setMask(!0),X.buffers.color.setMask(!0),X.setPolygonOffset(!1)}function yi(N,he,pe,Ce){if((pe.isScene===!0?pe.overrideMaterial:null)!==null)return;if(C.state.transmissionRenderTarget[Ce.id]===void 0){let St=te.has("EXT_color_buffer_half_float")||te.has("EXT_color_buffer_float");C.state.transmissionRenderTarget[Ce.id]=new bn(1,1,{generateMipmaps:!0,type:St?xi:si,minFilter:us,samples:A.samples,stencilBuffer:s,resolveDepthBuffer:!1,resolveStencilBuffer:!1,colorSpace:Rt.workingColorSpace})}let Ee=C.state.transmissionRenderTarget[Ce.id],Oe=Ce.viewport||ge;Ee.setSize(Oe.z*F.transmissionResolutionScale,Oe.w*F.transmissionResolutionScale);let Xe=F.getRenderTarget(),Ke=F.getActiveCubeFace(),Qe=F.getActiveMipmapLevel();F.setRenderTarget(Ee),F.getClearColor(_e),He=F.getClearAlpha(),He<1&&F.setClearColor(16777215,.5),F.clear(),xe&&lt.render(pe);let $e=F.toneMapping;F.toneMapping=Pi;let Mt=Ce.viewport;if(Ce.viewport!==void 0&&(Ce.viewport=void 0),C.setupLightsView(Ce),$===!0&&Ue.setGlobalState(F.clippingPlanes,Ce),Vn(N,pe,Ce),V.updateMultisampleRenderTarget(Ee),V.updateRenderTargetMipmap(Ee),te.has("WEBGL_multisampled_render_to_texture")===!1){let St=!1;for(let rt=0,Et=he.length;rt<Et;rt++){let Lt=he[rt],{object:Vt,geometry:zt,material:ft,group:Wt}=Lt;if(ft.side===Gn&&Vt.layers.test(Ce.layers)){let qt=ft.side;ft.side=Jn,ft.needsUpdate=!0,xs(Vt,pe,Ce,zt,ft,Wt),ft.side=qt,ft.needsUpdate=!0,St=!0}}St===!0&&(V.updateMultisampleRenderTarget(Ee),V.updateRenderTargetMipmap(Ee))}F.setRenderTarget(Xe,Ke,Qe),F.setClearColor(_e,He),Mt!==void 0&&(Ce.viewport=Mt),F.toneMapping=$e}function Vn(N,he,pe){let Ce=he.isScene===!0?he.overrideMaterial:null;for(let Ee=0,Oe=N.length;Ee<Oe;Ee++){let Xe=N[Ee],{object:Ke,geometry:Qe,group:$e}=Xe,Mt=Xe.material;Mt.allowOverride===!0&&Ce!==null&&(Mt=Ce),Ke.layers.test(pe.layers)&&xs(Ke,he,pe,Qe,Mt,$e)}}function xs(N,he,pe,Ce,Ee,Oe){N.onBeforeRender(F,he,pe,Ce,Ee,Oe),N.modelViewMatrix.multiplyMatrices(pe.matrixWorldInverse,N.matrixWorld),N.normalMatrix.getNormalMatrix(N.modelViewMatrix),Ee.onBeforeRender(F,he,pe,Ce,N,Oe),Ee.transparent===!0&&Ee.side===Gn&&Ee.forceSinglePass===!1?(Ee.side=Jn,Ee.needsUpdate=!0,F.renderBufferDirect(pe,he,Ce,Ee,N,Oe),Ee.side=ma,Ee.needsUpdate=!0,F.renderBufferDirect(pe,he,Ce,Ee,N,Oe),Ee.side=Gn):F.renderBufferDirect(pe,he,Ce,Ee,N,Oe),N.onAfterRender(F,he,pe,Ce,Ee,Oe)}function Xt(N,he,pe){he.isScene!==!0&&(he=ee);let Ce=k.get(N),Ee=C.state.lights,Oe=C.state.shadowsArray,Xe=Ee.state.version,Ke=ye.getParameters(N,Ee.state,Oe,he,pe),Qe=ye.getProgramCacheKey(Ke),$e=Ce.programs;Ce.environment=N.isMeshStandardMaterial||N.isMeshLambertMaterial||N.isMeshPhongMaterial?he.environment:null,Ce.fog=he.fog;let Mt=N.isMeshStandardMaterial||N.isMeshLambertMaterial&&!N.envMap||N.isMeshPhongMaterial&&!N.envMap;Ce.envMap=O.get(N.envMap||Ce.environment,Mt),Ce.envMapRotation=Ce.environment!==null&&N.envMap===null?he.environmentRotation:N.envMapRotation,$e===void 0&&(N.addEventListener("dispose",bt),$e=new Map,Ce.programs=$e);let St=$e.get(Qe);if(St!==void 0){if(Ce.currentProgram===St&&Ce.lightsStateVersion===Xe)return ys(N,Ke),St}else Ke.uniforms=ye.getUniforms(N),N.onBeforeCompile(Ke,F),St=ye.acquireProgram(Ke,Qe),$e.set(Qe,St),Ce.uniforms=Ke.uniforms;let rt=Ce.uniforms;return(N.isShaderMaterial||N.isRawShaderMaterial)&&N.clipping!==!0||(rt.clippingPlanes=Ue.uniform),ys(N,Ke),Ce.needsLights=function(Et){return Et.isMeshLambertMaterial||Et.isMeshToonMaterial||Et.isMeshPhongMaterial||Et.isMeshStandardMaterial||Et.isShadowMaterial||Et.isShaderMaterial&&Et.lights===!0}(N),Ce.lightsStateVersion=Xe,Ce.needsLights&&(rt.ambientLightColor.value=Ee.state.ambient,rt.lightProbe.value=Ee.state.probe,rt.directionalLights.value=Ee.state.directional,rt.directionalLightShadows.value=Ee.state.directionalShadow,rt.spotLights.value=Ee.state.spot,rt.spotLightShadows.value=Ee.state.spotShadow,rt.rectAreaLights.value=Ee.state.rectArea,rt.ltc_1.value=Ee.state.rectAreaLTC1,rt.ltc_2.value=Ee.state.rectAreaLTC2,rt.pointLights.value=Ee.state.point,rt.pointLightShadows.value=Ee.state.pointShadow,rt.hemisphereLights.value=Ee.state.hemi,rt.directionalShadowMatrix.value=Ee.state.directionalShadowMatrix,rt.spotLightMatrix.value=Ee.state.spotLightMatrix,rt.spotLightMap.value=Ee.state.spotLightMap,rt.pointShadowMatrix.value=Ee.state.pointShadowMatrix),Ce.currentProgram=St,Ce.uniformsList=null,St}function Jt(N){if(N.uniformsList===null){let he=N.currentProgram.getUniforms();N.uniformsList=ba.seqWithValue(he.seq,N.uniforms)}return N.uniformsList}function ys(N,he){let pe=k.get(N);pe.outputColorSpace=he.outputColorSpace,pe.batching=he.batching,pe.batchingColor=he.batchingColor,pe.instancing=he.instancing,pe.instancingColor=he.instancingColor,pe.instancingMorph=he.instancingMorph,pe.skinning=he.skinning,pe.morphTargets=he.morphTargets,pe.morphNormals=he.morphNormals,pe.morphColors=he.morphColors,pe.morphTargetsCount=he.morphTargetsCount,pe.numClippingPlanes=he.numClippingPlanes,pe.numIntersection=he.numClipIntersection,pe.vertexAlphas=he.vertexAlphas,pe.vertexTangents=he.vertexTangents,pe.toneMapping=he.toneMapping}mn.setAnimationLoop(function(N){Gt&&Gt(N)}),typeof self<"u"&&mn.setContext(self),this.setAnimationLoop=function(N){Gt=N,Te.setAnimationLoop(N),N===null?mn.stop():mn.start()},Te.addEventListener("sessionstart",ht),Te.addEventListener("sessionend",$t),this.render=function(N,he){if(he!==void 0&&he.isCamera!==!0)return void ut("WebGLRenderer.render: camera is not an instance of THREE.Camera.");if(ie===!0)return;let pe=Te.enabled===!0&&Te.isPresenting===!0,Ce=q!==null&&(se===null||pe)&&q.begin(F,se);if(N.matrixWorldAutoUpdate===!0&&N.updateMatrixWorld(),he.parent===null&&he.matrixWorldAutoUpdate===!0&&he.updateMatrixWorld(),Te.enabled!==!0||Te.isPresenting!==!0||q!==null&&q.isCompositing()!==!1||(Te.cameraAutoUpdate===!0&&Te.updateCamera(he),he=Te.getCamera()),N.isScene===!0&&N.onBeforeRender(F,N,he,se),C=Ye.get(N,H.length),C.init(he),H.push(C),R.multiplyMatrices(he.projectionMatrix,he.matrixWorldInverse),D.setFromProjectionMatrix(R,gr,he.reversedDepth),Y=this.localClippingEnabled,$=Ue.init(this.clippingPlanes,Y),w=Ie.get(N,P.length),w.init(),P.push(w),Te.enabled===!0&&Te.isPresenting===!0){let Oe=F.xr.getDepthSensingMesh();Oe!==null&&rn(Oe,he,-1/0,F.sortObjects)}rn(N,he,0,F.sortObjects),w.finish(),F.sortObjects===!0&&w.sort(Pe,De),xe=Te.enabled===!1||Te.isPresenting===!1||Te.hasDepthSensing()===!1,xe&&lt.addToRenderList(w,N),this.info.render.frame++,$===!0&&Ue.beginShadows();let Ee=C.state.shadowsArray;if(it.render(Ee,N,he),$===!0&&Ue.endShadows(),this.info.autoReset===!0&&this.info.reset(),(Ce&&q.hasRenderPass())===!1){let Oe=w.opaque,Xe=w.transmissive;if(C.setupLights(),he.isArrayCamera){let Ke=he.cameras;if(Xe.length>0)for(let Qe=0,$e=Ke.length;Qe<$e;Qe++)yi(Oe,Xe,N,Ke[Qe]);xe&&lt.render(N);for(let Qe=0,$e=Ke.length;Qe<$e;Qe++){let Mt=Ke[Qe];gn(w,N,Mt,Mt.viewport)}}else Xe.length>0&&yi(Oe,Xe,N,he),xe&&lt.render(N),gn(w,N,he)}se!==null&&ae===0&&(V.updateMultisampleRenderTarget(se),V.updateRenderTargetMipmap(se)),Ce&&q.end(F),N.isScene===!0&&N.onAfterRender(F,N,he),le.resetDefaultState(),re=-1,ce=null,H.pop(),H.length>0?(C=H[H.length-1],$===!0&&Ue.setGlobalState(F.clippingPlanes,C.state.camera)):C=null,P.pop(),w=P.length>0?P[P.length-1]:null},this.getActiveCubeFace=function(){return oe},this.getActiveMipmapLevel=function(){return ae},this.getRenderTarget=function(){return se},this.setRenderTargetTextures=function(N,he,pe){let Ce=k.get(N);Ce.__autoAllocateDepthBuffer=N.resolveDepthBuffer===!1,Ce.__autoAllocateDepthBuffer===!1&&(Ce.__useRenderToTexture=!1),k.get(N.texture).__webglTexture=he,k.get(N.depthTexture).__webglTexture=Ce.__autoAllocateDepthBuffer?void 0:pe,Ce.__hasExternalTextures=!0},this.setRenderTargetFramebuffer=function(N,he){let pe=k.get(N);pe.__webglFramebuffer=he,pe.__useDefaultFramebuffer=he===void 0};let Gr=W.createFramebuffer();this.setRenderTarget=function(N,he=0,pe=0){se=N,oe=he,ae=pe;let Ce=null,Ee=!1,Oe=!1;if(N){let Xe=k.get(N);if(Xe.__useDefaultFramebuffer!==void 0)return X.bindFramebuffer(W.FRAMEBUFFER,Xe.__webglFramebuffer),ge.copy(N.viewport),Q.copy(N.scissor),de=N.scissorTest,X.viewport(ge),X.scissor(Q),X.setScissorTest(de),void(re=-1);if(Xe.__webglFramebuffer===void 0)V.setupRenderTarget(N);else if(Xe.__hasExternalTextures)V.rebindTextures(N,k.get(N.texture).__webglTexture,k.get(N.depthTexture).__webglTexture);else if(N.depthBuffer){let $e=N.depthTexture;if(Xe.__boundDepthTexture!==$e){if($e!==null&&k.has($e)&&(N.width!==$e.image.width||N.height!==$e.image.height))throw new Error("WebGLRenderTarget: Attached DepthTexture is initialized to the incorrect size.");V.setupDepthRenderbuffer(N)}}let Ke=N.texture;(Ke.isData3DTexture||Ke.isDataArrayTexture||Ke.isCompressedArrayTexture)&&(Oe=!0);let Qe=k.get(N).__webglFramebuffer;N.isWebGLCubeRenderTarget?(Ce=Array.isArray(Qe[he])?Qe[he][pe]:Qe[he],Ee=!0):Ce=N.samples>0&&V.useMultisampledRTT(N)===!1?k.get(N).__webglMultisampledFramebuffer:Array.isArray(Qe)?Qe[pe]:Qe,ge.copy(N.viewport),Q.copy(N.scissor),de=N.scissorTest}else ge.copy(qe).multiplyScalar(Se).floor(),Q.copy(Ze).multiplyScalar(Se).floor(),de=U;if(pe!==0&&(Ce=Gr),X.bindFramebuffer(W.FRAMEBUFFER,Ce)&&X.drawBuffers(N,Ce),X.viewport(ge),X.scissor(Q),X.setScissorTest(de),Ee){let Xe=k.get(N.texture);W.framebufferTexture2D(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_CUBE_MAP_POSITIVE_X+he,Xe.__webglTexture,pe)}else if(Oe){let Xe=he;for(let Ke=0;Ke<N.textures.length;Ke++){let Qe=k.get(N.textures[Ke]);W.framebufferTextureLayer(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0+Ke,Qe.__webglTexture,pe,Xe)}}else if(N!==null&&pe!==0){let Xe=k.get(N.texture);W.framebufferTexture2D(W.FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,Xe.__webglTexture,pe)}re=-1},this.readRenderTargetPixels=function(N,he,pe,Ce,Ee,Oe,Xe,Ke=0){if(!N||!N.isWebGLRenderTarget)return void ut("WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let Qe=k.get(N).__webglFramebuffer;if(N.isWebGLCubeRenderTarget&&Xe!==void 0&&(Qe=Qe[Xe]),Qe){X.bindFramebuffer(W.FRAMEBUFFER,Qe);try{let $e=N.textures[Ke],Mt=$e.format,St=$e.type;if(N.textures.length>1&&W.readBuffer(W.COLOR_ATTACHMENT0+Ke),!A.textureFormatReadable(Mt))return void ut("WebGLRenderer.readRenderTargetPixels: renderTarget is not in RGBA or implementation defined format.");if(!A.textureTypeReadable(St))return void ut("WebGLRenderer.readRenderTargetPixels: renderTarget is not in UnsignedByteType or implementation defined type.");he>=0&&he<=N.width-Ce&&pe>=0&&pe<=N.height-Ee&&W.readPixels(he,pe,Ce,Ee,Fe.convert(Mt),Fe.convert(St),Oe)}finally{let $e=se!==null?k.get(se).__webglFramebuffer:null;X.bindFramebuffer(W.FRAMEBUFFER,$e)}}},this.readRenderTargetPixelsAsync=async function(N,he,pe,Ce,Ee,Oe,Xe,Ke=0){if(!N||!N.isWebGLRenderTarget)throw new Error("THREE.WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let Qe=k.get(N).__webglFramebuffer;if(N.isWebGLCubeRenderTarget&&Xe!==void 0&&(Qe=Qe[Xe]),Qe){if(he>=0&&he<=N.width-Ce&&pe>=0&&pe<=N.height-Ee){X.bindFramebuffer(W.FRAMEBUFFER,Qe);let $e=N.textures[Ke],Mt=$e.format,St=$e.type;if(N.textures.length>1&&W.readBuffer(W.COLOR_ATTACHMENT0+Ke),!A.textureFormatReadable(Mt))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in RGBA or implementation defined format.");if(!A.textureTypeReadable(St))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in UnsignedByteType or implementation defined type.");let rt=W.createBuffer();W.bindBuffer(W.PIXEL_PACK_BUFFER,rt),W.bufferData(W.PIXEL_PACK_BUFFER,Oe.byteLength,W.STREAM_READ),W.readPixels(he,pe,Ce,Ee,Fe.convert(Mt),Fe.convert(St),0);let Et=se!==null?k.get(se).__webglFramebuffer:null;X.bindFramebuffer(W.FRAMEBUFFER,Et);let Lt=W.fenceSync(W.SYNC_GPU_COMMANDS_COMPLETE,0);return W.flush(),await em(W,Lt,4),W.bindBuffer(W.PIXEL_PACK_BUFFER,rt),W.getBufferSubData(W.PIXEL_PACK_BUFFER,0,Oe),W.deleteBuffer(rt),W.deleteSync(Lt),Oe}throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: requested read bounds are out of range.")}},this.copyFramebufferToTexture=function(N,he=null,pe=0){let Ce=Math.pow(2,-pe),Ee=Math.floor(N.image.width*Ce),Oe=Math.floor(N.image.height*Ce),Xe=he!==null?he.x:0,Ke=he!==null?he.y:0;V.setTexture2D(N,0),W.copyTexSubImage2D(W.TEXTURE_2D,pe,0,0,Xe,Ke,Ee,Oe),X.unbindTexture()};let Yi=W.createFramebuffer(),Zi=W.createFramebuffer();this.copyTextureToTexture=function(N,he,pe=null,Ce=null,Ee=0,Oe=0){let Xe,Ke,Qe,$e,Mt,St,rt,Et,Lt,Vt=N.isCompressedTexture?N.mipmaps[Oe]:N.image;if(pe!==null)Xe=pe.max.x-pe.min.x,Ke=pe.max.y-pe.min.y,Qe=pe.isBox3?pe.max.z-pe.min.z:1,$e=pe.min.x,Mt=pe.min.y,St=pe.isBox3?pe.min.z:0;else{let Wn=Math.pow(2,-Ee);Xe=Math.floor(Vt.width*Wn),Ke=Math.floor(Vt.height*Wn),Qe=N.isDataArrayTexture?Vt.depth:N.isData3DTexture?Math.floor(Vt.depth*Wn):1,$e=0,Mt=0,St=0}Ce!==null?(rt=Ce.x,Et=Ce.y,Lt=Ce.z):(rt=0,Et=0,Lt=0);let zt=Fe.convert(he.format),ft=Fe.convert(he.type),Wt;he.isData3DTexture?(V.setTexture3D(he,0),Wt=W.TEXTURE_3D):he.isDataArrayTexture||he.isCompressedArrayTexture?(V.setTexture2DArray(he,0),Wt=W.TEXTURE_2D_ARRAY):(V.setTexture2D(he,0),Wt=W.TEXTURE_2D),W.pixelStorei(W.UNPACK_FLIP_Y_WEBGL,he.flipY),W.pixelStorei(W.UNPACK_PREMULTIPLY_ALPHA_WEBGL,he.premultiplyAlpha),W.pixelStorei(W.UNPACK_ALIGNMENT,he.unpackAlignment);let qt=W.getParameter(W.UNPACK_ROW_LENGTH),dt=W.getParameter(W.UNPACK_IMAGE_HEIGHT),nt=W.getParameter(W.UNPACK_SKIP_PIXELS),sn=W.getParameter(W.UNPACK_SKIP_ROWS),Ji=W.getParameter(W.UNPACK_SKIP_IMAGES);W.pixelStorei(W.UNPACK_ROW_LENGTH,Vt.width),W.pixelStorei(W.UNPACK_IMAGE_HEIGHT,Vt.height),W.pixelStorei(W.UNPACK_SKIP_PIXELS,$e),W.pixelStorei(W.UNPACK_SKIP_ROWS,Mt),W.pixelStorei(W.UNPACK_SKIP_IMAGES,St);let Ms=N.isDataArrayTexture||N.isData3DTexture,Vr=he.isDataArrayTexture||he.isData3DTexture;if(N.isDepthTexture){let Wn=k.get(N),ai=k.get(he),jn=k.get(Wn.__renderTarget),wn=k.get(ai.__renderTarget);X.bindFramebuffer(W.READ_FRAMEBUFFER,jn.__webglFramebuffer),X.bindFramebuffer(W.DRAW_FRAMEBUFFER,wn.__webglFramebuffer);for(let Mi=0;Mi<Qe;Mi++)Ms&&(W.framebufferTextureLayer(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,k.get(N).__webglTexture,Ee,St+Mi),W.framebufferTextureLayer(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,k.get(he).__webglTexture,Oe,Lt+Mi)),W.blitFramebuffer($e,Mt,Xe,Ke,rt,Et,Xe,Ke,W.DEPTH_BUFFER_BIT,W.NEAREST);X.bindFramebuffer(W.READ_FRAMEBUFFER,null),X.bindFramebuffer(W.DRAW_FRAMEBUFFER,null)}else if(Ee!==0||N.isRenderTargetTexture||k.has(N)){let Wn=k.get(N),ai=k.get(he);X.bindFramebuffer(W.READ_FRAMEBUFFER,Yi),X.bindFramebuffer(W.DRAW_FRAMEBUFFER,Zi);for(let jn=0;jn<Qe;jn++)Ms?W.framebufferTextureLayer(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,Wn.__webglTexture,Ee,St+jn):W.framebufferTexture2D(W.READ_FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,Wn.__webglTexture,Ee),Vr?W.framebufferTextureLayer(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,ai.__webglTexture,Oe,Lt+jn):W.framebufferTexture2D(W.DRAW_FRAMEBUFFER,W.COLOR_ATTACHMENT0,W.TEXTURE_2D,ai.__webglTexture,Oe),Ee!==0?W.blitFramebuffer($e,Mt,Xe,Ke,rt,Et,Xe,Ke,W.COLOR_BUFFER_BIT,W.NEAREST):Vr?W.copyTexSubImage3D(Wt,Oe,rt,Et,Lt+jn,$e,Mt,Xe,Ke):W.copyTexSubImage2D(Wt,Oe,rt,Et,$e,Mt,Xe,Ke);X.bindFramebuffer(W.READ_FRAMEBUFFER,null),X.bindFramebuffer(W.DRAW_FRAMEBUFFER,null)}else Vr?N.isDataTexture||N.isData3DTexture?W.texSubImage3D(Wt,Oe,rt,Et,Lt,Xe,Ke,Qe,zt,ft,Vt.data):he.isCompressedArrayTexture?W.compressedTexSubImage3D(Wt,Oe,rt,Et,Lt,Xe,Ke,Qe,zt,Vt.data):W.texSubImage3D(Wt,Oe,rt,Et,Lt,Xe,Ke,Qe,zt,ft,Vt):N.isDataTexture?W.texSubImage2D(W.TEXTURE_2D,Oe,rt,Et,Xe,Ke,zt,ft,Vt.data):N.isCompressedTexture?W.compressedTexSubImage2D(W.TEXTURE_2D,Oe,rt,Et,Vt.width,Vt.height,zt,Vt.data):W.texSubImage2D(W.TEXTURE_2D,Oe,rt,Et,Xe,Ke,zt,ft,Vt);W.pixelStorei(W.UNPACK_ROW_LENGTH,qt),W.pixelStorei(W.UNPACK_IMAGE_HEIGHT,dt),W.pixelStorei(W.UNPACK_SKIP_PIXELS,nt),W.pixelStorei(W.UNPACK_SKIP_ROWS,sn),W.pixelStorei(W.UNPACK_SKIP_IMAGES,Ji),Oe===0&&he.generateMipmaps&&W.generateMipmap(Wt),X.unbindTexture()},this.initRenderTarget=function(N){k.get(N).__webglFramebuffer===void 0&&V.setupRenderTarget(N)},this.initTexture=function(N){N.isCubeTexture?V.setTextureCube(N,0):N.isData3DTexture?V.setTexture3D(N,0):N.isDataArrayTexture||N.isCompressedArrayTexture?V.setTexture2DArray(N,0):V.setTexture2D(N,0),X.unbindTexture()},this.resetState=function(){oe=0,ae=0,se=null,X.reset(),le.reset()},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}get coordinateSystem(){return gr}get outputColorSpace(){return this._outputColorSpace}set outputColorSpace(e){this._outputColorSpace=e;let t=this.getContext();t.drawingBufferColorSpace=Rt._getDrawingBufferColorSpace(e),t.unpackColorSpace=Rt._getUnpackColorSpace()}};var Nm={type:"change"},Hd={type:"start"},Fm={type:"end"},ih=new Vi,Om=new yn,F1=Math.cos(70*at.DEG2RAD),pn=new L,Kn=2*Math.PI,Bt={NONE:-1,ROTATE:0,DOLLY:1,PAN:2,TOUCH_ROTATE:3,TOUCH_PAN:4,TOUCH_DOLLY_PAN:5,TOUCH_DOLLY_ROTATE:6},kd=1e-6,rh=class extends Lo{constructor(e,t=null){super(e,t),this.state=Bt.NONE,this.target=new L,this.cursor=new L,this.minDistance=0,this.maxDistance=1/0,this.minZoom=0,this.maxZoom=1/0,this.minTargetRadius=0,this.maxTargetRadius=1/0,this.minPolarAngle=0,this.maxPolarAngle=Math.PI,this.minAzimuthAngle=-1/0,this.maxAzimuthAngle=1/0,this.enableDamping=!1,this.dampingFactor=.05,this.enableZoom=!0,this.zoomSpeed=1,this.enableRotate=!0,this.rotateSpeed=1,this.keyRotateSpeed=1,this.enablePan=!0,this.panSpeed=1,this.screenSpacePanning=!0,this.keyPanSpeed=7,this.zoomToCursor=!1,this.autoRotate=!1,this.autoRotateSpeed=2,this.keys={LEFT:"ArrowLeft",UP:"ArrowUp",RIGHT:"ArrowRight",BOTTOM:"ArrowDown"},this.mouseButtons={LEFT:Fr.ROTATE,MIDDLE:Fr.DOLLY,RIGHT:Fr.PAN},this.touches={ONE:Br.ROTATE,TWO:Br.DOLLY_PAN},this.target0=this.target.clone(),this.position0=this.object.position.clone(),this.zoom0=this.object.zoom,this._cursorStyle="auto",this._domElementKeyEvents=null,this._lastPosition=new L,this._lastQuaternion=new Kt,this._lastTargetPosition=new L,this._quat=new Kt().setFromUnitVectors(e.up,new L(0,1,0)),this._quatInverse=this._quat.clone().invert(),this._spherical=new pa,this._sphericalDelta=new pa,this._scale=1,this._panOffset=new L,this._rotateStart=new Re,this._rotateEnd=new Re,this._rotateDelta=new Re,this._panStart=new Re,this._panEnd=new Re,this._panDelta=new Re,this._dollyStart=new Re,this._dollyEnd=new Re,this._dollyDelta=new Re,this._dollyDirection=new L,this._mouse=new Re,this._performCursorZoom=!1,this._pointers=[],this._pointerPositions={},this._controlActive=!1,this._onPointerMove=z1.bind(this),this._onPointerDown=B1.bind(this),this._onPointerUp=k1.bind(this),this._onContextMenu=q1.bind(this),this._onMouseWheel=V1.bind(this),this._onKeyDown=W1.bind(this),this._onTouchStart=j1.bind(this),this._onTouchMove=X1.bind(this),this._onMouseDown=H1.bind(this),this._onMouseMove=G1.bind(this),this._interceptControlDown=Y1.bind(this),this._interceptControlUp=Z1.bind(this),this.domElement!==null&&this.connect(this.domElement),this.update()}set cursorStyle(e){this._cursorStyle=e,e==="grab"?this.domElement.style.cursor="grab":this.domElement.style.cursor="auto"}get cursorStyle(){return this._cursorStyle}connect(e){super.connect(e),this.domElement.addEventListener("pointerdown",this._onPointerDown),this.domElement.addEventListener("pointercancel",this._onPointerUp),this.domElement.addEventListener("contextmenu",this._onContextMenu),this.domElement.addEventListener("wheel",this._onMouseWheel,{passive:!1}),this.domElement.getRootNode().addEventListener("keydown",this._interceptControlDown,{passive:!0,capture:!0}),this.domElement.style.touchAction="none"}disconnect(){this.domElement.removeEventListener("pointerdown",this._onPointerDown),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.domElement.removeEventListener("pointercancel",this._onPointerUp),this.domElement.removeEventListener("wheel",this._onMouseWheel),this.domElement.removeEventListener("contextmenu",this._onContextMenu),this.stopListenToKeyEvents(),this.domElement.getRootNode().removeEventListener("keydown",this._interceptControlDown,{capture:!0}),this.domElement.style.touchAction="auto"}dispose(){this.disconnect()}getPolarAngle(){return this._spherical.phi}getAzimuthalAngle(){return this._spherical.theta}getDistance(){return this.object.position.distanceTo(this.target)}listenToKeyEvents(e){e.addEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=e}stopListenToKeyEvents(){this._domElementKeyEvents!==null&&(this._domElementKeyEvents.removeEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=null)}saveState(){this.target0.copy(this.target),this.position0.copy(this.object.position),this.zoom0=this.object.zoom}reset(){this.target.copy(this.target0),this.object.position.copy(this.position0),this.object.zoom=this.zoom0,this.object.updateProjectionMatrix(),this.dispatchEvent(Nm),this.update(),this.state=Bt.NONE}pan(e,t){this._pan(e,t),this.update()}dollyIn(e){this._dollyIn(e),this.update()}dollyOut(e){this._dollyOut(e),this.update()}rotateLeft(e){this._rotateLeft(e),this.update()}rotateUp(e){this._rotateUp(e),this.update()}update(e=null){let t=this.object.position;pn.copy(t).sub(this.target),pn.applyQuaternion(this._quat),this._spherical.setFromVector3(pn),this.autoRotate&&this.state===Bt.NONE&&this._rotateLeft(this._getAutoRotationAngle(e)),this.enableDamping?(this._spherical.theta+=this._sphericalDelta.theta*this.dampingFactor,this._spherical.phi+=this._sphericalDelta.phi*this.dampingFactor):(this._spherical.theta+=this._sphericalDelta.theta,this._spherical.phi+=this._sphericalDelta.phi);let n=this.minAzimuthAngle,i=this.maxAzimuthAngle;isFinite(n)&&isFinite(i)&&(n<-Math.PI?n+=Kn:n>Math.PI&&(n-=Kn),i<-Math.PI?i+=Kn:i>Math.PI&&(i-=Kn),n<=i?this._spherical.theta=Math.max(n,Math.min(i,this._spherical.theta)):this._spherical.theta=this._spherical.theta>(n+i)/2?Math.max(n,this._spherical.theta):Math.min(i,this._spherical.theta)),this._spherical.phi=Math.max(this.minPolarAngle,Math.min(this.maxPolarAngle,this._spherical.phi)),this._spherical.makeSafe(),this.enableDamping===!0?this.target.addScaledVector(this._panOffset,this.dampingFactor):this.target.add(this._panOffset),this.target.sub(this.cursor),this.target.clampLength(this.minTargetRadius,this.maxTargetRadius),this.target.add(this.cursor);let s=!1;if(this.zoomToCursor&&this._performCursorZoom||this.object.isOrthographicCamera)this._spherical.radius=this._clampDistance(this._spherical.radius);else{let a=this._spherical.radius;this._spherical.radius=this._clampDistance(this._spherical.radius*this._scale),s=a!=this._spherical.radius}if(pn.setFromSpherical(this._spherical),pn.applyQuaternion(this._quatInverse),t.copy(this.target).add(pn),this.object.lookAt(this.target),this.enableDamping===!0?(this._sphericalDelta.theta*=1-this.dampingFactor,this._sphericalDelta.phi*=1-this.dampingFactor,this._panOffset.multiplyScalar(1-this.dampingFactor)):(this._sphericalDelta.set(0,0,0),this._panOffset.set(0,0,0)),this.zoomToCursor&&this._performCursorZoom){let a=null;if(this.object.isPerspectiveCamera){let o=pn.length();a=this._clampDistance(o*this._scale);let c=o-a;this.object.position.addScaledVector(this._dollyDirection,c),this.object.updateMatrixWorld(),s=!!c}else if(this.object.isOrthographicCamera){let o=new L(this._mouse.x,this._mouse.y,0);o.unproject(this.object);let c=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),this.object.updateProjectionMatrix(),s=c!==this.object.zoom;let l=new L(this._mouse.x,this._mouse.y,0);l.unproject(this.object),this.object.position.sub(l).add(o),this.object.updateMatrixWorld(),a=pn.length()}else console.warn("WARNING: OrbitControls.js encountered an unknown camera type - zoom to cursor disabled."),this.zoomToCursor=!1;a!==null&&(this.screenSpacePanning?this.target.set(0,0,-1).transformDirection(this.object.matrix).multiplyScalar(a).add(this.object.position):(ih.origin.copy(this.object.position),ih.direction.set(0,0,-1).transformDirection(this.object.matrix),Math.abs(this.object.up.dot(ih.direction))<F1?this.object.lookAt(this.target):(Om.setFromNormalAndCoplanarPoint(this.object.up,this.target),ih.intersectPlane(Om,this.target))))}else if(this.object.isOrthographicCamera){let a=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),a!==this.object.zoom&&(this.object.updateProjectionMatrix(),s=!0)}return this._scale=1,this._performCursorZoom=!1,s||this._lastPosition.distanceToSquared(this.object.position)>kd||8*(1-this._lastQuaternion.dot(this.object.quaternion))>kd||this._lastTargetPosition.distanceToSquared(this.target)>kd?(this.dispatchEvent(Nm),this._lastPosition.copy(this.object.position),this._lastQuaternion.copy(this.object.quaternion),this._lastTargetPosition.copy(this.target),!0):!1}_getAutoRotationAngle(e){return e!==null?Kn/60*this.autoRotateSpeed*e:Kn/60/60*this.autoRotateSpeed}_getZoomScale(e){let t=Math.abs(e*.01);return Math.pow(.95,this.zoomSpeed*t)}_rotateLeft(e){this._sphericalDelta.theta-=e}_rotateUp(e){this._sphericalDelta.phi-=e}_panLeft(e,t){pn.setFromMatrixColumn(t,0),pn.multiplyScalar(-e),this._panOffset.add(pn)}_panUp(e,t){this.screenSpacePanning===!0?pn.setFromMatrixColumn(t,1):(pn.setFromMatrixColumn(t,0),pn.crossVectors(this.object.up,pn)),pn.multiplyScalar(e),this._panOffset.add(pn)}_pan(e,t){let n=this.domElement;if(this.object.isPerspectiveCamera){let i=this.object.position;pn.copy(i).sub(this.target);let s=pn.length();s*=Math.tan(this.object.fov/2*Math.PI/180),this._panLeft(2*e*s/n.clientHeight,this.object.matrix),this._panUp(2*t*s/n.clientHeight,this.object.matrix)}else this.object.isOrthographicCamera?(this._panLeft(e*(this.object.right-this.object.left)/this.object.zoom/n.clientWidth,this.object.matrix),this._panUp(t*(this.object.top-this.object.bottom)/this.object.zoom/n.clientHeight,this.object.matrix)):(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - pan disabled."),this.enablePan=!1)}_dollyOut(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale/=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_dollyIn(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale*=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_updateZoomParameters(e,t){if(!this.zoomToCursor)return;this._performCursorZoom=!0;let n=this.domElement.getBoundingClientRect(),i=e-n.left,s=t-n.top,a=n.width,o=n.height;this._mouse.x=i/a*2-1,this._mouse.y=-(s/o)*2+1,this._dollyDirection.set(this._mouse.x,this._mouse.y,1).unproject(this.object).sub(this.object.position).normalize()}_clampDistance(e){return Math.max(this.minDistance,Math.min(this.maxDistance,e))}_handleMouseDownRotate(e){this._rotateStart.set(e.clientX,e.clientY)}_handleMouseDownDolly(e){this._updateZoomParameters(e.clientX,e.clientX),this._dollyStart.set(e.clientX,e.clientY)}_handleMouseDownPan(e){this._panStart.set(e.clientX,e.clientY)}_handleMouseMoveRotate(e){this._rotateEnd.set(e.clientX,e.clientY),this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(Kn*this._rotateDelta.x/t.clientHeight),this._rotateUp(Kn*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd),this.update()}_handleMouseMoveDolly(e){this._dollyEnd.set(e.clientX,e.clientY),this._dollyDelta.subVectors(this._dollyEnd,this._dollyStart),this._dollyDelta.y>0?this._dollyOut(this._getZoomScale(this._dollyDelta.y)):this._dollyDelta.y<0&&this._dollyIn(this._getZoomScale(this._dollyDelta.y)),this._dollyStart.copy(this._dollyEnd),this.update()}_handleMouseMovePan(e){this._panEnd.set(e.clientX,e.clientY),this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd),this.update()}_handleMouseWheel(e){this._updateZoomParameters(e.clientX,e.clientY),e.deltaY<0?this._dollyIn(this._getZoomScale(e.deltaY)):e.deltaY>0&&this._dollyOut(this._getZoomScale(e.deltaY)),this.update()}_handleKeyDown(e){let t=!1;switch(e.code){case this.keys.UP:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(Kn*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,this.keyPanSpeed),t=!0;break;case this.keys.BOTTOM:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(-Kn*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,-this.keyPanSpeed),t=!0;break;case this.keys.LEFT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(Kn*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(this.keyPanSpeed,0),t=!0;break;case this.keys.RIGHT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(-Kn*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(-this.keyPanSpeed,0),t=!0;break}t&&(e.preventDefault(),this.update())}_handleTouchStartRotate(e){if(this._pointers.length===1)this._rotateStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._rotateStart.set(n,i)}}_handleTouchStartPan(e){if(this._pointers.length===1)this._panStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panStart.set(n,i)}}_handleTouchStartDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyStart.set(0,s)}_handleTouchStartDollyPan(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enablePan&&this._handleTouchStartPan(e)}_handleTouchStartDollyRotate(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enableRotate&&this._handleTouchStartRotate(e)}_handleTouchMoveRotate(e){if(this._pointers.length==1)this._rotateEnd.set(e.pageX,e.pageY);else{let n=this._getSecondPointerPosition(e),i=.5*(e.pageX+n.x),s=.5*(e.pageY+n.y);this._rotateEnd.set(i,s)}this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(Kn*this._rotateDelta.x/t.clientHeight),this._rotateUp(Kn*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd)}_handleTouchMovePan(e){if(this._pointers.length===1)this._panEnd.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panEnd.set(n,i)}this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd)}_handleTouchMoveDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyEnd.set(0,s),this._dollyDelta.set(0,Math.pow(this._dollyEnd.y/this._dollyStart.y,this.zoomSpeed)),this._dollyOut(this._dollyDelta.y),this._dollyStart.copy(this._dollyEnd);let a=(e.pageX+t.x)*.5,o=(e.pageY+t.y)*.5;this._updateZoomParameters(a,o)}_handleTouchMoveDollyPan(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enablePan&&this._handleTouchMovePan(e)}_handleTouchMoveDollyRotate(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enableRotate&&this._handleTouchMoveRotate(e)}_addPointer(e){this._pointers.push(e.pointerId)}_removePointer(e){delete this._pointerPositions[e.pointerId];for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId){this._pointers.splice(t,1);return}}_isTrackingPointer(e){for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId)return!0;return!1}_trackPointer(e){let t=this._pointerPositions[e.pointerId];t===void 0&&(t=new Re,this._pointerPositions[e.pointerId]=t),t.set(e.pageX,e.pageY)}_getSecondPointerPosition(e){let t=e.pointerId===this._pointers[0]?this._pointers[1]:this._pointers[0];return this._pointerPositions[t]}_customWheelEvent(e){let t=e.deltaMode,n={clientX:e.clientX,clientY:e.clientY,deltaY:e.deltaY};switch(t){case 1:n.deltaY*=16;break;case 2:n.deltaY*=100;break}return e.ctrlKey&&!this._controlActive&&(n.deltaY*=10),n}};function B1(r){this.enabled!==!1&&(this._pointers.length===0&&(this.domElement.setPointerCapture(r.pointerId),this.domElement.ownerDocument.addEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.addEventListener("pointerup",this._onPointerUp)),!this._isTrackingPointer(r)&&(this._addPointer(r),r.pointerType==="touch"?this._onTouchStart(r):this._onMouseDown(r),this._cursorStyle==="grab"&&(this.domElement.style.cursor="grabbing")))}function z1(r){this.enabled!==!1&&(r.pointerType==="touch"?this._onTouchMove(r):this._onMouseMove(r))}function k1(r){switch(this._removePointer(r),this._pointers.length){case 0:this.domElement.releasePointerCapture(r.pointerId),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.dispatchEvent(Fm),this.state=Bt.NONE,this._cursorStyle==="grab"&&(this.domElement.style.cursor="grab");break;case 1:let e=this._pointers[0],t=this._pointerPositions[e];this._onTouchStart({pointerId:e,pageX:t.x,pageY:t.y});break}}function H1(r){let e;switch(r.button){case 0:e=this.mouseButtons.LEFT;break;case 1:e=this.mouseButtons.MIDDLE;break;case 2:e=this.mouseButtons.RIGHT;break;default:e=-1}switch(e){case Fr.DOLLY:if(this.enableZoom===!1)return;this._handleMouseDownDolly(r),this.state=Bt.DOLLY;break;case Fr.ROTATE:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=Bt.PAN}else{if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=Bt.ROTATE}break;case Fr.PAN:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=Bt.ROTATE}else{if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=Bt.PAN}break;default:this.state=Bt.NONE}this.state!==Bt.NONE&&this.dispatchEvent(Hd)}function G1(r){switch(this.state){case Bt.ROTATE:if(this.enableRotate===!1)return;this._handleMouseMoveRotate(r);break;case Bt.DOLLY:if(this.enableZoom===!1)return;this._handleMouseMoveDolly(r);break;case Bt.PAN:if(this.enablePan===!1)return;this._handleMouseMovePan(r);break}}function V1(r){this.enabled===!1||this.enableZoom===!1||this.state!==Bt.NONE||(r.preventDefault(),this.dispatchEvent(Hd),this._handleMouseWheel(this._customWheelEvent(r)),this.dispatchEvent(Fm))}function W1(r){this.enabled!==!1&&this._handleKeyDown(r)}function j1(r){switch(this._trackPointer(r),this._pointers.length){case 1:switch(this.touches.ONE){case Br.ROTATE:if(this.enableRotate===!1)return;this._handleTouchStartRotate(r),this.state=Bt.TOUCH_ROTATE;break;case Br.PAN:if(this.enablePan===!1)return;this._handleTouchStartPan(r),this.state=Bt.TOUCH_PAN;break;default:this.state=Bt.NONE}break;case 2:switch(this.touches.TWO){case Br.DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchStartDollyPan(r),this.state=Bt.TOUCH_DOLLY_PAN;break;case Br.DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchStartDollyRotate(r),this.state=Bt.TOUCH_DOLLY_ROTATE;break;default:this.state=Bt.NONE}break;default:this.state=Bt.NONE}this.state!==Bt.NONE&&this.dispatchEvent(Hd)}function X1(r){switch(this._trackPointer(r),this.state){case Bt.TOUCH_ROTATE:if(this.enableRotate===!1)return;this._handleTouchMoveRotate(r),this.update();break;case Bt.TOUCH_PAN:if(this.enablePan===!1)return;this._handleTouchMovePan(r),this.update();break;case Bt.TOUCH_DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchMoveDollyPan(r),this.update();break;case Bt.TOUCH_DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchMoveDollyRotate(r),this.update();break;default:this.state=Bt.NONE}}function q1(r){this.enabled!==!1&&r.preventDefault()}function Y1(r){r.key==="Control"&&(this._controlActive=!0,this.domElement.getRootNode().addEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}function Z1(r){r.key==="Control"&&(this._controlActive=!1,this.domElement.getRootNode().removeEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}var kr=at.clamp,sh=(r,e,t)=>at.smoothstep(t,r,e),Bm=(r,e,t=.35,n=.6)=>sh(0,t,r)*(1-sh(e-n,e,r));function zm(r,e){let t=new En(1,1,1),n=[],i=[],s=(te,A,X)=>new Ge(te).lerp(new Ge(A),X),a=te=>{let A=new Tn({color:te,roughness:.86});return n.push(A),A},o=a(e.skin),c=a(s(e.skin,"#d97778",.28)),l=a(e.hair),d=a(s(e.hair,"#e6c49a",.17)),p=a(e.top),_=a(s(e.top,"#263941",.2)),v=a(e.bottom),y=a(s(e.bottom,"#e9dfcf",.14)),x=a("#30323b"),h=a("#302a30"),f=a("#fff9e9");function g(te,A,X,I){let k=new At(t,I);return k.position.set(...A),k.scale.set(...X),k.castShadow=!0,k.receiveShadow=!0,k.userData.station="resident",te.add(k),i.push(k),k}function S(te,A,X){let I=new en;return I.name=A,I.position.set(...X),te.add(I),I}let w=S(r,"hips",[0,.76,0]);g(w,[0,.065,0],[.4,.19,.28],v);let C=S(w,"chest",[0,.12,0]);g(C,[0,.22,0],[.44,.43,.3],p),g(C,[0,.4,-.005],[.39,.1,.28],p),g(C,[0,.025,.002],[.46,.07,.32],_),g(C,[0,.45,.018],[.19,.08,.21],f),g(C,[0,.49,0],[.15,.1,.17],o),g(C,[.115,.255,.157],[.11,.1,.018],_),g(C,[.115,.3,.171],[.12,.022,.025],f);let P=S(C,"head",[0,.58,0]);g(P,[0,.11,0],[.55,.5,.46],o),g(P,[0,.105,.015],[.61,.36,.46],o),g(P,[0,-.15,.015],[.43,.075,.4],o),g(P,[0,.375,-.025],[.62,.1,.51],l),g(P,[-.025,.443,-.04],[.46,.06,.4],l),g(P,[0,.16,-.234],[.59,.4,.1],l);let H=[],q=[],F=[],ie=[],oe=[],ae=(te,A,X,I=l)=>{let k=S(P,"hair-lock",te);return k.userData.lean=X,H.push(k),g(k,[0,-A[1]/2,0],A,I),k};ae([-.215,.345,.227],[.18,.18,.09],-.14),ae([-.06,.38,.244],[.15,.12,.075],-.19,d),ae([.075,.365,.24],[.12,.105,.07],-.12),ae([.225,.34,.18],[.12,.23,.17],.12);for(let te of[-1,1]){g(P,[te*.32,.05,-.002],[.09,.12,.12],o),g(P,[te*.344,.05,.047],[.025,.06,.03],c),ae([te*.286,.3,-.032],[.095,.29,.35],te*.035);let A=S(P,"eye",[te*.124,.105,.253]);q.push(A),g(A,[0,0,0],[.11,.12,.018],f);let X=S(A,"pupil",[0,0,.014]);F.push(X),g(X,[0,-.003,0],[.063,.088,.02],h),g(X,[-.014,.025,.013],[.022,.026,.01],f),g(A,[0,.065,.004],[.115,.018,.02],l);let I=S(P,"brow",[te*.125,.227,.256]);ie.push(I),g(I,[0,0,0],[.106,.025,.021],l),g(P,[te*.212,-.032,.253],[.077,.035,.014],c);let k=g(P,[te*.045,-.092,.251],[.018,.018,.017],h);oe.push(k)}if(g(P,[0,.013,.263],[.046,.048,.04],o),g(P,[0,-.105,.25],[.078,.018,.018],h),e.hair_style!=="short"){let te=e.hair_style==="long";for(let A of[-1,1])ae([A*.285,.12,-.1],[.14,te?.7:.35,.28],A*-.025),ae([A*.19,.07,-.262],[.23,te?.73:.31,.13],A*.04)}if(e.accessory==="glasses"){for(let te of[-1,1]){for(let A of[.02,.195])g(P,[te*.133,A,.289],[.226,.022,.025],x);for(let A of[.031,.235])g(P,[te*A,.108,.289],[.022,.178,.025],x);g(P,[te*.285,.158,.115],[.025,.025,.34],x)}g(P,[0,.13,.289],[.065,.022,.025],x)}let se=[],re=[],ce=[],ge=[],Q=[],de=[];for(let te of[-1,1]){let A=S(C,"shoulder",[te*.29,.38,0]);se.push(A),g(A,[0,-.105,0],[.17,.25,.23],p);let X=S(A,"elbow",[0,-.23,0]);re.push(X),g(X,[0,-.095,0],[.145,.21,.18],p),g(X,[0,-.19,0],[.15,.06,.185],_);let I=S(X,"hand",[0,-.245,.006]);ce.push(I),g(I,[0,0,0],[.13,.13,.155],o),g(I,[-te*.064,.015,.029],[.045,.075,.08],o);let k=S(w,"hip",[te*.125,0,0]);ge.push(k),g(k,[0,-.17,0],[.175,.35,.235],v);let V=S(k,"knee",[0,-.37,0]);Q.push(V),g(V,[0,-.135,0],[.155,.29,.215],v),g(V,[0,-.27,0],[.165,.04,.225],y);let O=S(V,"ankle",[0,-.33,0]);de.push(O),g(O,[0,.005,.05],[.2,.11,.31],x),g(O,[0,-.045,.056],[.21,.032,.32],f),g(O,[0,.064,.11],[.12,.015,.07],f)}let _e=0,He=0,be=0,Ne=2.1,Se=-10,Pe=1.3,De=0,qe=0,Ze=0,U=0,D=0,$=6.5,Y=-20,R=0,z=37,K=!1,ee=()=>(z=Math.imul(z,1664525)+1013904223>>>0,z/4294967296);function xe(te,A,X,I,k){let ne=I-X,G=kr(Math.hypot(ne,A),.08,.37+.33-.001),Me=Math.acos(kr((G*G-.37*.37-.33*.33)/(2*.37*.33),-1,1)),ye=Math.atan2(-A,ne)-Math.atan2(.33*Math.sin(Me),.37+.33*Math.cos(Me));ge[te].rotation.x=at.lerp(ye,-Math.PI/2,k),Q[te].rotation.x=at.lerp(Me,Math.PI/2,k),de[te].rotation.x=-(ge[te].rotation.x+Q[te].rotation.x)}function ve(te,{distance:A=0,speed:X=0,sitting:I=0,attention:k=0,gazeYaw:V=0,gazePitch:O=0,turnRate:ne=0,reduced:G=!1}={}){G||(_e+=te),He+=A/(e.height||1)*Math.PI*2;let Me=(ze,b,Te)=>G?b:at.damp(ze,b,Te,te);be=G?0:Me(be,kr(X/.85,0,1),9),!G&&_e>=Ne&&(Se=_e,Ne=_e+2.6+ee()*3.6),!G&&_e>=Pe&&(De=(ee()-.5)*.85,qe=(ee()-.5)*.16,Pe=_e+2.4+ee()*3.8),!G&&_e>=$&&(Y=_e,R=(R+1)%3,$=_e+7+ee()*5);let ye=_e-Y,ue=G?0:Bm(ye,3.6,.8,1)*(1-be),Ie=3.2-k,Ye=G||k<=0?0:Bm(Ie,3.2,.3,.75),Ue=Ye*sh(.12,.48,Ie),it=G?0:Math.sin(_e*2.15)*.006,lt=G?0:Math.sin(_e*.68)*.018*(1-be)*(1-I),Ut=I*(1-Ye),Ve=Ut*ue*+(R===1),ke=Ut*ue*+(R===2),Fe=(1-I)*ue*+(R===0)*(1-Ye),le=G?0:Ye;D=Me(D,kr(V*.45,-.72,.72)*le+Math.sin(He)*.045*be,5);let Be=G?0:at.lerp(De*(1-be*.65),kr(V-D,-1.15,1.15),le);Ze=Me(Ze,Be,5),U=Me(U,G?.12*I:(.16+qe)*Ut-Ve*.13+O*le+qe*(1-I)*(1-le),5),w.position.set(lt,.76-.048*be*(1-I)+Math.cos(He*2)*.01*be*(1-I),.09*I),C.position.y=.12+it,C.rotation.set(.075*be+.14*Ut-.08*Fe,D,-lt*1.3+Math.sin(He)*.025*be-kr(ne,-2,2)*.025*be),C.scale.y=1+it*.65,P.rotation.set(U,Ze,(G?0:Math.sin(_e*.71)*.025)+.095*Ye-.075*Ve),q.forEach((ze,b)=>{let Te=_e-Se-b*.012,Je=G||Te<0||Te>.19?0:Math.sin(Te/.19*Math.PI);ze.scale.y=Math.max(.07,1-Je*.97-Ye*.12),F[b].position.x=G?0:kr(Be-Ze,-.6,.6)*.034+Ze*.014,F[b].position.y=G?0:-U*.04,ie[b].rotation.z=(b?-1:1)*(.035+Ye*.13+Ve*.1),ie[b].position.y=.227+Ye*.018,oe[b].position.y=-.09+Ye*.013});for(let ze=0;ze<2;ze++){let b=ze?1:-1,Te=((He/(Math.PI*2)+ze*.5)%1+1)%1,Je=Te<.6,Ct=(Te-.6)/.4,wt=Je?.3-Te/.6*.6:-.3+sh(0,1,Ct)*.6,bt=Je?0:Math.sin(Ct*Math.PI)*.145;xe(ze,wt*be+b*.017*(1-be),.061+bt*be,w.position.y,I),ge[ze].rotation.z=lt*1.3*(1-I);let fn=Math.sin(He+ze*Math.PI+.25)*be,Gt=-1.37+((e.height||1)-1)*.9;se[ze].rotation.set(fn*.48*(1-I)+Gt*Ut-Fe*1.15,-b*.07*Ut,b*(.07+.06*be+.45*Fe)),re[ze].rotation.set(-.12-Math.max(0,-fn)*.35-.55*Ut-Fe*.55,0,0),ce[ze].rotation.set(-.08*Ut,0,0)}se[0].rotation.x+=Ve*.12,re[0].rotation.x-=Ve*.72,se[1].rotation.y-=ke*.3,ce[1].rotation.z+=ke*.12,se[1].rotation.x=at.lerp(se[1].rotation.x,-.35,Ue),se[1].rotation.z=at.lerp(se[1].rotation.z,1.05,Ue),re[1].rotation.z=Ue*(1.35+Math.sin(Ie*13)*.2),re[1].rotation.x=at.lerp(re[1].rotation.x,-.3,Ue),ce[1].rotation.z+=Ue*Math.sin(Ie*13-.45)*.2,H.forEach((ze,b)=>{ze.rotation.z=ze.userData.lean+(G?0:Math.sin(_e*2.15-b*.7)*.012+Math.sin(He-.6)*be*.035),ze.rotation.x=G?0:-U*.1+Math.sin(He-.8)*be*.035+kr(ne,-2,2)*(b%2?.025:-.025)});let W=!G||!K;return K=G,W}return{meshes:i,pose:ve,dispose(){r.clear(),t.dispose(),n.forEach(te=>te.dispose())}}}function km(r,e){let t=new en;r.add(t);let n=new kn(2.4,2.4),i=new nn({transparent:!0,alphaTest:.12,depthWrite:!0,side:Gn,toneMapped:!1}),s=new At(n,i);t.add(s),s.position.y=(e.foot_y-128)*2.4/256,s.userData.station="resident";let a=!1,o=!1,c=!1,l=null,d=0,p="idle",_=-1,v=1,y=new Ao().load(e.atlas,h=>{if(a){h.dispose();return}let f=document.createElement("canvas");f.width=h.image.width,f.height=h.image.height;let g=f.getContext("2d",{willReadFrequently:!0});g.drawImage(h.image,0,0),l=g.getImageData(0,0,f.width,f.height),o=!0,i.map=h,i.needsUpdate=!0,_=-1},void 0,()=>{c=!0});y.colorSpace=on,y.generateMipmaps=!1,y.minFilter=y.magFilter=xn,y.repeat.set(1/e.columns,1/e.rows),s.visible=!1;let x=s.raycast.bind(s);return s.raycast=(h,f)=>{if(!o||_<0)return;let g=[];x(h,g);for(let S of g){let w=_*256+Math.min(255,Math.floor(S.uv.x*256)),C=e.actions[p].row*256+Math.min(255,Math.floor((1-S.uv.y)*256));l.data[(C*l.width+w)*4+3]>32&&f.push(S)}},{meshes:[s],get ready(){return o},get failed(){return c},pose(h,f){let g=f.sitting>.5?f.attention>.4?"wave_seated":f.reading?"read":"sit":f.attention>.4?"wave":f.speed>.04?"walk":"idle";g!==p&&(p=g,d=0),f.reduced||(d+=h);let S=e.actions[p],w=f.reduced?0:Math.floor(d*S.fps)%S.frames,C=t.rotation.y,P=v;t.rotation.y=f.gazeYaw||0,p==="walk"&&Math.abs(Math.sin(t.rotation.y))>.3&&(v=Math.sin(t.rotation.y)>0?-1:1),p!=="walk"&&(v=1),s.scale.x=v;let H=o&&(_!==w||y.offset.y!==1-(S.row+1)/e.rows);return H&&(_=w,y.offset.set(_/e.columns,1-(S.row+1)/e.rows),s.visible=!0),H||C!==t.rotation.y||P!==v},dispose(){a=!0,t.removeFromParent(),n.dispose(),i.dispose(),y.dispose(),l=null}}}function Hr(r,e,t=.25,n=[]){let{minX:i,maxX:s,minZ:a,maxZ:o}=e.bounds;return r.x-t<i||r.x+t>s||r.z-t<a||r.z+t>o?!1:!e.obstacles.some(c=>{if(n.includes(c.id))return!1;let l=r.x-c.x,d=r.z-c.z,p=Math.cos(c.angle)*l-Math.sin(c.angle)*d,_=Math.sin(c.angle)*l+Math.cos(c.angle)*d,v=Math.max(0,Math.abs(p)-c.halfX),y=Math.max(0,Math.abs(_)-c.halfZ);return v*v+y*y<=t*t})}function Ea(r,e,t,n=.25,i=[]){let s=Math.max(1,Math.ceil(Math.hypot(e.x-r.x,e.z-r.z)/.08));for(let a=0;a<=s;a++){let o=a/s;if(!Hr({x:r.x+(e.x-r.x)*o,z:r.z+(e.z-r.z)*o},t,n,i))return!1}return!0}function ah(r,e,t=.25){let n=null,i=1/0;for(let s=e.bounds.minX+t;s<=e.bounds.maxX-t;s+=.28)for(let a=e.bounds.minZ+t;a<=e.bounds.maxZ-t;a+=.28){let o=(s-r.x)**2+(a-r.z)**2;o<i&&Hr({x:s,z:a},e,t)&&(n={x:s,z:a},i=o)}return n}function Gd(r,e,t,n=.25){if(!Hr(r,t,n)||!Hr(e,t,n))return[];if(Ea(r,e,t,n))return[{...e}];let i=.28,s=t.bounds.minX+n,a=t.bounds.minZ+n,o=Math.floor((t.bounds.maxX-n-s)/i)+1,c=Math.floor((t.bounds.maxZ-n-a)/i)+1,l=S=>({x:s+S%o*i,z:a+Math.floor(S/o)*i}),d=Array.from({length:o*c},(S,w)=>Hr(l(w),t,n));function p(S){return d.map((C,P)=>({ok:C,key:P,distance:Math.hypot(l(P).x-S.x,l(P).z-S.z)})).filter(C=>C.ok).sort((C,P)=>C.distance-P.distance).find(C=>Ea(S,l(C.key),t,n))?.key}let _=p(r),v=p(e);if(_===void 0||v===void 0)return[];let y=[_],x=new Map([[_,null]]);for(let S=0;S<y.length&&!x.has(v);S++){let w=y[S],C=w%o,P=Math.floor(w/o),H=[C>0?w-1:-1,C+1<o?w+1:-1,P>0?w-o:-1,P+1<c?w+o:-1];for(let q of H)q>=0&&d[q]&&!x.has(q)&&Ea(l(w),l(q),t,n)&&(x.set(q,w),y.push(q))}if(!x.has(v))return[];let h=[e];for(let S=v;S!==null;S=x.get(S))h.unshift(l(S));let f=[],g=r;for(let S=0;S<h.length;){let w=S;for(;w+1<h.length&&Ea(g,h[w+1],t,n);)w++;f.push(h[w]),g=h[w],S=w+1}return f}function Hm(r,e,t){let n=new en;r.add(n),n.visible=!1;let i=null,s="",a="",o=null,c="",l={x:.8,z:2},d=[],p="idle",_="idle",v=4,y=0,x=1,h=.25,f=0,g=!1,S=0,w=null,C=0,P=0,H=0,q=null,F="";function ie(Q){let de=x;i?.dispose(),x=Q.height||1,h=.25*x,n.scale.setScalar(x),i=o?.presentation?.mode==="paper"?km(n,o.presentation.module):zm(n,Q),x!==de&&(c="")}function oe(){return{phase:_,goal:p,blocked:g,facing:n.rotation.y,position:{...l},target:d.at(-1)||null,visible:n.visible,label:o?g?w?.desk?"在空处等一会儿，书桌前暂时过不去":"书桌收起了，先在小屋里歇一会儿":_==="seated"?`在书桌旁翻看${o.work?"「"+o.work.title+"」":"手账"}`:_==="walking"?p==="desk"?"走向书桌":"在屋里走走":"在小屋里歇一会儿":"正在读取角色",ref:o?.work?.ref||null,appearance:s?JSON.parse(s):null,presentation:o?.presentation?.mode||"voxel",paperReady:i?.ready??null,paperFailed:i?.failed??!1}}function ae(){let Q=oe(),de=JSON.stringify([Q.phase,Q.goal,Q.blocked,Q.label,Q.visible]);de!==F&&(F=de,t?.(Q))}function se(){if(!(!o||!w)){if(g=!1,d=[],!Hr(l,w,h)&&(_==="seated"&&w.desk&&c||(l=ah(l,w,h)),!l)){l={x:.8,z:2},n.visible=!1,g=!0;return}if(p==="desk"&&w.desk){let Q=w.desk.approach,de=w.desk.seat;if(Ea(Q,de,w,h,["desk"])&&(d=Gd(l,Q,w,h),d.length)){d.push({x:de.x,z:de.z,dock:!0}),_="walking";return}g=!0}else p==="desk"&&(g=!0);_="idle",v=12,y=0}}function re(){let Q=e(),de=JSON.stringify(Q);if(de===c)return;let _e=_==="seated";w=Q,c=de,_e&&(_="idle",l=ah(l,w,h)||l),se()}function ce(Q){let de=o,_e=Q?JSON.stringify(Q.appearance):"";if(o=Q,!Q){n.visible=!1,d=[],_="idle",p="idle",c="",P=0,H=0,q=null,y=0,ae();return}let He=Q.presentation?.mode==="paper"?Q.presentation.id:"voxel";(_e!==s||He!==a)&&(s=_e,a=He,ie(Q.appearance)),p=Q.work?"desk":"idle";let be=p!==(de?.work?"desk":"idle")||JSON.stringify(de?.work?.ref)!==JSON.stringify(Q.work?.ref);re(),be&&(_==="seated"&&(l=w.desk?.approach||ah(l,w,h)||l,_="idle"),se()),n.visible=!0,ae()}function ge(Q,{paused:de=!1,reduced:_e=!1,viewer:He=null}={}){if(!o)return!1;let be=n.visible;if(n.visible=!de,de)return be;let Ne=Math.min(1,Math.max(0,Q));C-=Ne,He&&(q=He),P=_e?0:Math.max(0,P-Ne);let Se=0;if(C<=0&&(re(),C=.5),g&&!Hr(l,w,h)&&(n.visible=!1),!n.visible)return ae(),be;if(_==="idle"&&p!=="desk"&&!_e&&(v-=Ne,v<=0)){let z=[{x:.8,z:2.5},{x:1.8,z:-.5},{x:-.6,z:.3},{x:2.6,z:3.6}],K=z[S++%z.length];d=Gd(l,K,w,h),d.length?_="walking":v=8}if(_==="walking"){if(_e)l={...d.at(-1)},d=[];else{let z=0,K=l;for(let ve of d)z+=Math.hypot(ve.x-K.x,ve.z-K.z),K=ve;let ee=P>.4?0:.85*Math.min(1,.22+z/.65),xe=ee*Ne+(H-ee)*(1-Math.exp(-6*Ne))/6;for(H=at.damp(H,ee,6,Ne);d.length&&xe>0;){let ve=d[0],te=Math.hypot(ve.x-l.x,ve.z-l.z);f=Math.atan2(ve.x-l.x,ve.z-l.z),te<=xe?(l={x:ve.x,z:ve.z},d.shift(),xe-=te,Se+=te):(l.x+=(ve.x-l.x)/te*xe,l.z+=(ve.z-l.z)/te*xe,Se+=xe,xe=0)}}d.length||(_=p==="desk"&&w.desk?"seated":"idle",v=14)}let Pe=_==="seated",De=y;(_!=="walking"||_e)&&(H=0),y=_e?Number(Pe):at.damp(y,Number(Pe),6,Ne),Pe&&(f=w.desk.angle);let qe=q?Math.atan2(q.x-l.x,q.z-l.z):f,Ze=P>.4&&!Pe?qe:f,D=Math.atan2(Math.sin(Ze-n.rotation.y),Math.cos(Ze-n.rotation.y))*(_e?1:1-Math.exp(-5*Ne));n.rotation.y+=D,n.position.set(l.x,w.desk?(w.desk.seat.y-.76*x)*y:0,l.z);let $=Math.atan2(Math.sin(qe-n.rotation.y),Math.cos(qe-n.rotation.y)),Y=q?-Math.atan2(q.y-(n.position.y+1.55*x),Math.hypot(q.x-l.x,q.z-l.z)):0,R=i.pose(Ne,{distance:Se,speed:Ne>0?Se/Ne:H,sitting:y,attention:P,gazeYaw:$,gazePitch:at.clamp(Y,-.3,.3),turnRate:Ne>0?D/Ne:0,reduced:_e,reading:!!o.work});return ae(),be!==n.visible||Se>0||R||De!==y}return{setContext:ce,tick:ge,getState:oe,get meshes(){return i?.meshes||[]},greet(Q){Q&&(q={x:Q.x,y:Q.y,z:Q.z}),P=3.2},dispose(){n.removeFromParent(),i?.dispose()}}}function Gm(r,e,t){let n="#354053",i="#b97548",s="#65728a";r.box(0,(-10.5+-.39)/2,.6,16.22,-.39- -10.5,14.18,"#584751"),r.box(0,-.39-.15,.6,16.6,.3,14.54,n);for(let f=0;f<26;f++){let g=(f-12.5)*.63;r.box(g,-.39+.034,.6,.615,.069,14.25,f%3?"#626074":"#716876");for(let S=0;S<4;S++){let w=-1.52-S*1.48;r.box(g,w,7.705,.53,1.04,.06,n);let C=e(f,S,6)>.48?f%4?"#c37748":"#749bb9":"#303d62";r.glowBox(g,w,7.75,.41,.76,.048,C,f%3?"#567e9d":"#7198ab")}}for(let f=0;f<19;f++){let g=(f-9)*.731+.6;for(let S=0;S<4;S++){let w=-1.52-S*1.48;r.box(8.132,w,g,.06,1.04,.618,n);let C=e(f,S,6)<.47?"#323c61":f%3?"#b47449":"#7598b2";r.glowBox(8.169,w,g,.03,.78,.49,C,"#5b799b")}}for(let f of[-.7,-2.21,-3.69,-5.17])r.box(0,f,7.8,16.38,.112,.29,s),r.box(8.16,f,.6,.27,.112,14.51,s);for(let f of[-1,1]){r.box(0,-.204,.6+f*7.08,16.4,.32,.26,"#8c5344",0,!0),r.box(f*8.06,-.204,.6,.26,.32,14.18,"#8c5344",0,!0);for(let g of[.036,.36])r.box(0,g,.6+f*7.08,16.38,.074,.101,n),r.box(f*8.06,g,.6,.101,.074,14.2,n)}function o(f,g){r.box(f,.12,g,.083,.83,.083,n),r.box(f,.542,g,.107,.068,.107,i)}for(let f=-10;f<=10;f++)for(let g of[-1,1])o(f*.806,.6+g*7.08),Math.abs(f)<10&&o(g*8.06,.6+f*.708);let c=[[-8.06,7.68],[0,7.68],[8.06,7.68],[8.06,.6],[8.06,-6.48]];for(let[f,g]of c)r.box(f,.5,g,.113,1.56,.113,n),r.box(f,1.29,g,.174,.095,.174,i);for(let f=1;f<c.length;f++){let[g,S]=c[f-1],[w,C]=c[f];for(let P=0;P<48;P++){let H=(P+.5)/48,q=g+(w-g)*H,F=S+(C-S)*H,ie=1.21-1.37*H*(1-H);r.box(q,ie,F,g===w?.035:.17,.034,S===C?.035:.15,"#202234"),P%8===4&&(r.box(q,ie-.045,F,.069,.115,.069,i),r.glowBox(q,ie-.175,F,.128,.152,.128,"#ffd382"),r.lanterns.push([q,ie-.175,F]))}}for(let[f,g]of[[-7.2,.6],[-7.2,4.3],[7.04,4.7],[7.04,-2.68],[-5.72,6.74],[-3.36,6.74],[.7,6.74],[3.04,6.74],[5.4,6.74]]){r.box(f,-.052,g,1.98,.54,.75,"#8b4731");for(let S of[-.21,.2])r.box(f,S,g,2.08,.094,.81,S>0?i:n,0,!0);for(let S=-2;S<=2;S++){let w=f+.4*S,C=.53+e(f,S)*.33;if(r.shrub(w,g,C,S+5,.26,["#18343d","#296053","#388775","#90a956"]),S%2===0&&r.flowerCluster(w,g,.76,S+8,["#ffc454","#ff6a50","#eca39c"],.24+C*.28),!(g<6||S%2)){r.box(w,.27,7.39,.26,.15,.86,"#326e56");for(let P=0;P<3+e(S,f)*6;P++)r.box(w+P%2*.092,.25-P*.148,7.884,.205,.205,.185,P%3?"#44956a":"#8eb951")}}}r.windowBox(-3.6,-4.78,n,s,"#597b58","#74926c","#e49d6a","#eed29d");let l=[],d=[];function p(f,g,S,w,C,P){let H=["#51597a","#3e526d","#756378","#4f677f","#635c79"],q=H[C%H.length],F=C%2?"#2c374f":"#44506e",ie=C%3===1,oe=S*.86,ae=Math.floor((w- -10.5-.28)/.99);r.box(f,(w+-10.5)/2,g,S,w- -10.5,oe,q),r.box(f,w,g,S+.12,.18,oe+.12,F,0,!0),r.box(f,w+.115,g,S-.21,.085,oe-.21,"#697690",0,!0);for(let se of[!0,!1]){let re=se?S:oe,ce=Math.floor(re/(ie?.61:.76)),ge=!se&&f>0?-1:1,Q=(de,_e,He,be,Ne,Se,Pe,...De)=>{se?de(f+_e,He,g+ge*(oe/2+be),Ne,Se,Pe,...De):de(f+ge*(S/2+be),He,g+_e,Pe,Se,Ne,...De)};for(let de=0;de<ae;de++){let _e=w-.59-de*.99;Q(r.box,0,_e,.018,re-.2,ie?.73:.54,.055,F),P&&!ie&&de%2===0&&Q(r.box,-.07,_e-.319,.115,re*.84,.096,.34,"#8b8291");for(let He=0;He<ce;He++){let be=e(He+C*19,de,se?3:8);if(!P&&be<.4)continue;let Ne=((He+.5)/ce-.5)*(re-.22),Se=(re-.22)/ce*(ie?.86:.68),Pe=be>.65?"#91bed5":be>.3?"#638baa":"#475d82",De=be>.9?"#ffe5a3":"#ffab64",qe=be>.9?"#afeaf7":"#61a2cf",Ze=be>(ie?.68:.51),U=ie||(C+He+de)%5===0?qe:De;Q(r.glowBox,Ne,_e,.058,Se,ie?.55:.405,.038,Ze?U:"#343962",Pe)}}if(P&&ie)for(let de of[-1,1])Q(r.glowBox,de*(re/2-.1),w-2.35,.09,.04,4.62,.03,"#4fe6ff",s)}if(C%7===0||C===5){for(let se=0;se<3;se++){let re=S*(.83-.195*se);r.box(f,w+.45+se*.58,g,re,.61,re*.81,F,0,!0),r.glowBox(f,w+.583+se*.58,g,re+.04,.088,re*.81+.04,"#73defd","#a2c8db")}r.box(f,w+2.49,g,.091,1.32,.091,s),r.glowBox(f,w+3.2,g,.172,.17,.172,"#ff475a")}else if(r.box(f-.45,w+.51,g-.13,S*.44,.74,oe*.48,"#626c85",0,!0),C%3===0&&(r.glowBox(f,w-.13,g,S+.06,.085,oe+.065,"#ff6389",s),P&&d.push([f,w-.13,g+oe/2])),P)for(let se of[-.58,.35])r.box(f+.77,w+.41,g+se,.63,.5,.63,"#9395a0"),r.box(f+.77,w+.674,g+se,.46,.042,.46,n)}for(let f of[-9.43,9.43]){r.box(f,-10.5+.02,0,2.4,.04,42,"#262b43");for(let g=-14;g<=14;g++){r.box(f,-10.5+.05,g*1.4,.055,.02,.7,"#f7b264");let S=g%2?1:-1;r.glowBox(f+S*.64,-10.5+.24,g*1.4,.143,.116,.44,S>0?"#ff4757":"#ffde92")}}let _=0;for(let f of[12.72,17.68,23.5]){let g=f<13;for(let S=-2;S<=2;S++){let w=S*4.9,C=g?[-1.7,-3.1,.76,-2.36,-1.6][S+2]:e(S,f,7)*8.4-2.8;p(-f,w,3.8,C,_++,g),p(g&&S===-2?-8.72:w,-f+1.55,3.51,g?[-2.7,-.5,1.29,-2.7,1.24][S+2]:C+1.5,_++,g)}}for(let f=-2;f<=2;f++)p(14,f*4.7,3.84,-3+e(f,8)*2.85,_++,!0);let v=6.98,y=-7.94;r.box(v,-5.17,y,2.46,10.66,2.06,"#435470"),r.box(v,.19,y,2.74,.27,2.39,s,0,!0);for(let f=0;f<16;f++){let g=.81-.035*f,S=.43+f*.206,w=Math.floor(f/4)%2?"#ebd1bb":"#da5e49";for(let C of[-g,g])for(let P of[-g,g])r.glowBox(v+C,S,y+P,.135,.212,.135,"#d14735",w);f%4===2&&r.box(v,S,y,2*g+.21,.093,2*g+.21,s);for(let C=0;C<4;C++){let P=g*(1-(f%4*4+C)/8),H=S-.077+C*.052;for(let q of[-1,1])r.glowBox(v+P*q,H,y+g,.115,.067,.069,"#ad4933",w),r.glowBox(v+g,H,y+P*q,.069,.067,.115,"#ad4933",w)}}r.box(v,3.94,y,1.37,.65,1.37,n);for(let f of[3.67,4.21])r.glowBox(v,f,y,1.55,.115,1.55,"#ff8768","#de5e3d");r.glowBox(v,3.94,y,1.405,.224,1.405,"#ffdf8e","#658fa2");for(let f=0;f<7;f++){let g=.5-f*.062;r.glowBox(v,4.39+f*.271,y,g,.274,g,f%2?"#ffe3c0":"#ff6145",f%2?"#ecd2c0":"#ce3637")}l.push([v,6.02,y]);let x=-12.72,h=.07;for(let f of[-.64,.64])for(let g of[-.64,.64])r.box(x+f,1.46,h+g,.143,1.34,.143,n);r.box(x,2.17,h,2.24,.175,2.24,n);for(let f=-2;f<=2;f++){let g=Math.abs(f)===2?1.06:Math.abs(f)===1?1.82:2.02;r.box(x+f*.396,3.18,h,.396,1.89,g,f%2?"#ac6a44":"#c28756");for(let S of[2.49,3.2,3.92])r.box(x+f*.396,S,h,.428,.092,g+.053,n)}for(let f=0;f<4;f++)r.box(x,4.22+f*.15,h,2.2-f*.53,.16,2.2-f*.53,s,0,!0);r.glowBox(x,4.88,h,.15,.15,.15,"#ff6c43"),l.push([x,4.88,h]),t?.(r.group,l,3.6,"#ff4460"),t?.(r.group,d,5.3,"#ff4783")}var oh=[-12.7,.1],Wd=[[11.5,-11.8,1.4],[-14.2,-3.5,1.1],[15.5,9.8,1.2],[-10.5,10.5,1]];function jd(r,e){return(Math.hypot((r-.22)/8.67,(e-.27)/7.32)-1)*7.7+.19*Math.sin(1.46*r+.31*e)+.21*Math.cos(e*1.8)}function J1(r,e){let t=Math.min(jd(r,e),Math.hypot(r-oh[0],e-oh[1])-1.78);for(let[n,i,s]of Wd)t=Math.min(t,Math.hypot(r-n,e-i)-s);return t}var Vd=[[-24,-10],[-9,-8.6],[2,-8.1],[7.4,-6.6],[9.88,-3.04],[9.22,1.35],[9.68,4.82],[7.34,8.33],[3.2,9.28],[.5,8.34],[-2.46,8.95],[-5.55,8.16],[-8.8,9.26],[-12.71,8.8],[-17.3,12.49],[-24,12.9]];function Ho(r,e){let t=1/0;for(let n=1;n<Vd.length;n++){let[i,s]=Vd[n-1],[a,o]=Vd[n],c=a-i,l=o-s,d=at.clamp(((r-i)*c+(e-s)*l)/(c*c+l*l),0,1),p=r-i-c*d,_=e-s-l*d;t=Math.min(t,p*p+_*_)}return 1.24+.14*Math.sin(r*1.27+e)-Math.sqrt(t)}function Xd(r,e){let t=2.26-Math.hypot((r+3.1)*.39,e-8.75),n=1.5-Math.hypot((r-1.84)*.34,e-8.64),i=2.64-Math.hypot((r-7.37)*.87,(e-7.37)*.8);return Math.max(t,n,i)+Math.sin(r*1.32-e*.71)*.15}function K1(r,e,t,n){let i=[],s=[],a=[],o=Math.ceil(t/e),c=o*2+1,l=p=>n&&Math.abs(p)===o?Math.sign(p)*105:p*e;for(let p=-o;p<=o;p++)for(let _=-o;_<=o;_++){let v=l(_),y=l(p),x=r(v,y);if(i.push(v,0,y),s.push(x),_===-o||p===-o)continue;let h=s.length-1,f=h-c-1;!n&&x+s[f]+s[h-1]+s[f+1]<0||a.push(f,h-1,h,f,h,f+1)}let d=new Tt;return d.setAttribute("position",new tt(i,3)),d.setAttribute("shore",new tt(s,1)),d.setIndex(a),d.computeVertexNormals(),d}var $1=`
  varying vec3 vWater;
  varying vec4 vMirror;
  uniform sampler2D reflection;
  uniform float tide, chop, daylight, sunset, waterKind, rain;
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
    float reflectivity = .165 + .48 * grazing * grazing;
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
`;function Q1(r){let e=new To;return e.onBeforeCompile=t=>{Object.assign(t.uniforms,r),t.vertexShader=`attribute float shore; varying vec3 vWater; varying vec4 vMirror;
`+t.vertexShader.replace("#include <project_vertex>",`
        #include <project_vertex>
        vWater = vec3(position.xz, shore);
        vMirror = gl_Position;
      `),t.fragmentShader=t.fragmentShader.replace("#include <common>",`#include <common>
`+$1).replace("#include <color_fragment>",`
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
      `)},e}var Vm={coastal:{depth:J1,step:.48,extent:23,deep:"#034a87",shallow:"#20c9b4",kind:0,speed:.81,chop:1.2},cabin:{depth:Ho,step:.32,extent:24,deep:"#114658",shallow:"#45a897",kind:1,speed:.91,chop:.83},washitsu:{depth:Xd,step:.26,extent:12,deep:"#0c4346",shallow:"#398973",kind:2,speed:.48,chop:.52}};function Wm(r,e){let t=new bn(400,256),n={tide:{value:0},chop:{value:0},waterKind:{value:0},daylight:{value:1},sunset:{value:0},reflection:{value:t.texture},deepWater:{value:new Ge},shallowWater:{value:new Ge},lamps:{value:Array.from({length:4},()=>new L)},koi:{value:Array.from({length:3},()=>new Ht)},rain:{value:0}},i=Q1(n),s=new hn,a=new ot().makeScale(1,-1,1).setPosition(0,2*e,0),o=new L(-1,1,1),c=new ot,l=new ot,d=new Ge,p=new Ge,_=new Ro("#ffffff",2.6);s.matrixAutoUpdate=!1,s.layers.set(1),_.layers.set(1),r.add(_);let v=!0,y=null,x=new Map;function h(g,S,w,C,P,H){let q=Math.sin(H),F=Math.cos(H),ie=Math.hypot(C*q,P*F);n.koi.value[g].set(S+C*F,w+P*q,-C*q/ie,P*F/ie)}function f(g){return y?(n.tide.value=g*y.speed,y===Vm.washitsu&&(h(0,-3.43,8.88,2.91,.87,g*.37+2.52),h(1,-3.05,8.41,2.7,-.72,g*.3+.13),h(2,7.19,7.33,1.43,1.74,g*.35+3.26)),!0):!1}return{setWorld(g,S,w,C,P){if(y=Vm[g],!y)return;if(!x.has(g)){let F=K1(y.depth,y.step,y.extent,g==="coastal"),ie=new At(F,i);ie.position.y=e,ie.receiveShadow=!0,S.mesh.layers.enable(1),S.glowMesh?.layers.enable(1),S.snowCaps.layers.enable(1),S.group.add(ie),x.set(g,ie)}let H=C==="rain"||C==="storm",q={night:0,dusk:.64,day:1,dawn:.78}[w];n.waterKind.value=y.kind,f(P),n.rain.value=C==="storm"?1:H?.65:0,n.lamps.value.forEach((F,ie)=>{let oe=S.lanterns[ie];oe?F.set(oe[0],oe[1]-e,oe[2]):F.set(0,0,-200)}),n.deepWater.value.set(y.deep),n.shallowWater.value.set(y.shallow),n.daylight.value=q*(H?.57:1),n.sunset.value=w==="dusk"||w==="dawn"?1:0,n.chop.value=y.chop*(H?1.72:1),p.set({day:"#518dc5",dusk:"#c17585",dawn:"#fcaa95",night:"#293b63"}[w]),H&&p.multiplyScalar(.51),v=!0},tick:f,capture(g,S){if(!y||g.clippingPlanes.length||(S.updateMatrixWorld(),!v&&c.equals(S.matrixWorld)&&l.equals(S.projectionMatrix)))return;s.matrix.copy(a).multiply(S.matrixWorld).scale(o),s.projectionMatrix.copy(S.projectionMatrix),s.matrixWorldNeedsUpdate=!0;let w=g.getRenderTarget(),C=g.getClearAlpha(),P=g.shadowMap.needsUpdate;g.getClearColor(d);try{g.shadowMap.needsUpdate=!1,g.setRenderTarget(t),g.setClearColor(p,1),g.render(r,s),c.copy(S.matrixWorld),l.copy(S.projectionMatrix),v=!1}finally{g.setRenderTarget(w),g.setClearColor(d,C),g.shadowMap.needsUpdate=P}},dispose(){t.dispose(),i.dispose();for(let g of x.values())g.geometry.dispose()}}}function jm(r,e){let t=new en;t.name="preview-courtyard",r.add(t);let n=new En(1,1,1),i=-.735,s=Wm(t,i+.048),a=(A,X,I=0)=>{let k=Math.sin(A*127.1+X*311.7+I*73.9)*43758.5453;return k-Math.floor(k)},o=(A,X,I=0)=>A>-6.12-I&&A<6.12+I&&X>-4.72-I&&X<5.92+I,c=[[7.25,1.25],[8.6,1.25],[9.15,3.6],[8.6,6.4],[9.8,9.2],[13.2,12.6],[18.5,15.2]];function l(A,X){let I=1/0;for(let k=1;k<c.length;k++){let[V,O]=c[k-1],[ne,G]=c[k],Me=ne-V,ye=G-O,ue=Math.max(0,Math.min(1,((A-V)*Me+(X-O)*ye)/(Me*Me+ye*ye)));I=Math.min(I,Math.hypot(A-V-Me*ue,X-O-ye*ue))}return I}function d(A,X,I=3){let k=document.createElement("canvas");k.width=k.height=A,X(k.getContext("2d"),A);let V=new ii(k);return V.colorSpace=on,V.wrapS=V.wrapT=ea,V.repeat.set(I,I),V}let p={meadow:d(512,(A,X)=>{let I=new Ge,k=new Ge("#285d4d"),V=new Ge("#83a854");for(let O=0;O<X;O+=4)for(let ne=0;ne<X;ne+=4){let G=O/X*54,Me=ne/X*54,ye=.43+Math.sin(G*.47+Me*.16)*.18+Math.cos(Me*.37-G*.29)*.13+a(G,Me)*.14;I.copy(k).lerp(V,at.clamp(ye,0,1)),A.fillStyle="#"+I.getHexString(),A.fillRect(O,ne,4,4)}},6),forest:d(512,(A,X)=>{let I=new Ge,k=new Ge("#3b5239"),V=new Ge("#677d50");for(let O=0;O<X;O+=4)for(let ne=0;ne<X;ne+=4){let G=O/X*64,Me=ne/X*64,ye=.42+Math.sin(G*.31+Me*.25)*.22+Math.cos(G*.18-Me*.27)*.16+a(G,Me,2)*.14;I.copy(k).lerp(V,at.clamp(ye,0,1)),A.fillStyle="#"+I.getHexString(),A.fillRect(O,ne,4,4)}},3),alpine:d(512,(A,X)=>{let I=new Ge,k=new Ge("#b4c4d0"),V=new Ge("#e8eff4");for(let O=0;O<X;O+=4)for(let ne=0;ne<X;ne+=4){let G=O/X*30,Me=ne/X*30,ye=.5+Math.sin(G*.28+Me*.19)*.28+Math.cos(Me*.31-G*.14)*.18;I.copy(k).lerp(V,at.clamp(ye+a(G,Me,7)*.08,0,1)),A.fillStyle="#"+I.getHexString(),A.fillRect(O,ne,4,4)}},2),city:d(256,(A,X)=>{let I=new Ge,k=new Ge("#3b414a"),V=new Ge("#525a66");for(let O=0;O<X;O+=4)for(let ne=0;ne<X;ne+=4){let G=O%32===0||ne%32===0?.18:0;I.copy(k).lerp(V,at.clamp(.35+a(O,ne,5)*.35+G,0,1)),A.fillStyle="#"+I.getHexString(),A.fillRect(O,ne,4,4)}},6),zen:d(512,(A,X)=>{let I=new Ge,k=new Ge("#cfc9b7"),V=new Ge("#e3decb");for(let O=0;O<X;O+=2)for(let ne=0;ne<X;ne+=4){let G=Math.sin(ne/X*Math.PI*36+Math.sin(O/X*Math.PI*4)*1.4)*.5+.5;I.copy(k).lerp(V,at.clamp(G*.72+a(O,ne,9)*.22,0,1)),A.fillStyle="#"+I.getHexString(),A.fillRect(O,ne,2,4)}},4),snow:d(256,(A,X)=>{let I=new Ge;for(let k=0;k<X;k+=4)for(let V=0;V<X;V+=4)I.set("#d8e3e8").lerp(new Ge("#f6f9f7"),.4+a(k,V)*.6),A.fillStyle="#"+I.getHexString(),A.fillRect(k,V,4,4)},3)},_=new kn(210,210),v=new Tn({map:p.meadow,roughness:.96}),y=new At(_,v);y.rotation.x=-Math.PI/2,y.position.y=i,y.receiveShadow=!0,t.add(y);let x=[n,_],h=[v],f=[],g={};function S(A){let X=new en;X.name=`world-${A}`,X.visible=!1,t.add(X);let I=[],k=[],V=[],O=[],ne=(ke,Fe,le,Be,W,ze,b,Te=0,Je=!1)=>I.push({x:ke,y:Fe,z:le,w:Be,h:W,d:ze,tint:b,angle:Te,snowCap:Je}),G=(ke,Fe,le,Be,W,ze,b="#ffe0a1",Te)=>V.push({x:ke,y:Fe,z:le,w:Be,h:W,d:ze,tint:b,daylight:Te});function Me(ke,Fe){for(let le=-6.3;le<=6.35;le+=.5)for(let Be of[-4.88,6.06])ne(le,i+.028,Be,.48,.095,.44,a(le,Be)>.5?ke:Fe);for(let le=-4.4;le<=5.8;le+=.5)for(let Be of[-6.32,6.32])Be>0&&le>-.3&&le<2.75||ne(Be,i+.028,le,.44,.095,.48,ke);ne(7.32,-.632,1.25,.64,.19,2.6,Fe,0,!0)}function ye(ke,Fe,le="#8f7252",Be="#6f563d",W="#779267",ze="#8aa376",b="#ddb2b0",Te="#e7c7a0"){ne(ke,1.42,Fe,2.46,.21,.36,le,0,!0),ne(ke,1.54,Fe,2.38,.04,.29,Be,0,!0);for(let Je of[-.88,.88])ne(ke+Je,1.2,Fe+.02,.11,.44,.11,Be,0,!0);for(let Je=0;Je<9;Je++){let Ct=ke-1.04+Je*.26,wt=Fe+(a(Je,71)-.5)*.18,bt=.22+a(Je,72)*.24;ne(Ct,1.58+bt/2,wt,.055,bt,.055,Je%2?W:ze,0,!0),ne(Ct,1.62+bt,wt,.16,.13,.16,Je%3?b:Te,0,!0),ne(Ct-.07,1.56+bt*.45,wt+.02,.1,.075,.085,Je%2?ze:W,0,!0)}ne(ke+.56,1.56,Fe+.21,.24,.04,.22,Be,0,!0),ne(ke+.56,1.65,Fe+.28,.13,.15,.13,Be,0,!0),G(ke+.56,1.76,Fe+.28,.1,.13,.1,"#ffdfa0"),ne(ke+.56,1.84,Fe+.28,.19,.048,.19,Be,0,!0)}function ue(ke,Fe,le=1,Be="#9d9a84",W="#5f4a35",ze="#ffe0a1"){let b=i;ne(ke,b+.1*le,Fe,.49*le,.2*le,.49*le,Be,0,!0),ne(ke,b+.4*le,Fe,.22*le,.5*le,.22*le,W);for(let Te of[.62,1.08])ne(ke,b+Te*le,Fe,.5*le,.09*le,.5*le,W,0,!0);for(let Te of[-.18,.18])for(let Je of[-.18,.18])ne(ke+Te*le,b+.85*le,Fe+Je*le,.055*le,.42*le,.055*le,W);G(ke,b+.85*le,Fe,.33*le,.39*le,.33*le,ze),k.push([ke,b+.85*le,Fe]),ne(ke,b+1.17*le,Fe,.36*le,.115*le,.36*le,Be,0,!0),ne(ke,b+1.27*le,Fe,.14*le,.11*le,.14*le,W,0,!0)}let Ie=["#214f41","#326946","#4a8654","#79a448","#a5bc5d"];function Ye(ke,Fe,le,Be,W,ze){let b=ze.length-1;for(let Te=0;Te<3;Te++){let Je=[.73,.92,.63][Te]*Be,Ct=ke+(a(W,Te)-.5)*Be*.34,wt=le+(a(Te,W)-.5)*Be*.26,bt=Fe+Te*.39*Be,fn=ze[Math.min(b,Te+(W%3===0?1:0))];ne(Ct,bt,wt,Je*2,Be*.49,Je*1.27,fn,0,!0),ne(Ct,bt+.014,wt,Je*1.32,Be*.47,Je*2,fn,0,!0);for(let Gt=0;Gt<6;Gt++){let ht=Gt*Math.PI/3+W+Te,$t=Ct+Math.cos(ht)*Je,mn=wt+Math.sin(ht)*Je,rn=(.29+a(W+Gt,Te)*.33)*Be,gn=Math.min(b,Te+Math.floor(a(W,Gt,Te)*2.8));ne($t,bt+Be*(a(Gt,Te,W)-.35)*.3,mn,rn,rn*.85,rn,ze[gn],0,!0)}}ne(ke,Fe+Be*1.05,le,.86*Be,.24*Be,.92*Be,ze[b-1],0,!0)}function Ue(ke,Fe,le,Be,W=Ie,ze="#714733"){ne(ke,i+1.47*le,Fe,.39*le,2.94*le,.39*le,ze),ne(ke,i+.37*le,Fe,.53*le,.74*le,.53*le,ze);for(let b=0;b<4;b++){let Te=b*Math.PI/2+Be,Je=Math.cos(Te)*le,Ct=Math.sin(Te)*le,wt=i+(1.23+b*.26)*le;for(let bt=0;bt<3;bt++)ne(ke+Je*(.15+bt*.28),wt+bt*.29*le,Fe+Ct*(.15+bt*.28),.39*le,.42*le,.39*le,ze);Ye(ke+Je*.92,wt+le*.87,Fe+Ct*.92,le*(.68+a(Be,b)*.42),Be+b,W)}Ye(ke,i+3.02*le,Fe,1.14*le,Be+7,W)}function it(ke,Fe,le,Be,W=["#2d4e3e","#386049","#477255","#244033","#568160"],ze="#5d4736"){ne(ke,i+1.5*le,Fe,.26*le,3*le,.26*le,ze);for(let b=0;b<7;b++){let Te=(1.88-b*.244)*le,Je=i+(1.22+b*.64)*le,Ct=W[b%3];ne(ke,Je,Fe,1.8*Te,.82*le,1.18*Te,Ct,0,!0),ne(ke,Je+.048,Fe,1.2*Te,.78*le,1.85*Te,Ct,0,!0);for(let wt=0;wt<10;wt++){let bt=wt*Math.PI/5+Be+b,fn=ke+Math.cos(bt)*Te*.81,Gt=Fe+Math.sin(bt)*Te*.81,ht=Te*(.32+.3*a(wt,Be,b));ne(fn,Je-a(Be,b,wt)*.24,Gt,ht,.49*le,ht,W[(wt+b)%W.length],0,!0)}}ne(ke,i+5.65*le,Fe,.32*le,.65*le,.32*le,W[2],0,!0)}function lt(ke,Fe,le=1,Be=0,W=["#fff1c7","#ff9c84","#ffc342"],ze=i){for(let b=0;b<3;b++){let Te=ke+(a(b,Be,2)-.5)*.58*le,Je=Fe+(a(b,3,Be)-.5)*.48*le,Ct=(.25+a(b,Be,4)*.27)*le,wt=ze+Ct;ne(Te,ze+Ct/2,Je,.043*le,Ct,.043*le,"#578446"),ne(Te-.058*le,ze+Ct*.44,Je,.17*le,.08*le,.103*le,"#90b349",Be+b);let bt=W[(b+Math.floor(Be))%W.length];ne(Te,wt,Je,.23*le,.1*le,.1*le,bt,0,!0),ne(Te,wt+.009,Je,.1*le,.104*le,.23*le,bt,0,!0),ne(Te,wt+.068*le,Je,.09*le,.058*le,.09*le,"#f8ad2e")}}function Ut(ke,Fe,le,Be,W=i,ze=Ie){let b=W+.11*le;ne(ke,b,Fe,le,.32*le,.85*le,ze[0],0,!0);for(let Te=0;Te<7;Te++){let Je=Te*2.4+Be,Ct=Te*le*.082,wt=(.28+a(Be,Te)*.28)*le,bt=(1.18-Te*.105)*wt;ne(ke+Math.sin(Je)*Ct,b+bt*.55,Fe+Math.cos(Je)*Ct,wt,bt,.89*wt,ze[1+Math.floor(a(Te,Be)*(ze.length-1))],0,!0)}}function Ve(ke){k.length&&e?.(X,k,A==="loft"?4.25:5.6);let Fe=new Tn({roughness:ke.roughness??.96,metalness:ke.metalness??.02});h.push(Fe);let le=new Zn(n,Fe,Math.max(1,I.length)),Be=new ot,W=new L,ze=new Kt,b=new L,Te=new Ge;I.forEach((ht,$t)=>{W.set(ht.x,ht.y,ht.z),b.set(ht.w,ht.h,ht.d),ze.setFromAxisAngle(tn.DEFAULT_UP,ht.angle),le.setMatrixAt($t,Be.compose(W,ze,b)),le.setColorAt($t,Te.set(ht.tint))}),le.count=I.length,le.castShadow=!0,le.receiveShadow=!0,le.computeBoundingSphere(),X.add(le),f.push(le);let Je=null,Ct=null,wt=null;if(V.length&&(Ct=new nn({color:"#ffffff",toneMapped:!1}),h.push(Ct),Je=new Zn(n,Ct,V.length),V.forEach((ht,$t)=>{W.set(ht.x,ht.y,ht.z),b.set(ht.w,ht.h,ht.d),ze.identity(),Je.setMatrixAt($t,Be.compose(W,ze,b)),Je.setColorAt($t,Te.set(ht.tint))}),Je.computeBoundingSphere(),X.add(Je),f.push(Je),A==="loft")){let ht=Je.instanceColor,$t=ht.array.slice();V.forEach((gn,yi)=>{gn.daylight&&Je.setColorAt(yi,Te.set(gn.daylight))});let mn=ht.array.slice(),rn;wt=gn=>{if(rn===gn)return;rn=gn;let yi={day:0,dawn:.28,dusk:.73,night:1}[gn];for(let Vn=0;Vn<mn.length;Vn++)ht.array[Vn]=at.lerp(mn[Vn],$t[Vn],yi);ht.needsUpdate=!0}}let bt=new Map;I.filter(ht=>ht.snowCap).forEach(ht=>{let $t=`${ht.x.toFixed(1)}:${ht.z.toFixed(1)}`;(!bt.has($t)||bt.get($t).y<ht.y)&&bt.set($t,ht)});let fn=new Tn({color:"#edf4f6",roughness:.96});h.push(fn);let Gt=new Zn(n,fn,Math.max(1,bt.size));[...bt.values()].forEach((ht,$t)=>{W.set(ht.x,ht.y+ht.h/2+.026,ht.z),b.set(ht.w*1.01,.064,ht.d*1.01),ze.identity(),Gt.setMatrixAt($t,Be.compose(W,ze,b))}),Gt.count=bt.size,Gt.receiveShadow=!0,Gt.computeBoundingSphere(),Gt.visible=!1,X.add(Gt),f.push(Gt),g[A]={group:X,mesh:le,material:Fe,glowMesh:Je,glowMat:Ct,setWindows:wt,lanterns:k,snowCaps:Gt,animated:O,textureKey:ke.textureKey,roughness:ke.roughness??.96,lawnTint:ke.lawnTint||"#ffffff",ambientParticleColor:ke.ambientParticleColor||"#ffe4a2",ambientAlwaysOn:!!ke.ambientAlwaysOn}}return{group:X,box:ne,glowBox:G,lanterns:k,animated:O,foundationBorder:Me,windowBox:ye,stoneLantern:ue,broadleafTree:Ue,pineTree:it,flowerCluster:lt,shrub:Ut,finalize:Ve}}{let A=S("classic");A.foundationBorder("#a09579","#8a836d");let X=["#d3b998","#e5cda8","#b3aaa0","#d9c8ac"];for(let G=7.2;G<19.5;G+=.54)for(let Me=-.2;Me<17;Me+=.49){let ye=l(G,Me);if(ye>1.24||o(G,Me,.1))continue;let Ie=ye>.96?.15+a(G,Me)*.21:.48+a(G,Me)*.05,Ye=X[Math.floor(a(G,Me,1)*X.length)];A.box(G,i+.028,Me,Ie,.076,Ie*.91,Ye,(a(G,Me,23)-.5)*.18,!0)}for(let G of[-1.25,1.25])A.box(9.2+G,i+1.35,3.3,.18,2.7,.18,"#7e5e40",0,!0),A.box(9.2+G,i+1.35,4.4,.18,2.7,.18,"#7e5e40",0,!0),A.box(9.2+G,i+2.72,3.85,.18,.18,1.5,"#8f6c49",0,!0);for(let G=0;G<5;G++)A.box(9.2,i+2.86,3.15+G*.35,3.1,.12,.14,"#9d7954",0,!0);for(let G=0;G<27;G++){let Me=7.84+G%9*.34,ye=3.24+Math.floor(G/9)*.54,ue=.33+a(G,78)*.29;if(A.box(Me,i+2.94,ye,ue,.21+ue*.23,ue,G%3?"#598342":"#87ae4b",0,!0),G%3!==0&&A.box(Me,i+3.16,ye,.21,.16,.21,G%2?"#db6883":"#ffa19e",0,!0),!(G<17))for(let Ie=0;Ie<2+a(G,2)*4;Ie++)A.box(Me+Math.sin(Ie)*.056,i+2.92-Ie*.17,ye+.22,.17,.21,.16,Ie%3?"#538044":"#d77796")}A.box(9.2,i+2.54,3.85,.05,.32,.05,"#4b3b2d"),A.glowBox(9.2,i+2.34,3.85,.21,.27,.21,"#ffe2a2"),A.lanterns.push([9.2,i+2.34,3.85]),A.box(9.2,i+2.46,3.85,.24,.05,.24,"#5d4834");let I=["#914852","#c55e77","#e78389","#f7aba1","#ffd1b2"],k=["#765a2f","#b5722b","#e9a735","#ffca49","#ffda72"],V=["#174144","#235852","#286957","#438567","#60965e"];for(let G=0;G<16;G++){let Me=-20+G%8*4.75,ye=-15-a(G,91)*6;A.broadleafTree(G<8?Me:ye,G<8?ye:Me,1.35+a(G,73)*.82,G+14,V)}for(let[G,Me,ye,ue,Ie]of[[-9.7,-4.8,1.22,1],[-5.7,-10.8,1.32,2],[-9.1,-9.2,1.55,11,V],[.3,-10.4,1.26,8],[5.7,-10.5,1.36,3,V],[8.9,-5.5,1.56,4],[-10.7,1.5,1.62,6,I],[-13.1,6.2,1.24,5],[13.1,-.4,1.58,9],[-8.8,4.6,.91,10],[7.8,-6.4,1.05,41,k],[-8.6,-1.1,1.06,42]])A.broadleafTree(G,Me,ye,ue,Ie);for(let G=0;G<72;G++){let Me=-10+G%24*.91,ye=7.72+a(G,44)*3.5,ue=G<24?Me:G<48?-ye:ye,Ie=G<24?-ye:Me;l(ue,Ie)<1.5||ue<-6&&Ie>5||A.shrub(ue,Ie,1.1+a(G,61)*1.75,G,i,G%3?void 0:V)}for(let G=0;G<55;G++){let Me=G<28,ye=Me?-6.38+G*.47:G<42?-6.72:6.73,ue=Me?6.59:-4.71+(G<42?G-28:G-42)*.8;if(!Me&&ye>0&&ue>-.9&&ue<3.23)continue;let Ie=.54+a(G,37)*.79,Ye=ye+(a(G,6)-.5)*.36,Ue=ue+(a(G,2)-.5)*.29;A.shrub(Ye,Ue,Ie,G),A.flowerCluster(Ye,Ue,.84+a(G,53)*.35,G,G%4?void 0:["#8f79d9","#e3c8ff","#b38bde"],i+.28*Ie),Me&&G%3===0&&A.shrub(ye,ue+.6,.54+a(G,52)*.6,G+30,i,V)}for(let[G,Me,ye]of[[-4.2,9.4,1.38],[.4,11.1,1.25],[5.3,8.68,.8],[11.56,6.4,1.48]])for(let ue=0;ue<12;ue++){let Ie=G+(a(ue,73)-.5)*3.7,Ye=Me+(a(ue,74)-.5)*2.3;A.shrub(Ie,Ye,ye*(.6+a(ue,47)),ue,i,ue%2?V:void 0),A.flowerCluster(Ie,Ye,1.15,ue,void 0,i+ye*.33)}for(let G=0;G<320;G++){let Me=a(G,1)*26-12,ye=a(G,2)*22-9;if(!(o(Me,ye,.62)||l(Me,ye)<1.25)){G%4===0&&A.flowerCluster(Me,ye,.61,G);for(let ue=0;ue<3;ue++){let Ie=.08+a(Me,ye,ue)*.15;A.box(Me+ue*.1,i+Ie/2,ye+ue%2*.09,.075,Ie,.088,ue%2?"#92ad58":"#577f48")}}}let O=-7.63,ne=6.94;A.box(O,i+.025,ne,2.45,.055,1.42,"#aaa58f",0,!0);for(let G=0;G<3;G++)A.box(O,i+.5,ne+(G-1)*.31,2.11,.095,.29,G%2?"#ad7550":"#cb9463",0,!0);for(let G of[-.91,.91])A.box(O+G,i+.65,ne-.41,.13,1.3,.13,"#674132"),A.box(O+G,i+.39,ne+.38,.13,.74,.13,"#674132"),A.box(O+G,i+.79,ne,.18,.09,.98,"#bd8453",0,!0);for(let G=0;G<3;G++)A.box(O,i+.86+G*.18,ne-.42,2.12,.136,.11,"#c58b5b",0,!0);A.box(O+.45,i+.63,ne,.58,.16,.61,"#cc6c4a",0,!0),A.stoneLantern(-5.64,7.24,1.24),A.stoneLantern(.05,7.16,1.04),A.stoneLantern(5.68,6.55,1.08),A.stoneLantern(7.24,-1.1,1.2),A.stoneLantern(-7.1,3.6,1.3),A.stoneLantern(-10.55,4.05,1),A.stoneLantern(8.55,2.1,.92),A.stoneLantern(11.95,11.45,.88),A.stoneLantern(-4.55,-5.35,.82),A.windowBox(-3.6,-4.78);for(let G of[-1,1]){let Me=G<0?-5.1:-2.05;for(let ye=0;ye<8;ye++){let ue=1.75+ye*.3,Ie=-4.65+(a(ye,G+80)-.5)*.05;A.box(Me+G*.03,ue,Ie,.15,.11,.07,ye%2?"#6f8b60":"#7e9a69",0,!0),ye%3===1&&A.box(Me+G*.02,ue+.06,Ie+.02,.11,.08,.06,"#d9b47e",0,!0)}}for(let G=0;G<13;G++){let Me=-10.5+G*1.48;if(A.box(Me,i+.54,-7.1,.11,1.08,.11,"#c2bfa6"),G<12)for(let ye of[.36,.77])A.box(Me+.74,i+ye,-7.1,1.47,.095,.085,"#d2ceb5",0,ye>.5)}A.finalize({textureKey:"meadow",roughness:.96,ambientParticleColor:"#ffe4a2"})}{let A=S("cabin");A.foundationBorder("#73795e","#5b624b");for(let I=-40;I<=40;I++)for(let k=-35;k<=35;k++){let V=I*.41,O=k*.41,ne=Ho(V,O);if(ne<-.36||ne>.21||V>6&&Math.abs(O-1.25)<1.2)continue;let G=a(I,k,12);if(G<.18)continue;let Me=.12+G*.32,ye=G>.75?"#747d6c":"#515f55";A.box(V,i+Me/2,O,.435,Me,.435,ye,0,!0),ne<=0&&G>.57&&(A.box(V,i+Me,O,.407,.085,.414,"#779a41",0,!0),G>.78&&A.shrub(V,O,.46,I,i+Me))}for(let[I,k]of[[-5.68,8.33],[-3.91,9.54],[-1.9,8.26],[.45,9],[9.15,4.47],[9.22,-.75]])for(let V=0;V<3;V++){let O=.51-V*.109;A.box(I+V*.28,i+.07,k-V*.18,O,O*.63,O,V?"#586460":"#8d968b",0,!0),A.box(I+V*.28,i+.054,k-V*.18+O*.49,O*1.1,.024,.065,"#c8f5e6")}for(let I=0;I<15;I++){let k=7.09+I*.337,V=i+.18+Math.sin(I/14*Math.PI)*.41;A.box(k,V,1.25,.324,.15,1.93,I%3?"#aa6a3e":"#bb8551",0,!0);for(let O of[.35,2.15])I%2===0&&(A.box(k,V+.236,O,.111,.829,.116,"#633c2a"),A.box(k,V+.67,O,.163,.088,.171,"#cc8944",0,!0)),A.box(k,V+.52,O,.349,.114,.128,"#864a2c",0,!0)}for(let[I,k,V,O]of[[-9.5,-5.2,1.35,1],[-6.2,-9.6,1.5,2],[-3.2,-10.8,1.3,3],[.8,-9.8,1.45,4],[5.2,-9.2,1.55,5],[9.8,-8.5,1.4,6],[-12.5,-1.8,1.45,7],[-11.2,3.8,1.25,8],[-14.8,8.2,1.35,9],[14.8,-3.5,1.45,10],[16.2,2.8,1.55,11],[14.5,8.5,1.35,12],[-16.5,-11.5,2,13],[-8.5,-16.5,2.1,14],[2.5,-17.5,2.2,15],[13.5,-14.5,2,16],[-19.5,1.5,1.85,17],[19.8,-7.2,1.9,18]])A.pineTree(I,k,V,O);A.broadleafTree(-7.6,-7.8,1.05,21,["#658852","#88a45c","#c8a45a","#527345","#a99953"],"#d7d0be"),A.broadleafTree(7.8,-6.2,.95,22,["#587d4b","#779759","#bd9852","#47693f"],"#d7d0be");let X=["#203d35","#2e5b40","#4a743f","#6d8e45","#8ba44d"];for(let I=0;I<38;I++){let k=-7.5+I*.41,V=6.25+a(I,7)*.68;A.shrub(k,V,.6+a(I,93)*.49,I,i,X),I%3===0&&A.flowerCluster(k,V,.76,I,["#ecc16b","#d7ddac","#ffa57b"],i+.25)}for(let I=0;I<32;I++){let k=I%2?-7.8:7.83,V=I*.46-8;k>0&&V>-.6&&V<2.97||Ho(k,V)>-.33||A.shrub(k,V,(k>0?.67:1.24)+a(I,117)*.72,I,i,X)}for(let[I,k]of[[-7.2,3.2],[-6.8,3.6],[-4.4,6.61],[2.4,6.97],[7.4,4.4],[-7.4,-3.2]])for(let V=0;V<3;V++){let O=I+V*.31,ne=k+V%2*.29,G=.47+a(V,k)*.43;A.box(O,i+G/2,ne,.112,G,.12,"#e6dec8"),A.box(O,i+G,ne,.38,.16,.38,"#d33e28",0,!0),A.box(O,i+G+.116,ne,.256,.112,.256,"#ef6941",0,!0),A.box(O+.054,i+G+.18,ne+.048,.082,.045,.071,"#fff3d8")}for(let I=0;I<3;I++)for(let k=0;k<5-I;k++){let V=-7.69+(k+I*.5)*.32,O=i+.17+I*.32;A.box(V,O,5.1,.315,.31,1.41,"#774332",0,!0),A.box(V,O,5.817,.25,.25,.035,"#c19961"),A.box(V,O,5.849,.108,.12,.033,"#965933")}A.stoneLantern(-3.1,6.81,1.23,"#64513a","#322824","#ffb147"),A.stoneLantern(4.7,6.89,1.3,"#64513a","#322824","#ffb147"),A.stoneLantern(-7.4,6.2,.95,"#7d8274","#4f4030","#ffd98a"),A.stoneLantern(7.7,-.4,.9,"#7d8274","#4f4030","#ffd98a"),A.stoneLantern(12.6,2.7,.9,"#7d8274","#4f4030","#ffd98a"),A.stoneLantern(-4.4,-5.6,.85,"#7d8274","#4f4030","#ffd98a"),A.windowBox(-3.6,-4.78,"#6f5036","#4c3624","#4c7548","#6f925b","#e8c488","#d78b72");for(let I=0;I<160;I++){let k=a(I,41)*30-15,V=a(I,42)*28-13;if(o(k,V,.7)||Ho(k,V)>-.18)continue;let O=.2+a(I,43)*.28;A.box(k,i+O/2,V,.22,O,.22,I%3?"#4b6f47":"#648653",a(I,44),!0),I%9===0&&A.flowerCluster(k,V,.65,I,["#f0dca8","#e5c19c","#d8e5b8"])}A.finalize({textureKey:"forest",roughness:.98,ambientParticleColor:"#c8f09c",ambientAlwaysOn:!0})}{let V=function(O,ne,G,Me,ye="#e7e2d5",ue="#ffffff"){let Ie=new en;Ie.position.set(O,i+.12,ne);let Ye=new Tn({roughness:.7});h.push(Ye);let Ue=[[0,.12,0,1.76,.35,.71,ye],[0,.28,0,1.99,.2,.74,"#a44332"],[0,.42,0,1.63,.1,.68,"#efd3a0"],[.035,1.5,0,.074,2.25,.074,"#8b6d4c"],[.24,2.54,0,.39,.139,.08,"#e6502c"]];for(let le=0;le<8;le++){let Be=.89-le*.107;Ue.push([.119+Be/2,.643+le*.239,0,Be,.24,.088,ue]),le<6&&Ue.push([-.06-Be*.44,.642+le*.239,0,Be*.88,.24,.088,le===1?"#297d98":"#f3cc87"])}let it=new Zn(n,Ye,Ue.length),lt=new ot,Ut=new L,Ve=new Kt,ke=new L,Fe=new Ge;Ue.forEach((le,Be)=>{Ut.set(le[0]*G,le[1]*G,le[2]*G),ke.set(le[3]*G,le[4]*G,le[5]*G),it.setMatrixAt(Be,lt.compose(Ut,Ve,ke)),it.setColorAt(Be,Fe.set(le[6]))}),it.castShadow=!0,Ie.add(it),A.group.add(Ie),f.push(it),A.animated.push({update(le){Ie.position.y=i+.034+Math.sin(le*1.4+Me)*.043,Ie.rotation.z=Math.sin(le*1.1+Me)*.06,Ie.rotation.y=Math.sin(le*.25+Me)*.15+.27}})},A=S("coastal");for(let O=-19;O<=19;O++)for(let ne=-16;ne<=16;ne++){let G=O*.49,Me=ne*.49,ye=jd(G,Me),ue=o(G,Me,.32)||G<-5&&G>-8.16&&Me>4.18&&Me<6.77;if(ye>.18&&!ue)continue;let Ie=ue||ye<-.95?.42:ye<-.24?.235:.133,Ye=ye<-.24?"#ebd19e":"#d3ac79";A.box(G,i+Ie/2,Me,.49,Ie,.49,Ie<.4?Ye:a(G,Me)>.5?"#e6e3d3":"#d6d4c3",0,!0)}A.foundationBorder("#dcdad0","#c9cfc7");for(let O=0;O<14;O++){let ne=7.1+O*.62;if(A.box(ne,i+.44,1.25,.52,.1,2.35,O%2?"#cbb28c":"#bfa37a",0,!0),O%3===0)for(let G of[-1.05,1.05])A.box(ne,i+.46,1.25+G,.16,1.12,.16,"#856a4c",0,!0),A.box(ne,i+1.04,1.25+G,.2,.08,.2,"#f4f2e8",0,!0)}for(let O of[-1.05,1.05])A.box(11.1,i+.86,1.25+O,8.2,.05,.05,"#dfd3b8");for(let O=-4.35;O<=4.4;O+=1.45)A.box(O,i+.78,-6.2,.24,.76,.24,"#f4f3ea",0,!0),O<4.2&&A.box(O+.72,i+1.12,-6.2,1.46,.12,.22,"#4e869c",0,!0);let[X,I]=oh;for(let O=-2;O<=2;O++)for(let ne=-2;ne<=2;ne++){let G=Math.hypot(O,ne);if(G>2.35)continue;let Me=.3+(2.5-G)*.34;A.box(X+O*.73,i+Me/2,I+ne*.73,.747,Me,.747,(O+ne)%2?"#7f8689":"#6c757a",0,!0)}for(let O=0;O<7;O++){let ne=1.3-O*.074;A.box(X,i+1.04+O*.526,I,ne,.53,ne,O%2?"#ca3935":"#fff2d5"),(O===2||O===4)&&A.box(X,i+1.04+O*.526,I+ne/2,.22,.3,.04,"#344e5c")}A.box(X,i+4.49,I,1.46,.143,1.46,"#34536a",0,!0),A.glowBox(X,i+4.89,I,.75,.64,.75,"#ffe898"),A.lanterns.push([X,i+4.89,I]);for(let O of[-1,1])for(let ne of[-.39,.39])A.box(X+O*.39,i+4.89,I+ne,.068,.68,.068,"#22455a");A.box(X,i+5.31,I,1.21,.23,1.21,"#bd3b35",0,!0),A.box(X,i+5.53,I,.74,.26,.74,"#d94d3b",0,!0),A.box(X,i+5.81,I,.19,.36,.19,"#34536a",0,!0);for(let[O,ne,G]of Wd)A.box(O,i+.65*G,ne,2.2*G,1.3*G,1.8*G,"#818a8e",.3,!0),A.box(O+.4*G,i+1.2*G,ne-.3*G,1.2*G,.9*G,1.2*G,"#949ca0",.2,!0);for(let[O,ne,G,Me]of[[-6.76,-3.62,.95,31],[-7.5,4.8,.9,32],[6.6,-4.24,1,33]])A.broadleafTree(O,ne,G,Me,["#58856d","#6e9a81","#85ab92","#476e5c"],"#9c8d74");let k=["#21535c","#328478","#54a17d","#76b092"];for(let O=0;O<23;O++){let ne=O*.49-5.27,G=6.57-.018*ne*ne;A.box(ne,i+.192,G,.49,.384,.61,"#dab988",0,!0),A.shrub(ne,G,.56+.32*a(O,74),O,i+.426,k),A.flowerCluster(ne,G,.86,O+70,["#ee4973","#fff0dd","#ee778e"],i+.58)}for(let O of[-3.67,3.92,6.8]){let ne=O>5?-1.42:6.37-.018*O*O;A.stoneLantern(O,ne,1.34,"#f3ebda","#28566a","#ffe5a2")}A.box(-7.1,i+.55,6.2,1.9,.12,.9,"#f3eee2",-.22,!0),A.box(-7.8,i+.78,6.05,.5,.42,.88,"#568fa4",-.22,!0),A.box(-6.6,i+1.45,6.36,.1,2.3,.1,"#c7ab82");for(let O=-3;O<=3;O++)for(let ne=-3;ne<=3;ne++){if(Math.hypot(O,ne)>3.3)continue;let G=Math.hypot(O,ne)*.08;A.box(-6.6+O*.34,i+2.65-G,6.36+ne*.34,.34,.1,.34,(Math.abs(O)+Math.abs(ne))%2?"#f6f2e8":"#4b8ea4",0,!0)}A.stoneLantern(7.8,-.35,.9,"#ebe8dc","#4a7f94","#ffe7a8"),A.stoneLantern(14.5,2.4,.85,"#ebe8dc","#4a7f94","#ffe7a8"),A.windowBox(-3.6,-4.78,"#5e8d9b","#3d6f84","#5c8c72","#7aa68d","#e37c8b","#f6f2e8"),V(-18.7,-9.35,.97,.4),V(5.46,-15.71,1.18,2.2,"#c86c5a","#faf5ea"),V(9.5,13.8,.92,4.1),A.finalize({roughness:.72,ambientParticleColor:"#e8fbff",ambientAlwaysOn:!0})}{let I=function(ue,Ie,Ye,Ue,it){let Ut=Math.floor(Ue/1.15);for(let Ve=0;Ve<Ut;Ve++){let ke=1-Ve/Ut,Fe=Ye*ke,le=i+.55+Ve*1.12,Be=Ve>Ut*.58;for(let W=-Fe;W<=Fe;W+=1.65)for(let ze=-Fe;ze<=Fe;ze+=1.65){if(Math.hypot(W,ze)>Fe*(.85+a(W+it,ze,Ve)*.28))continue;let Te=Be?a(W,ze,Ve)>.35?"#edf3f7":"#dbe6ee":Ve>Ut*.32?a(W,ze,Ve)>.5?"#7b8796":"#6a7788":a(W,ze,Ve)>.5?"#5b7167":"#4d635b";A.box(ue+W,le,Ie+ze,1.65*1.04,1.18,1.65*1.04,Te,0,Be)}}},A=S("french");for(let ue=-8.2;ue<=9.2;ue+=.92)for(let Ie=-7;Ie<=8.2;Ie+=.92){let Ye=Math.hypot((ue-.4)/8.8,(Ie-.5)/7.8)+(a(ue,Ie,25)-.5)*.14;if(Ye>1.03)continue;let Ue=Ye>.84?.28:.48,it=Ye>.88?"#8e96a1":a(ue,Ie)>.5?"#d8d1c2":"#cbc4b4";A.box(ue,i+Ue/2,Ie,.94,Ue,.94,it,0,!0)}A.foundationBorder("#d9d2c3","#c8c0b0");let X=["#243858","#2e515b","#447075","#6c9895"];for(let ue of[-4.8,-3.51,-.35,.94,2.23,3.52,4.81]){let Ie=6.57-ue*ue*.017;A.box(ue,i+.67,Ie,.18,.77,.23,"#ded4ba",0,!0),A.box(ue,i+1.086,Ie,.289,.107,.31,"#b19568",0,!0),A.shrub(ue+.164,Ie+.171,.82,ue,i+.33,X),A.flowerCluster(ue,Ie+.174,.867,ue+8,["#ffeaec","#cf80a3","#9898ff"],i+.56),!(ue===-3.51||ue===4.81)&&A.box(ue+.645,i+.963,Ie-.022*ue,1.31,.112,.169,"#eae0c8",.034*ue,!0)}for(let ue of[-2.72,3.43])A.stoneLantern(ue,6.94,1.52,"#e6dfd0","#7f684d","#ffe390");for(let ue=-7.2;ue<=7.4;ue+=1.2)A.box(ue,i+.82,-5.9,.22,.84,.22,"#eee7d8",0,!0),ue<7&&A.box(ue+.6,i+1.24,-5.9,1.22,.12,.26,"#f4ede0",0,!0);for(let ue=-5.4;ue<=6.2;ue+=1.25)A.box(-7.2,i+.82,ue,.22,.84,.22,"#eee7d8",0,!0),ue<5.6&&A.box(-7.2,i+1.24,ue+.62,.26,.12,1.26,"#f4ede0",0,!0);for(let ue=0;ue<6;ue++)A.box(7.2+ue*.55,i+.46,1.25,.5,.14,2.5,ue%2?"#ded7c7":"#d0c8b8",0,!0);A.box(9.6,i+.92,.45,.12,.95,.12,"#5c4b3c"),A.box(9.6,i+1.46,.45,.18,.18,.95,"#cfa75f",-.45),A.box(9.6,i+1.48,.9,.24,.24,.2,"#a98142",-.45),I(-16.5,-18.5,8.2,7.5,1),I(-3.2,-23.5,9.8,10.4,2),I(12.8,-19.5,8.8,12.5,3),I(-19.6,-3.25,7.2,7.32,4),I(15.7,-7.2,7.6,9.47,5);for(let[ue,Ie,Ye,Ue]of[[-7.2,-4.8,1.05,51],[-7.5,4.6,.95,52],[7.2,-5.2,1.1,53],[-5.2,-8.2,.85,54]])A.pineTree(ue,Ie,Ye,Ue,["#3a5a52","#4c6d63","#608174","#2f4a44"],"#675748");A.stoneLantern(-6.8,6.2,.95,"#e6dfd0","#9c876a","#ffe6b0"),A.stoneLantern(8.6,2.4,.9,"#e6dfd0","#9c876a","#ffe6b0"),A.stoneLantern(-4.2,-5.6,.85,"#e6dfd0","#9c876a","#ffe6b0"),A.windowBox(-3.6,-4.78,"#d9c7a9","#b59b77","#678572","#84a08b","#f3e8d8","#d7a6ab");let k=new Tn({color:"#f5f8fb",roughness:1,transparent:!0,opacity:.78,depthWrite:!1});h.push(k);let V=[];for(let ue=0;ue<42;ue++){let Ie=ue/42*Math.PI*2,Ye=10.8+a(ue,101)*14;V.push({x:Math.cos(Ie)*Ye,y:i+.08+(a(ue,102)-.37)*(Math.sin(Ie)>0?.94:2.2),z:Math.sin(Ie)*Ye,sx:3.4+a(ue,103)*3.8,sy:.7+a(ue,104)*.8,sz:2.2+a(ue,105)*2.6,speed:.2+a(ue,106)*.35,phase:a(ue,107)*6.28})}let O=new Zn(n,k,V.length);A.group.add(O),f.push(O);let ne=new ot,G=new L,Me=new Kt,ye=new L;A.animated.push({update(ue,Ie){k.color.set(Ie==="night"?"#5a7290":Ie==="dusk"?"#f4c8b6":Ie==="dawn"?"#f5e3d6":"#f5f8fb"),V.forEach((Ye,Ue)=>{G.set(Ye.x+Math.sin(ue*Ye.speed+Ye.phase)*1.4,Ye.y+Math.cos(ue*.3+Ye.phase)*.18,Ye.z),ye.set(Ye.sx,Ye.sy,Ye.sz),O.setMatrixAt(Ue,ne.compose(G,Me,ye))}),O.instanceMatrix.needsUpdate=!0}}),A.finalize({textureKey:"alpine",roughness:.92,ambientParticleColor:"#fff2d2",ambientAlwaysOn:!0})}function w(){let A=S("loft");Gm(A,a,e),A.finalize({textureKey:"city",roughness:.88,metalness:.06,ambientParticleColor:"#ffd892",ambientAlwaysOn:!0})}{let X=function(I,k,V,O){let ne=Math.floor(V/.65);for(let G=0;G<ne;G++)if(A.box(I,i+.32+G*.65,k,.14,.61,.14,G%2?"#698a52":"#77995e"),A.box(I,i+.62+G*.65,k,.17,.05,.17,"#93ad76"),G>ne-5)for(let Me=0;Me<4;Me++){let ye=O+Me*Math.PI/2+G;for(let ue of[.24,.52,.81])A.box(I+Math.cos(ye)*ue,i+.52+G*.65-ue*.32,k+Math.sin(ye)*ue,.437,.137,ue<.8?.315:.197,Me%2?"#588044":"#96ae50",-ye,!0)}},A=S("washitsu");A.foundationBorder("#9c9884","#8c8875");for(let I=0;I<11;I++){let k=7.4+I*.72,V=1.25+Math.sin(I*.55)*.9;A.box(k,i+.04,V,.58,.09,.48,I%2?"#8b8d83":"#7c7f76",I*.2,!0)}for(let I=-22;I<=26;I++)for(let k=10;k<=27;k++){let V=I*.405,O=k*.405,ne=Xd(V,O);if(ne<-.42||ne>.142||o(V,O,.3)||V>.79&&V<2.89)continue;let G=a(I,k,31),Me=.12+G*.29;A.box(V,i+Me/2,O,.401,Me,.399,G<.48?"#757e76":"#565e59",0,!0),ne<-.13&&G>.56&&A.shrub(V,O,.67,I,i+Me)}for(let[I,k,V]of[[-6.36,8.4,.97],[-5.79,8.07,.65],[-2.98,7.61,1.06],[-2.36,7.37,.62],[-1.05,9.25,.92],[3.8,8.4,.84],[7.85,6.96,1.24],[8.51,6.51,.85],[6.67,8.72,1]]){for(let O=-1;O<=1;O++){let ne=(O?.37:.57)*V;A.box(I,i+.063,k+O*.175*V,ne,.024,.182*V,"#619747")}if(!(V<.9)){for(let O of[-1,1])A.box(I+O*.087,i+.135,k,.129,.11,.13,"#f57d91"),A.box(I,i+.152,k+O*.09,.129,.122,.109,"#ffc0bb");A.box(I,i+.19,k,.1,.082,.096,"#ffcf5c")}}for(let I=0;I<=16;I++){let k=I/16,V=6.31+k*4.76,O=i+.237+2.03*k*(1-k);(I===0||I===16)&&A.box(1.82,i+.098,V,1.84,.196,.61,"#767569",0,!0),A.box(1.82,O,V,1.61,.159,.287,I%3?"#ac3723":"#c64628",0,!0);for(let ne of[1.06,2.58])I%4===0&&(A.box(ne,O+.255,V,.113,.817,.118,"#982f25"),A.box(ne,O+.688,V,.164,.126,.164,"#332e30",0,!0),A.box(ne,O+.776,V,.078,.077,.078,"#e7b451")),A.box(ne,O+.475,V,.127,.142,.324,"#d8502a",0,!0)}for(let I=0;I<30;I++){let k=-10.2+I%15*1.35,V=I<15?-7.21:-10.5;A.shrub(k,V,2.37,I)}for(let I=0;I<17;I++){let k=I*.701-6.9;(k<.5||k>3.14)&&A.shrub(k,6.14,.56+.44*a(I,29),I)}for(let I=0;I<42;I++){let k=I%3,V,O;k===0?(V=-10.5+a(I,61)*20,O=-7.2-a(I,62)*5.2):k===1?(V=-8.2-a(I,63)*4.6,O=-6+a(I,64)*13.5):(V=8.4+a(I,65)*4.5,O=-6.5+a(I,66)*5.2),X(V,O,3.8+a(I,67)*3.4,I)}A.broadleafTree(-10.7,1.23,1.34,77,["#b84f3f","#cc664b","#d98256","#9a3f34","#e3a26b"],"#5c4738"),A.broadleafTree(8.2,-5.56,1.38,78,["#b84f3f","#cc664b","#d98256","#9a3f34"],"#5c4738");for(let[I,k,V]of[[-3.34,6.25,.64],[-7.1,7.02,.9],[-8.2,7.2,1.15]])A.box(I,i+.36*V,k,1.1*V,.72*V,.85*V,"#777b74",.3,!0),A.box(I,i+.74*V,k,.8*V,.1*V,.62*V,"#658454",.3,!0);A.stoneLantern(-4.19,6.35,1.17,"#969688","#55564d","#ffdaa0"),A.stoneLantern(3.35,6.71,1.3,"#969688","#55564d","#ffdaa0"),A.stoneLantern(8.5,4.6,.95,"#a8a596","#7a796e","#ffdfa2"),A.stoneLantern(-7.4,5.4,1,"#a8a596","#7a796e","#ffdfa2"),A.stoneLantern(-4.5,-5.6,.88,"#a8a596","#7a796e","#ffdfa2"),A.windowBox(-3.6,-4.78,"#997b4c","#635b3e","#5d7d4b","#789862","#d96b52","#f0e2c6"),A.finalize({textureKey:"zen",roughness:.97,ambientParticleColor:"#ffdca0"})}let C=document.createElement("canvas");C.width=C.height=32;let P=C.getContext("2d"),H=P.createRadialGradient(16,16,1,16,16,15);H.addColorStop(0,"rgba(255,255,230,1)"),H.addColorStop(.35,"rgba(255,232,165,0.85)"),H.addColorStop(1,"rgba(255,210,120,0)"),P.fillStyle=H,P.fillRect(0,0,32,32);let q=new ii(C),F=42,ie=[],oe=[],ae=new Float32Array(F*3);for(let A=0;A<F;A++){let X,I,k=0;do A<18?(X=-7+a(A,61)*16,I=6.8+a(A,62)*6.5):A<30?(X=-14+a(A,63)*8,I=-5+a(A,64)*14):(X=6.8+a(A,65)*8,I=-4+a(A,66)*14);while(o(X,I,.5)&&++k<12);let V=i+.55+a(A,67)*2.1;ie.push(X,V,I),oe.push(a(A,68)*Math.PI*2),ae[A*3]=X,ae[A*3+1]=V,ae[A*3+2]=I}let se=new Tt;se.setAttribute("position",new Mn(ae,3).setUsage(Zc));let re=new Lr({map:q,color:"#ffe4a2",size:4.8,sizeAttenuation:!1,transparent:!0,opacity:.85,depthWrite:!1,blending:cs}),ce=new ns(se,re);ce.frustumCulled=!1,ce.visible=!1,t.add(ce),x.push(se),h.push(re);function ge(A){let X=se.attributes.position;for(let I=0;I<F;I++){let k=oe[I];X.array[I*3]=ie[I*3]+Math.sin(A*.45+k)*.42,X.array[I*3+1]=ie[I*3+1]+Math.sin(A*.62+k*1.7)*.24,X.array[I*3+2]=ie[I*3+2]+Math.cos(A*.38+k*2.1)*.36}X.needsUpdate=!0,re.opacity=.55+.3*Math.sin(A*.9)}let Q=new Tn({color:"#9fbcc3",roughness:.18,metalness:.12,transparent:!0,opacity:.58});h.push(Q);let de=[[8.7,6.5,.8],[10.9,10.6,1.1],[7.7,3.2,.7],[-8.2,6.9,1.2],[3.8,8.8,.7],[-4.5,9.8,.9],[11.8,-.7,1.1],[-8.7,-.9,.8],[13,7.6,.9],[5.2,-6.2,.8]],_e=new Zn(n,Q,de.length*3),He=new ot,be=new L,Ne=new Kt,Se=new L;de.forEach(([A,X,I],k)=>{for(let V=0;V<3;V++)be.set(A+(V-1)*.23*I,i+(l(A,X)<1.1?.064:.015),X+V%2*.17),Se.set((V===1?1.25:.75)*I,.01,.42*I),_e.setMatrixAt(k*3+V,He.compose(be,Ne,Se))}),_e.computeBoundingSphere(),t.add(_e),f.push(_e);let Pe=new Tn({color:"#edf3ef",roughness:1,transparent:!0,opacity:.66,depthWrite:!1});h.push(Pe);let De=new Zn(n,Pe,15);[[-19,9.5,-27],[-3,12.5,-32],[19,11.2,-25]].forEach(([A,X,I],k)=>{for(let V=0;V<5;V++)be.set(A+(V-2)*1.7,X+V%2*.55,I+V%3*.35),Se.set(3,.58+a(k,V)*.55,1.6),De.setMatrixAt(k*5+V,He.compose(be,Ne,Se))}),De.computeBoundingSphere(),t.add(De),f.push(De);let qe=new nn({color:"#d6e7f1",transparent:!0,opacity:.6,depthWrite:!1});h.push(qe);let Ze=new Zn(n,qe,640);Ze.instanceMatrix.setUsage(Zc),Ze.frustumCulled=!1,t.add(Ze),f.push(Ze);let U=new L(0,0,1),D=Array.from({length:640},(A,X)=>{let I,k,V=0;do I=a(X,11,V)*40-19,k=a(X,12,V++)*40-17;while(o(I,k,.8));return{x:I,z:k,phase:a(X,13),size:.72+a(X,14)*.55}}),$="clear",Y="day",R="classic",z=0,K=0;function ee(A){let X=$==="snow",I=X?.072:$==="storm"?.94:.66;for(let k=0;k<K;k++){let V=D[k],O=(V.phase+A*I)%1;be.set(V.x+(X?Math.sin(A*.8+k)*.18:0),i+.06+(1-O)*10.5,V.z),X?(Se.setScalar(.066*V.size),Ne.setFromAxisAngle(tn.DEFAULT_UP,A*.22+k)):(Se.set(.017,($==="storm"?.52:.35)*V.size,.017),Ne.setFromAxisAngle(U,-.12)),Ze.setMatrixAt(k,He.compose(be,Ne,Se))}Ze.instanceMatrix.needsUpdate=!0}function xe(){let A=g[R]||g.classic;for(let[ye,ue]of Object.entries(g))ue.group.visible=ye===R;let X=$==="snow",I=["rain","storm"].includes($),k=Y==="night",V=["cloudy","rain","storm","snow","mist"].includes($),O=R==="coastal",ne=R==="loft";y.position.y=ne?-10.5:i,s.setWorld(R,A,Y,$,z),y.visible=!O,v.map=X?p.snow:p[A.textureKey]||null,v.needsUpdate=!0;let G=X?"#ffffff":I?"#a2b9bc":$==="mist"?"#d7e2db":k&&R==="french"?"#6c7f99":k&&ne?"#4e5663":A.lawnTint;v.color.set(G),v.roughness=I?.62:.96,A.material.color.set(I?"#b5c5ca":"#ffffff"),A.material.roughness=I?Math.max(.55,A.roughness-.25):A.roughness,A.snowCaps.visible=X,A.glowMesh&&(A.glowMesh.visible=!0,A.glowMat.color.set(k||ne?"#ffffff":Y==="dusk"?"#fff2d8":"#d8d0be"),A.setWindows?.(Y)),_e.visible=I&&!O,_e.position.y=ne?-10.5-i:0,De.visible=V||R==="french",Pe.color.set(k?"#748799":$==="storm"?"#8c9da7":$==="rain"?"#becdd2":Y==="dusk"?"#f2cfc0":"#e9f0f0"),Pe.opacity=$==="mist"?.35:.68,K=X?240:$==="storm"?640:I?430:0,Ze.visible=K>0,Ze.count=K,qe.color.set(X?"#ffffff":k?"#b1c5df":"#d6e7f1"),qe.opacity=X?.9:$==="storm"?.63:.5,re.color.set(A.ambientParticleColor);let Me=!["rain","storm","snow"].includes($);ce.visible=Me&&(Y==="night"||Y==="dusk"||A.ambientAlwaysOn),A.animated.forEach(ye=>ye.update(z,Y)),ee(z)}function ve(A){A==="loft"&&!g.loft&&w();let X=Object.hasOwn(g,A)?A:"classic";X===R&&g[X].group.visible||(R=X,xe())}function te(A,X){$=A,Y=X,xe()}return ve("classic"),te("clear","day"),{setWorld:ve,setWeather:te,captureWater:s.capture,tick(A){let X=g[R]||g.classic,I=X.animated.length>0,k=s.tick(A);return!K&&!ce.visible&&!I&&!k?!1:(z=A,K&&ee(A),ce.visible&&ge(A),I&&X.animated.forEach(V=>V.update(A,Y)),!0)},getState(){let A=g[R]||g.classic;return{worldStyle:R,condition:$,light:Y,particles:K,elapsed:z,snowCover:A.snowCaps.visible,wetGround:_e.visible,clouds:De.visible,fireflies:ce.visible}},dispose(){t.removeFromParent(),s.dispose(),f.forEach(A=>A.dispose()),x.forEach(A=>A.dispose()),h.forEach(A=>A.dispose()),Object.values(p).forEach(A=>A.dispose()),q.dispose()}}}function Xm(r,e){let t=r.getContext();if(!r.extensions.has("EXT_color_buffer_float"))return null;let n=d=>t.getInternalformatParameter(t.RENDERBUFFER,d,t.SAMPLES)?.includes(4);if(!n(t.RGBA16F)||!n(t.DEPTH_COMPONENT24))return null;let i=new bn(1,1,{type:xi,samples:4,depthTexture:new Wi(1,1,Ii)}),s=new Tt;s.setAttribute("position",new tt([-1,-1,0,3,-1,0,-1,3,0],3));let a=new Re,o=new Hn({depthWrite:!1,depthTest:!1,uniforms:{frameColor:{value:i.texture},frameDepth:{value:i.depthTexture},pixels:{value:a},viewToWorld:{value:e.matrixWorld},invProjection:{value:e.projectionMatrixInverse},focus:{value:1},aperture:{value:1}},vertexShader:`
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
        float z = texture2D(frameDepth, uv).r;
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
          total += texture2D(frameColor, vUv + offset).rgb;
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
        vec3 color = texture2D(frameColor, vUv).rgb;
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
    `}),c=new At(s,o);c.frustumCulled=!1;let l=new Nr;return{render(d,p,_,v){r.getDrawingBufferSize(a),i.setSize(a.x,a.y),o.uniforms.focus.value=p;let y=["loft","coastal","cabin","washitsu"].includes(v);o.uniforms.aperture.value=_?0:y?.59:1,r.setRenderTarget(i);try{r.render(d,e)}finally{r.setRenderTarget(null)}r.render(c,l)},dispose(){i.dispose(),s.dispose(),o.dispose()}}}window.PrivateCompanionHomeRoom3D=(()=>{let r=new WeakMap,e={calendar:{label:"生活日历",target:[-5.2,2.4,-2.85],position:[3.1,5.4,5.1],fov:38},desk:{label:"日记与便签",target:[-3.7,1.35,-3.25],position:[2.3,6.4,4.5],fov:36},shelf:{label:"故事书架",target:[-4.8,1.9,-.3],position:[5.2,4.8,5.8],fov:37},wardrobe:{label:"衣柜 · 房间陈设",target:[-.25,1.9,-3.2],position:[5.9,4.6,6.3],fov:35},bed:{label:"睡眠与梦境",target:[3.8,.9,-2.1],position:[9.4,6.1,6.3],fov:36},radio:{label:"见闻电台",target:[-4.8,1,3],position:[3.5,3.7,9.1],fov:36},garden:{label:"慢慢成长",target:[4.35,.9,2.95],position:[9.9,4.3,10.5],fov:34},game:{label:"游戏伴侣"},image:{label:"生图工作室"},together:{label:"在一起"},art:{label:"相框与照片"}},t={desk:"窗边书桌",shelf:"故事书架",wardrobe:"衣柜",bed:"床与床头柜",radio:"电台边柜",garden:"阶梯花架",lounge:"阅读扶手椅",readingLamp:"落地灯",stool:"茶几",rug:"编织地毯",game:"游戏伴侣摆件",image:"生图摆件",together:"在一起电话",calendar:"生活挂历",art:"植物装饰画"},n={floor:"地面","back-wall":"后墙","left-wall":"左墙"},i=["back-wall","left-wall"],s={game:{chess:{label:"双人棋桌",surfaces:["floor"]},arcade:{label:"复古街机",surfaces:["floor"]},console:{label:"游戏挂屏",surfaces:i}},image:{camera:{label:"三脚架相机",surfaces:["floor"]},instant:{label:"拍立得展台",surfaces:["floor"]},gallery:{label:"照片挂架",surfaces:i}},together:{telephone:{label:"转盘电话柜",surfaces:["floor"]},wallPhone:{label:"壁挂电话",surfaces:i}},calendar:{calendar:{label:"便签挂历",surfaces:i}},art:{botanical:{label:"植物装饰画",surfaces:i}}},a={minX:-5.62,maxX:5.7,minZ:-4.2,maxZ:5.46,wallTop:4.65,lowWallTop:1.38,lowWallStart:1.62},o={oak:"原木日常",cream:"奶油轻居",ink:"墨蓝复古",rattan:"日式藤编",walnut:"胡桃中古",loft:"工业拼搭",blossom:"樱色软装",nordic:"北欧几何"},c=["rattan","walnut","loft","blossom","nordic"],l={oak:{note:"温润木色，保留熟悉的生活细节。",models:["窗边书桌","开放书格","竖纹双门柜","木栅床头","格栅边柜","阶梯花架","木扶手阅读椅","层叠布罩灯","编织矮茶几","椭圆织毯"]},cream:{note:"浅色饰面和饱满轮廓，让角落更轻柔。",models:["浅木围板桌","错层书格","素面分格柜","三片软包床","浅色包边柜","方柱花架","宽背软椅","方筒布罩灯","奶油方茶几","奶油条纹毯"]},ink:{note:"墨蓝与暖金搭配，点缀复古细节。",models:["金属脚书桌","宽檐书架","金线双门柜","高低栅格床","金边收音柜","细脚花架","高背阅读椅","锥形层叠灯","金脚矮茶几","墨蓝织纹毯"]},rattan:{note:"藤编格纹、细木框与竹节，带一点庭院气息。",models:["藤编抽屉桌","竹格书架","藤芯双门柜","藤编屏风床","藤编唱片柜","竹梯花架","藤背休闲椅","竹编宫灯","藤篮茶几","流苏草编毯"]},walnut:{note:"深胡桃木、收分轮廓与黄铜细节。",models:["中古抽屉桌","胡桃分区书柜","雕线胡桃柜","翼形木床头","中古唱片柜","胡桃陈列架","翼背扶手椅","琥珀蘑菇灯","椭圆双层茶几","复古菱格毯"]},loft:{note:"深色钢架、铆钉和交叉撑杆，结构清晰利落。",models:["钢架工作台","桁架书架","铆钉储物柜","钢管框架床","铆钉器材柜","钢架植物台","悬臂框架椅","折臂工作灯","框架工作茶几","拼色方格毯"]},blossom:{note:"樱粉软包和花瓣轮廓，配细腻的浅色木脚。",models:["樱色梳写桌","花瓣顶书架","花窗双门柜","花瓣软包床","樱色小边柜","花瓣托盘架","花瓣靠背椅","花苞落地灯","花瓣矮茶几","花朵簇绒毯"]},nordic:{note:"白蜡木、鼠尾草绿与几何留白，轻巧通透。",models:["A 字支架桌","几何分格架","拼色平板柜","三角拼板床","拼色几何柜","A 字花架","曲折木框椅","三脚折纸灯","三脚圆茶几","山形几何毯"]}},d={rattan:{wood:"#c6a16a",edge:"#876740",accent:"#91a17a",dark:"#596d4d",light:"#d6c59c",fabric:"#cebd92",rose:"#bb8765"},walnut:{wood:"#76503a",edge:"#48392f",accent:"#986d46",dark:"#543f34",light:"#bc996e",fabric:"#ad845f",rose:"#ba754f"},loft:{wood:"#b49a79",edge:"#38474b",accent:"#72888a",dark:"#3d4e53",light:"#b9c4bf",fabric:"#879b98",rose:"#c68a50"},blossom:{wood:"#e1c6ad",edge:"#a48a7c",accent:"#d99fac",dark:"#9c6c80",light:"#f0c6ca",fabric:"#e2b1bc",rose:"#b66f89"},nordic:{wood:"#d0b589",edge:"#786e58",accent:"#91a899",dark:"#506b63",light:"#e4eadb",fabric:"#adc2b5",rose:"#c29569"}},p={classic:{label:"庭院木屋",materials:"暖木花庭 · 绿墙裙 · 拱架花园",note:"熟悉且温润的原木小屋，窗外是花架、石径与漫步的阳光。"},cabin:{label:"森林木屋",materials:"深林松杉 · 溪流木桥 · 外露木梁",note:"隐于深林松涛与林间溪畔的横木小屋，窗外萤光点点。"},coastal:{label:"海畔白屋",materials:"碧海灯塔 · 蓝白花砖 · 百叶窗",note:"坐落海角崖边的白灰小屋，木栈道伸向波光粼粼的海面。"},french:{label:"山巅云屋",materials:"雪峰云海 · 法式线板 · 拱形观景窗",note:"云海与雪峰环绕的山巅石台，晨昏时分云雾在窗沿流动。"},loft:{label:"城市天台",materials:"天际霓虹 · 红砖原木 · 钢格窗",note:"从花栏边望向街区，水塔和信号塔之间，写字楼的灯随着暮色亮起。"},washitsu:{label:"竹林和室",materials:"竹影红枫 · 枯山水 · 榻榻米纸窗",note:"细木格与柔光纸窗，窗外是竹林、锦鲤池与静谧枯山水。"}},_={washitsu:{wall:"#e4dfc9",lower:"#d2c9aa",wood:"#a88855",edge:"#635b3e",accent:"#788369",floor:["#b7b185","#c9c39a","#c1bb90"]},loft:{wall:"#ad5f47",lower:"#994d3a",wood:"#99694b",edge:"#313c4c",accent:"#ba8152",floor:["#b18a68","#be936d","#a87955"]},french:{wall:"#f2e9da",lower:"#e4d8c2",wood:"#d9c7a9",edge:"#b59b77",accent:"#b8b89e",floor:["#bf9870","#d1b18b","#c8a67f"]},coastal:{wall:"#f0f0df",lower:"#e3e9dd",wood:"#5e8d9b",edge:"#3d6f84",accent:"#74a0ad",floor:["#e5dfc7","#f0e9d6","#dcd5bd"]},cabin:{wall:"#b28b60",lower:"#ac8056",wood:"#7e5c3f",edge:"#543f30",accent:"#799079",floor:["#b88d5f","#c6a173","#ac8257"]}},v={classic:{sky:{day:"#c7d6d8",dawn:"#e0dacc",dusk:"#dcc8bb",night:"#253a49"},fog:[27,66],hemiSky:{day:"#e9f2ef",dawn:"#e9e2d9",dusk:"#f0d8cf",night:"#b6cce6"},hemiGround:{day:"#6d5c46",dawn:"#6b5a4a",dusk:"#6d5347",night:"#4d4a55"},sunColor:{day:"#ffe0b0",dawn:"#ffd9a3",dusk:"#ffb27a",night:"#a8c9ef"},sunScale:1,hemiScale:1,fillTint:"#cfe3e7",rimTint:"#c9e0e2",lampBoost:1,exposure:1.05},cabin:{sky:{day:"#9cb5a4",dawn:"#c8d0be",dusk:"#9e9888",night:"#172926"},fog:[18,50],hemiSky:{day:"#c5ded0",dawn:"#dbe2ce",dusk:"#d7c9b3",night:"#82ada2"},hemiGround:{day:"#44543c",dawn:"#4c5640",dusk:"#4d4234",night:"#29352b"},sunColor:{day:"#f3e7b8",dawn:"#ffe0a8",dusk:"#f4a86e",night:"#8ec4be"},sunScale:.78,hemiScale:.94,fillTint:"#9ec2b0",rimTint:"#a8cfba",lampBoost:1.42,exposure:1.02},coastal:{sky:{day:"#a6d4e6",dawn:"#ebd9cd",dusk:"#e6b39c",night:"#1c334b"},fog:[30,82],hemiSky:{day:"#dff4ff",dawn:"#f7e5d9",dusk:"#f7cbb6",night:"#9ec4ea"},hemiGround:{day:"#528a99",dawn:"#6d7b85",dusk:"#78696c",night:"#2c4c63"},sunColor:{day:"#fff0cb",dawn:"#ffdbad",dusk:"#ff9b6b",night:"#b4d6ff"},sunScale:1.12,hemiScale:1.08,fillTint:"#a6dce8",rimTint:"#b8e6f2",lampBoost:.95,exposure:1.08},french:{sky:{day:"#bed4e8",dawn:"#e9d7d3",dusk:"#d8b4bc",night:"#1d2942"},fog:[24,72],hemiSky:{day:"#e8f2fc",dawn:"#f7e4df",dusk:"#efd0d5",night:"#a8bee6"},hemiGround:{day:"#8e99a6",dawn:"#8f848c",dusk:"#827380",night:"#434c63"},sunColor:{day:"#fff4dc",dawn:"#ffd8c2",dusk:"#ffab8f",night:"#bfd4ff"},sunScale:1.08,hemiScale:1.04,fillTint:"#d4e3f5",rimTint:"#e2eeff",lampBoost:1.08,exposure:1.07},loft:{sky:{day:"#88b7e4",dawn:"#f2b2aa",dusk:"#875fa5",night:"#463877"},fog:[21,53],hemiSky:{day:"#d4dde6",dawn:"#e8d6d8",dusk:"#b6a9cf",night:"#7b91c4"},hemiGround:{day:"#585a64",dawn:"#625861",dusk:"#5a4d5c",night:"#33364a"},sunColor:{day:"#ffe2be",dawn:"#ffcaa6",dusk:"#ff8c66",night:"#8cb3e8"},sunScale:.95,hemiScale:1.04,fillTint:"#adc1ef",rimTint:"#f694ad",lampBoost:1.28,exposure:1.08},washitsu:{sky:{day:"#c7d4ca",dawn:"#e3dcd0",dusk:"#d5bfb2",night:"#1e2e30"},fog:[20,56],hemiSky:{day:"#e5eee6",dawn:"#eee6d8",dusk:"#ebd4c4",night:"#9ab8be"},hemiGround:{day:"#6b6e56",dawn:"#6c6554",dusk:"#67574c",night:"#3b4340"},sunColor:{day:"#ffebc4",dawn:"#ffe0b2",dusk:"#f5aa7a",night:"#a6c5cc"},sunScale:.88,hemiScale:1,fillTint:"#c8ddd2",rimTint:"#d5e4d8",lampBoost:1.25,exposure:1.03}},y={classic:"classic",courtyard:"classic",forest:"cabin",cabin:"cabin",ocean:"coastal",sea:"coastal",coastal:"coastal",mountain:"french",peak:"french",french:"french",city:"loft",urban:"loft",loft:"loft",zen:"washitsu",bamboo:"washitsu",washitsu:"washitsu"},x=[{label:"01 / 越过屋檐 · 俯冲入室",points:[[0,18,2],[8,12,10],[6,5,9],[3,2.3,6]],target:[0,1,0],fovs:[46,50,58,64],bank:-.075,seconds:8},{label:"02 / 桌沿掠影 · 推拉变焦",anchor:"desk",points:[[2.5,2.1,4.1],[1.2,1.8,2.8],[-.4,2.7,2.9],[-1,4.6,4.8]],target:[0,1.4,.1],fovs:[50,67,54,36],bank:.045,seconds:8},{label:"03 / 书脊长廊 · 横移掠过",anchor:"shelf",points:[[-2,2.5,4.3],[0,1.85,3.6],[2.3,2.7,4]],target:[0,1.8,.1],fovs:[55,62,49],bank:-.035,seconds:7},{label:"04 / 床边低语 · 半环绕升起",anchor:"bed",points:[[-.7,1.8,4.5],[-1.8,2.4,4.1],[-2.8,3.5,2.8],[-1.6,6,1.4]],target:[0,.9,0],fovs:[59,57,50,43],bank:.075,seconds:8},{label:"05 / 叶间光线 · 低位环绕",anchor:"garden",points:[[2.4,1.7,3],[0,2.1,3.1],[-2.1,1.7,2.2],[-2.4,3.8,.6]],target:[0,1,0],fovs:[55,63,58,46],bank:-.06,seconds:7},{label:"06 / 一间生活 · 螺旋拉远",points:[[0,8,7],[-1,16,9],[12.9,12.2,15.1]],target:[0,1.15,0],fovs:[48,44,38],bank:.06,seconds:7}],h={wood:"#ad6a40",edge:"#684032",oak:"#cea06b",cream:"#f6e7ca",paper:"#fff4d8",teal:"#397c79",tealLight:"#8ab6a1",tealDark:"#234c4c",rose:"#d15b42",mustard:"#eca638",navy:"#384969",green:"#458052",leaf:"#a6bf5d",dark:"#2b3036",brass:"#efb754"},f=(S,w,C)=>{let P=parseInt(S.slice(1),16),H=parseInt(w.slice(1),16),q=F=>Math.round((P>>F&255)*(1-C)+(H>>F&255)*C);return"#"+(q(16)<<16|q(8)<<8|q(0)).toString(16).padStart(6,"0")};function g(S,w={}){var Cp;let C=structuredClone(e),P={...t},H=structuredClone(s),q=new Map,F=new Map,ie=new Map,oe={},ae=new Set,se=new Set,re=0,ce=0,ge=null,Q=new ao,de=new hn(38,1,.1,110),_e=new th({antialias:!0,powerPreference:"high-performance"});_e.setPixelRatio(Math.min(window.devicePixelRatio||1,1.65)),_e.shadowMap.enabled=!0,_e.shadowMap.type=ls,_e.shadowMap.autoUpdate=!1,_e.shadowMap.needsUpdate=!0,_e.outputColorSpace=on,_e.toneMapping=Uo,_e.toneMappingExposure=1.05;let He=Xm(_e,de);S.replaceChildren(_e.domElement),_e.domElement.setAttribute("aria-label","体素小屋。可拖动旋转、滚轮缩放，也可使用下方家具按钮浏览内容。");let be=new rh(de,_e.domElement);be.enableDamping=!0,be.dampingFactor=.085,be.enablePan=!1,be.minDistance=1.5,be.maxDistance=36,be.minPolarAngle=.06,be.maxPolarAngle=Math.PI*.49,be.minAzimuthAngle=-.17,be.maxAzimuthAngle=Math.PI*.59;let Ne=new En(1,1,1),Se=new Tn({roughness:.79,metalness:.015,fog:!1}),Pe=new Tn({roughness:1,emissive:"#ffad45",fog:!1}),De=new nn({color:"#fff2be",toneMapped:!1,fog:!1}),qe=document.createElement("canvas");qe.width=qe.height=64;let Ze=qe.getContext("2d"),U=Ze.createRadialGradient(32,32,0,32,32,32);for(let[u,m]of[[0,1],[.12,.7],[.32,.28],[.65,.06],[1,0]])U.addColorStop(u,`rgba(255,255,255,${m})`);Ze.fillStyle=U,Ze.fillRect(0,0,64,64);let D=new ii(qe),$=[];function Y(u,m,E,M="#ff9d40"){let T=new Tt;T.setAttribute("position",new tt(m.flat(),3));let J=new Lr({map:D,color:M,size:E,transparent:!0,opacity:0,blending:cs,depthWrite:!1,toneMapped:!1,fog:!1});J.onBeforeCompile=j=>{j.uniforms.haloOffset={value:E*.07},j.vertexShader=`uniform float haloOffset;
`+j.vertexShader.replace("#include <project_vertex>",`
          vec4 mvPosition = modelViewMatrix * vec4(transformed, 1.0);
          mvPosition.xyz -= normalize(mvPosition.xyz) * haloOffset;
          gl_Position = projectionMatrix * mvPosition;
        `)};let B=new ns(T,J);B.renderOrder=4,u.add(B),$.push(B)}let R=document.createElement("canvas");R.width=R.height=128;let z=R.getContext("2d"),K=z.createRadialGradient(64,64,5,64,64,64);K.addColorStop(0,"rgba(0,0,0,.97)"),K.addColorStop(.48,"rgba(0,0,0,.81)"),K.addColorStop(.75,"rgba(0,0,0,.32)"),K.addColorStop(1,"rgba(0,0,0,0)"),z.fillStyle=K,z.fillRect(0,0,128,128);let ee=new ii(R),xe=new nn({map:ee,color:"#2c2118",transparent:!0,depthWrite:!1,toneMapped:!1,fog:!1}),ve=new kn(1,1),te=new yn(new L(0,-1,0),-1.05),A=_e.clippingPlanes.slice(),X=_e.shadowMap.enabled,I=1,k=new Map,V=[],O={},ne=[],G={},Me={},ye={},ue={},Ie=new ot,Ye=new Kt,Ue=new L,it=new L,lt=new Ge,Ut=0;function Ve(u,m=0,E=0,M=0,T=0,J=Q){let B=new en;return B.position.set(m,E,M),B.rotation.y=T,B.userData.station=u,J.add(B),B}function ke(u){let m=u.userData.station,E=Ve(m,0,0,0,0,u);return(Me[m]||(Me[m]=[])).push(E),E}let Fe=Ve(""),le=Ve(""),Be=Ve(""),W=Ve(""),ze=Ve("");function b(u,m,E,M,T,J,B,j=h.oak,fe=0,Ae=0){k.has(u)||k.set(u,[]),k.get(u).push({x:m,y:E,z:M,w:T,h:J,d:B,tint:j,ry:fe,rz:Ae}),Ut++}function Te(u,m,E,M,T,J){b(u,m,E,M,T,T,T,J)}function Je(u,m,E,M,T=1,J=h.rose,B=null){for(let j=0;j<4;j++){let fe=(.36+j*.055)*T;b(u,m,E+(.08+j*.13)*T,M,fe,.13*T,fe,j===3?h.cream:J)}b(u,m,E+.54*T,M,.43*T,.024*T,.43*T,h.edge);for(let j=0;j<7;j++){let fe=j*2.4,Ae=.72+j%3*.22,Z=Math.cos(fe)*.34,me=Math.sin(fe)*.34;for(let st=0;st<5;st++){let we=st/4;b(u,m+Z*we*T,E+(.57+Ae*we*.51)*T,M+me*we*T,.086*T,.18*T,.088*T,h.tealDark)}let et=E+(.48+Ae*.64)*T;for(let st=0;st<3;st++){let we=m+Z*T,Le=M+(me+.025)*T;if(b(u,we,et+st*.085*T,Le,.205*T,.13*T,.18*T,st===2?h.leaf:h.green),st===1)for(let We of[-1,1])Te(u,m+(Z+We*.1)*T,et+.085*T,Le,.13*T,h.green)}!B||j%3===0||(b(u,m+Z*T,et+.18*T,M+(me+.025)*T,.26*T,.088*T,.177*T,B),b(u,m+Z*T,et+.206*T,M+(me+.025)*T,.1*T,.058*T,.1*T,h.mustard))}}function Ct(u,m,E,M,T,J=.64,B=.16){b(u,m,E+J/2,M,B,J,.43,T),b(u,m,E+J/2,M+.221,B*.62,.024,.012,h.brass),b(u,m,E+J-.09,M+.221,B*.72,.022,.012,h.paper),b(u,m,E+J-.015,M,B*.7,.018,.38,h.paper)}function wt(u,m,E,M,T=1){b(u,m,E+.06*T,M,.48*T,.12*T,.48*T,h.brass),b(u,m,E+.4*T,M,.075*T,.65*T,.075*T,h.edge);let J=Ve(u.userData.station,m,E,M,0,u);J.userData.material=Pe;for(let B=0;B<5;B++){let j=(.68-B*.075)*T;b(J,0,(.6+B*.085)*T,0,j,.087*T,j,B===0?"#e59342":"#ffe4a7")}b(u,m,E+.968*T,M,.26*T,.029*T,.26*T,h.brass),Y(u,[[m,E+.8*T,M]],5.3*T)}function bt(u,m,E=h.cream,M=h.teal,T=h.oak){b(u,0,1.48,m,3.96,.068,.075,T);for(let J of[-1,1]){Te(u,J*1.99,1.48,m,.14,h.brass);for(let B=0;B<6;B++){Te(u,J*(1.12+B*.15),1.45,m,.072,h.brass);for(let j=0;j<13;j++){let fe=.34+.57*Math.pow(Math.abs(j-9)/9,1.4),Ae=J*(1.91-fe*(B+.5)/6),Z=m+(B%2?.1:.05),me=B%2?E:f(E,T,.24);b(u,Ae,1.28-j*.212,Z,fe/6+.012,.215,.09,j===12?M:me)}}b(u,J*1.73,-.59,m+.1,.44,.13,.2,M),b(u,J*1.73,-.59,m+.21,.45,.034,.025,h.brass),b(u,J*1.56,-.78,m+.18,.052,.31,.052,h.brass),Te(u,J*1.56,-.95,m+.18,.11,M)}}function fn(u,m,E,M,T){b(u,0,4.67,0,m,.16,.4,E),b(u,0,4.77,0,m+.06,.065,.49,T),b(u,0,4.86,0,m+.16,.13,.56,E);let J=Math.round(m/.36),B=m/J;for(let j=0;j<J;j++){let fe=(j-(J-1)/2)*B;b(u,fe,4.967,-.045,B-.009,.12,.55,j%3?M:f(M,T,.15)),b(u,fe,4.88,-.38,B-.009,.11,.22,M),j%3===1&&b(u,fe,4.57,.07,.13,.17,.32,E)}}function Gt(u,m,E,M){let T=Ve("",0,0,0,0,u),J=[];T.userData.material=De;let B=m/E,j=fe=>-M*4*fe*(1-fe);for(let fe=0;fe<E;fe++){let Ae=(fe+.5)*B-m/2,Z=j((fe+.5)/E),me=j((fe+1)/E)-j(fe/E);b(u,Ae,Z,0,Math.hypot(B,me)+.012,.025,.025,h.edge,0,Math.atan2(me,B)),b(u,Ae,Z-.054,0,.065,.115,.065,h.brass),b(T,Ae,Z-.16,0,.12,.13,.12,h.paper),J.push([Ae,Z-.16,0])}Y(u,J,2.55)}function ht(u,m,E,M,T){for(let J=0;J<T;J++){let B=Math.sin(J*1.24)*.063,j=J%2?1:-1;b(u,m+B,E-J*.128,M,.071,.17,.074,"#365442"),b(u,m+B+j*.077,E-J*.128,M+.04,.162,.126,.117,["#488052","#659646","#a6b741","#377358"][J%4],0,.37*j)}}b(Fe,0,-.49,.6,12.05,.44,10.45,h.tealDark),b(Fe,0,-.23,.6,12.14,.31,10.52,h.edge),b(Fe,0,-.33,.6,12.19,.055,10.57,h.oak),b(Fe,0,-.112,.6,12.23,.086,10.61,h.wood);for(let u of[-5.88,5.88])for(let m of[-4.45,5.65])b(Fe,u,-.43,m,.46,.59,.46,h.edge),b(Fe,u,-.26,m,.48,.13,.48,h.brass);let $t=["#be8156","#cf9561","#dca675","#dfa969","#d19b69","#cf8f60","#d99d6b"];for(let u=0;u<27;u++)for(let m=0;m<7;m++){let E=-5.98+m*2.15-u*.85%2.15,M=Math.max(-5.98,E),T=Math.min(5.98,E+2.14);if(T<=M)continue;let J=-4.39+u*.378,B=T-M,j=u*37+m*11+u*m,fe=$t[j%$t.length];b(le,(M+T)/2,-.043,J,B,.065,.369,fe);for(let Ae=0;Ae<3;Ae++){let Z=(j+Ae*7)%19/19;b(le,M+(.24+Z*.52)*B,-.009,J+(Ae-1)*.081,B*(.18+Z*.27),.003,.013,f(fe,Ae===1?h.edge:h.cream,.18))}}b(Be,0,.79,-4.47,12,1.58,.22,"#598578"),b(Be,-5.62,3.16,-4.47,.76,3.2,.22,"#f0d6ae"),b(Be,2.02,3.16,-4.47,7.96,3.2,.22,"#f0d6ae"),b(Be,-3.6,4.49,-4.47,3.29,.53,.22,"#f0d6ae"),b(W,-5.9,.78,.6,.22,1.56,10.18,"#598578"),b(W,-5.9,3.15,-1.35,.22,3.2,6.3,"#ebcda7");for(let u=-5.5;u<5.8;u+=.52)b(Be,u,.83,-4.31,.065,1.28,.1,"#92afa0");for(let u=-4.2;u<5.7;u+=.52)b(W,-5.74,.83,u,.1,1.28,.065,"#92afa0");for(let[u,m]of[[.19,h.tealDark],[1.45,h.tealDark],[1.55,h.oak]])b(Be,0,u,-4.29,12,.1,.19,m),b(W,-5.72,u,.6,.19,.1,10.2,m);for(let u of[-5.8,-1.65,5.84])b(Be,u,2.39,-4.36,.22,4.76,.38,h.wood);for(let[u,m]of[[1.72,4.7],[5.62,1.55]])b(W,-5.87,m/2,u,.4,m,.21,h.wood);b(W,-5.85,1.59,3.72,.47,.1,4.04,h.wood);for(let u=0;u<6;u++)for(let m=0;m<12;m++){let E=-1.25+m*.59+u%2*.295;b(Be,E,1.9+u*.47,-4.353,.085,.085,.016,"#dbb688",0,Math.PI/4)}fn(Ve("",0,0,-4.46,0,Be),12.24,h.edge,h.tealDark,h.oak),fn(Ve("",-5.9,0,-1.27,Math.PI/2,W),6.14,h.edge,h.tealDark,h.oak),Gt(Ve("",3.59,4.58,-4.04),4.36,9,.42),Gt(Ve("",-5.52,4.55,-1.35,Math.PI/2),5.86,11,.34);for(let[u,m]of[[5.73,9],[5.4,5],[-1.82,6],[-5.38,8]])ht(ze,u,4.65,-4.03,m);for(let[u,m]of[[1.56,9],[1.25,5]])ht(ze,-5.52,4.62,u,m);let mn=Ve("",-3.6,2.94,-4.45),rn=Ve("",0,0,0,0,mn);for(let u of[-1.65,1.65])b(rn,u,0,.06,.16,2.83,.32,h.wood);for(let u of[-1.39,1.39])b(rn,0,u,.07,3.49,.14,.34,h.wood);for(let u of[-.54,.54])b(rn,u,0,.13,.074,2.72,.14,h.cream);for(let u of[-.31,.72])b(rn,0,u,.13,3.24,.078,.14,h.cream);b(rn,0,-1.48,.29,3.78,.14,.68,h.oak);for(let u of[-1.08,0,1.08])b(rn,u,1.03,.17,.35,.35,.045,h.brass,0,Math.PI/4),b(rn,u,1.03,.197,.23,.23,.022,h.teal,0,Math.PI/4);bt(rn,.34,"#fff0d1",h.rose,h.edge),Je(mn,-1.05,-1.4,.33,.48);let gn=Ve("",0,0,0,0,mn);b(gn,.7,-1.38,.41,.16,.3,.12,h.brass),b(gn,.7,-1.24,.41,.1,.06,.1,h.mustard),b(gn,.94,-1.38,.41,.06,.22,.06,h.cream),b(gn,1.18,-1.39,.41,.32,.035,.23,h.teal),b(gn,1.18,-1.355,.41,.29,.03,.2,h.rose),b(gn,1.18,-1.32,.41,.24,.03,.16,h.paper);let yi=new Tn({color:"#d7e9e7",roughness:.16,metalness:0,transparent:!0,fog:!1,opacity:.13,depthWrite:!1,side:Gn}),Vn=new kn(3.16,2.62),xs=new At(Vn,yi);xs.position.set(-3.6,2.93,-4.415),xs.renderOrder=0,Q.add(xs);for(let[u,m,E,M,T,J,B]of[[0,.075,-4.325,11.86,.13,.07,h.cream],[-5.755,.075,.62,.07,.13,10.02,h.cream],[0,.148,-4.325,11.86,.022,.082,h.edge],[-5.755,.148,.62,.082,.022,10.02,h.edge],[0,4.735,-4.325,11.86,.055,.06,h.cream],[-5.76,2.4,-4.33,.055,4.55,.055,h.cream],[-5.17,2.93,-4.47,.072,2.7,.22,h.cream],[-1.98,2.93,-4.47,.072,2.7,.22,h.cream],[-3.575,4.235,-4.47,3.26,.075,.22,h.cream],[-3.575,1.61,-4.47,3.26,.075,.22,h.cream],[-5.16,2.93,-4.345,.018,2.74,.028,h.edge],[-1.99,2.93,-4.345,.018,2.74,.028,h.edge],[-3.575,4.242,-4.345,3.26,.018,.028,h.edge]])b(ze,u,m,E,M,T,J,B);let Xt={x:1.38,y:3.36,z:-4.31,cell:.071};for(let u=-3;u<=3;u++)for(let m=-3;m<=3;m++){let E=Math.hypot(m,u);E>3.22||b(ze,Xt.x+m*Xt.cell,Xt.y+u*Xt.cell,Xt.z,Xt.cell-.006,Xt.cell-.006,.035,E>2.55?h.edge:h.paper)}b(ze,Xt.x,Xt.y+.035,Xt.z+.022,.022,.16,.018,h.dark),b(ze,Xt.x+.045,Xt.y,Xt.z+.022,.12,.022,.018,h.dark),Te(ze,Xt.x,Xt.y,Xt.z+.028,.034,h.brass),b(ze,Xt.x,Xt.y+.25,Xt.z,.026,.09,.022,h.brass);for(let[u,m,E]of[[2.12,.4,h.rose],[4.46,.57,h.teal],[5.32,.41,h.oak]])Je(ze,-5.77,1.63,u,m,E,u===4.46?h.cream:h.rose);for(let[u,m]of[[2.42,1.37],[5.12,1.04]]){b(ze,u,3.005,-4.195,m,.104,.326,h.oak);for(let E of[-1,1])b(ze,u+E*(m/2-.115),2.847,-4.25,.076,.22,.164,h.edge)}for(let u=0;u<4;u++)Ct(ze,1.943+u*.145,3.055,-4.21,[h.teal,h.rose,h.mustard,h.navy][u],.478-u*.043,.124);Je(ze,2.866,3.052,-4.178,.434,h.teal),Je(ze,4.963,3.052,-4.178,.52,h.rose,h.cream),ht(ze,4.782,3.17,-3.974,5),b(ze,5.385,3.221,-4.16,.156,.321,.176,h.cream),Te(ze,5.385,3.42,-4.16,.085,h.mustard);let Jt=O.desk=Ve("desk",-3.7,0,-3.45),ys=ke(Jt);b(Jt,0,1.22,0,3.3,.18,1.3,h.oak);for(let u=0;u<11;u++)b(Jt,-1.49+u*.298,1.318,0,.285,.017,1.27,u%3?"#d8b68b":"#c9a779");for(let u of[-1.42,1.42])for(let m of[-.46,.46])b(ys,u,.58,m,.14,1.16,.14,h.edge);for(let u=0;u<3;u++)b(ys,1.03,.43+u*.25,.02,.68,.235,1,h.teal),b(ys,1.03,.43+u*.25,.55,.19,.05,.06,h.brass);for(let u of[-1,1]){b(Jt,u*.3-.12,1.365,.07,.59,.055,.76,h.rose,0,u*.045);for(let m=0;m<4;m++)b(Jt,u*.29-.12,1.397+m*.009,.07,.54,.008,.7,h.paper,0,u*.035);for(let m=0;m<6;m++)b(Jt,u*.29-.12,1.442,-.17+m*.073,.38,.007,.012,"#acb3a0")}b(Jt,.5,1.37,.28,.04,.045,.57,h.navy,-.26),wt(Jt,-1.13,1.32,-.24,.76),b(Jt,.77,1.49,-.36,.26,.34,.26,h.cream);for(let u=0;u<4;u++)b(Jt,.69+u*.05,1.76,-.37,.027,.41,.03,u%2?h.rose:h.navy,0,(u-1)*.1);for(let u=0;u<3;u++)b(Jt,.34+u*.02,1.35+u*.028,-.42,.3,.023,.23,[h.mustard,h.rose,h.tealLight][u]);b(Jt,-1.34,1.42,.32,.17,.22,.17,h.cream),b(Jt,-1.45,1.47,.32,.05,.08,.05,h.cream),b(Jt,-1.34,1.53,.32,.12,.02,.12,h.edge),b(Jt,1.34,1.38,-.5,.38,.055,.29,h.teal),b(Jt,1.34,1.435,-.5,.34,.045,.26,h.rose),b(Jt,1.34,1.49,-.5,.28,.045,.22,h.paper);let Gr=Ve("desk",-.4,0,1.27,-.18,Jt);b(Gr,0,.7,0,.87,.17,.82,h.teal);for(let u of[-.34,.34])for(let m of[-.29,.29])b(Gr,u,.34,m,.1,.68,.1,h.edge);for(let u=0;u<5;u++)b(Gr,-.35+u*.176,1.18,.33,.12,.86,.12,h.teal);b(Gr,0,1.59,.33,.9,.13,.16,h.tealDark),b(Gr,0,.8,.02,.78,.065,.72,h.rose);let Yi=O.calendar=Ve("calendar",-5.69,2.84,-2.98,Math.PI/2);b(Yi,0,0,0,1.9,1.72,.09,h.edge),b(Yi,0,0,.06,1.72,1.54,.08,"#b59265"),b(Yi,-.25,.11,.12,1,1.23,.07,h.paper),b(Yi,-.25,.63,.17,1.01,.23,.05,h.rose);for(let u=0;u<7;u++)for(let m=0;m<4;m++)b(Yi,-.65+u*.128,.34-m*.18,.17,.065,.064,.012,m===1&&u===3?h.rose:"#b6b5a2");for(let u=0;u<3;u++)b(Yi,.58,.46-u*.43,.16,.4,.32,.03,[h.mustard,h.tealLight,h.cream][u],0,(u-1)*.08),Te(Yi,.58,.56-u*.43,.19,.043,h.rose);let Zi=O.shelf=Ve("shelf",-5.19,0,-.1,Math.PI/2),N=ke(Zi);b(N,0,1.74,-.32,2.68,3.45,.09,h.edge);for(let u of[-1.37,1.37])b(N,u,1.77,0,.16,3.54,.78,h.oak);for(let u=0;u<5;u++)if(b(Zi,0,.18+u*.84,0,2.9,.12,.85,h.oak),u!==4){for(let m=0;m<(u===2?6:11);m++)Ct(Zi,-1.17+m*.228,.245+u*.84,.035,[h.teal,h.rose,h.navy,h.mustard,h.cream][(m+u*2)%5],.49+(m*7+u)%4*.065,.15+m%2*.025);if(u===2){for(let m=0;m<3;m++)b(Zi,.7,1.99+m*.12,.1,.65,.1,.42,m%2?h.tealLight:h.cream);b(Zi,.7,2.42,.1,.35,.13,.3,h.brass)}}Je(Zi,.87,3.6,0,.68,h.teal);for(let u of[-1,1]){for(let m of[.19,3.54])b(N,u*1.36,m,0,.17,.18,.84,h.wood);for(let m of[.18,1.02,1.86,2.7,3.54])Te(N,u*1.363,m,.382,.081,h.brass)}for(let u=0;u<5;u++)b(N,0,.128+u*.84,.395,2.79,.053,.059,h.wood);for(let u=0;u<3;u++)b(Zi,-.67,3.67+u*.12,0,.66,.1,.47,[h.teal,h.paper,h.rose][u]);let he=O.wardrobe=Ve("wardrobe",-.25,0,-3.63);b(he,0,1.68,-.39,2.55,3.25,.1,h.tealDark);for(let u of[-1.32,1.32])b(he,u,1.7,0,.16,3.4,1.05,h.teal);for(let u of[.2,3.4])b(he,0,u,0,2.85,.18,1.15,h.teal);b(he,0,2.83,0,2.53,.06,.06,h.brass);for(let u=0;u<6;u++){let m=-.91+u*.36;b(he,m,2.67,0,.04,.28,.04,h.brass);for(let E=0;E<9;E++)b(he,m,2.48-E*.125,.04,.21+(E<2?.1:E*.009),.122,.51,[h.rose,h.cream,h.navy,h.mustard,h.tealLight,h.paper][u])}for(let u of[-.67,.67])b(he,u,.51,0,1.15,.5,.89,h.oak),b(he,u,.54,.48,.26,.06,.06,h.brass);for(let u of[-1,1]){let m=Ve("wardrobe",u*1.31,0,.56,0,he);ne.push({group:m,side:u});let E=ke(m);b(E,-u*.647,1.84,0,1.28,2.92,.095,h.teal);let M=-u*.647;for(let T of[-.538,.538])b(E,M+T,1.84,.078,.082,2.69,.056,h.tealDark);for(let T of[.51,1.17,3.16])b(E,M,T,.078,1.12,.082,.06,h.tealDark);for(let[T,J]of[[.84,.465],[2.165,1.806]]){b(E,M,T,.065,.918,J,.06,"#498985");for(let B of[-.415,.415])b(E,M+B,T,.099,.021,J-.08,.018,h.tealLight);for(let B of[-1,1])b(E,M,T+B*(J/2-.04),.1,.85,.023,.018,h.tealLight)}b(E,M,2.42,.104,.313,.313,.022,h.tealDark,0,Math.PI/4),b(E,M,2.42,.12,.212,.212,.02,h.brass,0,Math.PI/4);for(let T=0;T<8;T++){let J=T*Math.PI/4;b(E,M+Math.cos(J)*.298,2.42+Math.sin(J)*.298,.11,T%2?.079:.112,.03,.021,h.brass,0,J)}for(let T of[1.56,1.91])b(m,-u*1.142,T,.102,.112,.091,.073,h.brass);b(m,-u*1.142,1.74,.117,.054,.37,.056,h.brass)}for(let[u,m,E]of[[-.58,1.04,h.wood],[.56,.88,h.mustard]]){b(he,u,3.69,-.05,m,.38,.73,E),b(he,u,3.88,-.05,m+.042,.073,.774,f(E,h.cream,.3));for(let M of[-.28,.28])b(he,u+M*m,3.71,-.05,.067,.439,.79,h.edge);b(he,u,3.78,.34,.14,.14,.048,h.brass)}b(he,.88,3.99,.18,.18,.16,.18,h.edge),b(he,.88,4.1,.18,.23,.045,.23,h.brass);for(let u=0;u<4;u++)b(he,.8+u*.055,4.15+u*.055,.18,.12,.1,.12,u%2?h.leaf:h.tealDark);ht(he,.89,4.09,.444,5),ht(he,1.136,3.92,.45,3);let pe=O.bed=Ve("bed",3.9,0,-2.2);for(let u of[-1.18,1.18])for(let m of[-1.64,1.64])b(pe,u,.21,m,.17,.43,.17,h.edge);b(pe,0,.43,0,2.81,.24,3.78,h.oak);let Ce=ke(pe);b(Ce,0,1.01,-1.89,2.7,1.18,.09,h.edge);for(let u=-6;u<=6;u++){let m=1.34-Math.abs(u)*.035;b(Ce,u*.198,.39+m/2,-1.82,.193,m,.15,h.teal),b(Ce,u*.198,.39+m,-1.82,.196,.07,.18,h.oak),u%2===0&&Te(Ce,u*.198,1.22,-1.739,.04,h.brass)}for(let u of[-1,1])b(Ce,u*1.317,1.06,-1.83,.15,1.37,.2,h.wood),b(Ce,u*1.317,1.74,-1.83,.17,.08,.21,h.brass);b(pe,0,.325,0,2.72,.075,3.64,h.edge),b(pe,0,.68,0,2.65,.28,3.59,h.paper),b(pe,0,.645,0,2.68,.048,3.61,"#dabd98");for(let u=-11;u<=11;u++)for(let m=0;m<24;m++){let E=-.87+m*.115,M=Math.abs(u)===11,T=.995-(M?.06:0)+.019*Math.cos(u*1.19)-(m===23?.055:0),J=M||m===23?.57:.805,B=Math.abs((u+15)%6-3),j=Math.abs((m+2)%6-3),Ae=m===0||m===1||m===22||B+j===3?"#a9c3ac":B+j===0?h.paper:B+j<3?"#6e9990":h.teal;b(pe,u*.12,(J+T)/2,E,.12,T-J,.115,Ae)}for(let u of[-1,1]){let m=u*.67;b(pe,m,.93,-1.38,1.12,.17,.61,h.cream),b(pe,m,1.03,-1.38,.98,.16,.55,h.paper),b(pe,m,1.12,-1.38,.74,.055,.44,h.paper);for(let E of[-1,1])b(pe,m+E*.47,1.04,-1.38,.05,.15,.58,h.tealLight)}b(pe,.02,1.19,-1.16,.55,.5,.22,h.mustard,0,-.13),b(pe,.02,1.2,-1.04,.22,.22,.03,h.cream,0,.68);for(let u=0;u<24;u++){let m=-1.39+u*.12,E=u%6===2,M=u===23?.115:.12,T=1.056+Math.sin(u*1.45)*.014;b(pe,m,T,1.26,M,.106,.76,E?"#dc9b79":h.rose);for(let J of[-1,1])b(pe,m,T+.056,1.26+J*.27,M,.016,.039,h.cream);u%2&&b(pe,m,T-.045,1.712,.056,.045,.16,h.cream),(u===0||u===23)&&b(pe,m,.82,1.26,M,.48,.76,h.rose)}b(pe,.62,1.058,.28,.41,.062,.53,h.navy,-.26),b(pe,.62,1.097,.28,.33,.036,.47,h.paper,-.26),b(pe,.62,1.128,.28,.41,.026,.53,h.tealDark,-.26),b(pe,.62,1.145,.24,.23,.012,.092,h.brass,-.26);for(let u of[-2.25,-1.71])for(let m of[-1.4,-.78])b(pe,u,.12,m,.09,.24,.09,h.edge);b(pe,-1.98,.535,-1.09,.69,.76,.76,h.wood),b(pe,-1.98,.953,-1.09,.75,.102,.85,h.oak);for(let u of[.36,.707])b(pe,-1.98,u,-.687,.59,.297,.076,h.cream),b(pe,-1.98,u,-.606,.17,.052,.09,h.brass);wt(pe,-1.98,1.01,-1.09,.79);let Ee=ke(O.rug=Ve("rug",-1.65,0,1.62));for(let u=-22;u<=22;u++)for(let m=-16;m<=16;m++){let E=Math.hypot(u/23,m/17);if(E>1)continue;let M=Math.cos(Math.atan2(m,u)*10),T=Math.abs((u+27)%9-4)+Math.abs((m+18)%9-4),J="#e5d8b8";E>.951?J=h.tealDark:E>.845?J=M>.46?h.mustard:h.rose:E>.78?J=h.paper:E>.725+M*.038?J=h.teal:T===2?J="#dbcaab":T===0&&(J=h.rose),b(Ee,u*.115,.025,m*.115,.112,.036,.112,J)}let Oe=O.radio=Ve("radio",-5.12,0,3,Math.PI/2),Xe=ke(Oe);for(let u of[-.94,.94])for(let m of[-.34,.34])b(Xe,u,.17,m,.12,.34,.12,h.edge);b(Xe,0,.64,0,2.34,.78,.95,h.oak);for(let u=0;u<16;u++)b(Xe,-.97+u*.129,.65,.495,.06,.58,.07,h.edge);b(Oe,-.35,1.37,-.02,1.3,.64,.5,h.tealDark),b(Oe,-.55,1.38,.25,.69,.44,.035,h.cream);for(let u=0;u<7;u++)for(let m=0;m<4;m++)Te(Oe,-.81+u*.088,1.24+m*.091,.278,.027,h.edge);b(Oe,.055,1.45,.253,.24,.15,.04,h.mustard);for(let u=0;u<6;u++)b(Oe,-.036+u*.036,1.46,.278,.012,u%2?.042:.081,.018,h.edge);b(Oe,-.35,1.667,-.02,1.3,.06,.5,h.wood);for(let u of[-.68,-.021])b(Oe,u,1.767,-.039,.078,.171,.086,h.brass);b(Oe,-.35,1.84,-.039,.736,.083,.103,h.edge);for(let u of[-.01,.13])Te(Oe,u,1.23,.29,.09,h.brass);b(Oe,-.86,1.99,-.09,.027,.72,.027,h.brass,0,-.22);for(let u=0;u<4;u++)b(Oe,.73,1.09+u*.075,.04,.49,.057,.51,u%2?h.paper:h.rose);Je(Oe,.71,1.35,-.03,.47);let Ke=O.garden=Ve("garden",4.4,0,3.4),Qe=ke(Ke);for(let u=0;u<3;u++){let m=.18+u*.26,E=-.62+u*.55;b(Qe,E,m,-.13,.62,.09,.8,h.oak);for(let M of[-.45,.17])b(Qe,E,m/2,M,.07,m,.07,h.edge);Je(Ke,E,m+.05,-.11,[.73,.92,1.15][u],[h.teal,h.rose,h.oak][u],[h.cream,"#e9605c","#faf2cb"][u])}let $e=ke(O.lounge=Ve("lounge",-2.85,0,1.3,Math.PI/2));for(let u of[-.57,.57])for(let m of[-.5,.5])b($e,u,.17,m,.13,.34,.13,h.edge);b($e,0,.46,0,1.44,.25,1.5,h.oak);for(let u=0;u<10;u++)for(let m=0;m<9;m++)Te($e,-.58+u*.13,.69+(u>0&&u<9&&m>0&&m<8?.04:0),-.48+m*.13,.132,(u+m)%4?"#c89669":"#d4a87a");for(let u=-5;u<=5;u++){let m=1.24-Math.abs(u)*.039;b($e,u*.13,.53+m/2,-.64,.129,m,.2,u%2?h.rose:"#c97149")}for(let u of[-1,1]){let m=u*.76;b($e,m,.8,0,.2,.75,1.45,h.wood),b($e,m,1.2,.02,.24,.11,1.51,h.edge),b($e,m,1.234,.02,.2,.067,1.45,h.oak),b($e,u*.862,.823,.03,.023,.47,1.08,h.oak);for(let E=0;E<8;E++)b($e,u*.875,.82,-.435+E*.134,.008,.37,.038,h.wood)}for(let u=-2;u<=2;u++)for(let m=-2;m<=2;m++){let E=Math.abs(u)+Math.abs(m);b($e,u*.125,1.12+m*.125,-.397,.125,.125,E>=3?.16:.238,E===2?h.cream:h.mustard)}b($e,0,1.668,-.64,1.304,.133,.217,h.wood),b($e,-.36,1.811,-.6,.46,.153,.28,h.teal);for(let u=0;u<6;u++)b($e,-.55+u*.078,1.47,-.47,.076,.55,.09,u%3?h.teal:h.tealLight),b($e,-.55+u*.078,1.16,-.47,.035,.096,.06,h.paper);b($e,.19,.833,.26,.42,.06,.45,h.paper,.26),b($e,.19,.874,.26,.45,.021,.47,h.tealDark,.26);let Mt=ke(O.readingLamp=Ve("readingLamp",-4.1,0,.16));wt(Mt,0,1.13,0,1.08),b(Mt,0,.61,0,.07,1.25,.07,h.edge),b(Mt,0,.065,0,.5,.13,.5,h.brass);let St=ke(O.stool=Ve("stool",-.95,0,1.6));for(let u=0;u<5;u++)b(St,0,.16+u*.095,0,.95-Math.abs(u-2)*.09,.095,.83,u%2?"#c89963":"#d9b486");b(St,0,.67,0,1.25,.1,1,h.edge),b(St,-.14,.75,.03,.74,.045,.56,h.oak);for(let u of[-.32,.02])b(O.stool,u,.796,.02,.256,.032,.258,h.cream),b(O.stool,u,.85,.02,.17,.102,.17,h.paper),b(O.stool,u,.9,.02,.13,.015,.13,h.edge),b(O.stool,u+.104,.87,.02,.067,.066,.041,h.paper);b(O.stool,.343,.801,-.106,.244,.055,.263,h.teal);for(let u=0;u<3;u++)b(O.stool,.343,.837+u*.027,-.106,.166,.027,.185,h.mustard,u*.4);let rt=O.art=Ve("art",3.92,2.99,-4.25);b(rt,0,0,0,.58,.82,.08,h.edge),b(rt,0,0,.05,.46,.68,.04,h.paper),b(rt,0,-.03,.074,.024,.41,.014,h.tealDark,0,-.13);for(let u=0;u<4;u++){let m=u%2?-1:1;b(rt,m*.067,-.136+u*.068,.084,.153,.069,.022,u%2?h.green:h.teal,0,m*.55)}b(rt,.038,.185,.097,.142,.142,.032,h.rose),b(rt,.038,.185,.118,.067,.067,.028,h.mustard);let Et=O.entrance=Ve("entrance",5.89,0,1.25,-Math.PI/2),Lt=Ve("entrance",0,0,0,0,Et);for(let u of[-1,1]){b(Lt,u*1.21,1.72,0,.29,3.45,.35,h.edge),b(Lt,u*1.22,1.72,-.18,.17,3.42,.08,h.oak);for(let m of[.22,3.14])b(Lt,u*1.21,m,0,.37,.19,.52,h.tealDark)}b(Lt,0,3.33,0,2.82,.22,.52,h.edge),b(Lt,0,3.43,0,3,.092,.64,h.oak);for(let u=-5;u<=5;u++)b(Lt,u*.28,3.53,-.06,.273,.12,.66,h.tealDark),b(Lt,u*.28,3.45,-.49,.273,.11,.24,h.tealDark);b(Lt,0,.025,-.16,2.2,.05,.58,h.edge);for(let u=0;u<3;u++){let m=-.13-u*.17,E=-.54-u*.36;b(Lt,0,m,E,2.48,.17,.4,"#c6cab9"),b(Lt,0,m+.061,E,2.56,.06,.43,h.oak)}let Vt=Ve("entrance",1.2,2.6,-.48,0,Lt);b(Vt,0,.38,.14,.08,.08,.54,h.edge),b(Vt,0,.25,0,.045,.29,.045,h.brass);for(let u of[-.21,.21])b(Vt,0,u,0,.37,.065,.37,h.edge);let zt=Ve("entrance",0,0,0,0,Vt);zt.userData.material=Pe,b(zt,0,0,0,.28,.37,.28,"#ffe095"),Y(Vt,[[0,0,0]],5.1);let ft=Ve("entrance",-1.04,0,.03,0,Et),Wt=Ve("entrance",0,0,0,0,ft),qt=new At(Vn,yi);qt.scale.set(1.65/3.16,1.86/2.62,1),qt.position.set(1.025,2.065,0),qt.userData.station="entrance",ft.add(qt);function dt(u,m,E,M,T=3,J=2){b(u,1.025,.59,0,2.03,1.12,.13,m),b(u,1.025,3.11,0,2.03,.24,.13,m);for(let B of[.11,1.94])b(u,B,2.07,0,.2,1.86,.13,m);for(let B=1;B<T;B++)b(u,.21+B*1.63/T,2.07,0,.052,1.87,.075,M);for(let B=1;B<J;B++)b(u,1.025,1.15+B*1.84/J,0,1.65,.058,.081,M);for(let B of[-1,1]){for(let j of[.18,1.87])b(u,j,1.62,B*.08,.067,2.91,.046,E);for(let j of[.19,1.14,3.02])b(u,1.025,j,B*.08,1.76,.076,.052,E);for(let j=0;j<7;j++)b(u,.34+j*.228,.66,B*.075,.185,.77,.04,f(m,E,.19));b(u,1.85,1.54,B*.14,.105,.31,.07,h.brass),b(u,1.73,1.6,B*.19,.31,.064,.087,h.brass)}}dt(Wt,h.tealDark,h.oak,h.tealDark),b(Et,0,.06,.63,1.76,.045,.66,h.rose);for(let u=0;u<10;u++)b(Et,-.76+u*.169,.086,.63,.02,.006,.54,h.cream);for(let[u,m]of Object.entries(O))if(P[u]&&(G[u]={},!H[u]))for(let E of["cream","ink"]){let M=Ve(u,0,0,0,0,m);M.visible=!1,G[u][E]=M;let T=E==="cream",J=T?h.cream:h.navy;if(u==="bed"){for(let B=0;B<(T?3:9);B++)b(M,T?-.84+B*.84:-1.2+B*.3,1.18,-1.73,T?.8:.2,T?1.45:1.65-Math.abs(B-4)*.1,.23,J);b(M,0,.26,0,2.64,.24,3.58,T?h.paper:h.navy)}else if(u==="lounge"){b(M,0,1.17,-.49,1.23,T?1.12:1.48,.25,J);for(let B of[-.76,.76])b(M,B,.93,.05,.25,T?.62:.34,1.48,J)}else if(u==="desk")if(b(M,0,.95,-.47,2.64,.36,.12,J),T)b(M,1.04,1.17,.02,.74,.13,1.07,h.cream);else for(let B of[-1.43,1.43])b(M,B,.32,0,.16,.07,1.14,h.brass);else if(u==="shelf"){for(let B=0;B<4;B++)b(M,(B%2?1:-1)*.27,.59+B*.84,.05,.075,.72,.72,J);b(M,0,3.64,0,T?2.9:3.12,.13,T?.87:1,J)}else if(u==="wardrobe"){b(M,0,3.51,0,T?2.86:3.06,T?.1:.18,1.2,J);for(let B of ne){let j=Ve(u,0,0,0,0,B.group);j.visible=!1,((Cp=M.userData).doorPanels||(Cp.doorPanels=[])).push(j);for(let fe=0;fe<3;fe++)b(j,-B.side*.65,.98+fe*.87,.077,1.08,T?.71:.025,.035,J)}}else if(u==="stool"){b(M,0,.7,0,T?1.38:1.27,.12,T?1.1:1.04,J);for(let B of[-.5,.5])b(M,B,.28,0,.09,.53,.78,T?h.cream:h.brass)}else if(u==="radio"){b(M,0,1.04,0,2.5,.12,1.06,J);for(let B of[-1.06,1.06])b(M,B,.63,.55,.07,.7,.1,T?h.cream:h.brass)}else if(u==="readingLamp")for(let B=0;B<3;B++)b(M,0,1.95+B*.1,0,T?.62:.8-B*.18,.1,T?.62:.8-B*.18,J);else if(u==="garden")for(let B=0;B<3;B++)b(M,-.62+B*.55,.1+B*.13,-.13,T?.42:.08,.18+B*.26,.56,J);else if(u==="rug")for(let B=-15;B<=15;B++)b(M,B*.14,.05,0,.06,.014,2.4*Math.sqrt(1-(B/18)**2),T?h.paper:B%3?h.navy:h.brass)}function nt(u,m,E,M,T){let J=new L(...m),B=new L(...E),j=J.distanceTo(B),fe=Math.ceil(j/(M*.7));for(let Ae=0;Ae<=fe;Ae++){let Z=J.clone().lerp(B,Ae/fe);Te(u,Z.x,Z.y,Z.z,M,T)}}function sn(u,m,E,M,T,J,B){for(let j=0;j<=Math.floor(T/.13);j++)b(u,m-T/2+j*.13,E,M,.035,J,.038,B);for(let j=0;j<=Math.floor(J/.13);j++)b(u,m,E-J/2+j*.13,M+.021,T,.035,.025,B)}function Ji(u,m,E,M,T,J,B,j,fe=0){for(let Ae=-T;Ae<=T;Ae+=.11)for(let Z=-J;Z<=J;Z+=.11){let me=Math.hypot(Ae/T,Z/J),et=fe?.88+.12*Math.cos(Math.atan2(Z/J,Ae/T)*fe):1;me<=et&&b(u,m+Ae,E,M+Z,.113,B,.113,j)}}function Ms(u,m){var Ae;let E=O[u],M=d[m],T=Ve(u,0,0,0,0,E);T.visible=!1,T.userData.variant=m,G[u][m]=T;let J=m==="rattan",B=m==="walnut",j=m==="loft",fe=m==="blossom";if(u==="desk"){for(let Z of[-1.39,1.39])if(j){for(let me of[-.46,.46])b(T,Z,.58,me,.1,1.16,.1,M.edge);b(T,Z,.08,0,.11,.1,1.02,M.edge),nt(T,[Z,.14,-.4],[Z,1.13,.4],.07,M.edge)}else if(m==="nordic"){for(let me of[-.48,.48])nt(T,[Z,.08,me],[Z,1.17,0],.11,M.wood);b(T,Z,.43,0,.09,.09,.69,M.edge)}else for(let me of[-.43,.43])nt(T,[Z,.07,me],[Z*.95,1.17,me*.85],fe?.14:.11,M.edge);if(b(T,B||fe?0:.99,1,.03,B||fe?2.55:.81,.33,.98,M.wood),J)sn(T,.99,1,.54,.69,.25,M.light);else for(let Z=0;Z<(B||fe?3:1);Z++){let me=B||fe?-.85+Z*.85:.99;b(T,me,1,.535,B||fe?.79:.68,.27,.05,M.accent),b(T,me,1,.58,fe?.09:.2,.045,.05,fe?h.cream:h.brass)}j&&nt(T,[-1.28,.18,-.47],[1.28,1.12,-.47],.065,M.edge)}else if(u==="shelf"){for(let Z of[-1.36,1.36])for(let me of[-.31,.3])b(T,Z,1.77,me,j?.085:.12,3.54,.12,M.edge);if(J)sn(T,0,1.81,-.35,2.59,3.25,M.wood);else if(j)nt(T,[-1.27,.26,-.35],[1.27,3.5,-.35],.06,M.edge),nt(T,[1.27,.26,-.35],[-1.27,3.5,-.35],.06,M.edge);else{b(T,0,1.78,-.36,2.63,3.38,.075,B?M.dark:M.light);for(let Z=0;Z<4;Z++)b(T,(Z%2?1:-1)*.52,.6+Z*.84,.04,.09,.73,.68,M.wood)}if(fe)for(let Z=-6;Z<=6;Z++)b(T,Z*.21,3.5+.22*Math.sqrt(1-(Z/7)**2),0,.205,.18,.79,M.accent);B&&(b(T,0,3.52,0,2.85,.15,.9,M.wood),b(T,0,.06,0,2.7,.12,.8,M.dark))}else if(u==="wardrobe"){for(let Z of ne){let me=Ve(u,0,0,0,0,Z.group),et=-Z.side*.647;me.visible=!1,me.userData.variant=m,((Ae=T.userData).doorPanels||(Ae.doorPanels=[])).push(me),b(me,et,1.84,-.015,1.28,2.92,.08,J?M.dark:M.accent);for(let st of[-.59,.59])b(me,et+st,1.84,.045,.075,2.92,.07,M.wood);for(let st of[.43,3.25])b(me,et,st,.045,1.22,.08,.07,M.wood);if(J)sn(me,et,1.84,.052,1.1,2.66,M.light);else if(B)for(let st=0;st<8;st++)b(me,et-.49+st*.14,1.84,.06,.06,2.6,.04,st%2?M.wood:M.dark);else if(j){for(let st of[-.53,.53])for(let we of[.62,1.4,2.22,3.06])Te(me,et+st,we,.087,.06,h.brass);for(let st=0;st<6;st++)b(me,et,2.36+st*.11,.042,.72,.035,.026,M.dark)}else if(fe){for(let st=-4;st<=4;st++)b(me,et+st*.11,2.01+.12*Math.sqrt(1-(st/5)**2),.05,.105,1.84+.24*Math.sqrt(1-(st/5)**2),.04,M.light);for(let st=0;st<4;st++)Te(me,et+Math.cos(st*Math.PI/2)*.1,2.66+Math.sin(st*Math.PI/2)*.1,.09,.12,h.cream)}else b(me,et-Z.side*.23,1.84,.045,.53,2.74,.04,M.light),b(me,et,.97,.075,1.12,.06,.03,M.wood)}(B||fe)&&b(T,0,3.49,0,2.92,.12,1.16,M.wood)}else if(u==="bed"){if(J){b(T,0,1.22,-1.87,2.65,1.68,.08,M.dark),sn(T,0,1.26,-1.8,2.42,1.38,M.light);for(let Z of[-1.3,1.3])b(T,Z,1.14,-1.83,.11,1.94,.15,M.wood);for(let Z of[.53,2.03])b(T,0,Z,-1.8,2.7,.1,.13,M.wood)}else if(j){for(let Z of[-1.27,1.27])b(T,Z,1.05,-1.86,.1,1.91,.1,M.edge);for(let Z of[.8,1.98])b(T,0,Z,-1.86,2.58,.08,.1,M.edge);for(let Z=-5;Z<=5;Z++)b(T,Z*.22,1.4,-1.86,.055,1.12,.055,M.edge)}else for(let Z=-7;Z<=7;Z++){let me=fe?1.22+.6*Math.sqrt(1-(Z/8)**2):B?1.25+.35*Math.abs(Z/7):1.12+.5*(1-Math.abs(Z/7));b(T,Z*.175,.43+me/2,-1.84,.17,me,fe?.26:.16,fe?Z%3?M.accent:M.light:B?M.wood:Z<0?M.accent:M.light)}if(B)for(let Z of[-1.35,1.35])b(T,Z,1.18,-1.68,.12,1.5,.4,M.wood)}else if(u==="radio"){b(T,0,.98,0,2.36,.12,.98,M.wood),b(T,0,.37,0,2.2,.1,.88,M.wood);for(let Z of[-1.06,1.06]){b(T,Z,.68,0,.11,.56,.9,M.wood);for(let me of[-.32,.32])nt(T,[Z,.03,me],[Z*.94,.38,me*.9],.095,M.edge)}for(let Z of[-.54,.54])if(J)b(T,Z,.67,.39,.98,.47,.045,M.dark),sn(T,Z,.67,.43,.93,.43,M.light);else{if(b(T,Z,.67,.43,.97,.47,.05,B?M.wood:Z<0?M.accent:M.light),b(T,Z+.32,.7,.49,.09,.055,.04,h.brass),j)for(let me of[-.4,.4])for(let et of[.5,.84])Te(T,Z+me,et,.48,.05,M.edge);if(B)for(let me=0;me<7;me++)b(T,Z-.41+me*.137,.67,.47,.025,.42,.025,M.light)}}else if(u==="garden"){for(let Z=0;Z<3;Z++){let me=-.62+Z*.55,et=.18+Z*.26;fe?Ji(T,me,et,-.13,.4,.43,.08,Z%2?M.light:M.accent,5):b(T,me,et,-.13,.66,.08,.79,M.wood);for(let st of[-.43,.16])m==="nordic"&&nt(T,[me-.24,.04,st],[me,et,st],.065,M.edge),b(T,me+(m==="nordic"?.24:0),et/2,st,j?.06:.09,et,.07,M.edge)}(J||j)&&(nt(T,[-.88,.1,-.48],[.78,.94,-.48],.065,M.edge),nt(T,[-.88,.08,-.48],[-.88,.6,-.48],.07,M.edge))}else if(u==="lounge"){for(let Z of[-.55,.55])for(let me of[-.49,.49])nt(T,[Z,.05,me],[Z*.9,.63,me*.83],j?.075:.1,M.edge);if(b(T,0,.56,0,1.36,.18,1.35,M.wood),b(T,0,.71,.02,1.25,.19,1.19,M.fabric),J){sn(T,0,1.27,-.59,1.25,1.02,M.light);for(let Z of[-.66,.66])b(T,Z,1.26,-.6,.09,1.2,.11,M.wood);b(T,0,1.85,-.6,1.42,.08,.13,M.wood)}else if(fe||B){for(let Z=-4;Z<=4;Z++){let me=.83+.45*Math.sqrt(1-(Z/5)**2);b(T,Z*.15,.65+me/2,-.55,.145,me,.22,fe&&Z%2?M.light:M.accent)}for(let Z of[-.7,.7])b(T,Z,1.32,-.38,.16,.88,.48,M.accent)}else{b(T,0,1.24,-.58,1.23,.98,.16,M.accent);for(let Z of[-.68,.68])nt(T,[Z,.12,.6],[Z,1.8,-.6],j?.08:.12,M.edge)}for(let Z of[-.75,.75])b(T,Z,.98,.1,.13,.47,.12,M.edge),b(T,Z,1.19,0,.2,.1,1.43,B?M.wood:M.light);b(T,.12,1.01,-.31,.57,.49,.18,fe?h.cream:M.light,0,-.13)}else if(u==="readingLamp"){if(m==="nordic")for(let Z=0;Z<3;Z++){let me=Z*Math.PI*2/3;nt(T,[Math.cos(me)*.36,.06,Math.sin(me)*.36],[0,1.78,0],.07,M.wood)}else Ji(T,0,.07,0,.3,.3,.12,M.edge),b(T,0,.91,0,.07,1.76,.07,M.edge);if(J){for(let Z of[1.7,2.31])b(T,0,Z,0,.64,.08,.64,M.wood);for(let Z of[-.29,.29])for(let me=-.27;me<.3;me+=.09)b(T,Z,2,me,.045,.59,.045,M.wood);for(let Z of[-.29,.29])for(let me=-.27;me<.3;me+=.09)b(T,me,2,Z,.045,.59,.045,M.wood);b(T,0,2,0,.42,.49,.42,"#ffdfa0")}else if(j){nt(T,[0,1.7,0],[.35,2.16,0],.08,M.edge),Te(T,0,1.7,0,.15,h.brass);for(let Z=0;Z<4;Z++)b(T,.29,1.98+Z*.09,0,.56-Z*.1,.095,.47-Z*.075,M.accent)}else for(let Z=0;Z<7;Z++){let me=B?.44*Math.sqrt(1-(Z/8)**2):fe?.16+Math.sin(Z/6*Math.PI)*.19:.43-Z*.039;Ji(T,0,1.78+Z*.077,0,me,me,.079,Z===0?"#ffe2a6":fe?Z%2?M.light:M.accent:B?"#c58d49":M.light,fe?5:0)}}else if(u==="stool")if(J){for(let Z of[-.39,.39])sn(T,0,.35,Z,.91,.48,M.light);for(let Z of[-.47,.47])b(T,Z,.34,0,.07,.55,.8,M.wood);b(T,0,.69,0,1.25,.12,1.02,M.wood)}else{if(j){b(T,0,.69,0,1.29,.12,1.02,M.wood);for(let Z of[-.52,.52]){for(let me of[-.39,.39])b(T,Z,.33,me,.07,.59,.07,M.edge);b(T,Z,.08,0,.075,.075,.86,M.edge)}}else{Ji(T,0,.69,0,B?.76:.7,.56,.11,fe?M.light:M.wood,fe?5:0);for(let Z=0;Z<3;Z++){let me=Z*Math.PI*2/3;nt(T,[Math.cos(me)*.49,.04,Math.sin(me)*.4],[Math.cos(me)*.31,.66,Math.sin(me)*.3],.095,M.edge)}}B&&Ji(T,0,.23,0,.61,.43,.07,M.wood)}else if(u==="rug"){for(let Z=-22;Z<=22;Z++)for(let me=-16;me<=16;me++){let et=Z/22,st=me/16,we=Math.hypot(et,st);if(!(fe?we<=.87+.13*Math.cos(Math.atan2(st,et)*6):j?!0:we<=1))continue;let We=J?me%3?M.light:M.wood:B?(Math.abs(Z)+Math.abs(me))%9<3?M.accent:M.light:j?(Math.floor((Z+22)/6)+Math.floor((me+16)/6))%2?M.dark:M.fabric:fe?we<.24?h.mustard:we>.68?M.accent:M.light:me+16<Math.abs(Z)*.8?M.light:me%9<3?M.dark:M.fabric;b(T,Z*.113,.027,me*.113,.111,.04,.111,We)}if(J)for(let Z=-11;Z<=11;Z++)for(let me of[-1,1])b(T,Z*.14,.023,me*(1.76-Math.abs(Z)*.038),.045,.028,.24,M.light)}}function Vr(u){let m=_[u],E=Ve("");E.visible=!1,ye[u]=E;let M=Ve("",0,0,0,0,mn),T=Ve("entrance",0,0,0,0,ft);M.visible=!1,T.visible=!1,E.userData.parts=[M,T];let J=u==="washitsu",B=u==="loft",j=u==="french",fe=u==="coastal",Ae=u==="cabin",Z=Ae?.28:B?.23:.3,me=B?.59:Ae?1.47:.6;for(let we=0,Le=Z/2;Le<4.8;we++,Le+=Z){for(let We=-5.98+(B&&we%2?-me/2:0);We<5.99;We+=me){let pt=Math.max(-5.98,We),xt=Math.min(5.99,We+me),Dt=Le-Z/2,Ti=Le+Z/2>1.6&&Dt<4.29?[[pt,Math.min(xt,-5.25)],[Math.max(pt,-1.93),xt]]:[[pt,xt]];for(let[Fi,Fs]of Ti)if(Fs-Fi>.018){let sl=B?[m.wall,m.lower,"#c17a56","#a95947"][Math.abs(we+Math.round(We*10+60))%4]:Ae?[m.wall,m.lower,"#bc956e"][(we+60+Math.round(We))%3]:Le<1.48?m.lower:m.wall;b(E,(Fi+Fs)/2,Le,-4.47,Fs-Fi-.012,Z-.012,Ae?.27:.22,sl)}}for(let We=-4.5+(B&&we%2?-me/2:0);We<5.7;We+=me){let pt=Math.max(-4.5,We),xt=Math.min(5.7,We+me);if(Le>1.48&&(pt+xt)/2>1.7)continue;let Dt=B?[m.wall,m.lower,"#ba704d"][(we+Math.round(We*10+60))%3]:Le<1.48?m.lower:m.wall;b(E,-5.9,Le,(pt+xt)/2,Ae?.27:.22,Z-.012,xt-pt-.012,Dt)}}for(let we of[.13,4.8])b(E,0,we,-4.29,12,Ae?.2:.09,Ae?.3:.14,m.edge);if(b(E,-5.72,.13,.6,.14,.09,10.2,m.edge),b(E,-5.86,4.8,-1.35,Ae?.35:.2,Ae?.23:.1,6.1,m.edge),J||Ae||B){for(let we of[-5.77,-1.73,5.79])b(E,we,2.43,-4.25,Ae?.22:.13,4.8,Ae?.28:.14,m.edge);for(let we of[-4.36,1.62])b(E,-5.7,2.41,we,.16,4.7,Ae?.22:.14,m.edge)}if(B){for(let we of[-5.78,-1.73,5.78])for(let Le=.35;Le<4.65;Le+=.52)Te(E,we,Le,-4.16,.065,"#a1a69c");b(E,0,.76,-4.47,11.96,1.52,.16,"#67433e");for(let[we,Le]of[[-5.62,.72],[2.03,7.91]])b(E,we,3.12,-4.47,Le,3.2,.16,"#67433e");b(E,-3.6,4.53,-4.47,3.32,.46,.16,"#67433e"),b(E,-5.9,.76,.59,.16,1.52,10.17,"#67433e"),b(E,-5.9,3.1,-1.4,.16,3.2,6.2,"#67433e");for(let we of[4.44,4.65])b(E,0,we,-4.29,11.84,.055,.18,we>4.5?m.edge:m.accent);for(let we of[-5.77,-1.73,5.79]){b(E,we,2.44,-4.15,.059,4.75,.047,m.accent);for(let Le of[.24,1.65,3.01,4.6])b(E,we,Le,-4.137,.118,.081,.09,m.edge)}}if(j){for(let we of[.25,1.48,4.54,4.7])b(E,0,we,-4.28,11.85,.07,.08,"#fff4df"),b(E,-5.71,Math.min(we,1.48),.6,.08,.07,10.06,"#fff4df");for(let we=-5.23;we<5.6;we+=1.32){for(let Le of[-.5,.5])b(E,we+Le,.86,-4.23,.032,.97,.026,"#fff3db");for(let Le of[.37,1.34])b(E,we,Le,-4.23,1.03,.03,.026,"#fff3db")}for(let we of[2.35,4.68]){for(let Le of[-.96,.96])b(E,we+Le,3.07,-4.26,.04,2.17,.05,"#fff5e3");for(let Le of[1.97,4.17])b(E,we,Le,-4.26,1.96,.04,.05,"#fff5e3")}}if(fe){b(E,0,1.5,-4.26,11.85,.075,.12,m.wood),b(E,-5.7,1.5,.6,.12,.075,10.09,m.wood);for(let we=-5.7;we<5.9;we+=.36)b(E,we,.78,-4.27,.026,1.3,.03,"#bccdc2")}if(J)for(let we=0;we<7;we++)for(let Le=0;Le<4;Le++){let We=-4.47+Le*2.98,pt=-3.75+we*1.455;b(E,We,-.038,pt,2.96,.065,1.435,m.edge),b(E,We,-.006,pt,2.81,.012,1.285,m.floor[(we+Le)%3]);for(let xt=0;xt<11;xt++)b(E,We,.001,pt-.55+xt*.11,2.76,.004,.018,"#a9a578")}else if(B){for(let we=0;we<21;we++){let Le=-4.47+(we+.5)*.483;for(let We=0;We<=5;We++){let pt=-5.94+We*2.38-we%3*.793,xt=Math.max(-5.94,pt),Dt=Math.min(5.94,pt+2.364);if(Dt<=xt)continue;let cn=(xt+Dt)/2;b(E,cn,-.032,Le,Dt-xt,.054,.472,m.floor[(we*7+We*5)%3]),b(E,cn,-.004,Le+.103,(Dt-xt)*.62,.003,.017,m.wood)}}for(let we of[-5.98,5.98])b(E,we,-.03,.6,.138,.063,10.35,m.edge);for(let we of[-4.51,5.72])b(E,0,-.03,we,12.02,.063,.14,m.edge)}else if(fe)for(let Le=0;Le<17;Le++)for(let We=0;We<20;We++){let pt=-5.662+We*.596,xt=-4.47+.596/2+Le*.596,Dt=Le===0||Le===16||We===0||We===19,cn=Math.min(.596,5.68-(xt-.596/2));b(E,pt,-.032,xt-(.596-cn)/2,.596-.017,.05,cn-.017,Dt?m.edge:m.floor[(Le*2+We)%3]),Dt&&b(E,pt,-.004,xt,.2,.006,.2,"#eee9d5",Math.PI/4)}else for(let we=0;we<23;we++)for(let Le=0;Le<8;Le++){let We=-5.96+Le*1.49,pt=-4.46+we*.442;if(j){let xt=(we+Le)%2===0;for(let Dt=0;Dt<3;Dt++)b(E,We+.745+(xt?(Dt-1)*.49:0),-.032,pt+.223+(xt?0:(Dt-1)*.145),xt?.48:1.47,.05,xt?.432:.139,m.floor[Dt])}else{b(E,We+.745,-.032,pt+.223,1.474,.05,.432,m.floor[(we+Le)%3]);for(let xt of[-.12,.12])b(E,We+.745,-.005,pt+.223+xt,1.2,.004,.009,m.wood)}}for(let we of[-1.65,1.65])b(M,we,0,.1,Ae?.2:.12,2.9,.28,m.wood);for(let we of[-1.4,1.4])b(M,0,we,.1,3.5,Ae?.18:.12,.28,m.wood);if(b(M,0,-1.48,.24,3.7,.14,.68,m.wood),J)b(M,0,0,.014,3.19,2.67,.03,"#eee9cb"),sn(M,0,0,.11,3.15,2.62,m.wood);else if(j){for(let we of[-.52,.52])b(M,we,-.22,.15,.055,2.25,.08,"#fff5df");for(let we=-14;we<=14;we++){let Le=we/14,We=.62+.72*Math.sqrt(Math.max(0,1-Le*Le));b(M,Le*1.53,We,.17,.117,.12,.12,"#fff6e2"),We<1.28&&b(M,Le*1.53,(We+1.36)/2,.06,.114,1.36-We,.1,m.wall)}b(M,0,-.24,.15,3.16,.055,.08,"#fff5df")}else{for(let we=1;we<(B?5:3);we++)b(M,-1.65+we*3.3/(B?5:3),0,.14,B?.05:.07,2.7,.09,m.edge);for(let we of B?[-.68,0,.68]:[0])b(M,0,we,.14,3.24,.06,.09,m.edge)}if(fe)for(let we of[-1,1]){b(M,we*1.85,0,.25,.38,2.88,.11,m.edge);for(let Le=0;Le<19;Le++)b(M,we*1.85,-1.29+Le*.143,.33,.34,.065,.1,m.accent)}if(Ae){b(M,0,1.52,.05,3.96,.21,.45,m.edge);for(let we of[-1.74,1.74])for(let Le of[-1.32,1.32])Te(M,we,Le,.27,.09,"#343f37")}J||bt(M,.34,j?"#fff6e6":fe?"#f3f0dd":Ae?"#d8c29f":B?"#d8cbb7":m.wall,fe?m.wood:m.accent,m.wood);let et=J?"#e2ddbe":B?m.edge:j?m.wall:m.wood;dt(T,et,m.edge,J?m.wood:m.edge,J?6:B?4:3,J?6:j?3:2);let st=B?"#485464":j?"#688080":fe?"#477f98":Ae?"#3c594c":"#595455";fn(Ve("",0,0,-4.46,0,E),12.24,m.edge,st,m.wood),fn(Ve("",-5.9,0,-1.27,Math.PI/2,E),6.14,m.edge,st,m.wood),b(E,-5.85,1.59,3.72,.47,.1,4.04,m.wood),ai()}function Wn(u,m){let E=O[u],M=Ve(u,0,0,0,0,E);(ue[u]||(ue[u]={}))[m]=M;let T=(j=1.15)=>{b(M,0,.76,0,j,.12,.8,h.oak),b(M,0,.694,0,j-.038,.045,.777,h.wood),(m==="telephone"||m==="instant")&&(b(M,0,.479,0,j-.265,.42,.61,h.wood),b(M,0,.49,.32,j-.338,.329,.05,h.cream),b(M,0,.533,.367,.168,.04,.046,h.brass));for(let fe of[-1,1])for(let Ae of[-1,1])b(M,fe*(j/2-.12),.37,Ae*.28,.12,.74,.12,h.edge)},J=(j,fe,Ae=1.45,Z=.9)=>{b(M,0,j,fe,Ae+.16,Z+.16,.16,h.dark),b(M,0,j,fe+.09,Ae,Z,.035,h.tealDark);for(let me=0;me<8;me++)Te(M,-.52+me*.14,j-.25+me%3*.15,fe+.115,.1,me%2?h.mustard:h.tealLight)},B=(j,fe)=>{b(M,0,j,0,.8,fe?.94:.19,fe?.22:.57,h.teal),fe||(b(M,0,j-.143,0,.74,.108,.52,h.tealDark),b(M,0,j+.097,.07,.41,.036,.37,h.cream),b(M,0,j+.12,.07,.17,.028,.16,h.tealDark));for(let Z=0;Z<10;Z++){let me=Z*Math.PI/5;Te(M,Math.cos(me)*.16,fe?j-.07+Math.sin(me)*.16:j+.13,fe?.14:.07+Math.sin(me)*.16,.065,h.brass)}let Ae=fe?.23:-.146;b(M,0,j+(fe?.3:.23),Ae,.72,.11,.125,h.rose);for(let Z of[-.34,.34])b(M,Z,j+(fe?.25:.19),fe?.25:Ae,.184,.23,.225,h.rose),b(M,Z,j+(fe?.223:.105),fe?.25:Ae,.2,.042,.24,h.edge);for(let Z=0;Z<16;Z++)Te(M,.44+Z%2*.06,j-.04-Z*.035,.1,.06,h.dark)};if(m==="chess"){T(1.55),b(M,0,.87,0,1.5,.12,1.3,h.edge);for(let j=0;j<8;j++)for(let fe=0;fe<8;fe++)b(M,-.56+j*.16,.94,-.56+fe*.16,.155,.025,.155,(j+fe)%2?h.cream:h.tealDark);for(let j=0;j<8;j++)for(let fe of[-1,1]){let Ae=-.56+j*.16,Z=fe*.56,me=fe<0?h.cream:h.rose;b(M,Ae,.978,Z,.122,.049,.122,me),b(M,Ae,1.044,Z,.07,.12,.07,me),Te(M,Ae,1.1+j%3*.015,Z,.08,me),b(M,Ae,.982,fe*.4,.093,.058,.093,me),Te(M,Ae,1.046,fe*.4,.072,me)}for(let j of[-1,1])b(M,j*.689,.933,0,.032,.018,1.27,h.brass),b(M,0,.627,j*.292,1.25,.183,.072,h.wood),b(M,0,.612,j*.358,.217,.051,.093,h.brass)}else if(m==="arcade"){b(M,0,.64,0,1.14,1.28,.95,h.teal),b(M,0,1.43,-.26,1.14,1.62,.44,h.teal),J(1.62,.005,.88,.66),b(M,0,2.25,-.06,1.2,.27,.8,h.rose),b(M,0,1.22,.31,1.2,.13,.62,h.dark),b(M,-.3,1.38,.37,.055,.22,.055,h.edge),Te(M,-.3,1.5,.37,.13,h.rose);for(let j=0;j<3;j++)Te(M,.13+j*.17,1.31,.39,.1,j%2?h.mustard:h.tealLight);for(let j=0;j<6;j++)Te(M,-.4+j*.16,2.25,.35,.08,h.cream)}else if(m==="console"){J(.1,.03),b(M,0,-.63,.16,1.62,.1,.45,h.oak),b(M,0,-.51,.19,.7,.15,.28,h.cream);for(let j of[-.22,.22])Te(M,j,-.42,.3,.1,h.rose)}else if(m==="camera"||m==="instant"){let j=m==="camera"?1.65:1.08;if(m==="instant")T();else{b(M,0,.95,0,.07,1.18,.07,h.edge);for(let[fe,Ae]of[[-.5,.32],[.5,.32],[0,-.5]])nt(M,[0,1.25,0],[fe,.07,Ae],.065,h.edge)}b(M,0,j,0,.88,.57,.37,m==="instant"?h.cream:h.teal);for(let fe of[-1,1])b(M,0,j+fe*.222,0,.88,.078,.38,h.oak);b(M,-.06,j,.225,.412,.412,.131,h.dark),b(M,-.06,j,.305,.352,.352,.056,h.brass),b(M,-.06,j,.356,.286,.286,.079,h.navy),b(M,-.06,j,.395,.183,.183,.035,h.tealDark),b(M,-.108,j+.053,.409,.057,.057,.007,h.paper),b(M,.286,j+.103,.203,.133,.098,.048,h.cream),m==="camera"&&(b(M,0,1.319,0,.387,.106,.295,h.brass),b(M,0,1.225,0,.192,.083,.161,h.navy)),b(M,-.21,j+.33,-.02,.28,.11,.2,h.dark),Te(M,.28,j+.3,0,.12,h.rose),m==="instant"&&(b(M,0,j-.36,.23,.6,.025,.45,h.paper),b(M,0,j-.34,.23,.45,.012,.29,h.tealLight))}else if(m==="gallery"){b(M,0,.48,0,1.75,.065,.1,h.edge);for(let j=-1;j<=1;j++)b(M,j*.57,.07-j%2*.1,.04,.49,.67,.07,h.cream),b(M,j*.57,.12-j%2*.1,.085,.37,.43,.02,j===0?h.tealLight:h.rose),Te(M,j*.57,.44,.08,.09,h.brass)}else if(m==="telephone")T(),B(1.02,!1);else if(m==="wallPhone")B(0,!0),b(M,0,0,-.15,1.08,1.44,.1,h.oak);else if(m==="monitor")T(.9),b(M,0,1.08,0,.14,.35,.15,h.navy),b(M,0,1.48,0,1.13,.73,.12,h.navy),b(M,0,1.48,.071,.97,.57,.025,h.teal),b(M,-.18,1.56,.09,.47,.04,.025,h.paper),b(M,-.25,1.44,.09,.33,.04,.025,h.tealLight),b(M,0,.955,.32,.63,.04,.2,h.cream);else if(m==="pedestal")T(.8),b(M,0,.99,0,.52,.34,.44,h.teal),b(M,0,1.18,0,.58,.045,.5,h.paper),Te(M,0,1.28,0,.16,h.brass);else if(m==="globe"){b(M,0,.78,0,.86,.08,.86,h.oak),b(M,0,.72,0,.76,.05,.76,h.wood),b(M,0,.23,0,.66,.055,.66,h.wood);for(let Le of[-.3,.3])for(let We of[-.3,.3])b(M,Le,.38,We,.09,.76,.09,h.edge);b(M,-.09,.29,.08,.36,.065,.075,h.paper),b(M,-.09,.295,.08,.045,.072,.082,h.brass),b(M,.17,.28,-.08,.13,.045,.13,h.brass),b(M,.17,.305,-.08,.08,.016,.08,h.tealDark),b(M,0,.85,0,.44,.06,.44,h.edge),b(M,0,.905,0,.3,.05,.3,h.wood),b(M,0,.97,0,.1,.09,.1,h.brass);let j=Ve(u,0,1.42,0,0,M);j.rotation.z=at.degToRad(-23.5);for(let Le=-7;Le<=7;Le++){let We=Le/7*(Math.PI*.52);Te(j,Math.cos(We)*.44,Math.sin(We)*.44,0,.055,h.brass)}b(j,0,.41,0,.05,.12,.05,h.brass),b(j,0,-.41,0,.05,.12,.05,h.brass),Te(j,0,.48,0,.078,h.brass),Te(j,0,-.475,0,.066,h.brass);let fe=Ve(u,0,0,0,0,j);fe.userData.variant="globe";let Ae=.078,Z=(Le,We)=>Le>.14&&Le<.78&&We>.2&&We<2.25||Le>-.48&&Le<.24&&We>-.22&&We<.75||Le>.18&&Le<.76&&We>-2.35&&We<-1.05||Le>-.58&&Le<.14&&We>-1.38&&We<-.58||Le>-.52&&Le<-.18&&We>1.85&&We<2.65,me=[[.55,2.08],[.69,2.03],[.39,1.99],[.84,.28],[.89,.01],[.71,-.06],[.71,-1.29],[.6,-2.06],[.34,1.27],[-.41,-.81],[-.59,2.64],[.52,.54]],et=[];for(let Le=-4;Le<=4;Le++)for(let We=-4;We<=4;We++)for(let pt=-4;pt<=4;pt++){let xt=Le*Le+We*We+pt*pt;if(xt>18.2||xt<10.2)continue;let Dt=Math.sqrt(xt)||1,cn=Le/Dt,Ti=We/Dt,Fi=pt/Dt,Fs=Math.asin(Ti),sl=Math.atan2(Fi,cn),Va,al,Rp=!1;if(Math.abs(We)>=4||Math.abs(We)===3&&(Le+pt&1)===0)Va="#edf4f6",al="#6a8198";else if(Z(Fs,sl)){let Pp=(Le+We+pt&3)===0;Va=Pp?"#cfa96c":(Le^pt)&1?"#6aa063":"#87b575",al=Pp?"#49493f":"#274142",Rp=me.some(([v0,_0])=>Math.abs(Fs-v0)<.19&&Math.abs(sl-_0)<.24)}else Va=Le+We+pt&1?"#3b7ea4":"#2f6a8d",al=Le+We+pt&1?"#193550":"#142a40";Te(fe,Le*Ae,We*Ae,pt*Ae,Ae*1.03,Va),et.push({nx:cn,ny:Ti,nz:Fi,dayTint:Va,nightTint:al,isCity:Rp})}ai();let st=fe.children.find(Le=>Le.isInstancedMesh)||null,we=new en;we.userData.station=u,fe.add(we),F.set(u,{spinner:fe,earthMesh:st,voxelMeta:et,overlay:we,overlayDisposables:[],beacons:[],traveler:null,arcCurve:null,spinSpeed:.38,hoverLift:0}),Qo(u),op(u,ie.get(u)||null);return}ai()}for(let[u,m,E]of[["game",.6,3.5],["image",2.9,4.65],["together",-2.2,4.5]])O[u]=Ve(u,m,0,E),G[u]={},Wn(u,Object.keys(H[u])[0]);function ai(){for(let[u,m]of k){let E=new Zn(Ne,u.userData.material||Se,m.length);m.forEach((M,T)=>{Ue.set(M.x,M.y,M.z),it.set(M.w,M.h,M.d),Ye.setFromEuler(new Yn(0,M.ry,M.rz)),Ie.compose(Ue,Ye,it),E.setMatrixAt(T,Ie),E.setColorAt(T,lt.set(M.tint))}),E.castShadow=!0,E.receiveShadow=!0,E.userData.station=u.userData.station,E.userData.baseColors=m.map(M=>M.tint),E.userData.variant=u.userData.variant||"",u.add(E),V.push(E)}k.clear(),S.dataset.voxelCount=String(Ut)}ai();let jn=new Co,wn=new os;wn.castShadow=!0,wn.shadow.mapSize.set(2048,2048),Object.assign(wn.shadow.camera,{left:-15,right:15,top:15,bottom:-15,near:.5,far:52}),wn.shadow.normalBias=.023,wn.shadow.bias=-12e-5,wn.shadow.radius=3.5;let Mi=new os;Mi.position.set(5,6,10);let bs=new os;bs.position.set(-8,3,3),Q.add(jn,wn,Mi,bs);let Ss=new Or("#ffad5f",1,6,1.6);Ss.position.set(-1.98,1.78,-.97),pe.add(Ss);let Es=new Or("#ffb663",1,5,1.6);Es.position.set(-1.13,2.07,-.11),Jt.add(Es);let Ta=new Or("#ffb459",1,6,1.6);Ta.position.set(.15,2,.12),O.readingLamp.add(Ta);let vt=new Or("#ffb05b",1,6.75,1.7);vt.position.set(1.13,2.65,-.37),Et.add(vt);let oi=document.createElement("canvas");oi.width=oi.height=64;let Un=oi.getContext("2d"),bi=Un.createLinearGradient(0,0,0,64);bi.addColorStop(0,"rgba(0,0,0,.34)"),bi.addColorStop(1,"rgba(0,0,0,0)"),Un.fillStyle=bi,Un.fillRect(0,0,64,64);let wa=new ii(oi),Di=document.createElement("canvas");Di.width=Di.height=64;let Wr=Di.getContext("2d"),kt=Wr.createLinearGradient(0,0,64,0);kt.addColorStop(0,"rgba(0,0,0,.34)"),kt.addColorStop(1,"rgba(0,0,0,0)"),Wr.fillStyle=kt,Wr.fillRect(0,0,64,64);let Si=new ii(Di),jr=new kn(1,1),Xn=new nn({map:wa,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1}),Nn=new nn({map:Si,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1}),vn=new At(jr,Xn);vn.rotation.x=-Math.PI/2,vn.position.set(0,.012,-3.86),vn.scale.set(11.86,1.05,1),vn.renderOrder=1;let Ki=new At(jr,Nn);Ki.rotation.x=-Math.PI/2,Ki.position.set(-5.29,.012,.62),Ki.scale.set(1.05,10.02,1),Ki.renderOrder=1,Q.add(vn,Ki);let $i=jm(Q,Y);S.dataset.environment="courtyard";let An=new Io(new Sn,"#dfb55d");An.material.depthTest=!0,An.material.transparent=!0,An.material.opacity=.32,An.visible=!1,An.renderOrder=8,Q.add(An);let Nt=document.createElement("div");Nt.className="home-room-hover-title",Nt.hidden=!0,Nt.setAttribute("role","tooltip"),S.appendChild(Nt);let Qi=!1,li="",ch="",Ts=0,Go=()=>{Ts&&(clearTimeout(Ts),Ts=0)},er=()=>{Go(),Qi=!1,li="",ch="",Nt.hidden=!0,Nt.classList.remove("is-interactive")},qd=()=>{Ts||!li||(Ts=setTimeout(()=>{Ts=0,!Qi&&Qt!==li&&er()},180))},Yd=()=>{li&&(Qi=!0,Go())},Zd=()=>{li&&!Qi&&(Qi=!0,Go())},Jd=()=>{Qi=!1,Qt!==li&&qd()},Kd=u=>{u.stopPropagation()},$d=u=>{if(!u.target?.closest?.("[data-globe-tip-action]")||!li)return;u.preventDefault(),u.stopPropagation();let E=li;er(),w.onSelect?.(E)};Nt.addEventListener("pointerenter",Yd),Nt.addEventListener("pointermove",Zd),Nt.addEventListener("pointerleave",Jd),Nt.addEventListener("pointerdown",Kd),Nt.addEventListener("click",$d),An.material.fog=!1;let Ui=new Po(12,48,"#547d71","#8ba698");Ui.material.fog=!1,Ui.position.set(0,.04,.6),Ui.scale.z=.85,Ui.visible=!1,Ui.material.transparent=!0,Ui.material.opacity=.3,Q.add(Ui);let $n=!1,_r=!1,Vo=0,qn="overview",Qt="",Pt=!0,ci=!1,Aa=-1,It=null,hh=0,tr=!1,ws=0,As=0,Ca=0,xr=!1,Xr=0,mt=!1,Cn="lounge",yr=[],Cs=[],On=null,Ei="classic",Ft=null,Ni={},nr={},hi={},Oi={},ir={},Rs={},ui="",rr=!1,Ra=[],uh=!!w.reducedMotion,Fn=uh||!!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,dh=window.matchMedia?.("(prefers-reduced-motion: reduce)"),ph=new da,fh=new da,Qd=new Re,Wo={x:0,y:0},Rn=null,sr=null,Pa={},Ia={photo:null,work:null},mh=0,di=Hm(Q,()=>({bounds:a,obstacles:[{id:"door-sweep",x:4.8,z:1.365,halfX:1.18,halfZ:1.285,angle:0},...Object.keys(P).filter(u=>u!=="rug"&&O[u]?.visible&&hi[u]==="floor").map(u=>{let m=Mh(u);return{id:u,x:m.center.x,z:m.center.z,halfX:m.half.x,halfZ:m.half.z,angle:O[u].rotation.y}})],desk:O.desk.visible?{approach:O.desk.localToWorld(new L(-.4,0,2.28)),seat:O.desk.localToWorld(new L(-.4,.795,1.27)),angle:O.desk.rotation.y+Math.PI-.18}:null}),u=>w.onResidentChange?.(u)),gh=0,qm=new yn(new L(0,1,0),0);for(let u of Object.keys(P)){let m=O[u];m.updateWorldMatrix(!0,!0);let E=m.matrixWorld.clone().invert(),M=new Sn;m.traverse(T=>{T.isInstancedMesh&&(T.computeBoundingBox(),M.union(T.boundingBox.clone().applyMatrix4(E.clone().multiply(T.matrixWorld))))}),ir[u]=M,Rs[u]={legacy:M.clone()},nr[u]=H[u]?Object.keys(H[u])[0]:"default",hi[u]=u==="calendar"?"left-wall":u==="art"?"back-wall":"floor",Oi[u]={x:m.position.x,y:m.position.y,z:m.position.z,rotation:m.rotation.y*180/Math.PI,style:"oak",model:nr[u],surface:hi[u]},Ni[u]="oak"}function Ym(u,m){if(u==="rug")return;let E=O[u],M=E.userData.contactShade;if(m!=="floor"){M&&(M.visible=!1);return}let T=ir[u];if(T.isEmpty())return;M||(M=new At(ve,xe),M.rotation.x=-Math.PI/2,M.renderOrder=2,E.add(M),E.userData.contactShade=M);let J=T.getCenter(Ue),B=T.getSize(it);M.visible=!0,M.position.set(J.x,.053,J.z),M.scale.set(B.x*1.33+.46,B.z*1.33+.46,1)}let ep=[];function pi(u,m,E,M,T=1){let J=new nn({color:M,transparent:T<1,opacity:T,depthWrite:T===1});ep.push(J);let B=new At(Ne,J);return B.position.set(...m),B.scale.set(...E),u.add(B),B}let tp=Ve("",-.32,.94,.02,0,O.stool),np=Array.from({length:7},(u,m)=>pi(tp,[0,m*.1,0],[.08,.07,.07],"#f9eee0",.35)),La=Ve("",0,1.8,0,0,O.garden);pi(La,[0,0,0],[.07,.2,.07],"#6b533c");let Zm=[-1,1].map(u=>{let m=Ve("",u*.04,0,0,0,La);return pi(m,[u*.11,.045,0],[.22,.21,.045],"#e3b15e"),pi(m,[u*.08,-.09,0],[.15,.11,.045],"#e6d5a3"),pi(m,[u*.16,.08,.025],[.06,.07,.025],"#825f4e"),m}),Mr=Ve("",.86,-1.23,.41,0,mn);pi(Mr,[0,0,0],[.3,.25,.23],"#8c9e9a"),pi(Mr,[.14,.13,0],[.19,.2,.2],"#cabca0"),pi(Mr,[.24,.11,0],[.12,.065,.1],"#cb9a4c"),pi(Mr,[.19,.17,.105],[.035,.035,.02],"#344a47"),pi(Mr,[-.18,-.01,0],[.18,.08,.14],"#607d78");for(let u of[-.07,.07])pi(Mr,[u,-.15,.01],[.045,.1,.05],"#b08b52");let ip=Ve("",0,1.4,0,0,O.garden),Jm=Array.from({length:8},(u,m)=>pi(ip,[Math.sin(m*2.4)*.6,m%3*.24,Math.cos(m*2.4)*.6],[.06,.06,.06],"#e6f4ae")),jo={steam:tp,butterfly:La,bird:Mr,fireflies:ip};Object.values(jo).forEach(u=>{u.visible=!1});let Km={steam:"杯口升起一缕热气，慢慢散在小屋里。",butterfly:"一只小蝴蝶绕着绿植，轻轻停了一会儿。",bird:"窗沿落下一只小鸟，歪着脑袋看了看。",fireflies:"叶片间亮起几粒萤火，像藏起来的小星星。"},Bn="day",ar="unknown",Ps=!0,Is=!0,Xo=0,vh=0,Ls=0,qo=0,ln="",_h="",Da=40+Math.random()*35;function xh(){return!_r||mt||ci}function $m(){return{condition:ar,light:Bn,motion:Ps&&!Fn,events:Is,paused:xh(),weatherPaused:!_r||mt||!Ps||Fn,event:ln||null,eventElapsed:Ls,nextIn:Da,elapsed:Xo,precipitation:$i.getState().particles>0,courtyard:$i.getState(),fog:{near:Q.fog?.near,far:Q.fog?.far}}}function Ua(){Object.values(jo).forEach(u=>{u.visible=!1}),ln="",Ls=0,qo=0,Da=90+Math.random()*150,Pt=!0,w.onMoment?.(null)}function rp(u=!1){if($n||xh()||ln||u&&!Is)return!1;let m=!["rain","snow","storm","mist"].includes(ar),E=["steam"];Bn==="night"&&m&&E.push("fireflies"),Bn!=="night"&&m&&E.push("bird"),Bn!=="night"&&["clear","cloudy"].includes(ar)&&E.push("butterfly");let M=E.filter(T=>T!==_h);return ln=(M.length?M:E)[Math.floor(Math.random()*(M.length||E.length))],_h=ln,Ls=0,qo=12,jo[ln].visible=!0,Yo(0),Pt=!0,Yt(),w.onMoment?.({id:ln,caption:Km[ln]}),!0}function Yo(u){ln==="steam"&&np.forEach((m,E)=>{let M=(E/np.length+u*.2)%1;m.position.set(Math.sin(M*7+E)*.08,M*.72,Math.cos(M*6)*.025),m.material.opacity=Math.sin(M*Math.PI)*.46}),ln==="butterfly"&&(La.position.set(Math.sin(u*.7)*.52,1.85+Math.sin(u*.9)*.18,Math.cos(u*.7)*.42),La.rotation.y=-u*.7,Zm.forEach((m,E)=>{m.rotation.y=(E?1:-1)*(.4+Math.sin(u*9)*.55)})),ln==="bird"&&(Mr.rotation.y=Math.sin(u*.6)*.25),ln==="fireflies"&&Jm.forEach((m,E)=>{m.position.set(Math.sin(E*2.4+u*.3)*.65,E%3*.24+Math.sin(u*.6+E)*.1,Math.cos(E*2.4+u*.3)*.6)})}function Zo(u){let m=xh();for(let[M,T]of Object.entries(jo)){let J=M===ln&&!m;T.visible!==J&&(T.visible=J,Pt=!0)}if(!_r||mt)return;let E=Math.min(u,.1);ln&&!m?(qo-=E,qo<=0&&Ua()):!m&&Is&&!Rn&&!It&&(Da-=E,Da<=0&&rp(!0)),!(!Ps||Fn)&&(Xo+=E,vh+=E,ln&&!m&&(Ls+=E),!(vh<1/24)&&(vh=0,$i.tick(Xo)&&(Pt=!0),ln&&!m&&(Yo(Ls),Pt=!0)))}function Qm(u={}){let m=["clear","cloudy","rain","snow","storm","mist"].includes(u.condition)?u.condition:"unknown",E=Ps!==(u.motion!==!1),M=Is!==(u.events!==!1);Ps=u.motion!==!1,Is=u.events!==!1,m!==ar&&(ar=m,ln&&Ua(),Os(Bn,!0)),M&&!Is&&ln&&Ua(),E&&(Ps||Yo(0),Pt=!0,Yt()),w.onAtmosphereChange?.()}function e0(){Ua(),_h="",Xo=0,Ls=0,Da=40+Math.random()*35,ar="unknown",Os(Bn,!0)}let qr=u=>Math.round(u*100)/100;function Qn(){return{version:1,houseStyle:Ft?.target||Ei,items:{...structuredClone(oe),...Object.fromEntries(Object.keys(P).map(u=>[u,{x:qr(O[u].position.x),y:qr(O[u].position.y),z:qr(O[u].position.z),rotation:qr(at.radToDeg(O[u].rotation.y)),style:Ni[u],model:nr[u],surface:hi[u],...se.has(u)?{stored:!0}:{}}]))}}}function Jo(u){return O[u].updateWorldMatrix(!0,!0),ir[u].clone().applyMatrix4(O[u].matrixWorld)}function t0(){return ui||(se.has(Cn)?"已收纳。位置与外观仍保留，功能可以从清单打开。":hi[Cn]!=="floor"?"沿墙拖动；方向键左右移动、上下调高低。挂件会避开窗户和家具。":Cn==="rug"?"地毯可铺在家具下。拖动摆放，空白处旋转视角。":"拖动摆放，重叠时保留上一个位置。方向键微调，R 旋转，Ctrl / ⌘ Z 撤销。")}function Yr(){S.dataset.placementBlocked=String(rr),w.onEditorChange?.({editing:mt,houseStyle:Ei,id:Cn,label:P[Cn],item:Qn().items[Cn],canUndo:yr.length>0,canRedo:Cs.length>0,hint:t0(),blocked:rr})}function Ds(u){JSON.stringify(u)!==JSON.stringify(Qn())&&(yr.push(u),yr.length>60&&yr.shift(),Cs=[]),Yr()}function Ko(u){if(typeof u!="string")return"classic";let m=y[u]||u;return Object.hasOwn(p,m)?m:"classic"}function Na(u){let m=Ko(u);if(S.dataset.houseStyle=m,$i.setWorld(m),m===Ei){Os(Bn,!0);return}m!=="classic"&&!ye[m]&&Vr(m),Ei=m;for(let T of[le,Be,W,rn,Wt])T.visible=m==="classic";for(let[T,J]of Object.entries(ye))J.visible=T===m,J.userData.parts.forEach(B=>{B.visible=J.visible});let E=_[m],M=E?{[h.tealDark]:E.edge,[h.edge]:E.edge,[h.wood]:E.wood,[h.oak]:E.wood,"#c6cab9":E.floor[1]}:{};for(let T of[Fe,Lt])T.traverse(J=>{!J.isInstancedMesh||J.material!==Se||(J.userData.baseColors.forEach((B,j)=>{J.setColorAt(j,lt.set(M[B]||B))}),J.instanceColor.needsUpdate=!0)});if(Q.updateMatrixWorld(!0),Qt="",Pt=!0,_e.shadowMap.needsUpdate=!0,tr&&qn==="overview"&&!mt&&!ci&&!It&&za===null){let T=Ba();de.position.fromArray(T.position),be.target.fromArray(T.target),de.fov=T.fov,de.updateProjectionMatrix()}Os(Bn,!0)}function yh(u,m){let E=Ko(u);if(E===Ei&&!Ft){m?.();return}if(Fn||!_r){Ft=null,lr(1),Na(E),m?.(),Yt();return}let M=Ft?I:1;Ft={target:E,phase:"degrade",elapsed:0,degradeDuration:Math.max(.18,.44*M),growDuration:.62,startProgress:M,onCommitted:m},Pt=!0}function n0(u){if(!Ft)return;Ft.elapsed+=Math.min(u,.06);let m=E=>E<.5?2*E*E:1-Math.pow(-2*E+2,2)/2;if(Ft.phase==="degrade"){let E=Math.min(1,Ft.elapsed/Ft.degradeDuration),M=at.lerp(Ft.startProgress,0,m(E));lr(M),E>=1&&(Na(Ft.target),Ft.onCommitted?.(),Ft.onCommitted=null,Ft.phase="grow",Ft.elapsed=0,lr(0))}else{let E=Math.min(1,Ft.elapsed/Ft.growDuration),M=1-Math.pow(1-E,3);lr(M),E>=1&&(Ft=null,lr(1),_e.shadowMap.needsUpdate=!0)}Pt=!0}function i0(u){if(!mt)return;let m=Qn(),E=Ko(u);E===Ei&&!Ft||yh(E,()=>Ds(m))}function sp(u,m){if(Ni[u]===m)return;let E=!H[u]&&c.includes(m),M=d[m];E&&!G[u][m]&&(Ms(u,m),ai()),Ni[u]=m;let T=m==="cream"?{[h.oak]:"#e6ddc6",[h.wood]:"#c8b696",[h.edge]:"#ab987d",[h.teal]:"#d5cdb5",[h.tealDark]:"#879287",[h.tealLight]:"#e8dcc5",[h.rose]:"#cfa796"}:m==="ink"?{[h.oak]:"#78654f",[h.wood]:"#675541",[h.edge]:"#3f464b",[h.teal]:"#3f546c",[h.tealDark]:"#293b50",[h.tealLight]:"#74899b",[h.rose]:"#bc794f"}:M?{[h.oak]:M.wood,[h.wood]:M.wood,[h.edge]:M.edge,[h.teal]:M.accent,[h.tealDark]:M.dark,[h.tealLight]:M.light,[h.rose]:M.rose,"#d8b68b":M.wood,"#c9a779":M.light,"#dc9b79":M.rose}:{};m==="oak"&&q.has(u)&&(T[h.teal]=q.get(u).accent);let J=["#6e9990","#82a89a","#a9c3ac","#c89669","#d4a87a","#bd895d","#e5d8b8","#dbcaab","#6b9890","#498985","#c97149"];O[u].traverse(B=>{!B.isInstancedMesh||B.userData.variant||(B.userData.baseColors.forEach((j,fe)=>{let Ae=m!=="oak"&&J.includes(j)?M?.fabric||(m==="cream"?"#e1d7c4":"#546c85"):j;B.setColorAt(fe,lt.set(T[j]||Ae))}),B.instanceColor.needsUpdate=!0)});for(let[B,j]of Object.entries(G[u])){j.visible=B===m;for(let fe of j.userData.doorPanels||[])fe.visible=j.visible}for(let B of Me[u]||[])B.visible=!E}function r0(u){let m=`${nr[u]}:${Ni[u]}`;if(!Rs[u][m]){let E=ne.map(B=>B.group.rotation.y);for(let B of ne)B.group.rotation.y=0;let M=O[u];M.updateWorldMatrix(!0,!0);let T=M.matrixWorld.clone().invert(),J=new Sn;M.traverse(B=>{if(B.isInstancedMesh){for(let j=B;j!==M;j=j.parent)if(!j.visible)return;B.boundingBox||B.computeBoundingBox(),J.union(B.boundingBox.clone().applyMatrix4(T.clone().multiply(B.matrixWorld)))}}),Rs[u][m]=J,ne.forEach((B,j)=>{B.group.rotation.y=E[j]})}ir[u]=Rs[u][m].clone()}function s0(u){return H[u]?.[nr[u]]?.surfaces||["floor"]}function or(u,m={}){let E=O[u],M=Oi[u],T=(me,et)=>typeof me=="number"&&Number.isFinite(me)?me:et,J=H[u]&&typeof m.model=="string"&&Object.hasOwn(H[u],m.model)?m.model:M.model;if(J!==nr[u]){(q.has(u)||["game","image","together"].includes(u))&&!ue[u]?.[J]&&Wn(u,J);for(let[me,et]of Object.entries(ue[u]||{}))et.visible=me===J;nr[u]=J,Ni[u]=""}sp(u,typeof m.style=="string"&&Object.hasOwn(o,m.style)?m.style:"oak"),r0(u);let B=s0(u);hi[u]=B.includes(m.surface)?m.surface:B.includes(M.surface)?M.surface:B[0];let j=hi[u],fe=j!=="floor";Ym(u,j),E.rotation.y=fe?j==="left-wall"?Math.PI/2:0:at.degToRad((T(m.rotation,M.rotation)%360+360)%360);let Ae=ir[u].clone().applyMatrix4(new ot().makeRotationY(E.rotation.y));E.position.x=qr(at.clamp(T(m.x,M.x),a.minX-Ae.min.x,a.maxX-Ae.max.x)),E.position.z=qr(at.clamp(T(m.z,M.z),a.minZ-Ae.min.z,a.maxZ-Ae.max.z)),j==="back-wall"&&(E.position.z=a.minZ-Ae.min.z),j==="left-wall"&&(E.position.x=a.minX-Ae.min.x);let Z=j==="left-wall"&&E.position.z+Ae.max.z>a.lowWallStart?a.lowWallTop:a.wallTop;E.position.y=fe?qr(at.clamp(T(m.y,M.y||2.8),.22-Ae.min.y,Z-Ae.max.y)):0,E.updateWorldMatrix(!0,!0),Pt=!0,_e.shadowMap.needsUpdate=!0}function Mh(u){let m=O[u],E=ir[u],M=E.getCenter(new L),T=E.getSize(new L).multiplyScalar(.5),J=m.localToWorld(M),B=m.rotation.y;return{center:J,half:T,axes:[new L(Math.cos(B),0,-Math.sin(B)),new L(Math.sin(B),0,Math.cos(B))]}}function a0(u,m){let E=m.center.clone().sub(u.center);return Math.abs(E.y)>=u.half.y+m.half.y-.025?!1:[...u.axes,...m.axes].every(M=>{let T=J=>J.half.x*Math.abs(J.axes[0].dot(M))+J.half.z*Math.abs(J.axes[1].dot(M));return Math.abs(E.dot(M))<T(u)+T(m)-.025})}function Oa(u,m=Object.keys(P)){let E=Jo(u),M=hi[u];if(E.min.x<a.minX-.015||E.max.x>a.maxX+.015||E.min.z<a.minZ-.015||E.max.z>a.maxZ+.015||E.min.y<-.1||E.max.y>a.wallTop+.015)return"超出房间边界";if(M==="left-wall"&&E.max.z>a.lowWallStart&&E.max.y>a.lowWallTop+.015)return"此处是矮墙，挂件需要降低或移向里侧";if(M==="back-wall"&&E.max.x>-5.55&&E.min.x<-1.55&&E.max.y>1.38&&E.min.y<4.55)return"这里是窗户，请移到窗边的实墙";if(u!=="rug"&&E.max.x>3.62&&E.max.z>.08&&E.min.z<2.65&&E.min.y<3.48)return"请给房门留出开合空间";if(u==="rug")return"";let T=Mh(u),J=m.find(B=>B!==u&&B!=="rug"&&O[B]?.visible&&a0(T,Mh(B)));return J?`与${P[J]}重叠`:""}function $o(u,m,E){if(or(u,m),!Oa(u,E))return!0;let M=O[u].position.clone(),T=hi[u],J=[],B=T!=="floor";for(let j=-48;j<=48;j++)for(let fe=B?-19:-40;fe<=(B?19:40);fe++)J.push([j,fe]);J.sort((j,fe)=>j[0]**2+j[1]**2-fe[0]**2-fe[1]**2);for(let[j,fe]of J){let Ae=T==="left-wall"?M.x:M.x+j*.25,Z=T==="back-wall"?M.z:M.z+(B?-j:fe)*.25;if(or(u,{...m,x:Ae,z:Z,y:B?M.y+fe*.25:0}),!Oa(u,E))return!0}return!1}function bh(u,m,E=!1){let M=Qn().items[u];if(se.has(u))return or(u,m),!0;or(u,m);let T=Oa(u);return rr=!1,ui="",T&&!(E&&$o(u,m))?(or(u,M),rr=!0,ui=`${T}，已保留原位。可先移动家具再切换外观。`,!1):(T&&(ui="已放到附近的空位，可继续拖动微调。"),O[u].visible=!0,ae.delete(u),!0)}function Us(u){let m=u?.version===1&&u.items&&typeof u.items=="object"?u.items:Oi;for(let M of Object.keys(oe))delete oe[M];for(let[M,T]of Object.entries(m))/^ext-[0-9a-f]{24}$/.test(M)&&!P[M]&&T&&typeof T=="object"&&(oe[M]=structuredClone(T));Na(u?.version===1?u.houseStyle:"classic"),ui="",rr=!1,Ra=[];let E=[];for(let M of Object.keys(P)){O[M].visible=!0,ae.delete(M),se.delete(M);let T=m[M]&&typeof m[M]=="object"?m[M]:Oi[M];if(or(M,T),T.stored===!0){se.add(M),O[M].visible=!1;continue}if(Oa(M,E)&&(Ra.push(M),!$o(M,T,E)&&!$o(M,Oi[M],E))){if(q.has(M)){or(M,T),O[M].visible=!1,ae.add(M);continue}if(m!==Oi){Us(null),ui="原布局没有足够空位，已恢复默认布置；浏览器中的原记录仍保留。",Yr();return}}E.push(M)}Ra.length&&(ui=`已为${Ra.map(M=>P[M]).join("、")}避让重叠或门窗；保存后记住新位置。`),Yr(),Yt()}function Sh(u){if(u){for(let m of u.overlayDisposables||[])try{m.dispose?.()}catch{}u.overlayDisposables=[],u.beacons=[],u.traveler=null,u.arcCurve=null,u.overlay&&u.overlay.clear()}}function ap(u,m,E=.355){let M=at.degToRad(at.clamp(Number(u)||0,-90,90)),T=at.degToRad(at.clamp(Number(m)||0,-180,180));return new L(E*Math.cos(M)*Math.cos(T),E*Math.sin(M),E*Math.cos(M)*Math.sin(T))}function o0(){let u=new Date,m=Date.UTC(u.getUTCFullYear(),0,0),E=Math.floor((u.getTime()-m)/864e5),M=at.degToRad(-23.44*Math.cos(2*Math.PI*(E+10)/365)),T=u.getUTCHours()+u.getUTCMinutes()/60,J=at.degToRad((12-T)*15);return new L(Math.cos(M)*Math.cos(J),Math.sin(M),Math.cos(M)*Math.sin(J)).normalize()}function Qo(u){let m=F.get(u);if(!m?.earthMesh||!m.voxelMeta?.length)return;let E=o0(),M=Bn==="night"?1:Bn==="dusk"?.72:.42,T=new Ge,J=new Ge,B=new Ge("#efb468"),j=new Ge("#f6d67a"),fe=m.voxelMeta;for(let Ae=0;Ae<fe.length;Ae++){let Z=fe[Ae],me=Z.nx*E.x+Z.ny*E.y+Z.nz*E.z;if(me>.14)T.set(Z.dayTint);else if(me>=-.14){let et=(me+.14)/.28;T.set(Z.nightTint).lerp(J.set(Z.dayTint),et).lerp(B,(1-Math.abs(et*2-1))*.34)}else Z.isCity?T.set(Z.nightTint).lerp(j,.55+M*.42):T.set(Z.nightTint);m.earthMesh.setColorAt(Ae,T)}m.earthMesh.instanceColor&&(m.earthMesh.instanceColor.needsUpdate=!0),Pt=!0}function op(u,m){let E=F.get(u);if(!E?.overlay)return;Sh(E);let M=E.overlay,T=we=>(E.overlayDisposables.push(we),we),J=we=>we&&Number.isFinite(Number(we.lat))&&Number.isFinite(Number(we.lon)),B=T(new En(.038,.062,.038)),j=T(new En(.056,.056,.056)),fe=new L(0,1,0),Ae=(we,Le,We,pt,xt=.355)=>{let Dt=ap(we,Le,1).normalize(),cn=new en;cn.userData={station:u,baseRadius:xt,dir:Dt};let Ti=new At(B,T(new nn({color:We,toneMapped:!1})));Ti.position.y=.028,Ti.userData.station=u;let Fi=new At(j,T(new nn({color:pt,toneMapped:!1})));return Fi.position.y=.074,Fi.userData.station=u,cn.add(Ti,Fi),cn.position.copy(Dt).multiplyScalar(xt),cn.quaternion.setFromUnitVectors(fe,Dt),M.add(cn),E.beacons.push(cn),cn.position.clone()},Z=m?.primary;if(!J(Z)){Ae(35,118,"#d97a58","#f4ca64",.345),Pt=!0;return}let me=Ae(Number(Z.lat),Number(Z.lon),"#e06d53","#f4ca64"),et=Array.isArray(m?.waypoints)?m.waypoints.slice(0,6).filter(J):[];if(et.length){let we=T(new En(.028,.028,.028)),Le=T(new nn({color:"#fff6df",toneMapped:!1}));for(let We of et){let pt=new At(we,Le);pt.position.copy(ap(Number(We.lat),Number(We.lon),.362)),pt.userData.station=u,M.add(pt)}}let st=m?.companion_peer;if(m?.arc?.same_city||st?.co_present){let we=me.clone().normalize(),Le=new L().crossVectors(we,Math.abs(we.y)<.9?fe:new L(1,0,0)).normalize(),We=new L().crossVectors(we,Le).normalize(),pt=Array.from({length:25},(Dt,cn)=>{let Ti=cn/24*Math.PI*2;return me.clone().addScaledVector(we,.042).addScaledVector(Le,Math.cos(Ti)*.085).addScaledVector(We,Math.sin(Ti)*.085)}),xt=new ts(T(new Tt().setFromPoints(pt)),T(new vr({color:"#f6d67a",transparent:!0,opacity:.9,toneMapped:!1})));xt.userData.station=u,M.add(xt)}else if(J(st)){let we=Ae(Number(st.lat),Number(st.lon),"#4f9d95","#a7e6dc"),Le=me.distanceTo(we);if(Le>.03){let We=me.clone().add(we).multiplyScalar(.5);We.lengthSq()<1e-4&&We.set(0,1,0),We.normalize().multiplyScalar(.355*(1.34+Math.min(.32,Le*.35)));let pt=new rs(me.clone().multiplyScalar(1.06),We,we.clone().multiplyScalar(1.06)),xt=new ts(T(new Tt().setFromPoints(pt.getPoints(22))),T(new vr({color:"#f4ca64",transparent:!0,opacity:.82,toneMapped:!1})));xt.userData.station=u;let Dt=new At(T(new En(.036,.036,.036)),T(new nn({color:"#fff6df",toneMapped:!1})));Dt.position.copy(pt.getPoint(0)),Dt.userData.station=u,M.add(xt,Dt),E.arcCurve=pt,E.traveler=Dt}}Pt=!0}function l0(u,m){$n||!u||(ie.set(u,m?structuredClone(m):null),F.has(u)&&(op(u,m||null),Qo(u),Yt(!1)))}function lp(u){oe[u]=Qn().items[u],Sh(F.get(u)),O[u].traverse(m=>{if(!m.isInstancedMesh)return;let E=V.indexOf(m);E>=0&&V.splice(E,1),Ut-=m.count,m.dispose()}),O[u].removeFromParent();for(let m of[O,P,C,H,G,ue,Ni,nr,hi,Oi,ir,Rs])delete m[u];q.delete(u),F.delete(u),ae.delete(u),se.delete(u)}function cp(u){if($n||!Array.isArray(u))return;if(mt){ge=structuredClone(u);return}let m=u.filter(M=>/^ext-[0-9a-f]{24}$/.test(M?.id)),E=new Set(m.map(M=>M.id));for(let M of q.keys())E.has(M)||lp(M);for(let M of m){let T=M.id,J=["pedestal","camera","telephone","chess","gallery","monitor","globe"].includes(M.model)?M.model:"pedestal",B={...M,model:J,accent:/^#[0-9a-f]{6}$/i.test(M.accent)?M.accent:h.teal},j=q.get(T);if(j&&j.model!==J&&lp(T),q.set(T,B),P[T]=String(B.label||"拓展家具"),C[T]={...C[T]||{},label:P[T],...B.richTooltip?{richTooltip:B.richTooltip}:{}},O[T]){if(j.accent!==B.accent){let me=Ni[T];Ni[T]="",sp(T,me)}continue}let fe=J==="gallery"?i:["floor"];H[T]={[J]:{label:P[T],surfaces:fe}},O[T]=Ve(T),G[T]={},Rs[T]={},nr[T]=J,Ni[T]="",hi[T]=fe[0];let Ae=J==="globe"?{x:2.1,z:1.2}:{x:0,z:.5};Oi[T]={x:Ae.x,y:J==="gallery"?3.4:0,z:J==="gallery"?-4.2:Ae.z,rotation:0,style:"oak",model:J,surface:fe[0]},Wn(T,J);let Z=oe[T]||Oi[T];Z.stored===!0?(or(T,Z),O[T].visible=!1,se.add(T)):$o(T,Z,Object.keys(P).filter(me=>me!==T))||(or(T,Z),O[T].visible=!1,ae.add(T)),delete oe[T]}P[Cn]||(Cn="lounge"),C[qn]||(qn="overview"),Qt="",sr=null,_e.shadowMap.needsUpdate=!0,Pt=!0,S.dataset.voxelCount=String(Ut),Yr(),Yt()}function Fa(u){let m=Pa[u];m&&(m.removeFromParent(),m.geometry.dispose(),m.material.map?.dispose(),m.material.dispose(),delete Pa[u])}function hp(u,m,E){Fa(u),m.colorSpace=on;let M=u==="photo",T=new At(new kn(M?.47:.78,M?.69:.62),new nn({map:m,side:Gn,fog:!1}));T.userData={station:M?"art":"desk",roomObject:structuredClone(E.ref),title:E.title},M?(T.position.set(0,0,.16),O.art.add(T)):(T.rotation.x=-Math.PI/2,T.rotation.z=-.12,T.position.set(.96,1.45,.27),O.desk.add(T)),Pa[u]=T,Pt=!0,Yt()}function el(u){let m=u?.ref;return m?[m.kind,m.id,m.revision,m.scope].join("\0"):""}function c0(u){if(!($n||!u)){if(Object.hasOwn(u,"work")&&el(u.work)!==el(Ia.work)&&(Ia.work=u.work,Fa("work"),u.work)){let m=document.createElement("canvas");m.width=520,m.height=410;let E=m.getContext("2d");E.fillStyle="#fff4d8",E.fillRect(0,0,520,410),E.fillStyle="#3e514a",E.font="bold 30px sans-serif",E.fillText(String(u.work.title||"原稿").slice(0,14),32,62),E.font="24px sans-serif";let M=[...String(u.work.summary||"")];for(let T=0;T<5;T++)E.fillText(M.slice(T*17,T*17+17).join(""),32,125+T*46);hp("work",new ii(m),u.work)}if(Object.hasOwn(u,"photo")&&(el(u.photo)!==el(Ia.photo)||u.photo?.image!==Ia.photo?.image)){let m=++gh;Ia.photo=u.photo,Fa("photo");let E=u.photo;if(E&&/^data:image\/(jpeg|png);base64,/.test(E.image||"")){let M=new Image;M.onload=()=>{if($n||m!==gh)return;let T=document.createElement("canvas");T.width=470,T.height=690;let J=T.getContext("2d"),B=Math.min(450/M.width,670/M.height);J.fillStyle="#fff4d8",J.fillRect(0,0,470,690),J.drawImage(M,(470-M.width*B)/2,(690-M.height*B)/2,M.width*B,M.height*B),hp("photo",new ii(T),E)},M.src=E.image}}Pt=!0,Yt()}}function h0(u){if(!mt)return;let m=Qn(),E={...m.items[Cn],...u};u.model&&u.model!==m.items[Cn].model&&(delete E.surface,E.y=2.8),bh(Cn,E,!!(u.model||u.surface||u.style)),Ds(m),Yt()}function u0(u){if(!mt||!P[Cn])return;let m=Qn(),E=Cn;rr=!1,ui="",u?(se.add(E),ae.delete(E),O[E].visible=!1):(se.delete(E),bh(E,m.items[E],!0)||(m.items[E].stored&&se.add(E),O[E].visible=!1,ui="房间暂时没有合适空位，仍保留在收纳中。可先移动或收纳其他家具。")),Qt="",_e.shadowMap.needsUpdate=!0,Pt=!0,Ds(m),Yt()}function Eh(u){!mt||!P[u]||(Cn=u,Qt="",ui="",rr=!1,Yr(),Yt())}function d0(u){if(Ga(),!u&&Ft){let m=Ft;Ft=null,lr(1),Na(m.target),m.onCommitted?.()}if(mt=!!u,Ui.visible=mt,yr=[],Cs=[],qn="overview",Qt="",er(),ka("overview"),Yr(),!mt&&ge){let m=ge;ge=null,cp(m)}Zo(0),w.onAtmosphereChange?.(),Yt()}function p0(u=!1){if(!mt)return;let m=u?Cs:yr,E=u?yr:Cs;m.length&&(E.push(Qn()),Us(m.pop()))}function Ba(){let u=Math.max(1,1.23/de.aspect),m=["coastal","washitsu","cabin"].includes(Ei),E=m?17.34:15.6,M=at.radToDeg(2*Math.atan(Math.tan(at.degToRad(E))*u));return{position:[11.6,14.7,20.43],target:[0,.72,m?1.86:.63],fov:M,framed:!0}}let za=null;function lr(u){if($n)return;let m=at.clamp(Number(u)||0,0,1);if(m>=1)_e.clippingPlanes=A,I<1&&(_e.shadowMap.enabled=X,_e.shadowMap.needsUpdate=!0);else{let E=Ft?18.5:5.05,T=Ei==="loft"?.16:0;te.constant=m<T?at.lerp(-10.5-.05,-1.05,m/T):at.lerp(-1.05,E,(m-T)/(1-T)),_e.clippingPlanes=[te],_e.shadowMap.enabled&&(_e.shadowMap.enabled=!1)}I=m,Pt=!0}function up(u){if($n)return;let m=at.clamp(Number(u)||0,0,1);ci&&Ns(),za=m<1?m:null,qn="overview",Qt="",It=null,Th(),tr=!0;let E=tl(Ba());de.position.copy(E.t).lerp(E.p,.38+.62*m),be.target.copy(E.t),de.fov=E.fov,de.updateProjectionMatrix(),Yt()}function dp(u){if(u==="overview")return mt?{position:[7.8,17,12.8],target:[0,0,0],fov:40}:Ba();let m=O[u];if(!m||!m.visible)return Ba();let E=ir[u]?.getCenter(new L)||new L(0,1.6,0),M=m.localToWorld(E),T=new L(u==="bed"?-2.55:2.7,3.4,7.2).applyAxisAngle(new L(0,1,0),m.rotation.y);return{position:Ha(M.clone().add(T)).toArray(),target:M.toArray(),fov:40,focusId:u}}function pp(){return[...V,qt,...Object.values(Pa),...mt?[]:di.meshes].filter(u=>{for(let m=u;m;m=m.parent)if(!m.visible)return!1;return!0})}function tl(u){let m=new L(...u.position),E=new L(...u.target);if(!u.framed&&de.aspect<1.25&&m.sub(E).multiplyScalar(1+(1.25-de.aspect)*.64).add(E),u.focusId){Q.updateMatrixWorld(!0);let M=pp(),T=m.clone().sub(E),J=[[0,0],[-.5,0],[.5,0],[-.9,1],[.9,1],[0,4]],B=Jo(u.focusId).getSize(new L).multiplyScalar(.37),j=[E,E.clone().add(new L(B.x,0,0)),E.clone().add(new L(-B.x,0,0)),E.clone().add(new L(0,0,B.z)),E.clone().add(new L(0,0,-B.z)),E.clone().add(new L(0,B.y,0))],fe=-1;for(let[Ae,Z]of J){let me=Ha(T.clone().applyAxisAngle(new L(0,1,0),Ae).add(E));me.y+=Z;let et=0;for(let st of j){fh.set(me,st.clone().sub(me).normalize()),fh.far=me.distanceTo(st)+.1;let we=fh.intersectObjects(M,!1)[0];(!we||we.object.userData.station===u.focusId)&&et++}if(et>fe&&(fe=et,m.copy(me)),et===j.length)break}}return{p:m,t:E,fov:u.fov||38}}function Th(){tr||(be.enableDamping=!1,be.update(),be.enableDamping=!0),de.up.set(0,1,0)}function fp(u,m=1.45){let E=tl(u);if(Th(),tr=!0,Qt="",Fn||de.position.distanceToSquared(E.p)<1e-5)de.position.copy(E.p),be.target.copy(E.t),de.fov=E.fov,de.updateProjectionMatrix(),It=null;else{let M=de.position.clone(),T=be.target.clone(),J=M.clone().lerp(E.p,.5),B=M.distanceTo(E.p);J.y+=Math.min(4,B*.26),J.x+=Math.min(2.8,B*.18),It={curve:new is([M,J,E.p]),start:T,end:E.t,fov:de.fov,endFov:E.fov,duration:m,time:0}}Yt()}function Ns(){ci=!1,Pt=!0,w.onTourChange?.(!1),w.onShotChange?.("自由观察"),w.onAtmosphereChange?.()}function ka(u,m={}){za=null,Ns(),Qt="",qn=C[u]?u:"overview",w.onFocusChange?.(qn);let E=typeof m?.duration=="number"&&Number.isFinite(m.duration)&&m.duration>=0?m.duration:1.45;fp(dp(qn),E)}function f0(u){if(u==="resident"&&!mt){di.greet(de.position),w.onResidentSelect?.();return}if(u==="entrance"){Ep();return}if(mt){Eh(u);return}C[u]&&(ka(u),w.onSelect?.(u==="art"?"album":u))}function Ha(u){u.x=Math.max(-5.25,u.x),u.z=Math.max(-3.85,u.z),u.y=Math.max(1.35,u.y);for(let m of Object.keys(P).filter(E=>E!=="rug"&&O[E].visible)){let E=Jo(m).expandByScalar(.3);u.x>E.min.x&&u.x<E.max.x&&u.z>E.min.z&&u.z<E.max.z&&(u.y=Math.max(u.y,E.max.y+.3))}return u}function wh(){Aa=(Aa+1)%x.length;let u=x[Aa],m=O[u.anchor],E=new L(...u.target);m&&m.localToWorld(E);let M=u.points.map(B=>{let j=new L(...B);return m&&m.localToWorld(j),Ha(j)});Th(),tr=!0;let T=de.position.clone(),J=T.clone().lerp(M[0],.5);J.y=Math.max(T.y,M[0].y)+1,It={curve:new is([T,J,...M],!1,"centripetal"),start:be.target.clone(),end:E,fov:de.fov,fovs:[de.fov,de.fov,...u.fovs],endFov:u.fovs.at(-1),duration:u.seconds,time:0,bank:u.bank,cinematic:!0},w.onShotChange?.(u.label),Zo(0),w.onAtmosphereChange?.()}function m0(){return ci?(Ns(),It=null,!1):mt?!1:Fn?(w.onShotChange?.("已开启减少动态效果 · 可手动选择家具"),!1):(ci=!0,Qt="",qn="overview",Aa=-1,w.onTourChange?.(!0),w.onFocusChange?.("overview"),wh(),!0)}function g0(u,m,E,M,T,J){let j=Math.max(1,T),fe=Math.max(1,J),Ae=Math.min(E,Math.max(120,j-10*2)),Z=Math.min(M,Math.max(28,fe-10*2)),me=u+14,et=m-Z-12;return(me+Ae>j-10||et<58&&me+Ae>j-148)&&(me=u-Ae-14),et<10&&(et=m+18),me<248&&et+Z>fe-54&&(et=Math.min(et,fe-54-Z-6)),{left:Math.round(at.clamp(me,10,Math.max(10,j-Ae-10))),top:Math.round(at.clamp(et,10,Math.max(10,fe-Z-10)))}}function Ah(){if(ci||Rn||It){er();return}let u=Qt||(Qi?li:""),m=u==="resident"?{label:di.getState().label+" · 查看角色"}:u==="entrance"?{label:xr?"关上房门":"打开房门"}:mt&&P[u]?{label:P[u]}:C[u];if(!m){if(li&&!mt){qd();return}er();return}Go();let E=!mt&&!sr?.title&&m.richTooltip&&typeof m.richTooltip=="object"?m.richTooltip:null,M=!!(E&&E.connected&&E.actionLabel);M?(li=u,Nt.classList.add("is-interactive")):(li="",Qi=!1,Nt.classList.remove("is-interactive")),Nt.hidden=!1,Nt.classList.toggle("is-rich-globe",!!E);let T=E?JSON.stringify([u,E.title,E.line1,E.line2,E.weatherText,E.actionLabel,E.connected]):`p:${u}:${!mt&&sr?.title?sr.title:m.label}`;if(T!==ch)if(ch=T,E){let J=(j,fe,Ae)=>{let Z=document.createElement(j);return fe&&(Z.className=fe),Ae&&(Z.textContent=String(Ae)),Z};Nt.replaceChildren();let B=J("div","globe-tip-head");if(E.connected){let j=J("span","globe-tip-dot");j.setAttribute("aria-hidden","true"),B.appendChild(j)}if(B.appendChild(J("strong","",E.title||m.label||"")),Nt.appendChild(B),E.line1&&Nt.appendChild(J("div","globe-tip-line",E.line1)),M){let j=J("div","globe-tip-foot");E.weatherText&&j.appendChild(J("span","globe-tip-weather",E.weatherText));let fe=J("button","globe-tip-action",`${E.actionLabel} ↗`);fe.type="button",fe.setAttribute("data-globe-tip-action","1"),j.appendChild(fe),Nt.appendChild(j)}else E.line2&&Nt.appendChild(J("div","globe-tip-meta",E.line2))}else Nt.textContent=!mt&&sr?.title?sr.title:m.label;if(!Qi){let J=Nt.offsetWidth||(E?236:138),B=Nt.offsetHeight||(E?74:34),j=g0(Wo.x,Wo.y,J,B,ws,As);Nt.style.left=`${j.left}px`,Nt.style.top=`${j.top}px`}}function Yt(u=!0){if($n||!ws||!As)return;let m=!tr&&be.enabled?be.update():!1;if(!u&&!m&&!Pt)return;Pt=!1;let E=mt?Cn:Qt,M=O[E];An.visible=!!M?.visible&&!ci&&!It&&(mt||!Rn),An.material.opacity=mt?.85:.32,An.material.color.set(rr&&mt?"#ca6859":"#dfb55d"),M&&An.box.copy(ir[E]?Jo(E):new Sn().setFromObject(M)).expandByScalar(.035),tr&&de.lookAt(be.target);let T=de.position.distanceTo(be.target);Q.fog&&(Q.fog.near=Math.max(.1,T+gp),Q.fog.far=Q.fog.near+vp),$i.captureWater(_e,de),He?He.render(Q,T,mt,Ei):_e.render(Q,de),Ah()}function mp(u){if(!_r||$n)return;let m=Math.max(0,(u-hh)/1e3);if(hh=u,It){Pt=!0,It.time+=m;let T=Math.min(1,It.time/It.duration),J=It.cinematic?T:at.clamp(T*T*T*(T*(T*6-15)+10),0,1);if(de.position.copy(It.curve.getPointAt(J)),It.cinematic&&Ha(de.position),be.target.lerpVectors(It.start,It.end,It.cinematic?Math.min(1,T*2.6)**.7:J),It.fovs){let B=T*(It.fovs.length-1),j=Math.min(It.fovs.length-2,Math.floor(B));de.fov=at.lerp(It.fovs[j],It.fovs[j+1],B-j)}else de.fov=at.lerp(It.fov,It.endFov,J);de.up.set(Math.sin(Math.PI*T)*(It.bank||0),1,0).normalize(),de.updateProjectionMatrix(),T>=1&&(It=null,ci&&wh())}let E=Ca;Ca=Fn?qn==="wardrobe"?1:0:at.damp(Ca,qn==="wardrobe"?1:0,5,m),Math.abs(E-Ca)>1e-4&&(Pt=!0,_e.shadowMap.needsUpdate=!0);for(let T of ne)T.group.rotation.y=T.side*Ca*1.65;let M=Xr;if(Xr=Fn?Number(xr):at.damp(Xr,Number(xr),4.5,m),ft.rotation.y=Xr===0?0:-Xr*Math.PI*.55,Math.abs(M-Xr)>1e-4&&(Pt=!0,_e.shadowMap.needsUpdate=!0),n0(m),Zo(m),mh+=m,di.tick(m,{paused:mt,reduced:Fn,viewer:de.position})&&(Pt=!0,mh>=.16&&(_e.shadowMap.needsUpdate=!0,mh=0)),!mt&&F.size){if(re+=m,ce+=m,ce>=60){ce=0;for(let T of F.keys())Qo(T)}if(!Fn){let T=!1;for(let[J,B]of F){if(!O[J]?.visible||!B.spinner?.parent?.visible)continue;let j=Qt===J;if(B.spinSpeed=at.damp(B.spinSpeed,j?.105:.38,6,m),B.hoverLift=at.damp(B.hoverLift,j?.028:0,8,m),B.spinner.rotation.y=(B.spinner.rotation.y+m*B.spinSpeed)%(Math.PI*2),B.spinner.position.y=B.hoverLift,B.traveler&&B.arcCurve){let fe=re*.22%1;B.traveler.position.copy(B.arcCurve.getPoint(fe))}if(B.beacons.length){let fe=Math.sin(re*2.6)*.009;for(let Ae of B.beacons)Ae.position.copy(Ae.userData.dir).multiplyScalar(Ae.userData.baseRadius+fe)}T=!0}T&&(Pt=!0)}}Yt(!1),Vo=requestAnimationFrame(mp)}function nl(){if($n)return;let u=Math.max(1,S.clientWidth),m=Math.max(1,S.clientHeight);if(!(u===ws&&m===As)){if(ws=u,As=m,de.aspect=ws/As,de.updateProjectionMatrix(),_e.setSize(ws,As,!1),za!==null){up(za);return}if(!ci){let E=tl(dp(qn));de.position.copy(E.p),be.target.copy(E.t),de.up.set(0,1,0),de.fov=E.fov,de.updateProjectionMatrix(),tr=!0,It=null}Yt()}}function Ch(u){let m=!!u&&!document.hidden;$n||m===_r||(_r=m,_r?(nl(),hh=performance.now(),Vo=requestAnimationFrame(mp)):(Ga(),er(),cancelAnimationFrame(Vo),Vo=0),Zo(0),w.onAtmosphereChange?.())}let gp=0,vp=24,_p={clear:{hemi:1,sun:1,fog:1,tint:"#ffffff",mix:0,lamp:0},cloudy:{hemi:1.1,sun:.54,fog:.7,tint:"#c2d8f0",mix:.3,lamp:.1},rain:{hemi:.9,sun:.32,fog:.48,tint:"#92abc8",mix:.45,lamp:.4},storm:{hemi:.66,sun:.16,fog:.38,tint:"#6577a4",mix:.55,lamp:.6},snow:{hemi:1.06,sun:.61,fog:.6,tint:"#d3e6fa",mix:.47,lamp:.24},mist:{hemi:1.05,sun:.4,fog:.29,tint:"#c0d9db",mix:.55,lamp:.28}};function Os(u,m=!1){let E=["night","dusk","dawn"].includes(u)?u:"day";if(!m&&E===Bn&&Q.background)return;E!==Bn&&ln&&Ua(),Bn=E;let M=E==="night",T=E==="dusk",J=E==="dawn",B=v[Ei],j=_p[ar]||_p.clear,fe=new Ge(j.tint),Ae=new Ge(B.sky[E]);Ae.lerp(new Ge(M?"#1e2351":T?"#ea8475":J?"#f8beb1":"#99dbeb"),.46),Ae.lerp(fe,j.mix*(M?.08:T?.47:.9)),Q.background=Ae,Q.fog=new so(Ae),gp=(B.fog[0]-24)*.55-4*(1-j.fog),vp=(B.fog[1]-B.fog[0])*.63*j.fog+5,_e.toneMappingExposure=B.exposure*(M?.96:.91),jn.intensity=(M?1.32:T?1.67:J?1.82:2.04)*B.hemiScale*j.hemi,jn.color.set(B.hemiSky[E]).lerp(new Ge(M?"#7086e8":"#cadbff"),M?.83:.42),jn.groundColor.set(B.hemiGround[E]),wn.intensity=(M?1.22:T?5.3:J?4.6:5.25)*B.sunScale*j.sun,wn.position.set(...J?[14,10,-11]:T?[-12,8,-14]:M?[12,17,-9]:[-10,16,-14]),wn.color.set(B.sunColor[E]).lerp(fe,j.mix),M&&wn.color.set("#889aff"),Mi.intensity=(M?.93:T?1.19:1.54)*j.hemi,Mi.color.set(B.fillTint).lerp(new Ge(M?"#c1b5f9":T?"#ff9762":"#ffe1c7"),.8),bs.intensity=(M?.46:.62)*j.hemi,bs.color.set(B.rimTint);let Z=Math.max(j.lamp,M?1:T?.76:J?.42:.08),me=Z*B.lampBoost;Ss.intensity=8.6*me,Es.intensity=6.4*me,Ta.intensity=8*me,vt.intensity=8.45*me,Pe.emissiveIntensity=.23+Z*2.65,De.color.set(Z>.35?"#fff2bb":"#ffdb8b");for(let et of $)et.material.opacity=Z*.88,et.visible=Z>.12;xe.opacity=He?.61:.47,Xn.opacity=Nn.opacity=.92,yi.opacity=M?.08:.13,$i.setWeather(ar,Bn);for(let et of F.keys())Qo(et);S.dataset.weather=ar,S.dataset.light=Bn,_e.shadowMap.needsUpdate=!0,Yt()}function il(u){let m=_e.domElement.getBoundingClientRect();Qd.set((u.clientX-m.left)/m.width*2-1,-(u.clientY-m.top)/m.height*2+1),ph.setFromCamera(Qd,de),Q.updateMatrixWorld(!0);let E=ph.intersectObjects(pp(),!1)[0]?.object?.userData;sr=!mt&&E?.roomObject?{ref:E.roomObject,title:E.title}:null;let M=E?.station||"";return C[M]||M==="entrance"||!mt&&M==="resident"||mt&&P[M]?M:""}function xp(u,m){il(u);let E=hi[m],M=O[m],T=E==="back-wall"?new yn(new L(0,0,1),-M.position.z):E==="left-wall"?new yn(new L(1,0,0),-M.position.x):qm;return ph.ray.intersectPlane(T,new L)}function yp(u){if(u.button===0){if(mt){let m=il(u),E=P[m]?xp(u,m):null;P[m]&&E&&(u.stopImmediatePropagation(),u.preventDefault(),It=null,Eh(m),be.enabled=!1,On={id:m,before:Qn(),offset:O[m].position.clone().sub(E),pointerId:u.pointerId},_e.domElement.setPointerCapture(u.pointerId))}Rn={x:u.clientX,y:u.clientY,id:u.pointerId,moved:!1},Qt="",er(),Pt=!0}}function Mp(u){if(Rn&&Math.hypot(u.clientX-Rn.x,u.clientY-Rn.y)>7&&(Rn.moved=!0),On&&u.pointerId===On.pointerId){let m=xp(u,On.id);m&&Rn?.moved&&(m.add(On.offset),bh(On.id,{...Qn().items[On.id],x:Math.round(m.x*4)/4,y:Math.round(m.y*4)/4,z:Math.round(m.z*4)/4}),Yr(),Yt());return}if(!Rn&&u.pointerType!=="touch"){let m=_e.domElement.getBoundingClientRect();Wo.x=u.clientX-m.left,Wo.y=u.clientY-m.top;let E=il(u);Qt!==E&&(Pt=!0),Qt=E,_e.domElement.style.cursor=Qt?"pointer":"grab",Ah()}}function bp(u){if(On&&u.pointerId===On.pointerId){let m=On.before;On=null,Rn=null,be.enabled=!0,_e.domElement.hasPointerCapture(u.pointerId)&&_e.domElement.releasePointerCapture(u.pointerId),Ds(m),Yt();return}if(Rn&&Rn.id===u.pointerId&&!Rn.moved){let m=il(u);!mt&&sr?w.onObjectSelect?.(structuredClone(sr.ref)):m&&f0(m)}Rn=null}function Ga(){if(On){let{before:u,pointerId:m}=On;On=null,be.enabled=!0,Us(u),_e.domElement.hasPointerCapture(m)&&_e.domElement.releasePointerCapture(m)}Rn=null}function rl(u){On&&u.type==="pointerleave"||(Ga(),Qt="",Pt=!0,Ah())}function Sp(){Ns(),It=null,tr=!1,de.up.set(0,1,0),Qt="",er()}function Ep(u,m=!0){let E=typeof u=="boolean"?u:!xr;return E===xr?xr:(xr=E,S.dataset.doorOpen=String(E),Pt=!0,Fn&&(Xr=Number(E),ft.rotation.y=E?-Math.PI*.55:0,_e.shadowMap.needsUpdate=!0,Yt()),m&&w.onDoorChange?.(E),E)}function Rh(u){if(Fn=uh||u.matches,Fn){if(Ns(),It=null,Ft){let m=Ft;Ft=null,lr(1),Na(m.target),m.onCommitted?.()}ka(qn),Yo(0)}Pt=!0,Yt(),w.onAtmosphereChange?.()}function Tp(u){u.preventDefault(),Ch(!1),w.onError?.("显卡连接中断，请重试加载小屋")}let fi=_e.domElement;fi.addEventListener("pointerdown",yp,!0),fi.addEventListener("pointermove",Mp),fi.addEventListener("pointerup",bp),fi.addEventListener("pointercancel",rl),fi.addEventListener("pointerleave",rl),fi.addEventListener("webglcontextlost",Tp),be.addEventListener("start",Sp),dh?.addEventListener?.("change",Rh);let wp=new ResizeObserver(nl);wp.observe(S);let Ap=tl(Ba());return de.position.copy(Ap.p),be.target.copy(Ap.t),Os(w.light),Us(w.layout),nl(),w.onTourChange?.(!1),w.onShotChange?.("自由观察"),S.dataset.doorOpen="false",{setTheme(u){let m=Ko(u);if(mt){let E=Qn();yh(m,()=>Ds(E))}else yh(m)},focus:ka,resize:nl,setActive:Ch,setLight:Os,toggleTour:m0,setEntranceProgress:up,setConstructionProgress:lr,setStationLabels(u){for(let[m,E]of Object.entries(u||{}))if(P[m]){if(typeof E=="string")C[m]={...C[m],label:E,richTooltip:null};else if(E&&typeof E=="object"){let M=typeof E.label=="string"&&E.label?E.label:C[m]?.label||P[m];C[m]={...C[m],label:M,richTooltip:E.richTooltip||null}}}Pt=!0,Yt()},setGlobeTelemetry:l0,setReducedMotion(u){uh=!!u,Rh({matches:!!dh?.matches})},setAtmosphere:Qm,getAmbientState:$m,resetAtmosphere:e0,encounter:rp,nextShot(){return mt||Fn?!1:(ci=!0,qn="overview",Qt="",w.onTourChange?.(!0),wh(),!0)},getLayout:Qn,setEditing:d0,selectFurniture:Eh,updateFurniture:h0,setFurnitureStored:u0,updateHouseStyle:i0,undoEdit:p0,toggleDoor:Ep,setFurnitureCatalog:cp,setRoomTraces:c0,setResident(u){di.setContext(u);for(let m of di.meshes)m.material.fog=!1;di.tick(0,{paused:mt,reduced:Fn}),Pt=!0,_e.shadowMap.needsUpdate=!0,Yt()},getResidentState(){return di.getState()},focusResident(){if(mt||!di.getState().visible)return;let u=di.getState(),{x:m,z:E}=u.position,M=u.appearance?.height||1,T=u.phase==="seated"?u.facing-1.05:u.facing+.6,J=u.phase==="seated"?2.25:3,B=Ha(new L(m+Math.sin(T)*J,2.2*M,E+Math.cos(T)*J));Ns(),fp({position:B.toArray(),target:[m,1.35*M,E],fov:42}),di.greet(B)},getCatalog(){return{furniture:{...P},styles:{...o},surfaces:{...n},objectModels:structuredClone(H),houseStyles:Object.fromEntries(Object.entries(p).map(([u,m])=>[u,{...m}])),styleDetails:Object.fromEntries(Object.entries(l).map(([u,m])=>[u,{note:m.note,models:Object.fromEntries(Object.keys(P).map((E,M)=>[E,m.models[M]]))}]))}},setLayout(u){Ga(),Ft=null,lr(1),yr=[],Cs=[],Us(u)},restoreDefaults(){if(!mt)return;let u=Qn();Us({version:1,items:Oi}),Ds(u)},reset(){Ga(),ka("overview")},getState(){return{editing:mt,editId:Cn,houseStyle:Ei,placementBlocked:rr,placementMessage:ui,storedFurniture:[...se,...ae],roomTraces:Object.fromEntries(Object.entries(Pa).map(([u,m])=>[u,structuredClone(m.userData.roomObject)])),layoutRepairs:[...Ra],placementIssues:Object.fromEntries(Object.keys(P).filter(u=>O[u].visible).map(u=>[u,Oa(u)]).filter(([,u])=>u)),doorOpen:xr,doorAngle:ft.rotation.y,tourRunning:ci,shotIndex:Aa,moving:!!It,constructionProgress:I,camera:{position:de.position.toArray(),target:be.target.toArray(),fov:de.fov,up:de.up.toArray()}}},dispose(){if(!$n){Ch(!1),$n=!0,wp.disconnect(),dh?.removeEventListener?.("change",Rh),gh++,Fa("photo"),Fa("work"),di.dispose(),$i.dispose(),be.removeEventListener("start",Sp),be.dispose(),fi.removeEventListener("pointerdown",yp,!0),fi.removeEventListener("pointermove",Mp),fi.removeEventListener("pointerup",bp),fi.removeEventListener("pointercancel",rl),fi.removeEventListener("pointerleave",rl),fi.removeEventListener("webglcontextlost",Tp),er(),Nt.removeEventListener("pointerenter",Yd),Nt.removeEventListener("pointermove",Zd),Nt.removeEventListener("pointerleave",Jd),Nt.removeEventListener("pointerdown",Kd),Nt.removeEventListener("click",$d),V.forEach(u=>u.dispose()),Ne.dispose(),Se.dispose(),$.forEach(u=>{u.geometry.dispose(),u.material.dispose()}),D.dispose(),De.dispose(),Pe.dispose(),wn.shadow.dispose();for(let u of F.values())Sh(u);F.clear(),ie.clear(),ep.forEach(u=>u.dispose()),ve.dispose(),xe.dispose(),ee.dispose(),jr.dispose(),Xn.dispose(),Nn.dispose(),wa.dispose(),Si.dispose(),Vn.dispose(),yi.dispose(),An.geometry.dispose(),An.material.dispose(),Ui.geometry.dispose(),Ui.material.dispose(),He?.dispose(),_e.dispose(),S.replaceChildren(),r.delete(S)}}}}return{mount(S,w={}){if(r.has(S))return r.get(S);let C=g(S,w);return r.set(S,C),C}}})();})();
/**
 * @license
 * Copyright 2010-2026 Three.js Authors
 * SPDX-License-Identifier: MIT
 */
