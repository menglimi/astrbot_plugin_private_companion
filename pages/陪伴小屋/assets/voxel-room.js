(()=>{var Ql="183",Yr={LEFT:0,MIDDLE:1,RIGHT:2,ROTATE:0,DOLLY:1,PAN:2},Zr={ROTATE:0,PAN:1,DOLLY_PAN:2,DOLLY_ROTATE:3},Rf=0,Cu=1,Pf=2;var gs=1,If=2,Ma=3,ba=0,Qn=1,Yn=2,Ji=0,Ho=1,vs=2,Ru=3,Pu=4,Lf=5;var Sa=100,Df=101,Uf=102,Nf=103,Of=104,Ff=200,Bf=201,zf=202,kf=203,Hf=204,Gf=205,Vf=206,Wf=207,jf=208,Xf=209,qf=210,Yf=211,Zf=212,Jf=213,Kf=214,Iu=0,Lu=1,Du=2,qc=3,Uu=4,Nu=5,Ou=6,Fu=7,$f=0,Qf=1,em=2,Di=0,Bu=1,zu=2,ku=3,Go=4,Hu=5,Gu=6,Vu=7;var Wu=300,Ea=301,_s=302,Yc=303,Zc=304,Vo=306,oa=1e3,Hr=1001,ec=1002,bi=1003,tm=1004;var Wo=1005;var En=1006,Jc=1007;var xs=1008;var ui=1009,ju=1010,Xu=1011,Ta=1012,Kc=1013,Ui=1014,Ei=1015,Ti=1016,$c=1017,Qc=1018,wa=1020,qu=35902,Yu=35899,nm=1021,im=1022,Ni=1023,Jr=1026,ys=1027,eh=1028,th=1029,Aa=1030,Zu=1031;var Ju=1033,nh=33776,ih=33777,rh=33778,sh=33779,Ku=35840,$u=35841,Qu=35842,ed=35843,td=36196,nd=37492,id=37496,rd=37488,sd=37489,ad=37490,od=37491,ld=37808,cd=37809,hd=37810,ud=37811,dd=37812,pd=37813,fd=37814,md=37815,gd=37816,vd=37817,_d=37818,xd=37819,yd=37820,Md=37821,bd=36492,Sd=36494,Ed=36495,Td=36283,wd=36284,Ad=36285,Cd=36286;var co=2300,tc=2301,Kl=2302,fu=2303,mu=2400,gu=2401,vu=2402;var rm=0,sm=1,Ms="",mn="srgb",ls="srgb-linear",ho="linear",qt="srgb";var os=7680;var am=512,om=513,lm=514,ah=515,cm=516,hm=517,oh=518,um=519,_u=35044,lh=35048;var Rd="300 es",br=2e3,la=2001;function D0(r){return ArrayBuffer.isView(r)&&!(r instanceof DataView)}function ca(r){return document.createElementNS("http://www.w3.org/1999/xhtml",r)}function dm(){let r=ca("canvas");return r.style.display="block",r}var jp={},ha=null;function Pd(...r){let e="THREE."+r.shift();ha?ha("log",e,...r):console.log(e,...r)}function pm(r){let e=r[0];if(typeof e=="string"&&e.startsWith("TSL:")){let t=r[1];t&&t.isStackTrace?r[0]+=" "+t.getLocation():r[1]='Stack trace not available. Enable "THREE.Node.captureStackTrace" to capture stack traces.'}return r}function dt(...r){let e="THREE."+(r=pm(r)).shift();if(ha)ha("warn",e,...r);else{let t=r[0];t&&t.isStackTrace?console.warn(t.getError(e)):console.warn(e,...r)}}function gt(...r){let e="THREE."+(r=pm(r)).shift();if(ha)ha("error",e,...r);else{let t=r[0];t&&t.isStackTrace?console.error(t.getError(e)):console.error(e,...r)}}function uo(...r){let e=r.join(" ");e in jp||(jp[e]=!0,dt(...r))}function fm(r,e,t){return new Promise(function(n,i){setTimeout(function s(){switch(r.clientWaitSync(e,r.SYNC_FLUSH_COMMANDS_BIT,0)){case r.WAIT_FAILED:i();break;case r.TIMEOUT_EXPIRED:setTimeout(s,t);break;default:n()}},t)})}var mm={[Iu]:1,[Du]:6,[Uu]:7,[qc]:5,[Lu]:0,[Ou]:2,[Fu]:4,[Nu]:3},qi=class{addEventListener(e,t){this._listeners===void 0&&(this._listeners={});let n=this._listeners;n[e]===void 0&&(n[e]=[]),n[e].indexOf(t)===-1&&n[e].push(t)}hasEventListener(e,t){let n=this._listeners;return n!==void 0&&n[e]!==void 0&&n[e].indexOf(t)!==-1}removeEventListener(e,t){let n=this._listeners;if(n===void 0)return;let i=n[e];if(i!==void 0){let s=i.indexOf(t);s!==-1&&i.splice(s,1)}}dispatchEvent(e){let t=this._listeners;if(t===void 0)return;let n=t[e.type];if(n!==void 0){e.target=this;let i=n.slice(0);for(let s=0,a=i.length;s<a;s++)i[s].call(this,e);e.target=null}}},Nn=["00","01","02","03","04","05","06","07","08","09","0a","0b","0c","0d","0e","0f","10","11","12","13","14","15","16","17","18","19","1a","1b","1c","1d","1e","1f","20","21","22","23","24","25","26","27","28","29","2a","2b","2c","2d","2e","2f","30","31","32","33","34","35","36","37","38","39","3a","3b","3c","3d","3e","3f","40","41","42","43","44","45","46","47","48","49","4a","4b","4c","4d","4e","4f","50","51","52","53","54","55","56","57","58","59","5a","5b","5c","5d","5e","5f","60","61","62","63","64","65","66","67","68","69","6a","6b","6c","6d","6e","6f","70","71","72","73","74","75","76","77","78","79","7a","7b","7c","7d","7e","7f","80","81","82","83","84","85","86","87","88","89","8a","8b","8c","8d","8e","8f","90","91","92","93","94","95","96","97","98","99","9a","9b","9c","9d","9e","9f","a0","a1","a2","a3","a4","a5","a6","a7","a8","a9","aa","ab","ac","ad","ae","af","b0","b1","b2","b3","b4","b5","b6","b7","b8","b9","ba","bb","bc","bd","be","bf","c0","c1","c2","c3","c4","c5","c6","c7","c8","c9","ca","cb","cc","cd","ce","cf","d0","d1","d2","d3","d4","d5","d6","d7","d8","d9","da","db","dc","dd","de","df","e0","e1","e2","e3","e4","e5","e6","e7","e8","e9","ea","eb","ec","ed","ee","ef","f0","f1","f2","f3","f4","f5","f6","f7","f8","f9","fa","fb","fc","fd","fe","ff"],Xp=1234567,sa=Math.PI/180,ua=180/Math.PI;function bs(){let r=4294967295*Math.random()|0,e=4294967295*Math.random()|0,t=4294967295*Math.random()|0,n=4294967295*Math.random()|0;return(Nn[255&r]+Nn[r>>8&255]+Nn[r>>16&255]+Nn[r>>24&255]+"-"+Nn[255&e]+Nn[e>>8&255]+"-"+Nn[e>>16&15|64]+Nn[e>>24&255]+"-"+Nn[63&t|128]+Nn[t>>8&255]+"-"+Nn[t>>16&255]+Nn[t>>24&255]+Nn[255&n]+Nn[n>>8&255]+Nn[n>>16&255]+Nn[n>>24&255]).toLowerCase()}function Et(r,e,t){return Math.max(e,Math.min(t,r))}function xu(r,e){return(r%e+e)%e}function ao(r,e,t){return(1-t)*r+t*e}function ra(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return r/4294967295;case Uint16Array:return r/65535;case Uint8Array:return r/255;case Int32Array:return Math.max(r/2147483647,-1);case Int16Array:return Math.max(r/32767,-1);case Int8Array:return Math.max(r/127,-1);default:throw new Error("Invalid component type.")}}function jn(r,e){switch(e.constructor){case Float32Array:return r;case Uint32Array:return Math.round(4294967295*r);case Uint16Array:return Math.round(65535*r);case Uint8Array:return Math.round(255*r);case Int32Array:return Math.round(2147483647*r);case Int16Array:return Math.round(32767*r);case Int8Array:return Math.round(127*r);default:throw new Error("Invalid component type.")}}var et={DEG2RAD:sa,RAD2DEG:ua,generateUUID:bs,clamp:Et,euclideanModulo:xu,mapLinear:function(r,e,t,n,i){return n+(r-e)*(i-n)/(t-e)},inverseLerp:function(r,e,t){return r!==e?(t-r)/(e-r):0},lerp:ao,damp:function(r,e,t,n){return ao(r,e,1-Math.exp(-t*n))},pingpong:function(r,e=1){return e-Math.abs(xu(r,2*e)-e)},smoothstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*(3-2*r)},smootherstep:function(r,e,t){return r<=e?0:r>=t?1:(r=(r-e)/(t-e))*r*r*(r*(6*r-15)+10)},randInt:function(r,e){return r+Math.floor(Math.random()*(e-r+1))},randFloat:function(r,e){return r+Math.random()*(e-r)},randFloatSpread:function(r){return r*(.5-Math.random())},seededRandom:function(r){r!==void 0&&(Xp=r);let e=Xp+=1831565813;return e=Math.imul(e^e>>>15,1|e),e^=e+Math.imul(e^e>>>7,61|e),((e^e>>>14)>>>0)/4294967296},degToRad:function(r){return r*sa},radToDeg:function(r){return r*ua},isPowerOfTwo:function(r){return!(r&r-1)&&r!==0},ceilPowerOfTwo:function(r){return Math.pow(2,Math.ceil(Math.log(r)/Math.LN2))},floorPowerOfTwo:function(r){return Math.pow(2,Math.floor(Math.log(r)/Math.LN2))},setQuaternionFromProperEuler:function(r,e,t,n,i){let s=Math.cos,a=Math.sin,o=s(t/2),c=a(t/2),l=s((e+n)/2),d=a((e+n)/2),p=s((e-n)/2),v=a((e-n)/2),_=s((n-e)/2),M=a((n-e)/2);switch(i){case"XYX":r.set(o*d,c*p,c*v,o*l);break;case"YZY":r.set(c*v,o*d,c*p,o*l);break;case"ZXZ":r.set(c*p,c*v,o*d,o*l);break;case"XZX":r.set(o*d,c*M,c*_,o*l);break;case"YXY":r.set(c*_,o*d,c*M,o*l);break;case"ZYZ":r.set(c*M,c*_,o*d,o*l);break;default:dt("MathUtils: .setQuaternionFromProperEuler() encountered an unknown order: "+i)}},normalize:jn,denormalize:ra},Ue=class r{constructor(e=0,t=0){r.prototype.isVector2=!0,this.x=e,this.y=t}get width(){return this.x}set width(e){this.x=e}get height(){return this.y}set height(e){this.y=e}set(e,t){return this.x=e,this.y=t,this}setScalar(e){return this.x=e,this.y=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y)}copy(e){return this.x=e.x,this.y=e.y,this}add(e){return this.x+=e.x,this.y+=e.y,this}addScalar(e){return this.x+=e,this.y+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this}subScalar(e){return this.x-=e,this.y-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this}multiply(e){return this.x*=e.x,this.y*=e.y,this}multiplyScalar(e){return this.x*=e,this.y*=e,this}divide(e){return this.x/=e.x,this.y/=e.y,this}divideScalar(e){return this.multiplyScalar(1/e)}applyMatrix3(e){let t=this.x,n=this.y,i=e.elements;return this.x=i[0]*t+i[3]*n+i[6],this.y=i[1]*t+i[4]*n+i[7],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this}clamp(e,t){return this.x=Et(this.x,e.x,t.x),this.y=Et(this.y,e.y,t.y),this}clampScalar(e,t){return this.x=Et(this.x,e,t),this.y=Et(this.y,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Et(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this}negate(){return this.x=-this.x,this.y=-this.y,this}dot(e){return this.x*e.x+this.y*e.y}cross(e){return this.x*e.y-this.y*e.x}lengthSq(){return this.x*this.x+this.y*this.y}length(){return Math.sqrt(this.x*this.x+this.y*this.y)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)}normalize(){return this.divideScalar(this.length()||1)}angle(){return Math.atan2(-this.y,-this.x)+Math.PI}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(Et(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y;return t*t+n*n}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this}equals(e){return e.x===this.x&&e.y===this.y}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this}rotateAround(e,t){let n=Math.cos(t),i=Math.sin(t),s=this.x-e.x,a=this.y-e.y;return this.x=s*n-a*i+e.x,this.y=s*i+a*n+e.y,this}random(){return this.x=Math.random(),this.y=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y}},sn=class{constructor(e=0,t=0,n=0,i=1){this.isQuaternion=!0,this._x=e,this._y=t,this._z=n,this._w=i}static slerpFlat(e,t,n,i,s,a,o){let c=n[i+0],l=n[i+1],d=n[i+2],p=n[i+3],v=s[a+0],_=s[a+1],M=s[a+2],x=s[a+3];if(p!==x||c!==v||l!==_||d!==M){let u=c*v+l*_+d*M+p*x;u<0&&(v=-v,_=-_,M=-M,x=-x,u=-u);let f=1-o;if(u<.9995){let g=Math.acos(u),E=Math.sin(g);f=Math.sin(f*g)/E,c=c*f+v*(o=Math.sin(o*g)/E),l=l*f+_*o,d=d*f+M*o,p=p*f+x*o}else{c=c*f+v*o,l=l*f+_*o,d=d*f+M*o,p=p*f+x*o;let g=1/Math.sqrt(c*c+l*l+d*d+p*p);c*=g,l*=g,d*=g,p*=g}}e[t]=c,e[t+1]=l,e[t+2]=d,e[t+3]=p}static multiplyQuaternionsFlat(e,t,n,i,s,a){let o=n[i],c=n[i+1],l=n[i+2],d=n[i+3],p=s[a],v=s[a+1],_=s[a+2],M=s[a+3];return e[t]=o*M+d*p+c*_-l*v,e[t+1]=c*M+d*v+l*p-o*_,e[t+2]=l*M+d*_+o*v-c*p,e[t+3]=d*M-o*p-c*v-l*_,e}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get w(){return this._w}set w(e){this._w=e,this._onChangeCallback()}set(e,t,n,i){return this._x=e,this._y=t,this._z=n,this._w=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._w)}copy(e){return this._x=e.x,this._y=e.y,this._z=e.z,this._w=e.w,this._onChangeCallback(),this}setFromEuler(e,t=!0){let n=e._x,i=e._y,s=e._z,a=e._order,o=Math.cos,c=Math.sin,l=o(n/2),d=o(i/2),p=o(s/2),v=c(n/2),_=c(i/2),M=c(s/2);switch(a){case"XYZ":this._x=v*d*p+l*_*M,this._y=l*_*p-v*d*M,this._z=l*d*M+v*_*p,this._w=l*d*p-v*_*M;break;case"YXZ":this._x=v*d*p+l*_*M,this._y=l*_*p-v*d*M,this._z=l*d*M-v*_*p,this._w=l*d*p+v*_*M;break;case"ZXY":this._x=v*d*p-l*_*M,this._y=l*_*p+v*d*M,this._z=l*d*M+v*_*p,this._w=l*d*p-v*_*M;break;case"ZYX":this._x=v*d*p-l*_*M,this._y=l*_*p+v*d*M,this._z=l*d*M-v*_*p,this._w=l*d*p+v*_*M;break;case"YZX":this._x=v*d*p+l*_*M,this._y=l*_*p+v*d*M,this._z=l*d*M-v*_*p,this._w=l*d*p-v*_*M;break;case"XZY":this._x=v*d*p-l*_*M,this._y=l*_*p-v*d*M,this._z=l*d*M+v*_*p,this._w=l*d*p+v*_*M;break;default:dt("Quaternion: .setFromEuler() encountered an unknown order: "+a)}return t===!0&&this._onChangeCallback(),this}setFromAxisAngle(e,t){let n=t/2,i=Math.sin(n);return this._x=e.x*i,this._y=e.y*i,this._z=e.z*i,this._w=Math.cos(n),this._onChangeCallback(),this}setFromRotationMatrix(e){let t=e.elements,n=t[0],i=t[4],s=t[8],a=t[1],o=t[5],c=t[9],l=t[2],d=t[6],p=t[10],v=n+o+p;if(v>0){let _=.5/Math.sqrt(v+1);this._w=.25/_,this._x=(d-c)*_,this._y=(s-l)*_,this._z=(a-i)*_}else if(n>o&&n>p){let _=2*Math.sqrt(1+n-o-p);this._w=(d-c)/_,this._x=.25*_,this._y=(i+a)/_,this._z=(s+l)/_}else if(o>p){let _=2*Math.sqrt(1+o-n-p);this._w=(s-l)/_,this._x=(i+a)/_,this._y=.25*_,this._z=(c+d)/_}else{let _=2*Math.sqrt(1+p-n-o);this._w=(a-i)/_,this._x=(s+l)/_,this._y=(c+d)/_,this._z=.25*_}return this._onChangeCallback(),this}setFromUnitVectors(e,t){let n=e.dot(t)+1;return n<1e-8?(n=0,Math.abs(e.x)>Math.abs(e.z)?(this._x=-e.y,this._y=e.x,this._z=0,this._w=n):(this._x=0,this._y=-e.z,this._z=e.y,this._w=n)):(this._x=e.y*t.z-e.z*t.y,this._y=e.z*t.x-e.x*t.z,this._z=e.x*t.y-e.y*t.x,this._w=n),this.normalize()}angleTo(e){return 2*Math.acos(Math.abs(Et(this.dot(e),-1,1)))}rotateTowards(e,t){let n=this.angleTo(e);if(n===0)return this;let i=Math.min(1,t/n);return this.slerp(e,i),this}identity(){return this.set(0,0,0,1)}invert(){return this.conjugate()}conjugate(){return this._x*=-1,this._y*=-1,this._z*=-1,this._onChangeCallback(),this}dot(e){return this._x*e._x+this._y*e._y+this._z*e._z+this._w*e._w}lengthSq(){return this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w}length(){return Math.sqrt(this._x*this._x+this._y*this._y+this._z*this._z+this._w*this._w)}normalize(){let e=this.length();return e===0?(this._x=0,this._y=0,this._z=0,this._w=1):(e=1/e,this._x=this._x*e,this._y=this._y*e,this._z=this._z*e,this._w=this._w*e),this._onChangeCallback(),this}multiply(e){return this.multiplyQuaternions(this,e)}premultiply(e){return this.multiplyQuaternions(e,this)}multiplyQuaternions(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=t._x,c=t._y,l=t._z,d=t._w;return this._x=n*d+a*o+i*l-s*c,this._y=i*d+a*c+s*o-n*l,this._z=s*d+a*l+n*c-i*o,this._w=a*d-n*o-i*c-s*l,this._onChangeCallback(),this}slerp(e,t){let n=e._x,i=e._y,s=e._z,a=e._w,o=this.dot(e);o<0&&(n=-n,i=-i,s=-s,a=-a,o=-o);let c=1-t;if(o<.9995){let l=Math.acos(o),d=Math.sin(l);c=Math.sin(c*l)/d,t=Math.sin(t*l)/d,this._x=this._x*c+n*t,this._y=this._y*c+i*t,this._z=this._z*c+s*t,this._w=this._w*c+a*t,this._onChangeCallback()}else this._x=this._x*c+n*t,this._y=this._y*c+i*t,this._z=this._z*c+s*t,this._w=this._w*c+a*t,this.normalize();return this}slerpQuaternions(e,t,n){return this.copy(e).slerp(t,n)}random(){let e=2*Math.PI*Math.random(),t=2*Math.PI*Math.random(),n=Math.random(),i=Math.sqrt(1-n),s=Math.sqrt(n);return this.set(i*Math.sin(e),i*Math.cos(e),s*Math.sin(t),s*Math.cos(t))}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._w===this._w}fromArray(e,t=0){return this._x=e[t],this._y=e[t+1],this._z=e[t+2],this._w=e[t+3],this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._w,e}fromBufferAttribute(e,t){return this._x=e.getX(t),this._y=e.getY(t),this._z=e.getZ(t),this._w=e.getW(t),this._onChangeCallback(),this}toJSON(){return this.toArray()}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._w}},L=class r{constructor(e=0,t=0,n=0){r.prototype.isVector3=!0,this.x=e,this.y=t,this.z=n}set(e,t,n){return n===void 0&&(n=this.z),this.x=e,this.y=t,this.z=n,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this}multiplyVectors(e,t){return this.x=e.x*t.x,this.y=e.y*t.y,this.z=e.z*t.z,this}applyEuler(e){return this.applyQuaternion(qp.setFromEuler(e))}applyAxisAngle(e,t){return this.applyQuaternion(qp.setFromAxisAngle(e,t))}applyMatrix3(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[3]*n+s[6]*i,this.y=s[1]*t+s[4]*n+s[7]*i,this.z=s[2]*t+s[5]*n+s[8]*i,this}applyNormalMatrix(e){return this.applyMatrix3(e).normalize()}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=e.elements,a=1/(s[3]*t+s[7]*n+s[11]*i+s[15]);return this.x=(s[0]*t+s[4]*n+s[8]*i+s[12])*a,this.y=(s[1]*t+s[5]*n+s[9]*i+s[13])*a,this.z=(s[2]*t+s[6]*n+s[10]*i+s[14])*a,this}applyQuaternion(e){let t=this.x,n=this.y,i=this.z,s=e.x,a=e.y,o=e.z,c=e.w,l=2*(a*i-o*n),d=2*(o*t-s*i),p=2*(s*n-a*t);return this.x=t+c*l+a*p-o*d,this.y=n+c*d+o*l-s*p,this.z=i+c*p+s*d-a*l,this}project(e){return this.applyMatrix4(e.matrixWorldInverse).applyMatrix4(e.projectionMatrix)}unproject(e){return this.applyMatrix4(e.projectionMatrixInverse).applyMatrix4(e.matrixWorld)}transformDirection(e){let t=this.x,n=this.y,i=this.z,s=e.elements;return this.x=s[0]*t+s[4]*n+s[8]*i,this.y=s[1]*t+s[5]*n+s[9]*i,this.z=s[2]*t+s[6]*n+s[10]*i,this.normalize()}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this}divideScalar(e){return this.multiplyScalar(1/e)}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this}clamp(e,t){return this.x=Et(this.x,e.x,t.x),this.y=Et(this.y,e.y,t.y),this.z=Et(this.z,e.z,t.z),this}clampScalar(e,t){return this.x=Et(this.x,e,t),this.y=Et(this.y,e,t),this.z=Et(this.z,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Et(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this}cross(e){return this.crossVectors(this,e)}crossVectors(e,t){let n=e.x,i=e.y,s=e.z,a=t.x,o=t.y,c=t.z;return this.x=i*c-s*o,this.y=s*a-n*c,this.z=n*o-i*a,this}projectOnVector(e){let t=e.lengthSq();if(t===0)return this.set(0,0,0);let n=e.dot(this)/t;return this.copy(e).multiplyScalar(n)}projectOnPlane(e){return kh.copy(this).projectOnVector(e),this.sub(kh)}reflect(e){return this.sub(kh.copy(e).multiplyScalar(2*this.dot(e)))}angleTo(e){let t=Math.sqrt(this.lengthSq()*e.lengthSq());if(t===0)return Math.PI/2;let n=this.dot(e)/t;return Math.acos(Et(n,-1,1))}distanceTo(e){return Math.sqrt(this.distanceToSquared(e))}distanceToSquared(e){let t=this.x-e.x,n=this.y-e.y,i=this.z-e.z;return t*t+n*n+i*i}manhattanDistanceTo(e){return Math.abs(this.x-e.x)+Math.abs(this.y-e.y)+Math.abs(this.z-e.z)}setFromSpherical(e){return this.setFromSphericalCoords(e.radius,e.phi,e.theta)}setFromSphericalCoords(e,t,n){let i=Math.sin(t)*e;return this.x=i*Math.sin(n),this.y=Math.cos(t)*e,this.z=i*Math.cos(n),this}setFromCylindrical(e){return this.setFromCylindricalCoords(e.radius,e.theta,e.y)}setFromCylindricalCoords(e,t,n){return this.x=e*Math.sin(t),this.y=n,this.z=e*Math.cos(t),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this}setFromMatrixScale(e){let t=this.setFromMatrixColumn(e,0).length(),n=this.setFromMatrixColumn(e,1).length(),i=this.setFromMatrixColumn(e,2).length();return this.x=t,this.y=n,this.z=i,this}setFromMatrixColumn(e,t){return this.fromArray(e.elements,4*t)}setFromMatrix3Column(e,t){return this.fromArray(e.elements,3*t)}setFromEuler(e){return this.x=e._x,this.y=e._y,this.z=e._z,this}setFromColor(e){return this.x=e.r,this.y=e.g,this.z=e.b,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this}randomDirection(){let e=Math.random()*Math.PI*2,t=2*Math.random()-1,n=Math.sqrt(1-t*t);return this.x=n*Math.cos(e),this.y=t,this.z=n*Math.sin(e),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z}},kh=new L,qp=new sn,bt=class r{constructor(e,t,n,i,s,a,o,c,l){r.prototype.isMatrix3=!0,this.elements=[1,0,0,0,1,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,c,l)}set(e,t,n,i,s,a,o,c,l){let d=this.elements;return d[0]=e,d[1]=i,d[2]=o,d[3]=t,d[4]=s,d[5]=c,d[6]=n,d[7]=a,d[8]=l,this}identity(){return this.set(1,0,0,0,1,0,0,0,1),this}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],this}extractBasis(e,t,n){return e.setFromMatrix3Column(this,0),t.setFromMatrix3Column(this,1),n.setFromMatrix3Column(this,2),this}setFromMatrix4(e){let t=e.elements;return this.set(t[0],t[4],t[8],t[1],t[5],t[9],t[2],t[6],t[10]),this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[3],c=n[6],l=n[1],d=n[4],p=n[7],v=n[2],_=n[5],M=n[8],x=i[0],u=i[3],f=i[6],g=i[1],E=i[4],T=i[7],C=i[2],P=i[5],k=i[8];return s[0]=a*x+o*g+c*C,s[3]=a*u+o*E+c*P,s[6]=a*f+o*T+c*k,s[1]=l*x+d*g+p*C,s[4]=l*u+d*E+p*P,s[7]=l*f+d*T+p*k,s[2]=v*x+_*g+M*C,s[5]=v*u+_*E+M*P,s[8]=v*f+_*T+M*k,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[3]*=e,t[6]*=e,t[1]*=e,t[4]*=e,t[7]*=e,t[2]*=e,t[5]*=e,t[8]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8];return t*a*d-t*o*l-n*s*d+n*o*c+i*s*l-i*a*c}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8],p=d*a-o*l,v=o*c-d*s,_=l*s-a*c,M=t*p+n*v+i*_;if(M===0)return this.set(0,0,0,0,0,0,0,0,0);let x=1/M;return e[0]=p*x,e[1]=(i*l-d*n)*x,e[2]=(o*n-i*a)*x,e[3]=v*x,e[4]=(d*t-i*c)*x,e[5]=(i*s-o*t)*x,e[6]=_*x,e[7]=(n*c-l*t)*x,e[8]=(a*t-n*s)*x,this}transpose(){let e,t=this.elements;return e=t[1],t[1]=t[3],t[3]=e,e=t[2],t[2]=t[6],t[6]=e,e=t[5],t[5]=t[7],t[7]=e,this}getNormalMatrix(e){return this.setFromMatrix4(e).invert().transpose()}transposeIntoArray(e){let t=this.elements;return e[0]=t[0],e[1]=t[3],e[2]=t[6],e[3]=t[1],e[4]=t[4],e[5]=t[7],e[6]=t[2],e[7]=t[5],e[8]=t[8],this}setUvTransform(e,t,n,i,s,a,o){let c=Math.cos(s),l=Math.sin(s);return this.set(n*c,n*l,-n*(c*a+l*o)+a+e,-i*l,i*c,-i*(-l*a+c*o)+o+t,0,0,1),this}scale(e,t){return this.premultiply(Hh.makeScale(e,t)),this}rotate(e){return this.premultiply(Hh.makeRotation(-e)),this}translate(e,t){return this.premultiply(Hh.makeTranslation(e,t)),this}makeTranslation(e,t){return e.isVector2?this.set(1,0,e.x,0,1,e.y,0,0,1):this.set(1,0,e,0,1,t,0,0,1),this}makeRotation(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,n,t,0,0,0,1),this}makeScale(e,t){return this.set(e,0,0,0,t,0,0,0,1),this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<9;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<9;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e}clone(){return new this.constructor().fromArray(this.elements)}},Hh=new bt,Yp=new bt().set(.4123908,.3575843,.1804808,.212639,.7151687,.0721923,.0193308,.1191948,.9505322),Zp=new bt().set(3.2409699,-1.5373832,-.4986108,-.9692436,1.8759675,.0415551,.0556301,-.203977,1.0569715);function U0(){let r={enabled:!0,workingColorSpace:ls,spaces:{},convert:function(i,s,a){return this.enabled!==!1&&s!==a&&s&&a&&(this.spaces[s].transfer===qt&&(i.r=Mr(i.r),i.g=Mr(i.g),i.b=Mr(i.b)),this.spaces[s].primaries!==this.spaces[a].primaries&&(i.applyMatrix3(this.spaces[s].toXYZ),i.applyMatrix3(this.spaces[a].fromXYZ)),this.spaces[a].transfer===qt&&(i.r=aa(i.r),i.g=aa(i.g),i.b=aa(i.b))),i},workingToColorSpace:function(i,s){return this.convert(i,this.workingColorSpace,s)},colorSpaceToWorking:function(i,s){return this.convert(i,s,this.workingColorSpace)},getPrimaries:function(i){return this.spaces[i].primaries},getTransfer:function(i){return i===""?ho:this.spaces[i].transfer},getToneMappingMode:function(i){return this.spaces[i].outputColorSpaceConfig.toneMappingMode||"standard"},getLuminanceCoefficients:function(i,s=this.workingColorSpace){return i.fromArray(this.spaces[s].luminanceCoefficients)},define:function(i){Object.assign(this.spaces,i)},_getMatrix:function(i,s,a){return i.copy(this.spaces[s].toXYZ).multiply(this.spaces[a].fromXYZ)},_getDrawingBufferColorSpace:function(i){return this.spaces[i].outputColorSpaceConfig.drawingBufferColorSpace},_getUnpackColorSpace:function(i=this.workingColorSpace){return this.spaces[i].workingColorSpaceConfig.unpackColorSpace},fromWorkingColorSpace:function(i,s){return uo("ColorManagement: .fromWorkingColorSpace() has been renamed to .workingToColorSpace()."),r.workingToColorSpace(i,s)},toWorkingColorSpace:function(i,s){return uo("ColorManagement: .toWorkingColorSpace() has been renamed to .colorSpaceToWorking()."),r.colorSpaceToWorking(i,s)}},e=[.64,.33,.3,.6,.15,.06],t=[.2126,.7152,.0722],n=[.3127,.329];return r.define({[ls]:{primaries:e,whitePoint:n,transfer:ho,toXYZ:Yp,fromXYZ:Zp,luminanceCoefficients:t,workingColorSpaceConfig:{unpackColorSpace:mn},outputColorSpaceConfig:{drawingBufferColorSpace:mn}},[mn]:{primaries:e,whitePoint:n,transfer:qt,toXYZ:Yp,fromXYZ:Zp,luminanceCoefficients:t,outputColorSpaceConfig:{drawingBufferColorSpace:mn}}}),r}var Ft=U0();function Mr(r){return r<.04045?.0773993808*r:Math.pow(.9478672986*r+.0521327014,2.4)}function aa(r){return r<.0031308?12.92*r:1.055*Math.pow(r,.41666)-.055}var js,nc=class{static getDataURL(e,t="image/png"){if(/^data:/i.test(e.src)||typeof HTMLCanvasElement>"u")return e.src;let n;if(e instanceof HTMLCanvasElement)n=e;else{js===void 0&&(js=ca("canvas")),js.width=e.width,js.height=e.height;let i=js.getContext("2d");e instanceof ImageData?i.putImageData(e,0,0):i.drawImage(e,0,0,e.width,e.height),n=js}return n.toDataURL(t)}static sRGBToLinear(e){if(typeof HTMLImageElement<"u"&&e instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&e instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&e instanceof ImageBitmap){let t=ca("canvas");t.width=e.width,t.height=e.height;let n=t.getContext("2d");n.drawImage(e,0,0,e.width,e.height);let i=n.getImageData(0,0,e.width,e.height),s=i.data;for(let a=0;a<s.length;a++)s[a]=255*Mr(s[a]/255);return n.putImageData(i,0,0),t}if(e.data){let t=e.data.slice(0);for(let n=0;n<t.length;n++)t instanceof Uint8Array||t instanceof Uint8ClampedArray?t[n]=Math.floor(255*Mr(t[n]/255)):t[n]=Mr(t[n]);return{data:t,width:e.width,height:e.height}}return dt("ImageUtils.sRGBToLinear(): Unsupported image type. No color space conversion applied."),e}},N0=0,da=class{constructor(e=null){this.isSource=!0,Object.defineProperty(this,"id",{value:N0++}),this.uuid=bs(),this.data=e,this.dataReady=!0,this.version=0}getSize(e){let t=this.data;return typeof HTMLVideoElement<"u"&&t instanceof HTMLVideoElement?e.set(t.videoWidth,t.videoHeight,0):typeof VideoFrame<"u"&&t instanceof VideoFrame?e.set(t.displayHeight,t.displayWidth,0):t!==null?e.set(t.width,t.height,t.depth||0):e.set(0,0,0),e}set needsUpdate(e){e===!0&&this.version++}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.images[this.uuid]!==void 0)return e.images[this.uuid];let n={uuid:this.uuid,url:""},i=this.data;if(i!==null){let s;if(Array.isArray(i)){s=[];for(let a=0,o=i.length;a<o;a++)i[a].isDataTexture?s.push(Gh(i[a].image)):s.push(Gh(i[a]))}else s=Gh(i);n.url=s}return t||(e.images[this.uuid]=n),n}};function Gh(r){return typeof HTMLImageElement<"u"&&r instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&r instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&r instanceof ImageBitmap?nc.getDataURL(r):r.data?{data:Array.from(r.data),width:r.width,height:r.height,type:r.data.constructor.name}:(dt("Texture: Unable to serialize Texture."),{})}var O0=0,Vh=new L,Fn=class r extends qi{constructor(e=r.DEFAULT_IMAGE,t=r.DEFAULT_MAPPING,n=1001,i=1001,s=1006,a=1008,o=1023,c=1009,l=r.DEFAULT_ANISOTROPY,d=""){super(),this.isTexture=!0,Object.defineProperty(this,"id",{value:O0++}),this.uuid=bs(),this.name="",this.source=new da(e),this.mipmaps=[],this.mapping=t,this.channel=0,this.wrapS=n,this.wrapT=i,this.magFilter=s,this.minFilter=a,this.anisotropy=l,this.format=o,this.internalFormat=null,this.type=c,this.offset=new Ue(0,0),this.repeat=new Ue(1,1),this.center=new Ue(0,0),this.rotation=0,this.matrixAutoUpdate=!0,this.matrix=new bt,this.generateMipmaps=!0,this.premultiplyAlpha=!1,this.flipY=!0,this.unpackAlignment=4,this.colorSpace=d,this.userData={},this.updateRanges=[],this.version=0,this.onUpdate=null,this.renderTarget=null,this.isRenderTargetTexture=!1,this.isArrayTexture=!!(e&&e.depth&&e.depth>1),this.pmremVersion=0}get width(){return this.source.getSize(Vh).x}get height(){return this.source.getSize(Vh).y}get depth(){return this.source.getSize(Vh).z}get image(){return this.source.data}set image(e=null){this.source.data=e}updateMatrix(){this.matrix.setUvTransform(this.offset.x,this.offset.y,this.repeat.x,this.repeat.y,this.rotation,this.center.x,this.center.y)}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}clone(){return new this.constructor().copy(this)}copy(e){return this.name=e.name,this.source=e.source,this.mipmaps=e.mipmaps.slice(0),this.mapping=e.mapping,this.channel=e.channel,this.wrapS=e.wrapS,this.wrapT=e.wrapT,this.magFilter=e.magFilter,this.minFilter=e.minFilter,this.anisotropy=e.anisotropy,this.format=e.format,this.internalFormat=e.internalFormat,this.type=e.type,this.offset.copy(e.offset),this.repeat.copy(e.repeat),this.center.copy(e.center),this.rotation=e.rotation,this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrix.copy(e.matrix),this.generateMipmaps=e.generateMipmaps,this.premultiplyAlpha=e.premultiplyAlpha,this.flipY=e.flipY,this.unpackAlignment=e.unpackAlignment,this.colorSpace=e.colorSpace,this.renderTarget=e.renderTarget,this.isRenderTargetTexture=e.isRenderTargetTexture,this.isArrayTexture=e.isArrayTexture,this.userData=JSON.parse(JSON.stringify(e.userData)),this.needsUpdate=!0,this}setValues(e){for(let t in e){let n=e[t];if(n===void 0){dt(`Texture.setValues(): parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&n&&i.isVector2&&n.isVector2||i&&n&&i.isVector3&&n.isVector3||i&&n&&i.isMatrix3&&n.isMatrix3?i.copy(n):this[t]=n:dt(`Texture.setValues(): property '${t}' does not exist.`)}}toJSON(e){let t=e===void 0||typeof e=="string";if(!t&&e.textures[this.uuid]!==void 0)return e.textures[this.uuid];let n={metadata:{version:4.7,type:"Texture",generator:"Texture.toJSON"},uuid:this.uuid,name:this.name,image:this.source.toJSON(e).uuid,mapping:this.mapping,channel:this.channel,repeat:[this.repeat.x,this.repeat.y],offset:[this.offset.x,this.offset.y],center:[this.center.x,this.center.y],rotation:this.rotation,wrap:[this.wrapS,this.wrapT],format:this.format,internalFormat:this.internalFormat,type:this.type,colorSpace:this.colorSpace,minFilter:this.minFilter,magFilter:this.magFilter,anisotropy:this.anisotropy,flipY:this.flipY,generateMipmaps:this.generateMipmaps,premultiplyAlpha:this.premultiplyAlpha,unpackAlignment:this.unpackAlignment};return Object.keys(this.userData).length>0&&(n.userData=this.userData),t||(e.textures[this.uuid]=n),n}dispose(){this.dispatchEvent({type:"dispose"})}transformUv(e){if(this.mapping!==Wu)return e;if(e.applyMatrix3(this.matrix),e.x<0||e.x>1)switch(this.wrapS){case oa:e.x=e.x-Math.floor(e.x);break;case Hr:e.x=e.x<0?0:1;break;case ec:Math.abs(Math.floor(e.x)%2)===1?e.x=Math.ceil(e.x)-e.x:e.x=e.x-Math.floor(e.x)}if(e.y<0||e.y>1)switch(this.wrapT){case oa:e.y=e.y-Math.floor(e.y);break;case Hr:e.y=e.y<0?0:1;break;case ec:Math.abs(Math.floor(e.y)%2)===1?e.y=Math.ceil(e.y)-e.y:e.y=e.y-Math.floor(e.y)}return this.flipY&&(e.y=1-e.y),e}set needsUpdate(e){e===!0&&(this.version++,this.source.needsUpdate=!0)}set needsPMREMUpdate(e){e===!0&&this.pmremVersion++}};Fn.DEFAULT_IMAGE=null,Fn.DEFAULT_MAPPING=Wu,Fn.DEFAULT_ANISOTROPY=1;var Qt=class r{constructor(e=0,t=0,n=0,i=1){r.prototype.isVector4=!0,this.x=e,this.y=t,this.z=n,this.w=i}get width(){return this.z}set width(e){this.z=e}get height(){return this.w}set height(e){this.w=e}set(e,t,n,i){return this.x=e,this.y=t,this.z=n,this.w=i,this}setScalar(e){return this.x=e,this.y=e,this.z=e,this.w=e,this}setX(e){return this.x=e,this}setY(e){return this.y=e,this}setZ(e){return this.z=e,this}setW(e){return this.w=e,this}setComponent(e,t){switch(e){case 0:this.x=t;break;case 1:this.y=t;break;case 2:this.z=t;break;case 3:this.w=t;break;default:throw new Error("index is out of range: "+e)}return this}getComponent(e){switch(e){case 0:return this.x;case 1:return this.y;case 2:return this.z;case 3:return this.w;default:throw new Error("index is out of range: "+e)}}clone(){return new this.constructor(this.x,this.y,this.z,this.w)}copy(e){return this.x=e.x,this.y=e.y,this.z=e.z,this.w=e.w!==void 0?e.w:1,this}add(e){return this.x+=e.x,this.y+=e.y,this.z+=e.z,this.w+=e.w,this}addScalar(e){return this.x+=e,this.y+=e,this.z+=e,this.w+=e,this}addVectors(e,t){return this.x=e.x+t.x,this.y=e.y+t.y,this.z=e.z+t.z,this.w=e.w+t.w,this}addScaledVector(e,t){return this.x+=e.x*t,this.y+=e.y*t,this.z+=e.z*t,this.w+=e.w*t,this}sub(e){return this.x-=e.x,this.y-=e.y,this.z-=e.z,this.w-=e.w,this}subScalar(e){return this.x-=e,this.y-=e,this.z-=e,this.w-=e,this}subVectors(e,t){return this.x=e.x-t.x,this.y=e.y-t.y,this.z=e.z-t.z,this.w=e.w-t.w,this}multiply(e){return this.x*=e.x,this.y*=e.y,this.z*=e.z,this.w*=e.w,this}multiplyScalar(e){return this.x*=e,this.y*=e,this.z*=e,this.w*=e,this}applyMatrix4(e){let t=this.x,n=this.y,i=this.z,s=this.w,a=e.elements;return this.x=a[0]*t+a[4]*n+a[8]*i+a[12]*s,this.y=a[1]*t+a[5]*n+a[9]*i+a[13]*s,this.z=a[2]*t+a[6]*n+a[10]*i+a[14]*s,this.w=a[3]*t+a[7]*n+a[11]*i+a[15]*s,this}divide(e){return this.x/=e.x,this.y/=e.y,this.z/=e.z,this.w/=e.w,this}divideScalar(e){return this.multiplyScalar(1/e)}setAxisAngleFromQuaternion(e){this.w=2*Math.acos(e.w);let t=Math.sqrt(1-e.w*e.w);return t<1e-4?(this.x=1,this.y=0,this.z=0):(this.x=e.x/t,this.y=e.y/t,this.z=e.z/t),this}setAxisAngleFromRotationMatrix(e){let t,n,i,s,c=e.elements,l=c[0],d=c[4],p=c[8],v=c[1],_=c[5],M=c[9],x=c[2],u=c[6],f=c[10];if(Math.abs(d-v)<.01&&Math.abs(p-x)<.01&&Math.abs(M-u)<.01){if(Math.abs(d+v)<.1&&Math.abs(p+x)<.1&&Math.abs(M+u)<.1&&Math.abs(l+_+f-3)<.1)return this.set(1,0,0,0),this;t=Math.PI;let E=(l+1)/2,T=(_+1)/2,C=(f+1)/2,P=(d+v)/4,k=(p+x)/4,G=(M+u)/4;return E>T&&E>C?E<.01?(n=0,i=.707106781,s=.707106781):(n=Math.sqrt(E),i=P/n,s=k/n):T>C?T<.01?(n=.707106781,i=0,s=.707106781):(i=Math.sqrt(T),n=P/i,s=G/i):C<.01?(n=.707106781,i=.707106781,s=0):(s=Math.sqrt(C),n=k/s,i=G/s),this.set(n,i,s,t),this}let g=Math.sqrt((u-M)*(u-M)+(p-x)*(p-x)+(v-d)*(v-d));return Math.abs(g)<.001&&(g=1),this.x=(u-M)/g,this.y=(p-x)/g,this.z=(v-d)/g,this.w=Math.acos((l+_+f-1)/2),this}setFromMatrixPosition(e){let t=e.elements;return this.x=t[12],this.y=t[13],this.z=t[14],this.w=t[15],this}min(e){return this.x=Math.min(this.x,e.x),this.y=Math.min(this.y,e.y),this.z=Math.min(this.z,e.z),this.w=Math.min(this.w,e.w),this}max(e){return this.x=Math.max(this.x,e.x),this.y=Math.max(this.y,e.y),this.z=Math.max(this.z,e.z),this.w=Math.max(this.w,e.w),this}clamp(e,t){return this.x=Et(this.x,e.x,t.x),this.y=Et(this.y,e.y,t.y),this.z=Et(this.z,e.z,t.z),this.w=Et(this.w,e.w,t.w),this}clampScalar(e,t){return this.x=Et(this.x,e,t),this.y=Et(this.y,e,t),this.z=Et(this.z,e,t),this.w=Et(this.w,e,t),this}clampLength(e,t){let n=this.length();return this.divideScalar(n||1).multiplyScalar(Et(n,e,t))}floor(){return this.x=Math.floor(this.x),this.y=Math.floor(this.y),this.z=Math.floor(this.z),this.w=Math.floor(this.w),this}ceil(){return this.x=Math.ceil(this.x),this.y=Math.ceil(this.y),this.z=Math.ceil(this.z),this.w=Math.ceil(this.w),this}round(){return this.x=Math.round(this.x),this.y=Math.round(this.y),this.z=Math.round(this.z),this.w=Math.round(this.w),this}roundToZero(){return this.x=Math.trunc(this.x),this.y=Math.trunc(this.y),this.z=Math.trunc(this.z),this.w=Math.trunc(this.w),this}negate(){return this.x=-this.x,this.y=-this.y,this.z=-this.z,this.w=-this.w,this}dot(e){return this.x*e.x+this.y*e.y+this.z*e.z+this.w*e.w}lengthSq(){return this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w}length(){return Math.sqrt(this.x*this.x+this.y*this.y+this.z*this.z+this.w*this.w)}manhattanLength(){return Math.abs(this.x)+Math.abs(this.y)+Math.abs(this.z)+Math.abs(this.w)}normalize(){return this.divideScalar(this.length()||1)}setLength(e){return this.normalize().multiplyScalar(e)}lerp(e,t){return this.x+=(e.x-this.x)*t,this.y+=(e.y-this.y)*t,this.z+=(e.z-this.z)*t,this.w+=(e.w-this.w)*t,this}lerpVectors(e,t,n){return this.x=e.x+(t.x-e.x)*n,this.y=e.y+(t.y-e.y)*n,this.z=e.z+(t.z-e.z)*n,this.w=e.w+(t.w-e.w)*n,this}equals(e){return e.x===this.x&&e.y===this.y&&e.z===this.z&&e.w===this.w}fromArray(e,t=0){return this.x=e[t],this.y=e[t+1],this.z=e[t+2],this.w=e[t+3],this}toArray(e=[],t=0){return e[t]=this.x,e[t+1]=this.y,e[t+2]=this.z,e[t+3]=this.w,e}fromBufferAttribute(e,t){return this.x=e.getX(t),this.y=e.getY(t),this.z=e.getZ(t),this.w=e.getW(t),this}random(){return this.x=Math.random(),this.y=Math.random(),this.z=Math.random(),this.w=Math.random(),this}*[Symbol.iterator](){yield this.x,yield this.y,yield this.z,yield this.w}},ic=class extends qi{constructor(e=1,t=1,n={}){super(),n=Object.assign({generateMipmaps:!1,internalFormat:null,minFilter:En,depthBuffer:!0,stencilBuffer:!1,resolveDepthBuffer:!0,resolveStencilBuffer:!0,depthTexture:null,samples:0,count:1,depth:1,multiview:!1},n),this.isRenderTarget=!0,this.width=e,this.height=t,this.depth=n.depth,this.scissor=new Qt(0,0,e,t),this.scissorTest=!1,this.viewport=new Qt(0,0,e,t),this.textures=[];let i={width:e,height:t,depth:n.depth},s=new Fn(i),a=n.count;for(let o=0;o<a;o++)this.textures[o]=s.clone(),this.textures[o].isRenderTargetTexture=!0,this.textures[o].renderTarget=this;this._setTextureOptions(n),this.depthBuffer=n.depthBuffer,this.stencilBuffer=n.stencilBuffer,this.resolveDepthBuffer=n.resolveDepthBuffer,this.resolveStencilBuffer=n.resolveStencilBuffer,this._depthTexture=null,this.depthTexture=n.depthTexture,this.samples=n.samples,this.multiview=n.multiview}_setTextureOptions(e={}){let t={minFilter:En,generateMipmaps:!1,flipY:!1,internalFormat:null};e.mapping!==void 0&&(t.mapping=e.mapping),e.wrapS!==void 0&&(t.wrapS=e.wrapS),e.wrapT!==void 0&&(t.wrapT=e.wrapT),e.wrapR!==void 0&&(t.wrapR=e.wrapR),e.magFilter!==void 0&&(t.magFilter=e.magFilter),e.minFilter!==void 0&&(t.minFilter=e.minFilter),e.format!==void 0&&(t.format=e.format),e.type!==void 0&&(t.type=e.type),e.anisotropy!==void 0&&(t.anisotropy=e.anisotropy),e.colorSpace!==void 0&&(t.colorSpace=e.colorSpace),e.flipY!==void 0&&(t.flipY=e.flipY),e.generateMipmaps!==void 0&&(t.generateMipmaps=e.generateMipmaps),e.internalFormat!==void 0&&(t.internalFormat=e.internalFormat);for(let n=0;n<this.textures.length;n++)this.textures[n].setValues(t)}get texture(){return this.textures[0]}set texture(e){this.textures[0]=e}set depthTexture(e){this._depthTexture!==null&&(this._depthTexture.renderTarget=null),e!==null&&(e.renderTarget=this),this._depthTexture=e}get depthTexture(){return this._depthTexture}setSize(e,t,n=1){if(this.width!==e||this.height!==t||this.depth!==n){this.width=e,this.height=t,this.depth=n;for(let i=0,s=this.textures.length;i<s;i++)this.textures[i].image.width=e,this.textures[i].image.height=t,this.textures[i].image.depth=n,this.textures[i].isData3DTexture!==!0&&(this.textures[i].isArrayTexture=this.textures[i].image.depth>1);this.dispose()}this.viewport.set(0,0,e,t),this.scissor.set(0,0,e,t)}clone(){return new this.constructor().copy(this)}copy(e){this.width=e.width,this.height=e.height,this.depth=e.depth,this.scissor.copy(e.scissor),this.scissorTest=e.scissorTest,this.viewport.copy(e.viewport),this.textures.length=0;for(let t=0,n=e.textures.length;t<n;t++){this.textures[t]=e.textures[t].clone(),this.textures[t].isRenderTargetTexture=!0,this.textures[t].renderTarget=this;let i=Object.assign({},e.textures[t].image);this.textures[t].source=new da(i)}return this.depthBuffer=e.depthBuffer,this.stencilBuffer=e.stencilBuffer,this.resolveDepthBuffer=e.resolveDepthBuffer,this.resolveStencilBuffer=e.resolveStencilBuffer,e.depthTexture!==null&&(this.depthTexture=e.depthTexture.clone()),this.samples=e.samples,this}dispose(){this.dispatchEvent({type:"dispose"})}},Cn=class extends ic{constructor(e=1,t=1,n={}){super(e,t,n),this.isWebGLRenderTarget=!0}},po=class extends Fn{constructor(e=null,t=1,n=1,i=1){super(null),this.isDataArrayTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=bi,this.minFilter=bi,this.wrapR=Hr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1,this.layerUpdates=new Set}addLayerUpdate(e){this.layerUpdates.add(e)}clearLayerUpdates(){this.layerUpdates.clear()}};var rc=class extends Fn{constructor(e=null,t=1,n=1,i=1){super(null),this.isData3DTexture=!0,this.image={data:e,width:t,height:n,depth:i},this.magFilter=bi,this.minFilter=bi,this.wrapR=Hr,this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}};var ct=class r{constructor(e,t,n,i,s,a,o,c,l,d,p,v,_,M,x,u){r.prototype.isMatrix4=!0,this.elements=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],e!==void 0&&this.set(e,t,n,i,s,a,o,c,l,d,p,v,_,M,x,u)}set(e,t,n,i,s,a,o,c,l,d,p,v,_,M,x,u){let f=this.elements;return f[0]=e,f[4]=t,f[8]=n,f[12]=i,f[1]=s,f[5]=a,f[9]=o,f[13]=c,f[2]=l,f[6]=d,f[10]=p,f[14]=v,f[3]=_,f[7]=M,f[11]=x,f[15]=u,this}identity(){return this.set(1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1),this}clone(){return new r().fromArray(this.elements)}copy(e){let t=this.elements,n=e.elements;return t[0]=n[0],t[1]=n[1],t[2]=n[2],t[3]=n[3],t[4]=n[4],t[5]=n[5],t[6]=n[6],t[7]=n[7],t[8]=n[8],t[9]=n[9],t[10]=n[10],t[11]=n[11],t[12]=n[12],t[13]=n[13],t[14]=n[14],t[15]=n[15],this}copyPosition(e){let t=this.elements,n=e.elements;return t[12]=n[12],t[13]=n[13],t[14]=n[14],this}setFromMatrix3(e){let t=e.elements;return this.set(t[0],t[3],t[6],0,t[1],t[4],t[7],0,t[2],t[5],t[8],0,0,0,0,1),this}extractBasis(e,t,n){return this.determinant()===0?(e.set(1,0,0),t.set(0,1,0),n.set(0,0,1),this):(e.setFromMatrixColumn(this,0),t.setFromMatrixColumn(this,1),n.setFromMatrixColumn(this,2),this)}makeBasis(e,t,n){return this.set(e.x,t.x,n.x,0,e.y,t.y,n.y,0,e.z,t.z,n.z,0,0,0,0,1),this}extractRotation(e){if(e.determinant()===0)return this.identity();let t=this.elements,n=e.elements,i=1/Xs.setFromMatrixColumn(e,0).length(),s=1/Xs.setFromMatrixColumn(e,1).length(),a=1/Xs.setFromMatrixColumn(e,2).length();return t[0]=n[0]*i,t[1]=n[1]*i,t[2]=n[2]*i,t[3]=0,t[4]=n[4]*s,t[5]=n[5]*s,t[6]=n[6]*s,t[7]=0,t[8]=n[8]*a,t[9]=n[9]*a,t[10]=n[10]*a,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromEuler(e){let t=this.elements,n=e.x,i=e.y,s=e.z,a=Math.cos(n),o=Math.sin(n),c=Math.cos(i),l=Math.sin(i),d=Math.cos(s),p=Math.sin(s);if(e.order==="XYZ"){let v=a*d,_=a*p,M=o*d,x=o*p;t[0]=c*d,t[4]=-c*p,t[8]=l,t[1]=_+M*l,t[5]=v-x*l,t[9]=-o*c,t[2]=x-v*l,t[6]=M+_*l,t[10]=a*c}else if(e.order==="YXZ"){let v=c*d,_=c*p,M=l*d,x=l*p;t[0]=v+x*o,t[4]=M*o-_,t[8]=a*l,t[1]=a*p,t[5]=a*d,t[9]=-o,t[2]=_*o-M,t[6]=x+v*o,t[10]=a*c}else if(e.order==="ZXY"){let v=c*d,_=c*p,M=l*d,x=l*p;t[0]=v-x*o,t[4]=-a*p,t[8]=M+_*o,t[1]=_+M*o,t[5]=a*d,t[9]=x-v*o,t[2]=-a*l,t[6]=o,t[10]=a*c}else if(e.order==="ZYX"){let v=a*d,_=a*p,M=o*d,x=o*p;t[0]=c*d,t[4]=M*l-_,t[8]=v*l+x,t[1]=c*p,t[5]=x*l+v,t[9]=_*l-M,t[2]=-l,t[6]=o*c,t[10]=a*c}else if(e.order==="YZX"){let v=a*c,_=a*l,M=o*c,x=o*l;t[0]=c*d,t[4]=x-v*p,t[8]=M*p+_,t[1]=p,t[5]=a*d,t[9]=-o*d,t[2]=-l*d,t[6]=_*p+M,t[10]=v-x*p}else if(e.order==="XZY"){let v=a*c,_=a*l,M=o*c,x=o*l;t[0]=c*d,t[4]=-p,t[8]=l*d,t[1]=v*p+x,t[5]=a*d,t[9]=_*p-M,t[2]=M*p-_,t[6]=o*d,t[10]=x*p+v}return t[3]=0,t[7]=0,t[11]=0,t[12]=0,t[13]=0,t[14]=0,t[15]=1,this}makeRotationFromQuaternion(e){return this.compose(F0,e,B0)}lookAt(e,t,n){let i=this.elements;return ai.subVectors(e,t),ai.lengthSq()===0&&(ai.z=1),ai.normalize(),Dr.crossVectors(n,ai),Dr.lengthSq()===0&&(Math.abs(n.z)===1?ai.x+=1e-4:ai.z+=1e-4,ai.normalize(),Dr.crossVectors(n,ai)),Dr.normalize(),yl.crossVectors(ai,Dr),i[0]=Dr.x,i[4]=yl.x,i[8]=ai.x,i[1]=Dr.y,i[5]=yl.y,i[9]=ai.y,i[2]=Dr.z,i[6]=yl.z,i[10]=ai.z,this}multiply(e){return this.multiplyMatrices(this,e)}premultiply(e){return this.multiplyMatrices(e,this)}multiplyMatrices(e,t){let n=e.elements,i=t.elements,s=this.elements,a=n[0],o=n[4],c=n[8],l=n[12],d=n[1],p=n[5],v=n[9],_=n[13],M=n[2],x=n[6],u=n[10],f=n[14],g=n[3],E=n[7],T=n[11],C=n[15],P=i[0],k=i[4],G=i[8],O=i[12],Y=i[1],re=i[5],ne=i[9],ee=i[13],ie=i[2],ce=i[6],ue=i[10],oe=i[14],ve=i[3],Se=i[7],ke=i[11],Fe=i[15];return s[0]=a*P+o*Y+c*ie+l*ve,s[4]=a*k+o*re+c*ce+l*Se,s[8]=a*G+o*ne+c*ue+l*ke,s[12]=a*O+o*ee+c*oe+l*Fe,s[1]=d*P+p*Y+v*ie+_*ve,s[5]=d*k+p*re+v*ce+_*Se,s[9]=d*G+p*ne+v*ue+_*ke,s[13]=d*O+p*ee+v*oe+_*Fe,s[2]=M*P+x*Y+u*ie+f*ve,s[6]=M*k+x*re+u*ce+f*Se,s[10]=M*G+x*ne+u*ue+f*ke,s[14]=M*O+x*ee+u*oe+f*Fe,s[3]=g*P+E*Y+T*ie+C*ve,s[7]=g*k+E*re+T*ce+C*Se,s[11]=g*G+E*ne+T*ue+C*ke,s[15]=g*O+E*ee+T*oe+C*Fe,this}multiplyScalar(e){let t=this.elements;return t[0]*=e,t[4]*=e,t[8]*=e,t[12]*=e,t[1]*=e,t[5]*=e,t[9]*=e,t[13]*=e,t[2]*=e,t[6]*=e,t[10]*=e,t[14]*=e,t[3]*=e,t[7]*=e,t[11]*=e,t[15]*=e,this}determinant(){let e=this.elements,t=e[0],n=e[4],i=e[8],s=e[12],a=e[1],o=e[5],c=e[9],l=e[13],d=e[2],p=e[6],v=e[10],_=e[14],M=e[3],x=e[7],u=e[11],f=e[15],g=c*_-l*v,E=o*_-l*p,T=o*v-c*p,C=a*_-l*d,P=a*v-c*d,k=a*p-o*d;return t*(x*g-u*E+f*T)-n*(M*g-u*C+f*P)+i*(M*E-x*C+f*k)-s*(M*T-x*P+u*k)}transpose(){let e=this.elements,t;return t=e[1],e[1]=e[4],e[4]=t,t=e[2],e[2]=e[8],e[8]=t,t=e[6],e[6]=e[9],e[9]=t,t=e[3],e[3]=e[12],e[12]=t,t=e[7],e[7]=e[13],e[13]=t,t=e[11],e[11]=e[14],e[14]=t,this}setPosition(e,t,n){let i=this.elements;return e.isVector3?(i[12]=e.x,i[13]=e.y,i[14]=e.z):(i[12]=e,i[13]=t,i[14]=n),this}invert(){let e=this.elements,t=e[0],n=e[1],i=e[2],s=e[3],a=e[4],o=e[5],c=e[6],l=e[7],d=e[8],p=e[9],v=e[10],_=e[11],M=e[12],x=e[13],u=e[14],f=e[15],g=t*o-n*a,E=t*c-i*a,T=t*l-s*a,C=n*c-i*o,P=n*l-s*o,k=i*l-s*c,G=d*x-p*M,O=d*u-v*M,Y=d*f-_*M,re=p*u-v*x,ne=p*f-_*x,ee=v*f-_*u,ie=g*ee-E*ne+T*re+C*Y-P*O+k*G;if(ie===0)return this.set(0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0);let ce=1/ie;return e[0]=(o*ee-c*ne+l*re)*ce,e[1]=(i*ne-n*ee-s*re)*ce,e[2]=(x*k-u*P+f*C)*ce,e[3]=(v*P-p*k-_*C)*ce,e[4]=(c*Y-a*ee-l*O)*ce,e[5]=(t*ee-i*Y+s*O)*ce,e[6]=(u*T-M*k-f*E)*ce,e[7]=(d*k-v*T+_*E)*ce,e[8]=(a*ne-o*Y+l*G)*ce,e[9]=(n*Y-t*ne-s*G)*ce,e[10]=(M*P-x*T+f*g)*ce,e[11]=(p*T-d*P-_*g)*ce,e[12]=(o*O-a*re-c*G)*ce,e[13]=(t*re-n*O+i*G)*ce,e[14]=(x*E-M*C-u*g)*ce,e[15]=(d*C-p*E+v*g)*ce,this}scale(e){let t=this.elements,n=e.x,i=e.y,s=e.z;return t[0]*=n,t[4]*=i,t[8]*=s,t[1]*=n,t[5]*=i,t[9]*=s,t[2]*=n,t[6]*=i,t[10]*=s,t[3]*=n,t[7]*=i,t[11]*=s,this}getMaxScaleOnAxis(){let e=this.elements,t=e[0]*e[0]+e[1]*e[1]+e[2]*e[2],n=e[4]*e[4]+e[5]*e[5]+e[6]*e[6],i=e[8]*e[8]+e[9]*e[9]+e[10]*e[10];return Math.sqrt(Math.max(t,n,i))}makeTranslation(e,t,n){return e.isVector3?this.set(1,0,0,e.x,0,1,0,e.y,0,0,1,e.z,0,0,0,1):this.set(1,0,0,e,0,1,0,t,0,0,1,n,0,0,0,1),this}makeRotationX(e){let t=Math.cos(e),n=Math.sin(e);return this.set(1,0,0,0,0,t,-n,0,0,n,t,0,0,0,0,1),this}makeRotationY(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,0,n,0,0,1,0,0,-n,0,t,0,0,0,0,1),this}makeRotationZ(e){let t=Math.cos(e),n=Math.sin(e);return this.set(t,-n,0,0,n,t,0,0,0,0,1,0,0,0,0,1),this}makeRotationAxis(e,t){let n=Math.cos(t),i=Math.sin(t),s=1-n,a=e.x,o=e.y,c=e.z,l=s*a,d=s*o;return this.set(l*a+n,l*o-i*c,l*c+i*o,0,l*o+i*c,d*o+n,d*c-i*a,0,l*c-i*o,d*c+i*a,s*c*c+n,0,0,0,0,1),this}makeScale(e,t,n){return this.set(e,0,0,0,0,t,0,0,0,0,n,0,0,0,0,1),this}makeShear(e,t,n,i,s,a){return this.set(1,n,s,0,e,1,a,0,t,i,1,0,0,0,0,1),this}compose(e,t,n){let i=this.elements,s=t._x,a=t._y,o=t._z,c=t._w,l=s+s,d=a+a,p=o+o,v=s*l,_=s*d,M=s*p,x=a*d,u=a*p,f=o*p,g=c*l,E=c*d,T=c*p,C=n.x,P=n.y,k=n.z;return i[0]=(1-(x+f))*C,i[1]=(_+T)*C,i[2]=(M-E)*C,i[3]=0,i[4]=(_-T)*P,i[5]=(1-(v+f))*P,i[6]=(u+g)*P,i[7]=0,i[8]=(M+E)*k,i[9]=(u-g)*k,i[10]=(1-(v+x))*k,i[11]=0,i[12]=e.x,i[13]=e.y,i[14]=e.z,i[15]=1,this}decompose(e,t,n){let i=this.elements;e.x=i[12],e.y=i[13],e.z=i[14];let s=this.determinant();if(s===0)return n.set(1,1,1),t.identity(),this;let a=Xs.set(i[0],i[1],i[2]).length(),o=Xs.set(i[4],i[5],i[6]).length(),c=Xs.set(i[8],i[9],i[10]).length();s<0&&(a=-a),Ri.copy(this);let l=1/a,d=1/o,p=1/c;return Ri.elements[0]*=l,Ri.elements[1]*=l,Ri.elements[2]*=l,Ri.elements[4]*=d,Ri.elements[5]*=d,Ri.elements[6]*=d,Ri.elements[8]*=p,Ri.elements[9]*=p,Ri.elements[10]*=p,t.setFromRotationMatrix(Ri),n.x=a,n.y=o,n.z=c,this}makePerspective(e,t,n,i,s,a,o=2e3,c=!1){let l=this.elements,d=2*s/(t-e),p=2*s/(n-i),v=(t+e)/(t-e),_=(n+i)/(n-i),M,x;if(c)M=s/(a-s),x=a*s/(a-s);else if(o===br)M=-(a+s)/(a-s),x=-2*a*s/(a-s);else{if(o!==la)throw new Error("THREE.Matrix4.makePerspective(): Invalid coordinate system: "+o);M=-a/(a-s),x=-a*s/(a-s)}return l[0]=d,l[4]=0,l[8]=v,l[12]=0,l[1]=0,l[5]=p,l[9]=_,l[13]=0,l[2]=0,l[6]=0,l[10]=M,l[14]=x,l[3]=0,l[7]=0,l[11]=-1,l[15]=0,this}makeOrthographic(e,t,n,i,s,a,o=2e3,c=!1){let l=this.elements,d=2/(t-e),p=2/(n-i),v=-(t+e)/(t-e),_=-(n+i)/(n-i),M,x;if(c)M=1/(a-s),x=a/(a-s);else if(o===br)M=-2/(a-s),x=-(a+s)/(a-s);else{if(o!==la)throw new Error("THREE.Matrix4.makeOrthographic(): Invalid coordinate system: "+o);M=-1/(a-s),x=-s/(a-s)}return l[0]=d,l[4]=0,l[8]=0,l[12]=v,l[1]=0,l[5]=p,l[9]=0,l[13]=_,l[2]=0,l[6]=0,l[10]=M,l[14]=x,l[3]=0,l[7]=0,l[11]=0,l[15]=1,this}equals(e){let t=this.elements,n=e.elements;for(let i=0;i<16;i++)if(t[i]!==n[i])return!1;return!0}fromArray(e,t=0){for(let n=0;n<16;n++)this.elements[n]=e[n+t];return this}toArray(e=[],t=0){let n=this.elements;return e[t]=n[0],e[t+1]=n[1],e[t+2]=n[2],e[t+3]=n[3],e[t+4]=n[4],e[t+5]=n[5],e[t+6]=n[6],e[t+7]=n[7],e[t+8]=n[8],e[t+9]=n[9],e[t+10]=n[10],e[t+11]=n[11],e[t+12]=n[12],e[t+13]=n[13],e[t+14]=n[14],e[t+15]=n[15],e}},Xs=new L,Ri=new ct,F0=new L(0,0,0),B0=new L(1,1,1),Dr=new L,yl=new L,ai=new L,Jp=new ct,Kp=new sn,Kn=class r{constructor(e=0,t=0,n=0,i=r.DEFAULT_ORDER){this.isEuler=!0,this._x=e,this._y=t,this._z=n,this._order=i}get x(){return this._x}set x(e){this._x=e,this._onChangeCallback()}get y(){return this._y}set y(e){this._y=e,this._onChangeCallback()}get z(){return this._z}set z(e){this._z=e,this._onChangeCallback()}get order(){return this._order}set order(e){this._order=e,this._onChangeCallback()}set(e,t,n,i=this._order){return this._x=e,this._y=t,this._z=n,this._order=i,this._onChangeCallback(),this}clone(){return new this.constructor(this._x,this._y,this._z,this._order)}copy(e){return this._x=e._x,this._y=e._y,this._z=e._z,this._order=e._order,this._onChangeCallback(),this}setFromRotationMatrix(e,t=this._order,n=!0){let i=e.elements,s=i[0],a=i[4],o=i[8],c=i[1],l=i[5],d=i[9],p=i[2],v=i[6],_=i[10];switch(t){case"XYZ":this._y=Math.asin(Et(o,-1,1)),Math.abs(o)<.9999999?(this._x=Math.atan2(-d,_),this._z=Math.atan2(-a,s)):(this._x=Math.atan2(v,l),this._z=0);break;case"YXZ":this._x=Math.asin(-Et(d,-1,1)),Math.abs(d)<.9999999?(this._y=Math.atan2(o,_),this._z=Math.atan2(c,l)):(this._y=Math.atan2(-p,s),this._z=0);break;case"ZXY":this._x=Math.asin(Et(v,-1,1)),Math.abs(v)<.9999999?(this._y=Math.atan2(-p,_),this._z=Math.atan2(-a,l)):(this._y=0,this._z=Math.atan2(c,s));break;case"ZYX":this._y=Math.asin(-Et(p,-1,1)),Math.abs(p)<.9999999?(this._x=Math.atan2(v,_),this._z=Math.atan2(c,s)):(this._x=0,this._z=Math.atan2(-a,l));break;case"YZX":this._z=Math.asin(Et(c,-1,1)),Math.abs(c)<.9999999?(this._x=Math.atan2(-d,l),this._y=Math.atan2(-p,s)):(this._x=0,this._y=Math.atan2(o,_));break;case"XZY":this._z=Math.asin(-Et(a,-1,1)),Math.abs(a)<.9999999?(this._x=Math.atan2(v,l),this._y=Math.atan2(o,s)):(this._x=Math.atan2(-d,_),this._y=0);break;default:dt("Euler: .setFromRotationMatrix() encountered an unknown order: "+t)}return this._order=t,n===!0&&this._onChangeCallback(),this}setFromQuaternion(e,t,n){return Jp.makeRotationFromQuaternion(e),this.setFromRotationMatrix(Jp,t,n)}setFromVector3(e,t=this._order){return this.set(e.x,e.y,e.z,t)}reorder(e){return Kp.setFromEuler(this),this.setFromQuaternion(Kp,e)}equals(e){return e._x===this._x&&e._y===this._y&&e._z===this._z&&e._order===this._order}fromArray(e){return this._x=e[0],this._y=e[1],this._z=e[2],e[3]!==void 0&&(this._order=e[3]),this._onChangeCallback(),this}toArray(e=[],t=0){return e[t]=this._x,e[t+1]=this._y,e[t+2]=this._z,e[t+3]=this._order,e}_onChange(e){return this._onChangeCallback=e,this}_onChangeCallback(){}*[Symbol.iterator](){yield this._x,yield this._y,yield this._z,yield this._order}};Kn.DEFAULT_ORDER="XYZ";var pa=class{constructor(){this.mask=1}set(e){this.mask=1<<e>>>0}enable(e){this.mask|=1<<e}enableAll(){this.mask=-1}toggle(e){this.mask^=1<<e}disable(e){this.mask&=~(1<<e)}disableAll(){this.mask=0}test(e){return(this.mask&e.mask)!==0}isEnabled(e){return!!(this.mask&1<<e)}},z0=0,$p=new L,qs=new sn,mr=new ct,Ml=new L,$a=new L,k0=new L,H0=new sn,Qp=new L(1,0,0),ef=new L(0,1,0),tf=new L(0,0,1),nf={type:"added"},G0={type:"removed"},Ys={type:"childadded",child:null},Wh={type:"childremoved",child:null},hn=class r extends qi{constructor(){super(),this.isObject3D=!0,Object.defineProperty(this,"id",{value:z0++}),this.uuid=bs(),this.name="",this.type="Object3D",this.parent=null,this.children=[],this.up=r.DEFAULT_UP.clone();let e=new L,t=new Kn,n=new sn,i=new L(1,1,1);t._onChange(function(){n.setFromEuler(t,!1)}),n._onChange(function(){t.setFromQuaternion(n,void 0,!1)}),Object.defineProperties(this,{position:{configurable:!0,enumerable:!0,value:e},rotation:{configurable:!0,enumerable:!0,value:t},quaternion:{configurable:!0,enumerable:!0,value:n},scale:{configurable:!0,enumerable:!0,value:i},modelViewMatrix:{value:new ct},normalMatrix:{value:new bt}}),this.matrix=new ct,this.matrixWorld=new ct,this.matrixAutoUpdate=r.DEFAULT_MATRIX_AUTO_UPDATE,this.matrixWorldAutoUpdate=r.DEFAULT_MATRIX_WORLD_AUTO_UPDATE,this.matrixWorldNeedsUpdate=!1,this.layers=new pa,this.visible=!0,this.castShadow=!1,this.receiveShadow=!1,this.frustumCulled=!0,this.renderOrder=0,this.animations=[],this.customDepthMaterial=void 0,this.customDistanceMaterial=void 0,this.static=!1,this.userData={},this.pivot=null}onBeforeShadow(){}onAfterShadow(){}onBeforeRender(){}onAfterRender(){}applyMatrix4(e){this.matrixAutoUpdate&&this.updateMatrix(),this.matrix.premultiply(e),this.matrix.decompose(this.position,this.quaternion,this.scale)}applyQuaternion(e){return this.quaternion.premultiply(e),this}setRotationFromAxisAngle(e,t){this.quaternion.setFromAxisAngle(e,t)}setRotationFromEuler(e){this.quaternion.setFromEuler(e,!0)}setRotationFromMatrix(e){this.quaternion.setFromRotationMatrix(e)}setRotationFromQuaternion(e){this.quaternion.copy(e)}rotateOnAxis(e,t){return qs.setFromAxisAngle(e,t),this.quaternion.multiply(qs),this}rotateOnWorldAxis(e,t){return qs.setFromAxisAngle(e,t),this.quaternion.premultiply(qs),this}rotateX(e){return this.rotateOnAxis(Qp,e)}rotateY(e){return this.rotateOnAxis(ef,e)}rotateZ(e){return this.rotateOnAxis(tf,e)}translateOnAxis(e,t){return $p.copy(e).applyQuaternion(this.quaternion),this.position.add($p.multiplyScalar(t)),this}translateX(e){return this.translateOnAxis(Qp,e)}translateY(e){return this.translateOnAxis(ef,e)}translateZ(e){return this.translateOnAxis(tf,e)}localToWorld(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(this.matrixWorld)}worldToLocal(e){return this.updateWorldMatrix(!0,!1),e.applyMatrix4(mr.copy(this.matrixWorld).invert())}lookAt(e,t,n){e.isVector3?Ml.copy(e):Ml.set(e,t,n);let i=this.parent;this.updateWorldMatrix(!0,!1),$a.setFromMatrixPosition(this.matrixWorld),this.isCamera||this.isLight?mr.lookAt($a,Ml,this.up):mr.lookAt(Ml,$a,this.up),this.quaternion.setFromRotationMatrix(mr),i&&(mr.extractRotation(i.matrixWorld),qs.setFromRotationMatrix(mr),this.quaternion.premultiply(qs.invert()))}add(e){if(arguments.length>1){for(let t=0;t<arguments.length;t++)this.add(arguments[t]);return this}return e===this?(gt("Object3D.add: object can't be added as a child of itself.",e),this):(e&&e.isObject3D?(e.removeFromParent(),e.parent=this,this.children.push(e),e.dispatchEvent(nf),Ys.child=e,this.dispatchEvent(Ys),Ys.child=null):gt("Object3D.add: object not an instance of THREE.Object3D.",e),this)}remove(e){if(arguments.length>1){for(let n=0;n<arguments.length;n++)this.remove(arguments[n]);return this}let t=this.children.indexOf(e);return t!==-1&&(e.parent=null,this.children.splice(t,1),e.dispatchEvent(G0),Wh.child=e,this.dispatchEvent(Wh),Wh.child=null),this}removeFromParent(){let e=this.parent;return e!==null&&e.remove(this),this}clear(){return this.remove(...this.children)}attach(e){return this.updateWorldMatrix(!0,!1),mr.copy(this.matrixWorld).invert(),e.parent!==null&&(e.parent.updateWorldMatrix(!0,!1),mr.multiply(e.parent.matrixWorld)),e.applyMatrix4(mr),e.removeFromParent(),e.parent=this,this.children.push(e),e.updateWorldMatrix(!1,!0),e.dispatchEvent(nf),Ys.child=e,this.dispatchEvent(Ys),Ys.child=null,this}getObjectById(e){return this.getObjectByProperty("id",e)}getObjectByName(e){return this.getObjectByProperty("name",e)}getObjectByProperty(e,t){if(this[e]===t)return this;for(let n=0,i=this.children.length;n<i;n++){let s=this.children[n].getObjectByProperty(e,t);if(s!==void 0)return s}}getObjectsByProperty(e,t,n=[]){this[e]===t&&n.push(this);let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].getObjectsByProperty(e,t,n);return n}getWorldPosition(e){return this.updateWorldMatrix(!0,!1),e.setFromMatrixPosition(this.matrixWorld)}getWorldQuaternion(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose($a,e,k0),e}getWorldScale(e){return this.updateWorldMatrix(!0,!1),this.matrixWorld.decompose($a,H0,e),e}getWorldDirection(e){this.updateWorldMatrix(!0,!1);let t=this.matrixWorld.elements;return e.set(t[8],t[9],t[10]).normalize()}raycast(){}traverse(e){e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverse(e)}traverseVisible(e){if(this.visible===!1)return;e(this);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].traverseVisible(e)}traverseAncestors(e){let t=this.parent;t!==null&&(e(t),t.traverseAncestors(e))}updateMatrix(){this.matrix.compose(this.position,this.quaternion,this.scale);let e=this.pivot;if(e!==null){let t=e.x,n=e.y,i=e.z,s=this.matrix.elements;s[12]+=t-s[0]*t-s[4]*n-s[8]*i,s[13]+=n-s[1]*t-s[5]*n-s[9]*i,s[14]+=i-s[2]*t-s[6]*n-s[10]*i}this.matrixWorldNeedsUpdate=!0}updateMatrixWorld(e){this.matrixAutoUpdate&&this.updateMatrix(),(this.matrixWorldNeedsUpdate||e)&&(this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),this.matrixWorldNeedsUpdate=!1,e=!0);let t=this.children;for(let n=0,i=t.length;n<i;n++)t[n].updateMatrixWorld(e)}updateWorldMatrix(e,t){let n=this.parent;if(e===!0&&n!==null&&n.updateWorldMatrix(!0,!1),this.matrixAutoUpdate&&this.updateMatrix(),this.matrixWorldAutoUpdate===!0&&(this.parent===null?this.matrixWorld.copy(this.matrix):this.matrixWorld.multiplyMatrices(this.parent.matrixWorld,this.matrix)),t===!0){let i=this.children;for(let s=0,a=i.length;s<a;s++)i[s].updateWorldMatrix(!1,!0)}}toJSON(e){let t=e===void 0||typeof e=="string",n={};t&&(e={geometries:{},materials:{},textures:{},images:{},shapes:{},skeletons:{},animations:{},nodes:{}},n.metadata={version:4.7,type:"Object",generator:"Object3D.toJSON"});let i={};function s(o,c){return o[c.uuid]===void 0&&(o[c.uuid]=c.toJSON(e)),c.uuid}if(i.uuid=this.uuid,i.type=this.type,this.name!==""&&(i.name=this.name),this.castShadow===!0&&(i.castShadow=!0),this.receiveShadow===!0&&(i.receiveShadow=!0),this.visible===!1&&(i.visible=!1),this.frustumCulled===!1&&(i.frustumCulled=!1),this.renderOrder!==0&&(i.renderOrder=this.renderOrder),this.static!==!1&&(i.static=this.static),Object.keys(this.userData).length>0&&(i.userData=this.userData),i.layers=this.layers.mask,i.matrix=this.matrix.toArray(),i.up=this.up.toArray(),this.pivot!==null&&(i.pivot=this.pivot.toArray()),this.matrixAutoUpdate===!1&&(i.matrixAutoUpdate=!1),this.morphTargetDictionary!==void 0&&(i.morphTargetDictionary=Object.assign({},this.morphTargetDictionary)),this.morphTargetInfluences!==void 0&&(i.morphTargetInfluences=this.morphTargetInfluences.slice()),this.isInstancedMesh&&(i.type="InstancedMesh",i.count=this.count,i.instanceMatrix=this.instanceMatrix.toJSON(),this.instanceColor!==null&&(i.instanceColor=this.instanceColor.toJSON())),this.isBatchedMesh&&(i.type="BatchedMesh",i.perObjectFrustumCulled=this.perObjectFrustumCulled,i.sortObjects=this.sortObjects,i.drawRanges=this._drawRanges,i.reservedRanges=this._reservedRanges,i.geometryInfo=this._geometryInfo.map(o=>({...o,boundingBox:o.boundingBox?o.boundingBox.toJSON():void 0,boundingSphere:o.boundingSphere?o.boundingSphere.toJSON():void 0})),i.instanceInfo=this._instanceInfo.map(o=>({...o})),i.availableInstanceIds=this._availableInstanceIds.slice(),i.availableGeometryIds=this._availableGeometryIds.slice(),i.nextIndexStart=this._nextIndexStart,i.nextVertexStart=this._nextVertexStart,i.geometryCount=this._geometryCount,i.maxInstanceCount=this._maxInstanceCount,i.maxVertexCount=this._maxVertexCount,i.maxIndexCount=this._maxIndexCount,i.geometryInitialized=this._geometryInitialized,i.matricesTexture=this._matricesTexture.toJSON(e),i.indirectTexture=this._indirectTexture.toJSON(e),this._colorsTexture!==null&&(i.colorsTexture=this._colorsTexture.toJSON(e)),this.boundingSphere!==null&&(i.boundingSphere=this.boundingSphere.toJSON()),this.boundingBox!==null&&(i.boundingBox=this.boundingBox.toJSON())),this.isScene)this.background&&(this.background.isColor?i.background=this.background.toJSON():this.background.isTexture&&(i.background=this.background.toJSON(e).uuid)),this.environment&&this.environment.isTexture&&this.environment.isRenderTargetTexture!==!0&&(i.environment=this.environment.toJSON(e).uuid);else if(this.isMesh||this.isLine||this.isPoints){i.geometry=s(e.geometries,this.geometry);let o=this.geometry.parameters;if(o!==void 0&&o.shapes!==void 0){let c=o.shapes;if(Array.isArray(c))for(let l=0,d=c.length;l<d;l++){let p=c[l];s(e.shapes,p)}else s(e.shapes,c)}}if(this.isSkinnedMesh&&(i.bindMode=this.bindMode,i.bindMatrix=this.bindMatrix.toArray(),this.skeleton!==void 0&&(s(e.skeletons,this.skeleton),i.skeleton=this.skeleton.uuid)),this.material!==void 0)if(Array.isArray(this.material)){let o=[];for(let c=0,l=this.material.length;c<l;c++)o.push(s(e.materials,this.material[c]));i.material=o}else i.material=s(e.materials,this.material);if(this.children.length>0){i.children=[];for(let o=0;o<this.children.length;o++)i.children.push(this.children[o].toJSON(e).object)}if(this.animations.length>0){i.animations=[];for(let o=0;o<this.animations.length;o++){let c=this.animations[o];i.animations.push(s(e.animations,c))}}if(t){let o=a(e.geometries),c=a(e.materials),l=a(e.textures),d=a(e.images),p=a(e.shapes),v=a(e.skeletons),_=a(e.animations),M=a(e.nodes);o.length>0&&(n.geometries=o),c.length>0&&(n.materials=c),l.length>0&&(n.textures=l),d.length>0&&(n.images=d),p.length>0&&(n.shapes=p),v.length>0&&(n.skeletons=v),_.length>0&&(n.animations=_),M.length>0&&(n.nodes=M)}return n.object=i,n;function a(o){let c=[];for(let l in o){let d=o[l];delete d.metadata,c.push(d)}return c}}clone(e){return new this.constructor().copy(this,e)}copy(e,t=!0){if(this.name=e.name,this.up.copy(e.up),this.position.copy(e.position),this.rotation.order=e.rotation.order,this.quaternion.copy(e.quaternion),this.scale.copy(e.scale),e.pivot!==null&&(this.pivot=e.pivot.clone()),this.matrix.copy(e.matrix),this.matrixWorld.copy(e.matrixWorld),this.matrixAutoUpdate=e.matrixAutoUpdate,this.matrixWorldAutoUpdate=e.matrixWorldAutoUpdate,this.matrixWorldNeedsUpdate=e.matrixWorldNeedsUpdate,this.layers.mask=e.layers.mask,this.visible=e.visible,this.castShadow=e.castShadow,this.receiveShadow=e.receiveShadow,this.frustumCulled=e.frustumCulled,this.renderOrder=e.renderOrder,this.static=e.static,this.animations=e.animations.slice(),this.userData=JSON.parse(JSON.stringify(e.userData)),t===!0)for(let n=0;n<e.children.length;n++){let i=e.children[n];this.add(i.clone())}return this}};hn.DEFAULT_UP=new L(0,1,0),hn.DEFAULT_MATRIX_AUTO_UPDATE=!0,hn.DEFAULT_MATRIX_WORLD_AUTO_UPDATE=!0;var cn=class extends hn{constructor(){super(),this.isGroup=!0,this.type="Group"}},V0={type:"move"},fa=class{constructor(){this._targetRay=null,this._grip=null,this._hand=null}getHandSpace(){return this._hand===null&&(this._hand=new cn,this._hand.matrixAutoUpdate=!1,this._hand.visible=!1,this._hand.joints={},this._hand.inputState={pinching:!1}),this._hand}getTargetRaySpace(){return this._targetRay===null&&(this._targetRay=new cn,this._targetRay.matrixAutoUpdate=!1,this._targetRay.visible=!1,this._targetRay.hasLinearVelocity=!1,this._targetRay.linearVelocity=new L,this._targetRay.hasAngularVelocity=!1,this._targetRay.angularVelocity=new L),this._targetRay}getGripSpace(){return this._grip===null&&(this._grip=new cn,this._grip.matrixAutoUpdate=!1,this._grip.visible=!1,this._grip.hasLinearVelocity=!1,this._grip.linearVelocity=new L,this._grip.hasAngularVelocity=!1,this._grip.angularVelocity=new L),this._grip}dispatchEvent(e){return this._targetRay!==null&&this._targetRay.dispatchEvent(e),this._grip!==null&&this._grip.dispatchEvent(e),this._hand!==null&&this._hand.dispatchEvent(e),this}connect(e){if(e&&e.hand){let t=this._hand;if(t)for(let n of e.hand.values())this._getHandJoint(t,n)}return this.dispatchEvent({type:"connected",data:e}),this}disconnect(e){return this.dispatchEvent({type:"disconnected",data:e}),this._targetRay!==null&&(this._targetRay.visible=!1),this._grip!==null&&(this._grip.visible=!1),this._hand!==null&&(this._hand.visible=!1),this}update(e,t,n){let i=null,s=null,a=null,o=this._targetRay,c=this._grip,l=this._hand;if(e&&t.session.visibilityState!=="visible-blurred"){if(l&&e.hand){a=!0;for(let x of e.hand.values()){let u=t.getJointPose(x,n),f=this._getHandJoint(l,x);u!==null&&(f.matrix.fromArray(u.transform.matrix),f.matrix.decompose(f.position,f.rotation,f.scale),f.matrixWorldNeedsUpdate=!0,f.jointRadius=u.radius),f.visible=u!==null}let d=l.joints["index-finger-tip"],p=l.joints["thumb-tip"],v=d.position.distanceTo(p.position),_=.02,M=.005;l.inputState.pinching&&v>_+M?(l.inputState.pinching=!1,this.dispatchEvent({type:"pinchend",handedness:e.handedness,target:this})):!l.inputState.pinching&&v<=_-M&&(l.inputState.pinching=!0,this.dispatchEvent({type:"pinchstart",handedness:e.handedness,target:this}))}else c!==null&&e.gripSpace&&(s=t.getPose(e.gripSpace,n),s!==null&&(c.matrix.fromArray(s.transform.matrix),c.matrix.decompose(c.position,c.rotation,c.scale),c.matrixWorldNeedsUpdate=!0,s.linearVelocity?(c.hasLinearVelocity=!0,c.linearVelocity.copy(s.linearVelocity)):c.hasLinearVelocity=!1,s.angularVelocity?(c.hasAngularVelocity=!0,c.angularVelocity.copy(s.angularVelocity)):c.hasAngularVelocity=!1));o!==null&&(i=t.getPose(e.targetRaySpace,n),i===null&&s!==null&&(i=s),i!==null&&(o.matrix.fromArray(i.transform.matrix),o.matrix.decompose(o.position,o.rotation,o.scale),o.matrixWorldNeedsUpdate=!0,i.linearVelocity?(o.hasLinearVelocity=!0,o.linearVelocity.copy(i.linearVelocity)):o.hasLinearVelocity=!1,i.angularVelocity?(o.hasAngularVelocity=!0,o.angularVelocity.copy(i.angularVelocity)):o.hasAngularVelocity=!1,this.dispatchEvent(V0)))}return o!==null&&(o.visible=i!==null),c!==null&&(c.visible=s!==null),l!==null&&(l.visible=a!==null),this}_getHandJoint(e,t){if(e.joints[t.jointName]===void 0){let n=new cn;n.matrixAutoUpdate=!1,n.visible=!1,e.joints[t.jointName]=n,e.add(n)}return e.joints[t.jointName]}},gm={aliceblue:15792383,antiquewhite:16444375,aqua:65535,aquamarine:8388564,azure:15794175,beige:16119260,bisque:16770244,black:0,blanchedalmond:16772045,blue:255,blueviolet:9055202,brown:10824234,burlywood:14596231,cadetblue:6266528,chartreuse:8388352,chocolate:13789470,coral:16744272,cornflowerblue:6591981,cornsilk:16775388,crimson:14423100,cyan:65535,darkblue:139,darkcyan:35723,darkgoldenrod:12092939,darkgray:11119017,darkgreen:25600,darkgrey:11119017,darkkhaki:12433259,darkmagenta:9109643,darkolivegreen:5597999,darkorange:16747520,darkorchid:10040012,darkred:9109504,darksalmon:15308410,darkseagreen:9419919,darkslateblue:4734347,darkslategray:3100495,darkslategrey:3100495,darkturquoise:52945,darkviolet:9699539,deeppink:16716947,deepskyblue:49151,dimgray:6908265,dimgrey:6908265,dodgerblue:2003199,firebrick:11674146,floralwhite:16775920,forestgreen:2263842,fuchsia:16711935,gainsboro:14474460,ghostwhite:16316671,gold:16766720,goldenrod:14329120,gray:8421504,green:32768,greenyellow:11403055,grey:8421504,honeydew:15794160,hotpink:16738740,indianred:13458524,indigo:4915330,ivory:16777200,khaki:15787660,lavender:15132410,lavenderblush:16773365,lawngreen:8190976,lemonchiffon:16775885,lightblue:11393254,lightcoral:15761536,lightcyan:14745599,lightgoldenrodyellow:16448210,lightgray:13882323,lightgreen:9498256,lightgrey:13882323,lightpink:16758465,lightsalmon:16752762,lightseagreen:2142890,lightskyblue:8900346,lightslategray:7833753,lightslategrey:7833753,lightsteelblue:11584734,lightyellow:16777184,lime:65280,limegreen:3329330,linen:16445670,magenta:16711935,maroon:8388608,mediumaquamarine:6737322,mediumblue:205,mediumorchid:12211667,mediumpurple:9662683,mediumseagreen:3978097,mediumslateblue:8087790,mediumspringgreen:64154,mediumturquoise:4772300,mediumvioletred:13047173,midnightblue:1644912,mintcream:16121850,mistyrose:16770273,moccasin:16770229,navajowhite:16768685,navy:128,oldlace:16643558,olive:8421376,olivedrab:7048739,orange:16753920,orangered:16729344,orchid:14315734,palegoldenrod:15657130,palegreen:10025880,paleturquoise:11529966,palevioletred:14381203,papayawhip:16773077,peachpuff:16767673,peru:13468991,pink:16761035,plum:14524637,powderblue:11591910,purple:8388736,rebeccapurple:6697881,red:16711680,rosybrown:12357519,royalblue:4286945,saddlebrown:9127187,salmon:16416882,sandybrown:16032864,seagreen:3050327,seashell:16774638,sienna:10506797,silver:12632256,skyblue:8900331,slateblue:6970061,slategray:7372944,slategrey:7372944,snow:16775930,springgreen:65407,steelblue:4620980,tan:13808780,teal:32896,thistle:14204888,tomato:16737095,turquoise:4251856,violet:15631086,wheat:16113331,white:16777215,whitesmoke:16119285,yellow:16776960,yellowgreen:10145074},Ur={h:0,s:0,l:0},bl={h:0,s:0,l:0};function jh(r,e,t){return t<0&&(t+=1),t>1&&(t-=1),t<1/6?r+6*(e-r)*t:t<.5?e:t<2/3?r+6*(e-r)*(2/3-t):r}var We=class{constructor(e,t,n){return this.isColor=!0,this.r=1,this.g=1,this.b=1,this.set(e,t,n)}set(e,t,n){if(t===void 0&&n===void 0){let i=e;i&&i.isColor?this.copy(i):typeof i=="number"?this.setHex(i):typeof i=="string"&&this.setStyle(i)}else this.setRGB(e,t,n);return this}setScalar(e){return this.r=e,this.g=e,this.b=e,this}setHex(e,t=mn){return e=Math.floor(e),this.r=(e>>16&255)/255,this.g=(e>>8&255)/255,this.b=(255&e)/255,Ft.colorSpaceToWorking(this,t),this}setRGB(e,t,n,i=Ft.workingColorSpace){return this.r=e,this.g=t,this.b=n,Ft.colorSpaceToWorking(this,i),this}setHSL(e,t,n,i=Ft.workingColorSpace){if(e=xu(e,1),t=Et(t,0,1),n=Et(n,0,1),t===0)this.r=this.g=this.b=n;else{let s=n<=.5?n*(1+t):n+t-n*t,a=2*n-s;this.r=jh(a,s,e+1/3),this.g=jh(a,s,e),this.b=jh(a,s,e-1/3)}return Ft.colorSpaceToWorking(this,i),this}setStyle(e,t=mn){function n(s){s!==void 0&&parseFloat(s)<1&&dt("Color: Alpha component of "+e+" will be ignored.")}let i;if(i=/^(\w+)\(([^\)]*)\)/.exec(e)){let s,a=i[1],o=i[2];switch(a){case"rgb":case"rgba":if(s=/^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(255,parseInt(s[1],10))/255,Math.min(255,parseInt(s[2],10))/255,Math.min(255,parseInt(s[3],10))/255,t);if(s=/^\s*(\d+)\%\s*,\s*(\d+)\%\s*,\s*(\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setRGB(Math.min(100,parseInt(s[1],10))/100,Math.min(100,parseInt(s[2],10))/100,Math.min(100,parseInt(s[3],10))/100,t);break;case"hsl":case"hsla":if(s=/^\s*(\d*\.?\d+)\s*,\s*(\d*\.?\d+)\%\s*,\s*(\d*\.?\d+)\%\s*(?:,\s*(\d*\.?\d+)\s*)?$/.exec(o))return n(s[4]),this.setHSL(parseFloat(s[1])/360,parseFloat(s[2])/100,parseFloat(s[3])/100,t);break;default:dt("Color: Unknown color model "+e)}}else if(i=/^\#([A-Fa-f\d]+)$/.exec(e)){let s=i[1],a=s.length;if(a===3)return this.setRGB(parseInt(s.charAt(0),16)/15,parseInt(s.charAt(1),16)/15,parseInt(s.charAt(2),16)/15,t);if(a===6)return this.setHex(parseInt(s,16),t);dt("Color: Invalid hex color "+e)}else if(e&&e.length>0)return this.setColorName(e,t);return this}setColorName(e,t=mn){let n=gm[e.toLowerCase()];return n!==void 0?this.setHex(n,t):dt("Color: Unknown color "+e),this}clone(){return new this.constructor(this.r,this.g,this.b)}copy(e){return this.r=e.r,this.g=e.g,this.b=e.b,this}copySRGBToLinear(e){return this.r=Mr(e.r),this.g=Mr(e.g),this.b=Mr(e.b),this}copyLinearToSRGB(e){return this.r=aa(e.r),this.g=aa(e.g),this.b=aa(e.b),this}convertSRGBToLinear(){return this.copySRGBToLinear(this),this}convertLinearToSRGB(){return this.copyLinearToSRGB(this),this}getHex(e=mn){return Ft.workingToColorSpace(On.copy(this),e),65536*Math.round(Et(255*On.r,0,255))+256*Math.round(Et(255*On.g,0,255))+Math.round(Et(255*On.b,0,255))}getHexString(e=mn){return("000000"+this.getHex(e).toString(16)).slice(-6)}getHSL(e,t=Ft.workingColorSpace){Ft.workingToColorSpace(On.copy(this),t);let n=On.r,i=On.g,s=On.b,a=Math.max(n,i,s),o=Math.min(n,i,s),c,l,d=(o+a)/2;if(o===a)c=0,l=0;else{let p=a-o;switch(l=d<=.5?p/(a+o):p/(2-a-o),a){case n:c=(i-s)/p+(i<s?6:0);break;case i:c=(s-n)/p+2;break;case s:c=(n-i)/p+4}c/=6}return e.h=c,e.s=l,e.l=d,e}getRGB(e,t=Ft.workingColorSpace){return Ft.workingToColorSpace(On.copy(this),t),e.r=On.r,e.g=On.g,e.b=On.b,e}getStyle(e=mn){Ft.workingToColorSpace(On.copy(this),e);let t=On.r,n=On.g,i=On.b;return e!==mn?`color(${e} ${t.toFixed(3)} ${n.toFixed(3)} ${i.toFixed(3)})`:`rgb(${Math.round(255*t)},${Math.round(255*n)},${Math.round(255*i)})`}offsetHSL(e,t,n){return this.getHSL(Ur),this.setHSL(Ur.h+e,Ur.s+t,Ur.l+n)}add(e){return this.r+=e.r,this.g+=e.g,this.b+=e.b,this}addColors(e,t){return this.r=e.r+t.r,this.g=e.g+t.g,this.b=e.b+t.b,this}addScalar(e){return this.r+=e,this.g+=e,this.b+=e,this}sub(e){return this.r=Math.max(0,this.r-e.r),this.g=Math.max(0,this.g-e.g),this.b=Math.max(0,this.b-e.b),this}multiply(e){return this.r*=e.r,this.g*=e.g,this.b*=e.b,this}multiplyScalar(e){return this.r*=e,this.g*=e,this.b*=e,this}lerp(e,t){return this.r+=(e.r-this.r)*t,this.g+=(e.g-this.g)*t,this.b+=(e.b-this.b)*t,this}lerpColors(e,t,n){return this.r=e.r+(t.r-e.r)*n,this.g=e.g+(t.g-e.g)*n,this.b=e.b+(t.b-e.b)*n,this}lerpHSL(e,t){this.getHSL(Ur),e.getHSL(bl);let n=ao(Ur.h,bl.h,t),i=ao(Ur.s,bl.s,t),s=ao(Ur.l,bl.l,t);return this.setHSL(n,i,s),this}setFromVector3(e){return this.r=e.x,this.g=e.y,this.b=e.z,this}applyMatrix3(e){let t=this.r,n=this.g,i=this.b,s=e.elements;return this.r=s[0]*t+s[3]*n+s[6]*i,this.g=s[1]*t+s[4]*n+s[7]*i,this.b=s[2]*t+s[5]*n+s[8]*i,this}equals(e){return e.r===this.r&&e.g===this.g&&e.b===this.b}fromArray(e,t=0){return this.r=e[t],this.g=e[t+1],this.b=e[t+2],this}toArray(e=[],t=0){return e[t]=this.r,e[t+1]=this.g,e[t+2]=this.b,e}fromBufferAttribute(e,t){return this.r=e.getX(t),this.g=e.getY(t),this.b=e.getZ(t),this}toJSON(){return this.getHex()}*[Symbol.iterator](){yield this.r,yield this.g,yield this.b}},On=new We;We.NAMES=gm;var fo=class r{constructor(e,t=1,n=1e3){this.isFog=!0,this.name="",this.color=new We(e),this.near=t,this.far=n}clone(){return new r(this.color,this.near,this.far)}toJSON(){return{type:"Fog",name:this.name,color:this.color.getHex(),near:this.near,far:this.far}}},mo=class extends hn{constructor(){super(),this.isScene=!0,this.type="Scene",this.background=null,this.environment=null,this.fog=null,this.backgroundBlurriness=0,this.backgroundIntensity=1,this.backgroundRotation=new Kn,this.environmentIntensity=1,this.environmentRotation=new Kn,this.overrideMaterial=null,typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}copy(e,t){return super.copy(e,t),e.background!==null&&(this.background=e.background.clone()),e.environment!==null&&(this.environment=e.environment.clone()),e.fog!==null&&(this.fog=e.fog.clone()),this.backgroundBlurriness=e.backgroundBlurriness,this.backgroundIntensity=e.backgroundIntensity,this.backgroundRotation.copy(e.backgroundRotation),this.environmentIntensity=e.environmentIntensity,this.environmentRotation.copy(e.environmentRotation),e.overrideMaterial!==null&&(this.overrideMaterial=e.overrideMaterial.clone()),this.matrixAutoUpdate=e.matrixAutoUpdate,this}toJSON(e){let t=super.toJSON(e);return this.fog!==null&&(t.object.fog=this.fog.toJSON()),this.backgroundBlurriness>0&&(t.object.backgroundBlurriness=this.backgroundBlurriness),this.backgroundIntensity!==1&&(t.object.backgroundIntensity=this.backgroundIntensity),t.object.backgroundRotation=this.backgroundRotation.toArray(),this.environmentIntensity!==1&&(t.object.environmentIntensity=this.environmentIntensity),t.object.environmentRotation=this.environmentRotation.toArray(),t}},Pi=new L,gr=new L,Xh=new L,vr=new L,Zs=new L,Js=new L,rf=new L,qh=new L,Yh=new L,Zh=new L,Jh=new Qt,Kh=new Qt,$h=new Qt,yr=class r{constructor(e=new L,t=new L,n=new L){this.a=e,this.b=t,this.c=n}static getNormal(e,t,n,i){i.subVectors(n,t),Pi.subVectors(e,t),i.cross(Pi);let s=i.lengthSq();return s>0?i.multiplyScalar(1/Math.sqrt(s)):i.set(0,0,0)}static getBarycoord(e,t,n,i,s){Pi.subVectors(i,t),gr.subVectors(n,t),Xh.subVectors(e,t);let a=Pi.dot(Pi),o=Pi.dot(gr),c=Pi.dot(Xh),l=gr.dot(gr),d=gr.dot(Xh),p=a*l-o*o;if(p===0)return s.set(0,0,0),null;let v=1/p,_=(l*c-o*d)*v,M=(a*d-o*c)*v;return s.set(1-_-M,M,_)}static containsPoint(e,t,n,i){return this.getBarycoord(e,t,n,i,vr)!==null&&vr.x>=0&&vr.y>=0&&vr.x+vr.y<=1}static getInterpolation(e,t,n,i,s,a,o,c){return this.getBarycoord(e,t,n,i,vr)===null?(c.x=0,c.y=0,"z"in c&&(c.z=0),"w"in c&&(c.w=0),null):(c.setScalar(0),c.addScaledVector(s,vr.x),c.addScaledVector(a,vr.y),c.addScaledVector(o,vr.z),c)}static getInterpolatedAttribute(e,t,n,i,s,a){return Jh.setScalar(0),Kh.setScalar(0),$h.setScalar(0),Jh.fromBufferAttribute(e,t),Kh.fromBufferAttribute(e,n),$h.fromBufferAttribute(e,i),a.setScalar(0),a.addScaledVector(Jh,s.x),a.addScaledVector(Kh,s.y),a.addScaledVector($h,s.z),a}static isFrontFacing(e,t,n,i){return Pi.subVectors(n,t),gr.subVectors(e,t),Pi.cross(gr).dot(i)<0}set(e,t,n){return this.a.copy(e),this.b.copy(t),this.c.copy(n),this}setFromPointsAndIndices(e,t,n,i){return this.a.copy(e[t]),this.b.copy(e[n]),this.c.copy(e[i]),this}setFromAttributeAndIndices(e,t,n,i){return this.a.fromBufferAttribute(e,t),this.b.fromBufferAttribute(e,n),this.c.fromBufferAttribute(e,i),this}clone(){return new this.constructor().copy(this)}copy(e){return this.a.copy(e.a),this.b.copy(e.b),this.c.copy(e.c),this}getArea(){return Pi.subVectors(this.c,this.b),gr.subVectors(this.a,this.b),.5*Pi.cross(gr).length()}getMidpoint(e){return e.addVectors(this.a,this.b).add(this.c).multiplyScalar(1/3)}getNormal(e){return r.getNormal(this.a,this.b,this.c,e)}getPlane(e){return e.setFromCoplanarPoints(this.a,this.b,this.c)}getBarycoord(e,t){return r.getBarycoord(e,this.a,this.b,this.c,t)}getInterpolation(e,t,n,i,s){return r.getInterpolation(e,this.a,this.b,this.c,t,n,i,s)}containsPoint(e){return r.containsPoint(e,this.a,this.b,this.c)}isFrontFacing(e){return r.isFrontFacing(this.a,this.b,this.c,e)}intersectsBox(e){return e.intersectsTriangle(this)}closestPointToPoint(e,t){let n=this.a,i=this.b,s=this.c,a,o;Zs.subVectors(i,n),Js.subVectors(s,n),qh.subVectors(e,n);let c=Zs.dot(qh),l=Js.dot(qh);if(c<=0&&l<=0)return t.copy(n);Yh.subVectors(e,i);let d=Zs.dot(Yh),p=Js.dot(Yh);if(d>=0&&p<=d)return t.copy(i);let v=c*p-d*l;if(v<=0&&c>=0&&d<=0)return a=c/(c-d),t.copy(n).addScaledVector(Zs,a);Zh.subVectors(e,s);let _=Zs.dot(Zh),M=Js.dot(Zh);if(M>=0&&_<=M)return t.copy(s);let x=_*l-c*M;if(x<=0&&l>=0&&M<=0)return o=l/(l-M),t.copy(n).addScaledVector(Js,o);let u=d*M-_*p;if(u<=0&&p-d>=0&&_-M>=0)return rf.subVectors(s,i),o=(p-d)/(p-d+(_-M)),t.copy(i).addScaledVector(rf,o);let f=1/(u+x+v);return a=x*f,o=v*f,t.copy(n).addScaledVector(Zs,a).addScaledVector(Js,o)}equals(e){return e.a.equals(this.a)&&e.b.equals(this.b)&&e.c.equals(this.c)}},Rn=class{constructor(e=new L(1/0,1/0,1/0),t=new L(-1/0,-1/0,-1/0)){this.isBox3=!0,this.min=e,this.max=t}set(e,t){return this.min.copy(e),this.max.copy(t),this}setFromArray(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t+=3)this.expandByPoint(Ii.fromArray(e,t));return this}setFromBufferAttribute(e){this.makeEmpty();for(let t=0,n=e.count;t<n;t++)this.expandByPoint(Ii.fromBufferAttribute(e,t));return this}setFromPoints(e){this.makeEmpty();for(let t=0,n=e.length;t<n;t++)this.expandByPoint(e[t]);return this}setFromCenterAndSize(e,t){let n=Ii.copy(t).multiplyScalar(.5);return this.min.copy(e).sub(n),this.max.copy(e).add(n),this}setFromObject(e,t=!1){return this.makeEmpty(),this.expandByObject(e,t)}clone(){return new this.constructor().copy(this)}copy(e){return this.min.copy(e.min),this.max.copy(e.max),this}makeEmpty(){return this.min.x=this.min.y=this.min.z=1/0,this.max.x=this.max.y=this.max.z=-1/0,this}isEmpty(){return this.max.x<this.min.x||this.max.y<this.min.y||this.max.z<this.min.z}getCenter(e){return this.isEmpty()?e.set(0,0,0):e.addVectors(this.min,this.max).multiplyScalar(.5)}getSize(e){return this.isEmpty()?e.set(0,0,0):e.subVectors(this.max,this.min)}expandByPoint(e){return this.min.min(e),this.max.max(e),this}expandByVector(e){return this.min.sub(e),this.max.add(e),this}expandByScalar(e){return this.min.addScalar(-e),this.max.addScalar(e),this}expandByObject(e,t=!1){e.updateWorldMatrix(!1,!1);let n=e.geometry;if(n!==void 0){let s=n.getAttribute("position");if(t===!0&&s!==void 0&&e.isInstancedMesh!==!0)for(let a=0,o=s.count;a<o;a++)e.isMesh===!0?e.getVertexPosition(a,Ii):Ii.fromBufferAttribute(s,a),Ii.applyMatrix4(e.matrixWorld),this.expandByPoint(Ii);else e.boundingBox!==void 0?(e.boundingBox===null&&e.computeBoundingBox(),Sl.copy(e.boundingBox)):(n.boundingBox===null&&n.computeBoundingBox(),Sl.copy(n.boundingBox)),Sl.applyMatrix4(e.matrixWorld),this.union(Sl)}let i=e.children;for(let s=0,a=i.length;s<a;s++)this.expandByObject(i[s],t);return this}containsPoint(e){return e.x>=this.min.x&&e.x<=this.max.x&&e.y>=this.min.y&&e.y<=this.max.y&&e.z>=this.min.z&&e.z<=this.max.z}containsBox(e){return this.min.x<=e.min.x&&e.max.x<=this.max.x&&this.min.y<=e.min.y&&e.max.y<=this.max.y&&this.min.z<=e.min.z&&e.max.z<=this.max.z}getParameter(e,t){return t.set((e.x-this.min.x)/(this.max.x-this.min.x),(e.y-this.min.y)/(this.max.y-this.min.y),(e.z-this.min.z)/(this.max.z-this.min.z))}intersectsBox(e){return e.max.x>=this.min.x&&e.min.x<=this.max.x&&e.max.y>=this.min.y&&e.min.y<=this.max.y&&e.max.z>=this.min.z&&e.min.z<=this.max.z}intersectsSphere(e){return this.clampPoint(e.center,Ii),Ii.distanceToSquared(e.center)<=e.radius*e.radius}intersectsPlane(e){let t,n;return e.normal.x>0?(t=e.normal.x*this.min.x,n=e.normal.x*this.max.x):(t=e.normal.x*this.max.x,n=e.normal.x*this.min.x),e.normal.y>0?(t+=e.normal.y*this.min.y,n+=e.normal.y*this.max.y):(t+=e.normal.y*this.max.y,n+=e.normal.y*this.min.y),e.normal.z>0?(t+=e.normal.z*this.min.z,n+=e.normal.z*this.max.z):(t+=e.normal.z*this.max.z,n+=e.normal.z*this.min.z),t<=-e.constant&&n>=-e.constant}intersectsTriangle(e){if(this.isEmpty())return!1;this.getCenter(Qa),El.subVectors(this.max,Qa),Ks.subVectors(e.a,Qa),$s.subVectors(e.b,Qa),Qs.subVectors(e.c,Qa),Nr.subVectors($s,Ks),Or.subVectors(Qs,$s),is.subVectors(Ks,Qs);let t=[0,-Nr.z,Nr.y,0,-Or.z,Or.y,0,-is.z,is.y,Nr.z,0,-Nr.x,Or.z,0,-Or.x,is.z,0,-is.x,-Nr.y,Nr.x,0,-Or.y,Or.x,0,-is.y,is.x,0];return!!Qh(t,Ks,$s,Qs,El)&&(t=[1,0,0,0,1,0,0,0,1],!!Qh(t,Ks,$s,Qs,El)&&(Tl.crossVectors(Nr,Or),t=[Tl.x,Tl.y,Tl.z],Qh(t,Ks,$s,Qs,El)))}clampPoint(e,t){return t.copy(e).clamp(this.min,this.max)}distanceToPoint(e){return this.clampPoint(e,Ii).distanceTo(e)}getBoundingSphere(e){return this.isEmpty()?e.makeEmpty():(this.getCenter(e.center),e.radius=.5*this.getSize(Ii).length()),e}intersect(e){return this.min.max(e.min),this.max.min(e.max),this.isEmpty()&&this.makeEmpty(),this}union(e){return this.min.min(e.min),this.max.max(e.max),this}applyMatrix4(e){return this.isEmpty()||(_r[0].set(this.min.x,this.min.y,this.min.z).applyMatrix4(e),_r[1].set(this.min.x,this.min.y,this.max.z).applyMatrix4(e),_r[2].set(this.min.x,this.max.y,this.min.z).applyMatrix4(e),_r[3].set(this.min.x,this.max.y,this.max.z).applyMatrix4(e),_r[4].set(this.max.x,this.min.y,this.min.z).applyMatrix4(e),_r[5].set(this.max.x,this.min.y,this.max.z).applyMatrix4(e),_r[6].set(this.max.x,this.max.y,this.min.z).applyMatrix4(e),_r[7].set(this.max.x,this.max.y,this.max.z).applyMatrix4(e),this.setFromPoints(_r)),this}translate(e){return this.min.add(e),this.max.add(e),this}equals(e){return e.min.equals(this.min)&&e.max.equals(this.max)}toJSON(){return{min:this.min.toArray(),max:this.max.toArray()}}fromJSON(e){return this.min.fromArray(e.min),this.max.fromArray(e.max),this}},_r=[new L,new L,new L,new L,new L,new L,new L,new L],Ii=new L,Sl=new Rn,Ks=new L,$s=new L,Qs=new L,Nr=new L,Or=new L,is=new L,Qa=new L,El=new L,Tl=new L,rs=new L;function Qh(r,e,t,n,i){for(let s=0,a=r.length-3;s<=a;s+=3){rs.fromArray(r,s);let o=i.x*Math.abs(rs.x)+i.y*Math.abs(rs.y)+i.z*Math.abs(rs.z),c=e.dot(rs),l=t.dot(rs),d=n.dot(rs);if(Math.max(-Math.max(c,l,d),Math.min(c,l,d))>o)return!1}return!0}var fv=W0();function W0(){let r=new ArrayBuffer(4),e=new Float32Array(r),t=new Uint32Array(r),n=new Uint32Array(512),i=new Uint32Array(512);for(let c=0;c<256;++c){let l=c-127;l<-27?(n[c]=0,n[256|c]=32768,i[c]=24,i[256|c]=24):l<-14?(n[c]=1024>>-l-14,n[256|c]=1024>>-l-14|32768,i[c]=-l-1,i[256|c]=-l-1):l<=15?(n[c]=l+15<<10,n[256|c]=l+15<<10|32768,i[c]=13,i[256|c]=13):l<128?(n[c]=31744,n[256|c]=64512,i[c]=24,i[256|c]=24):(n[c]=31744,n[256|c]=64512,i[c]=13,i[256|c]=13)}let s=new Uint32Array(2048),a=new Uint32Array(64),o=new Uint32Array(64);for(let c=1;c<1024;++c){let l=c<<13,d=0;for(;!(8388608&l);)l<<=1,d-=8388608;l&=-8388609,d+=947912704,s[c]=l|d}for(let c=1024;c<2048;++c)s[c]=939524096+(c-1024<<13);for(let c=1;c<31;++c)a[c]=c<<23;a[31]=1199570944,a[32]=2147483648;for(let c=33;c<63;++c)a[c]=2147483648+(c-32<<23);a[63]=3347054592;for(let c=1;c<64;++c)c!==32&&(o[c]=1024);return{floatView:e,uint32View:t,baseTable:n,shiftTable:i,mantissaTable:s,exponentTable:a,offsetTable:o}}var fn=new L,wl=new Ue,j0=0,An=class{constructor(e,t,n=!1){if(Array.isArray(e))throw new TypeError("THREE.BufferAttribute: array should be a Typed Array.");this.isBufferAttribute=!0,Object.defineProperty(this,"id",{value:j0++}),this.name="",this.array=e,this.itemSize=t,this.count=e!==void 0?e.length/t:0,this.normalized=n,this.usage=_u,this.updateRanges=[],this.gpuType=Ei,this.version=0}onUploadCallback(){}set needsUpdate(e){e===!0&&this.version++}setUsage(e){return this.usage=e,this}addUpdateRange(e,t){this.updateRanges.push({start:e,count:t})}clearUpdateRanges(){this.updateRanges.length=0}copy(e){return this.name=e.name,this.array=new e.array.constructor(e.array),this.itemSize=e.itemSize,this.count=e.count,this.normalized=e.normalized,this.usage=e.usage,this.gpuType=e.gpuType,this}copyAt(e,t,n){e*=this.itemSize,n*=t.itemSize;for(let i=0,s=this.itemSize;i<s;i++)this.array[e+i]=t.array[n+i];return this}copyArray(e){return this.array.set(e),this}applyMatrix3(e){if(this.itemSize===2)for(let t=0,n=this.count;t<n;t++)wl.fromBufferAttribute(this,t),wl.applyMatrix3(e),this.setXY(t,wl.x,wl.y);else if(this.itemSize===3)for(let t=0,n=this.count;t<n;t++)fn.fromBufferAttribute(this,t),fn.applyMatrix3(e),this.setXYZ(t,fn.x,fn.y,fn.z);return this}applyMatrix4(e){for(let t=0,n=this.count;t<n;t++)fn.fromBufferAttribute(this,t),fn.applyMatrix4(e),this.setXYZ(t,fn.x,fn.y,fn.z);return this}applyNormalMatrix(e){for(let t=0,n=this.count;t<n;t++)fn.fromBufferAttribute(this,t),fn.applyNormalMatrix(e),this.setXYZ(t,fn.x,fn.y,fn.z);return this}transformDirection(e){for(let t=0,n=this.count;t<n;t++)fn.fromBufferAttribute(this,t),fn.transformDirection(e),this.setXYZ(t,fn.x,fn.y,fn.z);return this}set(e,t=0){return this.array.set(e,t),this}getComponent(e,t){let n=this.array[e*this.itemSize+t];return this.normalized&&(n=ra(n,this.array)),n}setComponent(e,t,n){return this.normalized&&(n=jn(n,this.array)),this.array[e*this.itemSize+t]=n,this}getX(e){let t=this.array[e*this.itemSize];return this.normalized&&(t=ra(t,this.array)),t}setX(e,t){return this.normalized&&(t=jn(t,this.array)),this.array[e*this.itemSize]=t,this}getY(e){let t=this.array[e*this.itemSize+1];return this.normalized&&(t=ra(t,this.array)),t}setY(e,t){return this.normalized&&(t=jn(t,this.array)),this.array[e*this.itemSize+1]=t,this}getZ(e){let t=this.array[e*this.itemSize+2];return this.normalized&&(t=ra(t,this.array)),t}setZ(e,t){return this.normalized&&(t=jn(t,this.array)),this.array[e*this.itemSize+2]=t,this}getW(e){let t=this.array[e*this.itemSize+3];return this.normalized&&(t=ra(t,this.array)),t}setW(e,t){return this.normalized&&(t=jn(t,this.array)),this.array[e*this.itemSize+3]=t,this}setXY(e,t,n){return e*=this.itemSize,this.normalized&&(t=jn(t,this.array),n=jn(n,this.array)),this.array[e+0]=t,this.array[e+1]=n,this}setXYZ(e,t,n,i){return e*=this.itemSize,this.normalized&&(t=jn(t,this.array),n=jn(n,this.array),i=jn(i,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this}setXYZW(e,t,n,i,s){return e*=this.itemSize,this.normalized&&(t=jn(t,this.array),n=jn(n,this.array),i=jn(i,this.array),s=jn(s,this.array)),this.array[e+0]=t,this.array[e+1]=n,this.array[e+2]=i,this.array[e+3]=s,this}onUpload(e){return this.onUploadCallback=e,this}clone(){return new this.constructor(this.array,this.itemSize).copy(this)}toJSON(){let e={itemSize:this.itemSize,type:this.array.constructor.name,array:Array.from(this.array),normalized:this.normalized};return this.name!==""&&(e.name=this.name),this.usage!==_u&&(e.usage=this.usage),e}};var go=class extends An{constructor(e,t,n){super(new Uint16Array(e),t,n)}};var vo=class extends An{constructor(e,t,n){super(new Uint32Array(e),t,n)}};var nt=class extends An{constructor(e,t,n){super(new Float32Array(e),t,n)}},X0=new Rn,eo=new L,eu=new L,Si=class{constructor(e=new L,t=-1){this.isSphere=!0,this.center=e,this.radius=t}set(e,t){return this.center.copy(e),this.radius=t,this}setFromPoints(e,t){let n=this.center;t!==void 0?n.copy(t):X0.setFromPoints(e).getCenter(n);let i=0;for(let s=0,a=e.length;s<a;s++)i=Math.max(i,n.distanceToSquared(e[s]));return this.radius=Math.sqrt(i),this}copy(e){return this.center.copy(e.center),this.radius=e.radius,this}isEmpty(){return this.radius<0}makeEmpty(){return this.center.set(0,0,0),this.radius=-1,this}containsPoint(e){return e.distanceToSquared(this.center)<=this.radius*this.radius}distanceToPoint(e){return e.distanceTo(this.center)-this.radius}intersectsSphere(e){let t=this.radius+e.radius;return e.center.distanceToSquared(this.center)<=t*t}intersectsBox(e){return e.intersectsSphere(this)}intersectsPlane(e){return Math.abs(e.distanceToPoint(this.center))<=this.radius}clampPoint(e,t){let n=this.center.distanceToSquared(e);return t.copy(e),n>this.radius*this.radius&&(t.sub(this.center).normalize(),t.multiplyScalar(this.radius).add(this.center)),t}getBoundingBox(e){return this.isEmpty()?(e.makeEmpty(),e):(e.set(this.center,this.center),e.expandByScalar(this.radius),e)}applyMatrix4(e){return this.center.applyMatrix4(e),this.radius=this.radius*e.getMaxScaleOnAxis(),this}translate(e){return this.center.add(e),this}expandByPoint(e){if(this.isEmpty())return this.center.copy(e),this.radius=0,this;eo.subVectors(e,this.center);let t=eo.lengthSq();if(t>this.radius*this.radius){let n=Math.sqrt(t),i=.5*(n-this.radius);this.center.addScaledVector(eo,i/n),this.radius+=i}return this}union(e){return e.isEmpty()?this:this.isEmpty()?(this.copy(e),this):(this.center.equals(e.center)===!0?this.radius=Math.max(this.radius,e.radius):(eu.subVectors(e.center,this.center).setLength(e.radius),this.expandByPoint(eo.copy(e.center).add(eu)),this.expandByPoint(eo.copy(e.center).sub(eu))),this)}equals(e){return e.center.equals(this.center)&&e.radius===this.radius}clone(){return new this.constructor().copy(this)}toJSON(){return{radius:this.radius,center:this.center.toArray()}}fromJSON(e){return this.radius=e.radius,this.center.fromArray(e.center),this}},q0=0,Mi=new ct,tu=new hn,ea=new L,oi=new Rn,to=new Rn,Sn=new L,Lt=class r extends qi{constructor(){super(),this.isBufferGeometry=!0,Object.defineProperty(this,"id",{value:q0++}),this.uuid=bs(),this.name="",this.type="BufferGeometry",this.index=null,this.indirect=null,this.indirectOffset=0,this.attributes={},this.morphAttributes={},this.morphTargetsRelative=!1,this.groups=[],this.boundingBox=null,this.boundingSphere=null,this.drawRange={start:0,count:1/0},this.userData={}}getIndex(){return this.index}setIndex(e){return Array.isArray(e)?this.index=new(function(t){for(let n=t.length-1;n>=0;--n)if(t[n]>=65535)return!0;return!1}(e)?vo:go)(e,1):this.index=e,this}setIndirect(e,t=0){return this.indirect=e,this.indirectOffset=t,this}getIndirect(){return this.indirect}getAttribute(e){return this.attributes[e]}setAttribute(e,t){return this.attributes[e]=t,this}deleteAttribute(e){return delete this.attributes[e],this}hasAttribute(e){return this.attributes[e]!==void 0}addGroup(e,t,n=0){this.groups.push({start:e,count:t,materialIndex:n})}clearGroups(){this.groups=[]}setDrawRange(e,t){this.drawRange.start=e,this.drawRange.count=t}applyMatrix4(e){let t=this.attributes.position;t!==void 0&&(t.applyMatrix4(e),t.needsUpdate=!0);let n=this.attributes.normal;if(n!==void 0){let s=new bt().getNormalMatrix(e);n.applyNormalMatrix(s),n.needsUpdate=!0}let i=this.attributes.tangent;return i!==void 0&&(i.transformDirection(e),i.needsUpdate=!0),this.boundingBox!==null&&this.computeBoundingBox(),this.boundingSphere!==null&&this.computeBoundingSphere(),this}applyQuaternion(e){return Mi.makeRotationFromQuaternion(e),this.applyMatrix4(Mi),this}rotateX(e){return Mi.makeRotationX(e),this.applyMatrix4(Mi),this}rotateY(e){return Mi.makeRotationY(e),this.applyMatrix4(Mi),this}rotateZ(e){return Mi.makeRotationZ(e),this.applyMatrix4(Mi),this}translate(e,t,n){return Mi.makeTranslation(e,t,n),this.applyMatrix4(Mi),this}scale(e,t,n){return Mi.makeScale(e,t,n),this.applyMatrix4(Mi),this}lookAt(e){return tu.lookAt(e),tu.updateMatrix(),this.applyMatrix4(tu.matrix),this}center(){return this.computeBoundingBox(),this.boundingBox.getCenter(ea).negate(),this.translate(ea.x,ea.y,ea.z),this}setFromPoints(e){let t=this.getAttribute("position");if(t===void 0){let n=[];for(let i=0,s=e.length;i<s;i++){let a=e[i];n.push(a.x,a.y,a.z||0)}this.setAttribute("position",new nt(n,3))}else{let n=Math.min(e.length,t.count);for(let i=0;i<n;i++){let s=e[i];t.setXYZ(i,s.x,s.y,s.z||0)}e.length>t.count&&dt("BufferGeometry: Buffer size too small for points data. Use .dispose() and create a new geometry."),t.needsUpdate=!0}return this}computeBoundingBox(){this.boundingBox===null&&(this.boundingBox=new Rn);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return gt("BufferGeometry.computeBoundingBox(): GLBufferAttribute requires a manual bounding box.",this),void this.boundingBox.set(new L(-1/0,-1/0,-1/0),new L(1/0,1/0,1/0));if(e!==void 0){if(this.boundingBox.setFromBufferAttribute(e),t)for(let n=0,i=t.length;n<i;n++){let s=t[n];oi.setFromBufferAttribute(s),this.morphTargetsRelative?(Sn.addVectors(this.boundingBox.min,oi.min),this.boundingBox.expandByPoint(Sn),Sn.addVectors(this.boundingBox.max,oi.max),this.boundingBox.expandByPoint(Sn)):(this.boundingBox.expandByPoint(oi.min),this.boundingBox.expandByPoint(oi.max))}}else this.boundingBox.makeEmpty();(isNaN(this.boundingBox.min.x)||isNaN(this.boundingBox.min.y)||isNaN(this.boundingBox.min.z))&&gt('BufferGeometry.computeBoundingBox(): Computed min/max have NaN values. The "position" attribute is likely to have NaN values.',this)}computeBoundingSphere(){this.boundingSphere===null&&(this.boundingSphere=new Si);let e=this.attributes.position,t=this.morphAttributes.position;if(e&&e.isGLBufferAttribute)return gt("BufferGeometry.computeBoundingSphere(): GLBufferAttribute requires a manual bounding sphere.",this),void this.boundingSphere.set(new L,1/0);if(e){let n=this.boundingSphere.center;if(oi.setFromBufferAttribute(e),t)for(let s=0,a=t.length;s<a;s++){let o=t[s];to.setFromBufferAttribute(o),this.morphTargetsRelative?(Sn.addVectors(oi.min,to.min),oi.expandByPoint(Sn),Sn.addVectors(oi.max,to.max),oi.expandByPoint(Sn)):(oi.expandByPoint(to.min),oi.expandByPoint(to.max))}oi.getCenter(n);let i=0;for(let s=0,a=e.count;s<a;s++)Sn.fromBufferAttribute(e,s),i=Math.max(i,n.distanceToSquared(Sn));if(t)for(let s=0,a=t.length;s<a;s++){let o=t[s],c=this.morphTargetsRelative;for(let l=0,d=o.count;l<d;l++)Sn.fromBufferAttribute(o,l),c&&(ea.fromBufferAttribute(e,l),Sn.add(ea)),i=Math.max(i,n.distanceToSquared(Sn))}this.boundingSphere.radius=Math.sqrt(i),isNaN(this.boundingSphere.radius)&&gt('BufferGeometry.computeBoundingSphere(): Computed radius is NaN. The "position" attribute is likely to have NaN values.',this)}}computeTangents(){let e=this.index,t=this.attributes;if(e===null||t.position===void 0||t.normal===void 0||t.uv===void 0)return void gt("BufferGeometry: .computeTangents() failed. Missing required attributes (index, position, normal or uv)");let n=t.position,i=t.normal,s=t.uv;this.hasAttribute("tangent")===!1&&this.setAttribute("tangent",new An(new Float32Array(4*n.count),4));let a=this.getAttribute("tangent"),o=[],c=[];for(let G=0;G<n.count;G++)o[G]=new L,c[G]=new L;let l=new L,d=new L,p=new L,v=new Ue,_=new Ue,M=new Ue,x=new L,u=new L;function f(G,O,Y){l.fromBufferAttribute(n,G),d.fromBufferAttribute(n,O),p.fromBufferAttribute(n,Y),v.fromBufferAttribute(s,G),_.fromBufferAttribute(s,O),M.fromBufferAttribute(s,Y),d.sub(l),p.sub(l),_.sub(v),M.sub(v);let re=1/(_.x*M.y-M.x*_.y);isFinite(re)&&(x.copy(d).multiplyScalar(M.y).addScaledVector(p,-_.y).multiplyScalar(re),u.copy(p).multiplyScalar(_.x).addScaledVector(d,-M.x).multiplyScalar(re),o[G].add(x),o[O].add(x),o[Y].add(x),c[G].add(u),c[O].add(u),c[Y].add(u))}let g=this.groups;g.length===0&&(g=[{start:0,count:e.count}]);for(let G=0,O=g.length;G<O;++G){let Y=g[G],re=Y.start;for(let ne=re,ee=re+Y.count;ne<ee;ne+=3)f(e.getX(ne+0),e.getX(ne+1),e.getX(ne+2))}let E=new L,T=new L,C=new L,P=new L;function k(G){C.fromBufferAttribute(i,G),P.copy(C);let O=o[G];E.copy(O),E.sub(C.multiplyScalar(C.dot(O))).normalize(),T.crossVectors(P,O);let Y=T.dot(c[G])<0?-1:1;a.setXYZW(G,E.x,E.y,E.z,Y)}for(let G=0,O=g.length;G<O;++G){let Y=g[G],re=Y.start;for(let ne=re,ee=re+Y.count;ne<ee;ne+=3)k(e.getX(ne+0)),k(e.getX(ne+1)),k(e.getX(ne+2))}}computeVertexNormals(){let e=this.index,t=this.getAttribute("position");if(t!==void 0){let n=this.getAttribute("normal");if(n===void 0)n=new An(new Float32Array(3*t.count),3),this.setAttribute("normal",n);else for(let v=0,_=n.count;v<_;v++)n.setXYZ(v,0,0,0);let i=new L,s=new L,a=new L,o=new L,c=new L,l=new L,d=new L,p=new L;if(e)for(let v=0,_=e.count;v<_;v+=3){let M=e.getX(v+0),x=e.getX(v+1),u=e.getX(v+2);i.fromBufferAttribute(t,M),s.fromBufferAttribute(t,x),a.fromBufferAttribute(t,u),d.subVectors(a,s),p.subVectors(i,s),d.cross(p),o.fromBufferAttribute(n,M),c.fromBufferAttribute(n,x),l.fromBufferAttribute(n,u),o.add(d),c.add(d),l.add(d),n.setXYZ(M,o.x,o.y,o.z),n.setXYZ(x,c.x,c.y,c.z),n.setXYZ(u,l.x,l.y,l.z)}else for(let v=0,_=t.count;v<_;v+=3)i.fromBufferAttribute(t,v+0),s.fromBufferAttribute(t,v+1),a.fromBufferAttribute(t,v+2),d.subVectors(a,s),p.subVectors(i,s),d.cross(p),n.setXYZ(v+0,d.x,d.y,d.z),n.setXYZ(v+1,d.x,d.y,d.z),n.setXYZ(v+2,d.x,d.y,d.z);this.normalizeNormals(),n.needsUpdate=!0}}normalizeNormals(){let e=this.attributes.normal;for(let t=0,n=e.count;t<n;t++)Sn.fromBufferAttribute(e,t),Sn.normalize(),e.setXYZ(t,Sn.x,Sn.y,Sn.z)}toNonIndexed(){function e(o,c){let l=o.array,d=o.itemSize,p=o.normalized,v=new l.constructor(c.length*d),_=0,M=0;for(let x=0,u=c.length;x<u;x++){_=o.isInterleavedBufferAttribute?c[x]*o.data.stride+o.offset:c[x]*d;for(let f=0;f<d;f++)v[M++]=l[_++]}return new An(v,d,p)}if(this.index===null)return dt("BufferGeometry.toNonIndexed(): BufferGeometry is already non-indexed."),this;let t=new r,n=this.index.array,i=this.attributes;for(let o in i){let c=e(i[o],n);t.setAttribute(o,c)}let s=this.morphAttributes;for(let o in s){let c=[],l=s[o];for(let d=0,p=l.length;d<p;d++){let v=e(l[d],n);c.push(v)}t.morphAttributes[o]=c}t.morphTargetsRelative=this.morphTargetsRelative;let a=this.groups;for(let o=0,c=a.length;o<c;o++){let l=a[o];t.addGroup(l.start,l.count,l.materialIndex)}return t}toJSON(){let e={metadata:{version:4.7,type:"BufferGeometry",generator:"BufferGeometry.toJSON"}};if(e.uuid=this.uuid,e.type=this.type,this.name!==""&&(e.name=this.name),Object.keys(this.userData).length>0&&(e.userData=this.userData),this.parameters!==void 0){let c=this.parameters;for(let l in c)c[l]!==void 0&&(e[l]=c[l]);return e}e.data={attributes:{}};let t=this.index;t!==null&&(e.data.index={type:t.array.constructor.name,array:Array.prototype.slice.call(t.array)});let n=this.attributes;for(let c in n){let l=n[c];e.data.attributes[c]=l.toJSON(e.data)}let i={},s=!1;for(let c in this.morphAttributes){let l=this.morphAttributes[c],d=[];for(let p=0,v=l.length;p<v;p++){let _=l[p];d.push(_.toJSON(e.data))}d.length>0&&(i[c]=d,s=!0)}s&&(e.data.morphAttributes=i,e.data.morphTargetsRelative=this.morphTargetsRelative);let a=this.groups;a.length>0&&(e.data.groups=JSON.parse(JSON.stringify(a)));let o=this.boundingSphere;return o!==null&&(e.data.boundingSphere=o.toJSON()),e}clone(){return new this.constructor().copy(this)}copy(e){this.index=null,this.attributes={},this.morphAttributes={},this.groups=[],this.boundingBox=null,this.boundingSphere=null;let t={};this.name=e.name;let n=e.index;n!==null&&this.setIndex(n.clone());let i=e.attributes;for(let l in i){let d=i[l];this.setAttribute(l,d.clone(t))}let s=e.morphAttributes;for(let l in s){let d=[],p=s[l];for(let v=0,_=p.length;v<_;v++)d.push(p[v].clone(t));this.morphAttributes[l]=d}this.morphTargetsRelative=e.morphTargetsRelative;let a=e.groups;for(let l=0,d=a.length;l<d;l++){let p=a[l];this.addGroup(p.start,p.count,p.materialIndex)}let o=e.boundingBox;o!==null&&(this.boundingBox=o.clone());let c=e.boundingSphere;return c!==null&&(this.boundingSphere=c.clone()),this.drawRange.start=e.drawRange.start,this.drawRange.count=e.drawRange.count,this.userData=e.userData,this}dispose(){this.dispatchEvent({type:"dispose"})}};var mv=new L;var Y0=0,Li=class extends qi{constructor(){super(),this.isMaterial=!0,Object.defineProperty(this,"id",{value:Y0++}),this.uuid=bs(),this.name="",this.type="Material",this.blending=1,this.side=0,this.vertexColors=!1,this.opacity=1,this.transparent=!1,this.alphaHash=!1,this.blendSrc=204,this.blendDst=205,this.blendEquation=100,this.blendSrcAlpha=null,this.blendDstAlpha=null,this.blendEquationAlpha=null,this.blendColor=new We(0,0,0),this.blendAlpha=0,this.depthFunc=3,this.depthTest=!0,this.depthWrite=!0,this.stencilWriteMask=255,this.stencilFunc=519,this.stencilRef=0,this.stencilFuncMask=255,this.stencilFail=os,this.stencilZFail=os,this.stencilZPass=os,this.stencilWrite=!1,this.clippingPlanes=null,this.clipIntersection=!1,this.clipShadows=!1,this.shadowSide=null,this.colorWrite=!0,this.precision=null,this.polygonOffset=!1,this.polygonOffsetFactor=0,this.polygonOffsetUnits=0,this.dithering=!1,this.alphaToCoverage=!1,this.premultipliedAlpha=!1,this.forceSinglePass=!1,this.allowOverride=!0,this.visible=!0,this.toneMapped=!0,this.userData={},this.version=0,this._alphaTest=0}get alphaTest(){return this._alphaTest}set alphaTest(e){this._alphaTest>0!=e>0&&this.version++,this._alphaTest=e}onBeforeRender(){}onBeforeCompile(){}customProgramCacheKey(){return this.onBeforeCompile.toString()}setValues(e){if(e!==void 0)for(let t in e){let n=e[t];if(n===void 0){dt(`Material: parameter '${t}' has value of undefined.`);continue}let i=this[t];i!==void 0?i&&i.isColor?i.set(n):i&&i.isVector3&&n&&n.isVector3?i.copy(n):this[t]=n:dt(`Material: '${t}' is not a property of THREE.${this.type}.`)}}toJSON(e){let t=e===void 0||typeof e=="string";t&&(e={textures:{},images:{}});let n={metadata:{version:4.7,type:"Material",generator:"Material.toJSON"}};function i(s){let a=[];for(let o in s){let c=s[o];delete c.metadata,a.push(c)}return a}if(n.uuid=this.uuid,n.type=this.type,this.name!==""&&(n.name=this.name),this.color&&this.color.isColor&&(n.color=this.color.getHex()),this.roughness!==void 0&&(n.roughness=this.roughness),this.metalness!==void 0&&(n.metalness=this.metalness),this.sheen!==void 0&&(n.sheen=this.sheen),this.sheenColor&&this.sheenColor.isColor&&(n.sheenColor=this.sheenColor.getHex()),this.sheenRoughness!==void 0&&(n.sheenRoughness=this.sheenRoughness),this.emissive&&this.emissive.isColor&&(n.emissive=this.emissive.getHex()),this.emissiveIntensity!==void 0&&this.emissiveIntensity!==1&&(n.emissiveIntensity=this.emissiveIntensity),this.specular&&this.specular.isColor&&(n.specular=this.specular.getHex()),this.specularIntensity!==void 0&&(n.specularIntensity=this.specularIntensity),this.specularColor&&this.specularColor.isColor&&(n.specularColor=this.specularColor.getHex()),this.shininess!==void 0&&(n.shininess=this.shininess),this.clearcoat!==void 0&&(n.clearcoat=this.clearcoat),this.clearcoatRoughness!==void 0&&(n.clearcoatRoughness=this.clearcoatRoughness),this.clearcoatMap&&this.clearcoatMap.isTexture&&(n.clearcoatMap=this.clearcoatMap.toJSON(e).uuid),this.clearcoatRoughnessMap&&this.clearcoatRoughnessMap.isTexture&&(n.clearcoatRoughnessMap=this.clearcoatRoughnessMap.toJSON(e).uuid),this.clearcoatNormalMap&&this.clearcoatNormalMap.isTexture&&(n.clearcoatNormalMap=this.clearcoatNormalMap.toJSON(e).uuid,n.clearcoatNormalScale=this.clearcoatNormalScale.toArray()),this.sheenColorMap&&this.sheenColorMap.isTexture&&(n.sheenColorMap=this.sheenColorMap.toJSON(e).uuid),this.sheenRoughnessMap&&this.sheenRoughnessMap.isTexture&&(n.sheenRoughnessMap=this.sheenRoughnessMap.toJSON(e).uuid),this.dispersion!==void 0&&(n.dispersion=this.dispersion),this.iridescence!==void 0&&(n.iridescence=this.iridescence),this.iridescenceIOR!==void 0&&(n.iridescenceIOR=this.iridescenceIOR),this.iridescenceThicknessRange!==void 0&&(n.iridescenceThicknessRange=this.iridescenceThicknessRange),this.iridescenceMap&&this.iridescenceMap.isTexture&&(n.iridescenceMap=this.iridescenceMap.toJSON(e).uuid),this.iridescenceThicknessMap&&this.iridescenceThicknessMap.isTexture&&(n.iridescenceThicknessMap=this.iridescenceThicknessMap.toJSON(e).uuid),this.anisotropy!==void 0&&(n.anisotropy=this.anisotropy),this.anisotropyRotation!==void 0&&(n.anisotropyRotation=this.anisotropyRotation),this.anisotropyMap&&this.anisotropyMap.isTexture&&(n.anisotropyMap=this.anisotropyMap.toJSON(e).uuid),this.map&&this.map.isTexture&&(n.map=this.map.toJSON(e).uuid),this.matcap&&this.matcap.isTexture&&(n.matcap=this.matcap.toJSON(e).uuid),this.alphaMap&&this.alphaMap.isTexture&&(n.alphaMap=this.alphaMap.toJSON(e).uuid),this.lightMap&&this.lightMap.isTexture&&(n.lightMap=this.lightMap.toJSON(e).uuid,n.lightMapIntensity=this.lightMapIntensity),this.aoMap&&this.aoMap.isTexture&&(n.aoMap=this.aoMap.toJSON(e).uuid,n.aoMapIntensity=this.aoMapIntensity),this.bumpMap&&this.bumpMap.isTexture&&(n.bumpMap=this.bumpMap.toJSON(e).uuid,n.bumpScale=this.bumpScale),this.normalMap&&this.normalMap.isTexture&&(n.normalMap=this.normalMap.toJSON(e).uuid,n.normalMapType=this.normalMapType,n.normalScale=this.normalScale.toArray()),this.displacementMap&&this.displacementMap.isTexture&&(n.displacementMap=this.displacementMap.toJSON(e).uuid,n.displacementScale=this.displacementScale,n.displacementBias=this.displacementBias),this.roughnessMap&&this.roughnessMap.isTexture&&(n.roughnessMap=this.roughnessMap.toJSON(e).uuid),this.metalnessMap&&this.metalnessMap.isTexture&&(n.metalnessMap=this.metalnessMap.toJSON(e).uuid),this.emissiveMap&&this.emissiveMap.isTexture&&(n.emissiveMap=this.emissiveMap.toJSON(e).uuid),this.specularMap&&this.specularMap.isTexture&&(n.specularMap=this.specularMap.toJSON(e).uuid),this.specularIntensityMap&&this.specularIntensityMap.isTexture&&(n.specularIntensityMap=this.specularIntensityMap.toJSON(e).uuid),this.specularColorMap&&this.specularColorMap.isTexture&&(n.specularColorMap=this.specularColorMap.toJSON(e).uuid),this.envMap&&this.envMap.isTexture&&(n.envMap=this.envMap.toJSON(e).uuid,this.combine!==void 0&&(n.combine=this.combine)),this.envMapRotation!==void 0&&(n.envMapRotation=this.envMapRotation.toArray()),this.envMapIntensity!==void 0&&(n.envMapIntensity=this.envMapIntensity),this.reflectivity!==void 0&&(n.reflectivity=this.reflectivity),this.refractionRatio!==void 0&&(n.refractionRatio=this.refractionRatio),this.gradientMap&&this.gradientMap.isTexture&&(n.gradientMap=this.gradientMap.toJSON(e).uuid),this.transmission!==void 0&&(n.transmission=this.transmission),this.transmissionMap&&this.transmissionMap.isTexture&&(n.transmissionMap=this.transmissionMap.toJSON(e).uuid),this.thickness!==void 0&&(n.thickness=this.thickness),this.thicknessMap&&this.thicknessMap.isTexture&&(n.thicknessMap=this.thicknessMap.toJSON(e).uuid),this.attenuationDistance!==void 0&&this.attenuationDistance!==1/0&&(n.attenuationDistance=this.attenuationDistance),this.attenuationColor!==void 0&&(n.attenuationColor=this.attenuationColor.getHex()),this.size!==void 0&&(n.size=this.size),this.shadowSide!==null&&(n.shadowSide=this.shadowSide),this.sizeAttenuation!==void 0&&(n.sizeAttenuation=this.sizeAttenuation),this.blending!==1&&(n.blending=this.blending),this.side!==0&&(n.side=this.side),this.vertexColors===!0&&(n.vertexColors=!0),this.opacity<1&&(n.opacity=this.opacity),this.transparent===!0&&(n.transparent=!0),this.blendSrc!==204&&(n.blendSrc=this.blendSrc),this.blendDst!==205&&(n.blendDst=this.blendDst),this.blendEquation!==100&&(n.blendEquation=this.blendEquation),this.blendSrcAlpha!==null&&(n.blendSrcAlpha=this.blendSrcAlpha),this.blendDstAlpha!==null&&(n.blendDstAlpha=this.blendDstAlpha),this.blendEquationAlpha!==null&&(n.blendEquationAlpha=this.blendEquationAlpha),this.blendColor&&this.blendColor.isColor&&(n.blendColor=this.blendColor.getHex()),this.blendAlpha!==0&&(n.blendAlpha=this.blendAlpha),this.depthFunc!==3&&(n.depthFunc=this.depthFunc),this.depthTest===!1&&(n.depthTest=this.depthTest),this.depthWrite===!1&&(n.depthWrite=this.depthWrite),this.colorWrite===!1&&(n.colorWrite=this.colorWrite),this.stencilWriteMask!==255&&(n.stencilWriteMask=this.stencilWriteMask),this.stencilFunc!==519&&(n.stencilFunc=this.stencilFunc),this.stencilRef!==0&&(n.stencilRef=this.stencilRef),this.stencilFuncMask!==255&&(n.stencilFuncMask=this.stencilFuncMask),this.stencilFail!==os&&(n.stencilFail=this.stencilFail),this.stencilZFail!==os&&(n.stencilZFail=this.stencilZFail),this.stencilZPass!==os&&(n.stencilZPass=this.stencilZPass),this.stencilWrite===!0&&(n.stencilWrite=this.stencilWrite),this.rotation!==void 0&&this.rotation!==0&&(n.rotation=this.rotation),this.polygonOffset===!0&&(n.polygonOffset=!0),this.polygonOffsetFactor!==0&&(n.polygonOffsetFactor=this.polygonOffsetFactor),this.polygonOffsetUnits!==0&&(n.polygonOffsetUnits=this.polygonOffsetUnits),this.linewidth!==void 0&&this.linewidth!==1&&(n.linewidth=this.linewidth),this.dashSize!==void 0&&(n.dashSize=this.dashSize),this.gapSize!==void 0&&(n.gapSize=this.gapSize),this.scale!==void 0&&(n.scale=this.scale),this.dithering===!0&&(n.dithering=!0),this.alphaTest>0&&(n.alphaTest=this.alphaTest),this.alphaHash===!0&&(n.alphaHash=!0),this.alphaToCoverage===!0&&(n.alphaToCoverage=!0),this.premultipliedAlpha===!0&&(n.premultipliedAlpha=!0),this.forceSinglePass===!0&&(n.forceSinglePass=!0),this.allowOverride===!1&&(n.allowOverride=!1),this.wireframe===!0&&(n.wireframe=!0),this.wireframeLinewidth>1&&(n.wireframeLinewidth=this.wireframeLinewidth),this.wireframeLinecap!=="round"&&(n.wireframeLinecap=this.wireframeLinecap),this.wireframeLinejoin!=="round"&&(n.wireframeLinejoin=this.wireframeLinejoin),this.flatShading===!0&&(n.flatShading=!0),this.visible===!1&&(n.visible=!1),this.toneMapped===!1&&(n.toneMapped=!1),this.fog===!1&&(n.fog=!1),Object.keys(this.userData).length>0&&(n.userData=this.userData),t){let s=i(e.textures),a=i(e.images);s.length>0&&(n.textures=s),a.length>0&&(n.images=a)}return n}clone(){return new this.constructor().copy(this)}copy(e){this.name=e.name,this.blending=e.blending,this.side=e.side,this.vertexColors=e.vertexColors,this.opacity=e.opacity,this.transparent=e.transparent,this.blendSrc=e.blendSrc,this.blendDst=e.blendDst,this.blendEquation=e.blendEquation,this.blendSrcAlpha=e.blendSrcAlpha,this.blendDstAlpha=e.blendDstAlpha,this.blendEquationAlpha=e.blendEquationAlpha,this.blendColor.copy(e.blendColor),this.blendAlpha=e.blendAlpha,this.depthFunc=e.depthFunc,this.depthTest=e.depthTest,this.depthWrite=e.depthWrite,this.stencilWriteMask=e.stencilWriteMask,this.stencilFunc=e.stencilFunc,this.stencilRef=e.stencilRef,this.stencilFuncMask=e.stencilFuncMask,this.stencilFail=e.stencilFail,this.stencilZFail=e.stencilZFail,this.stencilZPass=e.stencilZPass,this.stencilWrite=e.stencilWrite;let t=e.clippingPlanes,n=null;if(t!==null){let i=t.length;n=new Array(i);for(let s=0;s!==i;++s)n[s]=t[s].clone()}return this.clippingPlanes=n,this.clipIntersection=e.clipIntersection,this.clipShadows=e.clipShadows,this.shadowSide=e.shadowSide,this.colorWrite=e.colorWrite,this.precision=e.precision,this.polygonOffset=e.polygonOffset,this.polygonOffsetFactor=e.polygonOffsetFactor,this.polygonOffsetUnits=e.polygonOffsetUnits,this.dithering=e.dithering,this.alphaTest=e.alphaTest,this.alphaHash=e.alphaHash,this.alphaToCoverage=e.alphaToCoverage,this.premultipliedAlpha=e.premultipliedAlpha,this.forceSinglePass=e.forceSinglePass,this.allowOverride=e.allowOverride,this.visible=e.visible,this.toneMapped=e.toneMapped,this.userData=JSON.parse(JSON.stringify(e.userData)),this}dispose(){this.dispatchEvent({type:"dispose"})}set needsUpdate(e){e===!0&&this.version++}};var gv=new L,vv=new L,_v=new L,xv=new Ue,yv=new Ue,Mv=new ct,bv=new L,Sv=new L,Ev=new L,Tv=new Ue,wv=new Ue,Av=new Ue;var Cv=new L,Rv=new L;var xr=new L,nu=new L,Al=new L,Fr=new L,iu=new L,Cl=new L,ru=new L,Yi=class{constructor(e=new L,t=new L(0,0,-1)){this.origin=e,this.direction=t}set(e,t){return this.origin.copy(e),this.direction.copy(t),this}copy(e){return this.origin.copy(e.origin),this.direction.copy(e.direction),this}at(e,t){return t.copy(this.origin).addScaledVector(this.direction,e)}lookAt(e){return this.direction.copy(e).sub(this.origin).normalize(),this}recast(e){return this.origin.copy(this.at(e,xr)),this}closestPointToPoint(e,t){t.subVectors(e,this.origin);let n=t.dot(this.direction);return n<0?t.copy(this.origin):t.copy(this.origin).addScaledVector(this.direction,n)}distanceToPoint(e){return Math.sqrt(this.distanceSqToPoint(e))}distanceSqToPoint(e){let t=xr.subVectors(e,this.origin).dot(this.direction);return t<0?this.origin.distanceToSquared(e):(xr.copy(this.origin).addScaledVector(this.direction,t),xr.distanceToSquared(e))}distanceSqToSegment(e,t,n,i){nu.copy(e).add(t).multiplyScalar(.5),Al.copy(t).sub(e).normalize(),Fr.copy(this.origin).sub(nu);let s=.5*e.distanceTo(t),a=-this.direction.dot(Al),o=Fr.dot(this.direction),c=-Fr.dot(Al),l=Fr.lengthSq(),d=Math.abs(1-a*a),p,v,_,M;if(d>0)if(p=a*c-o,v=a*o-c,M=s*d,p>=0)if(v>=-M)if(v<=M){let x=1/d;p*=x,v*=x,_=p*(p+a*v+2*o)+v*(a*p+v+2*c)+l}else v=s,p=Math.max(0,-(a*v+o)),_=-p*p+v*(v+2*c)+l;else v=-s,p=Math.max(0,-(a*v+o)),_=-p*p+v*(v+2*c)+l;else v<=-M?(p=Math.max(0,-(-a*s+o)),v=p>0?-s:Math.min(Math.max(-s,-c),s),_=-p*p+v*(v+2*c)+l):v<=M?(p=0,v=Math.min(Math.max(-s,-c),s),_=v*(v+2*c)+l):(p=Math.max(0,-(a*s+o)),v=p>0?s:Math.min(Math.max(-s,-c),s),_=-p*p+v*(v+2*c)+l);else v=a>0?-s:s,p=Math.max(0,-(a*v+o)),_=-p*p+v*(v+2*c)+l;return n&&n.copy(this.origin).addScaledVector(this.direction,p),i&&i.copy(nu).addScaledVector(Al,v),_}intersectSphere(e,t){xr.subVectors(e.center,this.origin);let n=xr.dot(this.direction),i=xr.dot(xr)-n*n,s=e.radius*e.radius;if(i>s)return null;let a=Math.sqrt(s-i),o=n-a,c=n+a;return c<0?null:o<0?this.at(c,t):this.at(o,t)}intersectsSphere(e){return!(e.radius<0)&&this.distanceSqToPoint(e.center)<=e.radius*e.radius}distanceToPlane(e){let t=e.normal.dot(this.direction);if(t===0)return e.distanceToPoint(this.origin)===0?0:null;let n=-(this.origin.dot(e.normal)+e.constant)/t;return n>=0?n:null}intersectPlane(e,t){let n=this.distanceToPlane(e);return n===null?null:this.at(n,t)}intersectsPlane(e){let t=e.distanceToPoint(this.origin);return t===0?!0:e.normal.dot(this.direction)*t<0}intersectBox(e,t){let n,i,s,a,o,c,l=1/this.direction.x,d=1/this.direction.y,p=1/this.direction.z,v=this.origin;return l>=0?(n=(e.min.x-v.x)*l,i=(e.max.x-v.x)*l):(n=(e.max.x-v.x)*l,i=(e.min.x-v.x)*l),d>=0?(s=(e.min.y-v.y)*d,a=(e.max.y-v.y)*d):(s=(e.max.y-v.y)*d,a=(e.min.y-v.y)*d),n>a||s>i?null:((s>n||isNaN(n))&&(n=s),(a<i||isNaN(i))&&(i=a),p>=0?(o=(e.min.z-v.z)*p,c=(e.max.z-v.z)*p):(o=(e.max.z-v.z)*p,c=(e.min.z-v.z)*p),n>c||o>i?null:((o>n||n!=n)&&(n=o),(c<i||i!=i)&&(i=c),i<0?null:this.at(n>=0?n:i,t)))}intersectsBox(e){return this.intersectBox(e,xr)!==null}intersectTriangle(e,t,n,i,s){iu.subVectors(t,e),Cl.subVectors(n,e),ru.crossVectors(iu,Cl);let a,o=this.direction.dot(ru);if(o>0){if(i)return null;a=1}else{if(!(o<0))return null;a=-1,o=-o}Fr.subVectors(this.origin,e);let c=a*this.direction.dot(Cl.crossVectors(Fr,Cl));if(c<0)return null;let l=a*this.direction.dot(iu.cross(Fr));if(l<0||c+l>o)return null;let d=-a*Fr.dot(ru);return d<0?null:this.at(d/o,s)}applyMatrix4(e){return this.origin.applyMatrix4(e),this.direction.transformDirection(e),this}equals(e){return e.origin.equals(this.origin)&&e.direction.equals(this.direction)}clone(){return new this.constructor().copy(this)}},un=class extends Li{constructor(e){super(),this.isMeshBasicMaterial=!0,this.type="MeshBasicMaterial",this.color=new We(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Kn,this.combine=0,this.reflectivity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.fog=e.fog,this}},sf=new ct,ss=new Yi,Rl=new Si,af=new L,Pl=new L,Il=new L,Ll=new L,su=new L,Dl=new L,of=new L,Ul=new L,Dt=class extends hn{constructor(e=new Lt,t=new un){super(),this.isMesh=!0,this.type="Mesh",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.count=1,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),e.morphTargetInfluences!==void 0&&(this.morphTargetInfluences=e.morphTargetInfluences.slice()),e.morphTargetDictionary!==void 0&&(this.morphTargetDictionary=Object.assign({},e.morphTargetDictionary)),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}getVertexPosition(e,t){let n=this.geometry,i=n.attributes.position,s=n.morphAttributes.position,a=n.morphTargetsRelative;t.fromBufferAttribute(i,e);let o=this.morphTargetInfluences;if(s&&o){Dl.set(0,0,0);for(let c=0,l=s.length;c<l;c++){let d=o[c],p=s[c];d!==0&&(su.fromBufferAttribute(p,e),a?Dl.addScaledVector(su,d):Dl.addScaledVector(su.sub(t),d))}t.add(Dl)}return t}raycast(e,t){let n=this.geometry,i=this.material,s=this.matrixWorld;if(i!==void 0){if(n.boundingSphere===null&&n.computeBoundingSphere(),Rl.copy(n.boundingSphere),Rl.applyMatrix4(s),ss.copy(e.ray).recast(e.near),Rl.containsPoint(ss.origin)===!1&&(ss.intersectSphere(Rl,af)===null||ss.origin.distanceToSquared(af)>(e.far-e.near)**2))return;sf.copy(s).invert(),ss.copy(e.ray).applyMatrix4(sf),n.boundingBox!==null&&ss.intersectsBox(n.boundingBox)===!1||this._computeIntersections(e,t,ss)}}_computeIntersections(e,t,n){let i,s=this.geometry,a=this.material,o=s.index,c=s.attributes.position,l=s.attributes.uv,d=s.attributes.uv1,p=s.attributes.normal,v=s.groups,_=s.drawRange;if(o!==null)if(Array.isArray(a))for(let M=0,x=v.length;M<x;M++){let u=v[M],f=a[u.materialIndex];for(let g=Math.max(u.start,_.start),E=Math.min(o.count,Math.min(u.start+u.count,_.start+_.count));g<E;g+=3)i=Nl(this,f,e,n,l,d,p,o.getX(g),o.getX(g+1),o.getX(g+2)),i&&(i.faceIndex=Math.floor(g/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let M=Math.max(0,_.start),x=Math.min(o.count,_.start+_.count);M<x;M+=3)i=Nl(this,a,e,n,l,d,p,o.getX(M),o.getX(M+1),o.getX(M+2)),i&&(i.faceIndex=Math.floor(M/3),t.push(i));else if(c!==void 0)if(Array.isArray(a))for(let M=0,x=v.length;M<x;M++){let u=v[M],f=a[u.materialIndex];for(let g=Math.max(u.start,_.start),E=Math.min(c.count,Math.min(u.start+u.count,_.start+_.count));g<E;g+=3)i=Nl(this,f,e,n,l,d,p,g,g+1,g+2),i&&(i.faceIndex=Math.floor(g/3),i.face.materialIndex=u.materialIndex,t.push(i))}else for(let M=Math.max(0,_.start),x=Math.min(c.count,_.start+_.count);M<x;M+=3)i=Nl(this,a,e,n,l,d,p,M,M+1,M+2),i&&(i.faceIndex=Math.floor(M/3),t.push(i))}};function Nl(r,e,t,n,i,s,a,o,c,l){r.getVertexPosition(o,Pl),r.getVertexPosition(c,Il),r.getVertexPosition(l,Ll);let d=function(p,v,_,M,x,u,f,g){let E;if(E=v.side===1?M.intersectTriangle(f,u,x,!0,g):M.intersectTriangle(x,u,f,v.side===0,g),E===null)return null;Ul.copy(g),Ul.applyMatrix4(p.matrixWorld);let T=_.ray.origin.distanceTo(Ul);return T<_.near||T>_.far?null:{distance:T,point:Ul.clone(),object:p}}(r,e,t,n,Pl,Il,Ll,of);if(d){let p=new L;yr.getBarycoord(of,Pl,Il,Ll,p),i&&(d.uv=yr.getInterpolatedAttribute(i,o,c,l,p,new Ue)),s&&(d.uv1=yr.getInterpolatedAttribute(s,o,c,l,p,new Ue)),a&&(d.normal=yr.getInterpolatedAttribute(a,o,c,l,p,new L),d.normal.dot(n.direction)>0&&d.normal.multiplyScalar(-1));let v={a:o,b:c,c:l,normal:new L,materialIndex:0};yr.getNormal(Pl,Il,Ll,v.normal),d.face=v,d.barycoord=p}return d}var Pv=new L,Iv=new Qt,Lv=new Qt,Dv=new L,Uv=new ct,Nv=new L,Ov=new Si,Fv=new ct,Bv=new Yi;var _o=class extends Fn{constructor(e=null,t=1,n=1,i,s,a,o,c,l=1003,d=1003,p,v){super(null,a,o,c,l,d,i,s,p,v),this.isDataTexture=!0,this.image={data:e,width:t,height:n},this.generateMipmaps=!1,this.flipY=!1,this.unpackAlignment=1}},zv=new ct,kv=new ct;var xo=class extends An{constructor(e,t,n,i=1){super(e,t,n),this.isInstancedBufferAttribute=!0,this.meshPerAttribute=i}copy(e){return super.copy(e),this.meshPerAttribute=e.meshPerAttribute,this}toJSON(){let e=super.toJSON();return e.meshPerAttribute=this.meshPerAttribute,e.isInstancedBufferAttribute=!0,e}},ta=new ct,lf=new ct,Ol=[],cf=new Rn,Z0=new ct,no=new Dt,io=new Si,$n=class extends Dt{constructor(e,t,n){super(e,t),this.isInstancedMesh=!0,this.instanceMatrix=new xo(new Float32Array(16*n),16),this.previousInstanceMatrix=null,this.instanceColor=null,this.morphTexture=null,this.count=n,this.boundingBox=null,this.boundingSphere=null;for(let i=0;i<n;i++)this.setMatrixAt(i,Z0)}computeBoundingBox(){let e=this.geometry,t=this.count;this.boundingBox===null&&(this.boundingBox=new Rn),e.boundingBox===null&&e.computeBoundingBox(),this.boundingBox.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,ta),cf.copy(e.boundingBox).applyMatrix4(ta),this.boundingBox.union(cf)}computeBoundingSphere(){let e=this.geometry,t=this.count;this.boundingSphere===null&&(this.boundingSphere=new Si),e.boundingSphere===null&&e.computeBoundingSphere(),this.boundingSphere.makeEmpty();for(let n=0;n<t;n++)this.getMatrixAt(n,ta),io.copy(e.boundingSphere).applyMatrix4(ta),this.boundingSphere.union(io)}copy(e,t){return super.copy(e,t),this.instanceMatrix.copy(e.instanceMatrix),e.previousInstanceMatrix!==null&&(this.previousInstanceMatrix=e.previousInstanceMatrix.clone()),e.morphTexture!==null&&(this.morphTexture=e.morphTexture.clone()),e.instanceColor!==null&&(this.instanceColor=e.instanceColor.clone()),this.count=e.count,e.boundingBox!==null&&(this.boundingBox=e.boundingBox.clone()),e.boundingSphere!==null&&(this.boundingSphere=e.boundingSphere.clone()),this}getColorAt(e,t){t.fromArray(this.instanceColor.array,3*e)}getMatrixAt(e,t){t.fromArray(this.instanceMatrix.array,16*e)}getMorphAt(e,t){let n=t.morphTargetInfluences,i=this.morphTexture.source.data.data,s=e*(n.length+1)+1;for(let a=0;a<n.length;a++)n[a]=i[s+a]}raycast(e,t){let n=this.matrixWorld,i=this.count;if(no.geometry=this.geometry,no.material=this.material,no.material!==void 0&&(this.boundingSphere===null&&this.computeBoundingSphere(),io.copy(this.boundingSphere),io.applyMatrix4(n),e.ray.intersectsSphere(io)!==!1))for(let s=0;s<i;s++){this.getMatrixAt(s,ta),lf.multiplyMatrices(n,ta),no.matrixWorld=lf,no.raycast(e,Ol);for(let a=0,o=Ol.length;a<o;a++){let c=Ol[a];c.instanceId=s,c.object=this,t.push(c)}Ol.length=0}}setColorAt(e,t){this.instanceColor===null&&(this.instanceColor=new xo(new Float32Array(3*this.instanceMatrix.count).fill(1),3)),t.toArray(this.instanceColor.array,3*e)}setMatrixAt(e,t){t.toArray(this.instanceMatrix.array,16*e)}setMorphAt(e,t){let n=t.morphTargetInfluences,i=n.length+1;this.morphTexture===null&&(this.morphTexture=new _o(new Float32Array(i*this.count),i,this.count,eh,Ei));let s=this.morphTexture.source.data.data,a=0;for(let l=0;l<n.length;l++)a+=n[l];let o=this.geometry.morphTargetsRelative?1:1-a,c=i*e;s[c]=o,s.set(n,c+1)}updateMorphTargets(){}dispose(){this.dispatchEvent({type:"dispose"}),this.morphTexture!==null&&(this.morphTexture.dispose(),this.morphTexture=null)}},au=new L,J0=new L,K0=new bt,wn=class{constructor(e=new L(1,0,0),t=0){this.isPlane=!0,this.normal=e,this.constant=t}set(e,t){return this.normal.copy(e),this.constant=t,this}setComponents(e,t,n,i){return this.normal.set(e,t,n),this.constant=i,this}setFromNormalAndCoplanarPoint(e,t){return this.normal.copy(e),this.constant=-t.dot(this.normal),this}setFromCoplanarPoints(e,t,n){let i=au.subVectors(n,t).cross(J0.subVectors(e,t)).normalize();return this.setFromNormalAndCoplanarPoint(i,e),this}copy(e){return this.normal.copy(e.normal),this.constant=e.constant,this}normalize(){let e=1/this.normal.length();return this.normal.multiplyScalar(e),this.constant*=e,this}negate(){return this.constant*=-1,this.normal.negate(),this}distanceToPoint(e){return this.normal.dot(e)+this.constant}distanceToSphere(e){return this.distanceToPoint(e.center)-e.radius}projectPoint(e,t){return t.copy(e).addScaledVector(this.normal,-this.distanceToPoint(e))}intersectLine(e,t){let n=e.delta(au),i=this.normal.dot(n);if(i===0)return this.distanceToPoint(e.start)===0?t.copy(e.start):null;let s=-(e.start.dot(this.normal)+this.constant)/i;return s<0||s>1?null:t.copy(e.start).addScaledVector(n,s)}intersectsLine(e){let t=this.distanceToPoint(e.start),n=this.distanceToPoint(e.end);return t<0&&n>0||n<0&&t>0}intersectsBox(e){return e.intersectsPlane(this)}intersectsSphere(e){return e.intersectsPlane(this)}coplanarPoint(e){return e.copy(this.normal).multiplyScalar(-this.constant)}applyMatrix4(e,t){let n=t||K0.getNormalMatrix(e),i=this.coplanarPoint(au).applyMatrix4(e),s=this.normal.applyMatrix3(n).normalize();return this.constant=-i.dot(s),this}translate(e){return this.constant-=e.dot(this.normal),this}equals(e){return e.normal.equals(this.normal)&&e.constant===this.constant}clone(){return new this.constructor().copy(this)}},as=new Si,$0=new Ue(.5,.5),Fl=new L,Gr=class{constructor(e=new wn,t=new wn,n=new wn,i=new wn,s=new wn,a=new wn){this.planes=[e,t,n,i,s,a]}set(e,t,n,i,s,a){let o=this.planes;return o[0].copy(e),o[1].copy(t),o[2].copy(n),o[3].copy(i),o[4].copy(s),o[5].copy(a),this}copy(e){let t=this.planes;for(let n=0;n<6;n++)t[n].copy(e.planes[n]);return this}setFromProjectionMatrix(e,t=2e3,n=!1){let i=this.planes,s=e.elements,a=s[0],o=s[1],c=s[2],l=s[3],d=s[4],p=s[5],v=s[6],_=s[7],M=s[8],x=s[9],u=s[10],f=s[11],g=s[12],E=s[13],T=s[14],C=s[15];if(i[0].setComponents(l-a,_-d,f-M,C-g).normalize(),i[1].setComponents(l+a,_+d,f+M,C+g).normalize(),i[2].setComponents(l+o,_+p,f+x,C+E).normalize(),i[3].setComponents(l-o,_-p,f-x,C-E).normalize(),n)i[4].setComponents(c,v,u,T).normalize(),i[5].setComponents(l-c,_-v,f-u,C-T).normalize();else if(i[4].setComponents(l-c,_-v,f-u,C-T).normalize(),t===br)i[5].setComponents(l+c,_+v,f+u,C+T).normalize();else{if(t!==la)throw new Error("THREE.Frustum.setFromProjectionMatrix(): Invalid coordinate system: "+t);i[5].setComponents(c,v,u,T).normalize()}return this}intersectsObject(e){if(e.boundingSphere!==void 0)e.boundingSphere===null&&e.computeBoundingSphere(),as.copy(e.boundingSphere).applyMatrix4(e.matrixWorld);else{let t=e.geometry;t.boundingSphere===null&&t.computeBoundingSphere(),as.copy(t.boundingSphere).applyMatrix4(e.matrixWorld)}return this.intersectsSphere(as)}intersectsSprite(e){as.center.set(0,0,0);let t=$0.distanceTo(e.center);return as.radius=.7071067811865476+t,as.applyMatrix4(e.matrixWorld),this.intersectsSphere(as)}intersectsSphere(e){let t=this.planes,n=e.center,i=-e.radius;for(let s=0;s<6;s++)if(t[s].distanceToPoint(n)<i)return!1;return!0}intersectsBox(e){let t=this.planes;for(let n=0;n<6;n++){let i=t[n];if(Fl.x=i.normal.x>0?e.max.x:e.min.x,Fl.y=i.normal.y>0?e.max.y:e.min.y,Fl.z=i.normal.z>0?e.max.z:e.min.z,i.distanceToPoint(Fl)<0)return!1}return!0}containsPoint(e){let t=this.planes;for(let n=0;n<6;n++)if(t[n].distanceToPoint(e)<0)return!1;return!0}clone(){return new this.constructor().copy(this)}},Vi=new ct,Wi=new Gr,sc=class r{constructor(){this.coordinateSystem=br}intersectsObject(e,t){if(!t.isArrayCamera||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Vi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Wi.setFromProjectionMatrix(Vi,i.coordinateSystem,i.reversedDepth),Wi.intersectsObject(e))return!0}return!1}intersectsSprite(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Vi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Wi.setFromProjectionMatrix(Vi,i.coordinateSystem,i.reversedDepth),Wi.intersectsSprite(e))return!0}return!1}intersectsSphere(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Vi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Wi.setFromProjectionMatrix(Vi,i.coordinateSystem,i.reversedDepth),Wi.intersectsSphere(e))return!0}return!1}intersectsBox(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Vi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Wi.setFromProjectionMatrix(Vi,i.coordinateSystem,i.reversedDepth),Wi.intersectsBox(e))return!0}return!1}containsPoint(e,t){if(!t||!t.cameras||t.cameras.length===0)return!1;for(let n=0;n<t.cameras.length;n++){let i=t.cameras[n];if(Vi.multiplyMatrices(i.projectionMatrix,i.matrixWorldInverse),Wi.setFromProjectionMatrix(Vi,i.coordinateSystem,i.reversedDepth),Wi.containsPoint(e))return!0}return!1}clone(){return new r}};var yu=class{constructor(){this.index=0,this.pool=[],this.list=[]}push(e,t,n,i){let s=this.pool,a=this.list;this.index>=s.length&&s.push({start:-1,count:-1,z:-1,index:-1});let o=s[this.index];a.push(o),this.index++,o.start=e,o.count=t,o.z=n,o.index=i}reset(){this.list.length=0,this.index=0}},Hv=new ct,Gv=new We(1,1,1),Vv=new Gr,Wv=new sc,jv=new Rn,Xv=new Si,qv=new L,Yv=new L,Zv=new L,Jv=new yu,Kv=new Dt;var Sr=class extends Li{constructor(e){super(),this.isLineBasicMaterial=!0,this.type="LineBasicMaterial",this.color=new We(16777215),this.map=null,this.linewidth=1,this.linecap="round",this.linejoin="round",this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.linewidth=e.linewidth,this.linecap=e.linecap,this.linejoin=e.linejoin,this.fog=e.fog,this}},ac=new L,oc=new L,hf=new ct,ro=new Yi,Bl=new Si,ou=new L,uf=new L,cs=class extends hn{constructor(e=new Lt,t=new Sr){super(),this.isLine=!0,this.type="Line",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[0];for(let i=1,s=t.count;i<s;i++)ac.fromBufferAttribute(t,i-1),oc.fromBufferAttribute(t,i),n[i]=n[i-1],n[i]+=ac.distanceTo(oc);e.setAttribute("lineDistance",new nt(n,1))}else dt("Line.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Line.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),Bl.copy(n.boundingSphere),Bl.applyMatrix4(i),Bl.radius+=s,e.ray.intersectsSphere(Bl)===!1)return;hf.copy(i).invert(),ro.copy(e.ray).applyMatrix4(hf);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),c=o*o,l=this.isLineSegments?2:1,d=n.index,p=n.attributes.position;if(d!==null){let v=Math.max(0,a.start),_=Math.min(d.count,a.start+a.count);for(let M=v,x=_-1;M<x;M+=l){let u=d.getX(M),f=d.getX(M+1),g=zl(this,e,ro,c,u,f,M);g&&t.push(g)}if(this.isLineLoop){let M=d.getX(_-1),x=d.getX(v),u=zl(this,e,ro,c,M,x,_-1);u&&t.push(u)}}else{let v=Math.max(0,a.start),_=Math.min(p.count,a.start+a.count);for(let M=v,x=_-1;M<x;M+=l){let u=zl(this,e,ro,c,M,M+1,M);u&&t.push(u)}if(this.isLineLoop){let M=zl(this,e,ro,c,_-1,v,_-1);M&&t.push(M)}}}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function zl(r,e,t,n,i,s,a){let o=r.geometry.attributes.position;if(ac.fromBufferAttribute(o,i),oc.fromBufferAttribute(o,s),t.distanceSqToSegment(ac,oc,ou,uf)>n)return;ou.applyMatrix4(r.matrixWorld);let c=e.ray.origin.distanceTo(ou);return c<e.near||c>e.far?void 0:{distance:c,point:uf.clone().applyMatrix4(r.matrixWorld),index:a,face:null,faceIndex:null,barycoord:null,object:r}}var df=new L,pf=new L,yo=class extends cs{constructor(e,t){super(e,t),this.isLineSegments=!0,this.type="LineSegments"}computeLineDistances(){let e=this.geometry;if(e.index===null){let t=e.attributes.position,n=[];for(let i=0,s=t.count;i<s;i+=2)df.fromBufferAttribute(t,i),pf.fromBufferAttribute(t,i+1),n[i]=i===0?0:n[i-1],n[i+1]=n[i]+df.distanceTo(pf);e.setAttribute("lineDistance",new nt(n,1))}else dt("LineSegments.computeLineDistances(): Computation only possible with non-indexed BufferGeometry.");return this}};var Vr=class extends Li{constructor(e){super(),this.isPointsMaterial=!0,this.type="PointsMaterial",this.color=new We(16777215),this.map=null,this.alphaMap=null,this.size=1,this.sizeAttenuation=!0,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.alphaMap=e.alphaMap,this.size=e.size,this.sizeAttenuation=e.sizeAttenuation,this.fog=e.fog,this}},ff=new ct,Mu=new Yi,kl=new Si,Hl=new L,hs=class extends hn{constructor(e=new Lt,t=new Vr){super(),this.isPoints=!0,this.type="Points",this.geometry=e,this.material=t,this.morphTargetDictionary=void 0,this.morphTargetInfluences=void 0,this.updateMorphTargets()}copy(e,t){return super.copy(e,t),this.material=Array.isArray(e.material)?e.material.slice():e.material,this.geometry=e.geometry,this}raycast(e,t){let n=this.geometry,i=this.matrixWorld,s=e.params.Points.threshold,a=n.drawRange;if(n.boundingSphere===null&&n.computeBoundingSphere(),kl.copy(n.boundingSphere),kl.applyMatrix4(i),kl.radius+=s,e.ray.intersectsSphere(kl)===!1)return;ff.copy(i).invert(),Mu.copy(e.ray).applyMatrix4(ff);let o=s/((this.scale.x+this.scale.y+this.scale.z)/3),c=o*o,l=n.index,d=n.attributes.position;if(l!==null)for(let p=Math.max(0,a.start),v=Math.min(l.count,a.start+a.count);p<v;p++){let _=l.getX(p);Hl.fromBufferAttribute(d,_),mf(Hl,_,c,i,e,t,this)}else for(let p=Math.max(0,a.start),v=Math.min(d.count,a.start+a.count);p<v;p++)Hl.fromBufferAttribute(d,p),mf(Hl,p,c,i,e,t,this)}updateMorphTargets(){let e=this.geometry.morphAttributes,t=Object.keys(e);if(t.length>0){let n=e[t[0]];if(n!==void 0){this.morphTargetInfluences=[],this.morphTargetDictionary={};for(let i=0,s=n.length;i<s;i++){let a=n[i].name||String(i);this.morphTargetInfluences.push(0),this.morphTargetDictionary[a]=i}}}}};function mf(r,e,t,n,i,s,a){let o=Mu.distanceSqToPoint(r);if(o<t){let c=new L;Mu.closestPointToPoint(r,c),c.applyMatrix4(n);let l=i.ray.origin.distanceTo(c);if(l<i.near||l>i.far)return;s.push({distance:l,distanceToRay:Math.sqrt(o),point:c,index:e,face:null,faceIndex:null,barycoord:null,object:a})}}var Mo=class extends Fn{constructor(e=[],t=301,n,i,s,a,o,c,l,d){super(e,t,n,i,s,a,o,c,l,d),this.isCubeTexture=!0,this.flipY=!1}get images(){return this.image}set images(e){this.image=e}},ci=class extends Fn{constructor(e,t,n,i,s,a,o,c,l){super(e,t,n,i,s,a,o,c,l),this.isCanvasTexture=!0,this.needsUpdate=!0}},Zi=class extends Fn{constructor(e,t,n=1014,i,s,a,o=1003,c=1003,l,d=1026,p=1){if(d!==Jr&&d!==1027)throw new Error("DepthTexture format must be either THREE.DepthFormat or THREE.DepthStencilFormat");super({width:e,height:t,depth:p},i,s,a,o,c,d,n,l),this.isDepthTexture=!0,this.flipY=!1,this.generateMipmaps=!1,this.compareFunction=null}copy(e){return super.copy(e),this.source=new da(Object.assign({},e.image)),this.compareFunction=e.compareFunction,this}toJSON(e){let t=super.toJSON(e);return this.compareFunction!==null&&(t.compareFunction=this.compareFunction),t}},lc=class extends Zi{constructor(e,t=1014,n=301,i,s,a=1003,o=1003,c,l=1026){let d={width:e,height:e,depth:1},p=[d,d,d,d,d,d];super(e,e,t,n,i,s,a,o,c,l),this.image=p,this.isCubeDepthTexture=!0,this.isCubeTexture=!0}get images(){return this.image}set images(e){this.image=e}},bo=class extends Fn{constructor(e=null){super(),this.sourceTexture=e,this.isExternalTexture=!0}copy(e){return super.copy(e),this.sourceTexture=e.sourceTexture,this}},Pn=class r extends Lt{constructor(e=1,t=1,n=1,i=1,s=1,a=1){super(),this.type="BoxGeometry",this.parameters={width:e,height:t,depth:n,widthSegments:i,heightSegments:s,depthSegments:a};let o=this;i=Math.floor(i),s=Math.floor(s),a=Math.floor(a);let c=[],l=[],d=[],p=[],v=0,_=0;function M(x,u,f,g,E,T,C,P,k,G,O){let Y=T/k,re=C/G,ne=T/2,ee=C/2,ie=P/2,ce=k+1,ue=G+1,oe=0,ve=0,Se=new L;for(let ke=0;ke<ue;ke++){let Fe=ke*re-ee;for(let me=0;me<ce;me++){let Te=me*Y-ne;Se[x]=Te*g,Se[u]=Fe*E,Se[f]=ie,l.push(Se.x,Se.y,Se.z),Se[x]=0,Se[u]=0,Se[f]=P>0?1:-1,d.push(Se.x,Se.y,Se.z),p.push(me/k),p.push(1-ke/G),oe+=1}}for(let ke=0;ke<G;ke++)for(let Fe=0;Fe<k;Fe++){let me=v+Fe+ce*ke,Te=v+Fe+ce*(ke+1),Le=v+(Fe+1)+ce*(ke+1),Ne=v+(Fe+1)+ce*ke;c.push(me,Te,Ne),c.push(Te,Le,Ne),ve+=6}o.addGroup(_,ve,O),_+=ve,v+=oe}M("z","y","x",-1,-1,n,t,e,a,s,0),M("z","y","x",1,-1,n,t,-e,a,s,1),M("x","z","y",1,1,e,n,t,i,a,2),M("x","z","y",1,-1,e,n,-t,i,a,3),M("x","y","z",1,-1,e,t,n,i,s,4),M("x","y","z",-1,-1,e,t,-n,i,s,5),this.setIndex(c),this.setAttribute("position",new nt(l,3)),this.setAttribute("normal",new nt(d,3)),this.setAttribute("uv",new nt(p,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.depth,e.widthSegments,e.heightSegments,e.depthSegments)}},cc=class r extends Lt{constructor(e=1,t=1,n=4,i=8,s=1){super(),this.type="CapsuleGeometry",this.parameters={radius:e,height:t,capSegments:n,radialSegments:i,heightSegments:s},t=Math.max(0,t),n=Math.max(1,Math.floor(n)),i=Math.max(3,Math.floor(i)),s=Math.max(1,Math.floor(s));let a=[],o=[],c=[],l=[],d=t/2,p=Math.PI/2*e,v=t,_=2*p+v,M=2*n+s,x=i+1,u=new L,f=new L;for(let g=0;g<=M;g++){let E=0,T=0,C=0,P=0;if(g<=n){let O=g/n,Y=O*Math.PI/2;T=-d-e*Math.cos(Y),C=e*Math.sin(Y),P=-e*Math.cos(Y),E=O*p}else if(g<=n+s){let O=(g-n)/s;T=O*t-d,C=e,P=0,E=p+O*v}else{let O=(g-n-s)/n,Y=O*Math.PI/2;T=d+e*Math.sin(Y),C=e*Math.cos(Y),P=e*Math.sin(Y),E=p+v+O*p}let k=Math.max(0,Math.min(1,E/_)),G=0;g===0?G=.5/i:g===M&&(G=-.5/i);for(let O=0;O<=i;O++){let Y=O/i,re=Y*Math.PI*2,ne=Math.sin(re),ee=Math.cos(re);f.x=-C*ee,f.y=T,f.z=C*ne,o.push(f.x,f.y,f.z),u.set(-C*ee,P,C*ne),u.normalize(),c.push(u.x,u.y,u.z),l.push(Y+G,k)}if(g>0){let O=(g-1)*x;for(let Y=0;Y<i;Y++){let re=O+Y,ne=O+Y+1,ee=g*x+Y,ie=g*x+Y+1;a.push(re,ne,ee),a.push(ne,ie,ee)}}}this.setIndex(a),this.setAttribute("position",new nt(o,3)),this.setAttribute("normal",new nt(c,3)),this.setAttribute("uv",new nt(l,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.height,e.capSegments,e.radialSegments,e.heightSegments)}},hc=class r extends Lt{constructor(e=1,t=32,n=0,i=2*Math.PI){super(),this.type="CircleGeometry",this.parameters={radius:e,segments:t,thetaStart:n,thetaLength:i},t=Math.max(3,t);let s=[],a=[],o=[],c=[],l=new L,d=new Ue;a.push(0,0,0),o.push(0,0,1),c.push(.5,.5);for(let p=0,v=3;p<=t;p++,v+=3){let _=n+p/t*i;l.x=e*Math.cos(_),l.y=e*Math.sin(_),a.push(l.x,l.y,l.z),o.push(0,0,1),d.x=(a[v]/e+1)/2,d.y=(a[v+1]/e+1)/2,c.push(d.x,d.y)}for(let p=1;p<=t;p++)s.push(p,p+1,0);this.setIndex(s),this.setAttribute("position",new nt(a,3)),this.setAttribute("normal",new nt(o,3)),this.setAttribute("uv",new nt(c,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.segments,e.thetaStart,e.thetaLength)}},So=class r extends Lt{constructor(e=1,t=1,n=1,i=32,s=1,a=!1,o=0,c=2*Math.PI){super(),this.type="CylinderGeometry",this.parameters={radiusTop:e,radiusBottom:t,height:n,radialSegments:i,heightSegments:s,openEnded:a,thetaStart:o,thetaLength:c};let l=this;i=Math.floor(i),s=Math.floor(s);let d=[],p=[],v=[],_=[],M=0,x=[],u=n/2,f=0;function g(E){let T=M,C=new Ue,P=new L,k=0,G=E===!0?e:t,O=E===!0?1:-1;for(let re=1;re<=i;re++)p.push(0,u*O,0),v.push(0,O,0),_.push(.5,.5),M++;let Y=M;for(let re=0;re<=i;re++){let ne=re/i*c+o,ee=Math.cos(ne),ie=Math.sin(ne);P.x=G*ie,P.y=u*O,P.z=G*ee,p.push(P.x,P.y,P.z),v.push(0,O,0),C.x=.5*ee+.5,C.y=.5*ie*O+.5,_.push(C.x,C.y),M++}for(let re=0;re<i;re++){let ne=T+re,ee=Y+re;E===!0?d.push(ee,ee+1,ne):d.push(ee+1,ee,ne),k+=3}l.addGroup(f,k,E===!0?1:2),f+=k}(function(){let E=new L,T=new L,C=0,P=(t-e)/n;for(let k=0;k<=s;k++){let G=[],O=k/s,Y=O*(t-e)+e;for(let re=0;re<=i;re++){let ne=re/i,ee=ne*c+o,ie=Math.sin(ee),ce=Math.cos(ee);T.x=Y*ie,T.y=-O*n+u,T.z=Y*ce,p.push(T.x,T.y,T.z),E.set(ie,P,ce).normalize(),v.push(E.x,E.y,E.z),_.push(ne,1-O),G.push(M++)}x.push(G)}for(let k=0;k<i;k++)for(let G=0;G<s;G++){let O=x[G][k],Y=x[G+1][k],re=x[G+1][k+1],ne=x[G][k+1];(e>0||G!==0)&&(d.push(O,Y,ne),C+=3),(t>0||G!==s-1)&&(d.push(Y,re,ne),C+=3)}l.addGroup(f,C,0),f+=C})(),a===!1&&(e>0&&g(!0),t>0&&g(!1)),this.setIndex(d),this.setAttribute("position",new nt(p,3)),this.setAttribute("normal",new nt(v,3)),this.setAttribute("uv",new nt(_,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radiusTop,e.radiusBottom,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},uc=class r extends So{constructor(e=1,t=1,n=32,i=1,s=!1,a=0,o=2*Math.PI){super(0,e,t,n,i,s,a,o),this.type="ConeGeometry",this.parameters={radius:e,height:t,radialSegments:n,heightSegments:i,openEnded:s,thetaStart:a,thetaLength:o}}static fromJSON(e){return new r(e.radius,e.height,e.radialSegments,e.heightSegments,e.openEnded,e.thetaStart,e.thetaLength)}},Wr=class r extends Lt{constructor(e=[],t=[],n=1,i=0){super(),this.type="PolyhedronGeometry",this.parameters={vertices:e,indices:t,radius:n,detail:i};let s=[],a=[];function o(_,M,x,u){let f=u+1,g=[];for(let E=0;E<=f;E++){g[E]=[];let T=_.clone().lerp(x,E/f),C=M.clone().lerp(x,E/f),P=f-E;for(let k=0;k<=P;k++)g[E][k]=k===0&&E===f?T:T.clone().lerp(C,k/P)}for(let E=0;E<f;E++)for(let T=0;T<2*(f-E)-1;T++){let C=Math.floor(T/2);T%2==0?(c(g[E][C+1]),c(g[E+1][C]),c(g[E][C])):(c(g[E][C+1]),c(g[E+1][C+1]),c(g[E+1][C]))}}function c(_){s.push(_.x,_.y,_.z)}function l(_,M){let x=3*_;M.x=e[x+0],M.y=e[x+1],M.z=e[x+2]}function d(_,M,x,u){u<0&&_.x===1&&(a[M]=_.x-1),x.x===0&&x.z===0&&(a[M]=u/2/Math.PI+.5)}function p(_){return Math.atan2(_.z,-_.x)}function v(_){return Math.atan2(-_.y,Math.sqrt(_.x*_.x+_.z*_.z))}(function(_){let M=new L,x=new L,u=new L;for(let f=0;f<t.length;f+=3)l(t[f+0],M),l(t[f+1],x),l(t[f+2],u),o(M,x,u,_)})(i),function(_){let M=new L;for(let x=0;x<s.length;x+=3)M.x=s[x+0],M.y=s[x+1],M.z=s[x+2],M.normalize().multiplyScalar(_),s[x+0]=M.x,s[x+1]=M.y,s[x+2]=M.z}(n),function(){let _=new L;for(let M=0;M<s.length;M+=3){_.x=s[M+0],_.y=s[M+1],_.z=s[M+2];let x=p(_)/2/Math.PI+.5,u=v(_)/Math.PI+.5;a.push(x,1-u)}(function(){let M=new L,x=new L,u=new L,f=new L,g=new Ue,E=new Ue,T=new Ue;for(let C=0,P=0;C<s.length;C+=9,P+=6){M.set(s[C+0],s[C+1],s[C+2]),x.set(s[C+3],s[C+4],s[C+5]),u.set(s[C+6],s[C+7],s[C+8]),g.set(a[P+0],a[P+1]),E.set(a[P+2],a[P+3]),T.set(a[P+4],a[P+5]),f.copy(M).add(x).add(u).divideScalar(3);let k=p(f);d(g,P+0,M,k),d(E,P+2,x,k),d(T,P+4,u,k)}})(),function(){for(let M=0;M<a.length;M+=6){let x=a[M+0],u=a[M+2],f=a[M+4],g=Math.max(x,u,f),E=Math.min(x,u,f);g>.9&&E<.1&&(x<.2&&(a[M+0]+=1),u<.2&&(a[M+2]+=1),f<.2&&(a[M+4]+=1))}}()}(),this.setAttribute("position",new nt(s,3)),this.setAttribute("normal",new nt(s.slice(),3)),this.setAttribute("uv",new nt(a,2)),i===0?this.computeVertexNormals():this.normalizeNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.vertices,e.indices,e.radius,e.detail)}},dc=class r extends Wr{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2,i=1/n;super([-1,-1,-1,-1,-1,1,-1,1,-1,-1,1,1,1,-1,-1,1,-1,1,1,1,-1,1,1,1,0,-i,-n,0,-i,n,0,i,-n,0,i,n,-i,-n,0,-i,n,0,i,-n,0,i,n,0,-n,0,-i,n,0,-i,-n,0,i,n,0,i],[3,11,7,3,7,15,3,15,13,7,19,17,7,17,6,7,6,15,17,4,8,17,8,10,17,10,6,8,0,16,8,16,2,8,2,10,0,12,1,0,1,18,0,18,16,6,10,2,6,2,13,6,13,15,2,16,18,2,18,3,2,3,13,18,1,9,18,9,11,18,11,3,4,14,12,4,12,0,4,0,8,11,9,5,11,5,19,11,19,7,19,5,14,19,14,4,19,4,17,1,12,14,1,14,5,1,5,9],e,t),this.type="DodecahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Gl=new L,Vl=new L,lu=new L,Wl=new yr,pc=class extends Lt{constructor(e=null,t=1){if(super(),this.type="EdgesGeometry",this.parameters={geometry:e,thresholdAngle:t},e!==null){let i=Math.pow(10,4),s=Math.cos(sa*t),a=e.getIndex(),o=e.getAttribute("position"),c=a?a.count:o.count,l=[0,0,0],d=["a","b","c"],p=new Array(3),v={},_=[];for(let M=0;M<c;M+=3){a?(l[0]=a.getX(M),l[1]=a.getX(M+1),l[2]=a.getX(M+2)):(l[0]=M,l[1]=M+1,l[2]=M+2);let{a:x,b:u,c:f}=Wl;if(x.fromBufferAttribute(o,l[0]),u.fromBufferAttribute(o,l[1]),f.fromBufferAttribute(o,l[2]),Wl.getNormal(lu),p[0]=`${Math.round(x.x*i)},${Math.round(x.y*i)},${Math.round(x.z*i)}`,p[1]=`${Math.round(u.x*i)},${Math.round(u.y*i)},${Math.round(u.z*i)}`,p[2]=`${Math.round(f.x*i)},${Math.round(f.y*i)},${Math.round(f.z*i)}`,p[0]!==p[1]&&p[1]!==p[2]&&p[2]!==p[0])for(let g=0;g<3;g++){let E=(g+1)%3,T=p[g],C=p[E],P=Wl[d[g]],k=Wl[d[E]],G=`${T}_${C}`,O=`${C}_${T}`;O in v&&v[O]?(lu.dot(v[O].normal)<=s&&(_.push(P.x,P.y,P.z),_.push(k.x,k.y,k.z)),v[O]=null):G in v||(v[G]={index0:l[g],index1:l[E],normal:lu.clone()})}}for(let M in v)if(v[M]){let{index0:x,index1:u}=v[M];Gl.fromBufferAttribute(o,x),Vl.fromBufferAttribute(o,u),_.push(Gl.x,Gl.y,Gl.z),_.push(Vl.x,Vl.y,Vl.z)}this.setAttribute("position",new nt(_,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}},hi=class{constructor(){this.type="Curve",this.arcLengthDivisions=200,this.needsUpdate=!1,this.cacheArcLengths=null}getPoint(){dt("Curve: .getPoint() not implemented.")}getPointAt(e,t){let n=this.getUtoTmapping(e);return this.getPoint(n,t)}getPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return t}getSpacedPoints(e=5){let t=[];for(let n=0;n<=e;n++)t.push(this.getPointAt(n/e));return t}getLength(){let e=this.getLengths();return e[e.length-1]}getLengths(e=this.arcLengthDivisions){if(this.cacheArcLengths&&this.cacheArcLengths.length===e+1&&!this.needsUpdate)return this.cacheArcLengths;this.needsUpdate=!1;let t=[],n,i=this.getPoint(0),s=0;t.push(0);for(let a=1;a<=e;a++)n=this.getPoint(a/e),s+=n.distanceTo(i),t.push(s),i=n;return this.cacheArcLengths=t,t}updateArcLengths(){this.needsUpdate=!0,this.getLengths()}getUtoTmapping(e,t=null){let n=this.getLengths(),i=0,s=n.length,a;a=t||e*n[s-1];let o,c=0,l=s-1;for(;c<=l;)if(i=Math.floor(c+(l-c)/2),o=n[i]-a,o<0)c=i+1;else{if(!(o>0)){l=i;break}l=i-1}if(i=l,n[i]===a)return i/(s-1);let d=n[i];return(i+(a-d)/(n[i+1]-d))/(s-1)}getTangent(e,t){let i=e-1e-4,s=e+1e-4;i<0&&(i=0),s>1&&(s=1);let a=this.getPoint(i),o=this.getPoint(s),c=t||(a.isVector2?new Ue:new L);return c.copy(o).sub(a).normalize(),c}getTangentAt(e,t){let n=this.getUtoTmapping(e);return this.getTangent(n,t)}computeFrenetFrames(e,t=!1){let n=new L,i=[],s=[],a=[],o=new L,c=new ct;for(let _=0;_<=e;_++){let M=_/e;i[_]=this.getTangentAt(M,new L)}s[0]=new L,a[0]=new L;let l=Number.MAX_VALUE,d=Math.abs(i[0].x),p=Math.abs(i[0].y),v=Math.abs(i[0].z);d<=l&&(l=d,n.set(1,0,0)),p<=l&&(l=p,n.set(0,1,0)),v<=l&&n.set(0,0,1),o.crossVectors(i[0],n).normalize(),s[0].crossVectors(i[0],o),a[0].crossVectors(i[0],s[0]);for(let _=1;_<=e;_++){if(s[_]=s[_-1].clone(),a[_]=a[_-1].clone(),o.crossVectors(i[_-1],i[_]),o.length()>Number.EPSILON){o.normalize();let M=Math.acos(Et(i[_-1].dot(i[_]),-1,1));s[_].applyMatrix4(c.makeRotationAxis(o,M))}a[_].crossVectors(i[_],s[_])}if(t===!0){let _=Math.acos(Et(s[0].dot(s[e]),-1,1));_/=e,i[0].dot(o.crossVectors(s[0],s[e]))>0&&(_=-_);for(let M=1;M<=e;M++)s[M].applyMatrix4(c.makeRotationAxis(i[M],_*M)),a[M].crossVectors(i[M],s[M])}return{tangents:i,normals:s,binormals:a}}clone(){return new this.constructor().copy(this)}copy(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}toJSON(){let e={metadata:{version:4.7,type:"Curve",generator:"Curve.toJSON"}};return e.arcLengthDivisions=this.arcLengthDivisions,e.type=this.type,e}fromJSON(e){return this.arcLengthDivisions=e.arcLengthDivisions,this}},ma=class extends hi{constructor(e=0,t=0,n=1,i=1,s=0,a=2*Math.PI,o=!1,c=0){super(),this.isEllipseCurve=!0,this.type="EllipseCurve",this.aX=e,this.aY=t,this.xRadius=n,this.yRadius=i,this.aStartAngle=s,this.aEndAngle=a,this.aClockwise=o,this.aRotation=c}getPoint(e,t=new Ue){let n=t,i=2*Math.PI,s=this.aEndAngle-this.aStartAngle,a=Math.abs(s)<Number.EPSILON;for(;s<0;)s+=i;for(;s>i;)s-=i;s<Number.EPSILON&&(s=a?0:i),this.aClockwise!==!0||a||(s===i?s=-i:s-=i);let o=this.aStartAngle+e*s,c=this.aX+this.xRadius*Math.cos(o),l=this.aY+this.yRadius*Math.sin(o);if(this.aRotation!==0){let d=Math.cos(this.aRotation),p=Math.sin(this.aRotation),v=c-this.aX,_=l-this.aY;c=v*d-_*p+this.aX,l=v*p+_*d+this.aY}return n.set(c,l)}copy(e){return super.copy(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}toJSON(){let e=super.toJSON();return e.aX=this.aX,e.aY=this.aY,e.xRadius=this.xRadius,e.yRadius=this.yRadius,e.aStartAngle=this.aStartAngle,e.aEndAngle=this.aEndAngle,e.aClockwise=this.aClockwise,e.aRotation=this.aRotation,e}fromJSON(e){return super.fromJSON(e),this.aX=e.aX,this.aY=e.aY,this.xRadius=e.xRadius,this.yRadius=e.yRadius,this.aStartAngle=e.aStartAngle,this.aEndAngle=e.aEndAngle,this.aClockwise=e.aClockwise,this.aRotation=e.aRotation,this}},fc=class extends ma{constructor(e,t,n,i,s,a){super(e,t,n,n,i,s,a),this.isArcCurve=!0,this.type="ArcCurve"}};function Id(){let r=0,e=0,t=0,n=0;function i(s,a,o,c){r=s,e=o,t=-3*s+3*a-2*o-c,n=2*s-2*a+o+c}return{initCatmullRom:function(s,a,o,c,l){i(a,o,l*(o-s),l*(c-a))},initNonuniformCatmullRom:function(s,a,o,c,l,d,p){let v=(a-s)/l-(o-s)/(l+d)+(o-a)/d,_=(o-a)/d-(c-a)/(d+p)+(c-o)/p;v*=d,_*=d,i(a,o,v,_)},calc:function(s){let a=s*s;return r+e*s+t*a+n*(a*s)}}}var jl=new L,cu=new Id,hu=new Id,uu=new Id,us=class extends hi{constructor(e=[],t=!1,n="centripetal",i=.5){super(),this.isCatmullRomCurve3=!0,this.type="CatmullRomCurve3",this.points=e,this.closed=t,this.curveType=n,this.tension=i}getPoint(e,t=new L){let n=t,i=this.points,s=i.length,a=(s-(this.closed?0:1))*e,o,c,l=Math.floor(a),d=a-l;this.closed?l+=l>0?0:(Math.floor(Math.abs(l)/s)+1)*s:d===0&&l===s-1&&(l=s-2,d=1),this.closed||l>0?o=i[(l-1)%s]:(jl.subVectors(i[0],i[1]).add(i[0]),o=jl);let p=i[l%s],v=i[(l+1)%s];if(this.closed||l+2<s?c=i[(l+2)%s]:(jl.subVectors(i[s-1],i[s-2]).add(i[s-1]),c=jl),this.curveType==="centripetal"||this.curveType==="chordal"){let _=this.curveType==="chordal"?.5:.25,M=Math.pow(o.distanceToSquared(p),_),x=Math.pow(p.distanceToSquared(v),_),u=Math.pow(v.distanceToSquared(c),_);x<1e-4&&(x=1),M<1e-4&&(M=x),u<1e-4&&(u=x),cu.initNonuniformCatmullRom(o.x,p.x,v.x,c.x,M,x,u),hu.initNonuniformCatmullRom(o.y,p.y,v.y,c.y,M,x,u),uu.initNonuniformCatmullRom(o.z,p.z,v.z,c.z,M,x,u)}else this.curveType==="catmullrom"&&(cu.initCatmullRom(o.x,p.x,v.x,c.x,this.tension),hu.initCatmullRom(o.y,p.y,v.y,c.y,this.tension),uu.initCatmullRom(o.z,p.z,v.z,c.z,this.tension));return n.set(cu.calc(d),hu.calc(d),uu.calc(d)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e.closed=this.closed,e.curveType=this.curveType,e.tension=this.tension,e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new L().fromArray(i))}return this.closed=e.closed,this.curveType=e.curveType,this.tension=e.tension,this}};function gf(r,e,t,n,i){let s=.5*(n-e),a=.5*(i-t),o=r*r;return(2*t-2*n+s+a)*(r*o)+(-3*t+3*n-2*s-a)*o+s*r+t}function oo(r,e,t,n){return function(i,s){let a=1-i;return a*a*s}(r,e)+function(i,s){return 2*(1-i)*i*s}(r,t)+function(i,s){return i*i*s}(r,n)}function lo(r,e,t,n,i){return function(s,a){let o=1-s;return o*o*o*a}(r,e)+function(s,a){let o=1-s;return 3*o*o*s*a}(r,t)+function(s,a){return 3*(1-s)*s*s*a}(r,n)+function(s,a){return s*s*s*a}(r,i)}var Eo=class extends hi{constructor(e=new Ue,t=new Ue,n=new Ue,i=new Ue){super(),this.isCubicBezierCurve=!0,this.type="CubicBezierCurve",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new Ue){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(lo(e,i.x,s.x,a.x,o.x),lo(e,i.y,s.y,a.y,o.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},mc=class extends hi{constructor(e=new L,t=new L,n=new L,i=new L){super(),this.isCubicBezierCurve3=!0,this.type="CubicBezierCurve3",this.v0=e,this.v1=t,this.v2=n,this.v3=i}getPoint(e,t=new L){let n=t,i=this.v0,s=this.v1,a=this.v2,o=this.v3;return n.set(lo(e,i.x,s.x,a.x,o.x),lo(e,i.y,s.y,a.y,o.y),lo(e,i.z,s.z,a.z,o.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this.v3.copy(e.v3),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e.v3=this.v3.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this.v3.fromArray(e.v3),this}},To=class extends hi{constructor(e=new Ue,t=new Ue){super(),this.isLineCurve=!0,this.type="LineCurve",this.v1=e,this.v2=t}getPoint(e,t=new Ue){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new Ue){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},gc=class extends hi{constructor(e=new L,t=new L){super(),this.isLineCurve3=!0,this.type="LineCurve3",this.v1=e,this.v2=t}getPoint(e,t=new L){let n=t;return e===1?n.copy(this.v2):(n.copy(this.v2).sub(this.v1),n.multiplyScalar(e).add(this.v1)),n}getPointAt(e,t){return this.getPoint(e,t)}getTangent(e,t=new L){return t.subVectors(this.v2,this.v1).normalize()}getTangentAt(e,t){return this.getTangent(e,t)}copy(e){return super.copy(e),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},wo=class extends hi{constructor(e=new Ue,t=new Ue,n=new Ue){super(),this.isQuadraticBezierCurve=!0,this.type="QuadraticBezierCurve",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new Ue){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(oo(e,i.x,s.x,a.x),oo(e,i.y,s.y,a.y)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},ds=class extends hi{constructor(e=new L,t=new L,n=new L){super(),this.isQuadraticBezierCurve3=!0,this.type="QuadraticBezierCurve3",this.v0=e,this.v1=t,this.v2=n}getPoint(e,t=new L){let n=t,i=this.v0,s=this.v1,a=this.v2;return n.set(oo(e,i.x,s.x,a.x),oo(e,i.y,s.y,a.y),oo(e,i.z,s.z,a.z)),n}copy(e){return super.copy(e),this.v0.copy(e.v0),this.v1.copy(e.v1),this.v2.copy(e.v2),this}toJSON(){let e=super.toJSON();return e.v0=this.v0.toArray(),e.v1=this.v1.toArray(),e.v2=this.v2.toArray(),e}fromJSON(e){return super.fromJSON(e),this.v0.fromArray(e.v0),this.v1.fromArray(e.v1),this.v2.fromArray(e.v2),this}},Ao=class extends hi{constructor(e=[]){super(),this.isSplineCurve=!0,this.type="SplineCurve",this.points=e}getPoint(e,t=new Ue){let n=t,i=this.points,s=(i.length-1)*e,a=Math.floor(s),o=s-a,c=i[a===0?a:a-1],l=i[a],d=i[a>i.length-2?i.length-1:a+1],p=i[a>i.length-3?i.length-1:a+2];return n.set(gf(o,c.x,l.x,d.x,p.x),gf(o,c.y,l.y,d.y,p.y)),n}copy(e){super.copy(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.points=[];for(let t=0,n=this.points.length;t<n;t++){let i=this.points[t];e.points.push(i.toArray())}return e}fromJSON(e){super.fromJSON(e),this.points=[];for(let t=0,n=e.points.length;t<n;t++){let i=e.points[t];this.points.push(new Ue().fromArray(i))}return this}},vc=Object.freeze({__proto__:null,ArcCurve:fc,CatmullRomCurve3:us,CubicBezierCurve:Eo,CubicBezierCurve3:mc,EllipseCurve:ma,LineCurve:To,LineCurve3:gc,QuadraticBezierCurve:wo,QuadraticBezierCurve3:ds,SplineCurve:Ao}),_c=class extends hi{constructor(){super(),this.type="CurvePath",this.curves=[],this.autoClose=!1}add(e){this.curves.push(e)}closePath(){let e=this.curves[0].getPoint(0),t=this.curves[this.curves.length-1].getPoint(1);if(!e.equals(t)){let n=e.isVector2===!0?"LineCurve":"LineCurve3";this.curves.push(new vc[n](t,e))}return this}getPoint(e,t){let n=e*this.getLength(),i=this.getCurveLengths(),s=0;for(;s<i.length;){if(i[s]>=n){let a=i[s]-n,o=this.curves[s],c=o.getLength(),l=c===0?0:1-a/c;return o.getPointAt(l,t)}s++}return null}getLength(){let e=this.getCurveLengths();return e[e.length-1]}updateArcLengths(){this.needsUpdate=!0,this.cacheLengths=null,this.getCurveLengths()}getCurveLengths(){if(this.cacheLengths&&this.cacheLengths.length===this.curves.length)return this.cacheLengths;let e=[],t=0;for(let n=0,i=this.curves.length;n<i;n++)t+=this.curves[n].getLength(),e.push(t);return this.cacheLengths=e,e}getSpacedPoints(e=40){let t=[];for(let n=0;n<=e;n++)t.push(this.getPoint(n/e));return this.autoClose&&t.push(t[0]),t}getPoints(e=12){let t=[],n;for(let i=0,s=this.curves;i<s.length;i++){let a=s[i],o=a.isEllipseCurve?2*e:a.isLineCurve||a.isLineCurve3?1:a.isSplineCurve?e*a.points.length:e,c=a.getPoints(o);for(let l=0;l<c.length;l++){let d=c[l];n&&n.equals(d)||(t.push(d),n=d)}}return this.autoClose&&t.length>1&&!t[t.length-1].equals(t[0])&&t.push(t[0]),t}copy(e){super.copy(e),this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(i.clone())}return this.autoClose=e.autoClose,this}toJSON(){let e=super.toJSON();e.autoClose=this.autoClose,e.curves=[];for(let t=0,n=this.curves.length;t<n;t++){let i=this.curves[t];e.curves.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.autoClose=e.autoClose,this.curves=[];for(let t=0,n=e.curves.length;t<n;t++){let i=e.curves[t];this.curves.push(new vc[i.type]().fromJSON(i))}return this}},Co=class extends _c{constructor(e){super(),this.type="Path",this.currentPoint=new Ue,e&&this.setFromPoints(e)}setFromPoints(e){this.moveTo(e[0].x,e[0].y);for(let t=1,n=e.length;t<n;t++)this.lineTo(e[t].x,e[t].y);return this}moveTo(e,t){return this.currentPoint.set(e,t),this}lineTo(e,t){let n=new To(this.currentPoint.clone(),new Ue(e,t));return this.curves.push(n),this.currentPoint.set(e,t),this}quadraticCurveTo(e,t,n,i){let s=new wo(this.currentPoint.clone(),new Ue(e,t),new Ue(n,i));return this.curves.push(s),this.currentPoint.set(n,i),this}bezierCurveTo(e,t,n,i,s,a){let o=new Eo(this.currentPoint.clone(),new Ue(e,t),new Ue(n,i),new Ue(s,a));return this.curves.push(o),this.currentPoint.set(s,a),this}splineThru(e){let t=[this.currentPoint.clone()].concat(e),n=new Ao(t);return this.curves.push(n),this.currentPoint.copy(e[e.length-1]),this}arc(e,t,n,i,s,a){let o=this.currentPoint.x,c=this.currentPoint.y;return this.absarc(e+o,t+c,n,i,s,a),this}absarc(e,t,n,i,s,a){return this.absellipse(e,t,n,n,i,s,a),this}ellipse(e,t,n,i,s,a,o,c){let l=this.currentPoint.x,d=this.currentPoint.y;return this.absellipse(e+l,t+d,n,i,s,a,o,c),this}absellipse(e,t,n,i,s,a,o,c){let l=new ma(e,t,n,i,s,a,o,c);if(this.curves.length>0){let p=l.getPoint(0);p.equals(this.currentPoint)||this.lineTo(p.x,p.y)}this.curves.push(l);let d=l.getPoint(1);return this.currentPoint.copy(d),this}copy(e){return super.copy(e),this.currentPoint.copy(e.currentPoint),this}toJSON(){let e=super.toJSON();return e.currentPoint=this.currentPoint.toArray(),e}fromJSON(e){return super.fromJSON(e),this.currentPoint.fromArray(e.currentPoint),this}},Ro=class extends Co{constructor(e){super(e),this.uuid=bs(),this.type="Shape",this.holes=[]}getPointsHoles(e){let t=[];for(let n=0,i=this.holes.length;n<i;n++)t[n]=this.holes[n].getPoints(e);return t}extractPoints(e){return{shape:this.getPoints(e),holes:this.getPointsHoles(e)}}copy(e){super.copy(e),this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(i.clone())}return this}toJSON(){let e=super.toJSON();e.uuid=this.uuid,e.holes=[];for(let t=0,n=this.holes.length;t<n;t++){let i=this.holes[t];e.holes.push(i.toJSON())}return e}fromJSON(e){super.fromJSON(e),this.uuid=e.uuid,this.holes=[];for(let t=0,n=e.holes.length;t<n;t++){let i=e.holes[t];this.holes.push(new Co().fromJSON(i))}return this}};function Q0(r,e,t=2){let n=e&&e.length,i=n?e[0]*t:r.length,s=vf(r,0,i,t,!0),a=[];if(!s||s.next===s.prev)return a;let o,c,l;if(n&&(s=function(d,p,v,_){let M=[];for(let x=0,u=p.length;x<u;x++){let f=vf(d,p[x]*_,x<u-1?p[x+1]*_:d.length,_,!1);f===f.next&&(f.steiner=!0),M.push(og(f))}M.sort(rg);for(let x=0;x<M.length;x++)v=sg(M[x],v);return v}(r,e,s,t)),r.length>80*t){o=r[0],c=r[1];let d=o,p=c;for(let v=t;v<i;v+=t){let _=r[v],M=r[v+1];_<o&&(o=_),M<c&&(c=M),_>d&&(d=_),M>p&&(p=M)}l=Math.max(d-o,p-c),l=l!==0?32767/l:0}return Po(s,a,t,o,c,l,0),a}function vf(r,e,t,n,i){let s;if(i===function(a,o,c,l){let d=0;for(let p=o,v=c-l;p<c;p+=l)d+=(a[v]-a[p])*(a[p+1]+a[v+1]),v=p;return d}(r,e,t,n)>0)for(let a=e;a<t;a+=n)s=_f(a/n|0,r[a],r[a+1],s);else for(let a=t-n;a>=e;a-=n)s=_f(a/n|0,r[a],r[a+1],s);return s&&ga(s,s.next)&&(Lo(s),s=s.next),s}function ps(r,e){if(!r)return r;e||(e=r);let t,n=r;do if(t=!1,n.steiner||!ga(n,n.next)&&nn(n.prev,n,n.next)!==0)n=n.next;else{if(Lo(n),n=e=n.prev,n===n.next)break;t=!0}while(t||n!==e);return e}function Po(r,e,t,n,i,s,a){if(!r)return;!a&&s&&function(c,l,d,p){let v=c;do v.z===0&&(v.z=bu(v.x,v.y,l,d,p)),v.prevZ=v.prev,v.nextZ=v.next,v=v.next;while(v!==c);v.prevZ.nextZ=null,v.prevZ=null,function(_){let M,x=1;do{let u,f=_;_=null;let g=null;for(M=0;f;){M++;let E=f,T=0;for(let P=0;P<x&&(T++,E=E.nextZ,E);P++);let C=x;for(;T>0||C>0&&E;)T!==0&&(C===0||!E||f.z<=E.z)?(u=f,f=f.nextZ,T--):(u=E,E=E.nextZ,C--),g?g.nextZ=u:_=u,u.prevZ=g,g=u;f=E}g.nextZ=null,x*=2}while(M>1)}(v)}(r,n,i,s);let o=r;for(;r.prev!==r.next;){let c=r.prev,l=r.next;if(s?tg(r,n,i,s):eg(r))e.push(c.i,r.i,l.i),Lo(r),r=l.next,o=l.next;else if((r=l)===o){a?a===1?Po(r=ng(ps(r),e),e,t,n,i,s,2):a===2&&ig(r,e,t,n,i,s):Po(ps(r),e,t,n,i,s,1);break}}}function eg(r){let e=r.prev,t=r,n=r.next;if(nn(e,t,n)>=0)return!1;let i=e.x,s=t.x,a=n.x,o=e.y,c=t.y,l=n.y,d=Math.min(i,s,a),p=Math.min(o,c,l),v=Math.max(i,s,a),_=Math.max(o,c,l),M=n.next;for(;M!==e;){if(M.x>=d&&M.x<=v&&M.y>=p&&M.y<=_&&so(i,o,s,c,a,l,M.x,M.y)&&nn(M.prev,M,M.next)>=0)return!1;M=M.next}return!0}function tg(r,e,t,n){let i=r.prev,s=r,a=r.next;if(nn(i,s,a)>=0)return!1;let o=i.x,c=s.x,l=a.x,d=i.y,p=s.y,v=a.y,_=Math.min(o,c,l),M=Math.min(d,p,v),x=Math.max(o,c,l),u=Math.max(d,p,v),f=bu(_,M,e,t,n),g=bu(x,u,e,t,n),E=r.prevZ,T=r.nextZ;for(;E&&E.z>=f&&T&&T.z<=g;){if(E.x>=_&&E.x<=x&&E.y>=M&&E.y<=u&&E!==i&&E!==a&&so(o,d,c,p,l,v,E.x,E.y)&&nn(E.prev,E,E.next)>=0||(E=E.prevZ,T.x>=_&&T.x<=x&&T.y>=M&&T.y<=u&&T!==i&&T!==a&&so(o,d,c,p,l,v,T.x,T.y)&&nn(T.prev,T,T.next)>=0))return!1;T=T.nextZ}for(;E&&E.z>=f;){if(E.x>=_&&E.x<=x&&E.y>=M&&E.y<=u&&E!==i&&E!==a&&so(o,d,c,p,l,v,E.x,E.y)&&nn(E.prev,E,E.next)>=0)return!1;E=E.prevZ}for(;T&&T.z<=g;){if(T.x>=_&&T.x<=x&&T.y>=M&&T.y<=u&&T!==i&&T!==a&&so(o,d,c,p,l,v,T.x,T.y)&&nn(T.prev,T,T.next)>=0)return!1;T=T.nextZ}return!0}function ng(r,e){let t=r;do{let n=t.prev,i=t.next.next;!ga(n,i)&&_m(n,t,t.next,i)&&Io(n,i)&&Io(i,n)&&(e.push(n.i,t.i,i.i),Lo(t),Lo(t.next),t=r=i),t=t.next}while(t!==r);return ps(t)}function ig(r,e,t,n,i,s){let a=r;do{let o=a.next.next;for(;o!==a.prev;){if(a.i!==o.i&&lg(a,o)){let c=xm(a,o);return a=ps(a,a.next),c=ps(c,c.next),Po(a,e,t,n,i,s,0),void Po(c,e,t,n,i,s,0)}o=o.next}a=a.next}while(a!==r)}function rg(r,e){let t=r.x-e.x;return t===0&&(t=r.y-e.y,t===0)&&(t=(r.next.y-r.y)/(r.next.x-r.x)-(e.next.y-e.y)/(e.next.x-e.x)),t}function sg(r,e){let t=function(i,s){let a=s,o=i.x,c=i.y,l,d=-1/0;if(ga(i,a))return a;do{if(ga(i,a.next))return a.next;if(c<=a.y&&c>=a.next.y&&a.next.y!==a.y){let x=a.x+(c-a.y)*(a.next.x-a.x)/(a.next.y-a.y);if(x<=o&&x>d&&(d=x,l=a.x<a.next.x?a:a.next,x===o))return l}a=a.next}while(a!==s);if(!l)return null;let p=l,v=l.x,_=l.y,M=1/0;a=l;do{if(o>=a.x&&a.x>=v&&o!==a.x&&vm(c<_?o:d,c,v,_,c<_?d:o,c,a.x,a.y)){let x=Math.abs(c-a.y)/(o-a.x);Io(a,i)&&(x<M||x===M&&(a.x>l.x||a.x===l.x&&ag(l,a)))&&(l=a,M=x)}a=a.next}while(a!==p);return l}(r,e);if(!t)return e;let n=xm(t,r);return ps(n,n.next),ps(t,t.next)}function ag(r,e){return nn(r.prev,r,e.prev)<0&&nn(e.next,r,r.next)<0}function bu(r,e,t,n,i){return(r=1431655765&((r=858993459&((r=252645135&((r=16711935&((r=(r-t)*i|0)|r<<8))|r<<4))|r<<2))|r<<1))|(e=1431655765&((e=858993459&((e=252645135&((e=16711935&((e=(e-n)*i|0)|e<<8))|e<<4))|e<<2))|e<<1))<<1}function og(r){let e=r,t=r;do(e.x<t.x||e.x===t.x&&e.y<t.y)&&(t=e),e=e.next;while(e!==r);return t}function vm(r,e,t,n,i,s,a,o){return(i-a)*(e-o)>=(r-a)*(s-o)&&(r-a)*(n-o)>=(t-a)*(e-o)&&(t-a)*(s-o)>=(i-a)*(n-o)}function so(r,e,t,n,i,s,a,o){return!(r===a&&e===o)&&vm(r,e,t,n,i,s,a,o)}function lg(r,e){return r.next.i!==e.i&&r.prev.i!==e.i&&!function(t,n){let i=t;do{if(i.i!==t.i&&i.next.i!==t.i&&i.i!==n.i&&i.next.i!==n.i&&_m(i,i.next,t,n))return!0;i=i.next}while(i!==t);return!1}(r,e)&&(Io(r,e)&&Io(e,r)&&function(t,n){let i=t,s=!1,a=(t.x+n.x)/2,o=(t.y+n.y)/2;do i.y>o!=i.next.y>o&&i.next.y!==i.y&&a<(i.next.x-i.x)*(o-i.y)/(i.next.y-i.y)+i.x&&(s=!s),i=i.next;while(i!==t);return s}(r,e)&&(nn(r.prev,r,e.prev)||nn(r,e.prev,e))||ga(r,e)&&nn(r.prev,r,r.next)>0&&nn(e.prev,e,e.next)>0)}function nn(r,e,t){return(e.y-r.y)*(t.x-e.x)-(e.x-r.x)*(t.y-e.y)}function ga(r,e){return r.x===e.x&&r.y===e.y}function _m(r,e,t,n){let i=ql(nn(r,e,t)),s=ql(nn(r,e,n)),a=ql(nn(t,n,r)),o=ql(nn(t,n,e));return i!==s&&a!==o||!(i!==0||!Xl(r,t,e))||!(s!==0||!Xl(r,n,e))||!(a!==0||!Xl(t,r,n))||!(o!==0||!Xl(t,e,n))}function Xl(r,e,t){return e.x<=Math.max(r.x,t.x)&&e.x>=Math.min(r.x,t.x)&&e.y<=Math.max(r.y,t.y)&&e.y>=Math.min(r.y,t.y)}function ql(r){return r>0?1:r<0?-1:0}function Io(r,e){return nn(r.prev,r,r.next)<0?nn(r,e,r.next)>=0&&nn(r,r.prev,e)>=0:nn(r,e,r.prev)<0||nn(r,r.next,e)<0}function xm(r,e){let t=Su(r.i,r.x,r.y),n=Su(e.i,e.x,e.y),i=r.next,s=e.prev;return r.next=e,e.prev=r,t.next=i,i.prev=t,n.next=t,t.prev=n,s.next=n,n.prev=s,n}function _f(r,e,t,n){let i=Su(r,e,t);return n?(i.next=n.next,i.prev=n,n.next.prev=i,n.next=i):(i.prev=i,i.next=i),i}function Lo(r){r.next.prev=r.prev,r.prev.next=r.next,r.prevZ&&(r.prevZ.nextZ=r.nextZ),r.nextZ&&(r.nextZ.prevZ=r.prevZ)}function Su(r,e,t){return{i:r,x:e,y:t,prev:null,next:null,z:0,prevZ:null,nextZ:null,steiner:!1}}var Eu=class{static triangulate(e,t,n=2){return Q0(e,t,n)}},Xi=class r{static area(e){let t=e.length,n=0;for(let i=t-1,s=0;s<t;i=s++)n+=e[i].x*e[s].y-e[s].x*e[i].y;return .5*n}static isClockWise(e){return r.area(e)<0}static triangulateShape(e,t){let n=[],i=[],s=[];xf(e),yf(n,e);let a=e.length;t.forEach(xf);for(let c=0;c<t.length;c++)i.push(a),a+=t[c].length,yf(n,t[c]);let o=Eu.triangulate(n,i);for(let c=0;c<o.length;c+=3)s.push(o.slice(c,c+3));return s}};function xf(r){let e=r.length;e>2&&r[e-1].equals(r[0])&&r.pop()}function yf(r,e){for(let t=0;t<e.length;t++)r.push(e[t].x),r.push(e[t].y)}var xc=class r extends Lt{constructor(e=new Ro([new Ue(.5,.5),new Ue(-.5,.5),new Ue(-.5,-.5),new Ue(.5,-.5)]),t={}){super(),this.type="ExtrudeGeometry",this.parameters={shapes:e,options:t},e=Array.isArray(e)?e:[e];let n=this,i=[],s=[];for(let o=0,c=e.length;o<c;o++)a(e[o]);function a(o){let c=[],l=t.curveSegments!==void 0?t.curveSegments:12,d=t.steps!==void 0?t.steps:1,p=t.depth!==void 0?t.depth:1,v=t.bevelEnabled===void 0||t.bevelEnabled,_=t.bevelThickness!==void 0?t.bevelThickness:.2,M=t.bevelSize!==void 0?t.bevelSize:_-.1,x=t.bevelOffset!==void 0?t.bevelOffset:0,u=t.bevelSegments!==void 0?t.bevelSegments:3,f=t.extrudePath,g=t.UVGenerator!==void 0?t.UVGenerator:cg,E,T,C,P,k,G=!1;if(f){E=f.getSpacedPoints(d),G=!0,v=!1;let W=!!f.isCatmullRomCurve3&&f.closed;T=f.computeFrenetFrames(d,W),C=new L,P=new L,k=new L}v||(u=0,_=0,M=0,x=0);let O=o.extractPoints(l),Y=O.shape,re=O.holes;if(!Xi.isClockWise(Y)){Y=Y.reverse();for(let W=0,R=re.length;W<R;W++){let F=re[W];Xi.isClockWise(F)&&(re[W]=F.reverse())}}function ne(W){let R=10000000000000001e-36,F=W[0];for(let K=1;K<=W.length;K++){let Q=K%W.length,Me=W[Q],ge=Me.x-F.x,$=Me.y-F.y,pe=ge*ge+$*$,xe=Math.max(Math.abs(Me.x),Math.abs(Me.y),Math.abs(F.x),Math.abs(F.y));pe<=R*xe*xe?(W.splice(Q,1),K--):F=Me}}ne(Y),re.forEach(ne);let ee=re.length,ie=Y;for(let W=0;W<ee;W++){let R=re[W];Y=Y.concat(R)}function ce(W,R,F){return R||gt("ExtrudeGeometry: vec does not exist"),W.clone().addScaledVector(R,F)}let ue=Y.length;function oe(W,R,F){let K,Q,Me,ge=W.x-R.x,$=W.y-R.y,pe=F.x-W.x,xe=F.y-W.y,ye=ge*ge+$*$,we=ge*xe-$*pe;if(Math.abs(we)>Number.EPSILON){let Oe=Math.sqrt(ye),Ye=Math.sqrt(pe*pe+xe*xe),A=R.x-$/Oe,he=R.y+ge/Oe,z=((F.x-xe/Ye-A)*xe-(F.y+pe/Ye-he)*pe)/(ge*xe-$*pe);K=A+ge*z-W.x,Q=he+$*z-W.y;let q=K*K+Q*Q;if(q<=2)return new Ue(K,Q);Me=Math.sqrt(q/2)}else{let Oe=!1;ge>Number.EPSILON?pe>Number.EPSILON&&(Oe=!0):ge<-Number.EPSILON?pe<-Number.EPSILON&&(Oe=!0):Math.sign($)===Math.sign(xe)&&(Oe=!0),Oe?(K=-$,Q=ge,Me=Math.sqrt(ye)):(K=ge,Q=$,Me=Math.sqrt(ye/2))}return new Ue(K/Me,Q/Me)}let ve=[];for(let W=0,R=ie.length,F=R-1,K=W+1;W<R;W++,F++,K++)F===R&&(F=0),K===R&&(K=0),ve[W]=oe(ie[W],ie[F],ie[K]);let Se=[],ke,Fe,me=ve.concat();for(let W=0,R=ee;W<R;W++){let F=re[W];ke=[];for(let K=0,Q=F.length,Me=Q-1,ge=K+1;K<Q;K++,Me++,ge++)Me===Q&&(Me=0),ge===Q&&(ge=0),ke[K]=oe(F[K],F[Me],F[ge]);Se.push(ke),me=me.concat(ke)}if(u===0)Fe=Xi.triangulateShape(ie,re);else{let W=[],R=[];for(let F=0;F<u;F++){let K=F/u,Q=_*Math.cos(K*Math.PI/2),Me=M*Math.sin(K*Math.PI/2)+x;for(let ge=0,$=ie.length;ge<$;ge++){let pe=ce(ie[ge],ve[ge],Me);Je(pe.x,pe.y,-Q),K===0&&W.push(pe)}for(let ge=0,$=ee;ge<$;ge++){let pe=re[ge];ke=Se[ge];let xe=[];for(let ye=0,we=pe.length;ye<we;ye++){let Oe=ce(pe[ye],ke[ye],Me);Je(Oe.x,Oe.y,-Q),K===0&&xe.push(Oe)}K===0&&R.push(xe)}}Fe=Xi.triangulateShape(W,R)}let Te=Fe.length,Le=M+x;for(let W=0;W<ue;W++){let R=v?ce(Y[W],me[W],Le):Y[W];G?(P.copy(T.normals[0]).multiplyScalar(R.x),C.copy(T.binormals[0]).multiplyScalar(R.y),k.copy(E[0]).add(P).add(C),Je(k.x,k.y,k.z)):Je(R.x,R.y,0)}for(let W=1;W<=d;W++)for(let R=0;R<ue;R++){let F=v?ce(Y[R],me[R],Le):Y[R];G?(P.copy(T.normals[W]).multiplyScalar(F.x),C.copy(T.binormals[W]).multiplyScalar(F.y),k.copy(E[W]).add(P).add(C),Je(k.x,k.y,k.z)):Je(F.x,F.y,p/d*W)}for(let W=u-1;W>=0;W--){let R=W/u,F=_*Math.cos(R*Math.PI/2),K=M*Math.sin(R*Math.PI/2)+x;for(let Q=0,Me=ie.length;Q<Me;Q++){let ge=ce(ie[Q],ve[Q],K);Je(ge.x,ge.y,p+F)}for(let Q=0,Me=re.length;Q<Me;Q++){let ge=re[Q];ke=Se[Q];for(let $=0,pe=ge.length;$<pe;$++){let xe=ce(ge[$],ke[$],K);G?Je(xe.x,xe.y+E[d-1].y,E[d-1].x+F):Je(xe.x,xe.y,p+F)}}}function Ne(W,R){let F=W.length;for(;--F>=0;){let K=F,Q=F-1;Q<0&&(Q=W.length-1);for(let Me=0,ge=d+2*u;Me<ge;Me++){let $=ue*Me,pe=ue*(Me+1);D(R+K+$,R+Q+$,R+Q+pe,R+K+pe)}}}function Je(W,R,F){c.push(W),c.push(R),c.push(F)}function Xe(W,R,F){I(W),I(R),I(F);let K=i.length/3,Q=g.generateTopUV(n,i,K-3,K-2,K-1);te(Q[0]),te(Q[1]),te(Q[2])}function D(W,R,F,K){I(W),I(R),I(K),I(R),I(F),I(K);let Q=i.length/3,Me=g.generateSideWallUV(n,i,Q-6,Q-3,Q-2,Q-1);te(Me[0]),te(Me[1]),te(Me[3]),te(Me[1]),te(Me[2]),te(Me[3])}function I(W){i.push(c[3*W+0]),i.push(c[3*W+1]),i.push(c[3*W+2])}function te(W){s.push(W.x),s.push(W.y)}(function(){let W=i.length/3;if(v){let R=0,F=ue*R;for(let K=0;K<Te;K++){let Q=Fe[K];Xe(Q[2]+F,Q[1]+F,Q[0]+F)}R=d+2*u,F=ue*R;for(let K=0;K<Te;K++){let Q=Fe[K];Xe(Q[0]+F,Q[1]+F,Q[2]+F)}}else{for(let R=0;R<Te;R++){let F=Fe[R];Xe(F[2],F[1],F[0])}for(let R=0;R<Te;R++){let F=Fe[R];Xe(F[0]+ue*d,F[1]+ue*d,F[2]+ue*d)}}n.addGroup(W,i.length/3-W,0)})(),function(){let W=i.length/3,R=0;Ne(ie,R),R+=ie.length;for(let F=0,K=re.length;F<K;F++){let Q=re[F];Ne(Q,R),R+=Q.length}n.addGroup(W,i.length/3-W,1)}()}this.setAttribute("position",new nt(i,3)),this.setAttribute("uv",new nt(s,2)),this.computeVertexNormals()}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n,i){if(i.shapes=[],Array.isArray(t))for(let s=0,a=t.length;s<a;s++){let o=t[s];i.shapes.push(o.uuid)}else i.shapes.push(t.uuid);return i.options=Object.assign({},n),n.extrudePath!==void 0&&(i.options.extrudePath=n.extrudePath.toJSON()),i}(this.parameters.shapes,this.parameters.options,e)}static fromJSON(e,t){let n=[];for(let s=0,a=e.shapes.length;s<a;s++){let o=t[e.shapes[s]];n.push(o)}let i=e.options.extrudePath;return i!==void 0&&(e.options.extrudePath=new vc[i.type]().fromJSON(i)),new r(n,e.options)}},cg={generateTopUV:function(r,e,t,n,i){let s=e[3*t],a=e[3*t+1],o=e[3*n],c=e[3*n+1],l=e[3*i],d=e[3*i+1];return[new Ue(s,a),new Ue(o,c),new Ue(l,d)]},generateSideWallUV:function(r,e,t,n,i,s){let a=e[3*t],o=e[3*t+1],c=e[3*t+2],l=e[3*n],d=e[3*n+1],p=e[3*n+2],v=e[3*i],_=e[3*i+1],M=e[3*i+2],x=e[3*s],u=e[3*s+1],f=e[3*s+2];return Math.abs(o-d)<Math.abs(a-l)?[new Ue(a,1-c),new Ue(l,1-p),new Ue(v,1-M),new Ue(x,1-f)]:[new Ue(o,1-c),new Ue(d,1-p),new Ue(_,1-M),new Ue(u,1-f)]}},yc=class r extends Wr{constructor(e=1,t=0){let n=(1+Math.sqrt(5))/2;super([-1,n,0,1,n,0,-1,-n,0,1,-n,0,0,-1,n,0,1,n,0,-1,-n,0,1,-n,n,0,-1,n,0,1,-n,0,-1,-n,0,1],[0,11,5,0,5,1,0,1,7,0,7,10,0,10,11,1,5,9,5,11,4,11,10,2,10,7,6,7,1,8,3,9,4,3,4,2,3,2,6,3,6,8,3,8,9,4,9,5,2,4,11,6,2,10,8,6,7,9,8,1],e,t),this.type="IcosahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Mc=class r extends Lt{constructor(e=[new Ue(0,-.5),new Ue(.5,0),new Ue(0,.5)],t=12,n=0,i=2*Math.PI){super(),this.type="LatheGeometry",this.parameters={points:e,segments:t,phiStart:n,phiLength:i},t=Math.floor(t),i=Et(i,0,2*Math.PI);let s=[],a=[],o=[],c=[],l=[],d=1/t,p=new L,v=new Ue,_=new L,M=new L,x=new L,u=0,f=0;for(let g=0;g<=e.length-1;g++)switch(g){case 0:u=e[g+1].x-e[g].x,f=e[g+1].y-e[g].y,_.x=1*f,_.y=-u,_.z=0*f,x.copy(_),_.normalize(),c.push(_.x,_.y,_.z);break;case e.length-1:c.push(x.x,x.y,x.z);break;default:u=e[g+1].x-e[g].x,f=e[g+1].y-e[g].y,_.x=1*f,_.y=-u,_.z=0*f,M.copy(_),_.x+=x.x,_.y+=x.y,_.z+=x.z,_.normalize(),c.push(_.x,_.y,_.z),x.copy(M)}for(let g=0;g<=t;g++){let E=n+g*d*i,T=Math.sin(E),C=Math.cos(E);for(let P=0;P<=e.length-1;P++){p.x=e[P].x*T,p.y=e[P].y,p.z=e[P].x*C,a.push(p.x,p.y,p.z),v.x=g/t,v.y=P/(e.length-1),o.push(v.x,v.y);let k=c[3*P+0]*T,G=c[3*P+1],O=c[3*P+0]*C;l.push(k,G,O)}}for(let g=0;g<t;g++)for(let E=0;E<e.length-1;E++){let T=E+g*e.length,C=T,P=T+e.length,k=T+e.length+1,G=T+1;s.push(C,P,G),s.push(k,G,P)}this.setIndex(s),this.setAttribute("position",new nt(a,3)),this.setAttribute("uv",new nt(o,2)),this.setAttribute("normal",new nt(l,3))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.points,e.segments,e.phiStart,e.phiLength)}},bc=class r extends Wr{constructor(e=1,t=0){super([1,0,0,-1,0,0,0,1,0,0,-1,0,0,0,1,0,0,-1],[0,2,4,0,4,3,0,3,5,0,5,2,1,2,5,1,5,3,1,3,4,1,4,2],e,t),this.type="OctahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Xn=class r extends Lt{constructor(e=1,t=1,n=1,i=1){super(),this.type="PlaneGeometry",this.parameters={width:e,height:t,widthSegments:n,heightSegments:i};let s=e/2,a=t/2,o=Math.floor(n),c=Math.floor(i),l=o+1,d=c+1,p=e/o,v=t/c,_=[],M=[],x=[],u=[];for(let f=0;f<d;f++){let g=f*v-a;for(let E=0;E<l;E++){let T=E*p-s;M.push(T,-g,0),x.push(0,0,1),u.push(E/o),u.push(1-f/c)}}for(let f=0;f<c;f++)for(let g=0;g<o;g++){let E=g+l*f,T=g+l*(f+1),C=g+1+l*(f+1),P=g+1+l*f;_.push(E,T,P),_.push(T,C,P)}this.setIndex(_),this.setAttribute("position",new nt(M,3)),this.setAttribute("normal",new nt(x,3)),this.setAttribute("uv",new nt(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.width,e.height,e.widthSegments,e.heightSegments)}},Sc=class r extends Lt{constructor(e=.5,t=1,n=32,i=1,s=0,a=2*Math.PI){super(),this.type="RingGeometry",this.parameters={innerRadius:e,outerRadius:t,thetaSegments:n,phiSegments:i,thetaStart:s,thetaLength:a},n=Math.max(3,n);let o=[],c=[],l=[],d=[],p=e,v=(t-e)/(i=Math.max(1,i)),_=new L,M=new Ue;for(let x=0;x<=i;x++){for(let u=0;u<=n;u++){let f=s+u/n*a;_.x=p*Math.cos(f),_.y=p*Math.sin(f),c.push(_.x,_.y,_.z),l.push(0,0,1),M.x=(_.x/t+1)/2,M.y=(_.y/t+1)/2,d.push(M.x,M.y)}p+=v}for(let x=0;x<i;x++){let u=x*(n+1);for(let f=0;f<n;f++){let g=f+u,E=g,T=g+n+1,C=g+n+2,P=g+1;o.push(E,T,P),o.push(T,C,P)}}this.setIndex(o),this.setAttribute("position",new nt(c,3)),this.setAttribute("normal",new nt(l,3)),this.setAttribute("uv",new nt(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.innerRadius,e.outerRadius,e.thetaSegments,e.phiSegments,e.thetaStart,e.thetaLength)}},Ec=class r extends Lt{constructor(e=new Ro([new Ue(0,.5),new Ue(-.5,-.5),new Ue(.5,-.5)]),t=12){super(),this.type="ShapeGeometry",this.parameters={shapes:e,curveSegments:t};let n=[],i=[],s=[],a=[],o=0,c=0;if(Array.isArray(e)===!1)l(e);else for(let d=0;d<e.length;d++)l(e[d]),this.addGroup(o,c,d),o+=c,c=0;function l(d){let p=i.length/3,v=d.extractPoints(t),_=v.shape,M=v.holes;Xi.isClockWise(_)===!1&&(_=_.reverse());for(let u=0,f=M.length;u<f;u++){let g=M[u];Xi.isClockWise(g)===!0&&(M[u]=g.reverse())}let x=Xi.triangulateShape(_,M);for(let u=0,f=M.length;u<f;u++){let g=M[u];_=_.concat(g)}for(let u=0,f=_.length;u<f;u++){let g=_[u];i.push(g.x,g.y,0),s.push(0,0,1),a.push(g.x,g.y)}for(let u=0,f=x.length;u<f;u++){let g=x[u],E=g[0]+p,T=g[1]+p,C=g[2]+p;n.push(E,T,C),c+=3}}this.setIndex(n),this.setAttribute("position",new nt(i,3)),this.setAttribute("normal",new nt(s,3)),this.setAttribute("uv",new nt(a,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return function(t,n){if(n.shapes=[],Array.isArray(t))for(let i=0,s=t.length;i<s;i++){let a=t[i];n.shapes.push(a.uuid)}else n.shapes.push(t.uuid);return n}(this.parameters.shapes,e)}static fromJSON(e,t){let n=[];for(let i=0,s=e.shapes.length;i<s;i++){let a=t[e.shapes[i]];n.push(a)}return new r(n,e.curveSegments)}},Tc=class r extends Lt{constructor(e=1,t=32,n=16,i=0,s=2*Math.PI,a=0,o=Math.PI){super(),this.type="SphereGeometry",this.parameters={radius:e,widthSegments:t,heightSegments:n,phiStart:i,phiLength:s,thetaStart:a,thetaLength:o},t=Math.max(3,Math.floor(t)),n=Math.max(2,Math.floor(n));let c=Math.min(a+o,Math.PI),l=0,d=[],p=new L,v=new L,_=[],M=[],x=[],u=[];for(let f=0;f<=n;f++){let g=[],E=f/n,T=0;f===0&&a===0?T=.5/t:f===n&&c===Math.PI&&(T=-.5/t);for(let C=0;C<=t;C++){let P=C/t;p.x=-e*Math.cos(i+P*s)*Math.sin(a+E*o),p.y=e*Math.cos(a+E*o),p.z=e*Math.sin(i+P*s)*Math.sin(a+E*o),M.push(p.x,p.y,p.z),v.copy(p).normalize(),x.push(v.x,v.y,v.z),u.push(P+T,1-E),g.push(l++)}d.push(g)}for(let f=0;f<n;f++)for(let g=0;g<t;g++){let E=d[f][g+1],T=d[f][g],C=d[f+1][g],P=d[f+1][g+1];(f!==0||a>0)&&_.push(E,T,P),(f!==n-1||c<Math.PI)&&_.push(T,C,P)}this.setIndex(_),this.setAttribute("position",new nt(M,3)),this.setAttribute("normal",new nt(x,3)),this.setAttribute("uv",new nt(u,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.widthSegments,e.heightSegments,e.phiStart,e.phiLength,e.thetaStart,e.thetaLength)}},wc=class r extends Wr{constructor(e=1,t=0){super([1,1,1,-1,-1,1,-1,1,-1,1,-1,-1],[2,1,0,0,3,2,1,3,0,2,3,1],e,t),this.type="TetrahedronGeometry",this.parameters={radius:e,detail:t}}static fromJSON(e){return new r(e.radius,e.detail)}},Ac=class r extends Lt{constructor(e=1,t=.4,n=12,i=48,s=2*Math.PI,a=0,o=2*Math.PI){super(),this.type="TorusGeometry",this.parameters={radius:e,tube:t,radialSegments:n,tubularSegments:i,arc:s,thetaStart:a,thetaLength:o},n=Math.floor(n),i=Math.floor(i);let c=[],l=[],d=[],p=[],v=new L,_=new L,M=new L;for(let x=0;x<=n;x++){let u=a+x/n*o;for(let f=0;f<=i;f++){let g=f/i*s;_.x=(e+t*Math.cos(u))*Math.cos(g),_.y=(e+t*Math.cos(u))*Math.sin(g),_.z=t*Math.sin(u),l.push(_.x,_.y,_.z),v.x=e*Math.cos(g),v.y=e*Math.sin(g),M.subVectors(_,v).normalize(),d.push(M.x,M.y,M.z),p.push(f/i),p.push(x/n)}}for(let x=1;x<=n;x++)for(let u=1;u<=i;u++){let f=(i+1)*x+u-1,g=(i+1)*(x-1)+u-1,E=(i+1)*(x-1)+u,T=(i+1)*x+u;c.push(f,g,T),c.push(g,E,T)}this.setIndex(c),this.setAttribute("position",new nt(l,3)),this.setAttribute("normal",new nt(d,3)),this.setAttribute("uv",new nt(p,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.radialSegments,e.tubularSegments,e.arc)}},Cc=class r extends Lt{constructor(e=1,t=.4,n=64,i=8,s=2,a=3){super(),this.type="TorusKnotGeometry",this.parameters={radius:e,tube:t,tubularSegments:n,radialSegments:i,p:s,q:a},n=Math.floor(n),i=Math.floor(i);let o=[],c=[],l=[],d=[],p=new L,v=new L,_=new L,M=new L,x=new L,u=new L,f=new L;for(let E=0;E<=n;++E){let T=E/n*s*Math.PI*2;g(T,s,a,e,_),g(T+.01,s,a,e,M),u.subVectors(M,_),f.addVectors(M,_),x.crossVectors(u,f),f.crossVectors(x,u),x.normalize(),f.normalize();for(let C=0;C<=i;++C){let P=C/i*Math.PI*2,k=-t*Math.cos(P),G=t*Math.sin(P);p.x=_.x+(k*f.x+G*x.x),p.y=_.y+(k*f.y+G*x.y),p.z=_.z+(k*f.z+G*x.z),c.push(p.x,p.y,p.z),v.subVectors(p,_).normalize(),l.push(v.x,v.y,v.z),d.push(E/n),d.push(C/i)}}for(let E=1;E<=n;E++)for(let T=1;T<=i;T++){let C=(i+1)*(E-1)+(T-1),P=(i+1)*E+(T-1),k=(i+1)*E+T,G=(i+1)*(E-1)+T;o.push(C,P,G),o.push(P,k,G)}function g(E,T,C,P,k){let G=Math.cos(E),O=Math.sin(E),Y=C/T*E,re=Math.cos(Y);k.x=P*(2+re)*.5*G,k.y=P*(2+re)*O*.5,k.z=P*Math.sin(Y)*.5}this.setIndex(o),this.setAttribute("position",new nt(c,3)),this.setAttribute("normal",new nt(l,3)),this.setAttribute("uv",new nt(d,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}static fromJSON(e){return new r(e.radius,e.tube,e.tubularSegments,e.radialSegments,e.p,e.q)}},Rc=class r extends Lt{constructor(e=new ds(new L(-1,-1,0),new L(-1,1,0),new L(1,1,0)),t=64,n=1,i=8,s=!1){super(),this.type="TubeGeometry",this.parameters={path:e,tubularSegments:t,radius:n,radialSegments:i,closed:s};let a=e.computeFrenetFrames(t,s);this.tangents=a.tangents,this.normals=a.normals,this.binormals=a.binormals;let o=new L,c=new L,l=new Ue,d=new L,p=[],v=[],_=[],M=[];function x(u){d=e.getPointAt(u/t,d);let f=a.normals[u],g=a.binormals[u];for(let E=0;E<=i;E++){let T=E/i*Math.PI*2,C=Math.sin(T),P=-Math.cos(T);c.x=P*f.x+C*g.x,c.y=P*f.y+C*g.y,c.z=P*f.z+C*g.z,c.normalize(),v.push(c.x,c.y,c.z),o.x=d.x+n*c.x,o.y=d.y+n*c.y,o.z=d.z+n*c.z,p.push(o.x,o.y,o.z)}}(function(){for(let u=0;u<t;u++)x(u);x(s===!1?t:0),function(){for(let u=0;u<=t;u++)for(let f=0;f<=i;f++)l.x=u/t,l.y=f/i,_.push(l.x,l.y)}(),function(){for(let u=1;u<=t;u++)for(let f=1;f<=i;f++){let g=(i+1)*(u-1)+(f-1),E=(i+1)*u+(f-1),T=(i+1)*u+f,C=(i+1)*(u-1)+f;M.push(g,E,C),M.push(E,T,C)}}()})(),this.setIndex(M),this.setAttribute("position",new nt(p,3)),this.setAttribute("normal",new nt(v,3)),this.setAttribute("uv",new nt(_,2))}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}toJSON(){let e=super.toJSON();return e.path=this.parameters.path.toJSON(),e}static fromJSON(e){return new r(new vc[e.path.type]().fromJSON(e.path),e.tubularSegments,e.radius,e.radialSegments,e.closed)}},Pc=class extends Lt{constructor(e=null){if(super(),this.type="WireframeGeometry",this.parameters={geometry:e},e!==null){let t=[],n=new Set,i=new L,s=new L;if(e.index!==null){let a=e.attributes.position,o=e.index,c=e.groups;c.length===0&&(c=[{start:0,count:o.count,materialIndex:0}]);for(let l=0,d=c.length;l<d;++l){let p=c[l],v=p.start;for(let _=v,M=v+p.count;_<M;_+=3)for(let x=0;x<3;x++){let u=o.getX(_+x),f=o.getX(_+(x+1)%3);i.fromBufferAttribute(a,u),s.fromBufferAttribute(a,f),Mf(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}}else{let a=e.attributes.position;for(let o=0,c=a.count/3;o<c;o++)for(let l=0;l<3;l++){let d=3*o+l,p=3*o+(l+1)%3;i.fromBufferAttribute(a,d),s.fromBufferAttribute(a,p),Mf(i,s,n)===!0&&(t.push(i.x,i.y,i.z),t.push(s.x,s.y,s.z))}}this.setAttribute("position",new nt(t,3))}}copy(e){return super.copy(e),this.parameters=Object.assign({},e.parameters),this}};function Mf(r,e,t){let n=`${r.x},${r.y},${r.z}-${e.x},${e.y},${e.z}`,i=`${e.x},${e.y},${e.z}-${r.x},${r.y},${r.z}`;return t.has(n)!==!0&&t.has(i)!==!0&&(t.add(n),t.add(i),!0)}var $v=Object.freeze({__proto__:null,BoxGeometry:Pn,CapsuleGeometry:cc,CircleGeometry:hc,ConeGeometry:uc,CylinderGeometry:So,DodecahedronGeometry:dc,EdgesGeometry:pc,ExtrudeGeometry:xc,IcosahedronGeometry:yc,LatheGeometry:Mc,OctahedronGeometry:bc,PlaneGeometry:Xn,PolyhedronGeometry:Wr,RingGeometry:Sc,ShapeGeometry:Ec,SphereGeometry:Tc,TetrahedronGeometry:wc,TorusGeometry:Ac,TorusKnotGeometry:Cc,TubeGeometry:Rc,WireframeGeometry:Pc});function Ss(r){let e={};for(let t in r){e[t]={};for(let n in r[t]){let i=r[t][n];i&&(i.isColor||i.isMatrix3||i.isMatrix4||i.isVector2||i.isVector3||i.isVector4||i.isTexture||i.isQuaternion)?i.isRenderTargetTexture?(dt("UniformsUtils: Textures of render targets cannot be cloned via cloneUniforms() or mergeUniforms()."),e[t][n]=null):e[t][n]=i.clone():Array.isArray(i)?e[t][n]=i.slice():e[t][n]=i}}return e}function Bn(r){let e={};for(let t=0;t<r.length;t++){let n=Ss(r[t]);for(let i in n)e[i]=n[i]}return e}function Ld(r){let e=r.getRenderTarget();return e===null?r.outputColorSpace:e.isXRRenderTarget===!0?e.texture.colorSpace:Ft.workingColorSpace}var ym={clone:Ss,merge:Bn},qn=class extends Li{constructor(e){super(),this.isShaderMaterial=!0,this.type="ShaderMaterial",this.defines={},this.uniforms={},this.uniformsGroups=[],this.vertexShader=`void main() {
	gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
}`,this.fragmentShader=`void main() {
	gl_FragColor = vec4( 1.0, 0.0, 0.0, 1.0 );
}`,this.linewidth=1,this.wireframe=!1,this.wireframeLinewidth=1,this.fog=!1,this.lights=!1,this.clipping=!1,this.forceSinglePass=!0,this.extensions={clipCullDistance:!1,multiDraw:!1},this.defaultAttributeValues={color:[1,1,1],uv:[0,0],uv1:[0,0]},this.index0AttributeName=void 0,this.uniformsNeedUpdate=!1,this.glslVersion=null,e!==void 0&&this.setValues(e)}copy(e){return super.copy(e),this.fragmentShader=e.fragmentShader,this.vertexShader=e.vertexShader,this.uniforms=Ss(e.uniforms),this.uniformsGroups=function(t){let n=[];for(let i=0;i<t.length;i++)n.push(t[i].clone());return n}(e.uniformsGroups),this.defines=Object.assign({},e.defines),this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.fog=e.fog,this.lights=e.lights,this.clipping=e.clipping,this.extensions=Object.assign({},e.extensions),this.glslVersion=e.glslVersion,this.defaultAttributeValues=Object.assign({},e.defaultAttributeValues),this.index0AttributeName=e.index0AttributeName,this.uniformsNeedUpdate=e.uniformsNeedUpdate,this}toJSON(e){let t=super.toJSON(e);t.glslVersion=this.glslVersion,t.uniforms={};for(let i in this.uniforms){let s=this.uniforms[i].value;s&&s.isTexture?t.uniforms[i]={type:"t",value:s.toJSON(e).uuid}:s&&s.isColor?t.uniforms[i]={type:"c",value:s.getHex()}:s&&s.isVector2?t.uniforms[i]={type:"v2",value:s.toArray()}:s&&s.isVector3?t.uniforms[i]={type:"v3",value:s.toArray()}:s&&s.isVector4?t.uniforms[i]={type:"v4",value:s.toArray()}:s&&s.isMatrix3?t.uniforms[i]={type:"m3",value:s.toArray()}:s&&s.isMatrix4?t.uniforms[i]={type:"m4",value:s.toArray()}:t.uniforms[i]={value:s}}Object.keys(this.defines).length>0&&(t.defines=this.defines),t.vertexShader=this.vertexShader,t.fragmentShader=this.fragmentShader,t.lights=this.lights,t.clipping=this.clipping;let n={};for(let i in this.extensions)this.extensions[i]===!0&&(n[i]=!0);return Object.keys(n).length>0&&(t.extensions=n),t}},Ic=class extends qn{constructor(e){super(e),this.isRawShaderMaterial=!0,this.type="RawShaderMaterial"}},In=class extends Li{constructor(e){super(),this.isMeshStandardMaterial=!0,this.type="MeshStandardMaterial",this.defines={STANDARD:""},this.color=new We(16777215),this.roughness=1,this.metalness=0,this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new We(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Ue(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.roughnessMap=null,this.metalnessMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Kn,this.envMapIntensity=1,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.defines={STANDARD:""},this.color.copy(e.color),this.roughness=e.roughness,this.metalness=e.metalness,this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.roughnessMap=e.roughnessMap,this.metalnessMap=e.metalnessMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.envMapIntensity=e.envMapIntensity,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}};var Do=class extends Li{constructor(e){super(),this.isMeshLambertMaterial=!0,this.type="MeshLambertMaterial",this.color=new We(16777215),this.map=null,this.lightMap=null,this.lightMapIntensity=1,this.aoMap=null,this.aoMapIntensity=1,this.emissive=new We(0),this.emissiveIntensity=1,this.emissiveMap=null,this.bumpMap=null,this.bumpScale=1,this.normalMap=null,this.normalMapType=0,this.normalScale=new Ue(1,1),this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.specularMap=null,this.alphaMap=null,this.envMap=null,this.envMapRotation=new Kn,this.combine=0,this.reflectivity=1,this.envMapIntensity=1,this.refractionRatio=.98,this.wireframe=!1,this.wireframeLinewidth=1,this.wireframeLinecap="round",this.wireframeLinejoin="round",this.flatShading=!1,this.fog=!0,this.setValues(e)}copy(e){return super.copy(e),this.color.copy(e.color),this.map=e.map,this.lightMap=e.lightMap,this.lightMapIntensity=e.lightMapIntensity,this.aoMap=e.aoMap,this.aoMapIntensity=e.aoMapIntensity,this.emissive.copy(e.emissive),this.emissiveMap=e.emissiveMap,this.emissiveIntensity=e.emissiveIntensity,this.bumpMap=e.bumpMap,this.bumpScale=e.bumpScale,this.normalMap=e.normalMap,this.normalMapType=e.normalMapType,this.normalScale.copy(e.normalScale),this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.specularMap=e.specularMap,this.alphaMap=e.alphaMap,this.envMap=e.envMap,this.envMapRotation.copy(e.envMapRotation),this.combine=e.combine,this.reflectivity=e.reflectivity,this.envMapIntensity=e.envMapIntensity,this.refractionRatio=e.refractionRatio,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this.wireframeLinecap=e.wireframeLinecap,this.wireframeLinejoin=e.wireframeLinejoin,this.flatShading=e.flatShading,this.fog=e.fog,this}},Lc=class extends Li{constructor(e){super(),this.isMeshDepthMaterial=!0,this.type="MeshDepthMaterial",this.depthPacking=3200,this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.wireframe=!1,this.wireframeLinewidth=1,this.setValues(e)}copy(e){return super.copy(e),this.depthPacking=e.depthPacking,this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this.wireframe=e.wireframe,this.wireframeLinewidth=e.wireframeLinewidth,this}},Dc=class extends Li{constructor(e){super(),this.isMeshDistanceMaterial=!0,this.type="MeshDistanceMaterial",this.map=null,this.alphaMap=null,this.displacementMap=null,this.displacementScale=1,this.displacementBias=0,this.setValues(e)}copy(e){return super.copy(e),this.map=e.map,this.alphaMap=e.alphaMap,this.displacementMap=e.displacementMap,this.displacementScale=e.displacementScale,this.displacementBias=e.displacementBias,this}};function Yl(r,e){return r&&r.constructor!==e?typeof e.BYTES_PER_ELEMENT=="number"?new e(r):Array.prototype.slice.call(r):r}var jr=class{constructor(e,t,n,i){this.parameterPositions=e,this._cachedIndex=0,this.resultBuffer=i!==void 0?i:new t.constructor(n),this.sampleValues=t,this.valueSize=n,this.settings=null,this.DefaultSettings_={}}evaluate(e){let t=this.parameterPositions,n=this._cachedIndex,i=t[n],s=t[n-1];n:{e:{let a;t:{i:if(!(e<i)){for(let o=n+2;;){if(i===void 0){if(e<s)break i;return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}if(n===o)break;if(s=i,i=t[++n],e<i)break e}a=t.length;break t}if(!(e>=s)){let o=t[1];e<o&&(n=2,s=o);for(let c=n-2;;){if(s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(n===c)break;if(i=s,s=t[--n-1],e>=s)break e}a=n,n=0;break t}break n}for(;n<a;){let o=n+a>>>1;e<t[o]?a=o:n=o+1}if(i=t[n],s=t[n-1],s===void 0)return this._cachedIndex=0,this.copySampleValue_(0);if(i===void 0)return n=t.length,this._cachedIndex=n,this.copySampleValue_(n-1)}this._cachedIndex=n,this.intervalChanged_(n,s,i)}return this.interpolate_(n,s,e,i)}getSettings_(){return this.settings||this.DefaultSettings_}copySampleValue_(e){let t=this.resultBuffer,n=this.sampleValues,i=this.valueSize,s=e*i;for(let a=0;a!==i;++a)t[a]=n[s+a];return t}interpolate_(){throw new Error("call to abstract method")}intervalChanged_(){}},Uc=class extends jr{constructor(e,t,n,i){super(e,t,n,i),this._weightPrev=-0,this._offsetPrev=-0,this._weightNext=-0,this._offsetNext=-0,this.DefaultSettings_={endingStart:mu,endingEnd:mu}}intervalChanged_(e,t,n){let i=this.parameterPositions,s=e-2,a=e+1,o=i[s],c=i[a];if(o===void 0)switch(this.getSettings_().endingStart){case gu:s=e,o=2*t-n;break;case vu:s=i.length-2,o=t+i[s]-i[s+1];break;default:s=e,o=n}if(c===void 0)switch(this.getSettings_().endingEnd){case gu:a=e,c=2*n-t;break;case vu:a=1,c=n+i[1]-i[0];break;default:a=e-1,c=t}let l=.5*(n-t),d=this.valueSize;this._weightPrev=l/(t-o),this._weightNext=l/(c-n),this._offsetPrev=s*d,this._offsetNext=a*d}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=this._offsetPrev,p=this._offsetNext,v=this._weightPrev,_=this._weightNext,M=(n-t)/(i-t),x=M*M,u=x*M,f=-v*u+2*v*x-v*M,g=(1+v)*u+(-1.5-2*v)*x+(-.5+v)*M+1,E=(-1-_)*u+(1.5+_)*x+.5*M,T=_*u-_*x;for(let C=0;C!==o;++C)s[C]=f*a[d+C]+g*a[l+C]+E*a[c+C]+T*a[p+C];return s}},Nc=class extends jr{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=(n-t)/(i-t),p=1-d;for(let v=0;v!==o;++v)s[v]=a[l+v]*p+a[c+v]*d;return s}},Oc=class extends jr{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e){return this.copySampleValue_(e-1)}},Fc=class extends jr{interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=e*o,l=c-o,d=this.settings||this.DefaultSettings_,p=d.inTangents,v=d.outTangents;if(!p||!v){let x=(n-t)/(i-t),u=1-x;for(let f=0;f!==o;++f)s[f]=a[l+f]*u+a[c+f]*x;return s}let _=2*o,M=e-1;for(let x=0;x!==o;++x){let u=a[l+x],f=a[c+x],g=M*_+2*x,E=v[g],T=v[g+1],C=e*_+2*x,P=p[C],k=p[C+1],G,O,Y,re,ne,ee=(n-t)/(i-t);for(let ie=0;ie<8;ie++){G=ee*ee,O=G*ee,Y=1-ee,re=Y*Y,ne=re*Y;let ce=ne*t+3*re*ee*E+3*Y*G*P+O*i-n;if(Math.abs(ce)<1e-10)break;let ue=3*re*(E-t)+6*Y*ee*(P-E)+3*G*(i-P);if(Math.abs(ue)<1e-10)break;ee-=ce/ue,ee=Math.max(0,Math.min(1,ee))}s[x]=ne*u+3*re*ee*T+3*Y*G*k+O*f}return s}},li=class{constructor(e,t,n,i){if(e===void 0)throw new Error("THREE.KeyframeTrack: track name is undefined");if(t===void 0||t.length===0)throw new Error("THREE.KeyframeTrack: no keyframes in track named "+e);this.name=e,this.times=Yl(t,this.TimeBufferType),this.values=Yl(n,this.ValueBufferType),this.setInterpolation(i||this.DefaultInterpolation)}static toJSON(e){let t=e.constructor,n;if(t.toJSON!==this.toJSON)n=t.toJSON(e);else{n={name:e.name,times:Yl(e.times,Array),values:Yl(e.values,Array)};let i=e.getInterpolation();i!==e.DefaultInterpolation&&(n.interpolation=i)}return n.type=e.ValueTypeName,n}InterpolantFactoryMethodDiscrete(e){return new Oc(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodLinear(e){return new Nc(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodSmooth(e){return new Uc(this.times,this.values,this.getValueSize(),e)}InterpolantFactoryMethodBezier(e){let t=new Fc(this.times,this.values,this.getValueSize(),e);return this.settings&&(t.settings=this.settings),t}setInterpolation(e){let t;switch(e){case co:t=this.InterpolantFactoryMethodDiscrete;break;case tc:t=this.InterpolantFactoryMethodLinear;break;case Kl:t=this.InterpolantFactoryMethodSmooth;break;case fu:t=this.InterpolantFactoryMethodBezier}if(t===void 0){let n="unsupported interpolation for "+this.ValueTypeName+" keyframe track named "+this.name;if(this.createInterpolant===void 0){if(e===this.DefaultInterpolation)throw new Error(n);this.setInterpolation(this.DefaultInterpolation)}return dt("KeyframeTrack:",n),this}return this.createInterpolant=t,this}getInterpolation(){switch(this.createInterpolant){case this.InterpolantFactoryMethodDiscrete:return co;case this.InterpolantFactoryMethodLinear:return tc;case this.InterpolantFactoryMethodSmooth:return Kl;case this.InterpolantFactoryMethodBezier:return fu}}getValueSize(){return this.values.length/this.times.length}shift(e){if(e!==0){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]+=e}return this}scale(e){if(e!==1){let t=this.times;for(let n=0,i=t.length;n!==i;++n)t[n]*=e}return this}trim(e,t){let n=this.times,i=n.length,s=0,a=i-1;for(;s!==i&&n[s]<e;)++s;for(;a!==-1&&n[a]>t;)--a;if(++a,s!==0||a!==i){s>=a&&(a=Math.max(a,1),s=a-1);let o=this.getValueSize();this.times=n.slice(s,a),this.values=this.values.slice(s*o,a*o)}return this}validate(){let e=!0,t=this.getValueSize();t-Math.floor(t)!==0&&(gt("KeyframeTrack: Invalid value size in track.",this),e=!1);let n=this.times,i=this.values,s=n.length;s===0&&(gt("KeyframeTrack: Track is empty.",this),e=!1);let a=null;for(let o=0;o!==s;o++){let c=n[o];if(typeof c=="number"&&isNaN(c)){gt("KeyframeTrack: Time is not a valid number.",this,o,c),e=!1;break}if(a!==null&&a>c){gt("KeyframeTrack: Out of order keys.",this,o,c,a),e=!1;break}a=c}if(i!==void 0&&D0(i))for(let o=0,c=i.length;o!==c;++o){let l=i[o];if(isNaN(l)){gt("KeyframeTrack: Value is not a valid number.",this,o,l),e=!1;break}}return e}optimize(){let e=this.times.slice(),t=this.values.slice(),n=this.getValueSize(),i=this.getInterpolation()===Kl,s=e.length-1,a=1;for(let o=1;o<s;++o){let c=!1,l=e[o];if(l!==e[o+1]&&(o!==1||l!==e[0]))if(i)c=!0;else{let d=o*n,p=d-n,v=d+n;for(let _=0;_!==n;++_){let M=t[d+_];if(M!==t[p+_]||M!==t[v+_]){c=!0;break}}}if(c){if(o!==a){e[a]=e[o];let d=o*n,p=a*n;for(let v=0;v!==n;++v)t[p+v]=t[d+v]}++a}}if(s>0){e[a]=e[s];for(let o=s*n,c=a*n,l=0;l!==n;++l)t[c+l]=t[o+l];++a}return a!==e.length?(this.times=e.slice(0,a),this.values=t.slice(0,a*n)):(this.times=e,this.values=t),this}clone(){let e=this.times.slice(),t=this.values.slice(),n=new this.constructor(this.name,e,t);return n.createInterpolant=this.createInterpolant,n}};li.prototype.ValueTypeName="",li.prototype.TimeBufferType=Float32Array,li.prototype.ValueBufferType=Float32Array,li.prototype.DefaultInterpolation=tc;var zr=class extends li{constructor(e,t,n){super(e,t,n)}};zr.prototype.ValueTypeName="bool",zr.prototype.ValueBufferType=Array,zr.prototype.DefaultInterpolation=co,zr.prototype.InterpolantFactoryMethodLinear=void 0,zr.prototype.InterpolantFactoryMethodSmooth=void 0;var Bc=class extends li{constructor(e,t,n,i){super(e,t,n,i)}};Bc.prototype.ValueTypeName="color";var zc=class extends li{constructor(e,t,n,i){super(e,t,n,i)}};zc.prototype.ValueTypeName="number";var kc=class extends jr{constructor(e,t,n,i){super(e,t,n,i)}interpolate_(e,t,n,i){let s=this.resultBuffer,a=this.sampleValues,o=this.valueSize,c=(n-t)/(i-t),l=e*o;for(let d=l+o;l!==d;l+=4)sn.slerpFlat(s,0,a,l-o,a,l,c);return s}},Uo=class extends li{constructor(e,t,n,i){super(e,t,n,i)}InterpolantFactoryMethodLinear(e){return new kc(this.times,this.values,this.getValueSize(),e)}};Uo.prototype.ValueTypeName="quaternion",Uo.prototype.InterpolantFactoryMethodSmooth=void 0;var kr=class extends li{constructor(e,t,n){super(e,t,n)}};kr.prototype.ValueTypeName="string",kr.prototype.ValueBufferType=Array,kr.prototype.DefaultInterpolation=co,kr.prototype.InterpolantFactoryMethodLinear=void 0,kr.prototype.InterpolantFactoryMethodSmooth=void 0;var Hc=class extends li{constructor(e,t,n,i){super(e,t,n,i)}};Hc.prototype.ValueTypeName="vector";var $l={enabled:!1,files:{},add:function(r,e){this.enabled!==!1&&(bf(r)||(this.files[r]=e))},get:function(r){if(this.enabled!==!1&&!bf(r))return this.files[r]},remove:function(r){delete this.files[r]},clear:function(){this.files={}}};function bf(r){try{let e=r.slice(r.indexOf(":")+1);return new URL(e).protocol==="blob:"}catch{return!1}}var Gc=class{constructor(e,t,n){let i=this,s,a=!1,o=0,c=0,l=[];this.onStart=void 0,this.onLoad=e,this.onProgress=t,this.onError=n,this._abortController=null,this.itemStart=function(d){c++,a===!1&&i.onStart!==void 0&&i.onStart(d,o,c),a=!0},this.itemEnd=function(d){o++,i.onProgress!==void 0&&i.onProgress(d,o,c),o===c&&(a=!1,i.onLoad!==void 0&&i.onLoad())},this.itemError=function(d){i.onError!==void 0&&i.onError(d)},this.resolveURL=function(d){return s?s(d):d},this.setURLModifier=function(d){return s=d,this},this.addHandler=function(d,p){return l.push(d,p),this},this.removeHandler=function(d){let p=l.indexOf(d);return p!==-1&&l.splice(p,2),this},this.getHandler=function(d){for(let p=0,v=l.length;p<v;p+=2){let _=l[p],M=l[p+1];if(_.global&&(_.lastIndex=0),_.test(d))return M}return null},this.abort=function(){return this.abortController.abort(),this._abortController=null,this}}get abortController(){return this._abortController||(this._abortController=new AbortController),this._abortController}},Mm=new Gc,va=class{constructor(e){this.manager=e!==void 0?e:Mm,this.crossOrigin="anonymous",this.withCredentials=!1,this.path="",this.resourcePath="",this.requestHeader={},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}load(){}loadAsync(e,t){let n=this;return new Promise(function(i,s){n.load(e,i,t,s)})}parse(){}setCrossOrigin(e){return this.crossOrigin=e,this}setWithCredentials(e){return this.withCredentials=e,this}setPath(e){return this.path=e,this}setResourcePath(e){return this.resourcePath=e,this}setRequestHeader(e){return this.requestHeader=e,this}abort(){return this}};va.DEFAULT_MATERIAL_NAME="__DEFAULT";var na=new WeakMap,Vc=class extends va{constructor(e){super(e)}load(e,t,n,i){this.path!==void 0&&(e=this.path+e),e=this.manager.resolveURL(e);let s=this,a=$l.get(`image:${e}`);if(a!==void 0){if(a.complete===!0)s.manager.itemStart(e),setTimeout(function(){t&&t(a),s.manager.itemEnd(e)},0);else{let p=na.get(a);p===void 0&&(p=[],na.set(a,p)),p.push({onLoad:t,onError:i})}return a}let o=ca("img");function c(){d(),t&&t(this);let p=na.get(this)||[];for(let v=0;v<p.length;v++){let _=p[v];_.onLoad&&_.onLoad(this)}na.delete(this),s.manager.itemEnd(e)}function l(p){d(),i&&i(p),$l.remove(`image:${e}`);let v=na.get(this)||[];for(let _=0;_<v.length;_++){let M=v[_];M.onError&&M.onError(p)}na.delete(this),s.manager.itemError(e),s.manager.itemEnd(e)}function d(){o.removeEventListener("load",c,!1),o.removeEventListener("error",l,!1)}return o.addEventListener("load",c,!1),o.addEventListener("error",l,!1),e.slice(0,5)!=="data:"&&this.crossOrigin!==void 0&&(o.crossOrigin=this.crossOrigin),$l.add(`image:${e}`,o),s.manager.itemStart(e),o.src=e,o}};var No=class extends va{constructor(e){super(e)}load(e,t,n,i){let s=new Fn,a=new Vc(this.manager);return a.setCrossOrigin(this.crossOrigin),a.setPath(this.path),a.load(e,function(o){s.image=o,s.needsUpdate=!0,t!==void 0&&t(s)},n,i),s}},fs=class extends hn{constructor(e,t=1){super(),this.isLight=!0,this.type="Light",this.color=new We(e),this.intensity=t}dispose(){this.dispatchEvent({type:"dispose"})}copy(e,t){return super.copy(e,t),this.color.copy(e.color),this.intensity=e.intensity,this}toJSON(e){let t=super.toJSON(e);return t.object.color=this.color.getHex(),t.object.intensity=this.intensity,t}},Oo=class extends fs{constructor(e,t,n){super(e,n),this.isHemisphereLight=!0,this.type="HemisphereLight",this.position.copy(hn.DEFAULT_UP),this.updateMatrix(),this.groundColor=new We(t)}copy(e,t){return super.copy(e,t),this.groundColor.copy(e.groundColor),this}toJSON(e){let t=super.toJSON(e);return t.object.groundColor=this.groundColor.getHex(),t}},du=new ct,Sf=new L,Ef=new L,Wc=class{constructor(e){this.camera=e,this.intensity=1,this.bias=0,this.biasNode=null,this.normalBias=0,this.radius=1,this.blurSamples=8,this.mapSize=new Ue(512,512),this.mapType=ui,this.map=null,this.mapPass=null,this.matrix=new ct,this.autoUpdate=!0,this.needsUpdate=!1,this._frustum=new Gr,this._frameExtents=new Ue(1,1),this._viewportCount=1,this._viewports=[new Qt(0,0,1,1)]}getViewportCount(){return this._viewportCount}getFrustum(){return this._frustum}updateMatrices(e){let t=this.camera,n=this.matrix;Sf.setFromMatrixPosition(e.matrixWorld),t.position.copy(Sf),Ef.setFromMatrixPosition(e.target.matrixWorld),t.lookAt(Ef),t.updateMatrixWorld(),du.multiplyMatrices(t.projectionMatrix,t.matrixWorldInverse),this._frustum.setFromProjectionMatrix(du,t.coordinateSystem,t.reversedDepth),t.coordinateSystem===la||t.reversedDepth?n.set(.5,0,0,.5,0,.5,0,.5,0,0,1,0,0,0,0,1):n.set(.5,0,0,.5,0,.5,0,.5,0,0,.5,.5,0,0,0,1),n.multiply(du)}getViewport(e){return this._viewports[e]}getFrameExtents(){return this._frameExtents}dispose(){this.map&&this.map.dispose(),this.mapPass&&this.mapPass.dispose()}copy(e){return this.camera=e.camera.clone(),this.intensity=e.intensity,this.bias=e.bias,this.radius=e.radius,this.autoUpdate=e.autoUpdate,this.needsUpdate=e.needsUpdate,this.normalBias=e.normalBias,this.blurSamples=e.blurSamples,this.mapSize.copy(e.mapSize),this.biasNode=e.biasNode,this}clone(){return new this.constructor().copy(this)}toJSON(){let e={};return this.intensity!==1&&(e.intensity=this.intensity),this.bias!==0&&(e.bias=this.bias),this.normalBias!==0&&(e.normalBias=this.normalBias),this.radius!==1&&(e.radius=this.radius),this.mapSize.x===512&&this.mapSize.y===512||(e.mapSize=this.mapSize.toArray()),e.camera=this.camera.toJSON(!1).object,delete e.camera.matrix,e}},Zl=new L,Jl=new sn,ji=new L,Xr=class extends hn{constructor(){super(),this.isCamera=!0,this.type="Camera",this.matrixWorldInverse=new ct,this.projectionMatrix=new ct,this.projectionMatrixInverse=new ct,this.coordinateSystem=br,this._reversedDepth=!1}get reversedDepth(){return this._reversedDepth}copy(e,t){return super.copy(e,t),this.matrixWorldInverse.copy(e.matrixWorldInverse),this.projectionMatrix.copy(e.projectionMatrix),this.projectionMatrixInverse.copy(e.projectionMatrixInverse),this.coordinateSystem=e.coordinateSystem,this}getWorldDirection(e){return super.getWorldDirection(e).negate()}updateMatrixWorld(e){super.updateMatrixWorld(e),this.matrixWorld.decompose(Zl,Jl,ji),ji.x===1&&ji.y===1&&ji.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(Zl,Jl,ji.set(1,1,1)).invert()}updateWorldMatrix(e,t){super.updateWorldMatrix(e,t),this.matrixWorld.decompose(Zl,Jl,ji),ji.x===1&&ji.y===1&&ji.z===1?this.matrixWorldInverse.copy(this.matrixWorld).invert():this.matrixWorldInverse.compose(Zl,Jl,ji.set(1,1,1)).invert()}clone(){return new this.constructor().copy(this)}},Br=new L,Tf=new Ue,wf=new Ue,_n=class extends Xr{constructor(e=50,t=1,n=.1,i=2e3){super(),this.isPerspectiveCamera=!0,this.type="PerspectiveCamera",this.fov=e,this.zoom=1,this.near=n,this.far=i,this.focus=10,this.aspect=t,this.view=null,this.filmGauge=35,this.filmOffset=0,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.fov=e.fov,this.zoom=e.zoom,this.near=e.near,this.far=e.far,this.focus=e.focus,this.aspect=e.aspect,this.view=e.view===null?null:Object.assign({},e.view),this.filmGauge=e.filmGauge,this.filmOffset=e.filmOffset,this}setFocalLength(e){let t=.5*this.getFilmHeight()/e;this.fov=2*ua*Math.atan(t),this.updateProjectionMatrix()}getFocalLength(){let e=Math.tan(.5*sa*this.fov);return .5*this.getFilmHeight()/e}getEffectiveFOV(){return 2*ua*Math.atan(Math.tan(.5*sa*this.fov)/this.zoom)}getFilmWidth(){return this.filmGauge*Math.min(this.aspect,1)}getFilmHeight(){return this.filmGauge/Math.max(this.aspect,1)}getViewBounds(e,t,n){Br.set(-1,-1,.5).applyMatrix4(this.projectionMatrixInverse),t.set(Br.x,Br.y).multiplyScalar(-e/Br.z),Br.set(1,1,.5).applyMatrix4(this.projectionMatrixInverse),n.set(Br.x,Br.y).multiplyScalar(-e/Br.z)}getViewSize(e,t){return this.getViewBounds(e,Tf,wf),t.subVectors(wf,Tf)}setViewOffset(e,t,n,i,s,a){this.aspect=e/t,this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=this.near,t=e*Math.tan(.5*sa*this.fov)/this.zoom,n=2*t,i=this.aspect*n,s=-.5*i,a=this.view;if(this.view!==null&&this.view.enabled){let c=a.fullWidth,l=a.fullHeight;s+=a.offsetX*i/c,t-=a.offsetY*n/l,i*=a.width/c,n*=a.height/l}let o=this.filmOffset;o!==0&&(s+=e*o/this.getFilmWidth()),this.projectionMatrix.makePerspective(s,s+i,t,t-n,e,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.fov=this.fov,t.object.zoom=this.zoom,t.object.near=this.near,t.object.far=this.far,t.object.focus=this.focus,t.object.aspect=this.aspect,this.view!==null&&(t.object.view=Object.assign({},this.view)),t.object.filmGauge=this.filmGauge,t.object.filmOffset=this.filmOffset,t}};var Tu=class extends Wc{constructor(){super(new _n(90,1,.5,500)),this.isPointLightShadow=!0}},qr=class extends fs{constructor(e,t,n=0,i=2){super(e,t),this.isPointLight=!0,this.type="PointLight",this.distance=n,this.decay=i,this.shadow=new Tu}get power(){return 4*this.intensity*Math.PI}set power(e){this.intensity=e/(4*Math.PI)}dispose(){super.dispose(),this.shadow.dispose()}copy(e,t){return super.copy(e,t),this.distance=e.distance,this.decay=e.decay,this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.distance=this.distance,t.object.decay=this.decay,t.object.shadow=this.shadow.toJSON(),t}},_a=class extends Xr{constructor(e=-1,t=1,n=1,i=-1,s=.1,a=2e3){super(),this.isOrthographicCamera=!0,this.type="OrthographicCamera",this.zoom=1,this.view=null,this.left=e,this.right=t,this.top=n,this.bottom=i,this.near=s,this.far=a,this.updateProjectionMatrix()}copy(e,t){return super.copy(e,t),this.left=e.left,this.right=e.right,this.top=e.top,this.bottom=e.bottom,this.near=e.near,this.far=e.far,this.zoom=e.zoom,this.view=e.view===null?null:Object.assign({},e.view),this}setViewOffset(e,t,n,i,s,a){this.view===null&&(this.view={enabled:!0,fullWidth:1,fullHeight:1,offsetX:0,offsetY:0,width:1,height:1}),this.view.enabled=!0,this.view.fullWidth=e,this.view.fullHeight=t,this.view.offsetX=n,this.view.offsetY=i,this.view.width=s,this.view.height=a,this.updateProjectionMatrix()}clearViewOffset(){this.view!==null&&(this.view.enabled=!1),this.updateProjectionMatrix()}updateProjectionMatrix(){let e=(this.right-this.left)/(2*this.zoom),t=(this.top-this.bottom)/(2*this.zoom),n=(this.right+this.left)/2,i=(this.top+this.bottom)/2,s=n-e,a=n+e,o=i+t,c=i-t;if(this.view!==null&&this.view.enabled){let l=(this.right-this.left)/this.view.fullWidth/this.zoom,d=(this.top-this.bottom)/this.view.fullHeight/this.zoom;s+=l*this.view.offsetX,a=s+l*this.view.width,o-=d*this.view.offsetY,c=o-d*this.view.height}this.projectionMatrix.makeOrthographic(s,a,o,c,this.near,this.far,this.coordinateSystem,this.reversedDepth),this.projectionMatrixInverse.copy(this.projectionMatrix).invert()}toJSON(e){let t=super.toJSON(e);return t.object.zoom=this.zoom,t.object.left=this.left,t.object.right=this.right,t.object.top=this.top,t.object.bottom=this.bottom,t.object.near=this.near,t.object.far=this.far,this.view!==null&&(t.object.view=Object.assign({},this.view)),t}},wu=class extends Wc{constructor(){super(new _a(-5,5,5,-5,.5,500)),this.isDirectionalLightShadow=!0}},ms=class extends fs{constructor(e,t){super(e,t),this.isDirectionalLight=!0,this.type="DirectionalLight",this.position.copy(hn.DEFAULT_UP),this.updateMatrix(),this.target=new hn,this.shadow=new wu}dispose(){super.dispose(),this.shadow.dispose()}copy(e){return super.copy(e),this.target=e.target.clone(),this.shadow=e.shadow.clone(),this}toJSON(e){let t=super.toJSON(e);return t.object.shadow=this.shadow.toJSON(),t.object.target=this.target.uuid,t}},Fo=class extends fs{constructor(e,t){super(e,t),this.isAmbientLight=!0,this.type="AmbientLight"}};var Qv=new ct,e_=new ct,t_=new ct;var ia=-90,jc=class extends hn{constructor(e,t,n){super(),this.type="CubeCamera",this.renderTarget=n,this.coordinateSystem=null,this.activeMipmapLevel=0;let i=new _n(ia,1,e,t);i.layers=this.layers,this.add(i);let s=new _n(ia,1,e,t);s.layers=this.layers,this.add(s);let a=new _n(ia,1,e,t);a.layers=this.layers,this.add(a);let o=new _n(ia,1,e,t);o.layers=this.layers,this.add(o);let c=new _n(ia,1,e,t);c.layers=this.layers,this.add(c);let l=new _n(ia,1,e,t);l.layers=this.layers,this.add(l)}updateCoordinateSystem(){let e=this.coordinateSystem,t=this.children.concat(),[n,i,s,a,o,c]=t;for(let l of t)this.remove(l);if(e===br)n.up.set(0,1,0),n.lookAt(1,0,0),i.up.set(0,1,0),i.lookAt(-1,0,0),s.up.set(0,0,-1),s.lookAt(0,1,0),a.up.set(0,0,1),a.lookAt(0,-1,0),o.up.set(0,1,0),o.lookAt(0,0,1),c.up.set(0,1,0),c.lookAt(0,0,-1);else{if(e!==la)throw new Error("THREE.CubeCamera.updateCoordinateSystem(): Invalid coordinate system: "+e);n.up.set(0,-1,0),n.lookAt(-1,0,0),i.up.set(0,-1,0),i.lookAt(1,0,0),s.up.set(0,0,1),s.lookAt(0,1,0),a.up.set(0,0,-1),a.lookAt(0,-1,0),o.up.set(0,-1,0),o.lookAt(0,0,1),c.up.set(0,-1,0),c.lookAt(0,0,-1)}for(let l of t)this.add(l),l.updateMatrixWorld()}update(e,t){this.parent===null&&this.updateMatrixWorld();let{renderTarget:n,activeMipmapLevel:i}=this;this.coordinateSystem!==e.coordinateSystem&&(this.coordinateSystem=e.coordinateSystem,this.updateCoordinateSystem());let[s,a,o,c,l,d]=this.children,p=e.getRenderTarget(),v=e.getActiveCubeFace(),_=e.getActiveMipmapLevel(),M=e.xr.enabled;e.xr.enabled=!1;let x=n.texture.generateMipmaps;n.texture.generateMipmaps=!1;let u=!1;u=e.isWebGLRenderer===!0?e.state.buffers.depth.getReversed():e.reversedDepthBuffer,e.setRenderTarget(n,0,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,s),e.setRenderTarget(n,1,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,a),e.setRenderTarget(n,2,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,o),e.setRenderTarget(n,3,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,c),e.setRenderTarget(n,4,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,l),n.texture.generateMipmaps=x,e.setRenderTarget(n,5,i),u&&e.autoClear===!1&&e.clearDepth(),e.render(t,d),e.setRenderTarget(p,v,_),e.xr.enabled=M,n.texture.needsPMREMUpdate=!0}},Xc=class extends _n{constructor(e=[]){super(),this.isArrayCamera=!0,this.isMultiViewCamera=!1,this.cameras=e}};var n_=new L,i_=new sn,r_=new L,s_=new L,a_=new L;var o_=new L,l_=new sn,c_=new L,h_=new L;var Dd="\\[\\]\\.:\\/",hg=new RegExp("["+Dd+"]","g"),pu="[^"+Dd+"]",ug="[^"+Dd.replace("\\.","")+"]",dg=new RegExp("^"+/((?:WC+[\/:])*)/.source.replace("WC",pu)+/(WCOD+)?/.source.replace("WCOD",ug)+/(?:\.(WC+)(?:\[(.+)\])?)?/.source.replace("WC",pu)+/\.(WC+)(?:\[(.+)\])?/.source.replace("WC",pu)+"$"),pg=["material","materials","bones","map"],tn=class r{constructor(e,t,n){this.path=t,this.parsedPath=n||r.parseTrackName(t),this.node=r.findNode(e,this.parsedPath.nodeName),this.rootNode=e,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}static create(e,t,n){return e&&e.isAnimationObjectGroup?new r.Composite(e,t,n):new r(e,t,n)}static sanitizeNodeName(e){return e.replace(/\s/g,"_").replace(hg,"")}static parseTrackName(e){let t=dg.exec(e);if(t===null)throw new Error("PropertyBinding: Cannot parse trackName: "+e);let n={nodeName:t[2],objectName:t[3],objectIndex:t[4],propertyName:t[5],propertyIndex:t[6]},i=n.nodeName&&n.nodeName.lastIndexOf(".");if(i!==void 0&&i!==-1){let s=n.nodeName.substring(i+1);pg.indexOf(s)!==-1&&(n.nodeName=n.nodeName.substring(0,i),n.objectName=s)}if(n.propertyName===null||n.propertyName.length===0)throw new Error("PropertyBinding: can not parse propertyName from trackName: "+e);return n}static findNode(e,t){if(t===void 0||t===""||t==="."||t===-1||t===e.name||t===e.uuid)return e;if(e.skeleton){let n=e.skeleton.getBoneByName(t);if(n!==void 0)return n}if(e.children){let n=function(s){for(let a=0;a<s.length;a++){let o=s[a];if(o.name===t||o.uuid===t)return o;let c=n(o.children);if(c)return c}return null},i=n(e.children);if(i)return i}return null}_getValue_unavailable(){}_setValue_unavailable(){}_getValue_direct(e,t){e[t]=this.targetObject[this.propertyName]}_getValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)e[t++]=n[i]}_getValue_arrayElement(e,t){e[t]=this.resolvedProperty[this.propertyIndex]}_getValue_toArray(e,t){this.resolvedProperty.toArray(e,t)}_setValue_direct(e,t){this.targetObject[this.propertyName]=e[t]}_setValue_direct_setNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.needsUpdate=!0}_setValue_direct_setMatrixWorldNeedsUpdate(e,t){this.targetObject[this.propertyName]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_array(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++]}_setValue_array_setNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.needsUpdate=!0}_setValue_array_setMatrixWorldNeedsUpdate(e,t){let n=this.resolvedProperty;for(let i=0,s=n.length;i!==s;++i)n[i]=e[t++];this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_arrayElement(e,t){this.resolvedProperty[this.propertyIndex]=e[t]}_setValue_arrayElement_setNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.needsUpdate=!0}_setValue_arrayElement_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty[this.propertyIndex]=e[t],this.targetObject.matrixWorldNeedsUpdate=!0}_setValue_fromArray(e,t){this.resolvedProperty.fromArray(e,t)}_setValue_fromArray_setNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.needsUpdate=!0}_setValue_fromArray_setMatrixWorldNeedsUpdate(e,t){this.resolvedProperty.fromArray(e,t),this.targetObject.matrixWorldNeedsUpdate=!0}_getValue_unbound(e,t){this.bind(),this.getValue(e,t)}_setValue_unbound(e,t){this.bind(),this.setValue(e,t)}bind(){let e=this.node,t=this.parsedPath,n=t.objectName,i=t.propertyName,s=t.propertyIndex;if(e||(e=r.findNode(this.rootNode,t.nodeName),this.node=e),this.getValue=this._getValue_unavailable,this.setValue=this._setValue_unavailable,!e)return void dt("PropertyBinding: No target node found for track: "+this.path+".");if(n){let l=t.objectIndex;switch(n){case"materials":if(!e.material)return void gt("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.materials)return void gt("PropertyBinding: Can not bind to material.materials as node.material does not have a materials array.",this);e=e.material.materials;break;case"bones":if(!e.skeleton)return void gt("PropertyBinding: Can not bind to bones as node does not have a skeleton.",this);e=e.skeleton.bones;for(let d=0;d<e.length;d++)if(e[d].name===l){l=d;break}break;case"map":if("map"in e){e=e.map;break}if(!e.material)return void gt("PropertyBinding: Can not bind to material as node does not have a material.",this);if(!e.material.map)return void gt("PropertyBinding: Can not bind to material.map as node.material does not have a map.",this);e=e.material.map;break;default:if(e[n]===void 0)return void gt("PropertyBinding: Can not bind to objectName of node undefined.",this);e=e[n]}if(l!==void 0){if(e[l]===void 0)return void gt("PropertyBinding: Trying to bind to objectIndex of objectName, but is undefined.",this,e);e=e[l]}}let a=e[i];if(a===void 0)return void gt("PropertyBinding: Trying to update property for track: "+t.nodeName+"."+i+" but it wasn't found.",e);let o=this.Versioning.None;this.targetObject=e,e.isMaterial===!0?o=this.Versioning.NeedsUpdate:e.isObject3D===!0&&(o=this.Versioning.MatrixWorldNeedsUpdate);let c=this.BindingType.Direct;if(s!==void 0){if(i==="morphTargetInfluences"){if(!e.geometry)return void gt("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.",this);if(!e.geometry.morphAttributes)return void gt("PropertyBinding: Can not bind to morphTargetInfluences because node does not have a geometry.morphAttributes.",this);e.morphTargetDictionary[s]!==void 0&&(s=e.morphTargetDictionary[s])}c=this.BindingType.ArrayElement,this.resolvedProperty=a,this.propertyIndex=s}else a.fromArray!==void 0&&a.toArray!==void 0?(c=this.BindingType.HasFromToArray,this.resolvedProperty=a):Array.isArray(a)?(c=this.BindingType.EntireArray,this.resolvedProperty=a):this.propertyName=i;this.getValue=this.GetterByBindingType[c],this.setValue=this.SetterByBindingTypeAndVersioning[c][o]}unbind(){this.node=null,this.getValue=this._getValue_unbound,this.setValue=this._setValue_unbound}};tn.Composite=class{constructor(r,e,t){let n=t||tn.parseTrackName(e);this._targetGroup=r,this._bindings=r.subscribe_(e,n)}getValue(r,e){this.bind();let t=this._targetGroup.nCachedObjects_,n=this._bindings[t];n!==void 0&&n.getValue(r,e)}setValue(r,e){let t=this._bindings;for(let n=this._targetGroup.nCachedObjects_,i=t.length;n!==i;++n)t[n].setValue(r,e)}bind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].bind()}unbind(){let r=this._bindings;for(let e=this._targetGroup.nCachedObjects_,t=r.length;e!==t;++e)r[e].unbind()}},tn.prototype.BindingType={Direct:0,EntireArray:1,ArrayElement:2,HasFromToArray:3},tn.prototype.Versioning={None:0,NeedsUpdate:1,MatrixWorldNeedsUpdate:2},tn.prototype.GetterByBindingType=[tn.prototype._getValue_direct,tn.prototype._getValue_array,tn.prototype._getValue_arrayElement,tn.prototype._getValue_toArray],tn.prototype.SetterByBindingTypeAndVersioning=[[tn.prototype._setValue_direct,tn.prototype._setValue_direct_setNeedsUpdate,tn.prototype._setValue_direct_setMatrixWorldNeedsUpdate],[tn.prototype._setValue_array,tn.prototype._setValue_array_setNeedsUpdate,tn.prototype._setValue_array_setMatrixWorldNeedsUpdate],[tn.prototype._setValue_arrayElement,tn.prototype._setValue_arrayElement_setNeedsUpdate,tn.prototype._setValue_arrayElement_setMatrixWorldNeedsUpdate],[tn.prototype._setValue_fromArray,tn.prototype._setValue_fromArray_setNeedsUpdate,tn.prototype._setValue_fromArray_setMatrixWorldNeedsUpdate]];var u_=new Float32Array(1);var Af=new ct,xa=class{constructor(e,t,n=0,i=1/0){this.ray=new Yi(e,t),this.near=n,this.far=i,this.camera=null,this.layers=new pa,this.params={Mesh:{},Line:{threshold:1},LOD:{},Points:{threshold:1},Sprite:{}}}set(e,t){this.ray.set(e,t)}setFromCamera(e,t){t.isPerspectiveCamera?(this.ray.origin.setFromMatrixPosition(t.matrixWorld),this.ray.direction.set(e.x,e.y,.5).unproject(t).sub(this.ray.origin).normalize(),this.camera=t):t.isOrthographicCamera?(this.ray.origin.set(e.x,e.y,(t.near+t.far)/(t.near-t.far)).unproject(t),this.ray.direction.set(0,0,-1).transformDirection(t.matrixWorld),this.camera=t):gt("Raycaster: Unsupported camera type: "+t.type)}setFromXRController(e){return Af.identity().extractRotation(e.matrixWorld),this.ray.origin.setFromMatrixPosition(e.matrixWorld),this.ray.direction.set(0,0,-1).applyMatrix4(Af),this}intersectObject(e,t=!0,n=[]){return Au(e,this,n,t),n.sort(Cf),n}intersectObjects(e,t=!0,n=[]){for(let i=0,s=e.length;i<s;i++)Au(e[i],this,n,t);return n.sort(Cf),n}};function Cf(r,e){return r.distance-e.distance}function Au(r,e,t,n){let i=!0;if(r.layers.test(e.layers)&&r.raycast(e,t)===!1&&(i=!1),i===!0&&n===!0){let s=r.children;for(let a=0,o=s.length;a<o;a++)Au(s[a],e,t,!0)}}var ya=class{constructor(e=1,t=0,n=0){this.radius=e,this.phi=t,this.theta=n}set(e,t,n){return this.radius=e,this.phi=t,this.theta=n,this}copy(e){return this.radius=e.radius,this.phi=e.phi,this.theta=e.theta,this}makeSafe(){return this.phi=Et(this.phi,1e-6,Math.PI-1e-6),this}setFromVector3(e){return this.setFromCartesianCoords(e.x,e.y,e.z)}setFromCartesianCoords(e,t,n){return this.radius=Math.sqrt(e*e+t*t+n*n),this.radius===0?(this.theta=0,this.phi=0):(this.theta=Math.atan2(e,n),this.phi=Math.acos(Et(t/this.radius,-1,1))),this}clone(){return new this.constructor().copy(this)}};var d_=new Ue;var p_=new L,f_=new L,m_=new L,g_=new L,v_=new L,__=new L,x_=new L;var y_=new L;var M_=new L,b_=new ct,S_=new ct;var E_=new L,T_=new We,w_=new We;var Bo=class extends yo{constructor(e=10,t=10,n=4473924,i=8947848){n=new We(n),i=new We(i);let s=t/2,a=e/t,o=e/2,c=[],l=[];for(let p=0,v=0,_=-o;p<=t;p++,_+=a){c.push(-o,0,_,o,0,_),c.push(_,0,-o,_,0,o);let M=p===s?n:i;M.toArray(l,v),v+=3,M.toArray(l,v),v+=3,M.toArray(l,v),v+=3,M.toArray(l,v),v+=3}let d=new Lt;d.setAttribute("position",new nt(c,3)),d.setAttribute("color",new nt(l,3)),super(d,new Sr({vertexColors:!0,toneMapped:!1})),this.type="GridHelper"}dispose(){this.geometry.dispose(),this.material.dispose()}};var A_=new L,C_=new L,R_=new L;var P_=new L,I_=new Xr;var L_=new Rn;var zo=class extends yo{constructor(e,t=16776960){let n=new Uint16Array([0,1,1,2,2,3,3,0,4,5,5,6,6,7,7,4,0,4,1,5,2,6,3,7]),i=new Lt;i.setIndex(new An(n,1)),i.setAttribute("position",new nt([1,1,1,-1,1,1,-1,-1,1,1,-1,1,1,1,-1,-1,1,-1,-1,-1,-1,1,-1,-1],3)),super(i,new Sr({color:t,toneMapped:!1})),this.box=e,this.type="Box3Helper",this.geometry.computeBoundingSphere()}updateMatrixWorld(e){let t=this.box;t.isEmpty()||(t.getCenter(this.position),t.getSize(this.scale),this.scale.multiplyScalar(.5),super.updateMatrixWorld(e))}dispose(){this.geometry.dispose(),this.material.dispose()}};var D_=new L;var ko=class extends qi{constructor(e,t=null){super(),this.object=e,this.domElement=t,this.enabled=!0,this.state=-1,this.keys={},this.mouseButtons={LEFT:null,MIDDLE:null,RIGHT:null},this.touches={ONE:null,TWO:null}}connect(e){e!==void 0?(this.domElement!==null&&this.disconnect(),this.domElement=e):dt("Controls: connect() now requires an element.")}disconnect(){}dispose(){}update(){}};function Ud(r,e,t,n){let i=function(s){switch(s){case ui:case ju:return{byteLength:1,components:1};case Ta:case Xu:case Ti:return{byteLength:2,components:1};case $c:case Qc:return{byteLength:2,components:4};case Ui:case Kc:case Ei:return{byteLength:4,components:1};case qu:case Yu:return{byteLength:4,components:3}}throw new Error(`Unknown texture type ${s}.`)}(n);switch(t){case 1021:return r*e;case eh:case th:return r*e/i.components*i.byteLength;case 1030:case 1031:return r*e*2/i.components*i.byteLength;case 1022:return r*e*3/i.components*i.byteLength;case Ni:case 1033:return r*e*4/i.components*i.byteLength;case 33776:case 33777:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 33778:case 33779:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 35841:case 35843:return Math.max(r,16)*Math.max(e,8)/4;case 35840:case 35842:return Math.max(r,8)*Math.max(e,8)/2;case 36196:case 37492:case 37488:case 37489:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*8;case 37496:case 37490:case 37491:case 37808:return Math.floor((r+3)/4)*Math.floor((e+3)/4)*16;case 37809:return Math.floor((r+4)/5)*Math.floor((e+3)/4)*16;case 37810:return Math.floor((r+4)/5)*Math.floor((e+4)/5)*16;case 37811:return Math.floor((r+5)/6)*Math.floor((e+4)/5)*16;case 37812:return Math.floor((r+5)/6)*Math.floor((e+5)/6)*16;case 37813:return Math.floor((r+7)/8)*Math.floor((e+4)/5)*16;case 37814:return Math.floor((r+7)/8)*Math.floor((e+5)/6)*16;case 37815:return Math.floor((r+7)/8)*Math.floor((e+7)/8)*16;case 37816:return Math.floor((r+9)/10)*Math.floor((e+4)/5)*16;case 37817:return Math.floor((r+9)/10)*Math.floor((e+5)/6)*16;case 37818:return Math.floor((r+9)/10)*Math.floor((e+7)/8)*16;case 37819:return Math.floor((r+9)/10)*Math.floor((e+9)/10)*16;case 37820:return Math.floor((r+11)/12)*Math.floor((e+9)/10)*16;case 37821:return Math.floor((r+11)/12)*Math.floor((e+11)/12)*16;case 36492:case 36494:case 36495:return Math.ceil(r/4)*Math.ceil(e/4)*16;case 36283:case 36284:return Math.ceil(r/4)*Math.ceil(e/4)*8;case 36285:case 36286:return Math.ceil(r/4)*Math.ceil(e/4)*16}throw new Error(`Unable to determine texture byte length for ${t} format.`)}typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("register",{detail:{revision:Ql}})),typeof window<"u"&&(window.__THREE__?dt("WARNING: Multiple instances of Three.js being imported."):window.__THREE__=Ql);function Wm(){let r=null,e=!1,t=null,n=null;function i(s,a){t(s,a),n=r.requestAnimationFrame(i)}return{start:function(){e!==!0&&t!==null&&(n=r.requestAnimationFrame(i),e=!0)},stop:function(){r.cancelAnimationFrame(n),e=!1},setAnimationLoop:function(s){t=s},setContext:function(s){r=s}}}function fg(r){let e=new WeakMap;return{get:function(t){return t.isInterleavedBufferAttribute&&(t=t.data),e.get(t)},remove:function(t){t.isInterleavedBufferAttribute&&(t=t.data);let n=e.get(t);n&&(r.deleteBuffer(n.buffer),e.delete(t))},update:function(t,n){if(t.isInterleavedBufferAttribute&&(t=t.data),t.isGLBufferAttribute){let s=e.get(t);return void((!s||s.version<t.version)&&e.set(t,{buffer:t.buffer,type:t.type,bytesPerElement:t.elementSize,version:t.version}))}let i=e.get(t);if(i===void 0)e.set(t,function(s,a){let o=s.array,c=s.usage,l=o.byteLength,d=r.createBuffer(),p;if(r.bindBuffer(a,d),r.bufferData(a,o,c),s.onUploadCallback(),o instanceof Float32Array)p=r.FLOAT;else if(typeof Float16Array<"u"&&o instanceof Float16Array)p=r.HALF_FLOAT;else if(o instanceof Uint16Array)p=s.isFloat16BufferAttribute?r.HALF_FLOAT:r.UNSIGNED_SHORT;else if(o instanceof Int16Array)p=r.SHORT;else if(o instanceof Uint32Array)p=r.UNSIGNED_INT;else if(o instanceof Int32Array)p=r.INT;else if(o instanceof Int8Array)p=r.BYTE;else if(o instanceof Uint8Array)p=r.UNSIGNED_BYTE;else{if(!(o instanceof Uint8ClampedArray))throw new Error("THREE.WebGLAttributes: Unsupported buffer data format: "+o);p=r.UNSIGNED_BYTE}return{buffer:d,type:p,bytesPerElement:o.BYTES_PER_ELEMENT,version:s.version,size:l}}(t,n));else if(i.version<t.version){if(i.size!==t.array.byteLength)throw new Error("THREE.WebGLAttributes: The size of the buffer attribute's array buffer does not match the original size. Resizing buffer attributes is not supported.");(function(s,a,o){let c=a.array,l=a.updateRanges;if(r.bindBuffer(o,s),l.length===0)r.bufferSubData(o,0,c);else{l.sort((p,v)=>p.start-v.start);let d=0;for(let p=1;p<l.length;p++){let v=l[d],_=l[p];_.start<=v.start+v.count+1?v.count=Math.max(v.count,_.start+_.count-v.start):(++d,l[d]=_)}l.length=d+1;for(let p=0,v=l.length;p<v;p++){let _=l[p];r.bufferSubData(o,_.start*c.BYTES_PER_ELEMENT,c,_.start,_.count)}a.clearUpdateRanges()}a.onUploadCallback()})(i.buffer,t,n),i.version=t.version}}}}var At={alphahash_fragment:`#ifdef USE_ALPHAHASH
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
}`},Ze={common:{diffuse:{value:new We(16777215)},opacity:{value:1},map:{value:null},mapTransform:{value:new bt},alphaMap:{value:null},alphaMapTransform:{value:new bt},alphaTest:{value:0}},specularmap:{specularMap:{value:null},specularMapTransform:{value:new bt}},envmap:{envMap:{value:null},envMapRotation:{value:new bt},flipEnvMap:{value:-1},reflectivity:{value:1},ior:{value:1.5},refractionRatio:{value:.98},dfgLUT:{value:null}},aomap:{aoMap:{value:null},aoMapIntensity:{value:1},aoMapTransform:{value:new bt}},lightmap:{lightMap:{value:null},lightMapIntensity:{value:1},lightMapTransform:{value:new bt}},bumpmap:{bumpMap:{value:null},bumpMapTransform:{value:new bt},bumpScale:{value:1}},normalmap:{normalMap:{value:null},normalMapTransform:{value:new bt},normalScale:{value:new Ue(1,1)}},displacementmap:{displacementMap:{value:null},displacementMapTransform:{value:new bt},displacementScale:{value:1},displacementBias:{value:0}},emissivemap:{emissiveMap:{value:null},emissiveMapTransform:{value:new bt}},metalnessmap:{metalnessMap:{value:null},metalnessMapTransform:{value:new bt}},roughnessmap:{roughnessMap:{value:null},roughnessMapTransform:{value:new bt}},gradientmap:{gradientMap:{value:null}},fog:{fogDensity:{value:25e-5},fogNear:{value:1},fogFar:{value:2e3},fogColor:{value:new We(16777215)}},lights:{ambientLightColor:{value:[]},lightProbe:{value:[]},directionalLights:{value:[],properties:{direction:{},color:{}}},directionalLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},directionalShadowMatrix:{value:[]},spotLights:{value:[],properties:{color:{},position:{},direction:{},distance:{},coneCos:{},penumbraCos:{},decay:{}}},spotLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{}}},spotLightMap:{value:[]},spotLightMatrix:{value:[]},pointLights:{value:[],properties:{color:{},position:{},decay:{},distance:{}}},pointLightShadows:{value:[],properties:{shadowIntensity:1,shadowBias:{},shadowNormalBias:{},shadowRadius:{},shadowMapSize:{},shadowCameraNear:{},shadowCameraFar:{}}},pointShadowMatrix:{value:[]},hemisphereLights:{value:[],properties:{direction:{},skyColor:{},groundColor:{}}},rectAreaLights:{value:[],properties:{color:{},position:{},width:{},height:{}}},ltc_1:{value:null},ltc_2:{value:null}},points:{diffuse:{value:new We(16777215)},opacity:{value:1},size:{value:1},scale:{value:1},map:{value:null},alphaMap:{value:null},alphaMapTransform:{value:new bt},alphaTest:{value:0},uvTransform:{value:new bt}},sprite:{diffuse:{value:new We(16777215)},opacity:{value:1},center:{value:new Ue(.5,.5)},rotation:{value:0},map:{value:null},mapTransform:{value:new bt},alphaMap:{value:null},alphaMapTransform:{value:new bt},alphaTest:{value:0}}},$i={basic:{uniforms:Bn([Ze.common,Ze.specularmap,Ze.envmap,Ze.aomap,Ze.lightmap,Ze.fog]),vertexShader:At.meshbasic_vert,fragmentShader:At.meshbasic_frag},lambert:{uniforms:Bn([Ze.common,Ze.specularmap,Ze.envmap,Ze.aomap,Ze.lightmap,Ze.emissivemap,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.fog,Ze.lights,{emissive:{value:new We(0)},envMapIntensity:{value:1}}]),vertexShader:At.meshlambert_vert,fragmentShader:At.meshlambert_frag},phong:{uniforms:Bn([Ze.common,Ze.specularmap,Ze.envmap,Ze.aomap,Ze.lightmap,Ze.emissivemap,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.fog,Ze.lights,{emissive:{value:new We(0)},specular:{value:new We(1118481)},shininess:{value:30},envMapIntensity:{value:1}}]),vertexShader:At.meshphong_vert,fragmentShader:At.meshphong_frag},standard:{uniforms:Bn([Ze.common,Ze.envmap,Ze.aomap,Ze.lightmap,Ze.emissivemap,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.roughnessmap,Ze.metalnessmap,Ze.fog,Ze.lights,{emissive:{value:new We(0)},roughness:{value:1},metalness:{value:0},envMapIntensity:{value:1}}]),vertexShader:At.meshphysical_vert,fragmentShader:At.meshphysical_frag},toon:{uniforms:Bn([Ze.common,Ze.aomap,Ze.lightmap,Ze.emissivemap,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.gradientmap,Ze.fog,Ze.lights,{emissive:{value:new We(0)}}]),vertexShader:At.meshtoon_vert,fragmentShader:At.meshtoon_frag},matcap:{uniforms:Bn([Ze.common,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,Ze.fog,{matcap:{value:null}}]),vertexShader:At.meshmatcap_vert,fragmentShader:At.meshmatcap_frag},points:{uniforms:Bn([Ze.points,Ze.fog]),vertexShader:At.points_vert,fragmentShader:At.points_frag},dashed:{uniforms:Bn([Ze.common,Ze.fog,{scale:{value:1},dashSize:{value:1},totalSize:{value:2}}]),vertexShader:At.linedashed_vert,fragmentShader:At.linedashed_frag},depth:{uniforms:Bn([Ze.common,Ze.displacementmap]),vertexShader:At.depth_vert,fragmentShader:At.depth_frag},normal:{uniforms:Bn([Ze.common,Ze.bumpmap,Ze.normalmap,Ze.displacementmap,{opacity:{value:1}}]),vertexShader:At.meshnormal_vert,fragmentShader:At.meshnormal_frag},sprite:{uniforms:Bn([Ze.sprite,Ze.fog]),vertexShader:At.sprite_vert,fragmentShader:At.sprite_frag},background:{uniforms:{uvTransform:{value:new bt},t2D:{value:null},backgroundIntensity:{value:1}},vertexShader:At.background_vert,fragmentShader:At.background_frag},backgroundCube:{uniforms:{envMap:{value:null},flipEnvMap:{value:-1},backgroundBlurriness:{value:0},backgroundIntensity:{value:1},backgroundRotation:{value:new bt}},vertexShader:At.backgroundCube_vert,fragmentShader:At.backgroundCube_frag},cube:{uniforms:{tCube:{value:null},tFlip:{value:-1},opacity:{value:1}},vertexShader:At.cube_vert,fragmentShader:At.cube_frag},equirect:{uniforms:{tEquirect:{value:null}},vertexShader:At.equirect_vert,fragmentShader:At.equirect_frag},distance:{uniforms:Bn([Ze.common,Ze.displacementmap,{referencePosition:{value:new L},nearDistance:{value:1},farDistance:{value:1e3}}]),vertexShader:At.distance_vert,fragmentShader:At.distance_frag},shadow:{uniforms:Bn([Ze.lights,Ze.fog,{color:{value:new We(0)},opacity:{value:1}}]),vertexShader:At.shadow_vert,fragmentShader:At.shadow_frag}};$i.physical={uniforms:Bn([$i.standard.uniforms,{clearcoat:{value:0},clearcoatMap:{value:null},clearcoatMapTransform:{value:new bt},clearcoatNormalMap:{value:null},clearcoatNormalMapTransform:{value:new bt},clearcoatNormalScale:{value:new Ue(1,1)},clearcoatRoughness:{value:0},clearcoatRoughnessMap:{value:null},clearcoatRoughnessMapTransform:{value:new bt},dispersion:{value:0},iridescence:{value:0},iridescenceMap:{value:null},iridescenceMapTransform:{value:new bt},iridescenceIOR:{value:1.3},iridescenceThicknessMinimum:{value:100},iridescenceThicknessMaximum:{value:400},iridescenceThicknessMap:{value:null},iridescenceThicknessMapTransform:{value:new bt},sheen:{value:0},sheenColor:{value:new We(0)},sheenColorMap:{value:null},sheenColorMapTransform:{value:new bt},sheenRoughness:{value:1},sheenRoughnessMap:{value:null},sheenRoughnessMapTransform:{value:new bt},transmission:{value:0},transmissionMap:{value:null},transmissionMapTransform:{value:new bt},transmissionSamplerSize:{value:new Ue},transmissionSamplerMap:{value:null},thickness:{value:0},thicknessMap:{value:null},thicknessMapTransform:{value:new bt},attenuationDistance:{value:0},attenuationColor:{value:new We(0)},specularColor:{value:new We(1,1,1)},specularColorMap:{value:null},specularColorMapTransform:{value:new bt},specularIntensity:{value:1},specularIntensityMap:{value:null},specularIntensityMapTransform:{value:new bt},anisotropyVector:{value:new Ue},anisotropyMap:{value:null},anisotropyMapTransform:{value:new bt}}]),vertexShader:At.meshphysical_vert,fragmentShader:At.meshphysical_frag};var ch={r:0,b:0,g:0},Es=new Kn,mg=new ct;function gg(r,e,t,n,i,s){let a=new We(0),o,c,l=i===!0?0:1,d=null,p=0,v=null;function _(x){let u=x.isScene===!0?x.background:null;if(u&&u.isTexture){let f=x.backgroundBlurriness>0;u=e.get(u,f)}return u}function M(x,u){x.getRGB(ch,Ld(r)),t.buffers.color.setClear(ch.r,ch.g,ch.b,u,s)}return{getClearColor:function(){return a},setClearColor:function(x,u=1){a.set(x),l=u,M(a,l)},getClearAlpha:function(){return l},setClearAlpha:function(x){l=x,M(a,l)},render:function(x){let u=!1,f=_(x);f===null?M(a,l):f&&f.isColor&&(M(f,1),u=!0);let g=r.xr.getEnvironmentBlendMode();g==="additive"?t.buffers.color.setClear(0,0,0,1,s):g==="alpha-blend"&&t.buffers.color.setClear(0,0,0,0,s),(r.autoClear||u)&&(t.buffers.depth.setTest(!0),t.buffers.depth.setMask(!0),t.buffers.color.setMask(!0),r.clear(r.autoClearColor,r.autoClearDepth,r.autoClearStencil))},addToRenderList:function(x,u){let f=_(u);f&&(f.isCubeTexture||f.mapping===Vo)?(c===void 0&&(c=new Dt(new Pn(1,1,1),new qn({name:"BackgroundCubeMaterial",uniforms:Ss($i.backgroundCube.uniforms),vertexShader:$i.backgroundCube.vertexShader,fragmentShader:$i.backgroundCube.fragmentShader,side:Qn,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),c.geometry.deleteAttribute("normal"),c.geometry.deleteAttribute("uv"),c.onBeforeRender=function(g,E,T){this.matrixWorld.copyPosition(T.matrixWorld)},Object.defineProperty(c.material,"envMap",{get:function(){return this.uniforms.envMap.value}}),n.update(c)),Es.copy(u.backgroundRotation),Es.x*=-1,Es.y*=-1,Es.z*=-1,f.isCubeTexture&&f.isRenderTargetTexture===!1&&(Es.y*=-1,Es.z*=-1),c.material.uniforms.envMap.value=f,c.material.uniforms.flipEnvMap.value=f.isCubeTexture&&f.isRenderTargetTexture===!1?-1:1,c.material.uniforms.backgroundBlurriness.value=u.backgroundBlurriness,c.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,c.material.uniforms.backgroundRotation.value.setFromMatrix4(mg.makeRotationFromEuler(Es)),c.material.toneMapped=Ft.getTransfer(f.colorSpace)!==qt,d===f&&p===f.version&&v===r.toneMapping||(c.material.needsUpdate=!0,d=f,p=f.version,v=r.toneMapping),c.layers.enableAll(),x.unshift(c,c.geometry,c.material,0,0,null)):f&&f.isTexture&&(o===void 0&&(o=new Dt(new Xn(2,2),new qn({name:"BackgroundMaterial",uniforms:Ss($i.background.uniforms),vertexShader:$i.background.vertexShader,fragmentShader:$i.background.fragmentShader,side:ba,depthTest:!1,depthWrite:!1,fog:!1,allowOverride:!1})),o.geometry.deleteAttribute("normal"),Object.defineProperty(o.material,"map",{get:function(){return this.uniforms.t2D.value}}),n.update(o)),o.material.uniforms.t2D.value=f,o.material.uniforms.backgroundIntensity.value=u.backgroundIntensity,o.material.toneMapped=Ft.getTransfer(f.colorSpace)!==qt,f.matrixAutoUpdate===!0&&f.updateMatrix(),o.material.uniforms.uvTransform.value.copy(f.matrix),d===f&&p===f.version&&v===r.toneMapping||(o.material.needsUpdate=!0,d=f,p=f.version,v=r.toneMapping),o.layers.enableAll(),x.unshift(o,o.geometry,o.material,0,0,null))},dispose:function(){c!==void 0&&(c.geometry.dispose(),c.material.dispose(),c=void 0),o!==void 0&&(o.geometry.dispose(),o.material.dispose(),o=void 0)}}}function vg(r,e){let t=r.getParameter(r.MAX_VERTEX_ATTRIBS),n={},i=l(null),s=i,a=!1;function o(f){return r.bindVertexArray(f)}function c(f){return r.deleteVertexArray(f)}function l(f){let g=[],E=[],T=[];for(let C=0;C<t;C++)g[C]=0,E[C]=0,T[C]=0;return{geometry:null,program:null,wireframe:!1,newAttributes:g,enabledAttributes:E,attributeDivisors:T,object:f,attributes:{},index:null}}function d(){let f=s.newAttributes;for(let g=0,E=f.length;g<E;g++)f[g]=0}function p(f){v(f,0)}function v(f,g){let E=s.newAttributes,T=s.enabledAttributes,C=s.attributeDivisors;E[f]=1,T[f]===0&&(r.enableVertexAttribArray(f),T[f]=1),C[f]!==g&&(r.vertexAttribDivisor(f,g),C[f]=g)}function _(){let f=s.newAttributes,g=s.enabledAttributes;for(let E=0,T=g.length;E<T;E++)g[E]!==f[E]&&(r.disableVertexAttribArray(E),g[E]=0)}function M(f,g,E,T,C,P,k){k===!0?r.vertexAttribIPointer(f,g,E,C,P):r.vertexAttribPointer(f,g,E,T,C,P)}function x(){u(),a=!0,s!==i&&(s=i,o(s.object))}function u(){i.geometry=null,i.program=null,i.wireframe=!1}return{setup:function(f,g,E,T,C){let P=!1,k=function(G,O,Y,re){let ne=re.wireframe===!0,ee=n[O.id];ee===void 0&&(ee={},n[O.id]=ee);let ie=G.isInstancedMesh===!0?G.id:0,ce=ee[ie];ce===void 0&&(ce={},ee[ie]=ce);let ue=ce[Y.id];ue===void 0&&(ue={},ce[Y.id]=ue);let oe=ue[ne];return oe===void 0&&(oe=l(r.createVertexArray()),ue[ne]=oe),oe}(f,T,E,g);s!==k&&(s=k,o(s.object)),P=function(G,O,Y,re){let ne=s.attributes,ee=O.attributes,ie=0,ce=Y.getAttributes();for(let ue in ce)if(ce[ue].location>=0){let oe=ne[ue],ve=ee[ue];if(ve===void 0&&(ue==="instanceMatrix"&&G.instanceMatrix&&(ve=G.instanceMatrix),ue==="instanceColor"&&G.instanceColor&&(ve=G.instanceColor)),oe===void 0||oe.attribute!==ve||ve&&oe.data!==ve.data)return!0;ie++}return s.attributesNum!==ie||s.index!==re}(f,T,E,C),P&&function(G,O,Y,re){let ne={},ee=O.attributes,ie=0,ce=Y.getAttributes();for(let ue in ce)if(ce[ue].location>=0){let oe=ee[ue];oe===void 0&&(ue==="instanceMatrix"&&G.instanceMatrix&&(oe=G.instanceMatrix),ue==="instanceColor"&&G.instanceColor&&(oe=G.instanceColor));let ve={};ve.attribute=oe,oe&&oe.data&&(ve.data=oe.data),ne[ue]=ve,ie++}s.attributes=ne,s.attributesNum=ie,s.index=re}(f,T,E,C),C!==null&&e.update(C,r.ELEMENT_ARRAY_BUFFER),(P||a)&&(a=!1,function(G,O,Y,re){d();let ne=re.attributes,ee=Y.getAttributes(),ie=O.defaultAttributeValues;for(let ce in ee){let ue=ee[ce];if(ue.location>=0){let oe=ne[ce];if(oe===void 0&&(ce==="instanceMatrix"&&G.instanceMatrix&&(oe=G.instanceMatrix),ce==="instanceColor"&&G.instanceColor&&(oe=G.instanceColor)),oe!==void 0){let ve=oe.normalized,Se=oe.itemSize,ke=e.get(oe);if(ke===void 0)continue;let Fe=ke.buffer,me=ke.type,Te=ke.bytesPerElement,Le=me===r.INT||me===r.UNSIGNED_INT||oe.gpuType===Kc;if(oe.isInterleavedBufferAttribute){let Ne=oe.data,Je=Ne.stride,Xe=oe.offset;if(Ne.isInstancedInterleavedBuffer){for(let D=0;D<ue.locationSize;D++)v(ue.location+D,Ne.meshPerAttribute);G.isInstancedMesh!==!0&&re._maxInstanceCount===void 0&&(re._maxInstanceCount=Ne.meshPerAttribute*Ne.count)}else for(let D=0;D<ue.locationSize;D++)p(ue.location+D);r.bindBuffer(r.ARRAY_BUFFER,Fe);for(let D=0;D<ue.locationSize;D++)M(ue.location+D,Se/ue.locationSize,me,ve,Je*Te,(Xe+Se/ue.locationSize*D)*Te,Le)}else{if(oe.isInstancedBufferAttribute){for(let Ne=0;Ne<ue.locationSize;Ne++)v(ue.location+Ne,oe.meshPerAttribute);G.isInstancedMesh!==!0&&re._maxInstanceCount===void 0&&(re._maxInstanceCount=oe.meshPerAttribute*oe.count)}else for(let Ne=0;Ne<ue.locationSize;Ne++)p(ue.location+Ne);r.bindBuffer(r.ARRAY_BUFFER,Fe);for(let Ne=0;Ne<ue.locationSize;Ne++)M(ue.location+Ne,Se/ue.locationSize,me,ve,Se*Te,Se/ue.locationSize*Ne*Te,Le)}}else if(ie!==void 0){let ve=ie[ce];if(ve!==void 0)switch(ve.length){case 2:r.vertexAttrib2fv(ue.location,ve);break;case 3:r.vertexAttrib3fv(ue.location,ve);break;case 4:r.vertexAttrib4fv(ue.location,ve);break;default:r.vertexAttrib1fv(ue.location,ve)}}}}_()}(f,g,E,T),C!==null&&r.bindBuffer(r.ELEMENT_ARRAY_BUFFER,e.get(C).buffer))},reset:x,resetDefaultState:u,dispose:function(){x();for(let f in n){let g=n[f];for(let E in g){let T=g[E];for(let C in T){let P=T[C];for(let k in P)c(P[k].object),delete P[k];delete T[C]}}delete n[f]}},releaseStatesOfGeometry:function(f){if(n[f.id]===void 0)return;let g=n[f.id];for(let E in g){let T=g[E];for(let C in T){let P=T[C];for(let k in P)c(P[k].object),delete P[k];delete T[C]}}delete n[f.id]},releaseStatesOfObject:function(f){for(let g in n){let E=n[g],T=f.isInstancedMesh===!0?f.id:0,C=E[T];if(C!==void 0){for(let P in C){let k=C[P];for(let G in k)c(k[G].object),delete k[G];delete C[P]}delete E[T],Object.keys(E).length===0&&delete n[g]}}},releaseStatesOfProgram:function(f){for(let g in n){let E=n[g];for(let T in E){let C=E[T];if(C[f.id]===void 0)continue;let P=C[f.id];for(let k in P)c(P[k].object),delete P[k];delete C[f.id]}}},initAttributes:d,enableAttribute:p,disableUnusedAttributes:_}}function _g(r,e,t){let n;function i(s,a,o){o!==0&&(r.drawArraysInstanced(n,s,a,o),t.update(a,n,o))}this.setMode=function(s){n=s},this.render=function(s,a){r.drawArrays(n,s,a),t.update(a,n,1)},this.renderInstances=i,this.renderMultiDraw=function(s,a,o){if(o===0)return;e.get("WEBGL_multi_draw").multiDrawArraysWEBGL(n,s,0,a,0,o);let c=0;for(let l=0;l<o;l++)c+=a[l];t.update(c,n,1)},this.renderMultiDrawInstances=function(s,a,o,c){if(o===0)return;let l=e.get("WEBGL_multi_draw");if(l===null)for(let d=0;d<s.length;d++)i(s[d],a[d],c[d]);else{l.multiDrawArraysInstancedWEBGL(n,s,0,a,0,c,0,o);let d=0;for(let p=0;p<o;p++)d+=a[p]*c[p];t.update(d,n,1)}}}function xg(r,e,t,n){let i;function s(c){if(c==="highp"){if(r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.HIGH_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.HIGH_FLOAT).precision>0)return"highp";c="mediump"}return c==="mediump"&&r.getShaderPrecisionFormat(r.VERTEX_SHADER,r.MEDIUM_FLOAT).precision>0&&r.getShaderPrecisionFormat(r.FRAGMENT_SHADER,r.MEDIUM_FLOAT).precision>0?"mediump":"lowp"}let a=t.precision!==void 0?t.precision:"highp",o=s(a);return o!==a&&(dt("WebGLRenderer:",a,"not supported, using",o,"instead."),a=o),{isWebGL2:!0,getMaxAnisotropy:function(){if(i!==void 0)return i;if(e.has("EXT_texture_filter_anisotropic")===!0){let c=e.get("EXT_texture_filter_anisotropic");i=r.getParameter(c.MAX_TEXTURE_MAX_ANISOTROPY_EXT)}else i=0;return i},getMaxPrecision:s,textureFormatReadable:function(c){return c===Ni||n.convert(c)===r.getParameter(r.IMPLEMENTATION_COLOR_READ_FORMAT)},textureTypeReadable:function(c){let l=c===Ti&&(e.has("EXT_color_buffer_half_float")||e.has("EXT_color_buffer_float"));return!(c!==ui&&n.convert(c)!==r.getParameter(r.IMPLEMENTATION_COLOR_READ_TYPE)&&c!==Ei&&!l)},precision:a,logarithmicDepthBuffer:t.logarithmicDepthBuffer===!0,reversedDepthBuffer:t.reversedDepthBuffer===!0&&e.has("EXT_clip_control"),maxTextures:r.getParameter(r.MAX_TEXTURE_IMAGE_UNITS),maxVertexTextures:r.getParameter(r.MAX_VERTEX_TEXTURE_IMAGE_UNITS),maxTextureSize:r.getParameter(r.MAX_TEXTURE_SIZE),maxCubemapSize:r.getParameter(r.MAX_CUBE_MAP_TEXTURE_SIZE),maxAttributes:r.getParameter(r.MAX_VERTEX_ATTRIBS),maxVertexUniforms:r.getParameter(r.MAX_VERTEX_UNIFORM_VECTORS),maxVaryings:r.getParameter(r.MAX_VARYING_VECTORS),maxFragmentUniforms:r.getParameter(r.MAX_FRAGMENT_UNIFORM_VECTORS),maxSamples:r.getParameter(r.MAX_SAMPLES),samples:r.getParameter(r.SAMPLES)}}function yg(r){let e=this,t=null,n=0,i=!1,s=!1,a=new wn,o=new bt,c={value:null,needsUpdate:!1};function l(d,p,v,_){let M=d!==null?d.length:0,x=null;if(M!==0){if(x=c.value,_!==!0||x===null){let u=v+4*M,f=p.matrixWorldInverse;o.getNormalMatrix(f),(x===null||x.length<u)&&(x=new Float32Array(u));for(let g=0,E=v;g!==M;++g,E+=4)a.copy(d[g]).applyMatrix4(f,o),a.normal.toArray(x,E),x[E+3]=a.constant}c.value=x,c.needsUpdate=!0}return e.numPlanes=M,e.numIntersection=0,x}this.uniform=c,this.numPlanes=0,this.numIntersection=0,this.init=function(d,p){let v=d.length!==0||p||n!==0||i;return i=p,n=d.length,v},this.beginShadows=function(){s=!0,l(null)},this.endShadows=function(){s=!1},this.setGlobalState=function(d,p){t=l(d,p,0)},this.setState=function(d,p,v){let _=d.clippingPlanes,M=d.clipIntersection,x=d.clipShadows,u=r.get(d);if(!i||_===null||_.length===0||s&&!x)s?l(null):function(){c.value!==t&&(c.value=t,c.needsUpdate=n>0),e.numPlanes=n,e.numIntersection=0}();else{let f=s?0:n,g=4*f,E=u.clippingState||null;c.value=E,E=l(_,p,g,v);for(let T=0;T!==g;++T)E[T]=t[T];u.clippingState=E,this.numIntersection=M?this.numPlanes:0,this.numPlanes+=f}}}var bm=[.125,.215,.35,.446,.526,.582],jo=20,Xo=new _a,Sm=new We,Nd=null,Od=0,Fd=0,Bd=!1,Mg=new L,uh=class{constructor(e){this._renderer=e,this._pingPongRenderTarget=null,this._lodMax=0,this._cubeSize=0,this._sizeLods=[],this._sigmas=[],this._lodMeshes=[],this._backgroundBox=null,this._cubemapMaterial=null,this._equirectMaterial=null,this._blurMaterial=null,this._ggxMaterial=null}fromScene(e,t=0,n=.1,i=100,s={}){let{size:a=256,position:o=Mg}=s;Nd=this._renderer.getRenderTarget(),Od=this._renderer.getActiveCubeFace(),Fd=this._renderer.getActiveMipmapLevel(),Bd=this._renderer.xr.enabled,this._renderer.xr.enabled=!1,this._setSize(a);let c=this._allocateTargets();return c.depthBuffer=!0,this._sceneToCubeUV(e,n,i,c,o),t>0&&this._blur(c,0,0,t),this._applyPMREM(c),this._cleanup(c),c}fromEquirectangular(e,t=null){return this._fromTexture(e,t)}fromCubemap(e,t=null){return this._fromTexture(e,t)}compileCubemapShader(){this._cubemapMaterial===null&&(this._cubemapMaterial=wm(),this._compileMaterial(this._cubemapMaterial))}compileEquirectangularShader(){this._equirectMaterial===null&&(this._equirectMaterial=Tm(),this._compileMaterial(this._equirectMaterial))}dispose(){this._dispose(),this._cubemapMaterial!==null&&this._cubemapMaterial.dispose(),this._equirectMaterial!==null&&this._equirectMaterial.dispose(),this._backgroundBox!==null&&(this._backgroundBox.geometry.dispose(),this._backgroundBox.material.dispose())}_setSize(e){this._lodMax=Math.floor(Math.log2(e)),this._cubeSize=Math.pow(2,this._lodMax)}_dispose(){this._blurMaterial!==null&&this._blurMaterial.dispose(),this._ggxMaterial!==null&&this._ggxMaterial.dispose(),this._pingPongRenderTarget!==null&&this._pingPongRenderTarget.dispose();for(let e=0;e<this._lodMeshes.length;e++)this._lodMeshes[e].geometry.dispose()}_cleanup(e){this._renderer.setRenderTarget(Nd,Od,Fd),this._renderer.xr.enabled=Bd,e.scissorTest=!1,Ca(e,0,0,e.width,e.height)}_fromTexture(e,t){e.mapping===Ea||e.mapping===_s?this._setSize(e.image.length===0?16:e.image[0].width||e.image[0].image.width):this._setSize(e.image.width/4),Nd=this._renderer.getRenderTarget(),Od=this._renderer.getActiveCubeFace(),Fd=this._renderer.getActiveMipmapLevel(),Bd=this._renderer.xr.enabled,this._renderer.xr.enabled=!1;let n=t||this._allocateTargets();return this._textureToCubeUV(e,n),this._applyPMREM(n),this._cleanup(n),n}_allocateTargets(){let e=3*Math.max(this._cubeSize,112),t=4*this._cubeSize,n={magFilter:En,minFilter:En,generateMipmaps:!1,type:Ti,format:Ni,colorSpace:ls,depthBuffer:!1},i=Em(e,t,n);if(this._pingPongRenderTarget===null||this._pingPongRenderTarget.width!==e||this._pingPongRenderTarget.height!==t){this._pingPongRenderTarget!==null&&this._dispose(),this._pingPongRenderTarget=Em(e,t,n);let{_lodMax:s}=this;({lodMeshes:this._lodMeshes,sizeLods:this._sizeLods,sigmas:this._sigmas}=function(a){let o=[],c=[],l=[],d=a,p=a-4+1+bm.length;for(let v=0;v<p;v++){let _=Math.pow(2,d);o.push(_);let M=1/_;v>a-4?M=bm[v-a+4-1]:v===0&&(M=0),c.push(M);let x=1/(_-2),u=-x,f=1+x,g=[u,u,f,u,f,f,u,u,f,f,u,f],E=6,T=6,C=3,P=2,k=1,G=new Float32Array(C*T*E),O=new Float32Array(P*T*E),Y=new Float32Array(k*T*E);for(let ne=0;ne<E;ne++){let ee=ne%3*2/3-1,ie=ne>2?0:-1,ce=[ee,ie,0,ee+2/3,ie,0,ee+2/3,ie+1,0,ee,ie,0,ee+2/3,ie+1,0,ee,ie+1,0];G.set(ce,C*T*ne),O.set(g,P*T*ne);let ue=[ne,ne,ne,ne,ne,ne];Y.set(ue,k*T*ne)}let re=new Lt;re.setAttribute("position",new An(G,C)),re.setAttribute("uv",new An(O,P)),re.setAttribute("faceIndex",new An(Y,k)),l.push(new Dt(re,null)),d>4&&d--}return{lodMeshes:l,sizeLods:o,sigmas:c}}(s)),this._blurMaterial=function(a,o,c){let l=new Float32Array(jo),d=new L(0,1,0);return new qn({name:"SphericalGaussianBlur",defines:{n:jo,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/c,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},samples:{value:1},weights:{value:l},latitudinal:{value:!1},dTheta:{value:0},mipInt:{value:0},poleAxis:{value:d}},vertexShader:dh(),fragmentShader:`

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
		`,blending:Ji,depthTest:!1,depthWrite:!1})}(s,e,t),this._ggxMaterial=function(a,o,c){return new qn({name:"PMREMGGXConvolution",defines:{GGX_SAMPLES:256,CUBEUV_TEXEL_WIDTH:1/o,CUBEUV_TEXEL_HEIGHT:1/c,CUBEUV_MAX_MIP:`${a}.0`},uniforms:{envMap:{value:null},roughness:{value:0},mipInt:{value:0}},vertexShader:dh(),fragmentShader:`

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
		`,blending:Ji,depthTest:!1,depthWrite:!1})}(s,e,t)}return i}_compileMaterial(e){let t=new Dt(new Lt,e);this._renderer.compile(t,Xo)}_sceneToCubeUV(e,t,n,i,s){let a=new _n(90,1,t,n),o=[1,-1,1,1,1,1],c=[1,1,1,-1,-1,-1],l=this._renderer,d=l.autoClear,p=l.toneMapping;l.getClearColor(Sm),l.toneMapping=Di,l.autoClear=!1,l.state.buffers.depth.getReversed()&&(l.setRenderTarget(i),l.clearDepth(),l.setRenderTarget(null)),this._backgroundBox===null&&(this._backgroundBox=new Dt(new Pn,new un({name:"PMREM.Background",side:Qn,depthWrite:!1,depthTest:!1})));let v=this._backgroundBox,_=v.material,M=!1,x=e.background;x?x.isColor&&(_.color.copy(x),e.background=null,M=!0):(_.color.copy(Sm),M=!0);for(let u=0;u<6;u++){let f=u%3;f===0?(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x+c[u],s.y,s.z)):f===1?(a.up.set(0,0,o[u]),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y+c[u],s.z)):(a.up.set(0,o[u],0),a.position.set(s.x,s.y,s.z),a.lookAt(s.x,s.y,s.z+c[u]));let g=this._cubeSize;Ca(i,f*g,u>2?g:0,g,g),l.setRenderTarget(i),M&&l.render(v,a),l.render(e,a)}l.toneMapping=p,l.autoClear=d,e.background=x}_textureToCubeUV(e,t){let n=this._renderer,i=e.mapping===Ea||e.mapping===_s;i?(this._cubemapMaterial===null&&(this._cubemapMaterial=wm()),this._cubemapMaterial.uniforms.flipEnvMap.value=e.isRenderTargetTexture===!1?-1:1):this._equirectMaterial===null&&(this._equirectMaterial=Tm());let s=i?this._cubemapMaterial:this._equirectMaterial,a=this._lodMeshes[0];a.material=s,s.uniforms.envMap.value=e;let o=this._cubeSize;Ca(t,0,0,3*o,2*o),n.setRenderTarget(t),n.render(a,Xo)}_applyPMREM(e){let t=this._renderer,n=t.autoClear;t.autoClear=!1;let i=this._lodMeshes.length;for(let s=1;s<i;s++)this._applyGGXFilter(e,s-1,s);t.autoClear=n}_applyGGXFilter(e,t,n){let i=this._renderer,s=this._pingPongRenderTarget,a=this._ggxMaterial,o=this._lodMeshes[n];o.material=a;let c=a.uniforms,l=n/(this._lodMeshes.length-1),d=t/(this._lodMeshes.length-1),p=Math.sqrt(l*l-d*d)*(0+1.25*l),{_lodMax:v}=this,_=this._sizeLods[n],M=3*_*(n>v-4?n-v+4:0),x=4*(this._cubeSize-_);c.envMap.value=e.texture,c.roughness.value=p,c.mipInt.value=v-t,Ca(s,M,x,3*_,2*_),i.setRenderTarget(s),i.render(o,Xo),c.envMap.value=s.texture,c.roughness.value=0,c.mipInt.value=v-n,Ca(e,M,x,3*_,2*_),i.setRenderTarget(e),i.render(o,Xo)}_blur(e,t,n,i,s){let a=this._pingPongRenderTarget;this._halfBlur(e,a,t,n,i,"latitudinal",s),this._halfBlur(a,e,n,n,i,"longitudinal",s)}_halfBlur(e,t,n,i,s,a,o){let c=this._renderer,l=this._blurMaterial;a!=="latitudinal"&&a!=="longitudinal"&&gt("blur direction must be either latitudinal or longitudinal!");let d=this._lodMeshes[i];d.material=l;let p=l.uniforms,v=this._sizeLods[n]-1,_=isFinite(s)?Math.PI/(2*v):2*Math.PI/39,M=s/_,x=isFinite(s)?1+Math.floor(3*M):jo;x>jo&&dt(`sigmaRadians, ${s}, is too large and will clip, as it requested ${x} samples when the maximum is set to 20`);let u=[],f=0;for(let T=0;T<jo;++T){let C=T/M,P=Math.exp(-C*C/2);u.push(P),T===0?f+=P:T<x&&(f+=2*P)}for(let T=0;T<u.length;T++)u[T]=u[T]/f;p.envMap.value=e.texture,p.samples.value=x,p.weights.value=u,p.latitudinal.value=a==="latitudinal",o&&(p.poleAxis.value=o);let{_lodMax:g}=this;p.dTheta.value=_,p.mipInt.value=g-n;let E=this._sizeLods[i];Ca(t,3*E*(i>g-4?i-g+4:0),4*(this._cubeSize-E),3*E,2*E),c.setRenderTarget(t),c.render(d,Xo)}};function Em(r,e,t){let n=new Cn(r,e,t);return n.texture.mapping=Vo,n.texture.name="PMREM.cubeUv",n.scissorTest=!0,n}function Ca(r,e,t,n,i){r.viewport.set(e,t,n,i),r.scissor.set(e,t,n,i)}function Tm(){return new qn({name:"EquirectangularToCubeUV",uniforms:{envMap:{value:null}},vertexShader:dh(),fragmentShader:`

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
		`,blending:Ji,depthTest:!1,depthWrite:!1})}function wm(){return new qn({name:"CubemapToCubeUV",uniforms:{envMap:{value:null},flipEnvMap:{value:-1}},vertexShader:dh(),fragmentShader:`

			precision mediump float;
			precision mediump int;

			uniform float flipEnvMap;

			varying vec3 vOutputDirection;

			uniform samplerCube envMap;

			void main() {

				gl_FragColor = textureCube( envMap, vec3( flipEnvMap * vOutputDirection.x, vOutputDirection.yz ) );

			}
		`,blending:Ji,depthTest:!1,depthWrite:!1})}function dh(){return`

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
	`}var ph=class extends Cn{constructor(e=1,t={}){super(e,e,t),this.isWebGLCubeRenderTarget=!0;let n={width:e,height:e,depth:1},i=[n,n,n,n,n,n];this.texture=new Mo(i),this._setTextureOptions(t),this.texture.isRenderTargetTexture=!0}fromEquirectangularTexture(e,t){this.texture.type=t.type,this.texture.colorSpace=t.colorSpace,this.texture.generateMipmaps=t.generateMipmaps,this.texture.minFilter=t.minFilter,this.texture.magFilter=t.magFilter;let n={uniforms:{tEquirect:{value:null}},vertexShader:`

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
			`},i=new Pn(5,5,5),s=new qn({name:"CubemapFromEquirect",uniforms:Ss(n.uniforms),vertexShader:n.vertexShader,fragmentShader:n.fragmentShader,side:Qn,blending:Ji});s.uniforms.tEquirect.value=t;let a=new Dt(i,s),o=t.minFilter;return t.minFilter===xs&&(t.minFilter=En),new jc(1,10,this).update(e,a),t.minFilter=o,a.geometry.dispose(),a.material.dispose(),this}clear(e,t=!0,n=!0,i=!0){let s=e.getRenderTarget();for(let a=0;a<6;a++)e.setRenderTarget(this,a),e.clear(t,n,i);e.setRenderTarget(s)}};function bg(r){let e=new WeakMap,t=new WeakMap,n=null;function i(o,c){return c===Yc?o.mapping=Ea:c===Zc&&(o.mapping=_s),o}function s(o){let c=o.target;c.removeEventListener("dispose",s);let l=e.get(c);l!==void 0&&(e.delete(c),l.dispose())}function a(o){let c=o.target;c.removeEventListener("dispose",a);let l=t.get(c);l!==void 0&&(t.delete(c),l.dispose())}return{get:function(o,c=!1){return o==null?null:c?function(l){if(l&&l.isTexture){let d=l.mapping,p=d===Yc||d===Zc,v=d===Ea||d===_s;if(p||v){let _=t.get(l),M=_!==void 0?_.texture.pmremVersion:0;if(l.isRenderTargetTexture&&l.pmremVersion!==M)return n===null&&(n=new uh(r)),_=p?n.fromEquirectangular(l,_):n.fromCubemap(l,_),_.texture.pmremVersion=l.pmremVersion,t.set(l,_),_.texture;if(_!==void 0)return _.texture;{let x=l.image;return p&&x&&x.height>0||v&&x&&function(u){let f=0,g=6;for(let E=0;E<g;E++)u[E]!==void 0&&f++;return f===g}(x)?(n===null&&(n=new uh(r)),_=p?n.fromEquirectangular(l):n.fromCubemap(l),_.texture.pmremVersion=l.pmremVersion,t.set(l,_),l.addEventListener("dispose",a),_.texture):null}}}return l}(o):function(l){if(l&&l.isTexture){let d=l.mapping;if(d===Yc||d===Zc){if(e.has(l))return i(e.get(l).texture,l.mapping);{let p=l.image;if(p&&p.height>0){let v=new ph(p.height);return v.fromEquirectangularTexture(r,l),e.set(l,v),l.addEventListener("dispose",s),i(v.texture,l.mapping)}return null}}}return l}(o)},dispose:function(){e=new WeakMap,t=new WeakMap,n!==null&&(n.dispose(),n=null)}}}function Sg(r){let e={};function t(n){if(e[n]!==void 0)return e[n];let i=r.getExtension(n);return e[n]=i,i}return{has:function(n){return t(n)!==null},init:function(){t("EXT_color_buffer_float"),t("WEBGL_clip_cull_distance"),t("OES_texture_float_linear"),t("EXT_color_buffer_half_float"),t("WEBGL_multisampled_render_to_texture"),t("WEBGL_render_shared_exponent")},get:function(n){let i=t(n);return i===null&&uo("WebGLRenderer: "+n+" extension not supported."),i}}}function Eg(r,e,t,n){let i={},s=new WeakMap;function a(c){let l=c.target;l.index!==null&&e.remove(l.index);for(let p in l.attributes)e.remove(l.attributes[p]);l.removeEventListener("dispose",a),delete i[l.id];let d=s.get(l);d&&(e.remove(d),s.delete(l)),n.releaseStatesOfGeometry(l),l.isInstancedBufferGeometry===!0&&delete l._maxInstanceCount,t.memory.geometries--}function o(c){let l=[],d=c.index,p=c.attributes.position,v=0;if(p===void 0)return;if(d!==null){let x=d.array;v=d.version;for(let u=0,f=x.length;u<f;u+=3){let g=x[u+0],E=x[u+1],T=x[u+2];l.push(g,E,E,T,T,g)}}else{let x=p.array;v=p.version;for(let u=0,f=x.length/3-1;u<f;u+=3){let g=u+0,E=u+1,T=u+2;l.push(g,E,E,T,T,g)}}let _=new(p.count>=65535?vo:go)(l,1);_.version=v;let M=s.get(c);M&&e.remove(M),s.set(c,_)}return{get:function(c,l){return i[l.id]===!0||(l.addEventListener("dispose",a),i[l.id]=!0,t.memory.geometries++),l},update:function(c){let l=c.attributes;for(let d in l)e.update(l[d],r.ARRAY_BUFFER)},getWireframeAttribute:function(c){let l=s.get(c);if(l){let d=c.index;d!==null&&l.version<d.version&&o(c)}else o(c);return s.get(c)}}}function Tg(r,e,t){let n,i,s;function a(o,c,l){l!==0&&(r.drawElementsInstanced(n,c,i,o*s,l),t.update(c,n,l))}this.setMode=function(o){n=o},this.setIndex=function(o){i=o.type,s=o.bytesPerElement},this.render=function(o,c){r.drawElements(n,c,i,o*s),t.update(c,n,1)},this.renderInstances=a,this.renderMultiDraw=function(o,c,l){if(l===0)return;e.get("WEBGL_multi_draw").multiDrawElementsWEBGL(n,c,0,i,o,0,l);let d=0;for(let p=0;p<l;p++)d+=c[p];t.update(d,n,1)},this.renderMultiDrawInstances=function(o,c,l,d){if(l===0)return;let p=e.get("WEBGL_multi_draw");if(p===null)for(let v=0;v<o.length;v++)a(o[v]/s,c[v],d[v]);else{p.multiDrawElementsInstancedWEBGL(n,c,0,i,o,0,d,0,l);let v=0;for(let _=0;_<l;_++)v+=c[_]*d[_];t.update(v,n,1)}}}function wg(r){let e={frame:0,calls:0,triangles:0,points:0,lines:0};return{memory:{geometries:0,textures:0},render:e,programs:null,autoReset:!0,reset:function(){e.calls=0,e.triangles=0,e.points=0,e.lines=0},update:function(t,n,i){switch(e.calls++,n){case r.TRIANGLES:e.triangles+=i*(t/3);break;case r.LINES:e.lines+=i*(t/2);break;case r.LINE_STRIP:e.lines+=i*(t-1);break;case r.LINE_LOOP:e.lines+=i*t;break;case r.POINTS:e.points+=i*t;break;default:gt("WebGLInfo: Unknown draw mode:",n)}}}}function Ag(r,e,t){let n=new WeakMap,i=new Qt;return{update:function(s,a,o){let c=s.morphTargetInfluences,l=a.morphAttributes.position||a.morphAttributes.normal||a.morphAttributes.color,d=l!==void 0?l.length:0,p=n.get(a);if(p===void 0||p.count!==d){let G=function(){P.dispose(),n.delete(a),a.removeEventListener("dispose",G)};p!==void 0&&p.texture.dispose();let v=a.morphAttributes.position!==void 0,_=a.morphAttributes.normal!==void 0,M=a.morphAttributes.color!==void 0,x=a.morphAttributes.position||[],u=a.morphAttributes.normal||[],f=a.morphAttributes.color||[],g=0;v===!0&&(g=1),_===!0&&(g=2),M===!0&&(g=3);let E=a.attributes.position.count*g,T=1;E>e.maxTextureSize&&(T=Math.ceil(E/e.maxTextureSize),E=e.maxTextureSize);let C=new Float32Array(E*T*4*d),P=new po(C,E,T,d);P.type=Ei,P.needsUpdate=!0;let k=4*g;for(let O=0;O<d;O++){let Y=x[O],re=u[O],ne=f[O],ee=E*T*4*O;for(let ie=0;ie<Y.count;ie++){let ce=ie*k;v===!0&&(i.fromBufferAttribute(Y,ie),C[ee+ce+0]=i.x,C[ee+ce+1]=i.y,C[ee+ce+2]=i.z,C[ee+ce+3]=0),_===!0&&(i.fromBufferAttribute(re,ie),C[ee+ce+4]=i.x,C[ee+ce+5]=i.y,C[ee+ce+6]=i.z,C[ee+ce+7]=0),M===!0&&(i.fromBufferAttribute(ne,ie),C[ee+ce+8]=i.x,C[ee+ce+9]=i.y,C[ee+ce+10]=i.z,C[ee+ce+11]=ne.itemSize===4?i.w:1)}}p={count:d,texture:P,size:new Ue(E,T)},n.set(a,p),a.addEventListener("dispose",G)}if(s.isInstancedMesh===!0&&s.morphTexture!==null)o.getUniforms().setValue(r,"morphTexture",s.morphTexture,t);else{let v=0;for(let M=0;M<c.length;M++)v+=c[M];let _=a.morphTargetsRelative?1:1-v;o.getUniforms().setValue(r,"morphTargetBaseInfluence",_),o.getUniforms().setValue(r,"morphTargetInfluences",c)}o.getUniforms().setValue(r,"morphTargetsTexture",p.texture,t),o.getUniforms().setValue(r,"morphTargetsTextureSize",p.size)}}}function Cg(r,e,t,n,i){let s=new WeakMap;function a(o){let c=o.target;c.removeEventListener("dispose",a),n.releaseStatesOfObject(c),t.remove(c.instanceMatrix),c.instanceColor!==null&&t.remove(c.instanceColor)}return{update:function(o){let c=i.render.frame,l=o.geometry,d=e.get(o,l);if(s.get(d)!==c&&(e.update(d),s.set(d,c)),o.isInstancedMesh&&(o.hasEventListener("dispose",a)===!1&&o.addEventListener("dispose",a),s.get(o)!==c&&(t.update(o.instanceMatrix,r.ARRAY_BUFFER),o.instanceColor!==null&&t.update(o.instanceColor,r.ARRAY_BUFFER),s.set(o,c))),o.isSkinnedMesh){let p=o.skeleton;s.get(p)!==c&&(p.update(),s.set(p,c))}return d},dispose:function(){s=new WeakMap}}}var Rg={[Bu]:"LINEAR_TONE_MAPPING",[zu]:"REINHARD_TONE_MAPPING",[ku]:"CINEON_TONE_MAPPING",[Go]:"ACES_FILMIC_TONE_MAPPING",[Gu]:"AGX_TONE_MAPPING",[Vu]:"NEUTRAL_TONE_MAPPING",[Hu]:"CUSTOM_TONE_MAPPING"};function Pg(r,e,t,n,i){let s=new Cn(e,t,{type:r,depthBuffer:n,stencilBuffer:i}),a=new Cn(e,t,{type:Ti,depthBuffer:!1,stencilBuffer:!1}),o=new Lt;o.setAttribute("position",new nt([-1,3,0,-1,-1,0,3,-1,0],3)),o.setAttribute("uv",new nt([0,2,0,0,2,0],2));let c=new Ic({uniforms:{tDiffuse:{value:null}},vertexShader:`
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
			}`,depthTest:!1,depthWrite:!1}),l=new Dt(o,c),d=new _a(-1,1,1,-1,0,1),p,v=null,_=null,M=!1,x=null,u=[],f=!1;this.setSize=function(g,E){s.setSize(g,E),a.setSize(g,E);for(let T=0;T<u.length;T++){let C=u[T];C.setSize&&C.setSize(g,E)}},this.setEffects=function(g){u=g,f=u.length>0&&u[0].isRenderPass===!0;let E=s.width,T=s.height;for(let C=0;C<u.length;C++){let P=u[C];P.setSize&&P.setSize(E,T)}},this.begin=function(g,E){if(M||g.toneMapping===Di&&u.length===0)return!1;if(x=E,E!==null){let T=E.width,C=E.height;s.width===T&&s.height===C||this.setSize(T,C)}return f===!1&&g.setRenderTarget(s),p=g.toneMapping,g.toneMapping=Di,!0},this.hasRenderPass=function(){return f},this.end=function(g,E){g.toneMapping=p,M=!0;let T=s,C=a;for(let P=0;P<u.length;P++){let k=u[P];if(k.enabled!==!1&&(k.render(g,C,T,E),k.needsSwap!==!1)){let G=T;T=C,C=G}}if(v!==g.outputColorSpace||_!==g.toneMapping){v=g.outputColorSpace,_=g.toneMapping,c.defines={},Ft.getTransfer(v)===qt&&(c.defines.SRGB_TRANSFER="");let P=Rg[_];P&&(c.defines[P]=""),c.needsUpdate=!0}c.uniforms.tDiffuse.value=T.texture,g.setRenderTarget(x),g.render(l,d),x=null,M=!1},this.isCompositing=function(){return M},this.dispose=function(){s.dispose(),a.dispose(),o.dispose(),c.dispose()}}var jm=new Fn,Hd=new Zi(1,1),Xm=new po,qm=new rc,Ym=new Mo,Am=[],Cm=[],Rm=new Float32Array(16),Pm=new Float32Array(9),Im=new Float32Array(4);function Pa(r,e,t){let n=r[0];if(n<=0||n>0)return r;let i=e*t,s=Am[i];if(s===void 0&&(s=new Float32Array(i),Am[i]=s),e!==0){n.toArray(s,0);for(let a=1,o=0;a!==e;++a)o+=t,r[a].toArray(s,o)}return s}function xn(r,e){if(r.length!==e.length)return!1;for(let t=0,n=r.length;t<n;t++)if(r[t]!==e[t])return!1;return!0}function yn(r,e){for(let t=0,n=e.length;t<n;t++)r[t]=e[t]}function mh(r,e){let t=Cm[e];t===void 0&&(t=new Int32Array(e),Cm[e]=t);for(let n=0;n!==e;++n)t[n]=r.allocateTextureUnit();return t}function Ig(r,e){let t=this.cache;t[0]!==e&&(r.uniform1f(this.addr,e),t[0]=e)}function Lg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2f(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(xn(t,e))return;r.uniform2fv(this.addr,e),yn(t,e)}}function Dg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3f(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else if(e.r!==void 0)t[0]===e.r&&t[1]===e.g&&t[2]===e.b||(r.uniform3f(this.addr,e.r,e.g,e.b),t[0]=e.r,t[1]=e.g,t[2]=e.b);else{if(xn(t,e))return;r.uniform3fv(this.addr,e),yn(t,e)}}function Ug(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4f(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(xn(t,e))return;r.uniform4fv(this.addr,e),yn(t,e)}}function Ng(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(xn(t,e))return;r.uniformMatrix2fv(this.addr,!1,e),yn(t,e)}else{if(xn(t,n))return;Im.set(n),r.uniformMatrix2fv(this.addr,!1,Im),yn(t,n)}}function Og(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(xn(t,e))return;r.uniformMatrix3fv(this.addr,!1,e),yn(t,e)}else{if(xn(t,n))return;Pm.set(n),r.uniformMatrix3fv(this.addr,!1,Pm),yn(t,n)}}function Fg(r,e){let t=this.cache,n=e.elements;if(n===void 0){if(xn(t,e))return;r.uniformMatrix4fv(this.addr,!1,e),yn(t,e)}else{if(xn(t,n))return;Rm.set(n),r.uniformMatrix4fv(this.addr,!1,Rm),yn(t,n)}}function Bg(r,e){let t=this.cache;t[0]!==e&&(r.uniform1i(this.addr,e),t[0]=e)}function zg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2i(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(xn(t,e))return;r.uniform2iv(this.addr,e),yn(t,e)}}function kg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3i(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(xn(t,e))return;r.uniform3iv(this.addr,e),yn(t,e)}}function Hg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4i(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(xn(t,e))return;r.uniform4iv(this.addr,e),yn(t,e)}}function Gg(r,e){let t=this.cache;t[0]!==e&&(r.uniform1ui(this.addr,e),t[0]=e)}function Vg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y||(r.uniform2ui(this.addr,e.x,e.y),t[0]=e.x,t[1]=e.y);else{if(xn(t,e))return;r.uniform2uiv(this.addr,e),yn(t,e)}}function Wg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z||(r.uniform3ui(this.addr,e.x,e.y,e.z),t[0]=e.x,t[1]=e.y,t[2]=e.z);else{if(xn(t,e))return;r.uniform3uiv(this.addr,e),yn(t,e)}}function jg(r,e){let t=this.cache;if(e.x!==void 0)t[0]===e.x&&t[1]===e.y&&t[2]===e.z&&t[3]===e.w||(r.uniform4ui(this.addr,e.x,e.y,e.z,e.w),t[0]=e.x,t[1]=e.y,t[2]=e.z,t[3]=e.w);else{if(xn(t,e))return;r.uniform4uiv(this.addr,e),yn(t,e)}}function Xg(r,e,t){let n=this.cache,i=t.allocateTextureUnit(),s;n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),this.type===r.SAMPLER_2D_SHADOW?(Hd.compareFunction=t.isReversedDepthBuffer()?oh:ah,s=Hd):s=jm,t.setTexture2D(e||s,i)}function qg(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture3D(e||qm,i)}function Yg(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTextureCube(e||Ym,i)}function Zg(r,e,t){let n=this.cache,i=t.allocateTextureUnit();n[0]!==i&&(r.uniform1i(this.addr,i),n[0]=i),t.setTexture2DArray(e||Xm,i)}function Jg(r,e){r.uniform1fv(this.addr,e)}function Kg(r,e){let t=Pa(e,this.size,2);r.uniform2fv(this.addr,t)}function $g(r,e){let t=Pa(e,this.size,3);r.uniform3fv(this.addr,t)}function Qg(r,e){let t=Pa(e,this.size,4);r.uniform4fv(this.addr,t)}function e1(r,e){let t=Pa(e,this.size,4);r.uniformMatrix2fv(this.addr,!1,t)}function t1(r,e){let t=Pa(e,this.size,9);r.uniformMatrix3fv(this.addr,!1,t)}function n1(r,e){let t=Pa(e,this.size,16);r.uniformMatrix4fv(this.addr,!1,t)}function i1(r,e){r.uniform1iv(this.addr,e)}function r1(r,e){r.uniform2iv(this.addr,e)}function s1(r,e){r.uniform3iv(this.addr,e)}function a1(r,e){r.uniform4iv(this.addr,e)}function o1(r,e){r.uniform1uiv(this.addr,e)}function l1(r,e){r.uniform2uiv(this.addr,e)}function c1(r,e){r.uniform3uiv(this.addr,e)}function h1(r,e){r.uniform4uiv(this.addr,e)}function u1(r,e,t){let n=this.cache,i=e.length,s=mh(t,i),a;xn(n,s)||(r.uniform1iv(this.addr,s),yn(n,s)),a=this.type===r.SAMPLER_2D_SHADOW?Hd:jm;for(let o=0;o!==i;++o)t.setTexture2D(e[o]||a,s[o])}function d1(r,e,t){let n=this.cache,i=e.length,s=mh(t,i);xn(n,s)||(r.uniform1iv(this.addr,s),yn(n,s));for(let a=0;a!==i;++a)t.setTexture3D(e[a]||qm,s[a])}function p1(r,e,t){let n=this.cache,i=e.length,s=mh(t,i);xn(n,s)||(r.uniform1iv(this.addr,s),yn(n,s));for(let a=0;a!==i;++a)t.setTextureCube(e[a]||Ym,s[a])}function f1(r,e,t){let n=this.cache,i=e.length,s=mh(t,i);xn(n,s)||(r.uniform1iv(this.addr,s),yn(n,s));for(let a=0;a!==i;++a)t.setTexture2DArray(e[a]||Xm,s[a])}var Gd=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.setValue=function(i){switch(i){case 5126:return Ig;case 35664:return Lg;case 35665:return Dg;case 35666:return Ug;case 35674:return Ng;case 35675:return Og;case 35676:return Fg;case 5124:case 35670:return Bg;case 35667:case 35671:return zg;case 35668:case 35672:return kg;case 35669:case 35673:return Hg;case 5125:return Gg;case 36294:return Vg;case 36295:return Wg;case 36296:return jg;case 35678:case 36198:case 36298:case 36306:case 35682:return Xg;case 35679:case 36299:case 36307:return qg;case 35680:case 36300:case 36308:case 36293:return Yg;case 36289:case 36303:case 36311:case 36292:return Zg}}(t.type)}},Vd=class{constructor(e,t,n){this.id=e,this.addr=n,this.cache=[],this.type=t.type,this.size=t.size,this.setValue=function(i){switch(i){case 5126:return Jg;case 35664:return Kg;case 35665:return $g;case 35666:return Qg;case 35674:return e1;case 35675:return t1;case 35676:return n1;case 5124:case 35670:return i1;case 35667:case 35671:return r1;case 35668:case 35672:return s1;case 35669:case 35673:return a1;case 5125:return o1;case 36294:return l1;case 36295:return c1;case 36296:return h1;case 35678:case 36198:case 36298:case 36306:case 35682:return u1;case 35679:case 36299:case 36307:return d1;case 35680:case 36300:case 36308:case 36293:return p1;case 36289:case 36303:case 36311:case 36292:return f1}}(t.type)}},Wd=class{constructor(e){this.id=e,this.seq=[],this.map={}}setValue(e,t,n){let i=this.seq;for(let s=0,a=i.length;s!==a;++s){let o=i[s];o.setValue(e,t[o.id],n)}}},zd=/(\w+)(\])?(\[|\.)?/g;function Lm(r,e){r.seq.push(e),r.map[e.id]=e}function m1(r,e,t){let n=r.name,i=n.length;for(zd.lastIndex=0;;){let s=zd.exec(n),a=zd.lastIndex,o=s[1],c=s[2]==="]",l=s[3];if(c&&(o|=0),l===void 0||l==="["&&a+2===i){Lm(t,l===void 0?new Gd(o,r,e):new Vd(o,r,e));break}{let d=t.map[o];d===void 0&&(d=new Wd(o),Lm(t,d)),t=d}}}var Ra=class{constructor(e,t){this.seq=[],this.map={};let n=e.getProgramParameter(t,e.ACTIVE_UNIFORMS);for(let a=0;a<n;++a){let o=e.getActiveUniform(t,a);m1(o,e.getUniformLocation(t,o.name),this)}let i=[],s=[];for(let a of this.seq)a.type===e.SAMPLER_2D_SHADOW||a.type===e.SAMPLER_CUBE_SHADOW||a.type===e.SAMPLER_2D_ARRAY_SHADOW?i.push(a):s.push(a);i.length>0&&(this.seq=i.concat(s))}setValue(e,t,n,i){let s=this.map[t];s!==void 0&&s.setValue(e,n,i)}setOptional(e,t,n){let i=t[n];i!==void 0&&this.setValue(e,n,i)}static upload(e,t,n,i){for(let s=0,a=t.length;s!==a;++s){let o=t[s],c=n[o.id];c.needsUpdate!==!1&&o.setValue(e,c.value,i)}}static seqWithValue(e,t){let n=[];for(let i=0,s=e.length;i!==s;++i){let a=e[i];a.id in t&&n.push(a)}return n}};function Dm(r,e,t){let n=r.createShader(e);return r.shaderSource(n,t),r.compileShader(n),n}var g1=0,Um=new bt;function Nm(r,e,t){let n=r.getShaderParameter(e,r.COMPILE_STATUS),i=(r.getShaderInfoLog(e)||"").trim();if(n&&i==="")return"";let s=/ERROR: 0:(\d+)/.exec(i);if(s){let a=parseInt(s[1]);return t.toUpperCase()+`

`+i+`

`+function(o,c){let l=o.split(`
`),d=[],p=Math.max(c-6,0),v=Math.min(c+6,l.length);for(let _=p;_<v;_++){let M=_+1;d.push(`${M===c?">":" "} ${M}: ${l[_]}`)}return d.join(`
`)}(r.getShaderSource(e),a)}return i}function v1(r,e){let t=function(n){Ft._getMatrix(Um,Ft.workingColorSpace,n);let i=`mat3( ${Um.elements.map(s=>s.toFixed(4))} )`;switch(Ft.getTransfer(n)){case ho:return[i,"LinearTransferOETF"];case qt:return[i,"sRGBTransferOETF"];default:return dt("WebGLProgram: Unsupported color space: ",n),[i,"LinearTransferOETF"]}}(e);return[`vec4 ${r}( vec4 value ) {`,`	return ${t[1]}( vec4( value.rgb * ${t[0]}, value.a ) );`,"}"].join(`
`)}var _1={[Bu]:"Linear",[zu]:"Reinhard",[ku]:"Cineon",[Go]:"ACESFilmic",[Gu]:"AgX",[Vu]:"Neutral",[Hu]:"Custom"};function x1(r,e){let t=_1[e];return t===void 0?(dt("WebGLProgram: Unsupported toneMapping:",e),"vec3 "+r+"( vec3 color ) { return LinearToneMapping( color ); }"):"vec3 "+r+"( vec3 color ) { return "+t+"ToneMapping( color ); }"}var hh=new L;function y1(){return Ft.getLuminanceCoefficients(hh),["float luminance( const in vec3 rgb ) {",`	const vec3 weights = vec3( ${hh.x.toFixed(4)}, ${hh.y.toFixed(4)}, ${hh.z.toFixed(4)} );`,"	return dot( weights, rgb );","}"].join(`
`)}function qo(r){return r!==""}function Om(r,e){let t=e.numSpotLightShadows+e.numSpotLightMaps-e.numSpotLightShadowsWithMaps;return r.replace(/NUM_DIR_LIGHTS/g,e.numDirLights).replace(/NUM_SPOT_LIGHTS/g,e.numSpotLights).replace(/NUM_SPOT_LIGHT_MAPS/g,e.numSpotLightMaps).replace(/NUM_SPOT_LIGHT_COORDS/g,t).replace(/NUM_RECT_AREA_LIGHTS/g,e.numRectAreaLights).replace(/NUM_POINT_LIGHTS/g,e.numPointLights).replace(/NUM_HEMI_LIGHTS/g,e.numHemiLights).replace(/NUM_DIR_LIGHT_SHADOWS/g,e.numDirLightShadows).replace(/NUM_SPOT_LIGHT_SHADOWS_WITH_MAPS/g,e.numSpotLightShadowsWithMaps).replace(/NUM_SPOT_LIGHT_SHADOWS/g,e.numSpotLightShadows).replace(/NUM_POINT_LIGHT_SHADOWS/g,e.numPointLightShadows)}function Fm(r,e){return r.replace(/NUM_CLIPPING_PLANES/g,e.numClippingPlanes).replace(/UNION_CLIPPING_PLANES/g,e.numClippingPlanes-e.numClipIntersection)}var M1=/^[ \t]*#include +<([\w\d./]+)>/gm;function jd(r){return r.replace(M1,S1)}var b1=new Map;function S1(r,e){let t=At[e];if(t===void 0){let n=b1.get(e);if(n===void 0)throw new Error("Can not resolve #include <"+e+">");t=At[n],dt('WebGLRenderer: Shader chunk "%s" has been deprecated. Use "%s" instead.',e,n)}return jd(t)}var E1=/#pragma unroll_loop_start\s+for\s*\(\s*int\s+i\s*=\s*(\d+)\s*;\s*i\s*<\s*(\d+)\s*;\s*i\s*\+\+\s*\)\s*{([\s\S]+?)}\s+#pragma unroll_loop_end/g;function Bm(r){return r.replace(E1,T1)}function T1(r,e,t,n){let i="";for(let s=parseInt(e);s<parseInt(t);s++)i+=n.replace(/\[\s*i\s*\]/g,"[ "+s+" ]").replace(/UNROLLED_LOOP_INDEX/g,s);return i}function zm(r){let e=`precision ${r.precision} float;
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
#define LOW_PRECISION`),e}var w1={[gs]:"SHADOWMAP_TYPE_PCF",[Ma]:"SHADOWMAP_TYPE_VSM"},A1={[Ea]:"ENVMAP_TYPE_CUBE",[_s]:"ENVMAP_TYPE_CUBE",[Vo]:"ENVMAP_TYPE_CUBE_UV"},C1={[_s]:"ENVMAP_MODE_REFRACTION"},R1={[$f]:"ENVMAP_BLENDING_MULTIPLY",[Qf]:"ENVMAP_BLENDING_MIX",[em]:"ENVMAP_BLENDING_ADD"};function P1(r,e,t,n){let i=r.getContext(),s=t.defines,a=t.vertexShader,o=t.fragmentShader,c=function(re){return w1[re.shadowMapType]||"SHADOWMAP_TYPE_BASIC"}(t),l=function(re){return re.envMap===!1?"ENVMAP_TYPE_CUBE":A1[re.envMapMode]||"ENVMAP_TYPE_CUBE"}(t),d=function(re){return re.envMap===!1?"ENVMAP_MODE_REFLECTION":C1[re.envMapMode]||"ENVMAP_MODE_REFLECTION"}(t),p=function(re){return re.envMap===!1?"ENVMAP_BLENDING_NONE":R1[re.combine]||"ENVMAP_BLENDING_NONE"}(t),v=function(re){let ne=re.envMapCubeUVHeight;if(ne===null)return null;let ee=Math.log2(ne)-2,ie=1/ne;return{texelWidth:1/(3*Math.max(Math.pow(2,ee),112)),texelHeight:ie,maxMip:ee}}(t),_=function(re){return[re.extensionClipCullDistance?"#extension GL_ANGLE_clip_cull_distance : require":"",re.extensionMultiDraw?"#extension GL_ANGLE_multi_draw : require":""].filter(qo).join(`
`)}(t),M=function(re){let ne=[];for(let ee in re){let ie=re[ee];ie!==!1&&ne.push("#define "+ee+" "+ie)}return ne.join(`
`)}(s),x=i.createProgram(),u,f,g=t.glslVersion?"#version "+t.glslVersion+`
`:"";t.isRawShaderMaterial?(u=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M].filter(qo).join(`
`),u.length>0&&(u+=`
`),f=["#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M].filter(qo).join(`
`),f.length>0&&(f+=`
`)):(u=[zm(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M,t.extensionClipCullDistance?"#define USE_CLIP_DISTANCE":"",t.batching?"#define USE_BATCHING":"",t.batchingColor?"#define USE_BATCHING_COLOR":"",t.instancing?"#define USE_INSTANCING":"",t.instancingColor?"#define USE_INSTANCING_COLOR":"",t.instancingMorph?"#define USE_INSTANCING_MORPH":"",t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.map?"#define USE_MAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+d:"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.displacementMap?"#define USE_DISPLACEMENTMAP":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.mapUv?"#define MAP_UV "+t.mapUv:"",t.alphaMapUv?"#define ALPHAMAP_UV "+t.alphaMapUv:"",t.lightMapUv?"#define LIGHTMAP_UV "+t.lightMapUv:"",t.aoMapUv?"#define AOMAP_UV "+t.aoMapUv:"",t.emissiveMapUv?"#define EMISSIVEMAP_UV "+t.emissiveMapUv:"",t.bumpMapUv?"#define BUMPMAP_UV "+t.bumpMapUv:"",t.normalMapUv?"#define NORMALMAP_UV "+t.normalMapUv:"",t.displacementMapUv?"#define DISPLACEMENTMAP_UV "+t.displacementMapUv:"",t.metalnessMapUv?"#define METALNESSMAP_UV "+t.metalnessMapUv:"",t.roughnessMapUv?"#define ROUGHNESSMAP_UV "+t.roughnessMapUv:"",t.anisotropyMapUv?"#define ANISOTROPYMAP_UV "+t.anisotropyMapUv:"",t.clearcoatMapUv?"#define CLEARCOATMAP_UV "+t.clearcoatMapUv:"",t.clearcoatNormalMapUv?"#define CLEARCOAT_NORMALMAP_UV "+t.clearcoatNormalMapUv:"",t.clearcoatRoughnessMapUv?"#define CLEARCOAT_ROUGHNESSMAP_UV "+t.clearcoatRoughnessMapUv:"",t.iridescenceMapUv?"#define IRIDESCENCEMAP_UV "+t.iridescenceMapUv:"",t.iridescenceThicknessMapUv?"#define IRIDESCENCE_THICKNESSMAP_UV "+t.iridescenceThicknessMapUv:"",t.sheenColorMapUv?"#define SHEEN_COLORMAP_UV "+t.sheenColorMapUv:"",t.sheenRoughnessMapUv?"#define SHEEN_ROUGHNESSMAP_UV "+t.sheenRoughnessMapUv:"",t.specularMapUv?"#define SPECULARMAP_UV "+t.specularMapUv:"",t.specularColorMapUv?"#define SPECULAR_COLORMAP_UV "+t.specularColorMapUv:"",t.specularIntensityMapUv?"#define SPECULAR_INTENSITYMAP_UV "+t.specularIntensityMapUv:"",t.transmissionMapUv?"#define TRANSMISSIONMAP_UV "+t.transmissionMapUv:"",t.thicknessMapUv?"#define THICKNESSMAP_UV "+t.thicknessMapUv:"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors?"#define USE_COLOR":"",t.vertexAlphas?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.flatShading?"#define FLAT_SHADED":"",t.skinning?"#define USE_SKINNING":"",t.morphTargets?"#define USE_MORPHTARGETS":"",t.morphNormals&&t.flatShading===!1?"#define USE_MORPHNORMALS":"",t.morphColors?"#define USE_MORPHCOLORS":"",t.morphTargetsCount>0?"#define MORPHTARGETS_TEXTURE_STRIDE "+t.morphTextureStride:"",t.morphTargetsCount>0?"#define MORPHTARGETS_COUNT "+t.morphTargetsCount:"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+c:"",t.sizeAttenuation?"#define USE_SIZEATTENUATION":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 modelMatrix;","uniform mat4 modelViewMatrix;","uniform mat4 projectionMatrix;","uniform mat4 viewMatrix;","uniform mat3 normalMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;","#ifdef USE_INSTANCING","	attribute mat4 instanceMatrix;","#endif","#ifdef USE_INSTANCING_COLOR","	attribute vec3 instanceColor;","#endif","#ifdef USE_INSTANCING_MORPH","	uniform sampler2D morphTexture;","#endif","attribute vec3 position;","attribute vec3 normal;","attribute vec2 uv;","#ifdef USE_UV1","	attribute vec2 uv1;","#endif","#ifdef USE_UV2","	attribute vec2 uv2;","#endif","#ifdef USE_UV3","	attribute vec2 uv3;","#endif","#ifdef USE_TANGENT","	attribute vec4 tangent;","#endif","#if defined( USE_COLOR_ALPHA )","	attribute vec4 color;","#elif defined( USE_COLOR )","	attribute vec3 color;","#endif","#ifdef USE_SKINNING","	attribute vec4 skinIndex;","	attribute vec4 skinWeight;","#endif",`
`].filter(qo).join(`
`),f=[zm(t),"#define SHADER_TYPE "+t.shaderType,"#define SHADER_NAME "+t.shaderName,M,t.useFog&&t.fog?"#define USE_FOG":"",t.useFog&&t.fogExp2?"#define FOG_EXP2":"",t.alphaToCoverage?"#define ALPHA_TO_COVERAGE":"",t.map?"#define USE_MAP":"",t.matcap?"#define USE_MATCAP":"",t.envMap?"#define USE_ENVMAP":"",t.envMap?"#define "+l:"",t.envMap?"#define "+d:"",t.envMap?"#define "+p:"",v?"#define CUBEUV_TEXEL_WIDTH "+v.texelWidth:"",v?"#define CUBEUV_TEXEL_HEIGHT "+v.texelHeight:"",v?"#define CUBEUV_MAX_MIP "+v.maxMip+".0":"",t.lightMap?"#define USE_LIGHTMAP":"",t.aoMap?"#define USE_AOMAP":"",t.bumpMap?"#define USE_BUMPMAP":"",t.normalMap?"#define USE_NORMALMAP":"",t.normalMapObjectSpace?"#define USE_NORMALMAP_OBJECTSPACE":"",t.normalMapTangentSpace?"#define USE_NORMALMAP_TANGENTSPACE":"",t.emissiveMap?"#define USE_EMISSIVEMAP":"",t.anisotropy?"#define USE_ANISOTROPY":"",t.anisotropyMap?"#define USE_ANISOTROPYMAP":"",t.clearcoat?"#define USE_CLEARCOAT":"",t.clearcoatMap?"#define USE_CLEARCOATMAP":"",t.clearcoatRoughnessMap?"#define USE_CLEARCOAT_ROUGHNESSMAP":"",t.clearcoatNormalMap?"#define USE_CLEARCOAT_NORMALMAP":"",t.dispersion?"#define USE_DISPERSION":"",t.iridescence?"#define USE_IRIDESCENCE":"",t.iridescenceMap?"#define USE_IRIDESCENCEMAP":"",t.iridescenceThicknessMap?"#define USE_IRIDESCENCE_THICKNESSMAP":"",t.specularMap?"#define USE_SPECULARMAP":"",t.specularColorMap?"#define USE_SPECULAR_COLORMAP":"",t.specularIntensityMap?"#define USE_SPECULAR_INTENSITYMAP":"",t.roughnessMap?"#define USE_ROUGHNESSMAP":"",t.metalnessMap?"#define USE_METALNESSMAP":"",t.alphaMap?"#define USE_ALPHAMAP":"",t.alphaTest?"#define USE_ALPHATEST":"",t.alphaHash?"#define USE_ALPHAHASH":"",t.sheen?"#define USE_SHEEN":"",t.sheenColorMap?"#define USE_SHEEN_COLORMAP":"",t.sheenRoughnessMap?"#define USE_SHEEN_ROUGHNESSMAP":"",t.transmission?"#define USE_TRANSMISSION":"",t.transmissionMap?"#define USE_TRANSMISSIONMAP":"",t.thicknessMap?"#define USE_THICKNESSMAP":"",t.vertexTangents&&t.flatShading===!1?"#define USE_TANGENT":"",t.vertexColors||t.instancingColor?"#define USE_COLOR":"",t.vertexAlphas||t.batchingColor?"#define USE_COLOR_ALPHA":"",t.vertexUv1s?"#define USE_UV1":"",t.vertexUv2s?"#define USE_UV2":"",t.vertexUv3s?"#define USE_UV3":"",t.pointsUvs?"#define USE_POINTS_UV":"",t.gradientMap?"#define USE_GRADIENTMAP":"",t.flatShading?"#define FLAT_SHADED":"",t.doubleSided?"#define DOUBLE_SIDED":"",t.flipSided?"#define FLIP_SIDED":"",t.shadowMapEnabled?"#define USE_SHADOWMAP":"",t.shadowMapEnabled?"#define "+c:"",t.premultipliedAlpha?"#define PREMULTIPLIED_ALPHA":"",t.numLightProbes>0?"#define USE_LIGHT_PROBES":"",t.decodeVideoTexture?"#define DECODE_VIDEO_TEXTURE":"",t.decodeVideoTextureEmissive?"#define DECODE_VIDEO_TEXTURE_EMISSIVE":"",t.logarithmicDepthBuffer?"#define USE_LOGARITHMIC_DEPTH_BUFFER":"",t.reversedDepthBuffer?"#define USE_REVERSED_DEPTH_BUFFER":"","uniform mat4 viewMatrix;","uniform vec3 cameraPosition;","uniform bool isOrthographic;",t.toneMapping!==Di?"#define TONE_MAPPING":"",t.toneMapping!==Di?At.tonemapping_pars_fragment:"",t.toneMapping!==Di?x1("toneMapping",t.toneMapping):"",t.dithering?"#define DITHERING":"",t.opaque?"#define OPAQUE":"",At.colorspace_pars_fragment,v1("linearToOutputTexel",t.outputColorSpace),y1(),t.useDepthPacking?"#define DEPTH_PACKING "+t.depthPacking:"",`
`].filter(qo).join(`
`)),a=jd(a),a=Om(a,t),a=Fm(a,t),o=jd(o),o=Om(o,t),o=Fm(o,t),a=Bm(a),o=Bm(o),t.isRawShaderMaterial!==!0&&(g=`#version 300 es
`,u=[_,"#define attribute in","#define varying out","#define texture2D texture"].join(`
`)+`
`+u,f=["#define varying in",t.glslVersion===Rd?"":"layout(location = 0) out highp vec4 pc_fragColor;",t.glslVersion===Rd?"":"#define gl_FragColor pc_fragColor","#define gl_FragDepthEXT gl_FragDepth","#define texture2D texture","#define textureCube texture","#define texture2DProj textureProj","#define texture2DLodEXT textureLod","#define texture2DProjLodEXT textureProjLod","#define textureCubeLodEXT textureLod","#define texture2DGradEXT textureGrad","#define texture2DProjGradEXT textureProjGrad","#define textureCubeGradEXT textureGrad"].join(`
`)+`
`+f);let E=g+u+a,T=g+f+o,C=Dm(i,i.VERTEX_SHADER,E),P=Dm(i,i.FRAGMENT_SHADER,T);function k(re){if(r.debug.checkShaderErrors){let ne=i.getProgramInfoLog(x)||"",ee=i.getShaderInfoLog(C)||"",ie=i.getShaderInfoLog(P)||"",ce=ne.trim(),ue=ee.trim(),oe=ie.trim(),ve=!0,Se=!0;if(i.getProgramParameter(x,i.LINK_STATUS)===!1)if(ve=!1,typeof r.debug.onShaderError=="function")r.debug.onShaderError(i,x,C,P);else{let ke=Nm(i,C,"vertex"),Fe=Nm(i,P,"fragment");gt("THREE.WebGLProgram: Shader Error "+i.getError()+" - VALIDATE_STATUS "+i.getProgramParameter(x,i.VALIDATE_STATUS)+`

Material Name: `+re.name+`
Material Type: `+re.type+`

Program Info Log: `+ce+`
`+ke+`
`+Fe)}else ce!==""?dt("WebGLProgram: Program Info Log:",ce):ue!==""&&oe!==""||(Se=!1);Se&&(re.diagnostics={runnable:ve,programLog:ce,vertexShader:{log:ue,prefix:u},fragmentShader:{log:oe,prefix:f}})}i.deleteShader(C),i.deleteShader(P),G=new Ra(i,x),O=function(ne,ee){let ie={},ce=ne.getProgramParameter(ee,ne.ACTIVE_ATTRIBUTES);for(let ue=0;ue<ce;ue++){let oe=ne.getActiveAttrib(ee,ue),ve=oe.name,Se=1;oe.type===ne.FLOAT_MAT2&&(Se=2),oe.type===ne.FLOAT_MAT3&&(Se=3),oe.type===ne.FLOAT_MAT4&&(Se=4),ie[ve]={type:oe.type,location:ne.getAttribLocation(ee,ve),locationSize:Se}}return ie}(i,x)}let G,O;i.attachShader(x,C),i.attachShader(x,P),t.index0AttributeName!==void 0?i.bindAttribLocation(x,0,t.index0AttributeName):t.morphTargets===!0&&i.bindAttribLocation(x,0,"position"),i.linkProgram(x),this.getUniforms=function(){return G===void 0&&k(this),G},this.getAttributes=function(){return O===void 0&&k(this),O};let Y=t.rendererExtensionParallelShaderCompile===!1;return this.isReady=function(){return Y===!1&&(Y=i.getProgramParameter(x,37297)),Y},this.destroy=function(){n.releaseStatesOfProgram(this),i.deleteProgram(x),this.program=void 0},this.type=t.shaderType,this.name=t.shaderName,this.id=g1++,this.cacheKey=e,this.usedTimes=1,this.program=x,this.vertexShader=C,this.fragmentShader=P,this}var I1=0,Xd=class{constructor(){this.shaderCache=new Map,this.materialCache=new Map}update(e){let t=e.vertexShader,n=e.fragmentShader,i=this._getShaderStage(t),s=this._getShaderStage(n),a=this._getShaderCacheForMaterial(e);return a.has(i)===!1&&(a.add(i),i.usedTimes++),a.has(s)===!1&&(a.add(s),s.usedTimes++),this}remove(e){let t=this.materialCache.get(e);for(let n of t)n.usedTimes--,n.usedTimes===0&&this.shaderCache.delete(n.code);return this.materialCache.delete(e),this}getVertexShaderID(e){return this._getShaderStage(e.vertexShader).id}getFragmentShaderID(e){return this._getShaderStage(e.fragmentShader).id}dispose(){this.shaderCache.clear(),this.materialCache.clear()}_getShaderCacheForMaterial(e){let t=this.materialCache,n=t.get(e);return n===void 0&&(n=new Set,t.set(e,n)),n}_getShaderStage(e){let t=this.shaderCache,n=t.get(e);return n===void 0&&(n=new qd(e),t.set(e,n)),n}},qd=class{constructor(e){this.id=I1++,this.code=e,this.usedTimes=0}};function L1(r,e,t,n,i,s){let a=new pa,o=new Xd,c=new Set,l=[],d=new Map,p=n.logarithmicDepthBuffer,v=n.precision,_={MeshDepthMaterial:"depth",MeshDistanceMaterial:"distance",MeshNormalMaterial:"normal",MeshBasicMaterial:"basic",MeshLambertMaterial:"lambert",MeshPhongMaterial:"phong",MeshToonMaterial:"toon",MeshStandardMaterial:"physical",MeshPhysicalMaterial:"physical",MeshMatcapMaterial:"matcap",LineBasicMaterial:"basic",LineDashedMaterial:"dashed",PointsMaterial:"points",ShadowMaterial:"shadow",SpriteMaterial:"sprite"};function M(x){return c.add(x),x===0?"uv":`uv${x}`}return{getParameters:function(x,u,f,g,E){let T=g.fog,C=E.geometry,P=x.isMeshStandardMaterial||x.isMeshLambertMaterial||x.isMeshPhongMaterial?g.environment:null,k=x.isMeshStandardMaterial||x.isMeshLambertMaterial&&!x.envMap||x.isMeshPhongMaterial&&!x.envMap,G=e.get(x.envMap||P,k),O=G&&G.mapping===Vo?G.image.height:null,Y=_[x.type];x.precision!==null&&(v=n.getMaxPrecision(x.precision),v!==x.precision&&dt("WebGLProgram.getParameters:",x.precision,"not supported, using",v,"instead."));let re=C.morphAttributes.position||C.morphAttributes.normal||C.morphAttributes.color,ne=re!==void 0?re.length:0,ee,ie,ce,ue,oe=0;if(C.morphAttributes.position!==void 0&&(oe=1),C.morphAttributes.normal!==void 0&&(oe=2),C.morphAttributes.color!==void 0&&(oe=3),Y){let _t=$i[Y];ee=_t.vertexShader,ie=_t.fragmentShader}else ee=x.vertexShader,ie=x.fragmentShader,o.update(x),ce=o.getVertexShaderID(x),ue=o.getFragmentShaderID(x);let ve=r.getRenderTarget(),Se=r.state.buffers.depth.getReversed(),ke=E.isInstancedMesh===!0,Fe=E.isBatchedMesh===!0,me=!!x.map,Te=!!x.matcap,Le=!!G,Ne=!!x.aoMap,Je=!!x.lightMap,Xe=!!x.bumpMap,D=!!x.normalMap,I=!!x.displacementMap,te=!!x.emissiveMap,W=!!x.metalnessMap,R=!!x.roughnessMap,F=x.anisotropy>0,K=x.clearcoat>0,Q=x.dispersion>0,Me=x.iridescence>0,ge=x.sheen>0,$=x.transmission>0,pe=F&&!!x.anisotropyMap,xe=K&&!!x.clearcoatMap,ye=K&&!!x.clearcoatNormalMap,we=K&&!!x.clearcoatRoughnessMap,Oe=Me&&!!x.iridescenceMap,Ye=Me&&!!x.iridescenceThicknessMap,A=ge&&!!x.sheenColorMap,he=ge&&!!x.sheenRoughnessMap,z=!!x.specularMap,q=!!x.specularColorMap,Z=!!x.specularIntensityMap,J=$&&!!x.transmissionMap,ae=$&&!!x.thicknessMap,B=!!x.gradientMap,be=!!x.alphaMap,Ie=x.alphaTest>0,Ce=!!x.alphaHash,He=!!x.extensions,De=Di;x.toneMapped&&(ve!==null&&ve.isXRRenderTarget!==!0||(De=r.toneMapping));let it={shaderID:Y,shaderType:x.type,shaderName:x.name,vertexShader:ee,fragmentShader:ie,defines:x.defines,customVertexShaderID:ce,customFragmentShaderID:ue,isRawShaderMaterial:x.isRawShaderMaterial===!0,glslVersion:x.glslVersion,precision:v,batching:Fe,batchingColor:Fe&&E._colorsTexture!==null,instancing:ke,instancingColor:ke&&E.instanceColor!==null,instancingMorph:ke&&E.morphTexture!==null,outputColorSpace:ve===null?r.outputColorSpace:ve.isXRRenderTarget===!0?ve.texture.colorSpace:ls,alphaToCoverage:!!x.alphaToCoverage,map:me,matcap:Te,envMap:Le,envMapMode:Le&&G.mapping,envMapCubeUVHeight:O,aoMap:Ne,lightMap:Je,bumpMap:Xe,normalMap:D,displacementMap:I,emissiveMap:te,normalMapObjectSpace:D&&x.normalMapType===sm,normalMapTangentSpace:D&&x.normalMapType===rm,metalnessMap:W,roughnessMap:R,anisotropy:F,anisotropyMap:pe,clearcoat:K,clearcoatMap:xe,clearcoatNormalMap:ye,clearcoatRoughnessMap:we,dispersion:Q,iridescence:Me,iridescenceMap:Oe,iridescenceThicknessMap:Ye,sheen:ge,sheenColorMap:A,sheenRoughnessMap:he,specularMap:z,specularColorMap:q,specularIntensityMap:Z,transmission:$,transmissionMap:J,thicknessMap:ae,gradientMap:B,opaque:x.transparent===!1&&x.blending===Ho&&x.alphaToCoverage===!1,alphaMap:be,alphaTest:Ie,alphaHash:Ce,combine:x.combine,mapUv:me&&M(x.map.channel),aoMapUv:Ne&&M(x.aoMap.channel),lightMapUv:Je&&M(x.lightMap.channel),bumpMapUv:Xe&&M(x.bumpMap.channel),normalMapUv:D&&M(x.normalMap.channel),displacementMapUv:I&&M(x.displacementMap.channel),emissiveMapUv:te&&M(x.emissiveMap.channel),metalnessMapUv:W&&M(x.metalnessMap.channel),roughnessMapUv:R&&M(x.roughnessMap.channel),anisotropyMapUv:pe&&M(x.anisotropyMap.channel),clearcoatMapUv:xe&&M(x.clearcoatMap.channel),clearcoatNormalMapUv:ye&&M(x.clearcoatNormalMap.channel),clearcoatRoughnessMapUv:we&&M(x.clearcoatRoughnessMap.channel),iridescenceMapUv:Oe&&M(x.iridescenceMap.channel),iridescenceThicknessMapUv:Ye&&M(x.iridescenceThicknessMap.channel),sheenColorMapUv:A&&M(x.sheenColorMap.channel),sheenRoughnessMapUv:he&&M(x.sheenRoughnessMap.channel),specularMapUv:z&&M(x.specularMap.channel),specularColorMapUv:q&&M(x.specularColorMap.channel),specularIntensityMapUv:Z&&M(x.specularIntensityMap.channel),transmissionMapUv:J&&M(x.transmissionMap.channel),thicknessMapUv:ae&&M(x.thicknessMap.channel),alphaMapUv:be&&M(x.alphaMap.channel),vertexTangents:!!C.attributes.tangent&&(D||F),vertexColors:x.vertexColors,vertexAlphas:x.vertexColors===!0&&!!C.attributes.color&&C.attributes.color.itemSize===4,pointsUvs:E.isPoints===!0&&!!C.attributes.uv&&(me||be),fog:!!T,useFog:x.fog===!0,fogExp2:!!T&&T.isFogExp2,flatShading:x.wireframe===!1&&(x.flatShading===!0||C.attributes.normal===void 0&&D===!1&&(x.isMeshLambertMaterial||x.isMeshPhongMaterial||x.isMeshStandardMaterial||x.isMeshPhysicalMaterial)),sizeAttenuation:x.sizeAttenuation===!0,logarithmicDepthBuffer:p,reversedDepthBuffer:Se,skinning:E.isSkinnedMesh===!0,morphTargets:C.morphAttributes.position!==void 0,morphNormals:C.morphAttributes.normal!==void 0,morphColors:C.morphAttributes.color!==void 0,morphTargetsCount:ne,morphTextureStride:oe,numDirLights:u.directional.length,numPointLights:u.point.length,numSpotLights:u.spot.length,numSpotLightMaps:u.spotLightMap.length,numRectAreaLights:u.rectArea.length,numHemiLights:u.hemi.length,numDirLightShadows:u.directionalShadowMap.length,numPointLightShadows:u.pointShadowMap.length,numSpotLightShadows:u.spotShadowMap.length,numSpotLightShadowsWithMaps:u.numSpotLightShadowsWithMaps,numLightProbes:u.numLightProbes,numClippingPlanes:s.numPlanes,numClipIntersection:s.numIntersection,dithering:x.dithering,shadowMapEnabled:r.shadowMap.enabled&&f.length>0,shadowMapType:r.shadowMap.type,toneMapping:De,decodeVideoTexture:me&&x.map.isVideoTexture===!0&&Ft.getTransfer(x.map.colorSpace)===qt,decodeVideoTextureEmissive:te&&x.emissiveMap.isVideoTexture===!0&&Ft.getTransfer(x.emissiveMap.colorSpace)===qt,premultipliedAlpha:x.premultipliedAlpha,doubleSided:x.side===Yn,flipSided:x.side===Qn,useDepthPacking:x.depthPacking>=0,depthPacking:x.depthPacking||0,index0AttributeName:x.index0AttributeName,extensionClipCullDistance:He&&x.extensions.clipCullDistance===!0&&t.has("WEBGL_clip_cull_distance"),extensionMultiDraw:(He&&x.extensions.multiDraw===!0||Fe)&&t.has("WEBGL_multi_draw"),rendererExtensionParallelShaderCompile:t.has("KHR_parallel_shader_compile"),customProgramCacheKey:x.customProgramCacheKey()};return it.vertexUv1s=c.has(1),it.vertexUv2s=c.has(2),it.vertexUv3s=c.has(3),c.clear(),it},getProgramCacheKey:function(x){let u=[];if(x.shaderID?u.push(x.shaderID):(u.push(x.customVertexShaderID),u.push(x.customFragmentShaderID)),x.defines!==void 0)for(let f in x.defines)u.push(f),u.push(x.defines[f]);return x.isRawShaderMaterial===!1&&(function(f,g){f.push(g.precision),f.push(g.outputColorSpace),f.push(g.envMapMode),f.push(g.envMapCubeUVHeight),f.push(g.mapUv),f.push(g.alphaMapUv),f.push(g.lightMapUv),f.push(g.aoMapUv),f.push(g.bumpMapUv),f.push(g.normalMapUv),f.push(g.displacementMapUv),f.push(g.emissiveMapUv),f.push(g.metalnessMapUv),f.push(g.roughnessMapUv),f.push(g.anisotropyMapUv),f.push(g.clearcoatMapUv),f.push(g.clearcoatNormalMapUv),f.push(g.clearcoatRoughnessMapUv),f.push(g.iridescenceMapUv),f.push(g.iridescenceThicknessMapUv),f.push(g.sheenColorMapUv),f.push(g.sheenRoughnessMapUv),f.push(g.specularMapUv),f.push(g.specularColorMapUv),f.push(g.specularIntensityMapUv),f.push(g.transmissionMapUv),f.push(g.thicknessMapUv),f.push(g.combine),f.push(g.fogExp2),f.push(g.sizeAttenuation),f.push(g.morphTargetsCount),f.push(g.morphAttributeCount),f.push(g.numDirLights),f.push(g.numPointLights),f.push(g.numSpotLights),f.push(g.numSpotLightMaps),f.push(g.numHemiLights),f.push(g.numRectAreaLights),f.push(g.numDirLightShadows),f.push(g.numPointLightShadows),f.push(g.numSpotLightShadows),f.push(g.numSpotLightShadowsWithMaps),f.push(g.numLightProbes),f.push(g.shadowMapType),f.push(g.toneMapping),f.push(g.numClippingPlanes),f.push(g.numClipIntersection),f.push(g.depthPacking)}(u,x),function(f,g){a.disableAll(),g.instancing&&a.enable(0),g.instancingColor&&a.enable(1),g.instancingMorph&&a.enable(2),g.matcap&&a.enable(3),g.envMap&&a.enable(4),g.normalMapObjectSpace&&a.enable(5),g.normalMapTangentSpace&&a.enable(6),g.clearcoat&&a.enable(7),g.iridescence&&a.enable(8),g.alphaTest&&a.enable(9),g.vertexColors&&a.enable(10),g.vertexAlphas&&a.enable(11),g.vertexUv1s&&a.enable(12),g.vertexUv2s&&a.enable(13),g.vertexUv3s&&a.enable(14),g.vertexTangents&&a.enable(15),g.anisotropy&&a.enable(16),g.alphaHash&&a.enable(17),g.batching&&a.enable(18),g.dispersion&&a.enable(19),g.batchingColor&&a.enable(20),g.gradientMap&&a.enable(21),f.push(a.mask),a.disableAll(),g.fog&&a.enable(0),g.useFog&&a.enable(1),g.flatShading&&a.enable(2),g.logarithmicDepthBuffer&&a.enable(3),g.reversedDepthBuffer&&a.enable(4),g.skinning&&a.enable(5),g.morphTargets&&a.enable(6),g.morphNormals&&a.enable(7),g.morphColors&&a.enable(8),g.premultipliedAlpha&&a.enable(9),g.shadowMapEnabled&&a.enable(10),g.doubleSided&&a.enable(11),g.flipSided&&a.enable(12),g.useDepthPacking&&a.enable(13),g.dithering&&a.enable(14),g.transmission&&a.enable(15),g.sheen&&a.enable(16),g.opaque&&a.enable(17),g.pointsUvs&&a.enable(18),g.decodeVideoTexture&&a.enable(19),g.decodeVideoTextureEmissive&&a.enable(20),g.alphaToCoverage&&a.enable(21),f.push(a.mask)}(u,x),u.push(r.outputColorSpace)),u.push(x.customProgramCacheKey),u.join()},getUniforms:function(x){let u=_[x.type],f;if(u){let g=$i[u];f=ym.clone(g.uniforms)}else f=x.uniforms;return f},acquireProgram:function(x,u){let f=d.get(u);return f!==void 0?++f.usedTimes:(f=new P1(r,u,x,i),l.push(f),d.set(u,f)),f},releaseProgram:function(x){if(--x.usedTimes===0){let u=l.indexOf(x);l[u]=l[l.length-1],l.pop(),d.delete(x.cacheKey),x.destroy()}},releaseShaderCache:function(x){o.remove(x)},programs:l,dispose:function(){o.dispose()}}}function D1(){let r=new WeakMap;return{has:function(e){return r.has(e)},get:function(e){let t=r.get(e);return t===void 0&&(t={},r.set(e,t)),t},remove:function(e){r.delete(e)},update:function(e,t,n){r.get(e)[t]=n},dispose:function(){r=new WeakMap}}}function U1(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.material.id!==e.material.id?r.material.id-e.material.id:r.materialVariant!==e.materialVariant?r.materialVariant-e.materialVariant:r.z!==e.z?r.z-e.z:r.id-e.id}function km(r,e){return r.groupOrder!==e.groupOrder?r.groupOrder-e.groupOrder:r.renderOrder!==e.renderOrder?r.renderOrder-e.renderOrder:r.z!==e.z?e.z-r.z:r.id-e.id}function Hm(){let r=[],e=0,t=[],n=[],i=[];function s(o){let c=0;return o.isInstancedMesh&&(c+=2),o.isSkinnedMesh&&(c+=1),c}function a(o,c,l,d,p,v){let _=r[e];return _===void 0?(_={id:o.id,object:o,geometry:c,material:l,materialVariant:s(o),groupOrder:d,renderOrder:o.renderOrder,z:p,group:v},r[e]=_):(_.id=o.id,_.object=o,_.geometry=c,_.material=l,_.materialVariant=s(o),_.groupOrder=d,_.renderOrder=o.renderOrder,_.z=p,_.group=v),e++,_}return{opaque:t,transmissive:n,transparent:i,init:function(){e=0,t.length=0,n.length=0,i.length=0},push:function(o,c,l,d,p,v){let _=a(o,c,l,d,p,v);l.transmission>0?n.push(_):l.transparent===!0?i.push(_):t.push(_)},unshift:function(o,c,l,d,p,v){let _=a(o,c,l,d,p,v);l.transmission>0?n.unshift(_):l.transparent===!0?i.unshift(_):t.unshift(_)},finish:function(){for(let o=e,c=r.length;o<c;o++){let l=r[o];if(l.id===null)break;l.id=null,l.object=null,l.geometry=null,l.material=null,l.group=null}},sort:function(o,c){t.length>1&&t.sort(o||U1),n.length>1&&n.sort(c||km),i.length>1&&i.sort(c||km)}}}function N1(){let r=new WeakMap;return{get:function(e,t){let n=r.get(e),i;return n===void 0?(i=new Hm,r.set(e,[i])):t>=n.length?(i=new Hm,n.push(i)):i=n[t],i},dispose:function(){r=new WeakMap}}}function O1(){let r={};return{get:function(e){if(r[e.id]!==void 0)return r[e.id];let t;switch(e.type){case"DirectionalLight":t={direction:new L,color:new We};break;case"SpotLight":t={position:new L,direction:new L,color:new We,distance:0,coneCos:0,penumbraCos:0,decay:0};break;case"PointLight":t={position:new L,color:new We,distance:0,decay:0};break;case"HemisphereLight":t={direction:new L,skyColor:new We,groundColor:new We};break;case"RectAreaLight":t={color:new We,position:new L,halfWidth:new L,halfHeight:new L}}return r[e.id]=t,t}}}var F1=0;function B1(r,e){return(e.castShadow?2:0)-(r.castShadow?2:0)+(e.map?1:0)-(r.map?1:0)}function z1(r){let e=new O1,t=function(){let o={};return{get:function(c){if(o[c.id]!==void 0)return o[c.id];let l;switch(c.type){case"DirectionalLight":case"SpotLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Ue};break;case"PointLight":l={shadowIntensity:1,shadowBias:0,shadowNormalBias:0,shadowRadius:1,shadowMapSize:new Ue,shadowCameraNear:1,shadowCameraFar:1e3}}return o[c.id]=l,l}}}(),n={version:0,hash:{directionalLength:-1,pointLength:-1,spotLength:-1,rectAreaLength:-1,hemiLength:-1,numDirectionalShadows:-1,numPointShadows:-1,numSpotShadows:-1,numSpotMaps:-1,numLightProbes:-1},ambient:[0,0,0],probe:[],directional:[],directionalShadow:[],directionalShadowMap:[],directionalShadowMatrix:[],spot:[],spotLightMap:[],spotShadow:[],spotShadowMap:[],spotLightMatrix:[],rectArea:[],rectAreaLTC1:null,rectAreaLTC2:null,point:[],pointShadow:[],pointShadowMap:[],pointShadowMatrix:[],hemi:[],numSpotLightShadowsWithMaps:0,numLightProbes:0};for(let o=0;o<9;o++)n.probe.push(new L);let i=new L,s=new ct,a=new ct;return{setup:function(o){let c=0,l=0,d=0;for(let k=0;k<9;k++)n.probe[k].set(0,0,0);let p=0,v=0,_=0,M=0,x=0,u=0,f=0,g=0,E=0,T=0,C=0;o.sort(B1);for(let k=0,G=o.length;k<G;k++){let O=o[k],Y=O.color,re=O.intensity,ne=O.distance,ee=null;if(O.shadow&&O.shadow.map&&(ee=O.shadow.map.texture.format===Aa?O.shadow.map.texture:O.shadow.map.depthTexture||O.shadow.map.texture),O.isAmbientLight)c+=Y.r*re,l+=Y.g*re,d+=Y.b*re;else if(O.isLightProbe){for(let ie=0;ie<9;ie++)n.probe[ie].addScaledVector(O.sh.coefficients[ie],re);C++}else if(O.isDirectionalLight){let ie=e.get(O);if(ie.color.copy(O.color).multiplyScalar(O.intensity),O.castShadow){let ce=O.shadow,ue=t.get(O);ue.shadowIntensity=ce.intensity,ue.shadowBias=ce.bias,ue.shadowNormalBias=ce.normalBias,ue.shadowRadius=ce.radius,ue.shadowMapSize=ce.mapSize,n.directionalShadow[p]=ue,n.directionalShadowMap[p]=ee,n.directionalShadowMatrix[p]=O.shadow.matrix,u++}n.directional[p]=ie,p++}else if(O.isSpotLight){let ie=e.get(O);ie.position.setFromMatrixPosition(O.matrixWorld),ie.color.copy(Y).multiplyScalar(re),ie.distance=ne,ie.coneCos=Math.cos(O.angle),ie.penumbraCos=Math.cos(O.angle*(1-O.penumbra)),ie.decay=O.decay,n.spot[_]=ie;let ce=O.shadow;if(O.map&&(n.spotLightMap[E]=O.map,E++,ce.updateMatrices(O),O.castShadow&&T++),n.spotLightMatrix[_]=ce.matrix,O.castShadow){let ue=t.get(O);ue.shadowIntensity=ce.intensity,ue.shadowBias=ce.bias,ue.shadowNormalBias=ce.normalBias,ue.shadowRadius=ce.radius,ue.shadowMapSize=ce.mapSize,n.spotShadow[_]=ue,n.spotShadowMap[_]=ee,g++}_++}else if(O.isRectAreaLight){let ie=e.get(O);ie.color.copy(Y).multiplyScalar(re),ie.halfWidth.set(.5*O.width,0,0),ie.halfHeight.set(0,.5*O.height,0),n.rectArea[M]=ie,M++}else if(O.isPointLight){let ie=e.get(O);if(ie.color.copy(O.color).multiplyScalar(O.intensity),ie.distance=O.distance,ie.decay=O.decay,O.castShadow){let ce=O.shadow,ue=t.get(O);ue.shadowIntensity=ce.intensity,ue.shadowBias=ce.bias,ue.shadowNormalBias=ce.normalBias,ue.shadowRadius=ce.radius,ue.shadowMapSize=ce.mapSize,ue.shadowCameraNear=ce.camera.near,ue.shadowCameraFar=ce.camera.far,n.pointShadow[v]=ue,n.pointShadowMap[v]=ee,n.pointShadowMatrix[v]=O.shadow.matrix,f++}n.point[v]=ie,v++}else if(O.isHemisphereLight){let ie=e.get(O);ie.skyColor.copy(O.color).multiplyScalar(re),ie.groundColor.copy(O.groundColor).multiplyScalar(re),n.hemi[x]=ie,x++}}M>0&&(r.has("OES_texture_float_linear")===!0?(n.rectAreaLTC1=Ze.LTC_FLOAT_1,n.rectAreaLTC2=Ze.LTC_FLOAT_2):(n.rectAreaLTC1=Ze.LTC_HALF_1,n.rectAreaLTC2=Ze.LTC_HALF_2)),n.ambient[0]=c,n.ambient[1]=l,n.ambient[2]=d;let P=n.hash;P.directionalLength===p&&P.pointLength===v&&P.spotLength===_&&P.rectAreaLength===M&&P.hemiLength===x&&P.numDirectionalShadows===u&&P.numPointShadows===f&&P.numSpotShadows===g&&P.numSpotMaps===E&&P.numLightProbes===C||(n.directional.length=p,n.spot.length=_,n.rectArea.length=M,n.point.length=v,n.hemi.length=x,n.directionalShadow.length=u,n.directionalShadowMap.length=u,n.pointShadow.length=f,n.pointShadowMap.length=f,n.spotShadow.length=g,n.spotShadowMap.length=g,n.directionalShadowMatrix.length=u,n.pointShadowMatrix.length=f,n.spotLightMatrix.length=g+E-T,n.spotLightMap.length=E,n.numSpotLightShadowsWithMaps=T,n.numLightProbes=C,P.directionalLength=p,P.pointLength=v,P.spotLength=_,P.rectAreaLength=M,P.hemiLength=x,P.numDirectionalShadows=u,P.numPointShadows=f,P.numSpotShadows=g,P.numSpotMaps=E,P.numLightProbes=C,n.version=F1++)},setupView:function(o,c){let l=0,d=0,p=0,v=0,_=0,M=c.matrixWorldInverse;for(let x=0,u=o.length;x<u;x++){let f=o[x];if(f.isDirectionalLight){let g=n.directional[l];g.direction.setFromMatrixPosition(f.matrixWorld),i.setFromMatrixPosition(f.target.matrixWorld),g.direction.sub(i),g.direction.transformDirection(M),l++}else if(f.isSpotLight){let g=n.spot[p];g.position.setFromMatrixPosition(f.matrixWorld),g.position.applyMatrix4(M),g.direction.setFromMatrixPosition(f.matrixWorld),i.setFromMatrixPosition(f.target.matrixWorld),g.direction.sub(i),g.direction.transformDirection(M),p++}else if(f.isRectAreaLight){let g=n.rectArea[v];g.position.setFromMatrixPosition(f.matrixWorld),g.position.applyMatrix4(M),a.identity(),s.copy(f.matrixWorld),s.premultiply(M),a.extractRotation(s),g.halfWidth.set(.5*f.width,0,0),g.halfHeight.set(0,.5*f.height,0),g.halfWidth.applyMatrix4(a),g.halfHeight.applyMatrix4(a),v++}else if(f.isPointLight){let g=n.point[d];g.position.setFromMatrixPosition(f.matrixWorld),g.position.applyMatrix4(M),d++}else if(f.isHemisphereLight){let g=n.hemi[_];g.direction.setFromMatrixPosition(f.matrixWorld),g.direction.transformDirection(M),_++}}},state:n}}function Gm(r){let e=new z1(r),t=[],n=[],i={lightsArray:t,shadowsArray:n,camera:null,lights:e,transmissionRenderTarget:{}};return{init:function(s){i.camera=s,t.length=0,n.length=0},state:i,setupLights:function(){e.setup(t)},setupLightsView:function(s){e.setupView(t,s)},pushLight:function(s){t.push(s)},pushShadow:function(s){n.push(s)}}}function k1(r){let e=new WeakMap;return{get:function(t,n=0){let i=e.get(t),s;return i===void 0?(s=new Gm(r),e.set(t,[s])):n>=i.length?(s=new Gm(r),i.push(s)):s=i[n],s},dispose:function(){e=new WeakMap}}}var H1=[new L(1,0,0),new L(-1,0,0),new L(0,1,0),new L(0,-1,0),new L(0,0,1),new L(0,0,-1)],G1=[new L(0,-1,0),new L(0,-1,0),new L(0,0,1),new L(0,0,-1),new L(0,-1,0),new L(0,-1,0)],Vm=new ct,Yo=new L,kd=new L;function V1(r,e,t){let n=new Gr,i=new Ue,s=new Ue,a=new Qt,o=new Lc,c=new Dc,l={},d=t.maxTextureSize,p={[ba]:Qn,[Qn]:ba,[Yn]:Yn},v=new qn({defines:{VSM_SAMPLES:8},uniforms:{shadow_pass:{value:null},resolution:{value:new Ue},radius:{value:4}},vertexShader:`void main() {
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
}`}),_=v.clone();_.defines.HORIZONTAL_PASS=1;let M=new Lt;M.setAttribute("position",new An(new Float32Array([-1,-1,.5,3,-1,.5,-1,3,.5]),3));let x=new Dt(M,v),u=this;this.enabled=!1,this.autoUpdate=!0,this.needsUpdate=!1,this.type=gs;let f=this.type;function g(P,k){let G=e.update(x);v.defines.VSM_SAMPLES!==P.blurSamples&&(v.defines.VSM_SAMPLES=P.blurSamples,_.defines.VSM_SAMPLES=P.blurSamples,v.needsUpdate=!0,_.needsUpdate=!0),P.mapPass===null&&(P.mapPass=new Cn(i.x,i.y,{format:Aa,type:Ti})),v.uniforms.shadow_pass.value=P.map.depthTexture,v.uniforms.resolution.value=P.mapSize,v.uniforms.radius.value=P.radius,r.setRenderTarget(P.mapPass),r.clear(),r.renderBufferDirect(k,null,G,v,x,null),_.uniforms.shadow_pass.value=P.mapPass.texture,_.uniforms.resolution.value=P.mapSize,_.uniforms.radius.value=P.radius,r.setRenderTarget(P.map),r.clear(),r.renderBufferDirect(k,null,G,_,x,null)}function E(P,k,G,O){let Y=null,re=G.isPointLight===!0?P.customDistanceMaterial:P.customDepthMaterial;if(re!==void 0)Y=re;else if(Y=G.isPointLight===!0?c:o,r.localClippingEnabled&&k.clipShadows===!0&&Array.isArray(k.clippingPlanes)&&k.clippingPlanes.length!==0||k.displacementMap&&k.displacementScale!==0||k.alphaMap&&k.alphaTest>0||k.map&&k.alphaTest>0||k.alphaToCoverage===!0){let ne=Y.uuid,ee=k.uuid,ie=l[ne];ie===void 0&&(ie={},l[ne]=ie);let ce=ie[ee];ce===void 0&&(ce=Y.clone(),ie[ee]=ce,k.addEventListener("dispose",C)),Y=ce}return Y.visible=k.visible,Y.wireframe=k.wireframe,Y.side=O===Ma?k.shadowSide!==null?k.shadowSide:k.side:k.shadowSide!==null?k.shadowSide:p[k.side],Y.alphaMap=k.alphaMap,Y.alphaTest=k.alphaToCoverage===!0?.5:k.alphaTest,Y.map=k.map,Y.clipShadows=k.clipShadows,Y.clippingPlanes=k.clippingPlanes,Y.clipIntersection=k.clipIntersection,Y.displacementMap=k.displacementMap,Y.displacementScale=k.displacementScale,Y.displacementBias=k.displacementBias,Y.wireframeLinewidth=k.wireframeLinewidth,Y.linewidth=k.linewidth,G.isPointLight===!0&&Y.isMeshDistanceMaterial===!0&&(r.properties.get(Y).light=G),Y}function T(P,k,G,O,Y){if(P.visible===!1)return;if(P.layers.test(k.layers)&&(P.isMesh||P.isLine||P.isPoints)&&(P.castShadow||P.receiveShadow&&Y===Ma)&&(!P.frustumCulled||n.intersectsObject(P))){P.modelViewMatrix.multiplyMatrices(G.matrixWorldInverse,P.matrixWorld);let ne=e.update(P),ee=P.material;if(Array.isArray(ee)){let ie=ne.groups;for(let ce=0,ue=ie.length;ce<ue;ce++){let oe=ie[ce],ve=ee[oe.materialIndex];if(ve&&ve.visible){let Se=E(P,ve,O,Y);P.onBeforeShadow(r,P,k,G,ne,Se,oe),r.renderBufferDirect(G,null,ne,Se,P,oe),P.onAfterShadow(r,P,k,G,ne,Se,oe)}}}else if(ee.visible){let ie=E(P,ee,O,Y);P.onBeforeShadow(r,P,k,G,ne,ie,null),r.renderBufferDirect(G,null,ne,ie,P,null),P.onAfterShadow(r,P,k,G,ne,ie,null)}}let re=P.children;for(let ne=0,ee=re.length;ne<ee;ne++)T(re[ne],k,G,O,Y)}function C(P){P.target.removeEventListener("dispose",C);for(let k in l){let G=l[k],O=P.target.uuid;O in G&&(G[O].dispose(),delete G[O])}}this.render=function(P,k,G){if(u.enabled===!1||u.autoUpdate===!1&&u.needsUpdate===!1||P.length===0)return;this.type===If&&(dt("WebGLShadowMap: PCFSoftShadowMap has been deprecated. Using PCFShadowMap instead."),this.type=gs);let O=r.getRenderTarget(),Y=r.getActiveCubeFace(),re=r.getActiveMipmapLevel(),ne=r.state;ne.setBlending(Ji),ne.buffers.depth.getReversed()===!0?ne.buffers.color.setClear(0,0,0,0):ne.buffers.color.setClear(1,1,1,1),ne.buffers.depth.setTest(!0),ne.setScissorTest(!1);let ee=f!==this.type;ee&&k.traverse(function(ie){ie.material&&(Array.isArray(ie.material)?ie.material.forEach(ce=>ce.needsUpdate=!0):ie.material.needsUpdate=!0)});for(let ie=0,ce=P.length;ie<ce;ie++){let ue=P[ie],oe=ue.shadow;if(oe===void 0){dt("WebGLShadowMap:",ue,"has no shadow.");continue}if(oe.autoUpdate===!1&&oe.needsUpdate===!1)continue;i.copy(oe.mapSize);let ve=oe.getFrameExtents();i.multiply(ve),s.copy(oe.mapSize),(i.x>d||i.y>d)&&(i.x>d&&(s.x=Math.floor(d/ve.x),i.x=s.x*ve.x,oe.mapSize.x=s.x),i.y>d&&(s.y=Math.floor(d/ve.y),i.y=s.y*ve.y,oe.mapSize.y=s.y));let Se=r.state.buffers.depth.getReversed();if(oe.camera._reversedDepth=Se,oe.map===null||ee===!0){if(oe.map!==null&&(oe.map.depthTexture!==null&&(oe.map.depthTexture.dispose(),oe.map.depthTexture=null),oe.map.dispose()),this.type===Ma){if(ue.isPointLight){dt("WebGLShadowMap: VSM shadow maps are not supported for PointLights. Use PCF or BasicShadowMap instead.");continue}oe.map=new Cn(i.x,i.y,{format:Aa,type:Ti,minFilter:En,magFilter:En,generateMipmaps:!1}),oe.map.texture.name=ue.name+".shadowMap",oe.map.depthTexture=new Zi(i.x,i.y,Ei),oe.map.depthTexture.name=ue.name+".shadowMapDepth",oe.map.depthTexture.format=Jr,oe.map.depthTexture.compareFunction=null,oe.map.depthTexture.minFilter=bi,oe.map.depthTexture.magFilter=bi}else ue.isPointLight?(oe.map=new ph(i.x),oe.map.depthTexture=new lc(i.x,Ui)):(oe.map=new Cn(i.x,i.y),oe.map.depthTexture=new Zi(i.x,i.y,Ui)),oe.map.depthTexture.name=ue.name+".shadowMap",oe.map.depthTexture.format=Jr,this.type===gs?(oe.map.depthTexture.compareFunction=Se?oh:ah,oe.map.depthTexture.minFilter=En,oe.map.depthTexture.magFilter=En):(oe.map.depthTexture.compareFunction=null,oe.map.depthTexture.minFilter=bi,oe.map.depthTexture.magFilter=bi);oe.camera.updateProjectionMatrix()}let ke=oe.map.isWebGLCubeRenderTarget?6:1;for(let Fe=0;Fe<ke;Fe++){if(oe.map.isWebGLCubeRenderTarget)r.setRenderTarget(oe.map,Fe),r.clear();else{Fe===0&&(r.setRenderTarget(oe.map),r.clear());let me=oe.getViewport(Fe);a.set(s.x*me.x,s.y*me.y,s.x*me.z,s.y*me.w),ne.viewport(a)}if(ue.isPointLight){let me=oe.camera,Te=oe.matrix,Le=ue.distance||me.far;Le!==me.far&&(me.far=Le,me.updateProjectionMatrix()),Yo.setFromMatrixPosition(ue.matrixWorld),me.position.copy(Yo),kd.copy(me.position),kd.add(H1[Fe]),me.up.copy(G1[Fe]),me.lookAt(kd),me.updateMatrixWorld(),Te.makeTranslation(-Yo.x,-Yo.y,-Yo.z),Vm.multiplyMatrices(me.projectionMatrix,me.matrixWorldInverse),oe._frustum.setFromProjectionMatrix(Vm,me.coordinateSystem,me.reversedDepth)}else oe.updateMatrices(ue);n=oe.getFrustum(),T(k,G,oe.camera,ue,this.type)}oe.isPointLightShadow!==!0&&this.type===Ma&&g(oe,G),oe.needsUpdate=!1}f=this.type,u.needsUpdate=!1,r.setRenderTarget(O,Y,re)}}function W1(r,e){let t=new function(){let R=!1,F=new Qt,K=null,Q=new Qt(0,0,0,0);return{setMask:function(Me){K===Me||R||(r.colorMask(Me,Me,Me,Me),K=Me)},setLocked:function(Me){R=Me},setClear:function(Me,ge,$,pe,xe){xe===!0&&(Me*=pe,ge*=pe,$*=pe),F.set(Me,ge,$,pe),Q.equals(F)===!1&&(r.clearColor(Me,ge,$,pe),Q.copy(F))},reset:function(){R=!1,K=null,Q.set(-1,0,0,0)}}},n=new function(){let R=!1,F=!1,K=null,Q=null,Me=null;return{setReversed:function(ge){if(F!==ge){let $=e.get("EXT_clip_control");ge?$.clipControlEXT($.LOWER_LEFT_EXT,$.ZERO_TO_ONE_EXT):$.clipControlEXT($.LOWER_LEFT_EXT,$.NEGATIVE_ONE_TO_ONE_EXT),F=ge;let pe=Me;Me=null,this.setClear(pe)}},getReversed:function(){return F},setTest:function(ge){ge?Le(r.DEPTH_TEST):Ne(r.DEPTH_TEST)},setMask:function(ge){K===ge||R||(r.depthMask(ge),K=ge)},setFunc:function(ge){if(F&&(ge=mm[ge]),Q!==ge){switch(ge){case Iu:r.depthFunc(r.NEVER);break;case Lu:r.depthFunc(r.ALWAYS);break;case Du:r.depthFunc(r.LESS);break;case qc:r.depthFunc(r.LEQUAL);break;case Uu:r.depthFunc(r.EQUAL);break;case Nu:r.depthFunc(r.GEQUAL);break;case Ou:r.depthFunc(r.GREATER);break;case Fu:r.depthFunc(r.NOTEQUAL);break;default:r.depthFunc(r.LEQUAL)}Q=ge}},setLocked:function(ge){R=ge},setClear:function(ge){Me!==ge&&(Me=ge,F&&(ge=1-ge),r.clearDepth(ge))},reset:function(){R=!1,K=null,Q=null,Me=null,F=!1}}},i=new function(){let R=!1,F=null,K=null,Q=null,Me=null,ge=null,$=null,pe=null,xe=null;return{setTest:function(ye){R||(ye?Le(r.STENCIL_TEST):Ne(r.STENCIL_TEST))},setMask:function(ye){F===ye||R||(r.stencilMask(ye),F=ye)},setFunc:function(ye,we,Oe){K===ye&&Q===we&&Me===Oe||(r.stencilFunc(ye,we,Oe),K=ye,Q=we,Me=Oe)},setOp:function(ye,we,Oe){ge===ye&&$===we&&pe===Oe||(r.stencilOp(ye,we,Oe),ge=ye,$=we,pe=Oe)},setLocked:function(ye){R=ye},setClear:function(ye){xe!==ye&&(r.clearStencil(ye),xe=ye)},reset:function(){R=!1,F=null,K=null,Q=null,Me=null,ge=null,$=null,pe=null,xe=null}}},s=new WeakMap,a=new WeakMap,o={},c={},l=new WeakMap,d=[],p=null,v=!1,_=null,M=null,x=null,u=null,f=null,g=null,E=null,T=new We(0,0,0),C=0,P=!1,k=null,G=null,O=null,Y=null,re=null,ne=r.getParameter(r.MAX_COMBINED_TEXTURE_IMAGE_UNITS),ee=!1,ie=0,ce=r.getParameter(r.VERSION);ce.indexOf("WebGL")!==-1?(ie=parseFloat(/^WebGL (\d)/.exec(ce)[1]),ee=ie>=1):ce.indexOf("OpenGL ES")!==-1&&(ie=parseFloat(/^OpenGL ES (\d)/.exec(ce)[1]),ee=ie>=2);let ue=null,oe={},ve=r.getParameter(r.SCISSOR_BOX),Se=r.getParameter(r.VIEWPORT),ke=new Qt().fromArray(ve),Fe=new Qt().fromArray(Se);function me(R,F,K,Q){let Me=new Uint8Array(4),ge=r.createTexture();r.bindTexture(R,ge),r.texParameteri(R,r.TEXTURE_MIN_FILTER,r.NEAREST),r.texParameteri(R,r.TEXTURE_MAG_FILTER,r.NEAREST);for(let $=0;$<K;$++)R===r.TEXTURE_3D||R===r.TEXTURE_2D_ARRAY?r.texImage3D(F,0,r.RGBA,1,1,Q,0,r.RGBA,r.UNSIGNED_BYTE,Me):r.texImage2D(F+$,0,r.RGBA,1,1,0,r.RGBA,r.UNSIGNED_BYTE,Me);return ge}let Te={};function Le(R){o[R]!==!0&&(r.enable(R),o[R]=!0)}function Ne(R){o[R]!==!1&&(r.disable(R),o[R]=!1)}Te[r.TEXTURE_2D]=me(r.TEXTURE_2D,r.TEXTURE_2D,1),Te[r.TEXTURE_CUBE_MAP]=me(r.TEXTURE_CUBE_MAP,r.TEXTURE_CUBE_MAP_POSITIVE_X,6),Te[r.TEXTURE_2D_ARRAY]=me(r.TEXTURE_2D_ARRAY,r.TEXTURE_2D_ARRAY,1,1),Te[r.TEXTURE_3D]=me(r.TEXTURE_3D,r.TEXTURE_3D,1,1),t.setClear(0,0,0,1),n.setClear(1),i.setClear(0),Le(r.DEPTH_TEST),n.setFunc(qc),I(!1),te(Cu),Le(r.CULL_FACE),D(Ji);let Je={[Sa]:r.FUNC_ADD,[Df]:r.FUNC_SUBTRACT,[Uf]:r.FUNC_REVERSE_SUBTRACT};Je[Nf]=r.MIN,Je[Of]=r.MAX;let Xe={[Ff]:r.ZERO,[Bf]:r.ONE,[zf]:r.SRC_COLOR,[Hf]:r.SRC_ALPHA,[qf]:r.SRC_ALPHA_SATURATE,[jf]:r.DST_COLOR,[Vf]:r.DST_ALPHA,[kf]:r.ONE_MINUS_SRC_COLOR,[Gf]:r.ONE_MINUS_SRC_ALPHA,[Xf]:r.ONE_MINUS_DST_COLOR,[Wf]:r.ONE_MINUS_DST_ALPHA,[Yf]:r.CONSTANT_COLOR,[Zf]:r.ONE_MINUS_CONSTANT_COLOR,[Jf]:r.CONSTANT_ALPHA,[Kf]:r.ONE_MINUS_CONSTANT_ALPHA};function D(R,F,K,Q,Me,ge,$,pe,xe,ye){if(R!==Ji){if(v===!1&&(Le(r.BLEND),v=!0),R===Lf)Me=Me||F,ge=ge||K,$=$||Q,F===M&&Me===f||(r.blendEquationSeparate(Je[F],Je[Me]),M=F,f=Me),K===x&&Q===u&&ge===g&&$===E||(r.blendFuncSeparate(Xe[K],Xe[Q],Xe[ge],Xe[$]),x=K,u=Q,g=ge,E=$),pe.equals(T)!==!1&&xe===C||(r.blendColor(pe.r,pe.g,pe.b,xe),T.copy(pe),C=xe),_=R,P=!1;else if(R!==_||ye!==P){if(M===Sa&&f===Sa||(r.blendEquation(r.FUNC_ADD),M=Sa,f=Sa),ye)switch(R){case Ho:r.blendFuncSeparate(r.ONE,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case vs:r.blendFunc(r.ONE,r.ONE);break;case Ru:r.blendFuncSeparate(r.ZERO,r.ONE_MINUS_SRC_COLOR,r.ZERO,r.ONE);break;case Pu:r.blendFuncSeparate(r.DST_COLOR,r.ONE_MINUS_SRC_ALPHA,r.ZERO,r.ONE);break;default:gt("WebGLState: Invalid blending: ",R)}else switch(R){case Ho:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE_MINUS_SRC_ALPHA,r.ONE,r.ONE_MINUS_SRC_ALPHA);break;case vs:r.blendFuncSeparate(r.SRC_ALPHA,r.ONE,r.ONE,r.ONE);break;case Ru:gt("WebGLState: SubtractiveBlending requires material.premultipliedAlpha = true");break;case Pu:gt("WebGLState: MultiplyBlending requires material.premultipliedAlpha = true");break;default:gt("WebGLState: Invalid blending: ",R)}x=null,u=null,g=null,E=null,T.set(0,0,0),C=0,_=R,P=ye}}else v===!0&&(Ne(r.BLEND),v=!1)}function I(R){k!==R&&(R?r.frontFace(r.CW):r.frontFace(r.CCW),k=R)}function te(R){R!==Rf?(Le(r.CULL_FACE),R!==G&&(R===Cu?r.cullFace(r.BACK):R===Pf?r.cullFace(r.FRONT):r.cullFace(r.FRONT_AND_BACK))):Ne(r.CULL_FACE),G=R}function W(R,F,K){R?(Le(r.POLYGON_OFFSET_FILL),Y===F&&re===K||(Y=F,re=K,n.getReversed()&&(F=-F),r.polygonOffset(F,K))):Ne(r.POLYGON_OFFSET_FILL)}return{buffers:{color:t,depth:n,stencil:i},enable:Le,disable:Ne,bindFramebuffer:function(R,F){return c[R]!==F&&(r.bindFramebuffer(R,F),c[R]=F,R===r.DRAW_FRAMEBUFFER&&(c[r.FRAMEBUFFER]=F),R===r.FRAMEBUFFER&&(c[r.DRAW_FRAMEBUFFER]=F),!0)},drawBuffers:function(R,F){let K=d,Q=!1;if(R){K=l.get(F),K===void 0&&(K=[],l.set(F,K));let Me=R.textures;if(K.length!==Me.length||K[0]!==r.COLOR_ATTACHMENT0){for(let ge=0,$=Me.length;ge<$;ge++)K[ge]=r.COLOR_ATTACHMENT0+ge;K.length=Me.length,Q=!0}}else K[0]!==r.BACK&&(K[0]=r.BACK,Q=!0);Q&&r.drawBuffers(K)},useProgram:function(R){return p!==R&&(r.useProgram(R),p=R,!0)},setBlending:D,setMaterial:function(R,F){R.side===Yn?Ne(r.CULL_FACE):Le(r.CULL_FACE);let K=R.side===Qn;F&&(K=!K),I(K),R.blending===Ho&&R.transparent===!1?D(Ji):D(R.blending,R.blendEquation,R.blendSrc,R.blendDst,R.blendEquationAlpha,R.blendSrcAlpha,R.blendDstAlpha,R.blendColor,R.blendAlpha,R.premultipliedAlpha),n.setFunc(R.depthFunc),n.setTest(R.depthTest),n.setMask(R.depthWrite),t.setMask(R.colorWrite);let Q=R.stencilWrite;i.setTest(Q),Q&&(i.setMask(R.stencilWriteMask),i.setFunc(R.stencilFunc,R.stencilRef,R.stencilFuncMask),i.setOp(R.stencilFail,R.stencilZFail,R.stencilZPass)),W(R.polygonOffset,R.polygonOffsetFactor,R.polygonOffsetUnits),R.alphaToCoverage===!0?Le(r.SAMPLE_ALPHA_TO_COVERAGE):Ne(r.SAMPLE_ALPHA_TO_COVERAGE)},setFlipSided:I,setCullFace:te,setLineWidth:function(R){R!==O&&(ee&&r.lineWidth(R),O=R)},setPolygonOffset:W,setScissorTest:function(R){R?Le(r.SCISSOR_TEST):Ne(r.SCISSOR_TEST)},activeTexture:function(R){R===void 0&&(R=r.TEXTURE0+ne-1),ue!==R&&(r.activeTexture(R),ue=R)},bindTexture:function(R,F,K){K===void 0&&(K=ue===null?r.TEXTURE0+ne-1:ue);let Q=oe[K];Q===void 0&&(Q={type:void 0,texture:void 0},oe[K]=Q),Q.type===R&&Q.texture===F||(ue!==K&&(r.activeTexture(K),ue=K),r.bindTexture(R,F||Te[R]),Q.type=R,Q.texture=F)},unbindTexture:function(){let R=oe[ue];R!==void 0&&R.type!==void 0&&(r.bindTexture(R.type,null),R.type=void 0,R.texture=void 0)},compressedTexImage2D:function(){try{r.compressedTexImage2D(...arguments)}catch(R){gt("WebGLState:",R)}},compressedTexImage3D:function(){try{r.compressedTexImage3D(...arguments)}catch(R){gt("WebGLState:",R)}},texImage2D:function(){try{r.texImage2D(...arguments)}catch(R){gt("WebGLState:",R)}},texImage3D:function(){try{r.texImage3D(...arguments)}catch(R){gt("WebGLState:",R)}},updateUBOMapping:function(R,F){let K=a.get(F);K===void 0&&(K=new WeakMap,a.set(F,K));let Q=K.get(R);Q===void 0&&(Q=r.getUniformBlockIndex(F,R.name),K.set(R,Q))},uniformBlockBinding:function(R,F){let K=a.get(F).get(R);s.get(F)!==K&&(r.uniformBlockBinding(F,K,R.__bindingPointIndex),s.set(F,K))},texStorage2D:function(){try{r.texStorage2D(...arguments)}catch(R){gt("WebGLState:",R)}},texStorage3D:function(){try{r.texStorage3D(...arguments)}catch(R){gt("WebGLState:",R)}},texSubImage2D:function(){try{r.texSubImage2D(...arguments)}catch(R){gt("WebGLState:",R)}},texSubImage3D:function(){try{r.texSubImage3D(...arguments)}catch(R){gt("WebGLState:",R)}},compressedTexSubImage2D:function(){try{r.compressedTexSubImage2D(...arguments)}catch(R){gt("WebGLState:",R)}},compressedTexSubImage3D:function(){try{r.compressedTexSubImage3D(...arguments)}catch(R){gt("WebGLState:",R)}},scissor:function(R){ke.equals(R)===!1&&(r.scissor(R.x,R.y,R.z,R.w),ke.copy(R))},viewport:function(R){Fe.equals(R)===!1&&(r.viewport(R.x,R.y,R.z,R.w),Fe.copy(R))},reset:function(){r.disable(r.BLEND),r.disable(r.CULL_FACE),r.disable(r.DEPTH_TEST),r.disable(r.POLYGON_OFFSET_FILL),r.disable(r.SCISSOR_TEST),r.disable(r.STENCIL_TEST),r.disable(r.SAMPLE_ALPHA_TO_COVERAGE),r.blendEquation(r.FUNC_ADD),r.blendFunc(r.ONE,r.ZERO),r.blendFuncSeparate(r.ONE,r.ZERO,r.ONE,r.ZERO),r.blendColor(0,0,0,0),r.colorMask(!0,!0,!0,!0),r.clearColor(0,0,0,0),r.depthMask(!0),r.depthFunc(r.LESS),n.setReversed(!1),r.clearDepth(1),r.stencilMask(4294967295),r.stencilFunc(r.ALWAYS,0,4294967295),r.stencilOp(r.KEEP,r.KEEP,r.KEEP),r.clearStencil(0),r.cullFace(r.BACK),r.frontFace(r.CCW),r.polygonOffset(0,0),r.activeTexture(r.TEXTURE0),r.bindFramebuffer(r.FRAMEBUFFER,null),r.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),r.bindFramebuffer(r.READ_FRAMEBUFFER,null),r.useProgram(null),r.lineWidth(1),r.scissor(0,0,r.canvas.width,r.canvas.height),r.viewport(0,0,r.canvas.width,r.canvas.height),o={},ue=null,oe={},c={},l=new WeakMap,d=[],p=null,v=!1,_=null,M=null,x=null,u=null,f=null,g=null,E=null,T=new We(0,0,0),C=0,P=!1,k=null,G=null,O=null,Y=null,re=null,ke.set(0,0,r.canvas.width,r.canvas.height),Fe.set(0,0,r.canvas.width,r.canvas.height),t.reset(),n.reset(),i.reset()}}}function j1(r,e,t,n,i,s,a){let o=e.has("WEBGL_multisampled_render_to_texture")?e.get("WEBGL_multisampled_render_to_texture"):null,c=typeof navigator<"u"&&/OculusBrowser/g.test(navigator.userAgent),l=new Ue,d=new WeakMap,p,v=new WeakMap,_=!1;try{_=typeof OffscreenCanvas<"u"&&new OffscreenCanvas(1,1).getContext("2d")!==null}catch{}function M(D,I){return _?new OffscreenCanvas(D,I):ca("canvas")}function x(D,I,te){let W=1,R=Xe(D);if((R.width>te||R.height>te)&&(W=te/Math.max(R.width,R.height)),W<1){if(typeof HTMLImageElement<"u"&&D instanceof HTMLImageElement||typeof HTMLCanvasElement<"u"&&D instanceof HTMLCanvasElement||typeof ImageBitmap<"u"&&D instanceof ImageBitmap||typeof VideoFrame<"u"&&D instanceof VideoFrame){let F=Math.floor(W*R.width),K=Math.floor(W*R.height);p===void 0&&(p=M(F,K));let Q=I?M(F,K):p;return Q.width=F,Q.height=K,Q.getContext("2d").drawImage(D,0,0,F,K),dt("WebGLRenderer: Texture has been resized from ("+R.width+"x"+R.height+") to ("+F+"x"+K+")."),Q}return"data"in D&&dt("WebGLRenderer: Image in DataTexture is too big ("+R.width+"x"+R.height+")."),D}return D}function u(D){return D.generateMipmaps}function f(D){r.generateMipmap(D)}function g(D){return D.isWebGLCubeRenderTarget?r.TEXTURE_CUBE_MAP:D.isWebGL3DRenderTarget?r.TEXTURE_3D:D.isWebGLArrayRenderTarget||D.isCompressedArrayTexture?r.TEXTURE_2D_ARRAY:r.TEXTURE_2D}function E(D,I,te,W,R=!1){if(D!==null){if(r[D]!==void 0)return r[D];dt("WebGLRenderer: Attempt to use non-existing WebGL internal format '"+D+"'")}let F=I;if(I===r.RED&&(te===r.FLOAT&&(F=r.R32F),te===r.HALF_FLOAT&&(F=r.R16F),te===r.UNSIGNED_BYTE&&(F=r.R8)),I===r.RED_INTEGER&&(te===r.UNSIGNED_BYTE&&(F=r.R8UI),te===r.UNSIGNED_SHORT&&(F=r.R16UI),te===r.UNSIGNED_INT&&(F=r.R32UI),te===r.BYTE&&(F=r.R8I),te===r.SHORT&&(F=r.R16I),te===r.INT&&(F=r.R32I)),I===r.RG&&(te===r.FLOAT&&(F=r.RG32F),te===r.HALF_FLOAT&&(F=r.RG16F),te===r.UNSIGNED_BYTE&&(F=r.RG8)),I===r.RG_INTEGER&&(te===r.UNSIGNED_BYTE&&(F=r.RG8UI),te===r.UNSIGNED_SHORT&&(F=r.RG16UI),te===r.UNSIGNED_INT&&(F=r.RG32UI),te===r.BYTE&&(F=r.RG8I),te===r.SHORT&&(F=r.RG16I),te===r.INT&&(F=r.RG32I)),I===r.RGB_INTEGER&&(te===r.UNSIGNED_BYTE&&(F=r.RGB8UI),te===r.UNSIGNED_SHORT&&(F=r.RGB16UI),te===r.UNSIGNED_INT&&(F=r.RGB32UI),te===r.BYTE&&(F=r.RGB8I),te===r.SHORT&&(F=r.RGB16I),te===r.INT&&(F=r.RGB32I)),I===r.RGBA_INTEGER&&(te===r.UNSIGNED_BYTE&&(F=r.RGBA8UI),te===r.UNSIGNED_SHORT&&(F=r.RGBA16UI),te===r.UNSIGNED_INT&&(F=r.RGBA32UI),te===r.BYTE&&(F=r.RGBA8I),te===r.SHORT&&(F=r.RGBA16I),te===r.INT&&(F=r.RGBA32I)),I===r.RGB&&(te===r.UNSIGNED_INT_5_9_9_9_REV&&(F=r.RGB9_E5),te===r.UNSIGNED_INT_10F_11F_11F_REV&&(F=r.R11F_G11F_B10F)),I===r.RGBA){let K=R?ho:Ft.getTransfer(W);te===r.FLOAT&&(F=r.RGBA32F),te===r.HALF_FLOAT&&(F=r.RGBA16F),te===r.UNSIGNED_BYTE&&(F=K===qt?r.SRGB8_ALPHA8:r.RGBA8),te===r.UNSIGNED_SHORT_4_4_4_4&&(F=r.RGBA4),te===r.UNSIGNED_SHORT_5_5_5_1&&(F=r.RGB5_A1)}return F!==r.R16F&&F!==r.R32F&&F!==r.RG16F&&F!==r.RG32F&&F!==r.RGBA16F&&F!==r.RGBA32F||e.get("EXT_color_buffer_float"),F}function T(D,I){let te;return D?I===null||I===Ui||I===wa?te=r.DEPTH24_STENCIL8:I===Ei?te=r.DEPTH32F_STENCIL8:I===Ta&&(te=r.DEPTH24_STENCIL8,dt("DepthTexture: 16 bit depth attachment is not supported with stencil. Using 24-bit attachment.")):I===null||I===Ui||I===wa?te=r.DEPTH_COMPONENT24:I===Ei?te=r.DEPTH_COMPONENT32F:I===Ta&&(te=r.DEPTH_COMPONENT16),te}function C(D,I){return u(D)===!0||D.isFramebufferTexture&&D.minFilter!==bi&&D.minFilter!==En?Math.log2(Math.max(I.width,I.height))+1:D.mipmaps!==void 0&&D.mipmaps.length>0?D.mipmaps.length:D.isCompressedTexture&&Array.isArray(D.image)?I.mipmaps.length:1}function P(D){let I=D.target;I.removeEventListener("dispose",P),function(te){let W=n.get(te);if(W.__webglInit===void 0)return;let R=te.source,F=v.get(R);if(F){let K=F[W.__cacheKey];K.usedTimes--,K.usedTimes===0&&G(te),Object.keys(F).length===0&&v.delete(R)}n.remove(te)}(I),I.isVideoTexture&&d.delete(I)}function k(D){let I=D.target;I.removeEventListener("dispose",k),function(te){let W=n.get(te);if(te.depthTexture&&(te.depthTexture.dispose(),n.remove(te.depthTexture)),te.isWebGLCubeRenderTarget)for(let F=0;F<6;F++){if(Array.isArray(W.__webglFramebuffer[F]))for(let K=0;K<W.__webglFramebuffer[F].length;K++)r.deleteFramebuffer(W.__webglFramebuffer[F][K]);else r.deleteFramebuffer(W.__webglFramebuffer[F]);W.__webglDepthbuffer&&r.deleteRenderbuffer(W.__webglDepthbuffer[F])}else{if(Array.isArray(W.__webglFramebuffer))for(let F=0;F<W.__webglFramebuffer.length;F++)r.deleteFramebuffer(W.__webglFramebuffer[F]);else r.deleteFramebuffer(W.__webglFramebuffer);if(W.__webglDepthbuffer&&r.deleteRenderbuffer(W.__webglDepthbuffer),W.__webglMultisampledFramebuffer&&r.deleteFramebuffer(W.__webglMultisampledFramebuffer),W.__webglColorRenderbuffer)for(let F=0;F<W.__webglColorRenderbuffer.length;F++)W.__webglColorRenderbuffer[F]&&r.deleteRenderbuffer(W.__webglColorRenderbuffer[F]);W.__webglDepthRenderbuffer&&r.deleteRenderbuffer(W.__webglDepthRenderbuffer)}let R=te.textures;for(let F=0,K=R.length;F<K;F++){let Q=n.get(R[F]);Q.__webglTexture&&(r.deleteTexture(Q.__webglTexture),a.memory.textures--),n.remove(R[F])}n.remove(te)}(I)}function G(D){let I=n.get(D);r.deleteTexture(I.__webglTexture);let te=D.source;delete v.get(te)[I.__cacheKey],a.memory.textures--}let O=0;function Y(D,I){let te=n.get(D);if(D.isVideoTexture&&function(W){let R=a.render.frame;d.get(W)!==R&&(d.set(W,R),W.update())}(D),D.isRenderTargetTexture===!1&&D.isExternalTexture!==!0&&D.version>0&&te.__version!==D.version){let W=D.image;if(W===null)dt("WebGLRenderer: Texture marked for update but no image data found.");else{if(W.complete!==!1)return void oe(te,D,I);dt("WebGLRenderer: Texture marked for update but image is incomplete")}}else D.isExternalTexture&&(te.__webglTexture=D.sourceTexture?D.sourceTexture:null);t.bindTexture(r.TEXTURE_2D,te.__webglTexture,r.TEXTURE0+I)}let re={[oa]:r.REPEAT,[Hr]:r.CLAMP_TO_EDGE,[ec]:r.MIRRORED_REPEAT},ne={[bi]:r.NEAREST,[tm]:r.NEAREST_MIPMAP_NEAREST,[Wo]:r.NEAREST_MIPMAP_LINEAR,[En]:r.LINEAR,[Jc]:r.LINEAR_MIPMAP_NEAREST,[xs]:r.LINEAR_MIPMAP_LINEAR},ee={[am]:r.NEVER,[um]:r.ALWAYS,[om]:r.LESS,[ah]:r.LEQUAL,[lm]:r.EQUAL,[oh]:r.GEQUAL,[cm]:r.GREATER,[hm]:r.NOTEQUAL};function ie(D,I){if(I.type!==Ei||e.has("OES_texture_float_linear")!==!1||I.magFilter!==En&&I.magFilter!==Jc&&I.magFilter!==Wo&&I.magFilter!==xs&&I.minFilter!==En&&I.minFilter!==Jc&&I.minFilter!==Wo&&I.minFilter!==xs||dt("WebGLRenderer: Unable to use linear filtering with floating point textures. OES_texture_float_linear not supported on this device."),r.texParameteri(D,r.TEXTURE_WRAP_S,re[I.wrapS]),r.texParameteri(D,r.TEXTURE_WRAP_T,re[I.wrapT]),D!==r.TEXTURE_3D&&D!==r.TEXTURE_2D_ARRAY||r.texParameteri(D,r.TEXTURE_WRAP_R,re[I.wrapR]),r.texParameteri(D,r.TEXTURE_MAG_FILTER,ne[I.magFilter]),r.texParameteri(D,r.TEXTURE_MIN_FILTER,ne[I.minFilter]),I.compareFunction&&(r.texParameteri(D,r.TEXTURE_COMPARE_MODE,r.COMPARE_REF_TO_TEXTURE),r.texParameteri(D,r.TEXTURE_COMPARE_FUNC,ee[I.compareFunction])),e.has("EXT_texture_filter_anisotropic")===!0){if(I.magFilter===bi||I.minFilter!==Wo&&I.minFilter!==xs||I.type===Ei&&e.has("OES_texture_float_linear")===!1)return;if(I.anisotropy>1||n.get(I).__currentAnisotropy){let te=e.get("EXT_texture_filter_anisotropic");r.texParameterf(D,te.TEXTURE_MAX_ANISOTROPY_EXT,Math.min(I.anisotropy,i.getMaxAnisotropy())),n.get(I).__currentAnisotropy=I.anisotropy}}}function ce(D,I){let te=!1;D.__webglInit===void 0&&(D.__webglInit=!0,I.addEventListener("dispose",P));let W=I.source,R=v.get(W);R===void 0&&(R={},v.set(W,R));let F=function(K){let Q=[];return Q.push(K.wrapS),Q.push(K.wrapT),Q.push(K.wrapR||0),Q.push(K.magFilter),Q.push(K.minFilter),Q.push(K.anisotropy),Q.push(K.internalFormat),Q.push(K.format),Q.push(K.type),Q.push(K.generateMipmaps),Q.push(K.premultiplyAlpha),Q.push(K.flipY),Q.push(K.unpackAlignment),Q.push(K.colorSpace),Q.join()}(I);if(F!==D.__cacheKey){R[F]===void 0&&(R[F]={texture:r.createTexture(),usedTimes:0},a.memory.textures++,te=!0),R[F].usedTimes++;let K=R[D.__cacheKey];K!==void 0&&(R[D.__cacheKey].usedTimes--,K.usedTimes===0&&G(I)),D.__cacheKey=F,D.__webglTexture=R[F].texture}return te}function ue(D,I,te){return Math.floor(Math.floor(D/te)/I)}function oe(D,I,te){let W=r.TEXTURE_2D;(I.isDataArrayTexture||I.isCompressedArrayTexture)&&(W=r.TEXTURE_2D_ARRAY),I.isData3DTexture&&(W=r.TEXTURE_3D);let R=ce(D,I),F=I.source;t.bindTexture(W,D.__webglTexture,r.TEXTURE0+te);let K=n.get(F);if(F.version!==K.__version||R===!0){t.activeTexture(r.TEXTURE0+te);let Q=Ft.getPrimaries(Ft.workingColorSpace),Me=I.colorSpace===Ms?null:Ft.getPrimaries(I.colorSpace),ge=I.colorSpace===Ms||Q===Me?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,I.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,I.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,I.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,ge);let $=x(I.image,!1,i.maxTextureSize);$=Je(I,$);let pe=s.convert(I.format,I.colorSpace),xe=s.convert(I.type),ye,we=E(I.internalFormat,pe,xe,I.colorSpace,I.isVideoTexture);ie(W,I);let Oe=I.mipmaps,Ye=I.isVideoTexture!==!0,A=K.__version===void 0||R===!0,he=F.dataReady,z=C(I,$);if(I.isDepthTexture)we=T(I.format===ys,I.type),A&&(Ye?t.texStorage2D(r.TEXTURE_2D,1,we,$.width,$.height):t.texImage2D(r.TEXTURE_2D,0,we,$.width,$.height,0,pe,xe,null));else if(I.isDataTexture)if(Oe.length>0){Ye&&A&&t.texStorage2D(r.TEXTURE_2D,z,we,Oe[0].width,Oe[0].height);for(let q=0,Z=Oe.length;q<Z;q++)ye=Oe[q],Ye?he&&t.texSubImage2D(r.TEXTURE_2D,q,0,0,ye.width,ye.height,pe,xe,ye.data):t.texImage2D(r.TEXTURE_2D,q,we,ye.width,ye.height,0,pe,xe,ye.data);I.generateMipmaps=!1}else Ye?(A&&t.texStorage2D(r.TEXTURE_2D,z,we,$.width,$.height),he&&function(q,Z,J,ae){let B=q.updateRanges;if(B.length===0)t.texSubImage2D(r.TEXTURE_2D,0,0,0,Z.width,Z.height,J,ae,Z.data);else{B.sort((De,it)=>De.start-it.start);let be=0;for(let De=1;De<B.length;De++){let it=B[be],_t=B[De],an=it.start+it.count,X=ue(_t.start,Z.width,4),mt=ue(it.start,Z.width,4);_t.start<=an+1&&X===mt&&ue(_t.start+_t.count-1,Z.width,4)===X?it.count=Math.max(it.count,_t.start+_t.count-it.start):(++be,B[be]=_t)}B.length=be+1;let Ie=r.getParameter(r.UNPACK_ROW_LENGTH),Ce=r.getParameter(r.UNPACK_SKIP_PIXELS),He=r.getParameter(r.UNPACK_SKIP_ROWS);r.pixelStorei(r.UNPACK_ROW_LENGTH,Z.width);for(let De=0,it=B.length;De<it;De++){let _t=B[De],an=Math.floor(_t.start/4),X=Math.ceil(_t.count/4),mt=an%Z.width,ze=Math.floor(an/Z.width),b=X;r.pixelStorei(r.UNPACK_SKIP_PIXELS,mt),r.pixelStorei(r.UNPACK_SKIP_ROWS,ze),t.texSubImage2D(r.TEXTURE_2D,0,mt,ze,b,1,J,ae,Z.data)}q.clearUpdateRanges(),r.pixelStorei(r.UNPACK_ROW_LENGTH,Ie),r.pixelStorei(r.UNPACK_SKIP_PIXELS,Ce),r.pixelStorei(r.UNPACK_SKIP_ROWS,He)}}(I,$,pe,xe)):t.texImage2D(r.TEXTURE_2D,0,we,$.width,$.height,0,pe,xe,$.data);else if(I.isCompressedTexture)if(I.isCompressedArrayTexture){Ye&&A&&t.texStorage3D(r.TEXTURE_2D_ARRAY,z,we,Oe[0].width,Oe[0].height,$.depth);for(let q=0,Z=Oe.length;q<Z;q++)if(ye=Oe[q],I.format!==Ni)if(pe!==null)if(Ye){if(he)if(I.layerUpdates.size>0){let J=Ud(ye.width,ye.height,I.format,I.type);for(let ae of I.layerUpdates){let B=ye.data.subarray(ae*J/ye.data.BYTES_PER_ELEMENT,(ae+1)*J/ye.data.BYTES_PER_ELEMENT);t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,q,0,0,ae,ye.width,ye.height,1,pe,B)}I.clearLayerUpdates()}else t.compressedTexSubImage3D(r.TEXTURE_2D_ARRAY,q,0,0,0,ye.width,ye.height,$.depth,pe,ye.data)}else t.compressedTexImage3D(r.TEXTURE_2D_ARRAY,q,we,ye.width,ye.height,$.depth,0,ye.data,0,0);else dt("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()");else Ye?he&&t.texSubImage3D(r.TEXTURE_2D_ARRAY,q,0,0,0,ye.width,ye.height,$.depth,pe,xe,ye.data):t.texImage3D(r.TEXTURE_2D_ARRAY,q,we,ye.width,ye.height,$.depth,0,pe,xe,ye.data)}else{Ye&&A&&t.texStorage2D(r.TEXTURE_2D,z,we,Oe[0].width,Oe[0].height);for(let q=0,Z=Oe.length;q<Z;q++)ye=Oe[q],I.format!==Ni?pe!==null?Ye?he&&t.compressedTexSubImage2D(r.TEXTURE_2D,q,0,0,ye.width,ye.height,pe,ye.data):t.compressedTexImage2D(r.TEXTURE_2D,q,we,ye.width,ye.height,0,ye.data):dt("WebGLRenderer: Attempt to load unsupported compressed texture format in .uploadTexture()"):Ye?he&&t.texSubImage2D(r.TEXTURE_2D,q,0,0,ye.width,ye.height,pe,xe,ye.data):t.texImage2D(r.TEXTURE_2D,q,we,ye.width,ye.height,0,pe,xe,ye.data)}else if(I.isDataArrayTexture)if(Ye){if(A&&t.texStorage3D(r.TEXTURE_2D_ARRAY,z,we,$.width,$.height,$.depth),he)if(I.layerUpdates.size>0){let q=Ud($.width,$.height,I.format,I.type);for(let Z of I.layerUpdates){let J=$.data.subarray(Z*q/$.data.BYTES_PER_ELEMENT,(Z+1)*q/$.data.BYTES_PER_ELEMENT);t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,Z,$.width,$.height,1,pe,xe,J)}I.clearLayerUpdates()}else t.texSubImage3D(r.TEXTURE_2D_ARRAY,0,0,0,0,$.width,$.height,$.depth,pe,xe,$.data)}else t.texImage3D(r.TEXTURE_2D_ARRAY,0,we,$.width,$.height,$.depth,0,pe,xe,$.data);else if(I.isData3DTexture)Ye?(A&&t.texStorage3D(r.TEXTURE_3D,z,we,$.width,$.height,$.depth),he&&t.texSubImage3D(r.TEXTURE_3D,0,0,0,0,$.width,$.height,$.depth,pe,xe,$.data)):t.texImage3D(r.TEXTURE_3D,0,we,$.width,$.height,$.depth,0,pe,xe,$.data);else if(I.isFramebufferTexture){if(A)if(Ye)t.texStorage2D(r.TEXTURE_2D,z,we,$.width,$.height);else{let q=$.width,Z=$.height;for(let J=0;J<z;J++)t.texImage2D(r.TEXTURE_2D,J,we,q,Z,0,pe,xe,null),q>>=1,Z>>=1}}else if(Oe.length>0){if(Ye&&A){let q=Xe(Oe[0]);t.texStorage2D(r.TEXTURE_2D,z,we,q.width,q.height)}for(let q=0,Z=Oe.length;q<Z;q++)ye=Oe[q],Ye?he&&t.texSubImage2D(r.TEXTURE_2D,q,0,0,pe,xe,ye):t.texImage2D(r.TEXTURE_2D,q,we,pe,xe,ye);I.generateMipmaps=!1}else if(Ye){if(A){let q=Xe($);t.texStorage2D(r.TEXTURE_2D,z,we,q.width,q.height)}he&&t.texSubImage2D(r.TEXTURE_2D,0,0,0,pe,xe,$)}else t.texImage2D(r.TEXTURE_2D,0,we,pe,xe,$);u(I)&&f(W),K.__version=F.version,I.onUpdate&&I.onUpdate(I)}D.__version=I.version}function ve(D,I,te,W,R,F){let K=s.convert(te.format,te.colorSpace),Q=s.convert(te.type),Me=E(te.internalFormat,K,Q,te.colorSpace),ge=n.get(I),$=n.get(te);if($.__renderTarget=I,!ge.__hasExternalTextures){let pe=Math.max(1,I.width>>F),xe=Math.max(1,I.height>>F);R===r.TEXTURE_3D||R===r.TEXTURE_2D_ARRAY?t.texImage3D(R,F,Me,pe,xe,I.depth,0,K,Q,null):t.texImage2D(R,F,Me,pe,xe,0,K,Q,null)}t.bindFramebuffer(r.FRAMEBUFFER,D),Ne(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,W,R,$.__webglTexture,0,Le(I)):(R===r.TEXTURE_2D||R>=r.TEXTURE_CUBE_MAP_POSITIVE_X&&R<=r.TEXTURE_CUBE_MAP_NEGATIVE_Z)&&r.framebufferTexture2D(r.FRAMEBUFFER,W,R,$.__webglTexture,F),t.bindFramebuffer(r.FRAMEBUFFER,null)}function Se(D,I,te){if(r.bindRenderbuffer(r.RENDERBUFFER,D),I.depthBuffer){let W=I.depthTexture,R=W&&W.isDepthTexture?W.type:null,F=T(I.stencilBuffer,R),K=I.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;Ne(I)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Le(I),F,I.width,I.height):te?r.renderbufferStorageMultisample(r.RENDERBUFFER,Le(I),F,I.width,I.height):r.renderbufferStorage(r.RENDERBUFFER,F,I.width,I.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,K,r.RENDERBUFFER,D)}else{let W=I.textures;for(let R=0;R<W.length;R++){let F=W[R],K=s.convert(F.format,F.colorSpace),Q=s.convert(F.type),Me=E(F.internalFormat,K,Q,F.colorSpace);Ne(I)?o.renderbufferStorageMultisampleEXT(r.RENDERBUFFER,Le(I),Me,I.width,I.height):te?r.renderbufferStorageMultisample(r.RENDERBUFFER,Le(I),Me,I.width,I.height):r.renderbufferStorage(r.RENDERBUFFER,Me,I.width,I.height)}}r.bindRenderbuffer(r.RENDERBUFFER,null)}function ke(D,I,te){let W=I.isWebGLCubeRenderTarget===!0;if(t.bindFramebuffer(r.FRAMEBUFFER,D),!I.depthTexture||!I.depthTexture.isDepthTexture)throw new Error("renderTarget.depthTexture must be an instance of THREE.DepthTexture");let R=n.get(I.depthTexture);if(R.__renderTarget=I,R.__webglTexture&&I.depthTexture.image.width===I.width&&I.depthTexture.image.height===I.height||(I.depthTexture.image.width=I.width,I.depthTexture.image.height=I.height,I.depthTexture.needsUpdate=!0),W){if(R.__webglInit===void 0&&(R.__webglInit=!0,I.depthTexture.addEventListener("dispose",P)),R.__webglTexture===void 0){R.__webglTexture=r.createTexture(),t.bindTexture(r.TEXTURE_CUBE_MAP,R.__webglTexture),ie(r.TEXTURE_CUBE_MAP,I.depthTexture);let ge=s.convert(I.depthTexture.format),$=s.convert(I.depthTexture.type),pe;I.depthTexture.format===Jr?pe=r.DEPTH_COMPONENT24:I.depthTexture.format===ys&&(pe=r.DEPTH24_STENCIL8);for(let xe=0;xe<6;xe++)r.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+xe,0,pe,I.width,I.height,0,ge,$,null)}}else Y(I.depthTexture,0);let F=R.__webglTexture,K=Le(I),Q=W?r.TEXTURE_CUBE_MAP_POSITIVE_X+te:r.TEXTURE_2D,Me=I.depthTexture.format===ys?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;if(I.depthTexture.format===Jr)Ne(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,Me,Q,F,0,K):r.framebufferTexture2D(r.FRAMEBUFFER,Me,Q,F,0);else{if(I.depthTexture.format!==ys)throw new Error("Unknown depthTexture format");Ne(I)?o.framebufferTexture2DMultisampleEXT(r.FRAMEBUFFER,Me,Q,F,0,K):r.framebufferTexture2D(r.FRAMEBUFFER,Me,Q,F,0)}}function Fe(D){let I=n.get(D),te=D.isWebGLCubeRenderTarget===!0;if(I.__boundDepthTexture!==D.depthTexture){let W=D.depthTexture;if(I.__depthDisposeCallback&&I.__depthDisposeCallback(),W){let R=()=>{delete I.__boundDepthTexture,delete I.__depthDisposeCallback,W.removeEventListener("dispose",R)};W.addEventListener("dispose",R),I.__depthDisposeCallback=R}I.__boundDepthTexture=W}if(D.depthTexture&&!I.__autoAllocateDepthBuffer)if(te)for(let W=0;W<6;W++)ke(I.__webglFramebuffer[W],D,W);else{let W=D.texture.mipmaps;W&&W.length>0?ke(I.__webglFramebuffer[0],D,0):ke(I.__webglFramebuffer,D,0)}else if(te){I.__webglDepthbuffer=[];for(let W=0;W<6;W++)if(t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer[W]),I.__webglDepthbuffer[W]===void 0)I.__webglDepthbuffer[W]=r.createRenderbuffer(),Se(I.__webglDepthbuffer[W],D,!1);else{let R=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,F=I.__webglDepthbuffer[W];r.bindRenderbuffer(r.RENDERBUFFER,F),r.framebufferRenderbuffer(r.FRAMEBUFFER,R,r.RENDERBUFFER,F)}}else{let W=D.texture.mipmaps;if(W&&W.length>0?t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer[0]):t.bindFramebuffer(r.FRAMEBUFFER,I.__webglFramebuffer),I.__webglDepthbuffer===void 0)I.__webglDepthbuffer=r.createRenderbuffer(),Se(I.__webglDepthbuffer,D,!1);else{let R=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,F=I.__webglDepthbuffer;r.bindRenderbuffer(r.RENDERBUFFER,F),r.framebufferRenderbuffer(r.FRAMEBUFFER,R,r.RENDERBUFFER,F)}}t.bindFramebuffer(r.FRAMEBUFFER,null)}let me=[],Te=[];function Le(D){return Math.min(i.maxSamples,D.samples)}function Ne(D){let I=n.get(D);return D.samples>0&&e.has("WEBGL_multisampled_render_to_texture")===!0&&I.__useRenderToTexture!==!1}function Je(D,I){let te=D.colorSpace,W=D.format,R=D.type;return D.isCompressedTexture===!0||D.isVideoTexture===!0||te!==ls&&te!==Ms&&(Ft.getTransfer(te)===qt?W===Ni&&R===ui||dt("WebGLTextures: sRGB encoded textures have to use RGBAFormat and UnsignedByteType."):gt("WebGLTextures: Unsupported texture color space:",te)),I}function Xe(D){return typeof HTMLImageElement<"u"&&D instanceof HTMLImageElement?(l.width=D.naturalWidth||D.width,l.height=D.naturalHeight||D.height):typeof VideoFrame<"u"&&D instanceof VideoFrame?(l.width=D.displayWidth,l.height=D.displayHeight):(l.width=D.width,l.height=D.height),l}this.allocateTextureUnit=function(){let D=O;return D>=i.maxTextures&&dt("WebGLTextures: Trying to use "+D+" texture units while this GPU supports only "+i.maxTextures),O+=1,D},this.resetTextureUnits=function(){O=0},this.setTexture2D=Y,this.setTexture2DArray=function(D,I){let te=n.get(D);D.isRenderTargetTexture===!1&&D.version>0&&te.__version!==D.version?oe(te,D,I):(D.isExternalTexture&&(te.__webglTexture=D.sourceTexture?D.sourceTexture:null),t.bindTexture(r.TEXTURE_2D_ARRAY,te.__webglTexture,r.TEXTURE0+I))},this.setTexture3D=function(D,I){let te=n.get(D);D.isRenderTargetTexture===!1&&D.version>0&&te.__version!==D.version?oe(te,D,I):t.bindTexture(r.TEXTURE_3D,te.__webglTexture,r.TEXTURE0+I)},this.setTextureCube=function(D,I){let te=n.get(D);D.isCubeDepthTexture!==!0&&D.version>0&&te.__version!==D.version?function(W,R,F){if(R.image.length!==6)return;let K=ce(W,R),Q=R.source;t.bindTexture(r.TEXTURE_CUBE_MAP,W.__webglTexture,r.TEXTURE0+F);let Me=n.get(Q);if(Q.version!==Me.__version||K===!0){t.activeTexture(r.TEXTURE0+F);let ge=Ft.getPrimaries(Ft.workingColorSpace),$=R.colorSpace===Ms?null:Ft.getPrimaries(R.colorSpace),pe=R.colorSpace===Ms||ge===$?r.NONE:r.BROWSER_DEFAULT_WEBGL;r.pixelStorei(r.UNPACK_FLIP_Y_WEBGL,R.flipY),r.pixelStorei(r.UNPACK_PREMULTIPLY_ALPHA_WEBGL,R.premultiplyAlpha),r.pixelStorei(r.UNPACK_ALIGNMENT,R.unpackAlignment),r.pixelStorei(r.UNPACK_COLORSPACE_CONVERSION_WEBGL,pe);let xe=R.isCompressedTexture||R.image[0].isCompressedTexture,ye=R.image[0]&&R.image[0].isDataTexture,we=[];for(let B=0;B<6;B++)we[B]=xe||ye?ye?R.image[B].image:R.image[B]:x(R.image[B],!0,i.maxCubemapSize),we[B]=Je(R,we[B]);let Oe=we[0],Ye=s.convert(R.format,R.colorSpace),A=s.convert(R.type),he=E(R.internalFormat,Ye,A,R.colorSpace),z=R.isVideoTexture!==!0,q=Me.__version===void 0||K===!0,Z=Q.dataReady,J,ae=C(R,Oe);if(ie(r.TEXTURE_CUBE_MAP,R),xe){z&&q&&t.texStorage2D(r.TEXTURE_CUBE_MAP,ae,he,Oe.width,Oe.height);for(let B=0;B<6;B++){J=we[B].mipmaps;for(let be=0;be<J.length;be++){let Ie=J[be];R.format!==Ni?Ye!==null?z?Z&&t.compressedTexSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,be,0,0,Ie.width,Ie.height,Ye,Ie.data):t.compressedTexImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,be,he,Ie.width,Ie.height,0,Ie.data):dt("WebGLRenderer: Attempt to load unsupported compressed texture format in .setTextureCube()"):z?Z&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,be,0,0,Ie.width,Ie.height,Ye,A,Ie.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,be,he,Ie.width,Ie.height,0,Ye,A,Ie.data)}}}else{if(J=R.mipmaps,z&&q){J.length>0&&ae++;let B=Xe(we[0]);t.texStorage2D(r.TEXTURE_CUBE_MAP,ae,he,B.width,B.height)}for(let B=0;B<6;B++)if(ye){z?Z&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,0,0,0,we[B].width,we[B].height,Ye,A,we[B].data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,0,he,we[B].width,we[B].height,0,Ye,A,we[B].data);for(let be=0;be<J.length;be++){let Ie=J[be].image[B].image;z?Z&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,be+1,0,0,Ie.width,Ie.height,Ye,A,Ie.data):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,be+1,he,Ie.width,Ie.height,0,Ye,A,Ie.data)}}else{z?Z&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,0,0,0,Ye,A,we[B]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,0,he,Ye,A,we[B]);for(let be=0;be<J.length;be++){let Ie=J[be];z?Z&&t.texSubImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,be+1,0,0,Ye,A,Ie.image[B]):t.texImage2D(r.TEXTURE_CUBE_MAP_POSITIVE_X+B,be+1,he,Ye,A,Ie.image[B])}}}u(R)&&f(r.TEXTURE_CUBE_MAP),Me.__version=Q.version,R.onUpdate&&R.onUpdate(R)}W.__version=R.version}(te,D,I):t.bindTexture(r.TEXTURE_CUBE_MAP,te.__webglTexture,r.TEXTURE0+I)},this.rebindTextures=function(D,I,te){let W=n.get(D);I!==void 0&&ve(W.__webglFramebuffer,D,D.texture,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,0),te!==void 0&&Fe(D)},this.setupRenderTarget=function(D){let I=D.texture,te=n.get(D),W=n.get(I);D.addEventListener("dispose",k);let R=D.textures,F=D.isWebGLCubeRenderTarget===!0,K=R.length>1;if(K||(W.__webglTexture===void 0&&(W.__webglTexture=r.createTexture()),W.__version=I.version,a.memory.textures++),F){te.__webglFramebuffer=[];for(let Q=0;Q<6;Q++)if(I.mipmaps&&I.mipmaps.length>0){te.__webglFramebuffer[Q]=[];for(let Me=0;Me<I.mipmaps.length;Me++)te.__webglFramebuffer[Q][Me]=r.createFramebuffer()}else te.__webglFramebuffer[Q]=r.createFramebuffer()}else{if(I.mipmaps&&I.mipmaps.length>0){te.__webglFramebuffer=[];for(let Q=0;Q<I.mipmaps.length;Q++)te.__webglFramebuffer[Q]=r.createFramebuffer()}else te.__webglFramebuffer=r.createFramebuffer();if(K)for(let Q=0,Me=R.length;Q<Me;Q++){let ge=n.get(R[Q]);ge.__webglTexture===void 0&&(ge.__webglTexture=r.createTexture(),a.memory.textures++)}if(D.samples>0&&Ne(D)===!1){te.__webglMultisampledFramebuffer=r.createFramebuffer(),te.__webglColorRenderbuffer=[],t.bindFramebuffer(r.FRAMEBUFFER,te.__webglMultisampledFramebuffer);for(let Q=0;Q<R.length;Q++){let Me=R[Q];te.__webglColorRenderbuffer[Q]=r.createRenderbuffer(),r.bindRenderbuffer(r.RENDERBUFFER,te.__webglColorRenderbuffer[Q]);let ge=s.convert(Me.format,Me.colorSpace),$=s.convert(Me.type),pe=E(Me.internalFormat,ge,$,Me.colorSpace,D.isXRRenderTarget===!0),xe=Le(D);r.renderbufferStorageMultisample(r.RENDERBUFFER,xe,pe,D.width,D.height),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+Q,r.RENDERBUFFER,te.__webglColorRenderbuffer[Q])}r.bindRenderbuffer(r.RENDERBUFFER,null),D.depthBuffer&&(te.__webglDepthRenderbuffer=r.createRenderbuffer(),Se(te.__webglDepthRenderbuffer,D,!0)),t.bindFramebuffer(r.FRAMEBUFFER,null)}}if(F){t.bindTexture(r.TEXTURE_CUBE_MAP,W.__webglTexture),ie(r.TEXTURE_CUBE_MAP,I);for(let Q=0;Q<6;Q++)if(I.mipmaps&&I.mipmaps.length>0)for(let Me=0;Me<I.mipmaps.length;Me++)ve(te.__webglFramebuffer[Q][Me],D,I,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+Q,Me);else ve(te.__webglFramebuffer[Q],D,I,r.COLOR_ATTACHMENT0,r.TEXTURE_CUBE_MAP_POSITIVE_X+Q,0);u(I)&&f(r.TEXTURE_CUBE_MAP),t.unbindTexture()}else if(K){for(let Q=0,Me=R.length;Q<Me;Q++){let ge=R[Q],$=n.get(ge),pe=r.TEXTURE_2D;(D.isWebGL3DRenderTarget||D.isWebGLArrayRenderTarget)&&(pe=D.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(pe,$.__webglTexture),ie(pe,ge),ve(te.__webglFramebuffer,D,ge,r.COLOR_ATTACHMENT0+Q,pe,0),u(ge)&&f(pe)}t.unbindTexture()}else{let Q=r.TEXTURE_2D;if((D.isWebGL3DRenderTarget||D.isWebGLArrayRenderTarget)&&(Q=D.isWebGL3DRenderTarget?r.TEXTURE_3D:r.TEXTURE_2D_ARRAY),t.bindTexture(Q,W.__webglTexture),ie(Q,I),I.mipmaps&&I.mipmaps.length>0)for(let Me=0;Me<I.mipmaps.length;Me++)ve(te.__webglFramebuffer[Me],D,I,r.COLOR_ATTACHMENT0,Q,Me);else ve(te.__webglFramebuffer,D,I,r.COLOR_ATTACHMENT0,Q,0);u(I)&&f(Q),t.unbindTexture()}D.depthBuffer&&Fe(D)},this.updateRenderTargetMipmap=function(D){let I=D.textures;for(let te=0,W=I.length;te<W;te++){let R=I[te];if(u(R)){let F=g(D),K=n.get(R).__webglTexture;t.bindTexture(F,K),f(F),t.unbindTexture()}}},this.updateMultisampleRenderTarget=function(D){if(D.samples>0){if(Ne(D)===!1){let I=D.textures,te=D.width,W=D.height,R=r.COLOR_BUFFER_BIT,F=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT,K=n.get(D),Q=I.length>1;if(Q)for(let ge=0;ge<I.length;ge++)t.bindFramebuffer(r.FRAMEBUFFER,K.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+ge,r.RENDERBUFFER,null),t.bindFramebuffer(r.FRAMEBUFFER,K.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+ge,r.TEXTURE_2D,null,0);t.bindFramebuffer(r.READ_FRAMEBUFFER,K.__webglMultisampledFramebuffer);let Me=D.texture.mipmaps;Me&&Me.length>0?t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglFramebuffer[0]):t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglFramebuffer);for(let ge=0;ge<I.length;ge++){if(D.resolveDepthBuffer&&(D.depthBuffer&&(R|=r.DEPTH_BUFFER_BIT),D.stencilBuffer&&D.resolveStencilBuffer&&(R|=r.STENCIL_BUFFER_BIT)),Q){r.framebufferRenderbuffer(r.READ_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.RENDERBUFFER,K.__webglColorRenderbuffer[ge]);let $=n.get(I[ge]).__webglTexture;r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0,r.TEXTURE_2D,$,0)}r.blitFramebuffer(0,0,te,W,0,0,te,W,R,r.NEAREST),c===!0&&(me.length=0,Te.length=0,me.push(r.COLOR_ATTACHMENT0+ge),D.depthBuffer&&D.resolveDepthBuffer===!1&&(me.push(F),Te.push(F),r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,Te)),r.invalidateFramebuffer(r.READ_FRAMEBUFFER,me))}if(t.bindFramebuffer(r.READ_FRAMEBUFFER,null),t.bindFramebuffer(r.DRAW_FRAMEBUFFER,null),Q)for(let ge=0;ge<I.length;ge++){t.bindFramebuffer(r.FRAMEBUFFER,K.__webglMultisampledFramebuffer),r.framebufferRenderbuffer(r.FRAMEBUFFER,r.COLOR_ATTACHMENT0+ge,r.RENDERBUFFER,K.__webglColorRenderbuffer[ge]);let $=n.get(I[ge]).__webglTexture;t.bindFramebuffer(r.FRAMEBUFFER,K.__webglFramebuffer),r.framebufferTexture2D(r.DRAW_FRAMEBUFFER,r.COLOR_ATTACHMENT0+ge,r.TEXTURE_2D,$,0)}t.bindFramebuffer(r.DRAW_FRAMEBUFFER,K.__webglMultisampledFramebuffer)}else if(D.depthBuffer&&D.resolveDepthBuffer===!1&&c){let I=D.stencilBuffer?r.DEPTH_STENCIL_ATTACHMENT:r.DEPTH_ATTACHMENT;r.invalidateFramebuffer(r.DRAW_FRAMEBUFFER,[I])}}},this.setupDepthRenderbuffer=Fe,this.setupFrameBufferTexture=ve,this.useMultisampledRTT=Ne,this.isReversedDepthBuffer=function(){return t.buffers.depth.getReversed()}}function X1(r,e){return{convert:function(t,n=Ms){let i,s=Ft.getTransfer(n);if(t===ui)return r.UNSIGNED_BYTE;if(t===$c)return r.UNSIGNED_SHORT_4_4_4_4;if(t===Qc)return r.UNSIGNED_SHORT_5_5_5_1;if(t===qu)return r.UNSIGNED_INT_5_9_9_9_REV;if(t===Yu)return r.UNSIGNED_INT_10F_11F_11F_REV;if(t===ju)return r.BYTE;if(t===Xu)return r.SHORT;if(t===Ta)return r.UNSIGNED_SHORT;if(t===Kc)return r.INT;if(t===Ui)return r.UNSIGNED_INT;if(t===Ei)return r.FLOAT;if(t===Ti)return r.HALF_FLOAT;if(t===nm)return r.ALPHA;if(t===im)return r.RGB;if(t===Ni)return r.RGBA;if(t===Jr)return r.DEPTH_COMPONENT;if(t===ys)return r.DEPTH_STENCIL;if(t===eh)return r.RED;if(t===th)return r.RED_INTEGER;if(t===Aa)return r.RG;if(t===Zu)return r.RG_INTEGER;if(t===Ju)return r.RGBA_INTEGER;if(t===nh||t===ih||t===rh||t===sh)if(s===qt){if(i=e.get("WEBGL_compressed_texture_s3tc_srgb"),i===null)return null;if(t===nh)return i.COMPRESSED_SRGB_S3TC_DXT1_EXT;if(t===ih)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT;if(t===rh)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT;if(t===sh)return i.COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT}else{if(i=e.get("WEBGL_compressed_texture_s3tc"),i===null)return null;if(t===nh)return i.COMPRESSED_RGB_S3TC_DXT1_EXT;if(t===ih)return i.COMPRESSED_RGBA_S3TC_DXT1_EXT;if(t===rh)return i.COMPRESSED_RGBA_S3TC_DXT3_EXT;if(t===sh)return i.COMPRESSED_RGBA_S3TC_DXT5_EXT}if(t===Ku||t===$u||t===Qu||t===ed){if(i=e.get("WEBGL_compressed_texture_pvrtc"),i===null)return null;if(t===Ku)return i.COMPRESSED_RGB_PVRTC_4BPPV1_IMG;if(t===$u)return i.COMPRESSED_RGB_PVRTC_2BPPV1_IMG;if(t===Qu)return i.COMPRESSED_RGBA_PVRTC_4BPPV1_IMG;if(t===ed)return i.COMPRESSED_RGBA_PVRTC_2BPPV1_IMG}if(t===td||t===nd||t===id||t===rd||t===sd||t===ad||t===od){if(i=e.get("WEBGL_compressed_texture_etc"),i===null)return null;if(t===td||t===nd)return s===qt?i.COMPRESSED_SRGB8_ETC2:i.COMPRESSED_RGB8_ETC2;if(t===id)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ETC2_EAC:i.COMPRESSED_RGBA8_ETC2_EAC;if(t===rd)return i.COMPRESSED_R11_EAC;if(t===sd)return i.COMPRESSED_SIGNED_R11_EAC;if(t===ad)return i.COMPRESSED_RG11_EAC;if(t===od)return i.COMPRESSED_SIGNED_RG11_EAC}if(t===ld||t===cd||t===hd||t===ud||t===dd||t===pd||t===fd||t===md||t===gd||t===vd||t===_d||t===xd||t===yd||t===Md){if(i=e.get("WEBGL_compressed_texture_astc"),i===null)return null;if(t===ld)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_4x4_KHR:i.COMPRESSED_RGBA_ASTC_4x4_KHR;if(t===cd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x4_KHR:i.COMPRESSED_RGBA_ASTC_5x4_KHR;if(t===hd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_5x5_KHR:i.COMPRESSED_RGBA_ASTC_5x5_KHR;if(t===ud)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x5_KHR:i.COMPRESSED_RGBA_ASTC_6x5_KHR;if(t===dd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_6x6_KHR:i.COMPRESSED_RGBA_ASTC_6x6_KHR;if(t===pd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x5_KHR:i.COMPRESSED_RGBA_ASTC_8x5_KHR;if(t===fd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x6_KHR:i.COMPRESSED_RGBA_ASTC_8x6_KHR;if(t===md)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_8x8_KHR:i.COMPRESSED_RGBA_ASTC_8x8_KHR;if(t===gd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x5_KHR:i.COMPRESSED_RGBA_ASTC_10x5_KHR;if(t===vd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x6_KHR:i.COMPRESSED_RGBA_ASTC_10x6_KHR;if(t===_d)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x8_KHR:i.COMPRESSED_RGBA_ASTC_10x8_KHR;if(t===xd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_10x10_KHR:i.COMPRESSED_RGBA_ASTC_10x10_KHR;if(t===yd)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x10_KHR:i.COMPRESSED_RGBA_ASTC_12x10_KHR;if(t===Md)return s===qt?i.COMPRESSED_SRGB8_ALPHA8_ASTC_12x12_KHR:i.COMPRESSED_RGBA_ASTC_12x12_KHR}if(t===bd||t===Sd||t===Ed){if(i=e.get("EXT_texture_compression_bptc"),i===null)return null;if(t===bd)return s===qt?i.COMPRESSED_SRGB_ALPHA_BPTC_UNORM_EXT:i.COMPRESSED_RGBA_BPTC_UNORM_EXT;if(t===Sd)return i.COMPRESSED_RGB_BPTC_SIGNED_FLOAT_EXT;if(t===Ed)return i.COMPRESSED_RGB_BPTC_UNSIGNED_FLOAT_EXT}if(t===Td||t===wd||t===Ad||t===Cd){if(i=e.get("EXT_texture_compression_rgtc"),i===null)return null;if(t===Td)return i.COMPRESSED_RED_RGTC1_EXT;if(t===wd)return i.COMPRESSED_SIGNED_RED_RGTC1_EXT;if(t===Ad)return i.COMPRESSED_RED_GREEN_RGTC2_EXT;if(t===Cd)return i.COMPRESSED_SIGNED_RED_GREEN_RGTC2_EXT}return t===wa?r.UNSIGNED_INT_24_8:r[t]!==void 0?r[t]:null}}}var Yd=class{constructor(){this.texture=null,this.mesh=null,this.depthNear=0,this.depthFar=0}init(e,t){if(this.texture===null){let n=new bo(e.texture);e.depthNear===t.depthNear&&e.depthFar===t.depthFar||(this.depthNear=e.depthNear,this.depthFar=e.depthFar),this.texture=n}}getMesh(e){if(this.texture!==null&&this.mesh===null){let t=e.cameras[0].viewport,n=new qn({vertexShader:`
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

}`,uniforms:{depthColor:{value:this.texture},depthWidth:{value:t.z},depthHeight:{value:t.w}}});this.mesh=new Dt(new Xn(20,20),n)}return this.mesh}reset(){this.texture=null,this.mesh=null}getDepthTexture(){return this.texture}},Zd=class extends qi{constructor(e,t){super();let n=this,i=null,s=1,a=null,o="local-floor",c=1,l=null,d=null,p=null,v=null,_=null,M=null,x=typeof XRWebGLBinding<"u",u=new Yd,f={},g=t.getContextAttributes(),E=null,T=null,C=[],P=[],k=new Ue,G=null,O=new _n;O.viewport=new Qt;let Y=new _n;Y.viewport=new Qt;let re=[O,Y],ne=new Xc,ee=null,ie=null;function ce(Te){let Le=P.indexOf(Te.inputSource);if(Le===-1)return;let Ne=C[Le];Ne!==void 0&&(Ne.update(Te.inputSource,Te.frame,l||a),Ne.dispatchEvent({type:Te.type,data:Te.inputSource}))}function ue(){i.removeEventListener("select",ce),i.removeEventListener("selectstart",ce),i.removeEventListener("selectend",ce),i.removeEventListener("squeeze",ce),i.removeEventListener("squeezestart",ce),i.removeEventListener("squeezeend",ce),i.removeEventListener("end",ue),i.removeEventListener("inputsourceschange",oe);for(let Te=0;Te<C.length;Te++){let Le=P[Te];Le!==null&&(P[Te]=null,C[Te].disconnect(Le))}ee=null,ie=null,u.reset();for(let Te in f)delete f[Te];e.setRenderTarget(E),_=null,v=null,p=null,i=null,T=null,me.stop(),n.isPresenting=!1,e.setPixelRatio(G),e.setSize(k.width,k.height,!1),n.dispatchEvent({type:"sessionend"})}function oe(Te){for(let Le=0;Le<Te.removed.length;Le++){let Ne=Te.removed[Le],Je=P.indexOf(Ne);Je>=0&&(P[Je]=null,C[Je].disconnect(Ne))}for(let Le=0;Le<Te.added.length;Le++){let Ne=Te.added[Le],Je=P.indexOf(Ne);if(Je===-1){for(let D=0;D<C.length;D++){if(D>=P.length){P.push(Ne),Je=D;break}if(P[D]===null){P[D]=Ne,Je=D;break}}if(Je===-1)break}let Xe=C[Je];Xe&&Xe.connect(Ne)}}this.cameraAutoUpdate=!0,this.enabled=!1,this.isPresenting=!1,this.getController=function(Te){let Le=C[Te];return Le===void 0&&(Le=new fa,C[Te]=Le),Le.getTargetRaySpace()},this.getControllerGrip=function(Te){let Le=C[Te];return Le===void 0&&(Le=new fa,C[Te]=Le),Le.getGripSpace()},this.getHand=function(Te){let Le=C[Te];return Le===void 0&&(Le=new fa,C[Te]=Le),Le.getHandSpace()},this.setFramebufferScaleFactor=function(Te){s=Te,n.isPresenting===!0&&dt("WebXRManager: Cannot change framebuffer scale while presenting.")},this.setReferenceSpaceType=function(Te){o=Te,n.isPresenting===!0&&dt("WebXRManager: Cannot change reference space type while presenting.")},this.getReferenceSpace=function(){return l||a},this.setReferenceSpace=function(Te){l=Te},this.getBaseLayer=function(){return v!==null?v:_},this.getBinding=function(){return p===null&&x&&(p=new XRWebGLBinding(i,t)),p},this.getFrame=function(){return M},this.getSession=function(){return i},this.setSession=async function(Te){if(i=Te,i!==null){if(E=e.getRenderTarget(),i.addEventListener("select",ce),i.addEventListener("selectstart",ce),i.addEventListener("selectend",ce),i.addEventListener("squeeze",ce),i.addEventListener("squeezestart",ce),i.addEventListener("squeezeend",ce),i.addEventListener("end",ue),i.addEventListener("inputsourceschange",oe),g.xrCompatible!==!0&&await t.makeXRCompatible(),G=e.getPixelRatio(),e.getSize(k),x&&"createProjectionLayer"in XRWebGLBinding.prototype){let Le=null,Ne=null,Je=null;g.depth&&(Je=g.stencil?t.DEPTH24_STENCIL8:t.DEPTH_COMPONENT24,Le=g.stencil?ys:Jr,Ne=g.stencil?wa:Ui);let Xe={colorFormat:t.RGBA8,depthFormat:Je,scaleFactor:s};p=this.getBinding(),v=p.createProjectionLayer(Xe),i.updateRenderState({layers:[v]}),e.setPixelRatio(1),e.setSize(v.textureWidth,v.textureHeight,!1),T=new Cn(v.textureWidth,v.textureHeight,{format:Ni,type:ui,depthTexture:new Zi(v.textureWidth,v.textureHeight,Ne,void 0,void 0,void 0,void 0,void 0,void 0,Le),stencilBuffer:g.stencil,colorSpace:e.outputColorSpace,samples:g.antialias?4:0,resolveDepthBuffer:v.ignoreDepthValues===!1,resolveStencilBuffer:v.ignoreDepthValues===!1})}else{let Le={antialias:g.antialias,alpha:!0,depth:g.depth,stencil:g.stencil,framebufferScaleFactor:s};_=new XRWebGLLayer(i,t,Le),i.updateRenderState({baseLayer:_}),e.setPixelRatio(1),e.setSize(_.framebufferWidth,_.framebufferHeight,!1),T=new Cn(_.framebufferWidth,_.framebufferHeight,{format:Ni,type:ui,colorSpace:e.outputColorSpace,stencilBuffer:g.stencil,resolveDepthBuffer:_.ignoreDepthValues===!1,resolveStencilBuffer:_.ignoreDepthValues===!1})}T.isXRRenderTarget=!0,this.setFoveation(c),l=null,a=await i.requestReferenceSpace(o),me.setContext(i),me.start(),n.isPresenting=!0,n.dispatchEvent({type:"sessionstart"})}},this.getEnvironmentBlendMode=function(){if(i!==null)return i.environmentBlendMode},this.getDepthTexture=function(){return u.getDepthTexture()};let ve=new L,Se=new L;function ke(Te,Le){Le===null?Te.matrixWorld.copy(Te.matrix):Te.matrixWorld.multiplyMatrices(Le.matrixWorld,Te.matrix),Te.matrixWorldInverse.copy(Te.matrixWorld).invert()}this.updateCamera=function(Te){if(i===null)return;let Le=Te.near,Ne=Te.far;u.texture!==null&&(u.depthNear>0&&(Le=u.depthNear),u.depthFar>0&&(Ne=u.depthFar)),ne.near=Y.near=O.near=Le,ne.far=Y.far=O.far=Ne,ee===ne.near&&ie===ne.far||(i.updateRenderState({depthNear:ne.near,depthFar:ne.far}),ee=ne.near,ie=ne.far),ne.layers.mask=6|Te.layers.mask,O.layers.mask=-5&ne.layers.mask,Y.layers.mask=-3&ne.layers.mask;let Je=Te.parent,Xe=ne.cameras;ke(ne,Je);for(let D=0;D<Xe.length;D++)ke(Xe[D],Je);Xe.length===2?function(D,I,te){ve.setFromMatrixPosition(I.matrixWorld),Se.setFromMatrixPosition(te.matrixWorld);let W=ve.distanceTo(Se),R=I.projectionMatrix.elements,F=te.projectionMatrix.elements,K=R[14]/(R[10]-1),Q=R[14]/(R[10]+1),Me=(R[9]+1)/R[5],ge=(R[9]-1)/R[5],$=(R[8]-1)/R[0],pe=(F[8]+1)/F[0],xe=K*$,ye=K*pe,we=W/(-$+pe),Oe=we*-$;if(I.matrixWorld.decompose(D.position,D.quaternion,D.scale),D.translateX(Oe),D.translateZ(we),D.matrixWorld.compose(D.position,D.quaternion,D.scale),D.matrixWorldInverse.copy(D.matrixWorld).invert(),R[10]===-1)D.projectionMatrix.copy(I.projectionMatrix),D.projectionMatrixInverse.copy(I.projectionMatrixInverse);else{let Ye=K+we,A=Q+we,he=xe-Oe,z=ye+(W-Oe),q=Me*Q/A*Ye,Z=ge*Q/A*Ye;D.projectionMatrix.makePerspective(he,z,q,Z,Ye,A),D.projectionMatrixInverse.copy(D.projectionMatrix).invert()}}(ne,O,Y):ne.projectionMatrix.copy(O.projectionMatrix),function(D,I,te){te===null?D.matrix.copy(I.matrixWorld):(D.matrix.copy(te.matrixWorld),D.matrix.invert(),D.matrix.multiply(I.matrixWorld)),D.matrix.decompose(D.position,D.quaternion,D.scale),D.updateMatrixWorld(!0),D.projectionMatrix.copy(I.projectionMatrix),D.projectionMatrixInverse.copy(I.projectionMatrixInverse),D.isPerspectiveCamera&&(D.fov=2*ua*Math.atan(1/D.projectionMatrix.elements[5]),D.zoom=1)}(Te,ne,Je)},this.getCamera=function(){return ne},this.getFoveation=function(){if(v!==null||_!==null)return c},this.setFoveation=function(Te){c=Te,v!==null&&(v.fixedFoveation=Te),_!==null&&_.fixedFoveation!==void 0&&(_.fixedFoveation=Te)},this.hasDepthSensing=function(){return u.texture!==null},this.getDepthSensingMesh=function(){return u.getMesh(ne)},this.getCameraTexture=function(Te){return f[Te]};let Fe=null,me=new Wm;me.setAnimationLoop(function(Te,Le){if(d=Le.getViewerPose(l||a),M=Le,d!==null){let Ne=d.views;_!==null&&(e.setRenderTargetFramebuffer(T,_.framebuffer),e.setRenderTarget(T));let Je=!1;Ne.length!==ne.cameras.length&&(ne.cameras.length=0,Je=!0);for(let D=0;D<Ne.length;D++){let I=Ne[D],te=null;if(_!==null)te=_.getViewport(I);else{let R=p.getViewSubImage(v,I);te=R.viewport,D===0&&(e.setRenderTargetTextures(T,R.colorTexture,R.depthStencilTexture),e.setRenderTarget(T))}let W=re[D];W===void 0&&(W=new _n,W.layers.enable(D),W.viewport=new Qt,re[D]=W),W.matrix.fromArray(I.transform.matrix),W.matrix.decompose(W.position,W.quaternion,W.scale),W.projectionMatrix.fromArray(I.projectionMatrix),W.projectionMatrixInverse.copy(W.projectionMatrix).invert(),W.viewport.set(te.x,te.y,te.width,te.height),D===0&&(ne.matrix.copy(W.matrix),ne.matrix.decompose(ne.position,ne.quaternion,ne.scale)),Je===!0&&ne.cameras.push(W)}let Xe=i.enabledFeatures;if(Xe&&Xe.includes("depth-sensing")&&i.depthUsage=="gpu-optimized"&&x){p=n.getBinding();let D=p.getDepthInformation(Ne[0]);D&&D.isValid&&D.texture&&u.init(D,i.renderState)}if(Xe&&Xe.includes("camera-access")&&x){e.state.unbindTexture(),p=n.getBinding();for(let D=0;D<Ne.length;D++){let I=Ne[D].camera;if(I){let te=f[I];te||(te=new bo,f[I]=te);let W=p.getCameraImage(I);te.sourceTexture=W}}}}for(let Ne=0;Ne<C.length;Ne++){let Je=P[Ne],Xe=C[Ne];Je!==null&&Xe!==void 0&&Xe.update(Je,Le,l||a)}Fe&&Fe(Te,Le),Le.detectedPlanes&&n.dispatchEvent({type:"planesdetected",data:Le}),M=null}),this.setAnimationLoop=function(Te){Fe=Te},this.dispose=function(){}}},Ts=new Kn,q1=new ct;function Y1(r,e){function t(i,s){i.matrixAutoUpdate===!0&&i.updateMatrix(),s.value.copy(i.matrix)}function n(i,s){i.opacity.value=s.opacity,s.color&&i.diffuse.value.copy(s.color),s.emissive&&i.emissive.value.copy(s.emissive).multiplyScalar(s.emissiveIntensity),s.map&&(i.map.value=s.map,t(s.map,i.mapTransform)),s.alphaMap&&(i.alphaMap.value=s.alphaMap,t(s.alphaMap,i.alphaMapTransform)),s.bumpMap&&(i.bumpMap.value=s.bumpMap,t(s.bumpMap,i.bumpMapTransform),i.bumpScale.value=s.bumpScale,s.side===Qn&&(i.bumpScale.value*=-1)),s.normalMap&&(i.normalMap.value=s.normalMap,t(s.normalMap,i.normalMapTransform),i.normalScale.value.copy(s.normalScale),s.side===Qn&&i.normalScale.value.negate()),s.displacementMap&&(i.displacementMap.value=s.displacementMap,t(s.displacementMap,i.displacementMapTransform),i.displacementScale.value=s.displacementScale,i.displacementBias.value=s.displacementBias),s.emissiveMap&&(i.emissiveMap.value=s.emissiveMap,t(s.emissiveMap,i.emissiveMapTransform)),s.specularMap&&(i.specularMap.value=s.specularMap,t(s.specularMap,i.specularMapTransform)),s.alphaTest>0&&(i.alphaTest.value=s.alphaTest);let a=e.get(s),o=a.envMap,c=a.envMapRotation;o&&(i.envMap.value=o,Ts.copy(c),Ts.x*=-1,Ts.y*=-1,Ts.z*=-1,o.isCubeTexture&&o.isRenderTargetTexture===!1&&(Ts.y*=-1,Ts.z*=-1),i.envMapRotation.value.setFromMatrix4(q1.makeRotationFromEuler(Ts)),i.flipEnvMap.value=o.isCubeTexture&&o.isRenderTargetTexture===!1?-1:1,i.reflectivity.value=s.reflectivity,i.ior.value=s.ior,i.refractionRatio.value=s.refractionRatio),s.lightMap&&(i.lightMap.value=s.lightMap,i.lightMapIntensity.value=s.lightMapIntensity,t(s.lightMap,i.lightMapTransform)),s.aoMap&&(i.aoMap.value=s.aoMap,i.aoMapIntensity.value=s.aoMapIntensity,t(s.aoMap,i.aoMapTransform))}return{refreshFogUniforms:function(i,s){s.color.getRGB(i.fogColor.value,Ld(r)),s.isFog?(i.fogNear.value=s.near,i.fogFar.value=s.far):s.isFogExp2&&(i.fogDensity.value=s.density)},refreshMaterialUniforms:function(i,s,a,o,c){s.isMeshBasicMaterial?n(i,s):s.isMeshLambertMaterial?(n(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshToonMaterial?(n(i,s),function(l,d){d.gradientMap&&(l.gradientMap.value=d.gradientMap)}(i,s)):s.isMeshPhongMaterial?(n(i,s),function(l,d){l.specular.value.copy(d.specular),l.shininess.value=Math.max(d.shininess,1e-4)}(i,s),s.envMap&&(i.envMapIntensity.value=s.envMapIntensity)):s.isMeshStandardMaterial?(n(i,s),function(l,d){l.metalness.value=d.metalness,d.metalnessMap&&(l.metalnessMap.value=d.metalnessMap,t(d.metalnessMap,l.metalnessMapTransform)),l.roughness.value=d.roughness,d.roughnessMap&&(l.roughnessMap.value=d.roughnessMap,t(d.roughnessMap,l.roughnessMapTransform)),d.envMap&&(l.envMapIntensity.value=d.envMapIntensity)}(i,s),s.isMeshPhysicalMaterial&&function(l,d,p){l.ior.value=d.ior,d.sheen>0&&(l.sheenColor.value.copy(d.sheenColor).multiplyScalar(d.sheen),l.sheenRoughness.value=d.sheenRoughness,d.sheenColorMap&&(l.sheenColorMap.value=d.sheenColorMap,t(d.sheenColorMap,l.sheenColorMapTransform)),d.sheenRoughnessMap&&(l.sheenRoughnessMap.value=d.sheenRoughnessMap,t(d.sheenRoughnessMap,l.sheenRoughnessMapTransform))),d.clearcoat>0&&(l.clearcoat.value=d.clearcoat,l.clearcoatRoughness.value=d.clearcoatRoughness,d.clearcoatMap&&(l.clearcoatMap.value=d.clearcoatMap,t(d.clearcoatMap,l.clearcoatMapTransform)),d.clearcoatRoughnessMap&&(l.clearcoatRoughnessMap.value=d.clearcoatRoughnessMap,t(d.clearcoatRoughnessMap,l.clearcoatRoughnessMapTransform)),d.clearcoatNormalMap&&(l.clearcoatNormalMap.value=d.clearcoatNormalMap,t(d.clearcoatNormalMap,l.clearcoatNormalMapTransform),l.clearcoatNormalScale.value.copy(d.clearcoatNormalScale),d.side===Qn&&l.clearcoatNormalScale.value.negate())),d.dispersion>0&&(l.dispersion.value=d.dispersion),d.iridescence>0&&(l.iridescence.value=d.iridescence,l.iridescenceIOR.value=d.iridescenceIOR,l.iridescenceThicknessMinimum.value=d.iridescenceThicknessRange[0],l.iridescenceThicknessMaximum.value=d.iridescenceThicknessRange[1],d.iridescenceMap&&(l.iridescenceMap.value=d.iridescenceMap,t(d.iridescenceMap,l.iridescenceMapTransform)),d.iridescenceThicknessMap&&(l.iridescenceThicknessMap.value=d.iridescenceThicknessMap,t(d.iridescenceThicknessMap,l.iridescenceThicknessMapTransform))),d.transmission>0&&(l.transmission.value=d.transmission,l.transmissionSamplerMap.value=p.texture,l.transmissionSamplerSize.value.set(p.width,p.height),d.transmissionMap&&(l.transmissionMap.value=d.transmissionMap,t(d.transmissionMap,l.transmissionMapTransform)),l.thickness.value=d.thickness,d.thicknessMap&&(l.thicknessMap.value=d.thicknessMap,t(d.thicknessMap,l.thicknessMapTransform)),l.attenuationDistance.value=d.attenuationDistance,l.attenuationColor.value.copy(d.attenuationColor)),d.anisotropy>0&&(l.anisotropyVector.value.set(d.anisotropy*Math.cos(d.anisotropyRotation),d.anisotropy*Math.sin(d.anisotropyRotation)),d.anisotropyMap&&(l.anisotropyMap.value=d.anisotropyMap,t(d.anisotropyMap,l.anisotropyMapTransform))),l.specularIntensity.value=d.specularIntensity,l.specularColor.value.copy(d.specularColor),d.specularColorMap&&(l.specularColorMap.value=d.specularColorMap,t(d.specularColorMap,l.specularColorMapTransform)),d.specularIntensityMap&&(l.specularIntensityMap.value=d.specularIntensityMap,t(d.specularIntensityMap,l.specularIntensityMapTransform))}(i,s,c)):s.isMeshMatcapMaterial?(n(i,s),function(l,d){d.matcap&&(l.matcap.value=d.matcap)}(i,s)):s.isMeshDepthMaterial?n(i,s):s.isMeshDistanceMaterial?(n(i,s),function(l,d){let p=e.get(d).light;l.referencePosition.value.setFromMatrixPosition(p.matrixWorld),l.nearDistance.value=p.shadow.camera.near,l.farDistance.value=p.shadow.camera.far}(i,s)):s.isMeshNormalMaterial?n(i,s):s.isLineBasicMaterial?(function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform))}(i,s),s.isLineDashedMaterial&&function(l,d){l.dashSize.value=d.dashSize,l.totalSize.value=d.dashSize+d.gapSize,l.scale.value=d.scale}(i,s)):s.isPointsMaterial?function(l,d,p,v){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.size.value=d.size*p,l.scale.value=.5*v,d.map&&(l.map.value=d.map,t(d.map,l.uvTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s,a,o):s.isSpriteMaterial?function(l,d){l.diffuse.value.copy(d.color),l.opacity.value=d.opacity,l.rotation.value=d.rotation,d.map&&(l.map.value=d.map,t(d.map,l.mapTransform)),d.alphaMap&&(l.alphaMap.value=d.alphaMap,t(d.alphaMap,l.alphaMapTransform)),d.alphaTest>0&&(l.alphaTest.value=d.alphaTest)}(i,s):s.isShadowMaterial?(i.color.value.copy(s.color),i.opacity.value=s.opacity):s.isShaderMaterial&&(s.uniformsNeedUpdate=!1)}}}function Z1(r,e,t,n){let i={},s={},a=[],o=r.getParameter(r.MAX_UNIFORM_BUFFER_BINDINGS);function c(p,v,_,M){let x=p.value,u=v+"_"+_;if(M[u]===void 0)return M[u]=typeof x=="number"||typeof x=="boolean"?x:x.clone(),!0;{let f=M[u];if(typeof x=="number"||typeof x=="boolean"){if(f!==x)return M[u]=x,!0}else if(f.equals(x)===!1)return f.copy(x),!0}return!1}function l(p){let v={boundary:0,storage:0};return typeof p=="number"||typeof p=="boolean"?(v.boundary=4,v.storage=4):p.isVector2?(v.boundary=8,v.storage=8):p.isVector3||p.isColor?(v.boundary=16,v.storage=12):p.isVector4?(v.boundary=16,v.storage=16):p.isMatrix3?(v.boundary=48,v.storage=48):p.isMatrix4?(v.boundary=64,v.storage=64):p.isTexture?dt("WebGLRenderer: Texture samplers can not be part of an uniforms group."):dt("WebGLRenderer: Unsupported uniform value type.",p),v}function d(p){let v=p.target;v.removeEventListener("dispose",d);let _=a.indexOf(v.__bindingPointIndex);a.splice(_,1),r.deleteBuffer(i[v.id]),delete i[v.id],delete s[v.id]}return{bind:function(p,v){let _=v.program;n.uniformBlockBinding(p,_)},update:function(p,v){let _=i[p.id];_===void 0&&(function(u){let f=u.uniforms,g=0,E=16;for(let C=0,P=f.length;C<P;C++){let k=Array.isArray(f[C])?f[C]:[f[C]];for(let G=0,O=k.length;G<O;G++){let Y=k[G],re=Array.isArray(Y.value)?Y.value:[Y.value];for(let ne=0,ee=re.length;ne<ee;ne++){let ie=l(re[ne]),ce=g%E,ue=ce%ie.boundary,oe=ce+ue;g+=ue,oe!==0&&E-oe<ie.storage&&(g+=E-oe),Y.__data=new Float32Array(ie.storage/Float32Array.BYTES_PER_ELEMENT),Y.__offset=g,g+=ie.storage}}}let T=g%E;T>0&&(g+=E-T),u.__size=g,u.__cache={}}(p),_=function(u){let f=function(){for(let C=0;C<o;C++)if(a.indexOf(C)===-1)return a.push(C),C;return gt("WebGLRenderer: Maximum number of simultaneously usable uniforms groups reached."),0}();u.__bindingPointIndex=f;let g=r.createBuffer(),E=u.__size,T=u.usage;return r.bindBuffer(r.UNIFORM_BUFFER,g),r.bufferData(r.UNIFORM_BUFFER,E,T),r.bindBuffer(r.UNIFORM_BUFFER,null),r.bindBufferBase(r.UNIFORM_BUFFER,f,g),g}(p),i[p.id]=_,p.addEventListener("dispose",d));let M=v.program;n.updateUBOMapping(p,M);let x=e.render.frame;s[p.id]!==x&&(function(u){let f=i[u.id],g=u.uniforms,E=u.__cache;r.bindBuffer(r.UNIFORM_BUFFER,f);for(let T=0,C=g.length;T<C;T++){let P=Array.isArray(g[T])?g[T]:[g[T]];for(let k=0,G=P.length;k<G;k++){let O=P[k];if(c(O,T,k,E)===!0){let Y=O.__offset,re=Array.isArray(O.value)?O.value:[O.value],ne=0;for(let ee=0;ee<re.length;ee++){let ie=re[ee],ce=l(ie);typeof ie=="number"||typeof ie=="boolean"?(O.__data[0]=ie,r.bufferSubData(r.UNIFORM_BUFFER,Y+ne,O.__data)):ie.isMatrix3?(O.__data[0]=ie.elements[0],O.__data[1]=ie.elements[1],O.__data[2]=ie.elements[2],O.__data[3]=0,O.__data[4]=ie.elements[3],O.__data[5]=ie.elements[4],O.__data[6]=ie.elements[5],O.__data[7]=0,O.__data[8]=ie.elements[6],O.__data[9]=ie.elements[7],O.__data[10]=ie.elements[8],O.__data[11]=0):(ie.toArray(O.__data,ne),ne+=ce.storage/Float32Array.BYTES_PER_ELEMENT)}r.bufferSubData(r.UNIFORM_BUFFER,Y,O.__data)}}}r.bindBuffer(r.UNIFORM_BUFFER,null)}(p),s[p.id]=x)},dispose:function(){for(let p in i)r.deleteBuffer(i[p]);a=[],i={},s={}}}}var J1=new Uint16Array([12469,15057,12620,14925,13266,14620,13807,14376,14323,13990,14545,13625,14713,13328,14840,12882,14931,12528,14996,12233,15039,11829,15066,11525,15080,11295,15085,10976,15082,10705,15073,10495,13880,14564,13898,14542,13977,14430,14158,14124,14393,13732,14556,13410,14702,12996,14814,12596,14891,12291,14937,11834,14957,11489,14958,11194,14943,10803,14921,10506,14893,10278,14858,9960,14484,14039,14487,14025,14499,13941,14524,13740,14574,13468,14654,13106,14743,12678,14818,12344,14867,11893,14889,11509,14893,11180,14881,10751,14852,10428,14812,10128,14765,9754,14712,9466,14764,13480,14764,13475,14766,13440,14766,13347,14769,13070,14786,12713,14816,12387,14844,11957,14860,11549,14868,11215,14855,10751,14825,10403,14782,10044,14729,9651,14666,9352,14599,9029,14967,12835,14966,12831,14963,12804,14954,12723,14936,12564,14917,12347,14900,11958,14886,11569,14878,11247,14859,10765,14828,10401,14784,10011,14727,9600,14660,9289,14586,8893,14508,8533,15111,12234,15110,12234,15104,12216,15092,12156,15067,12010,15028,11776,14981,11500,14942,11205,14902,10752,14861,10393,14812,9991,14752,9570,14682,9252,14603,8808,14519,8445,14431,8145,15209,11449,15208,11451,15202,11451,15190,11438,15163,11384,15117,11274,15055,10979,14994,10648,14932,10343,14871,9936,14803,9532,14729,9218,14645,8742,14556,8381,14461,8020,14365,7603,15273,10603,15272,10607,15267,10619,15256,10631,15231,10614,15182,10535,15118,10389,15042,10167,14963,9787,14883,9447,14800,9115,14710,8665,14615,8318,14514,7911,14411,7507,14279,7198,15314,9675,15313,9683,15309,9712,15298,9759,15277,9797,15229,9773,15166,9668,15084,9487,14995,9274,14898,8910,14800,8539,14697,8234,14590,7790,14479,7409,14367,7067,14178,6621,15337,8619,15337,8631,15333,8677,15325,8769,15305,8871,15264,8940,15202,8909,15119,8775,15022,8565,14916,8328,14804,8009,14688,7614,14569,7287,14448,6888,14321,6483,14088,6171,15350,7402,15350,7419,15347,7480,15340,7613,15322,7804,15287,7973,15229,8057,15148,8012,15046,7846,14933,7611,14810,7357,14682,7069,14552,6656,14421,6316,14251,5948,14007,5528,15356,5942,15356,5977,15353,6119,15348,6294,15332,6551,15302,6824,15249,7044,15171,7122,15070,7050,14949,6861,14818,6611,14679,6349,14538,6067,14398,5651,14189,5311,13935,4958,15359,4123,15359,4153,15356,4296,15353,4646,15338,5160,15311,5508,15263,5829,15188,6042,15088,6094,14966,6001,14826,5796,14678,5543,14527,5287,14377,4985,14133,4586,13869,4257,15360,1563,15360,1642,15358,2076,15354,2636,15341,3350,15317,4019,15273,4429,15203,4732,15105,4911,14981,4932,14836,4818,14679,4621,14517,4386,14359,4156,14083,3795,13808,3437,15360,122,15360,137,15358,285,15355,636,15344,1274,15322,2177,15281,2765,15215,3223,15120,3451,14995,3569,14846,3567,14681,3466,14511,3305,14344,3121,14037,2800,13753,2467,15360,0,15360,1,15359,21,15355,89,15346,253,15325,479,15287,796,15225,1148,15133,1492,15008,1749,14856,1882,14685,1886,14506,1783,14324,1608,13996,1398,13702,1183]),Ki=null,fh=class{constructor(e={}){let{canvas:t=dm(),context:n=null,depth:i=!0,stencil:s=!1,alpha:a=!1,antialias:o=!1,premultipliedAlpha:c=!0,preserveDrawingBuffer:l=!1,powerPreference:d="default",failIfMajorPerformanceCaveat:p=!1,reversedDepthBuffer:v=!1,outputBufferType:_=ui}=e,M;if(this.isWebGLRenderer=!0,n!==null){if(typeof WebGLRenderingContext<"u"&&n instanceof WebGLRenderingContext)throw new Error("THREE.WebGLRenderer: WebGL 1 is not supported since r163.");M=n.getContextAttributes().alpha}else M=a;let x=_,u=new Set([Ju,Zu,th]),f=new Set([ui,Ui,Ta,wa,$c,Qc]),g=new Uint32Array(4),E=new Int32Array(4),T=null,C=null,P=[],k=[],G=null;this.domElement=t,this.debug={checkShaderErrors:!0,onShaderError:null},this.autoClear=!0,this.autoClearColor=!0,this.autoClearDepth=!0,this.autoClearStencil=!0,this.sortObjects=!0,this.clippingPlanes=[],this.localClippingEnabled=!1,this.toneMapping=Di,this.toneMappingExposure=1,this.transmissionResolutionScale=1;let O=this,Y=!1;this._outputColorSpace=mn;let re=0,ne=0,ee=null,ie=-1,ce=null,ue=new Qt,oe=new Qt,ve=null,Se=new We(0),ke=0,Fe=t.width,me=t.height,Te=1,Le=null,Ne=null,Je=new Qt(0,0,Fe,me),Xe=new Qt(0,0,Fe,me),D=!1,I=new Gr,te=!1,W=!1,R=new ct,F=new L,K=new Qt,Q={background:null,fog:null,environment:null,overrideMaterial:null,isScene:!0},Me=!1;function ge(){return ee===null?Te:1}let $,pe,xe,ye,we,Oe,Ye,A,he,z,q,Z,J,ae,B,be,Ie,Ce,He,De,it,_t,an,X=n;function mt(U,de){return t.getContext(U,de)}try{let U={alpha:!0,depth:i,stencil:s,antialias:o,premultipliedAlpha:c,preserveDrawingBuffer:l,powerPreference:d,failIfMajorPerformanceCaveat:p};if("setAttribute"in t&&t.setAttribute("data-engine",`three.js r${Ql}`),t.addEventListener("webglcontextlost",se,!1),t.addEventListener("webglcontextrestored",qe,!1),t.addEventListener("webglcontextcreationerror",st,!1),X===null){let de="webgl2";if(X=mt(de,U),X===null)throw mt(de)?new Error("Error creating WebGL context with your selected attributes."):new Error("Error creating WebGL context.")}}catch(U){throw gt("WebGLRenderer: "+U.message),U}function ze(){$=new Sg(X),$.init(),it=new X1(X,$),pe=new xg(X,$,e,it),xe=new W1(X,$),pe.reversedDepthBuffer&&v&&xe.buffers.depth.setReversed(!0),ye=new wg(X),we=new D1,Oe=new j1(X,$,xe,we,pe,it,ye),Ye=new bg(O),A=new fg(X),_t=new vg(X,A),he=new Eg(X,A,ye,_t),z=new Cg(X,he,A,_t,ye),Ce=new Ag(X,pe,Oe),B=new yg(we),q=new L1(O,Ye,$,pe,_t,B),Z=new Y1(O,we),J=new N1,ae=new k1($),Ie=new gg(O,Ye,xe,z,M,c),be=new V1(O,z,pe),an=new Z1(X,ye,pe,xe),He=new _g(X,$,ye),De=new Tg(X,$,ye),ye.programs=q.programs,O.capabilities=pe,O.extensions=$,O.properties=we,O.renderLists=J,O.shadowMap=be,O.state=xe,O.info=ye}ze(),x!==ui&&(G=new Pg(x,t.width,t.height,i,s));let b=new Zd(O,X);function se(U){U.preventDefault(),Pd("WebGLRenderer: Context Lost."),Y=!0}function qe(){Pd("WebGLRenderer: Context Restored."),Y=!1;let U=ye.autoReset,de=be.enabled,_e=be.autoUpdate,Ee=be.needsUpdate,Ae=be.type;ze(),ye.autoReset=U,be.enabled=de,be.autoUpdate=_e,be.needsUpdate=Ee,be.type=Ae}function st(U){gt("WebGLRenderer: A WebGL context could not be created. Reason: ",U.statusMessage)}function ht(U){let de=U.target;de.removeEventListener("dispose",ht),function(_e){(function(Ee){let Ae=we.get(Ee).programs;Ae!==void 0&&(Ae.forEach(function(Ge){q.releaseProgram(Ge)}),Ee.isShaderMaterial&&q.releaseShaderCache(Ee))})(_e),we.remove(_e)}(de)}function Qe(U,de,_e){U.transparent===!0&&U.side===Yn&&U.forceSinglePass===!1?(U.side=Qn,U.needsUpdate=!0,ti(U,de,_e),U.side=ba,U.needsUpdate=!0,ti(U,de,_e),U.side=Yn):ti(U,de,_e)}this.xr=b,this.getContext=function(){return X},this.getContextAttributes=function(){return X.getContextAttributes()},this.forceContextLoss=function(){let U=$.get("WEBGL_lose_context");U&&U.loseContext()},this.forceContextRestore=function(){let U=$.get("WEBGL_lose_context");U&&U.restoreContext()},this.getPixelRatio=function(){return Te},this.setPixelRatio=function(U){U!==void 0&&(Te=U,this.setSize(Fe,me,!1))},this.getSize=function(U){return U.set(Fe,me)},this.setSize=function(U,de,_e=!0){b.isPresenting?dt("WebGLRenderer: Can't change size while VR device is presenting."):(Fe=U,me=de,t.width=Math.floor(U*Te),t.height=Math.floor(de*Te),_e===!0&&(t.style.width=U+"px",t.style.height=de+"px"),G!==null&&G.setSize(t.width,t.height),this.setViewport(0,0,U,de))},this.getDrawingBufferSize=function(U){return U.set(Fe*Te,me*Te).floor()},this.setDrawingBufferSize=function(U,de,_e){Fe=U,me=de,Te=_e,t.width=Math.floor(U*_e),t.height=Math.floor(de*_e),this.setViewport(0,0,U,de)},this.setEffects=function(U){if(x!==ui){if(U){for(let de=0;de<U.length;de++)if(U[de].isOutputPass===!0){console.warn("THREE.WebGLRenderer: OutputPass is not needed in setEffects(). Tone mapping and color space conversion are applied automatically.");break}}G.setEffects(U||[])}else console.error("THREE.WebGLRenderer: setEffects() requires outputBufferType set to HalfFloatType or FloatType.")},this.getCurrentViewport=function(U){return U.copy(ue)},this.getViewport=function(U){return U.copy(Je)},this.setViewport=function(U,de,_e,Ee){U.isVector4?Je.set(U.x,U.y,U.z,U.w):Je.set(U,de,_e,Ee),xe.viewport(ue.copy(Je).multiplyScalar(Te).round())},this.getScissor=function(U){return U.copy(Xe)},this.setScissor=function(U,de,_e,Ee){U.isVector4?Xe.set(U.x,U.y,U.z,U.w):Xe.set(U,de,_e,Ee),xe.scissor(oe.copy(Xe).multiplyScalar(Te).round())},this.getScissorTest=function(){return D},this.setScissorTest=function(U){xe.setScissorTest(D=U)},this.setOpaqueSort=function(U){Le=U},this.setTransparentSort=function(U){Ne=U},this.getClearColor=function(U){return U.copy(Ie.getClearColor())},this.setClearColor=function(){Ie.setClearColor(...arguments)},this.getClearAlpha=function(){return Ie.getClearAlpha()},this.setClearAlpha=function(){Ie.setClearAlpha(...arguments)},this.clear=function(U=!0,de=!0,_e=!0){let Ee=0;if(U){let Ae=!1;if(ee!==null){let Ge=ee.texture.format;Ae=u.has(Ge)}if(Ae){let Ge=ee.texture.type,Ve=f.has(Ge),$e=Ie.getClearColor(),tt=Ie.getClearAlpha(),vt=$e.r,ut=$e.g,It=$e.b;Ve?(g[0]=vt,g[1]=ut,g[2]=It,g[3]=tt,X.clearBufferuiv(X.COLOR,0,g)):(E[0]=vt,E[1]=ut,E[2]=It,E[3]=tt,X.clearBufferiv(X.COLOR,0,E))}else Ee|=X.COLOR_BUFFER_BIT}de&&(Ee|=X.DEPTH_BUFFER_BIT),_e&&(Ee|=X.STENCIL_BUFFER_BIT,this.state.buffers.stencil.setMask(4294967295)),Ee!==0&&X.clear(Ee)},this.clearColor=function(){this.clear(!0,!1,!1)},this.clearDepth=function(){this.clear(!1,!0,!1)},this.clearStencil=function(){this.clear(!1,!1,!0)},this.dispose=function(){t.removeEventListener("webglcontextlost",se,!1),t.removeEventListener("webglcontextrestored",qe,!1),t.removeEventListener("webglcontextcreationerror",st,!1),Ie.dispose(),J.dispose(),ae.dispose(),we.dispose(),Ye.dispose(),z.dispose(),_t.dispose(),an.dispose(),q.dispose(),b.dispose(),b.removeEventListener("sessionstart",ot),b.removeEventListener("sessionend",Ut),Ct.stop()},this.renderBufferDirect=function(U,de,_e,Ee,Ae,Ge){de===null&&(de=Q);let Ve=Ae.isMesh&&Ae.matrixWorld.determinant()<0,$e=function(Pt,jt,pn,ft,xt){jt.isScene!==!0&&(jt=Q),Oe.resetTextureUnits();let Zt=jt.fog,di=ft.isMeshStandardMaterial||ft.isMeshLambertMaterial||ft.isMeshPhongMaterial?jt.environment:null,Oi=ee===null?O.outputColorSpace:ee.isXRRenderTarget===!0?ee.texture.colorSpace:ls,$r=ft.isMeshStandardMaterial||ft.isMeshLambertMaterial&&!ft.envMap||ft.isMeshPhongMaterial&&!ft.envMap,pi=Ye.get(ft.envMap||di,$r),Fi=ft.vertexColors===!0&&!!pn.attributes.color&&pn.attributes.color.itemSize===4,zn=!!pn.attributes.tangent&&(!!ft.normalMap||ft.anisotropy>0),Tr=!!pn.morphAttributes.position,on=!!pn.morphAttributes.normal,As=!!pn.morphAttributes.color,Qr=Di;ft.toneMapped&&(ee!==null&&ee.isXRRenderTarget!==!0||(Qr=O.toneMapping));let Cs=pn.morphAttributes.position||pn.morphAttributes.normal||pn.morphAttributes.color,La=Cs!==void 0?Cs.length:0,St=we.get(ft),wi=C.state.lights;if(te===!0&&(W===!0||Pt!==ce)){let Dn=Pt===ce&&ft.id===ie;B.setState(ft,Pt,Dn)}let Ln=!1;ft.version===St.__version?St.needsLights&&St.lightsStateVersion!==wi.state.version||St.outputColorSpace!==Oi||xt.isBatchedMesh&&St.batching===!1?Ln=!0:xt.isBatchedMesh||St.batching!==!0?xt.isBatchedMesh&&St.batchingColor===!0&&xt.colorTexture===null||xt.isBatchedMesh&&St.batchingColor===!1&&xt.colorTexture!==null||xt.isInstancedMesh&&St.instancing===!1?Ln=!0:xt.isInstancedMesh||St.instancing!==!0?xt.isSkinnedMesh&&St.skinning===!1?Ln=!0:xt.isSkinnedMesh||St.skinning!==!0?xt.isInstancedMesh&&St.instancingColor===!0&&xt.instanceColor===null||xt.isInstancedMesh&&St.instancingColor===!1&&xt.instanceColor!==null||xt.isInstancedMesh&&St.instancingMorph===!0&&xt.morphTexture===null||xt.isInstancedMesh&&St.instancingMorph===!1&&xt.morphTexture!==null||St.envMap!==pi||ft.fog===!0&&St.fog!==Zt?Ln=!0:St.numClippingPlanes===void 0||St.numClippingPlanes===B.numPlanes&&St.numIntersection===B.numIntersection?(St.vertexAlphas!==Fi||St.vertexTangents!==zn||St.morphTargets!==Tr||St.morphNormals!==on||St.morphColors!==As||St.toneMapping!==Qr||St.morphTargetsCount!==La)&&(Ln=!0):Ln=!0:Ln=!0:Ln=!0:Ln=!0:(Ln=!0,St.__version=ft.version);let Ai=St.currentProgram;Ln===!0&&(Ai=ti(ft,jt,xt));let Rs=!1,wr=!1,Ar=!1,$t=Ai.getUniforms(),fi=St.uniforms;if(xe.useProgram(Ai.program)&&(Rs=!0,wr=!0,Ar=!0),ft.id!==ie&&(ie=ft.id,wr=!0),Rs||ce!==Pt){xe.buffers.depth.getReversed()&&Pt.reversedDepth!==!0&&(Pt._reversedDepth=!0,Pt.updateProjectionMatrix()),$t.setValue(X,"projectionMatrix",Pt.projectionMatrix),$t.setValue(X,"viewMatrix",Pt.matrixWorldInverse);let Dn=$t.map.cameraPosition;Dn!==void 0&&Dn.setValue(X,F.setFromMatrixPosition(Pt.matrixWorld)),pe.logarithmicDepthBuffer&&$t.setValue(X,"logDepthBufFC",2/(Math.log(Pt.far+1)/Math.LN2)),(ft.isMeshPhongMaterial||ft.isMeshToonMaterial||ft.isMeshLambertMaterial||ft.isMeshBasicMaterial||ft.isMeshStandardMaterial||ft.isShaderMaterial)&&$t.setValue(X,"isOrthographic",Pt.isOrthographicCamera===!0),ce!==Pt&&(ce=Pt,wr=!0,Ar=!0)}if(St.needsLights&&(wi.state.directionalShadowMap.length>0&&$t.setValue(X,"directionalShadowMap",wi.state.directionalShadowMap,Oe),wi.state.spotShadowMap.length>0&&$t.setValue(X,"spotShadowMap",wi.state.spotShadowMap,Oe),wi.state.pointShadowMap.length>0&&$t.setValue(X,"pointShadowMap",wi.state.pointShadowMap,Oe)),xt.isSkinnedMesh){$t.setOptional(X,xt,"bindMatrix"),$t.setOptional(X,xt,"bindMatrixInverse");let Dn=xt.skeleton;Dn&&(Dn.boneTexture===null&&Dn.computeBoneTexture(),$t.setValue(X,"boneTexture",Dn.boneTexture,Oe))}xt.isBatchedMesh&&($t.setOptional(X,xt,"batchingTexture"),$t.setValue(X,"batchingTexture",xt._matricesTexture,Oe),$t.setOptional(X,xt,"batchingIdTexture"),$t.setValue(X,"batchingIdTexture",xt._indirectTexture,Oe),$t.setOptional(X,xt,"batchingColorTexture"),xt._colorsTexture!==null&&$t.setValue(X,"batchingColorTexture",xt._colorsTexture,Oe));let Ps=pn.morphAttributes;Ps.position===void 0&&Ps.normal===void 0&&Ps.color===void 0||Ce.update(xt,pn,Ai),(wr||St.receiveShadow!==xt.receiveShadow)&&(St.receiveShadow=xt.receiveShadow,$t.setValue(X,"receiveShadow",xt.receiveShadow)),(ft.isMeshStandardMaterial||ft.isMeshLambertMaterial||ft.isMeshPhongMaterial)&&ft.envMap===null&&jt.environment!==null&&(fi.envMapIntensity.value=jt.environmentIntensity),fi.dfgLUT!==void 0&&(fi.dfgLUT.value=(Ki===null&&(Ki=new _o(J1,16,16,Aa,Ti),Ki.name="DFG_LUT",Ki.minFilter=En,Ki.magFilter=En,Ki.wrapS=Hr,Ki.wrapT=Hr,Ki.generateMipmaps=!1,Ki.needsUpdate=!0),Ki)),wr&&($t.setValue(X,"toneMappingExposure",O.toneMappingExposure),St.needsLights&&(kn=Ar,(Zn=fi).ambientLightColor.needsUpdate=kn,Zn.lightProbe.needsUpdate=kn,Zn.directionalLights.needsUpdate=kn,Zn.directionalLightShadows.needsUpdate=kn,Zn.pointLights.needsUpdate=kn,Zn.pointLightShadows.needsUpdate=kn,Zn.spotLights.needsUpdate=kn,Zn.spotLightShadows.needsUpdate=kn,Zn.rectAreaLights.needsUpdate=kn,Zn.hemisphereLights.needsUpdate=kn),Zt&&ft.fog===!0&&Z.refreshFogUniforms(fi,Zt),Z.refreshMaterialUniforms(fi,ft,Te,me,C.state.transmissionRenderTarget[Pt.id]),Ra.upload(X,Yt(St),fi,Oe));var Zn,kn;if(ft.isShaderMaterial&&ft.uniformsNeedUpdate===!0&&(Ra.upload(X,Yt(St),fi,Oe),ft.uniformsNeedUpdate=!1),ft.isSpriteMaterial&&$t.setValue(X,"center",xt.center),$t.setValue(X,"modelViewMatrix",xt.modelViewMatrix),$t.setValue(X,"normalMatrix",xt.normalMatrix),$t.setValue(X,"modelMatrix",xt.matrixWorld),ft.isShaderMaterial||ft.isRawShaderMaterial){let Dn=ft.uniformsGroups;for(let tr=0,es=Dn.length;tr<es;tr++){let nr=Dn[tr];an.update(nr,Ai),an.bind(nr,Ai)}}return Ai}(U,de,_e,Ee,Ae);xe.setMaterial(Ee,Ve);let tt=_e.index,vt=1;if(Ee.wireframe===!0){if(tt=he.getWireframeAttribute(_e),tt===void 0)return;vt=2}let ut=_e.drawRange,It=_e.attributes.position,lt=ut.start*vt,Rt=(ut.start+ut.count)*vt;Ge!==null&&(lt=Math.max(lt,Ge.start*vt),Rt=Math.min(Rt,(Ge.start+Ge.count)*vt)),tt!==null?(lt=Math.max(lt,0),Rt=Math.min(Rt,tt.count)):It!=null&&(lt=Math.max(lt,0),Rt=Math.min(Rt,It.count));let en=Rt-lt;if(en<0||en===1/0)return;let Bt;_t.setup(Ae,Ee,$e,_e,tt);let Wt=He;if(tt!==null&&(Bt=A.get(tt),Wt=De,Wt.setIndex(Bt)),Ae.isMesh)Ee.wireframe===!0?(xe.setLineWidth(Ee.wireframeLinewidth*ge()),Wt.setMode(X.LINES)):Wt.setMode(X.TRIANGLES);else if(Ae.isLine){let Pt=Ee.linewidth;Pt===void 0&&(Pt=1),xe.setLineWidth(Pt*ge()),Ae.isLineSegments?Wt.setMode(X.LINES):Ae.isLineLoop?Wt.setMode(X.LINE_LOOP):Wt.setMode(X.LINE_STRIP)}else Ae.isPoints?Wt.setMode(X.POINTS):Ae.isSprite&&Wt.setMode(X.TRIANGLES);if(Ae.isBatchedMesh)if(Ae._multiDrawInstances!==null)uo("WebGLRenderer: renderMultiDrawInstances has been deprecated and will be removed in r184. Append to renderMultiDraw arguments and use indirection."),Wt.renderMultiDrawInstances(Ae._multiDrawStarts,Ae._multiDrawCounts,Ae._multiDrawCount,Ae._multiDrawInstances);else if($.get("WEBGL_multi_draw"))Wt.renderMultiDraw(Ae._multiDrawStarts,Ae._multiDrawCounts,Ae._multiDrawCount);else{let Pt=Ae._multiDrawStarts,jt=Ae._multiDrawCounts,pn=Ae._multiDrawCount,ft=tt?A.get(tt).bytesPerElement:1,xt=we.get(Ee).currentProgram.getUniforms();for(let Zt=0;Zt<pn;Zt++)xt.setValue(X,"_gl_DrawID",Zt),Wt.render(Pt[Zt]/ft,jt[Zt])}else if(Ae.isInstancedMesh)Wt.renderInstances(lt,en,Ae.count);else if(_e.isInstancedBufferGeometry){let Pt=_e._maxInstanceCount!==void 0?_e._maxInstanceCount:1/0,jt=Math.min(_e.instanceCount,Pt);Wt.renderInstances(lt,en,jt)}else Wt.render(lt,en)},this.compile=function(U,de,_e=null){_e===null&&(_e=U),C=ae.get(_e),C.init(de),k.push(C),_e.traverseVisible(function(Ae){Ae.isLight&&Ae.layers.test(de.layers)&&(C.pushLight(Ae),Ae.castShadow&&C.pushShadow(Ae))}),U!==_e&&U.traverseVisible(function(Ae){Ae.isLight&&Ae.layers.test(de.layers)&&(C.pushLight(Ae),Ae.castShadow&&C.pushShadow(Ae))}),C.setupLights();let Ee=new Set;return U.traverse(function(Ae){if(!(Ae.isMesh||Ae.isPoints||Ae.isLine||Ae.isSprite))return;let Ge=Ae.material;if(Ge)if(Array.isArray(Ge))for(let Ve=0;Ve<Ge.length;Ve++){let $e=Ge[Ve];Qe($e,_e,Ae),Ee.add($e)}else Qe(Ge,_e,Ae),Ee.add(Ge)}),C=k.pop(),Ee},this.compileAsync=function(U,de,_e=null){let Ee=this.compile(U,de,_e);return new Promise(Ae=>{function Ge(){Ee.forEach(function(Ve){we.get(Ve).currentProgram.isReady()&&Ee.delete(Ve)}),Ee.size!==0?setTimeout(Ge,10):Ae(U)}$.get("KHR_parallel_shader_compile")!==null?Ge():setTimeout(Ge,10)})};let Ke=null;function ot(){Ct.stop()}function Ut(){Ct.start()}let Ct=new Wm;function Tt(U,de,_e,Ee){if(U.visible===!1)return;if(U.layers.test(de.layers)){if(U.isGroup)_e=U.renderOrder;else if(U.isLOD)U.autoUpdate===!0&&U.update(de);else if(U.isLight)C.pushLight(U),U.castShadow&&C.pushShadow(U);else if(U.isSprite){if(!U.frustumCulled||I.intersectsSprite(U)){Ee&&K.setFromMatrixPosition(U.matrixWorld).applyMatrix4(R);let Ge=z.update(U),Ve=U.material;Ve.visible&&T.push(U,Ge,Ve,_e,K.z,null)}}else if((U.isMesh||U.isLine||U.isPoints)&&(!U.frustumCulled||I.intersectsObject(U))){let Ge=z.update(U),Ve=U.material;if(Ee&&(U.boundingSphere!==void 0?(U.boundingSphere===null&&U.computeBoundingSphere(),K.copy(U.boundingSphere.center)):(Ge.boundingSphere===null&&Ge.computeBoundingSphere(),K.copy(Ge.boundingSphere.center)),K.applyMatrix4(U.matrixWorld).applyMatrix4(R)),Array.isArray(Ve)){let $e=Ge.groups;for(let tt=0,vt=$e.length;tt<vt;tt++){let ut=$e[tt],It=Ve[ut.materialIndex];It&&It.visible&&T.push(U,Ge,It,_e,K.z,ut)}}else Ve.visible&&T.push(U,Ge,Ve,_e,K.z,null)}}let Ae=U.children;for(let Ge=0,Ve=Ae.length;Ge<Ve;Ge++)Tt(Ae[Ge],de,_e,Ee)}function dn(U,de,_e,Ee){let{opaque:Ae,transmissive:Ge,transparent:Ve}=U;C.setupLightsView(_e),te===!0&&B.setGlobalState(O.clippingPlanes,_e),Ee&&xe.viewport(ue.copy(Ee)),Ae.length>0&&pt(Ae,de,_e),Ge.length>0&&pt(Ge,de,_e),Ve.length>0&&pt(Ve,de,_e),xe.buffers.depth.setTest(!0),xe.buffers.depth.setMask(!0),xe.buffers.color.setMask(!0),xe.setPolygonOffset(!1)}function Kt(U,de,_e,Ee){if((_e.isScene===!0?_e.overrideMaterial:null)!==null)return;if(C.state.transmissionRenderTarget[Ee.id]===void 0){let It=$.has("EXT_color_buffer_half_float")||$.has("EXT_color_buffer_float");C.state.transmissionRenderTarget[Ee.id]=new Cn(1,1,{generateMipmaps:!0,type:It?Ti:ui,minFilter:xs,samples:pe.samples,stencilBuffer:s,resolveDepthBuffer:!1,resolveStencilBuffer:!1,colorSpace:Ft.workingColorSpace})}let Ae=C.state.transmissionRenderTarget[Ee.id],Ge=Ee.viewport||ue;Ae.setSize(Ge.z*O.transmissionResolutionScale,Ge.w*O.transmissionResolutionScale);let Ve=O.getRenderTarget(),$e=O.getActiveCubeFace(),tt=O.getActiveMipmapLevel();O.setRenderTarget(Ae),O.getClearColor(Se),ke=O.getClearAlpha(),ke<1&&O.setClearColor(16777215,.5),O.clear(),Me&&Ie.render(_e);let vt=O.toneMapping;O.toneMapping=Di;let ut=Ee.viewport;if(Ee.viewport!==void 0&&(Ee.viewport=void 0),C.setupLightsView(Ee),te===!0&&B.setGlobalState(O.clippingPlanes,Ee),pt(U,_e,Ee),Oe.updateMultisampleRenderTarget(Ae),Oe.updateRenderTargetMipmap(Ae),$.has("WEBGL_multisampled_render_to_texture")===!1){let It=!1;for(let lt=0,Rt=de.length;lt<Rt;lt++){let en=de[lt],{object:Bt,geometry:Wt,material:Pt,group:jt}=en;if(Pt.side===Yn&&Bt.layers.test(Ee.layers)){let pn=Pt.side;Pt.side=Qn,Pt.needsUpdate=!0,rn(Bt,_e,Ee,Wt,Pt,jt),Pt.side=pn,Pt.needsUpdate=!0,It=!0}}It===!0&&(Oe.updateMultisampleRenderTarget(Ae),Oe.updateRenderTargetMipmap(Ae))}O.setRenderTarget(Ve,$e,tt),O.setClearColor(Se,ke),ut!==void 0&&(Ee.viewport=ut),O.toneMapping=vt}function pt(U,de,_e){let Ee=de.isScene===!0?de.overrideMaterial:null;for(let Ae=0,Ge=U.length;Ae<Ge;Ae++){let Ve=U[Ae],{object:$e,geometry:tt,group:vt}=Ve,ut=Ve.material;ut.allowOverride===!0&&Ee!==null&&(ut=Ee),$e.layers.test(_e.layers)&&rn($e,de,_e,tt,ut,vt)}}function rn(U,de,_e,Ee,Ae,Ge){U.onBeforeRender(O,de,_e,Ee,Ae,Ge),U.modelViewMatrix.multiplyMatrices(_e.matrixWorldInverse,U.matrixWorld),U.normalMatrix.getNormalMatrix(U.modelViewMatrix),Ae.onBeforeRender(O,de,_e,Ee,U,Ge),Ae.transparent===!0&&Ae.side===Yn&&Ae.forceSinglePass===!1?(Ae.side=Qn,Ae.needsUpdate=!0,O.renderBufferDirect(_e,de,Ee,Ae,U,Ge),Ae.side=ba,Ae.needsUpdate=!0,O.renderBufferDirect(_e,de,Ee,Ae,U,Ge),Ae.side=Yn):O.renderBufferDirect(_e,de,Ee,Ae,U,Ge),U.onAfterRender(O,de,_e,Ee,Ae,Ge)}function ti(U,de,_e){de.isScene!==!0&&(de=Q);let Ee=we.get(U),Ae=C.state.lights,Ge=C.state.shadowsArray,Ve=Ae.state.version,$e=q.getParameters(U,Ae.state,Ge,de,_e),tt=q.getProgramCacheKey($e),vt=Ee.programs;Ee.environment=U.isMeshStandardMaterial||U.isMeshLambertMaterial||U.isMeshPhongMaterial?de.environment:null,Ee.fog=de.fog;let ut=U.isMeshStandardMaterial||U.isMeshLambertMaterial&&!U.envMap||U.isMeshPhongMaterial&&!U.envMap;Ee.envMap=Ye.get(U.envMap||Ee.environment,ut),Ee.envMapRotation=Ee.environment!==null&&U.envMap===null?de.environmentRotation:U.envMapRotation,vt===void 0&&(U.addEventListener("dispose",ht),vt=new Map,Ee.programs=vt);let It=vt.get(tt);if(It!==void 0){if(Ee.currentProgram===It&&Ee.lightsStateVersion===Ve)return kt(U,$e),It}else $e.uniforms=q.getUniforms(U),U.onBeforeCompile($e,O),It=q.acquireProgram($e,tt),vt.set(tt,It),Ee.uniforms=$e.uniforms;let lt=Ee.uniforms;return(U.isShaderMaterial||U.isRawShaderMaterial)&&U.clipping!==!0||(lt.clippingPlanes=B.uniform),kt(U,$e),Ee.needsLights=function(Rt){return Rt.isMeshLambertMaterial||Rt.isMeshToonMaterial||Rt.isMeshPhongMaterial||Rt.isMeshStandardMaterial||Rt.isShadowMaterial||Rt.isShaderMaterial&&Rt.lights===!0}(U),Ee.lightsStateVersion=Ve,Ee.needsLights&&(lt.ambientLightColor.value=Ae.state.ambient,lt.lightProbe.value=Ae.state.probe,lt.directionalLights.value=Ae.state.directional,lt.directionalLightShadows.value=Ae.state.directionalShadow,lt.spotLights.value=Ae.state.spot,lt.spotLightShadows.value=Ae.state.spotShadow,lt.rectAreaLights.value=Ae.state.rectArea,lt.ltc_1.value=Ae.state.rectAreaLTC1,lt.ltc_2.value=Ae.state.rectAreaLTC2,lt.pointLights.value=Ae.state.point,lt.pointLightShadows.value=Ae.state.pointShadow,lt.hemisphereLights.value=Ae.state.hemi,lt.directionalShadowMatrix.value=Ae.state.directionalShadowMatrix,lt.spotLightMatrix.value=Ae.state.spotLightMatrix,lt.spotLightMap.value=Ae.state.spotLightMap,lt.pointShadowMatrix.value=Ae.state.pointShadowMatrix),Ee.currentProgram=It,Ee.uniformsList=null,It}function Yt(U){if(U.uniformsList===null){let de=U.currentProgram.getUniforms();U.uniformsList=Ra.seqWithValue(de.seq,U.uniforms)}return U.uniformsList}function kt(U,de){let _e=we.get(U);_e.outputColorSpace=de.outputColorSpace,_e.batching=de.batching,_e.batchingColor=de.batchingColor,_e.instancing=de.instancing,_e.instancingColor=de.instancingColor,_e.instancingMorph=de.instancingMorph,_e.skinning=de.skinning,_e.morphTargets=de.morphTargets,_e.morphNormals=de.morphNormals,_e.morphColors=de.morphColors,_e.morphTargetsCount=de.morphTargetsCount,_e.numClippingPlanes=de.numClippingPlanes,_e.numIntersection=de.numClipIntersection,_e.vertexAlphas=de.vertexAlphas,_e.vertexTangents=de.vertexTangents,_e.toneMapping=de.toneMapping}Ct.setAnimationLoop(function(U){Ke&&Ke(U)}),typeof self<"u"&&Ct.setContext(self),this.setAnimationLoop=function(U){Ke=U,b.setAnimationLoop(U),U===null?Ct.stop():Ct.start()},b.addEventListener("sessionstart",ot),b.addEventListener("sessionend",Ut),this.render=function(U,de){if(de!==void 0&&de.isCamera!==!0)return void gt("WebGLRenderer.render: camera is not an instance of THREE.Camera.");if(Y===!0)return;let _e=b.enabled===!0&&b.isPresenting===!0,Ee=G!==null&&(ee===null||_e)&&G.begin(O,ee);if(U.matrixWorldAutoUpdate===!0&&U.updateMatrixWorld(),de.parent===null&&de.matrixWorldAutoUpdate===!0&&de.updateMatrixWorld(),b.enabled!==!0||b.isPresenting!==!0||G!==null&&G.isCompositing()!==!1||(b.cameraAutoUpdate===!0&&b.updateCamera(de),de=b.getCamera()),U.isScene===!0&&U.onBeforeRender(O,U,de,ee),C=ae.get(U,k.length),C.init(de),k.push(C),R.multiplyMatrices(de.projectionMatrix,de.matrixWorldInverse),I.setFromProjectionMatrix(R,br,de.reversedDepth),W=this.localClippingEnabled,te=B.init(this.clippingPlanes,W),T=J.get(U,P.length),T.init(),P.push(T),b.enabled===!0&&b.isPresenting===!0){let Ge=O.xr.getDepthSensingMesh();Ge!==null&&Tt(Ge,de,-1/0,O.sortObjects)}Tt(U,de,0,O.sortObjects),T.finish(),O.sortObjects===!0&&T.sort(Le,Ne),Me=b.enabled===!1||b.isPresenting===!1||b.hasDepthSensing()===!1,Me&&Ie.addToRenderList(T,U),this.info.render.frame++,te===!0&&B.beginShadows();let Ae=C.state.shadowsArray;if(be.render(Ae,U,de),te===!0&&B.endShadows(),this.info.autoReset===!0&&this.info.reset(),(Ee&&G.hasRenderPass())===!1){let Ge=T.opaque,Ve=T.transmissive;if(C.setupLights(),de.isArrayCamera){let $e=de.cameras;if(Ve.length>0)for(let tt=0,vt=$e.length;tt<vt;tt++)Kt(Ge,Ve,U,$e[tt]);Me&&Ie.render(U);for(let tt=0,vt=$e.length;tt<vt;tt++){let ut=$e[tt];dn(T,U,ut,ut.viewport)}}else Ve.length>0&&Kt(Ge,Ve,U,de),Me&&Ie.render(U),dn(T,U,de)}ee!==null&&ne===0&&(Oe.updateMultisampleRenderTarget(ee),Oe.updateRenderTargetMipmap(ee)),Ee&&G.end(O),U.isScene===!0&&U.onAfterRender(O,U,de),_t.resetDefaultState(),ie=-1,ce=null,k.pop(),k.length>0?(C=k[k.length-1],te===!0&&B.setGlobalState(O.clippingPlanes,C.state.camera)):C=null,P.pop(),T=P.length>0?P[P.length-1]:null},this.getActiveCubeFace=function(){return re},this.getActiveMipmapLevel=function(){return ne},this.getRenderTarget=function(){return ee},this.setRenderTargetTextures=function(U,de,_e){let Ee=we.get(U);Ee.__autoAllocateDepthBuffer=U.resolveDepthBuffer===!1,Ee.__autoAllocateDepthBuffer===!1&&(Ee.__useRenderToTexture=!1),we.get(U.texture).__webglTexture=de,we.get(U.depthTexture).__webglTexture=Ee.__autoAllocateDepthBuffer?void 0:_e,Ee.__hasExternalTextures=!0},this.setRenderTargetFramebuffer=function(U,de){let _e=we.get(U);_e.__webglFramebuffer=de,_e.__useDefaultFramebuffer=de===void 0};let Qi=X.createFramebuffer();this.setRenderTarget=function(U,de=0,_e=0){ee=U,re=de,ne=_e;let Ee=null,Ae=!1,Ge=!1;if(U){let Ve=we.get(U);if(Ve.__useDefaultFramebuffer!==void 0)return xe.bindFramebuffer(X.FRAMEBUFFER,Ve.__webglFramebuffer),ue.copy(U.viewport),oe.copy(U.scissor),ve=U.scissorTest,xe.viewport(ue),xe.scissor(oe),xe.setScissorTest(ve),void(ie=-1);if(Ve.__webglFramebuffer===void 0)Oe.setupRenderTarget(U);else if(Ve.__hasExternalTextures)Oe.rebindTextures(U,we.get(U.texture).__webglTexture,we.get(U.depthTexture).__webglTexture);else if(U.depthBuffer){let vt=U.depthTexture;if(Ve.__boundDepthTexture!==vt){if(vt!==null&&we.has(vt)&&(U.width!==vt.image.width||U.height!==vt.image.height))throw new Error("WebGLRenderTarget: Attached DepthTexture is initialized to the incorrect size.");Oe.setupDepthRenderbuffer(U)}}let $e=U.texture;($e.isData3DTexture||$e.isDataArrayTexture||$e.isCompressedArrayTexture)&&(Ge=!0);let tt=we.get(U).__webglFramebuffer;U.isWebGLCubeRenderTarget?(Ee=Array.isArray(tt[de])?tt[de][_e]:tt[de],Ae=!0):Ee=U.samples>0&&Oe.useMultisampledRTT(U)===!1?we.get(U).__webglMultisampledFramebuffer:Array.isArray(tt)?tt[_e]:tt,ue.copy(U.viewport),oe.copy(U.scissor),ve=U.scissorTest}else ue.copy(Je).multiplyScalar(Te).floor(),oe.copy(Xe).multiplyScalar(Te).floor(),ve=D;if(_e!==0&&(Ee=Qi),xe.bindFramebuffer(X.FRAMEBUFFER,Ee)&&xe.drawBuffers(U,Ee),xe.viewport(ue),xe.scissor(oe),xe.setScissorTest(ve),Ae){let Ve=we.get(U.texture);X.framebufferTexture2D(X.FRAMEBUFFER,X.COLOR_ATTACHMENT0,X.TEXTURE_CUBE_MAP_POSITIVE_X+de,Ve.__webglTexture,_e)}else if(Ge){let Ve=de;for(let $e=0;$e<U.textures.length;$e++){let tt=we.get(U.textures[$e]);X.framebufferTextureLayer(X.FRAMEBUFFER,X.COLOR_ATTACHMENT0+$e,tt.__webglTexture,_e,Ve)}}else if(U!==null&&_e!==0){let Ve=we.get(U.texture);X.framebufferTexture2D(X.FRAMEBUFFER,X.COLOR_ATTACHMENT0,X.TEXTURE_2D,Ve.__webglTexture,_e)}ie=-1},this.readRenderTargetPixels=function(U,de,_e,Ee,Ae,Ge,Ve,$e=0){if(!U||!U.isWebGLRenderTarget)return void gt("WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let tt=we.get(U).__webglFramebuffer;if(U.isWebGLCubeRenderTarget&&Ve!==void 0&&(tt=tt[Ve]),tt){xe.bindFramebuffer(X.FRAMEBUFFER,tt);try{let vt=U.textures[$e],ut=vt.format,It=vt.type;if(U.textures.length>1&&X.readBuffer(X.COLOR_ATTACHMENT0+$e),!pe.textureFormatReadable(ut))return void gt("WebGLRenderer.readRenderTargetPixels: renderTarget is not in RGBA or implementation defined format.");if(!pe.textureTypeReadable(It))return void gt("WebGLRenderer.readRenderTargetPixels: renderTarget is not in UnsignedByteType or implementation defined type.");de>=0&&de<=U.width-Ee&&_e>=0&&_e<=U.height-Ae&&X.readPixels(de,_e,Ee,Ae,it.convert(ut),it.convert(It),Ge)}finally{let vt=ee!==null?we.get(ee).__webglFramebuffer:null;xe.bindFramebuffer(X.FRAMEBUFFER,vt)}}},this.readRenderTargetPixelsAsync=async function(U,de,_e,Ee,Ae,Ge,Ve,$e=0){if(!U||!U.isWebGLRenderTarget)throw new Error("THREE.WebGLRenderer.readRenderTargetPixels: renderTarget is not THREE.WebGLRenderTarget.");let tt=we.get(U).__webglFramebuffer;if(U.isWebGLCubeRenderTarget&&Ve!==void 0&&(tt=tt[Ve]),tt){if(de>=0&&de<=U.width-Ee&&_e>=0&&_e<=U.height-Ae){xe.bindFramebuffer(X.FRAMEBUFFER,tt);let vt=U.textures[$e],ut=vt.format,It=vt.type;if(U.textures.length>1&&X.readBuffer(X.COLOR_ATTACHMENT0+$e),!pe.textureFormatReadable(ut))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in RGBA or implementation defined format.");if(!pe.textureTypeReadable(It))throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: renderTarget is not in UnsignedByteType or implementation defined type.");let lt=X.createBuffer();X.bindBuffer(X.PIXEL_PACK_BUFFER,lt),X.bufferData(X.PIXEL_PACK_BUFFER,Ge.byteLength,X.STREAM_READ),X.readPixels(de,_e,Ee,Ae,it.convert(ut),it.convert(It),0);let Rt=ee!==null?we.get(ee).__webglFramebuffer:null;xe.bindFramebuffer(X.FRAMEBUFFER,Rt);let en=X.fenceSync(X.SYNC_GPU_COMMANDS_COMPLETE,0);return X.flush(),await fm(X,en,4),X.bindBuffer(X.PIXEL_PACK_BUFFER,lt),X.getBufferSubData(X.PIXEL_PACK_BUFFER,0,Ge),X.deleteBuffer(lt),X.deleteSync(en),Ge}throw new Error("THREE.WebGLRenderer.readRenderTargetPixelsAsync: requested read bounds are out of range.")}},this.copyFramebufferToTexture=function(U,de=null,_e=0){let Ee=Math.pow(2,-_e),Ae=Math.floor(U.image.width*Ee),Ge=Math.floor(U.image.height*Ee),Ve=de!==null?de.x:0,$e=de!==null?de.y:0;Oe.setTexture2D(U,0),X.copyTexSubImage2D(X.TEXTURE_2D,_e,0,0,Ve,$e,Ae,Ge),xe.unbindTexture()};let ni=X.createFramebuffer(),er=X.createFramebuffer();this.copyTextureToTexture=function(U,de,_e=null,Ee=null,Ae=0,Ge=0){let Ve,$e,tt,vt,ut,It,lt,Rt,en,Bt=U.isCompressedTexture?U.mipmaps[Ge]:U.image;if(_e!==null)Ve=_e.max.x-_e.min.x,$e=_e.max.y-_e.min.y,tt=_e.isBox3?_e.max.z-_e.min.z:1,vt=_e.min.x,ut=_e.min.y,It=_e.isBox3?_e.min.z:0;else{let pi=Math.pow(2,-Ae);Ve=Math.floor(Bt.width*pi),$e=Math.floor(Bt.height*pi),tt=U.isDataArrayTexture?Bt.depth:U.isData3DTexture?Math.floor(Bt.depth*pi):1,vt=0,ut=0,It=0}Ee!==null?(lt=Ee.x,Rt=Ee.y,en=Ee.z):(lt=0,Rt=0,en=0);let Wt=it.convert(de.format),Pt=it.convert(de.type),jt;de.isData3DTexture?(Oe.setTexture3D(de,0),jt=X.TEXTURE_3D):de.isDataArrayTexture||de.isCompressedArrayTexture?(Oe.setTexture2DArray(de,0),jt=X.TEXTURE_2D_ARRAY):(Oe.setTexture2D(de,0),jt=X.TEXTURE_2D),X.pixelStorei(X.UNPACK_FLIP_Y_WEBGL,de.flipY),X.pixelStorei(X.UNPACK_PREMULTIPLY_ALPHA_WEBGL,de.premultiplyAlpha),X.pixelStorei(X.UNPACK_ALIGNMENT,de.unpackAlignment);let pn=X.getParameter(X.UNPACK_ROW_LENGTH),ft=X.getParameter(X.UNPACK_IMAGE_HEIGHT),xt=X.getParameter(X.UNPACK_SKIP_PIXELS),Zt=X.getParameter(X.UNPACK_SKIP_ROWS),di=X.getParameter(X.UNPACK_SKIP_IMAGES);X.pixelStorei(X.UNPACK_ROW_LENGTH,Bt.width),X.pixelStorei(X.UNPACK_IMAGE_HEIGHT,Bt.height),X.pixelStorei(X.UNPACK_SKIP_PIXELS,vt),X.pixelStorei(X.UNPACK_SKIP_ROWS,ut),X.pixelStorei(X.UNPACK_SKIP_IMAGES,It);let Oi=U.isDataArrayTexture||U.isData3DTexture,$r=de.isDataArrayTexture||de.isData3DTexture;if(U.isDepthTexture){let pi=we.get(U),Fi=we.get(de),zn=we.get(pi.__renderTarget),Tr=we.get(Fi.__renderTarget);xe.bindFramebuffer(X.READ_FRAMEBUFFER,zn.__webglFramebuffer),xe.bindFramebuffer(X.DRAW_FRAMEBUFFER,Tr.__webglFramebuffer);for(let on=0;on<tt;on++)Oi&&(X.framebufferTextureLayer(X.READ_FRAMEBUFFER,X.COLOR_ATTACHMENT0,we.get(U).__webglTexture,Ae,It+on),X.framebufferTextureLayer(X.DRAW_FRAMEBUFFER,X.COLOR_ATTACHMENT0,we.get(de).__webglTexture,Ge,en+on)),X.blitFramebuffer(vt,ut,Ve,$e,lt,Rt,Ve,$e,X.DEPTH_BUFFER_BIT,X.NEAREST);xe.bindFramebuffer(X.READ_FRAMEBUFFER,null),xe.bindFramebuffer(X.DRAW_FRAMEBUFFER,null)}else if(Ae!==0||U.isRenderTargetTexture||we.has(U)){let pi=we.get(U),Fi=we.get(de);xe.bindFramebuffer(X.READ_FRAMEBUFFER,ni),xe.bindFramebuffer(X.DRAW_FRAMEBUFFER,er);for(let zn=0;zn<tt;zn++)Oi?X.framebufferTextureLayer(X.READ_FRAMEBUFFER,X.COLOR_ATTACHMENT0,pi.__webglTexture,Ae,It+zn):X.framebufferTexture2D(X.READ_FRAMEBUFFER,X.COLOR_ATTACHMENT0,X.TEXTURE_2D,pi.__webglTexture,Ae),$r?X.framebufferTextureLayer(X.DRAW_FRAMEBUFFER,X.COLOR_ATTACHMENT0,Fi.__webglTexture,Ge,en+zn):X.framebufferTexture2D(X.DRAW_FRAMEBUFFER,X.COLOR_ATTACHMENT0,X.TEXTURE_2D,Fi.__webglTexture,Ge),Ae!==0?X.blitFramebuffer(vt,ut,Ve,$e,lt,Rt,Ve,$e,X.COLOR_BUFFER_BIT,X.NEAREST):$r?X.copyTexSubImage3D(jt,Ge,lt,Rt,en+zn,vt,ut,Ve,$e):X.copyTexSubImage2D(jt,Ge,lt,Rt,vt,ut,Ve,$e);xe.bindFramebuffer(X.READ_FRAMEBUFFER,null),xe.bindFramebuffer(X.DRAW_FRAMEBUFFER,null)}else $r?U.isDataTexture||U.isData3DTexture?X.texSubImage3D(jt,Ge,lt,Rt,en,Ve,$e,tt,Wt,Pt,Bt.data):de.isCompressedArrayTexture?X.compressedTexSubImage3D(jt,Ge,lt,Rt,en,Ve,$e,tt,Wt,Bt.data):X.texSubImage3D(jt,Ge,lt,Rt,en,Ve,$e,tt,Wt,Pt,Bt):U.isDataTexture?X.texSubImage2D(X.TEXTURE_2D,Ge,lt,Rt,Ve,$e,Wt,Pt,Bt.data):U.isCompressedTexture?X.compressedTexSubImage2D(X.TEXTURE_2D,Ge,lt,Rt,Bt.width,Bt.height,Wt,Bt.data):X.texSubImage2D(X.TEXTURE_2D,Ge,lt,Rt,Ve,$e,Wt,Pt,Bt);X.pixelStorei(X.UNPACK_ROW_LENGTH,pn),X.pixelStorei(X.UNPACK_IMAGE_HEIGHT,ft),X.pixelStorei(X.UNPACK_SKIP_PIXELS,xt),X.pixelStorei(X.UNPACK_SKIP_ROWS,Zt),X.pixelStorei(X.UNPACK_SKIP_IMAGES,di),Ge===0&&de.generateMipmaps&&X.generateMipmap(jt),xe.unbindTexture()},this.initRenderTarget=function(U){we.get(U).__webglFramebuffer===void 0&&Oe.setupRenderTarget(U)},this.initTexture=function(U){U.isCubeTexture?Oe.setTextureCube(U,0):U.isData3DTexture?Oe.setTexture3D(U,0):U.isDataArrayTexture||U.isCompressedArrayTexture?Oe.setTexture2DArray(U,0):Oe.setTexture2D(U,0),xe.unbindTexture()},this.resetState=function(){re=0,ne=0,ee=null,xe.reset(),_t.reset()},typeof __THREE_DEVTOOLS__<"u"&&__THREE_DEVTOOLS__.dispatchEvent(new CustomEvent("observe",{detail:this}))}get coordinateSystem(){return br}get outputColorSpace(){return this._outputColorSpace}set outputColorSpace(e){this._outputColorSpace=e;let t=this.getContext();t.drawingBufferColorSpace=Ft._getDrawingBufferColorSpace(e),t.unpackColorSpace=Ft._getUnpackColorSpace()}};var Zm={type:"change"},Kd={type:"start"},Km={type:"end"},gh=new Yi,Jm=new wn,K1=Math.cos(70*et.DEG2RAD),Mn=new L,ei=2*Math.PI,Jt={NONE:-1,ROTATE:0,DOLLY:1,PAN:2,TOUCH_ROTATE:3,TOUCH_PAN:4,TOUCH_DOLLY_PAN:5,TOUCH_DOLLY_ROTATE:6},Jd=1e-6,vh=class extends ko{constructor(e,t=null){super(e,t),this.state=Jt.NONE,this.target=new L,this.cursor=new L,this.minDistance=0,this.maxDistance=1/0,this.minZoom=0,this.maxZoom=1/0,this.minTargetRadius=0,this.maxTargetRadius=1/0,this.minPolarAngle=0,this.maxPolarAngle=Math.PI,this.minAzimuthAngle=-1/0,this.maxAzimuthAngle=1/0,this.enableDamping=!1,this.dampingFactor=.05,this.enableZoom=!0,this.zoomSpeed=1,this.enableRotate=!0,this.rotateSpeed=1,this.keyRotateSpeed=1,this.enablePan=!0,this.panSpeed=1,this.screenSpacePanning=!0,this.keyPanSpeed=7,this.zoomToCursor=!1,this.autoRotate=!1,this.autoRotateSpeed=2,this.keys={LEFT:"ArrowLeft",UP:"ArrowUp",RIGHT:"ArrowRight",BOTTOM:"ArrowDown"},this.mouseButtons={LEFT:Yr.ROTATE,MIDDLE:Yr.DOLLY,RIGHT:Yr.PAN},this.touches={ONE:Zr.ROTATE,TWO:Zr.DOLLY_PAN},this.target0=this.target.clone(),this.position0=this.object.position.clone(),this.zoom0=this.object.zoom,this._cursorStyle="auto",this._domElementKeyEvents=null,this._lastPosition=new L,this._lastQuaternion=new sn,this._lastTargetPosition=new L,this._quat=new sn().setFromUnitVectors(e.up,new L(0,1,0)),this._quatInverse=this._quat.clone().invert(),this._spherical=new ya,this._sphericalDelta=new ya,this._scale=1,this._panOffset=new L,this._rotateStart=new Ue,this._rotateEnd=new Ue,this._rotateDelta=new Ue,this._panStart=new Ue,this._panEnd=new Ue,this._panDelta=new Ue,this._dollyStart=new Ue,this._dollyEnd=new Ue,this._dollyDelta=new Ue,this._dollyDirection=new L,this._mouse=new Ue,this._performCursorZoom=!1,this._pointers=[],this._pointerPositions={},this._controlActive=!1,this._onPointerMove=Q1.bind(this),this._onPointerDown=$1.bind(this),this._onPointerUp=ev.bind(this),this._onContextMenu=ov.bind(this),this._onMouseWheel=iv.bind(this),this._onKeyDown=rv.bind(this),this._onTouchStart=sv.bind(this),this._onTouchMove=av.bind(this),this._onMouseDown=tv.bind(this),this._onMouseMove=nv.bind(this),this._interceptControlDown=lv.bind(this),this._interceptControlUp=cv.bind(this),this.domElement!==null&&this.connect(this.domElement),this.update()}set cursorStyle(e){this._cursorStyle=e,e==="grab"?this.domElement.style.cursor="grab":this.domElement.style.cursor="auto"}get cursorStyle(){return this._cursorStyle}connect(e){super.connect(e),this.domElement.addEventListener("pointerdown",this._onPointerDown),this.domElement.addEventListener("pointercancel",this._onPointerUp),this.domElement.addEventListener("contextmenu",this._onContextMenu),this.domElement.addEventListener("wheel",this._onMouseWheel,{passive:!1}),this.domElement.getRootNode().addEventListener("keydown",this._interceptControlDown,{passive:!0,capture:!0}),this.domElement.style.touchAction="none"}disconnect(){this.domElement.removeEventListener("pointerdown",this._onPointerDown),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.domElement.removeEventListener("pointercancel",this._onPointerUp),this.domElement.removeEventListener("wheel",this._onMouseWheel),this.domElement.removeEventListener("contextmenu",this._onContextMenu),this.stopListenToKeyEvents(),this.domElement.getRootNode().removeEventListener("keydown",this._interceptControlDown,{capture:!0}),this.domElement.style.touchAction="auto"}dispose(){this.disconnect()}getPolarAngle(){return this._spherical.phi}getAzimuthalAngle(){return this._spherical.theta}getDistance(){return this.object.position.distanceTo(this.target)}listenToKeyEvents(e){e.addEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=e}stopListenToKeyEvents(){this._domElementKeyEvents!==null&&(this._domElementKeyEvents.removeEventListener("keydown",this._onKeyDown),this._domElementKeyEvents=null)}saveState(){this.target0.copy(this.target),this.position0.copy(this.object.position),this.zoom0=this.object.zoom}reset(){this.target.copy(this.target0),this.object.position.copy(this.position0),this.object.zoom=this.zoom0,this.object.updateProjectionMatrix(),this.dispatchEvent(Zm),this.update(),this.state=Jt.NONE}pan(e,t){this._pan(e,t),this.update()}dollyIn(e){this._dollyIn(e),this.update()}dollyOut(e){this._dollyOut(e),this.update()}rotateLeft(e){this._rotateLeft(e),this.update()}rotateUp(e){this._rotateUp(e),this.update()}update(e=null){let t=this.object.position;Mn.copy(t).sub(this.target),Mn.applyQuaternion(this._quat),this._spherical.setFromVector3(Mn),this.autoRotate&&this.state===Jt.NONE&&this._rotateLeft(this._getAutoRotationAngle(e)),this.enableDamping?(this._spherical.theta+=this._sphericalDelta.theta*this.dampingFactor,this._spherical.phi+=this._sphericalDelta.phi*this.dampingFactor):(this._spherical.theta+=this._sphericalDelta.theta,this._spherical.phi+=this._sphericalDelta.phi);let n=this.minAzimuthAngle,i=this.maxAzimuthAngle;isFinite(n)&&isFinite(i)&&(n<-Math.PI?n+=ei:n>Math.PI&&(n-=ei),i<-Math.PI?i+=ei:i>Math.PI&&(i-=ei),n<=i?this._spherical.theta=Math.max(n,Math.min(i,this._spherical.theta)):this._spherical.theta=this._spherical.theta>(n+i)/2?Math.max(n,this._spherical.theta):Math.min(i,this._spherical.theta)),this._spherical.phi=Math.max(this.minPolarAngle,Math.min(this.maxPolarAngle,this._spherical.phi)),this._spherical.makeSafe(),this.enableDamping===!0?this.target.addScaledVector(this._panOffset,this.dampingFactor):this.target.add(this._panOffset),this.target.sub(this.cursor),this.target.clampLength(this.minTargetRadius,this.maxTargetRadius),this.target.add(this.cursor);let s=!1;if(this.zoomToCursor&&this._performCursorZoom||this.object.isOrthographicCamera)this._spherical.radius=this._clampDistance(this._spherical.radius);else{let a=this._spherical.radius;this._spherical.radius=this._clampDistance(this._spherical.radius*this._scale),s=a!=this._spherical.radius}if(Mn.setFromSpherical(this._spherical),Mn.applyQuaternion(this._quatInverse),t.copy(this.target).add(Mn),this.object.lookAt(this.target),this.enableDamping===!0?(this._sphericalDelta.theta*=1-this.dampingFactor,this._sphericalDelta.phi*=1-this.dampingFactor,this._panOffset.multiplyScalar(1-this.dampingFactor)):(this._sphericalDelta.set(0,0,0),this._panOffset.set(0,0,0)),this.zoomToCursor&&this._performCursorZoom){let a=null;if(this.object.isPerspectiveCamera){let o=Mn.length();a=this._clampDistance(o*this._scale);let c=o-a;this.object.position.addScaledVector(this._dollyDirection,c),this.object.updateMatrixWorld(),s=!!c}else if(this.object.isOrthographicCamera){let o=new L(this._mouse.x,this._mouse.y,0);o.unproject(this.object);let c=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),this.object.updateProjectionMatrix(),s=c!==this.object.zoom;let l=new L(this._mouse.x,this._mouse.y,0);l.unproject(this.object),this.object.position.sub(l).add(o),this.object.updateMatrixWorld(),a=Mn.length()}else console.warn("WARNING: OrbitControls.js encountered an unknown camera type - zoom to cursor disabled."),this.zoomToCursor=!1;a!==null&&(this.screenSpacePanning?this.target.set(0,0,-1).transformDirection(this.object.matrix).multiplyScalar(a).add(this.object.position):(gh.origin.copy(this.object.position),gh.direction.set(0,0,-1).transformDirection(this.object.matrix),Math.abs(this.object.up.dot(gh.direction))<K1?this.object.lookAt(this.target):(Jm.setFromNormalAndCoplanarPoint(this.object.up,this.target),gh.intersectPlane(Jm,this.target))))}else if(this.object.isOrthographicCamera){let a=this.object.zoom;this.object.zoom=Math.max(this.minZoom,Math.min(this.maxZoom,this.object.zoom/this._scale)),a!==this.object.zoom&&(this.object.updateProjectionMatrix(),s=!0)}return this._scale=1,this._performCursorZoom=!1,s||this._lastPosition.distanceToSquared(this.object.position)>Jd||8*(1-this._lastQuaternion.dot(this.object.quaternion))>Jd||this._lastTargetPosition.distanceToSquared(this.target)>Jd?(this.dispatchEvent(Zm),this._lastPosition.copy(this.object.position),this._lastQuaternion.copy(this.object.quaternion),this._lastTargetPosition.copy(this.target),!0):!1}_getAutoRotationAngle(e){return e!==null?ei/60*this.autoRotateSpeed*e:ei/60/60*this.autoRotateSpeed}_getZoomScale(e){let t=Math.abs(e*.01);return Math.pow(.95,this.zoomSpeed*t)}_rotateLeft(e){this._sphericalDelta.theta-=e}_rotateUp(e){this._sphericalDelta.phi-=e}_panLeft(e,t){Mn.setFromMatrixColumn(t,0),Mn.multiplyScalar(-e),this._panOffset.add(Mn)}_panUp(e,t){this.screenSpacePanning===!0?Mn.setFromMatrixColumn(t,1):(Mn.setFromMatrixColumn(t,0),Mn.crossVectors(this.object.up,Mn)),Mn.multiplyScalar(e),this._panOffset.add(Mn)}_pan(e,t){let n=this.domElement;if(this.object.isPerspectiveCamera){let i=this.object.position;Mn.copy(i).sub(this.target);let s=Mn.length();s*=Math.tan(this.object.fov/2*Math.PI/180),this._panLeft(2*e*s/n.clientHeight,this.object.matrix),this._panUp(2*t*s/n.clientHeight,this.object.matrix)}else this.object.isOrthographicCamera?(this._panLeft(e*(this.object.right-this.object.left)/this.object.zoom/n.clientWidth,this.object.matrix),this._panUp(t*(this.object.top-this.object.bottom)/this.object.zoom/n.clientHeight,this.object.matrix)):(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - pan disabled."),this.enablePan=!1)}_dollyOut(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale/=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_dollyIn(e){this.object.isPerspectiveCamera||this.object.isOrthographicCamera?this._scale*=e:(console.warn("WARNING: OrbitControls.js encountered an unknown camera type - dolly/zoom disabled."),this.enableZoom=!1)}_updateZoomParameters(e,t){if(!this.zoomToCursor)return;this._performCursorZoom=!0;let n=this.domElement.getBoundingClientRect(),i=e-n.left,s=t-n.top,a=n.width,o=n.height;this._mouse.x=i/a*2-1,this._mouse.y=-(s/o)*2+1,this._dollyDirection.set(this._mouse.x,this._mouse.y,1).unproject(this.object).sub(this.object.position).normalize()}_clampDistance(e){return Math.max(this.minDistance,Math.min(this.maxDistance,e))}_handleMouseDownRotate(e){this._rotateStart.set(e.clientX,e.clientY)}_handleMouseDownDolly(e){this._updateZoomParameters(e.clientX,e.clientX),this._dollyStart.set(e.clientX,e.clientY)}_handleMouseDownPan(e){this._panStart.set(e.clientX,e.clientY)}_handleMouseMoveRotate(e){this._rotateEnd.set(e.clientX,e.clientY),this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(ei*this._rotateDelta.x/t.clientHeight),this._rotateUp(ei*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd),this.update()}_handleMouseMoveDolly(e){this._dollyEnd.set(e.clientX,e.clientY),this._dollyDelta.subVectors(this._dollyEnd,this._dollyStart),this._dollyDelta.y>0?this._dollyOut(this._getZoomScale(this._dollyDelta.y)):this._dollyDelta.y<0&&this._dollyIn(this._getZoomScale(this._dollyDelta.y)),this._dollyStart.copy(this._dollyEnd),this.update()}_handleMouseMovePan(e){this._panEnd.set(e.clientX,e.clientY),this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd),this.update()}_handleMouseWheel(e){this._updateZoomParameters(e.clientX,e.clientY),e.deltaY<0?this._dollyIn(this._getZoomScale(e.deltaY)):e.deltaY>0&&this._dollyOut(this._getZoomScale(e.deltaY)),this.update()}_handleKeyDown(e){let t=!1;switch(e.code){case this.keys.UP:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(ei*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,this.keyPanSpeed),t=!0;break;case this.keys.BOTTOM:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateUp(-ei*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(0,-this.keyPanSpeed),t=!0;break;case this.keys.LEFT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(ei*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(this.keyPanSpeed,0),t=!0;break;case this.keys.RIGHT:e.ctrlKey||e.metaKey||e.shiftKey?this.enableRotate&&this._rotateLeft(-ei*this.keyRotateSpeed/this.domElement.clientHeight):this.enablePan&&this._pan(-this.keyPanSpeed,0),t=!0;break}t&&(e.preventDefault(),this.update())}_handleTouchStartRotate(e){if(this._pointers.length===1)this._rotateStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._rotateStart.set(n,i)}}_handleTouchStartPan(e){if(this._pointers.length===1)this._panStart.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panStart.set(n,i)}}_handleTouchStartDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyStart.set(0,s)}_handleTouchStartDollyPan(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enablePan&&this._handleTouchStartPan(e)}_handleTouchStartDollyRotate(e){this.enableZoom&&this._handleTouchStartDolly(e),this.enableRotate&&this._handleTouchStartRotate(e)}_handleTouchMoveRotate(e){if(this._pointers.length==1)this._rotateEnd.set(e.pageX,e.pageY);else{let n=this._getSecondPointerPosition(e),i=.5*(e.pageX+n.x),s=.5*(e.pageY+n.y);this._rotateEnd.set(i,s)}this._rotateDelta.subVectors(this._rotateEnd,this._rotateStart).multiplyScalar(this.rotateSpeed);let t=this.domElement;this._rotateLeft(ei*this._rotateDelta.x/t.clientHeight),this._rotateUp(ei*this._rotateDelta.y/t.clientHeight),this._rotateStart.copy(this._rotateEnd)}_handleTouchMovePan(e){if(this._pointers.length===1)this._panEnd.set(e.pageX,e.pageY);else{let t=this._getSecondPointerPosition(e),n=.5*(e.pageX+t.x),i=.5*(e.pageY+t.y);this._panEnd.set(n,i)}this._panDelta.subVectors(this._panEnd,this._panStart).multiplyScalar(this.panSpeed),this._pan(this._panDelta.x,this._panDelta.y),this._panStart.copy(this._panEnd)}_handleTouchMoveDolly(e){let t=this._getSecondPointerPosition(e),n=e.pageX-t.x,i=e.pageY-t.y,s=Math.sqrt(n*n+i*i);this._dollyEnd.set(0,s),this._dollyDelta.set(0,Math.pow(this._dollyEnd.y/this._dollyStart.y,this.zoomSpeed)),this._dollyOut(this._dollyDelta.y),this._dollyStart.copy(this._dollyEnd);let a=(e.pageX+t.x)*.5,o=(e.pageY+t.y)*.5;this._updateZoomParameters(a,o)}_handleTouchMoveDollyPan(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enablePan&&this._handleTouchMovePan(e)}_handleTouchMoveDollyRotate(e){this.enableZoom&&this._handleTouchMoveDolly(e),this.enableRotate&&this._handleTouchMoveRotate(e)}_addPointer(e){this._pointers.push(e.pointerId)}_removePointer(e){delete this._pointerPositions[e.pointerId];for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId){this._pointers.splice(t,1);return}}_isTrackingPointer(e){for(let t=0;t<this._pointers.length;t++)if(this._pointers[t]==e.pointerId)return!0;return!1}_trackPointer(e){let t=this._pointerPositions[e.pointerId];t===void 0&&(t=new Ue,this._pointerPositions[e.pointerId]=t),t.set(e.pageX,e.pageY)}_getSecondPointerPosition(e){let t=e.pointerId===this._pointers[0]?this._pointers[1]:this._pointers[0];return this._pointerPositions[t]}_customWheelEvent(e){let t=e.deltaMode,n={clientX:e.clientX,clientY:e.clientY,deltaY:e.deltaY};switch(t){case 1:n.deltaY*=16;break;case 2:n.deltaY*=100;break}return e.ctrlKey&&!this._controlActive&&(n.deltaY*=10),n}};function $1(r){this.enabled!==!1&&(this._pointers.length===0&&(this.domElement.setPointerCapture(r.pointerId),this.domElement.ownerDocument.addEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.addEventListener("pointerup",this._onPointerUp)),!this._isTrackingPointer(r)&&(this._addPointer(r),r.pointerType==="touch"?this._onTouchStart(r):this._onMouseDown(r),this._cursorStyle==="grab"&&(this.domElement.style.cursor="grabbing")))}function Q1(r){this.enabled!==!1&&(r.pointerType==="touch"?this._onTouchMove(r):this._onMouseMove(r))}function ev(r){switch(this._removePointer(r),this._pointers.length){case 0:this.domElement.releasePointerCapture(r.pointerId),this.domElement.ownerDocument.removeEventListener("pointermove",this._onPointerMove),this.domElement.ownerDocument.removeEventListener("pointerup",this._onPointerUp),this.dispatchEvent(Km),this.state=Jt.NONE,this._cursorStyle==="grab"&&(this.domElement.style.cursor="grab");break;case 1:let e=this._pointers[0],t=this._pointerPositions[e];this._onTouchStart({pointerId:e,pageX:t.x,pageY:t.y});break}}function tv(r){let e;switch(r.button){case 0:e=this.mouseButtons.LEFT;break;case 1:e=this.mouseButtons.MIDDLE;break;case 2:e=this.mouseButtons.RIGHT;break;default:e=-1}switch(e){case Yr.DOLLY:if(this.enableZoom===!1)return;this._handleMouseDownDolly(r),this.state=Jt.DOLLY;break;case Yr.ROTATE:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=Jt.PAN}else{if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=Jt.ROTATE}break;case Yr.PAN:if(r.ctrlKey||r.metaKey||r.shiftKey){if(this.enableRotate===!1)return;this._handleMouseDownRotate(r),this.state=Jt.ROTATE}else{if(this.enablePan===!1)return;this._handleMouseDownPan(r),this.state=Jt.PAN}break;default:this.state=Jt.NONE}this.state!==Jt.NONE&&this.dispatchEvent(Kd)}function nv(r){switch(this.state){case Jt.ROTATE:if(this.enableRotate===!1)return;this._handleMouseMoveRotate(r);break;case Jt.DOLLY:if(this.enableZoom===!1)return;this._handleMouseMoveDolly(r);break;case Jt.PAN:if(this.enablePan===!1)return;this._handleMouseMovePan(r);break}}function iv(r){this.enabled===!1||this.enableZoom===!1||this.state!==Jt.NONE||(r.preventDefault(),this.dispatchEvent(Kd),this._handleMouseWheel(this._customWheelEvent(r)),this.dispatchEvent(Km))}function rv(r){this.enabled!==!1&&this._handleKeyDown(r)}function sv(r){switch(this._trackPointer(r),this._pointers.length){case 1:switch(this.touches.ONE){case Zr.ROTATE:if(this.enableRotate===!1)return;this._handleTouchStartRotate(r),this.state=Jt.TOUCH_ROTATE;break;case Zr.PAN:if(this.enablePan===!1)return;this._handleTouchStartPan(r),this.state=Jt.TOUCH_PAN;break;default:this.state=Jt.NONE}break;case 2:switch(this.touches.TWO){case Zr.DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchStartDollyPan(r),this.state=Jt.TOUCH_DOLLY_PAN;break;case Zr.DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchStartDollyRotate(r),this.state=Jt.TOUCH_DOLLY_ROTATE;break;default:this.state=Jt.NONE}break;default:this.state=Jt.NONE}this.state!==Jt.NONE&&this.dispatchEvent(Kd)}function av(r){switch(this._trackPointer(r),this.state){case Jt.TOUCH_ROTATE:if(this.enableRotate===!1)return;this._handleTouchMoveRotate(r),this.update();break;case Jt.TOUCH_PAN:if(this.enablePan===!1)return;this._handleTouchMovePan(r),this.update();break;case Jt.TOUCH_DOLLY_PAN:if(this.enableZoom===!1&&this.enablePan===!1)return;this._handleTouchMoveDollyPan(r),this.update();break;case Jt.TOUCH_DOLLY_ROTATE:if(this.enableZoom===!1&&this.enableRotate===!1)return;this._handleTouchMoveDollyRotate(r),this.update();break;default:this.state=Jt.NONE}}function ov(r){this.enabled!==!1&&r.preventDefault()}function lv(r){r.key==="Control"&&(this._controlActive=!0,this.domElement.getRootNode().addEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}function cv(r){r.key==="Control"&&(this._controlActive=!1,this.domElement.getRootNode().removeEventListener("keyup",this._interceptControlUp,{passive:!0,capture:!0}))}var Kr=et.clamp,_h=(r,e,t)=>et.smoothstep(t,r,e),$m=(r,e,t=.35,n=.6)=>_h(0,t,r)*(1-_h(e-n,e,r));function Qm(r,e){let t=new Pn(1,1,1),n=[],i=[],s=($,pe,xe)=>new We($).lerp(new We(pe),xe),a=$=>{let pe=new In({color:$,roughness:.86});return n.push(pe),pe},o=a(e.skin),c=a(s(e.skin,"#d97778",.28)),l=a(e.hair),d=a(s(e.hair,"#e6c49a",.17)),p=a(e.top),v=a(s(e.top,"#263941",.2)),_=a(e.bottom),M=a(s(e.bottom,"#e9dfcf",.14)),x=a("#30323b"),u=a("#302a30"),f=a("#fff9e9");function g($,pe,xe,ye){let we=new Dt(t,ye);return we.position.set(...pe),we.scale.set(...xe),we.castShadow=!0,we.receiveShadow=!0,we.userData.station="resident",$.add(we),i.push(we),we}function E($,pe,xe){let ye=new cn;return ye.name=pe,ye.position.set(...xe),$.add(ye),ye}let T=E(r,"hips",[0,.76,0]);g(T,[0,.065,0],[.4,.19,.28],_);let C=E(T,"chest",[0,.12,0]);g(C,[0,.22,0],[.44,.43,.3],p),g(C,[0,.4,-.005],[.39,.1,.28],p),g(C,[0,.025,.002],[.46,.07,.32],v),g(C,[0,.45,.018],[.19,.08,.21],f),g(C,[0,.49,0],[.15,.1,.17],o),g(C,[.115,.255,.157],[.11,.1,.018],v),g(C,[.115,.3,.171],[.12,.022,.025],f);let P=E(C,"head",[0,.58,0]);g(P,[0,.11,0],[.55,.5,.46],o),g(P,[0,.105,.015],[.61,.36,.46],o),g(P,[0,-.15,.015],[.43,.075,.4],o),g(P,[0,.375,-.025],[.62,.1,.51],l),g(P,[-.025,.443,-.04],[.46,.06,.4],l),g(P,[0,.16,-.234],[.59,.4,.1],l);let k=[],G=[],O=[],Y=[],re=[],ne=($,pe,xe,ye=l)=>{let we=E(P,"hair-lock",$);return we.userData.lean=xe,k.push(we),g(we,[0,-pe[1]/2,0],pe,ye),we};ne([-.215,.345,.227],[.18,.18,.09],-.14),ne([-.06,.38,.244],[.15,.12,.075],-.19,d),ne([.075,.365,.24],[.12,.105,.07],-.12),ne([.225,.34,.18],[.12,.23,.17],.12);for(let $ of[-1,1]){g(P,[$*.32,.05,-.002],[.09,.12,.12],o),g(P,[$*.344,.05,.047],[.025,.06,.03],c),ne([$*.286,.3,-.032],[.095,.29,.35],$*.035);let pe=E(P,"eye",[$*.124,.105,.253]);G.push(pe),g(pe,[0,0,0],[.11,.12,.018],f);let xe=E(pe,"pupil",[0,0,.014]);O.push(xe),g(xe,[0,-.003,0],[.063,.088,.02],u),g(xe,[-.014,.025,.013],[.022,.026,.01],f),g(pe,[0,.065,.004],[.115,.018,.02],l);let ye=E(P,"brow",[$*.125,.227,.256]);Y.push(ye),g(ye,[0,0,0],[.106,.025,.021],l),g(P,[$*.212,-.032,.253],[.077,.035,.014],c);let we=g(P,[$*.045,-.092,.251],[.018,.018,.017],u);re.push(we)}if(g(P,[0,.013,.263],[.046,.048,.04],o),g(P,[0,-.105,.25],[.078,.018,.018],u),e.hair_style!=="short"){let $=e.hair_style==="long";for(let pe of[-1,1])ne([pe*.285,.12,-.1],[.14,$?.7:.35,.28],pe*-.025),ne([pe*.19,.07,-.262],[.23,$?.73:.31,.13],pe*.04)}if(e.accessory==="glasses"){for(let $ of[-1,1]){for(let pe of[.02,.195])g(P,[$*.133,pe,.289],[.226,.022,.025],x);for(let pe of[.031,.235])g(P,[$*pe,.108,.289],[.022,.178,.025],x);g(P,[$*.285,.158,.115],[.025,.025,.34],x)}g(P,[0,.13,.289],[.065,.022,.025],x)}let ee=[],ie=[],ce=[],ue=[],oe=[],ve=[];for(let $ of[-1,1]){let pe=E(C,"shoulder",[$*.29,.38,0]);ee.push(pe),g(pe,[0,-.105,0],[.17,.25,.23],p);let xe=E(pe,"elbow",[0,-.23,0]);ie.push(xe),g(xe,[0,-.095,0],[.145,.21,.18],p),g(xe,[0,-.19,0],[.15,.06,.185],v);let ye=E(xe,"hand",[0,-.245,.006]);ce.push(ye),g(ye,[0,0,0],[.13,.13,.155],o),g(ye,[-$*.064,.015,.029],[.045,.075,.08],o);let we=E(T,"hip",[$*.125,0,0]);ue.push(we),g(we,[0,-.17,0],[.175,.35,.235],_);let Oe=E(we,"knee",[0,-.37,0]);oe.push(Oe),g(Oe,[0,-.135,0],[.155,.29,.215],_),g(Oe,[0,-.27,0],[.165,.04,.225],M);let Ye=E(Oe,"ankle",[0,-.33,0]);ve.push(Ye),g(Ye,[0,.005,.05],[.2,.11,.31],x),g(Ye,[0,-.045,.056],[.21,.032,.32],f),g(Ye,[0,.064,.11],[.12,.015,.07],f)}let Se=0,ke=0,Fe=0,me=2.1,Te=-10,Le=1.3,Ne=0,Je=0,Xe=0,D=0,I=0,te=6.5,W=-20,R=0,F=37,K=!1,Q=()=>(F=Math.imul(F,1664525)+1013904223>>>0,F/4294967296);function Me($,pe,xe,ye,we){let A=ye-xe,he=Kr(Math.hypot(A,pe),.08,.37+.33-.001),z=Math.acos(Kr((he*he-.37*.37-.33*.33)/(2*.37*.33),-1,1)),q=Math.atan2(-pe,A)-Math.atan2(.33*Math.sin(z),.37+.33*Math.cos(z));ue[$].rotation.x=et.lerp(q,-Math.PI/2,we),oe[$].rotation.x=et.lerp(z,Math.PI/2,we),ve[$].rotation.x=-(ue[$].rotation.x+oe[$].rotation.x)}function ge($,{distance:pe=0,speed:xe=0,sitting:ye=0,attention:we=0,gazeYaw:Oe=0,gazePitch:Ye=0,turnRate:A=0,reduced:he=!1}={}){he||(Se+=$),ke+=pe/(e.height||1)*Math.PI*2;let z=(mt,ze,b)=>he?ze:et.damp(mt,ze,b,$);Fe=he?0:z(Fe,Kr(xe/.85,0,1),9),!he&&Se>=me&&(Te=Se,me=Se+2.6+Q()*3.6),!he&&Se>=Le&&(Ne=(Q()-.5)*.85,Je=(Q()-.5)*.16,Le=Se+2.4+Q()*3.8),!he&&Se>=te&&(W=Se,R=(R+1)%3,te=Se+7+Q()*5);let q=Se-W,Z=he?0:$m(q,3.6,.8,1)*(1-Fe),J=3.2-we,ae=he||we<=0?0:$m(J,3.2,.3,.75),B=ae*_h(.12,.48,J),be=he?0:Math.sin(Se*2.15)*.006,Ie=he?0:Math.sin(Se*.68)*.018*(1-Fe)*(1-ye),Ce=ye*(1-ae),He=Ce*Z*+(R===1),De=Ce*Z*+(R===2),it=(1-ye)*Z*+(R===0)*(1-ae),_t=he?0:ae;I=z(I,Kr(Oe*.45,-.72,.72)*_t+Math.sin(ke)*.045*Fe,5);let an=he?0:et.lerp(Ne*(1-Fe*.65),Kr(Oe-I,-1.15,1.15),_t);Xe=z(Xe,an,5),D=z(D,he?.12*ye:(.16+Je)*Ce-He*.13+Ye*_t+Je*(1-ye)*(1-_t),5),T.position.set(Ie,.76-.048*Fe*(1-ye)+Math.cos(ke*2)*.01*Fe*(1-ye),.09*ye),C.position.y=.12+be,C.rotation.set(.075*Fe+.14*Ce-.08*it,I,-Ie*1.3+Math.sin(ke)*.025*Fe-Kr(A,-2,2)*.025*Fe),C.scale.y=1+be*.65,P.rotation.set(D,Xe,(he?0:Math.sin(Se*.71)*.025)+.095*ae-.075*He),G.forEach((mt,ze)=>{let b=Se-Te-ze*.012,se=he||b<0||b>.19?0:Math.sin(b/.19*Math.PI);mt.scale.y=Math.max(.07,1-se*.97-ae*.12),O[ze].position.x=he?0:Kr(an-Xe,-.6,.6)*.034+Xe*.014,O[ze].position.y=he?0:-D*.04,Y[ze].rotation.z=(ze?-1:1)*(.035+ae*.13+He*.1),Y[ze].position.y=.227+ae*.018,re[ze].position.y=-.09+ae*.013});for(let mt=0;mt<2;mt++){let ze=mt?1:-1,b=((ke/(Math.PI*2)+mt*.5)%1+1)%1,se=b<.6,qe=(b-.6)/.4,st=se?.3-b/.6*.6:-.3+_h(0,1,qe)*.6,ht=se?0:Math.sin(qe*Math.PI)*.145;Me(mt,st*Fe+ze*.017*(1-Fe),.061+ht*Fe,T.position.y,ye),ue[mt].rotation.z=Ie*1.3*(1-ye);let Qe=Math.sin(ke+mt*Math.PI+.25)*Fe,Ke=-1.37+((e.height||1)-1)*.9;ee[mt].rotation.set(Qe*.48*(1-ye)+Ke*Ce-it*1.15,-ze*.07*Ce,ze*(.07+.06*Fe+.45*it)),ie[mt].rotation.set(-.12-Math.max(0,-Qe)*.35-.55*Ce-it*.55,0,0),ce[mt].rotation.set(-.08*Ce,0,0)}ee[0].rotation.x+=He*.12,ie[0].rotation.x-=He*.72,ee[1].rotation.y-=De*.3,ce[1].rotation.z+=De*.12,ee[1].rotation.x=et.lerp(ee[1].rotation.x,-.35,B),ee[1].rotation.z=et.lerp(ee[1].rotation.z,1.05,B),ie[1].rotation.z=B*(1.35+Math.sin(J*13)*.2),ie[1].rotation.x=et.lerp(ie[1].rotation.x,-.3,B),ce[1].rotation.z+=B*Math.sin(J*13-.45)*.2,k.forEach((mt,ze)=>{mt.rotation.z=mt.userData.lean+(he?0:Math.sin(Se*2.15-ze*.7)*.012+Math.sin(ke-.6)*Fe*.035),mt.rotation.x=he?0:-D*.1+Math.sin(ke-.8)*Fe*.035+Kr(A,-2,2)*(ze%2?.025:-.025)});let X=!he||!K;return K=he,X}return{meshes:i,pose:ge,dispose(){r.clear(),t.dispose(),n.forEach($=>$.dispose())}}}function e0(r,e){let t=new cn;r.add(t);let n=new Xn(2.4,2.4),i=new un({transparent:!0,alphaTest:.12,depthWrite:!0,side:Yn,toneMapped:!1}),s=new Dt(n,i);t.add(s),s.position.y=(e.foot_y-128)*2.4/256,s.userData.station="resident";let a=!1,o=!1,c=!1,l=null,d=0,p="idle",v=-1,_=1,M=new No().load(e.atlas,u=>{if(a){u.dispose();return}let f=document.createElement("canvas");f.width=u.image.width,f.height=u.image.height;let g=f.getContext("2d",{willReadFrequently:!0});g.drawImage(u.image,0,0),l=g.getImageData(0,0,f.width,f.height),o=!0,i.map=u,i.needsUpdate=!0,v=-1},void 0,()=>{c=!0});M.colorSpace=mn,M.generateMipmaps=!1,M.minFilter=M.magFilter=En,M.repeat.set(1/e.columns,1/e.rows),s.visible=!1;let x=s.raycast.bind(s);return s.raycast=(u,f)=>{if(!o||v<0)return;let g=[];x(u,g);for(let E of g){let T=v*256+Math.min(255,Math.floor(E.uv.x*256)),C=e.actions[p].row*256+Math.min(255,Math.floor((1-E.uv.y)*256));l.data[(C*l.width+T)*4+3]>32&&f.push(E)}},{meshes:[s],get ready(){return o},get failed(){return c},canGreet(u=!1){return!!e.actions?.[u?"wave_seated":"wave"]},pose(u,f){let g=f.sitting>.5?f.attention>.4?"wave_seated":f.reading?"read":"sit":f.attention>.4?"wave":f.speed>.04?"walk":"idle",E=e.actions[g]?g:e.actions.idle?"idle":p;E!==p&&(p=E,d=0),f.reduced||(d+=u);let T=e.actions[p],C=f.reduced?0:Math.floor(d*T.fps)%T.frames,P=t.rotation.y,k=_;t.rotation.y=f.gazeYaw||0,p==="walk"&&Math.abs(Math.sin(t.rotation.y))>.3&&(_=Math.sin(t.rotation.y)>0?-1:1),p!=="walk"&&(_=1),s.scale.x=_;let G=o&&(v!==C||M.offset.y!==1-(T.row+1)/e.rows);return G&&(v=C,M.offset.set(v/e.columns,1-(T.row+1)/e.rows),s.visible=!0),G||P!==t.rotation.y||k!==_},dispose(){a=!0,t.removeFromParent(),n.dispose(),i.dispose(),M.dispose(),l=null}}}function Er(r,e,t=.25,n=[]){let{minX:i,maxX:s,minZ:a,maxZ:o}=e.bounds;return r.x-t<i||r.x+t>s||r.z-t<a||r.z+t>o?!1:!e.obstacles.some(c=>{if(n.includes(c.id))return!1;let l=r.x-c.x,d=r.z-c.z,p=Math.cos(c.angle)*l-Math.sin(c.angle)*d,v=Math.sin(c.angle)*l+Math.cos(c.angle)*d,_=Math.max(0,Math.abs(p)-c.halfX),M=Math.max(0,Math.abs(v)-c.halfZ);return _*_+M*M<=t*t})}function Ia(r,e,t,n=.25,i=[]){let s=Math.max(1,Math.ceil(Math.hypot(e.x-r.x,e.z-r.z)/.08));for(let a=0;a<=s;a++){let o=a/s;if(!Er({x:r.x+(e.x-r.x)*o,z:r.z+(e.z-r.z)*o},t,n,i))return!1}return!0}function Zo(r,e,t=.25){let n=null,i=1/0;for(let s=e.bounds.minX+t;s<=e.bounds.maxX-t;s+=.28)for(let a=e.bounds.minZ+t;a<=e.bounds.maxZ-t;a+=.28){let o=(s-r.x)**2+(a-r.z)**2;o<i&&Er({x:s,z:a},e,t)&&(n={x:s,z:a},i=o)}return n}function $d(r,e,t,n=.25){if(!Er(r,t,n)||!Er(e,t,n))return[];if(Ia(r,e,t,n))return[{...e}];let i=.28,s=t.bounds.minX+n,a=t.bounds.minZ+n,o=Math.floor((t.bounds.maxX-n-s)/i)+1,c=Math.floor((t.bounds.maxZ-n-a)/i)+1,l=E=>({x:s+E%o*i,z:a+Math.floor(E/o)*i}),d=Array.from({length:o*c},(E,T)=>Er(l(T),t,n));function p(E){return d.map((C,P)=>({ok:C,key:P,distance:Math.hypot(l(P).x-E.x,l(P).z-E.z)})).filter(C=>C.ok).sort((C,P)=>C.distance-P.distance).find(C=>Ia(E,l(C.key),t,n))?.key}let v=p(r),_=p(e);if(v===void 0||_===void 0)return[];let M=[v],x=new Map([[v,null]]);for(let E=0;E<M.length&&!x.has(_);E++){let T=M[E],C=T%o,P=Math.floor(T/o),k=[C>0?T-1:-1,C+1<o?T+1:-1,P>0?T-o:-1,P+1<c?T+o:-1];for(let G of k)G>=0&&d[G]&&!x.has(G)&&Ia(l(T),l(G),t,n)&&(x.set(G,T),M.push(G))}if(!x.has(_))return[];let u=[e];for(let E=_;E!==null;E=x.get(E))u.unshift(l(E));let f=[],g=r;for(let E=0;E<u.length;){let T=E;for(;T+1<u.length&&Ia(g,u[T+1],t,n);)T++;f.push(u[T]),g=u[T],E=T+1}return f}function t0(r,e,t){let n=new cn;r.add(n),n.visible=!1;let i=null,s="",a="",o=null,c="",l={x:.8,z:2},d=[],p="idle",v="idle",_=4,M=0,x=1,u=.25,f=0,g=!1,E=0,T=null,C=0,P=0,k=0,G=null,O="",Y=!1,re=0,ne=0,ee=0;function ie(me){let Te=x;i?.dispose(),x=me.height||1,u=.25*x,n.scale.setScalar(x),i=o?.presentation?.mode==="paper"?e0(n,o.presentation.module):Qm(n,me),x!==Te&&(c="")}function ce(){return{phase:v,goal:p,blocked:g,facing:n.rotation.y,position:{...l},target:d.at(-1)||null,visible:n.visible,label:o?g?T?.desk?"在空处等一会儿，书桌前暂时过不去":"书桌收起了，先在小屋里歇一会儿":Y?"被轻轻抱起了":v==="seated"?`在书桌旁翻看${o.work?"「"+o.work.title+"」":"手账"}`:v==="walking"?p==="desk"?"走向书桌":"在屋里走走":"在小屋里歇一会儿":"正在读取角色",ref:o?.work?.ref||null,appearance:s?JSON.parse(s):null,presentation:o?.presentation?.mode||"voxel",paperReady:i?.ready??null,paperFailed:i?.failed??!1}}function ue(){let me=ce(),Te=JSON.stringify([me.phase,me.goal,me.blocked,me.label,me.visible]);Te!==O&&(O=Te,t?.(me))}function oe(){if(!(!o||!T)){if(g=!1,d=[],!Er(l,T,u)&&(v==="seated"&&T.desk&&c||(l=Zo(l,T,u)),!l)){l={x:.8,z:2},n.visible=!1,g=!0;return}if(p==="desk"&&T.desk){let me=T.desk.approach,Te=T.desk.seat;if(Ia(me,Te,T,u,["desk"])&&(d=$d(l,me,T,u),d.length)){d.push({x:Te.x,z:Te.z,dock:!0}),v="walking";return}g=!0}else p==="desk"&&(g=!0);v="idle",_=12,M=0}}function ve(){let me=e(),Te=JSON.stringify(me);if(Te===c)return;let Le=v==="seated";T=me,c=Te,Le&&(v="idle",l=Zo(l,T,u)||l),oe()}function Se(me){let Te=o,Le=me?JSON.stringify(me.appearance):"";if(o=me,!me){Y=!1,re=0,ne=0,ee=0,n.rotation.z=0,n.visible=!1,d=[],v="idle",p="idle",c="",P=0,k=0,G=null,M=0,ue();return}let Ne=me.presentation?.mode==="paper"?me.presentation.id:"voxel";(Le!==s||Ne!==a)&&(s=Le,a=Ne,ie(me.appearance)),p=me.work?"desk":"idle";let Je=p!==(Te?.work?"desk":"idle")||JSON.stringify(Te?.work?.ref)!==JSON.stringify(me.work?.ref);ve(),Je&&(v==="seated"&&(l=T.desk?.approach||Zo(l,T,u)||l,v="idle"),oe()),n.visible=!0,ue()}function ke(me,{paused:Te=!1,reduced:Le=!1,viewer:Ne=null}={}){if(!o)return!1;let Je=n.visible;if(n.visible=!Te,Te)return Je;let Xe=Math.min(1,Math.max(0,me));C-=Xe,Ne&&(G=Ne),P=Le?0:Math.max(0,P-Xe),Le&&(ee=0);let D=0;if(C<=0&&(ve(),C=.5),g&&!Er(l,T,u)&&(n.visible=!1),!n.visible)return ue(),Je;if(!Y&&!Le&&ee>0&&(ee=Math.max(0,ee-Xe),ee===0&&Fe(v==="seated")&&(P=3.2)),v==="idle"&&p!=="desk"&&!Le&&!Y&&(_-=Xe,_<=0)){let xe=[{x:.8,z:2.5},{x:1.8,z:-.5},{x:-.6,z:.3},{x:2.6,z:3.6}],ye=xe[E++%xe.length];d=$d(l,ye,T,u),d.length?v="walking":_=8}if(v==="walking"&&!Y){if(Le)l={...d.at(-1)},d=[];else{let xe=0,ye=l;for(let Ye of d)xe+=Math.hypot(Ye.x-ye.x,Ye.z-ye.z),ye=Ye;let we=P>.4?0:.85*Math.min(1,.22+xe/.65),Oe=we*Xe+(k-we)*(1-Math.exp(-6*Xe))/6;for(k=et.damp(k,we,6,Xe);d.length&&Oe>0;){let Ye=d[0],A=Math.hypot(Ye.x-l.x,Ye.z-l.z);f=Math.atan2(Ye.x-l.x,Ye.z-l.z),A<=Oe?(l={x:Ye.x,z:Ye.z},d.shift(),Oe-=A,D+=A):(l.x+=(Ye.x-l.x)/A*Oe,l.z+=(Ye.z-l.z)/A*Oe,D+=Oe,Oe=0)}}d.length||(v=p==="desk"&&T.desk?"seated":"idle",_=14)}let I=v==="seated",te=M;(v!=="walking"||Le)&&(k=0),M=Le?Number(I):et.damp(M,Number(I),6,Xe),I&&(f=T.desk.angle);let W=G?Math.atan2(G.x-l.x,G.z-l.z):f,R=P>.4&&!I?W:f,K=Math.atan2(Math.sin(R-n.rotation.y),Math.cos(R-n.rotation.y))*(Le?1:1-Math.exp(-5*Xe));n.rotation.y+=K;let Q=T.desk?(T.desk.seat.y-.76*x)*M:0;Le?(re=Y?.82*x:0,ne=0,n.rotation.z=Y?-.11:0):(re=et.damp(re,Y?.82*x:0,Y?10:11,Xe),ne=Math.max(0,ne-Xe),n.rotation.z=et.damp(n.rotation.z,Y?-.11:0,Y?8:10,Xe));let Me=ne>0?Math.sin((.46-ne)/.46*Math.PI*3)*Math.sin((.46-ne)/.46*Math.PI)*.045:0;n.scale.set(x*(1-Me),x*(1+Me),x*(1-Me)),n.position.set(l.x,Q+re+Math.max(0,Me),l.z);let ge=Math.atan2(Math.sin(W-n.rotation.y),Math.cos(W-n.rotation.y)),$=G?-Math.atan2(G.y-(n.position.y+1.55*x),Math.hypot(G.x-l.x,G.z-l.z)):0,pe=i.pose(Xe,{distance:D,speed:Xe>0?D/Xe:k,sitting:M,attention:P,gazeYaw:ge,gazePitch:et.clamp($,-.3,.3),turnRate:Xe>0?K/Xe:0,reduced:Le,reading:!!o.work});return ue(),Je!==n.visible||D>0||pe||te!==M}function Fe(me=!1){return o?o.presentation?.mode!=="paper"||!!o.presentation.module.actions?.[me?"wave_seated":"wave"]:!1}return{setContext:Se,tick:ke,getState:ce,get meshes(){return i?.meshes||[]},canPickUp(){return!!(o&&n.visible&&!g&&!Y)},pickUp(){return!o||!n.visible||g||Y?!1:(Y=!0,ee=0,P=0,k=0,d=[],v="held",ue(),!0)},moveHeld(me){if(!Y||!me||!Number.isFinite(me.x)||!Number.isFinite(me.z))return!1;let Te={x:et.clamp(me.x,-5.25,5.25),z:et.clamp(me.z,-3.85,5.05)};return l=Er(Te,T,u)?Te:Zo(Te,T,u)||l,ue(),!0},putDown(me){return Y?(Y=!1,re=Math.max(re,.36*x),ne=.46,v="idle",_=14,ee=Fe(!1)?.62:0,me&&(G={x:me.x,y:me.y,z:me.z}),p==="desk"&&oe(),ue(),!0):!1},greet(me){me&&(G={x:me.x,y:me.y,z:me.z}),Fe(v==="seated")&&(P=3.2)},dispose(){n.removeFromParent(),i?.dispose()}}}function n0(r,e,t){let n="#354053",i="#b97548",s="#65728a";r.box(0,(-10.5+-.39)/2,.6,16.22,-.39- -10.5,14.18,"#584751"),r.box(0,-.39-.15,.6,16.6,.3,14.54,n);for(let f=0;f<26;f++){let g=(f-12.5)*.63;r.box(g,-.39+.034,.6,.615,.069,14.25,f%3?"#626074":"#716876");for(let E=0;E<4;E++){let T=-1.52-E*1.48;r.box(g,T,7.705,.53,1.04,.06,n);let C=e(f,E,6)>.48?f%4?"#c37748":"#749bb9":"#303d62";r.glowBox(g,T,7.75,.41,.76,.048,C,f%3?"#567e9d":"#7198ab")}}for(let f=0;f<19;f++){let g=(f-9)*.731+.6;for(let E=0;E<4;E++){let T=-1.52-E*1.48;r.box(8.132,T,g,.06,1.04,.618,n);let C=e(f,E,6)<.47?"#323c61":f%3?"#b47449":"#7598b2";r.glowBox(8.169,T,g,.03,.78,.49,C,"#5b799b")}}for(let f of[-.7,-2.21,-3.69,-5.17])r.box(0,f,7.8,16.38,.112,.29,s),r.box(8.16,f,.6,.27,.112,14.51,s);for(let f of[-1,1]){r.box(0,-.204,.6+f*7.08,16.4,.32,.26,"#8c5344",0,!0),r.box(f*8.06,-.204,.6,.26,.32,14.18,"#8c5344",0,!0);for(let g of[.036,.36])r.box(0,g,.6+f*7.08,16.38,.074,.101,n),r.box(f*8.06,g,.6,.101,.074,14.2,n)}function o(f,g){r.box(f,.12,g,.083,.83,.083,n),r.box(f,.542,g,.107,.068,.107,i)}for(let f=-10;f<=10;f++)for(let g of[-1,1])o(f*.806,.6+g*7.08),Math.abs(f)<10&&o(g*8.06,.6+f*.708);let c=[[-8.06,7.68],[0,7.68],[8.06,7.68],[8.06,.6],[8.06,-6.48]];for(let[f,g]of c)r.box(f,.5,g,.113,1.56,.113,n),r.box(f,1.29,g,.174,.095,.174,i);for(let f=1;f<c.length;f++){let[g,E]=c[f-1],[T,C]=c[f];for(let P=0;P<48;P++){let k=(P+.5)/48,G=g+(T-g)*k,O=E+(C-E)*k,Y=1.21-1.37*k*(1-k);r.box(G,Y,O,g===T?.035:.17,.034,E===C?.035:.15,"#202234"),P%8===4&&(r.box(G,Y-.045,O,.069,.115,.069,i),r.glowBox(G,Y-.175,O,.128,.152,.128,"#ffd382"),r.lanterns.push([G,Y-.175,O]))}}for(let[f,g]of[[-7.2,.6],[-7.2,4.3],[7.04,4.7],[7.04,-2.68],[-5.72,6.74],[-3.36,6.74],[.7,6.74],[3.04,6.74],[5.4,6.74]]){r.box(f,-.052,g,1.98,.54,.75,"#8b4731");for(let E of[-.21,.2])r.box(f,E,g,2.08,.094,.81,E>0?i:n,0,!0);for(let E=-2;E<=2;E++){let T=f+.4*E,C=.53+e(f,E)*.33;if(r.shrub(T,g,C,E+5,.26,["#18343d","#296053","#388775","#90a956"]),E%2===0&&r.flowerCluster(T,g,.76,E+8,["#ffc454","#ff6a50","#eca39c"],.24+C*.28),!(g<6||E%2)){r.box(T,.27,7.39,.26,.15,.86,"#326e56");for(let P=0;P<3+e(E,f)*6;P++)r.box(T+P%2*.092,.25-P*.148,7.884,.205,.205,.185,P%3?"#44956a":"#8eb951")}}}r.windowBox(-3.6,-4.78,n,s,"#597b58","#74926c","#e49d6a","#eed29d");let l=[],d=[];function p(f,g,E,T,C,P){let k=["#51597a","#3e526d","#756378","#4f677f","#635c79"],G=k[C%k.length],O=C%2?"#2c374f":"#44506e",Y=C%3===1,re=E*.86,ne=Math.floor((T- -10.5-.28)/.99);r.box(f,(T+-10.5)/2,g,E,T- -10.5,re,G),r.box(f,T,g,E+.12,.18,re+.12,O,0,!0),r.box(f,T+.115,g,E-.21,.085,re-.21,"#697690",0,!0);for(let ee of[!0,!1]){let ie=ee?E:re,ce=Math.floor(ie/(Y?.61:.76)),ue=!ee&&f>0?-1:1,oe=(ve,Se,ke,Fe,me,Te,Le,...Ne)=>{ee?ve(f+Se,ke,g+ue*(re/2+Fe),me,Te,Le,...Ne):ve(f+ue*(E/2+Fe),ke,g+Se,Le,Te,me,...Ne)};for(let ve=0;ve<ne;ve++){let Se=T-.59-ve*.99;oe(r.box,0,Se,.018,ie-.2,Y?.73:.54,.055,O),P&&!Y&&ve%2===0&&oe(r.box,-.07,Se-.319,.115,ie*.84,.096,.34,"#8b8291");for(let ke=0;ke<ce;ke++){let Fe=e(ke+C*19,ve,ee?3:8);if(!P&&Fe<.4)continue;let me=((ke+.5)/ce-.5)*(ie-.22),Te=(ie-.22)/ce*(Y?.86:.68),Le=Fe>.65?"#91bed5":Fe>.3?"#638baa":"#475d82",Ne=Fe>.9?"#ffe5a3":"#ffab64",Je=Fe>.9?"#afeaf7":"#61a2cf",Xe=Fe>(Y?.68:.51),D=Y||(C+ke+ve)%5===0?Je:Ne;oe(r.glowBox,me,Se,.058,Te,Y?.55:.405,.038,Xe?D:"#343962",Le)}}if(P&&Y)for(let ve of[-1,1])oe(r.glowBox,ve*(ie/2-.1),T-2.35,.09,.04,4.62,.03,"#4fe6ff",s)}if(C%7===0||C===5){for(let ee=0;ee<3;ee++){let ie=E*(.83-.195*ee);r.box(f,T+.45+ee*.58,g,ie,.61,ie*.81,O,0,!0),r.glowBox(f,T+.583+ee*.58,g,ie+.04,.088,ie*.81+.04,"#73defd","#a2c8db")}r.box(f,T+2.49,g,.091,1.32,.091,s),r.glowBox(f,T+3.2,g,.172,.17,.172,"#ff475a")}else if(r.box(f-.45,T+.51,g-.13,E*.44,.74,re*.48,"#626c85",0,!0),C%3===0&&(r.glowBox(f,T-.13,g,E+.06,.085,re+.065,"#ff6389",s),P&&d.push([f,T-.13,g+re/2])),P)for(let ee of[-.58,.35])r.box(f+.77,T+.41,g+ee,.63,.5,.63,"#9395a0"),r.box(f+.77,T+.674,g+ee,.46,.042,.46,n)}for(let f of[-9.43,9.43]){r.box(f,-10.5+.02,0,2.4,.04,42,"#262b43");for(let g=-14;g<=14;g++){r.box(f,-10.5+.05,g*1.4,.055,.02,.7,"#f7b264");let E=g%2?1:-1;r.glowBox(f+E*.64,-10.5+.24,g*1.4,.143,.116,.44,E>0?"#ff4757":"#ffde92")}}let v=0;for(let f of[12.72,17.68,23.5]){let g=f<13;for(let E=-2;E<=2;E++){let T=E*4.9,C=g?[-1.7,-3.1,.76,-2.36,-1.6][E+2]:e(E,f,7)*8.4-2.8;p(-f,T,3.8,C,v++,g),p(g&&E===-2?-8.72:T,-f+1.55,3.51,g?[-2.7,-.5,1.29,-2.7,1.24][E+2]:C+1.5,v++,g)}}for(let f=-2;f<=2;f++)p(14,f*4.7,3.84,-3+e(f,8)*2.85,v++,!0);let _=6.98,M=-7.94;r.box(_,-5.17,M,2.46,10.66,2.06,"#435470"),r.box(_,.19,M,2.74,.27,2.39,s,0,!0);for(let f=0;f<16;f++){let g=.81-.035*f,E=.43+f*.206,T=Math.floor(f/4)%2?"#ebd1bb":"#da5e49";for(let C of[-g,g])for(let P of[-g,g])r.glowBox(_+C,E,M+P,.135,.212,.135,"#d14735",T);f%4===2&&r.box(_,E,M,2*g+.21,.093,2*g+.21,s);for(let C=0;C<4;C++){let P=g*(1-(f%4*4+C)/8),k=E-.077+C*.052;for(let G of[-1,1])r.glowBox(_+P*G,k,M+g,.115,.067,.069,"#ad4933",T),r.glowBox(_+g,k,M+P*G,.069,.067,.115,"#ad4933",T)}}r.box(_,3.94,M,1.37,.65,1.37,n);for(let f of[3.67,4.21])r.glowBox(_,f,M,1.55,.115,1.55,"#ff8768","#de5e3d");r.glowBox(_,3.94,M,1.405,.224,1.405,"#ffdf8e","#658fa2");for(let f=0;f<7;f++){let g=.5-f*.062;r.glowBox(_,4.39+f*.271,M,g,.274,g,f%2?"#ffe3c0":"#ff6145",f%2?"#ecd2c0":"#ce3637")}l.push([_,6.02,M]);let x=-12.72,u=.07;for(let f of[-.64,.64])for(let g of[-.64,.64])r.box(x+f,1.46,u+g,.143,1.34,.143,n);r.box(x,2.17,u,2.24,.175,2.24,n);for(let f=-2;f<=2;f++){let g=Math.abs(f)===2?1.06:Math.abs(f)===1?1.82:2.02;r.box(x+f*.396,3.18,u,.396,1.89,g,f%2?"#ac6a44":"#c28756");for(let E of[2.49,3.2,3.92])r.box(x+f*.396,E,u,.428,.092,g+.053,n)}for(let f=0;f<4;f++)r.box(x,4.22+f*.15,u,2.2-f*.53,.16,2.2-f*.53,s,0,!0);r.glowBox(x,4.88,u,.15,.15,.15,"#ff6c43"),l.push([x,4.88,u]),t?.(r.group,l,3.6,"#ff4460"),t?.(r.group,d,5.3,"#ff4783")}var xh=[-12.7,.1],ep=[[11.5,-11.8,1.4],[-14.2,-3.5,1.1],[15.5,9.8,1.2],[-10.5,10.5,1]];function tp(r,e){return(Math.hypot((r-.22)/8.67,(e-.27)/7.32)-1)*7.7+.19*Math.sin(1.46*r+.31*e)+.21*Math.cos(e*1.8)}function hv(r,e){let t=Math.min(tp(r,e),Math.hypot(r-xh[0],e-xh[1])-1.78);for(let[n,i,s]of ep)t=Math.min(t,Math.hypot(r-n,e-i)-s);return t}var Qd=[[-24,-10],[-9,-8.6],[2,-8.1],[7.4,-6.6],[9.88,-3.04],[9.22,1.35],[9.68,4.82],[7.34,8.33],[3.2,9.28],[.5,8.34],[-2.46,8.95],[-5.55,8.16],[-8.8,9.26],[-12.71,8.8],[-17.3,12.49],[-24,12.9]];function Jo(r,e){let t=1/0;for(let n=1;n<Qd.length;n++){let[i,s]=Qd[n-1],[a,o]=Qd[n],c=a-i,l=o-s,d=et.clamp(((r-i)*c+(e-s)*l)/(c*c+l*l),0,1),p=r-i-c*d,v=e-s-l*d;t=Math.min(t,p*p+v*v)}return 1.24+.14*Math.sin(r*1.27+e)-Math.sqrt(t)}function np(r,e){let t=2.26-Math.hypot((r+3.1)*.39,e-8.75),n=1.5-Math.hypot((r-1.84)*.34,e-8.64),i=2.64-Math.hypot((r-7.37)*.87,(e-7.37)*.8);return Math.max(t,n,i)+Math.sin(r*1.32-e*.71)*.15}function uv(r,e,t,n){let i=[],s=[],a=[],o=Math.ceil(t/e),c=o*2+1,l=p=>n&&Math.abs(p)===o?Math.sign(p)*105:p*e;for(let p=-o;p<=o;p++)for(let v=-o;v<=o;v++){let _=l(v),M=l(p),x=r(_,M);if(i.push(_,0,M),s.push(x),v===-o||p===-o)continue;let u=s.length-1,f=u-c-1;!n&&x+s[f]+s[u-1]+s[f+1]<0||a.push(f,u-1,u,f,u,f+1)}let d=new Lt;return d.setAttribute("position",new nt(i,3)),d.setAttribute("shore",new nt(s,1)),d.setIndex(a),d.computeVertexNormals(),d}var dv=`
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
`;function pv(r){let e=new Do;return e.onBeforeCompile=t=>{Object.assign(t.uniforms,r),t.vertexShader=`attribute float shore; varying vec3 vWater; varying vec4 vMirror;
`+t.vertexShader.replace("#include <project_vertex>",`
        #include <project_vertex>
        vWater = vec3(position.xz, shore);
        vMirror = gl_Position;
      `),t.fragmentShader=t.fragmentShader.replace("#include <common>",`#include <common>
`+dv).replace("#include <color_fragment>",`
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
      `)},e}var i0={coastal:{depth:hv,step:.48,extent:23,deep:"#034a87",shallow:"#20c9b4",kind:0,speed:.81,chop:1.2},cabin:{depth:Jo,step:.32,extent:24,deep:"#114658",shallow:"#45a897",kind:1,speed:.91,chop:.83},washitsu:{depth:np,step:.26,extent:12,deep:"#0c4346",shallow:"#398973",kind:2,speed:.48,chop:.52}};function r0(r,e){let t=new Cn(400,256),n={tide:{value:0},chop:{value:0},waterKind:{value:0},daylight:{value:1},sunset:{value:0},reflection:{value:t.texture},reflectionStrength:{value:1},deepWater:{value:new We},shallowWater:{value:new We},lamps:{value:Array.from({length:4},()=>new L)},koi:{value:Array.from({length:3},()=>new Qt)},rain:{value:0}},i=pv(n),s=new _n,a=new ct().makeScale(1,-1,1).setPosition(0,2*e,0),o=new L(-1,1,1),c=new ct,l=new ct,d=new We,p=new We,v=new Fo("#ffffff",2.6);s.matrixAutoUpdate=!1,s.layers.set(1),v.layers.set(1),r.add(v);let _=!0,M=null,x=new Map;function u(g,E,T,C,P,k){let G=Math.sin(k),O=Math.cos(k),Y=Math.hypot(C*G,P*O);n.koi.value[g].set(E+C*O,T+P*G,-C*G/Y,P*O/Y)}function f(g){return M?(n.tide.value=g*M.speed,M===i0.washitsu&&(u(0,-3.43,8.88,2.91,.87,g*.37+2.52),u(1,-3.05,8.41,2.7,-.72,g*.3+.13),u(2,7.19,7.33,1.43,1.74,g*.35+3.26)),!0):!1}return{setWorld(g,E,T,C,P){if(M=i0[g],!M)return;if(!x.has(g)){let O=uv(M.depth,M.step,M.extent,g==="coastal"),Y=new Dt(O,i);Y.position.y=e,Y.receiveShadow=!0,E.mesh.layers.enable(1),E.glowMesh?.layers.enable(1),E.snowCaps.layers.enable(1),E.group.add(Y),x.set(g,Y)}let k=C==="rain"||C==="storm",G={night:0,dusk:.64,day:1,dawn:.78}[T];n.waterKind.value=M.kind,f(P),n.rain.value=C==="storm"?1:k?.65:0,n.lamps.value.forEach((O,Y)=>{let re=E.lanterns[Y];re?O.set(re[0],re[1]-e,re[2]):O.set(0,0,-200)}),n.deepWater.value.set(M.deep),n.shallowWater.value.set(M.shallow),n.daylight.value=G*(k?.57:1),n.sunset.value=T==="dusk"||T==="dawn"?1:0,n.chop.value=M.chop*(k?1.72:1),p.set({day:"#518dc5",dusk:"#c17585",dawn:"#fcaa95",night:"#293b63"}[T]),k&&p.multiplyScalar(.51),_=!0},tick:f,capture(g,E,T=1){if(!M||(n.reflectionStrength.value=g.clippingPlanes.length?0:T,!n.reflectionStrength.value)||(E.updateMatrixWorld(),!_&&c.equals(E.matrixWorld)&&l.equals(E.projectionMatrix)))return;s.matrix.copy(a).multiply(E.matrixWorld).scale(o),s.projectionMatrix.copy(E.projectionMatrix),s.matrixWorldNeedsUpdate=!0;let C=g.getRenderTarget(),P=g.getClearAlpha(),k=g.shadowMap.needsUpdate;g.getClearColor(d);try{g.shadowMap.needsUpdate=!1,g.setRenderTarget(t),g.setClearColor(p,1),g.render(r,s),c.copy(E.matrixWorld),l.copy(E.projectionMatrix),_=!1}finally{g.setRenderTarget(C),g.setClearColor(d,P),g.shadowMap.needsUpdate=k}},dispose(){t.dispose(),i.dispose();for(let g of x.values())g.geometry.dispose()}}}function s0(r,e){let t=new cn;t.name="preview-courtyard",r.add(t);let n=new Pn(1,1,1),i=-.735,s=r0(t,i+.048),a=(A,he,z=0)=>{let q=Math.sin(A*127.1+he*311.7+z*73.9)*43758.5453;return q-Math.floor(q)},o=(A,he,z=0)=>A>-6.12-z&&A<6.12+z&&he>-4.72-z&&he<5.92+z,c=[[7.25,1.25],[8.6,1.25],[9.15,3.6],[8.6,6.4],[9.8,9.2],[13.2,12.6],[18.5,15.2]];function l(A,he){let z=1/0;for(let q=1;q<c.length;q++){let[Z,J]=c[q-1],[ae,B]=c[q],be=ae-Z,Ie=B-J,Ce=Math.max(0,Math.min(1,((A-Z)*be+(he-J)*Ie)/(be*be+Ie*Ie)));z=Math.min(z,Math.hypot(A-Z-be*Ce,he-J-Ie*Ce))}return z}function d(A,he,z=3){let q=document.createElement("canvas");q.width=q.height=A,he(q.getContext("2d"),A);let Z=new ci(q);return Z.colorSpace=mn,Z.wrapS=Z.wrapT=oa,Z.repeat.set(z,z),Z}let p={},v={meadow:()=>d(512,(A,he)=>{let z=new We,q=new We("#285d4d"),Z=new We("#83a854");for(let J=0;J<he;J+=4)for(let ae=0;ae<he;ae+=4){let B=J/he*54,be=ae/he*54,Ie=.43+Math.sin(B*.47+be*.16)*.18+Math.cos(be*.37-B*.29)*.13+a(B,be)*.14;z.copy(q).lerp(Z,et.clamp(Ie,0,1)),A.fillStyle="#"+z.getHexString(),A.fillRect(J,ae,4,4)}},6),forest:()=>d(512,(A,he)=>{let z=new We,q=new We("#3b5239"),Z=new We("#677d50");for(let J=0;J<he;J+=4)for(let ae=0;ae<he;ae+=4){let B=J/he*64,be=ae/he*64,Ie=.42+Math.sin(B*.31+be*.25)*.22+Math.cos(B*.18-be*.27)*.16+a(B,be,2)*.14;z.copy(q).lerp(Z,et.clamp(Ie,0,1)),A.fillStyle="#"+z.getHexString(),A.fillRect(J,ae,4,4)}},3),alpine:()=>d(512,(A,he)=>{let z=new We,q=new We("#b4c4d0"),Z=new We("#e8eff4");for(let J=0;J<he;J+=4)for(let ae=0;ae<he;ae+=4){let B=J/he*30,be=ae/he*30,Ie=.5+Math.sin(B*.28+be*.19)*.28+Math.cos(be*.31-B*.14)*.18;z.copy(q).lerp(Z,et.clamp(Ie+a(B,be,7)*.08,0,1)),A.fillStyle="#"+z.getHexString(),A.fillRect(J,ae,4,4)}},2),city:()=>d(256,(A,he)=>{let z=new We,q=new We("#3b414a"),Z=new We("#525a66");for(let J=0;J<he;J+=4)for(let ae=0;ae<he;ae+=4){let B=J%32===0||ae%32===0?.18:0;z.copy(q).lerp(Z,et.clamp(.35+a(J,ae,5)*.35+B,0,1)),A.fillStyle="#"+z.getHexString(),A.fillRect(J,ae,4,4)}},6),zen:()=>d(512,(A,he)=>{let z=new We,q=new We("#cfc9b7"),Z=new We("#e3decb");for(let J=0;J<he;J+=2)for(let ae=0;ae<he;ae+=4){let B=Math.sin(ae/he*Math.PI*36+Math.sin(J/he*Math.PI*4)*1.4)*.5+.5;z.copy(q).lerp(Z,et.clamp(B*.72+a(J,ae,9)*.22,0,1)),A.fillStyle="#"+z.getHexString(),A.fillRect(J,ae,2,4)}},4),snow:()=>d(256,(A,he)=>{let z=new We;for(let q=0;q<he;q+=4)for(let Z=0;Z<he;Z+=4)z.set("#d8e3e8").lerp(new We("#f6f9f7"),.4+a(q,Z)*.6),A.fillStyle="#"+z.getHexString(),A.fillRect(q,Z,4,4)},3)},_=new Xn(210,210),M=new In({roughness:.96}),x=new Dt(_,M);x.rotation.x=-Math.PI/2,x.position.y=i,x.receiveShadow=!0,t.add(x);let u=[n,_],f=[M],g=[],E={};function T(A){let he=new cn;he.name=`world-${A}`,he.visible=!1,t.add(he);let z=[],q=[],Z=[],J=[],ae=(ze,b,se,qe,st,ht,Qe,Ke=0,ot=!1)=>z.push({x:ze,y:b,z:se,w:qe,h:st,d:ht,tint:Qe,angle:Ke,snowCap:ot}),B=(ze,b,se,qe,st,ht,Qe="#ffe0a1",Ke)=>Z.push({x:ze,y:b,z:se,w:qe,h:st,d:ht,tint:Qe,daylight:Ke});function be(ze,b){for(let se=-6.3;se<=6.35;se+=.5)for(let qe of[-4.88,6.06])ae(se,i+.028,qe,.48,.095,.44,a(se,qe)>.5?ze:b);for(let se=-4.4;se<=5.8;se+=.5)for(let qe of[-6.32,6.32])qe>0&&se>-.3&&se<2.75||ae(qe,i+.028,se,.44,.095,.48,ze);ae(7.32,-.632,1.25,.64,.19,2.6,b,0,!0)}function Ie(ze,b,se="#8f7252",qe="#6f563d",st="#779267",ht="#8aa376",Qe="#ddb2b0",Ke="#e7c7a0"){ae(ze,1.42,b,2.46,.21,.36,se,0,!0),ae(ze,1.54,b,2.38,.04,.29,qe,0,!0);for(let ot of[-.88,.88])ae(ze+ot,1.2,b+.02,.11,.44,.11,qe,0,!0);for(let ot=0;ot<9;ot++){let Ut=ze-1.04+ot*.26,Ct=b+(a(ot,71)-.5)*.18,Tt=.22+a(ot,72)*.24;ae(Ut,1.58+Tt/2,Ct,.055,Tt,.055,ot%2?st:ht,0,!0),ae(Ut,1.62+Tt,Ct,.16,.13,.16,ot%3?Qe:Ke,0,!0),ae(Ut-.07,1.56+Tt*.45,Ct+.02,.1,.075,.085,ot%2?ht:st,0,!0)}ae(ze+.56,1.56,b+.21,.24,.04,.22,qe,0,!0),ae(ze+.56,1.65,b+.28,.13,.15,.13,qe,0,!0),B(ze+.56,1.76,b+.28,.1,.13,.1,"#ffdfa0"),ae(ze+.56,1.84,b+.28,.19,.048,.19,qe,0,!0)}function Ce(ze,b,se=1,qe="#9d9a84",st="#5f4a35",ht="#ffe0a1"){let Qe=i;ae(ze,Qe+.1*se,b,.49*se,.2*se,.49*se,qe,0,!0),ae(ze,Qe+.4*se,b,.22*se,.5*se,.22*se,st);for(let Ke of[.62,1.08])ae(ze,Qe+Ke*se,b,.5*se,.09*se,.5*se,st,0,!0);for(let Ke of[-.18,.18])for(let ot of[-.18,.18])ae(ze+Ke*se,Qe+.85*se,b+ot*se,.055*se,.42*se,.055*se,st);B(ze,Qe+.85*se,b,.33*se,.39*se,.33*se,ht),q.push([ze,Qe+.85*se,b]),ae(ze,Qe+1.17*se,b,.36*se,.115*se,.36*se,qe,0,!0),ae(ze,Qe+1.27*se,b,.14*se,.11*se,.14*se,st,0,!0)}let He=["#214f41","#326946","#4a8654","#79a448","#a5bc5d"];function De(ze,b,se,qe,st,ht){let Qe=ht.length-1;for(let Ke=0;Ke<3;Ke++){let ot=[.73,.92,.63][Ke]*qe,Ut=ze+(a(st,Ke)-.5)*qe*.34,Ct=se+(a(Ke,st)-.5)*qe*.26,Tt=b+Ke*.39*qe,dn=ht[Math.min(Qe,Ke+(st%3===0?1:0))];ae(Ut,Tt,Ct,ot*2,qe*.49,ot*1.27,dn,0,!0),ae(Ut,Tt+.014,Ct,ot*1.32,qe*.47,ot*2,dn,0,!0);for(let Kt=0;Kt<6;Kt++){let pt=Kt*Math.PI/3+st+Ke,rn=Ut+Math.cos(pt)*ot,ti=Ct+Math.sin(pt)*ot,Yt=(.29+a(st+Kt,Ke)*.33)*qe,kt=Math.min(Qe,Ke+Math.floor(a(st,Kt,Ke)*2.8));ae(rn,Tt+qe*(a(Kt,Ke,st)-.35)*.3,ti,Yt,Yt*.85,Yt,ht[kt],0,!0)}}ae(ze,b+qe*1.05,se,.86*qe,.24*qe,.92*qe,ht[Qe-1],0,!0)}function it(ze,b,se,qe,st=He,ht="#714733"){ae(ze,i+1.47*se,b,.39*se,2.94*se,.39*se,ht),ae(ze,i+.37*se,b,.53*se,.74*se,.53*se,ht);for(let Qe=0;Qe<4;Qe++){let Ke=Qe*Math.PI/2+qe,ot=Math.cos(Ke)*se,Ut=Math.sin(Ke)*se,Ct=i+(1.23+Qe*.26)*se;for(let Tt=0;Tt<3;Tt++)ae(ze+ot*(.15+Tt*.28),Ct+Tt*.29*se,b+Ut*(.15+Tt*.28),.39*se,.42*se,.39*se,ht);De(ze+ot*.92,Ct+se*.87,b+Ut*.92,se*(.68+a(qe,Qe)*.42),qe+Qe,st)}De(ze,i+3.02*se,b,1.14*se,qe+7,st)}function _t(ze,b,se,qe,st=["#2d4e3e","#386049","#477255","#244033","#568160"],ht="#5d4736"){ae(ze,i+1.5*se,b,.26*se,3*se,.26*se,ht);for(let Qe=0;Qe<7;Qe++){let Ke=(1.88-Qe*.244)*se,ot=i+(1.22+Qe*.64)*se,Ut=st[Qe%3];ae(ze,ot,b,1.8*Ke,.82*se,1.18*Ke,Ut,0,!0),ae(ze,ot+.048,b,1.2*Ke,.78*se,1.85*Ke,Ut,0,!0);for(let Ct=0;Ct<10;Ct++){let Tt=Ct*Math.PI/5+qe+Qe,dn=ze+Math.cos(Tt)*Ke*.81,Kt=b+Math.sin(Tt)*Ke*.81,pt=Ke*(.32+.3*a(Ct,qe,Qe));ae(dn,ot-a(qe,Qe,Ct)*.24,Kt,pt,.49*se,pt,st[(Ct+Qe)%st.length],0,!0)}}ae(ze,i+5.65*se,b,.32*se,.65*se,.32*se,st[2],0,!0)}function an(ze,b,se=1,qe=0,st=["#fff1c7","#ff9c84","#ffc342"],ht=i){for(let Qe=0;Qe<3;Qe++){let Ke=ze+(a(Qe,qe,2)-.5)*.58*se,ot=b+(a(Qe,3,qe)-.5)*.48*se,Ut=(.25+a(Qe,qe,4)*.27)*se,Ct=ht+Ut;ae(Ke,ht+Ut/2,ot,.043*se,Ut,.043*se,"#578446"),ae(Ke-.058*se,ht+Ut*.44,ot,.17*se,.08*se,.103*se,"#90b349",qe+Qe);let Tt=st[(Qe+Math.floor(qe))%st.length];ae(Ke,Ct,ot,.23*se,.1*se,.1*se,Tt,0,!0),ae(Ke,Ct+.009,ot,.1*se,.104*se,.23*se,Tt,0,!0),ae(Ke,Ct+.068*se,ot,.09*se,.058*se,.09*se,"#f8ad2e")}}function X(ze,b,se,qe,st=i,ht=He){let Qe=st+.11*se;ae(ze,Qe,b,se,.32*se,.85*se,ht[0],0,!0);for(let Ke=0;Ke<7;Ke++){let ot=Ke*2.4+qe,Ut=Ke*se*.082,Ct=(.28+a(qe,Ke)*.28)*se,Tt=(1.18-Ke*.105)*Ct;ae(ze+Math.sin(ot)*Ut,Qe+Tt*.55,b+Math.cos(ot)*Ut,Ct,Tt,.89*Ct,ht[1+Math.floor(a(Ke,qe)*(ht.length-1))],0,!0)}}function mt(ze){q.length&&e?.(he,q,A==="loft"?4.25:5.6);let b=new In({roughness:ze.roughness??.96,metalness:ze.metalness??.02});f.push(b);let se=new $n(n,b,Math.max(1,z.length)),qe=new ct,st=new L,ht=new sn,Qe=new L,Ke=new We;z.forEach((pt,rn)=>{st.set(pt.x,pt.y,pt.z),Qe.set(pt.w,pt.h,pt.d),ht.setFromAxisAngle(hn.DEFAULT_UP,pt.angle),se.setMatrixAt(rn,qe.compose(st,ht,Qe)),se.setColorAt(rn,Ke.set(pt.tint))}),se.count=z.length,se.castShadow=!0,se.receiveShadow=!0,se.computeBoundingSphere(),he.add(se),g.push(se);let ot=null,Ut=null,Ct=null;if(Z.length&&(Ut=new un({color:"#ffffff",toneMapped:!1}),f.push(Ut),ot=new $n(n,Ut,Z.length),Z.forEach((pt,rn)=>{st.set(pt.x,pt.y,pt.z),Qe.set(pt.w,pt.h,pt.d),ht.identity(),ot.setMatrixAt(rn,qe.compose(st,ht,Qe)),ot.setColorAt(rn,Ke.set(pt.tint))}),ot.computeBoundingSphere(),he.add(ot),g.push(ot),A==="loft")){let pt=ot.instanceColor,rn=pt.array.slice();Z.forEach((kt,Qi)=>{kt.daylight&&ot.setColorAt(Qi,Ke.set(kt.daylight))});let ti=pt.array.slice(),Yt;Ct=kt=>{if(Yt===kt)return;Yt=kt;let Qi={day:0,dawn:.28,dusk:.73,night:1}[kt];for(let ni=0;ni<ti.length;ni++)pt.array[ni]=et.lerp(ti[ni],rn[ni],Qi);pt.needsUpdate=!0}}let Tt=new Map;z.filter(pt=>pt.snowCap).forEach(pt=>{let rn=`${pt.x.toFixed(1)}:${pt.z.toFixed(1)}`;(!Tt.has(rn)||Tt.get(rn).y<pt.y)&&Tt.set(rn,pt)});let dn=new In({color:"#edf4f6",roughness:.96});f.push(dn);let Kt=new $n(n,dn,Math.max(1,Tt.size));[...Tt.values()].forEach((pt,rn)=>{st.set(pt.x,pt.y+pt.h/2+.026,pt.z),Qe.set(pt.w*1.01,.064,pt.d*1.01),ht.identity(),Kt.setMatrixAt(rn,qe.compose(st,ht,Qe))}),Kt.count=Tt.size,Kt.receiveShadow=!0,Kt.computeBoundingSphere(),Kt.visible=!1,he.add(Kt),g.push(Kt),E[A]={group:he,mesh:se,material:b,glowMesh:ot,glowMat:Ut,setWindows:Ct,lanterns:q,snowCaps:Kt,animated:J,textureKey:ze.textureKey,roughness:ze.roughness??.96,lawnTint:ze.lawnTint||"#ffffff",ambientParticleColor:ze.ambientParticleColor||"#ffe4a2",ambientAlwaysOn:!!ze.ambientAlwaysOn}}return{group:he,box:ae,glowBox:B,lanterns:q,animated:J,foundationBorder:be,windowBox:Ie,stoneLantern:Ce,broadleafTree:it,pineTree:_t,flowerCluster:an,shrub:X,finalize:mt}}function C(){let A=T("classic");A.foundationBorder("#a09579","#8a836d");let he=["#d3b998","#e5cda8","#b3aaa0","#d9c8ac"];for(let B=7.2;B<19.5;B+=.54)for(let be=-.2;be<17;be+=.49){let Ie=l(B,be);if(Ie>1.24||o(B,be,.1))continue;let He=Ie>.96?.15+a(B,be)*.21:.48+a(B,be)*.05,De=he[Math.floor(a(B,be,1)*he.length)];A.box(B,i+.028,be,He,.076,He*.91,De,(a(B,be,23)-.5)*.18,!0)}for(let B of[-1.25,1.25])A.box(9.2+B,i+1.35,3.3,.18,2.7,.18,"#7e5e40",0,!0),A.box(9.2+B,i+1.35,4.4,.18,2.7,.18,"#7e5e40",0,!0),A.box(9.2+B,i+2.72,3.85,.18,.18,1.5,"#8f6c49",0,!0);for(let B=0;B<5;B++)A.box(9.2,i+2.86,3.15+B*.35,3.1,.12,.14,"#9d7954",0,!0);for(let B=0;B<27;B++){let be=7.84+B%9*.34,Ie=3.24+Math.floor(B/9)*.54,Ce=.33+a(B,78)*.29;if(A.box(be,i+2.94,Ie,Ce,.21+Ce*.23,Ce,B%3?"#598342":"#87ae4b",0,!0),B%3!==0&&A.box(be,i+3.16,Ie,.21,.16,.21,B%2?"#db6883":"#ffa19e",0,!0),!(B<17))for(let He=0;He<2+a(B,2)*4;He++)A.box(be+Math.sin(He)*.056,i+2.92-He*.17,Ie+.22,.17,.21,.16,He%3?"#538044":"#d77796")}A.box(9.2,i+2.54,3.85,.05,.32,.05,"#4b3b2d"),A.glowBox(9.2,i+2.34,3.85,.21,.27,.21,"#ffe2a2"),A.lanterns.push([9.2,i+2.34,3.85]),A.box(9.2,i+2.46,3.85,.24,.05,.24,"#5d4834");let z=["#914852","#c55e77","#e78389","#f7aba1","#ffd1b2"],q=["#765a2f","#b5722b","#e9a735","#ffca49","#ffda72"],Z=["#174144","#235852","#286957","#438567","#60965e"];for(let B=0;B<16;B++){let be=-20+B%8*4.75,Ie=-15-a(B,91)*6;A.broadleafTree(B<8?be:Ie,B<8?Ie:be,1.35+a(B,73)*.82,B+14,Z)}for(let[B,be,Ie,Ce,He]of[[-9.7,-4.8,1.22,1],[-5.7,-10.8,1.32,2],[-9.1,-9.2,1.55,11,Z],[.3,-10.4,1.26,8],[5.7,-10.5,1.36,3,Z],[8.9,-5.5,1.56,4],[-10.7,1.5,1.62,6,z],[-13.1,6.2,1.24,5],[13.1,-.4,1.58,9],[-8.8,4.6,.91,10],[7.8,-6.4,1.05,41,q],[-8.6,-1.1,1.06,42]])A.broadleafTree(B,be,Ie,Ce,He);for(let B=0;B<72;B++){let be=-10+B%24*.91,Ie=7.72+a(B,44)*3.5,Ce=B<24?be:B<48?-Ie:Ie,He=B<24?-Ie:be;l(Ce,He)<1.5||Ce<-6&&He>5||A.shrub(Ce,He,1.1+a(B,61)*1.75,B,i,B%3?void 0:Z)}for(let B=0;B<55;B++){let be=B<28,Ie=be?-6.38+B*.47:B<42?-6.72:6.73,Ce=be?6.59:-4.71+(B<42?B-28:B-42)*.8;if(!be&&Ie>0&&Ce>-.9&&Ce<3.23)continue;let He=.54+a(B,37)*.79,De=Ie+(a(B,6)-.5)*.36,it=Ce+(a(B,2)-.5)*.29;A.shrub(De,it,He,B),A.flowerCluster(De,it,.84+a(B,53)*.35,B,B%4?void 0:["#8f79d9","#e3c8ff","#b38bde"],i+.28*He),be&&B%3===0&&A.shrub(Ie,Ce+.6,.54+a(B,52)*.6,B+30,i,Z)}for(let[B,be,Ie]of[[-4.2,9.4,1.38],[.4,11.1,1.25],[5.3,8.68,.8],[11.56,6.4,1.48]])for(let Ce=0;Ce<12;Ce++){let He=B+(a(Ce,73)-.5)*3.7,De=be+(a(Ce,74)-.5)*2.3;A.shrub(He,De,Ie*(.6+a(Ce,47)),Ce,i,Ce%2?Z:void 0),A.flowerCluster(He,De,1.15,Ce,void 0,i+Ie*.33)}for(let B=0;B<320;B++){let be=a(B,1)*26-12,Ie=a(B,2)*22-9;if(!(o(be,Ie,.62)||l(be,Ie)<1.25)){B%4===0&&A.flowerCluster(be,Ie,.61,B);for(let Ce=0;Ce<3;Ce++){let He=.08+a(be,Ie,Ce)*.15;A.box(be+Ce*.1,i+He/2,Ie+Ce%2*.09,.075,He,.088,Ce%2?"#92ad58":"#577f48")}}}let J=-7.63,ae=6.94;A.box(J,i+.025,ae,2.45,.055,1.42,"#aaa58f",0,!0);for(let B=0;B<3;B++)A.box(J,i+.5,ae+(B-1)*.31,2.11,.095,.29,B%2?"#ad7550":"#cb9463",0,!0);for(let B of[-.91,.91])A.box(J+B,i+.65,ae-.41,.13,1.3,.13,"#674132"),A.box(J+B,i+.39,ae+.38,.13,.74,.13,"#674132"),A.box(J+B,i+.79,ae,.18,.09,.98,"#bd8453",0,!0);for(let B=0;B<3;B++)A.box(J,i+.86+B*.18,ae-.42,2.12,.136,.11,"#c58b5b",0,!0);A.box(J+.45,i+.63,ae,.58,.16,.61,"#cc6c4a",0,!0),A.stoneLantern(-5.64,7.24,1.24),A.stoneLantern(.05,7.16,1.04),A.stoneLantern(5.68,6.55,1.08),A.stoneLantern(7.24,-1.1,1.2),A.stoneLantern(-7.1,3.6,1.3),A.stoneLantern(-10.55,4.05,1),A.stoneLantern(8.55,2.1,.92),A.stoneLantern(11.95,11.45,.88),A.stoneLantern(-4.55,-5.35,.82),A.windowBox(-3.6,-4.78);for(let B of[-1,1]){let be=B<0?-5.1:-2.05;for(let Ie=0;Ie<8;Ie++){let Ce=1.75+Ie*.3,He=-4.65+(a(Ie,B+80)-.5)*.05;A.box(be+B*.03,Ce,He,.15,.11,.07,Ie%2?"#6f8b60":"#7e9a69",0,!0),Ie%3===1&&A.box(be+B*.02,Ce+.06,He+.02,.11,.08,.06,"#d9b47e",0,!0)}}for(let B=0;B<13;B++){let be=-10.5+B*1.48;if(A.box(be,i+.54,-7.1,.11,1.08,.11,"#c2bfa6"),B<12)for(let Ie of[.36,.77])A.box(be+.74,i+Ie,-7.1,1.47,.095,.085,"#d2ceb5",0,Ie>.5)}A.finalize({textureKey:"meadow",roughness:.96,ambientParticleColor:"#ffe4a2"})}function P(){let A=T("cabin");A.foundationBorder("#73795e","#5b624b");for(let z=-40;z<=40;z++)for(let q=-35;q<=35;q++){let Z=z*.41,J=q*.41,ae=Jo(Z,J);if(ae<-.36||ae>.21||Z>6&&Math.abs(J-1.25)<1.2)continue;let B=a(z,q,12);if(B<.18)continue;let be=.12+B*.32,Ie=B>.75?"#747d6c":"#515f55";A.box(Z,i+be/2,J,.435,be,.435,Ie,0,!0),ae<=0&&B>.57&&(A.box(Z,i+be,J,.407,.085,.414,"#779a41",0,!0),B>.78&&A.shrub(Z,J,.46,z,i+be))}for(let[z,q]of[[-5.68,8.33],[-3.91,9.54],[-1.9,8.26],[.45,9],[9.15,4.47],[9.22,-.75]])for(let Z=0;Z<3;Z++){let J=.51-Z*.109;A.box(z+Z*.28,i+.07,q-Z*.18,J,J*.63,J,Z?"#586460":"#8d968b",0,!0),A.box(z+Z*.28,i+.054,q-Z*.18+J*.49,J*1.1,.024,.065,"#c8f5e6")}for(let z=0;z<15;z++){let q=7.09+z*.337,Z=i+.18+Math.sin(z/14*Math.PI)*.41;A.box(q,Z,1.25,.324,.15,1.93,z%3?"#aa6a3e":"#bb8551",0,!0);for(let J of[.35,2.15])z%2===0&&(A.box(q,Z+.236,J,.111,.829,.116,"#633c2a"),A.box(q,Z+.67,J,.163,.088,.171,"#cc8944",0,!0)),A.box(q,Z+.52,J,.349,.114,.128,"#864a2c",0,!0)}for(let[z,q,Z,J]of[[-9.5,-5.2,1.35,1],[-6.2,-9.6,1.5,2],[-3.2,-10.8,1.3,3],[.8,-9.8,1.45,4],[5.2,-9.2,1.55,5],[9.8,-8.5,1.4,6],[-12.5,-1.8,1.45,7],[-11.2,3.8,1.25,8],[-14.8,8.2,1.35,9],[14.8,-3.5,1.45,10],[16.2,2.8,1.55,11],[14.5,8.5,1.35,12],[-16.5,-11.5,2,13],[-8.5,-16.5,2.1,14],[2.5,-17.5,2.2,15],[13.5,-14.5,2,16],[-19.5,1.5,1.85,17],[19.8,-7.2,1.9,18]])A.pineTree(z,q,Z,J);A.broadleafTree(-7.6,-7.8,1.05,21,["#658852","#88a45c","#c8a45a","#527345","#a99953"],"#d7d0be"),A.broadleafTree(7.8,-6.2,.95,22,["#587d4b","#779759","#bd9852","#47693f"],"#d7d0be");let he=["#203d35","#2e5b40","#4a743f","#6d8e45","#8ba44d"];for(let z=0;z<38;z++){let q=-7.5+z*.41,Z=6.25+a(z,7)*.68;A.shrub(q,Z,.6+a(z,93)*.49,z,i,he),z%3===0&&A.flowerCluster(q,Z,.76,z,["#ecc16b","#d7ddac","#ffa57b"],i+.25)}for(let z=0;z<32;z++){let q=z%2?-7.8:7.83,Z=z*.46-8;q>0&&Z>-.6&&Z<2.97||Jo(q,Z)>-.33||A.shrub(q,Z,(q>0?.67:1.24)+a(z,117)*.72,z,i,he)}for(let[z,q]of[[-7.2,3.2],[-6.8,3.6],[-4.4,6.61],[2.4,6.97],[7.4,4.4],[-7.4,-3.2]])for(let Z=0;Z<3;Z++){let J=z+Z*.31,ae=q+Z%2*.29,B=.47+a(Z,q)*.43;A.box(J,i+B/2,ae,.112,B,.12,"#e6dec8"),A.box(J,i+B,ae,.38,.16,.38,"#d33e28",0,!0),A.box(J,i+B+.116,ae,.256,.112,.256,"#ef6941",0,!0),A.box(J+.054,i+B+.18,ae+.048,.082,.045,.071,"#fff3d8")}for(let z=0;z<3;z++)for(let q=0;q<5-z;q++){let Z=-7.69+(q+z*.5)*.32,J=i+.17+z*.32;A.box(Z,J,5.1,.315,.31,1.41,"#774332",0,!0),A.box(Z,J,5.817,.25,.25,.035,"#c19961"),A.box(Z,J,5.849,.108,.12,.033,"#965933")}A.stoneLantern(-3.1,6.81,1.23,"#64513a","#322824","#ffb147"),A.stoneLantern(4.7,6.89,1.3,"#64513a","#322824","#ffb147"),A.stoneLantern(-7.4,6.2,.95,"#7d8274","#4f4030","#ffd98a"),A.stoneLantern(7.7,-.4,.9,"#7d8274","#4f4030","#ffd98a"),A.stoneLantern(12.6,2.7,.9,"#7d8274","#4f4030","#ffd98a"),A.stoneLantern(-4.4,-5.6,.85,"#7d8274","#4f4030","#ffd98a"),A.windowBox(-3.6,-4.78,"#6f5036","#4c3624","#4c7548","#6f925b","#e8c488","#d78b72");for(let z=0;z<160;z++){let q=a(z,41)*30-15,Z=a(z,42)*28-13;if(o(q,Z,.7)||Jo(q,Z)>-.18)continue;let J=.2+a(z,43)*.28;A.box(q,i+J/2,Z,.22,J,.22,z%3?"#4b6f47":"#648653",a(z,44),!0),z%9===0&&A.flowerCluster(q,Z,.65,z,["#f0dca8","#e5c19c","#d8e5b8"])}A.finalize({textureKey:"forest",roughness:.98,ambientParticleColor:"#c8f09c",ambientAlwaysOn:!0})}function k(){let A=T("coastal");for(let J=-19;J<=19;J++)for(let ae=-16;ae<=16;ae++){let B=J*.49,be=ae*.49,Ie=tp(B,be),Ce=o(B,be,.32)||B<-5&&B>-8.16&&be>4.18&&be<6.77;if(Ie>.18&&!Ce)continue;let He=Ce||Ie<-.95?.42:Ie<-.24?.235:.133,De=Ie<-.24?"#ebd19e":"#d3ac79";A.box(B,i+He/2,be,.49,He,.49,He<.4?De:a(B,be)>.5?"#e6e3d3":"#d6d4c3",0,!0)}A.foundationBorder("#dcdad0","#c9cfc7");for(let J=0;J<14;J++){let ae=7.1+J*.62;if(A.box(ae,i+.44,1.25,.52,.1,2.35,J%2?"#cbb28c":"#bfa37a",0,!0),J%3===0)for(let B of[-1.05,1.05])A.box(ae,i+.46,1.25+B,.16,1.12,.16,"#856a4c",0,!0),A.box(ae,i+1.04,1.25+B,.2,.08,.2,"#f4f2e8",0,!0)}for(let J of[-1.05,1.05])A.box(11.1,i+.86,1.25+J,8.2,.05,.05,"#dfd3b8");for(let J=-4.35;J<=4.4;J+=1.45)A.box(J,i+.78,-6.2,.24,.76,.24,"#f4f3ea",0,!0),J<4.2&&A.box(J+.72,i+1.12,-6.2,1.46,.12,.22,"#4e869c",0,!0);let[he,z]=xh;for(let J=-2;J<=2;J++)for(let ae=-2;ae<=2;ae++){let B=Math.hypot(J,ae);if(B>2.35)continue;let be=.3+(2.5-B)*.34;A.box(he+J*.73,i+be/2,z+ae*.73,.747,be,.747,(J+ae)%2?"#7f8689":"#6c757a",0,!0)}for(let J=0;J<7;J++){let ae=1.3-J*.074;A.box(he,i+1.04+J*.526,z,ae,.53,ae,J%2?"#ca3935":"#fff2d5"),(J===2||J===4)&&A.box(he,i+1.04+J*.526,z+ae/2,.22,.3,.04,"#344e5c")}A.box(he,i+4.49,z,1.46,.143,1.46,"#34536a",0,!0),A.glowBox(he,i+4.89,z,.75,.64,.75,"#ffe898"),A.lanterns.push([he,i+4.89,z]);for(let J of[-1,1])for(let ae of[-.39,.39])A.box(he+J*.39,i+4.89,z+ae,.068,.68,.068,"#22455a");A.box(he,i+5.31,z,1.21,.23,1.21,"#bd3b35",0,!0),A.box(he,i+5.53,z,.74,.26,.74,"#d94d3b",0,!0),A.box(he,i+5.81,z,.19,.36,.19,"#34536a",0,!0);for(let[J,ae,B]of ep)A.box(J,i+.65*B,ae,2.2*B,1.3*B,1.8*B,"#818a8e",.3,!0),A.box(J+.4*B,i+1.2*B,ae-.3*B,1.2*B,.9*B,1.2*B,"#949ca0",.2,!0);for(let[J,ae,B,be]of[[-6.76,-3.62,.95,31],[-7.5,4.8,.9,32],[6.6,-4.24,1,33]])A.broadleafTree(J,ae,B,be,["#58856d","#6e9a81","#85ab92","#476e5c"],"#9c8d74");let q=["#21535c","#328478","#54a17d","#76b092"];for(let J=0;J<23;J++){let ae=J*.49-5.27,B=6.57-.018*ae*ae;A.box(ae,i+.192,B,.49,.384,.61,"#dab988",0,!0),A.shrub(ae,B,.56+.32*a(J,74),J,i+.426,q),A.flowerCluster(ae,B,.86,J+70,["#ee4973","#fff0dd","#ee778e"],i+.58)}for(let J of[-3.67,3.92,6.8]){let ae=J>5?-1.42:6.37-.018*J*J;A.stoneLantern(J,ae,1.34,"#f3ebda","#28566a","#ffe5a2")}A.box(-7.1,i+.55,6.2,1.9,.12,.9,"#f3eee2",-.22,!0),A.box(-7.8,i+.78,6.05,.5,.42,.88,"#568fa4",-.22,!0),A.box(-6.6,i+1.45,6.36,.1,2.3,.1,"#c7ab82");for(let J=-3;J<=3;J++)for(let ae=-3;ae<=3;ae++){if(Math.hypot(J,ae)>3.3)continue;let B=Math.hypot(J,ae)*.08;A.box(-6.6+J*.34,i+2.65-B,6.36+ae*.34,.34,.1,.34,(Math.abs(J)+Math.abs(ae))%2?"#f6f2e8":"#4b8ea4",0,!0)}A.stoneLantern(7.8,-.35,.9,"#ebe8dc","#4a7f94","#ffe7a8"),A.stoneLantern(14.5,2.4,.85,"#ebe8dc","#4a7f94","#ffe7a8"),A.windowBox(-3.6,-4.78,"#5e8d9b","#3d6f84","#5c8c72","#7aa68d","#e37c8b","#f6f2e8");function Z(J,ae,B,be,Ie="#e7e2d5",Ce="#ffffff"){let He=new cn;He.position.set(J,i+.12,ae);let De=new In({roughness:.7});f.push(De);let it=[[0,.12,0,1.76,.35,.71,Ie],[0,.28,0,1.99,.2,.74,"#a44332"],[0,.42,0,1.63,.1,.68,"#efd3a0"],[.035,1.5,0,.074,2.25,.074,"#8b6d4c"],[.24,2.54,0,.39,.139,.08,"#e6502c"]];for(let se=0;se<8;se++){let qe=.89-se*.107;it.push([.119+qe/2,.643+se*.239,0,qe,.24,.088,Ce]),se<6&&it.push([-.06-qe*.44,.642+se*.239,0,qe*.88,.24,.088,se===1?"#297d98":"#f3cc87"])}let _t=new $n(n,De,it.length),an=new ct,X=new L,mt=new sn,ze=new L,b=new We;it.forEach((se,qe)=>{X.set(se[0]*B,se[1]*B,se[2]*B),ze.set(se[3]*B,se[4]*B,se[5]*B),_t.setMatrixAt(qe,an.compose(X,mt,ze)),_t.setColorAt(qe,b.set(se[6]))}),_t.castShadow=!0,He.add(_t),A.group.add(He),g.push(_t),A.animated.push({update(se){He.position.y=i+.034+Math.sin(se*1.4+be)*.043,He.rotation.z=Math.sin(se*1.1+be)*.06,He.rotation.y=Math.sin(se*.25+be)*.15+.27}})}Z(-18.7,-9.35,.97,.4),Z(5.46,-15.71,1.18,2.2,"#c86c5a","#faf5ea"),Z(9.5,13.8,.92,4.1),A.finalize({roughness:.72,ambientParticleColor:"#e8fbff",ambientAlwaysOn:!0})}function G(){let A=T("french");for(let Ce=-8.2;Ce<=9.2;Ce+=.92)for(let He=-7;He<=8.2;He+=.92){let De=Math.hypot((Ce-.4)/8.8,(He-.5)/7.8)+(a(Ce,He,25)-.5)*.14;if(De>1.03)continue;let it=De>.84?.28:.48,_t=De>.88?"#8e96a1":a(Ce,He)>.5?"#d8d1c2":"#cbc4b4";A.box(Ce,i+it/2,He,.94,it,.94,_t,0,!0)}A.foundationBorder("#d9d2c3","#c8c0b0");let he=["#243858","#2e515b","#447075","#6c9895"];for(let Ce of[-4.8,-3.51,-.35,.94,2.23,3.52,4.81]){let He=6.57-Ce*Ce*.017;A.box(Ce,i+.67,He,.18,.77,.23,"#ded4ba",0,!0),A.box(Ce,i+1.086,He,.289,.107,.31,"#b19568",0,!0),A.shrub(Ce+.164,He+.171,.82,Ce,i+.33,he),A.flowerCluster(Ce,He+.174,.867,Ce+8,["#ffeaec","#cf80a3","#9898ff"],i+.56),!(Ce===-3.51||Ce===4.81)&&A.box(Ce+.645,i+.963,He-.022*Ce,1.31,.112,.169,"#eae0c8",.034*Ce,!0)}for(let Ce of[-2.72,3.43])A.stoneLantern(Ce,6.94,1.52,"#e6dfd0","#7f684d","#ffe390");for(let Ce=-7.2;Ce<=7.4;Ce+=1.2)A.box(Ce,i+.82,-5.9,.22,.84,.22,"#eee7d8",0,!0),Ce<7&&A.box(Ce+.6,i+1.24,-5.9,1.22,.12,.26,"#f4ede0",0,!0);for(let Ce=-5.4;Ce<=6.2;Ce+=1.25)A.box(-7.2,i+.82,Ce,.22,.84,.22,"#eee7d8",0,!0),Ce<5.6&&A.box(-7.2,i+1.24,Ce+.62,.26,.12,1.26,"#f4ede0",0,!0);for(let Ce=0;Ce<6;Ce++)A.box(7.2+Ce*.55,i+.46,1.25,.5,.14,2.5,Ce%2?"#ded7c7":"#d0c8b8",0,!0);A.box(9.6,i+.92,.45,.12,.95,.12,"#5c4b3c"),A.box(9.6,i+1.46,.45,.18,.18,.95,"#cfa75f",-.45),A.box(9.6,i+1.48,.9,.24,.24,.2,"#a98142",-.45);function z(Ce,He,De,it,_t){let X=Math.floor(it/1.15);for(let mt=0;mt<X;mt++){let ze=1-mt/X,b=De*ze,se=i+.55+mt*1.12,qe=mt>X*.58;for(let st=-b;st<=b;st+=1.65)for(let ht=-b;ht<=b;ht+=1.65){if(Math.hypot(st,ht)>b*(.85+a(st+_t,ht,mt)*.28))continue;let Ke=qe?a(st,ht,mt)>.35?"#edf3f7":"#dbe6ee":mt>X*.32?a(st,ht,mt)>.5?"#7b8796":"#6a7788":a(st,ht,mt)>.5?"#5b7167":"#4d635b";A.box(Ce+st,se,He+ht,1.65*1.04,1.18,1.65*1.04,Ke,0,qe)}}}z(-16.5,-18.5,8.2,7.5,1),z(-3.2,-23.5,9.8,10.4,2),z(12.8,-19.5,8.8,12.5,3),z(-19.6,-3.25,7.2,7.32,4),z(15.7,-7.2,7.6,9.47,5);for(let[Ce,He,De,it]of[[-7.2,-4.8,1.05,51],[-7.5,4.6,.95,52],[7.2,-5.2,1.1,53],[-5.2,-8.2,.85,54]])A.pineTree(Ce,He,De,it,["#3a5a52","#4c6d63","#608174","#2f4a44"],"#675748");A.stoneLantern(-6.8,6.2,.95,"#e6dfd0","#9c876a","#ffe6b0"),A.stoneLantern(8.6,2.4,.9,"#e6dfd0","#9c876a","#ffe6b0"),A.stoneLantern(-4.2,-5.6,.85,"#e6dfd0","#9c876a","#ffe6b0"),A.windowBox(-3.6,-4.78,"#d9c7a9","#b59b77","#678572","#84a08b","#f3e8d8","#d7a6ab");let q=new In({color:"#f5f8fb",roughness:1,transparent:!0,opacity:.78,depthWrite:!1});f.push(q);let Z=[];for(let Ce=0;Ce<42;Ce++){let He=Ce/42*Math.PI*2,De=10.8+a(Ce,101)*14;Z.push({x:Math.cos(He)*De,y:i+.08+(a(Ce,102)-.37)*(Math.sin(He)>0?.94:2.2),z:Math.sin(He)*De,sx:3.4+a(Ce,103)*3.8,sy:.7+a(Ce,104)*.8,sz:2.2+a(Ce,105)*2.6,speed:.2+a(Ce,106)*.35,phase:a(Ce,107)*6.28})}let J=new $n(n,q,Z.length);A.group.add(J),g.push(J);let ae=new ct,B=new L,be=new sn,Ie=new L;A.animated.push({update(Ce,He){q.color.set(He==="night"?"#5a7290":He==="dusk"?"#f4c8b6":He==="dawn"?"#f5e3d6":"#f5f8fb"),Z.forEach((De,it)=>{B.set(De.x+Math.sin(Ce*De.speed+De.phase)*1.4,De.y+Math.cos(Ce*.3+De.phase)*.18,De.z),Ie.set(De.sx,De.sy,De.sz),J.setMatrixAt(it,ae.compose(B,be,Ie))}),J.instanceMatrix.needsUpdate=!0}}),A.finalize({textureKey:"alpine",roughness:.92,ambientParticleColor:"#fff2d2",ambientAlwaysOn:!0})}function O(){let A=T("loft");n0(A,a,e),A.finalize({textureKey:"city",roughness:.88,metalness:.06,ambientParticleColor:"#ffd892",ambientAlwaysOn:!0})}function Y(){let A=T("washitsu");A.foundationBorder("#9c9884","#8c8875");for(let z=0;z<11;z++){let q=7.4+z*.72,Z=1.25+Math.sin(z*.55)*.9;A.box(q,i+.04,Z,.58,.09,.48,z%2?"#8b8d83":"#7c7f76",z*.2,!0)}for(let z=-22;z<=26;z++)for(let q=10;q<=27;q++){let Z=z*.405,J=q*.405,ae=np(Z,J);if(ae<-.42||ae>.142||o(Z,J,.3)||Z>.79&&Z<2.89)continue;let B=a(z,q,31),be=.12+B*.29;A.box(Z,i+be/2,J,.401,be,.399,B<.48?"#757e76":"#565e59",0,!0),ae<-.13&&B>.56&&A.shrub(Z,J,.67,z,i+be)}for(let[z,q,Z]of[[-6.36,8.4,.97],[-5.79,8.07,.65],[-2.98,7.61,1.06],[-2.36,7.37,.62],[-1.05,9.25,.92],[3.8,8.4,.84],[7.85,6.96,1.24],[8.51,6.51,.85],[6.67,8.72,1]]){for(let J=-1;J<=1;J++){let ae=(J?.37:.57)*Z;A.box(z,i+.063,q+J*.175*Z,ae,.024,.182*Z,"#619747")}if(!(Z<.9)){for(let J of[-1,1])A.box(z+J*.087,i+.135,q,.129,.11,.13,"#f57d91"),A.box(z,i+.152,q+J*.09,.129,.122,.109,"#ffc0bb");A.box(z,i+.19,q,.1,.082,.096,"#ffcf5c")}}for(let z=0;z<=16;z++){let q=z/16,Z=6.31+q*4.76,J=i+.237+2.03*q*(1-q);(z===0||z===16)&&A.box(1.82,i+.098,Z,1.84,.196,.61,"#767569",0,!0),A.box(1.82,J,Z,1.61,.159,.287,z%3?"#ac3723":"#c64628",0,!0);for(let ae of[1.06,2.58])z%4===0&&(A.box(ae,J+.255,Z,.113,.817,.118,"#982f25"),A.box(ae,J+.688,Z,.164,.126,.164,"#332e30",0,!0),A.box(ae,J+.776,Z,.078,.077,.078,"#e7b451")),A.box(ae,J+.475,Z,.127,.142,.324,"#d8502a",0,!0)}for(let z=0;z<30;z++){let q=-10.2+z%15*1.35,Z=z<15?-7.21:-10.5;A.shrub(q,Z,2.37,z)}for(let z=0;z<17;z++){let q=z*.701-6.9;(q<.5||q>3.14)&&A.shrub(q,6.14,.56+.44*a(z,29),z)}function he(z,q,Z,J){let ae=Math.floor(Z/.65);for(let B=0;B<ae;B++)if(A.box(z,i+.32+B*.65,q,.14,.61,.14,B%2?"#698a52":"#77995e"),A.box(z,i+.62+B*.65,q,.17,.05,.17,"#93ad76"),B>ae-5)for(let be=0;be<4;be++){let Ie=J+be*Math.PI/2+B;for(let Ce of[.24,.52,.81])A.box(z+Math.cos(Ie)*Ce,i+.52+B*.65-Ce*.32,q+Math.sin(Ie)*Ce,.437,.137,Ce<.8?.315:.197,be%2?"#588044":"#96ae50",-Ie,!0)}}for(let z=0;z<42;z++){let q=z%3,Z,J;q===0?(Z=-10.5+a(z,61)*20,J=-7.2-a(z,62)*5.2):q===1?(Z=-8.2-a(z,63)*4.6,J=-6+a(z,64)*13.5):(Z=8.4+a(z,65)*4.5,J=-6.5+a(z,66)*5.2),he(Z,J,3.8+a(z,67)*3.4,z)}A.broadleafTree(-10.7,1.23,1.34,77,["#b84f3f","#cc664b","#d98256","#9a3f34","#e3a26b"],"#5c4738"),A.broadleafTree(8.2,-5.56,1.38,78,["#b84f3f","#cc664b","#d98256","#9a3f34"],"#5c4738");for(let[z,q,Z]of[[-3.34,6.25,.64],[-7.1,7.02,.9],[-8.2,7.2,1.15]])A.box(z,i+.36*Z,q,1.1*Z,.72*Z,.85*Z,"#777b74",.3,!0),A.box(z,i+.74*Z,q,.8*Z,.1*Z,.62*Z,"#658454",.3,!0);A.stoneLantern(-4.19,6.35,1.17,"#969688","#55564d","#ffdaa0"),A.stoneLantern(3.35,6.71,1.3,"#969688","#55564d","#ffdaa0"),A.stoneLantern(8.5,4.6,.95,"#a8a596","#7a796e","#ffdfa2"),A.stoneLantern(-7.4,5.4,1,"#a8a596","#7a796e","#ffdfa2"),A.stoneLantern(-4.5,-5.6,.88,"#a8a596","#7a796e","#ffdfa2"),A.windowBox(-3.6,-4.78,"#997b4c","#635b3e","#5d7d4b","#789862","#d96b52","#f0e2c6"),A.finalize({textureKey:"zen",roughness:.97,ambientParticleColor:"#ffdca0"})}let re=document.createElement("canvas");re.width=re.height=32;let ne=re.getContext("2d"),ee=ne.createRadialGradient(16,16,1,16,16,15);ee.addColorStop(0,"rgba(255,255,230,1)"),ee.addColorStop(.35,"rgba(255,232,165,0.85)"),ee.addColorStop(1,"rgba(255,210,120,0)"),ne.fillStyle=ee,ne.fillRect(0,0,32,32);let ie=new ci(re),ce=42,ue=[],oe=[],ve=new Float32Array(ce*3);for(let A=0;A<ce;A++){let he,z,q=0;do A<18?(he=-7+a(A,61)*16,z=6.8+a(A,62)*6.5):A<30?(he=-14+a(A,63)*8,z=-5+a(A,64)*14):(he=6.8+a(A,65)*8,z=-4+a(A,66)*14);while(o(he,z,.5)&&++q<12);let Z=i+.55+a(A,67)*2.1;ue.push(he,Z,z),oe.push(a(A,68)*Math.PI*2),ve[A*3]=he,ve[A*3+1]=Z,ve[A*3+2]=z}let Se=new Lt;Se.setAttribute("position",new An(ve,3).setUsage(lh));let ke=new Vr({map:ie,color:"#ffe4a2",size:4.8,sizeAttenuation:!1,transparent:!0,opacity:.85,depthWrite:!1,blending:vs}),Fe=new hs(Se,ke);Fe.frustumCulled=!1,Fe.visible=!1,t.add(Fe),u.push(Se),f.push(ke);function me(A){let he=Se.attributes.position;for(let z=0;z<ce;z++){let q=oe[z];he.array[z*3]=ue[z*3]+Math.sin(A*.45+q)*.42,he.array[z*3+1]=ue[z*3+1]+Math.sin(A*.62+q*1.7)*.24,he.array[z*3+2]=ue[z*3+2]+Math.cos(A*.38+q*2.1)*.36}he.needsUpdate=!0,ke.opacity=.55+.3*Math.sin(A*.9)}let Te=new In({color:"#9fbcc3",roughness:.18,metalness:.12,transparent:!0,opacity:.58});f.push(Te);let Le=[[8.7,6.5,.8],[10.9,10.6,1.1],[7.7,3.2,.7],[-8.2,6.9,1.2],[3.8,8.8,.7],[-4.5,9.8,.9],[11.8,-.7,1.1],[-8.7,-.9,.8],[13,7.6,.9],[5.2,-6.2,.8]],Ne=new $n(n,Te,Le.length*3),Je=new ct,Xe=new L,D=new sn,I=new L;Le.forEach(([A,he,z],q)=>{for(let Z=0;Z<3;Z++)Xe.set(A+(Z-1)*.23*z,i+(l(A,he)<1.1?.064:.015),he+Z%2*.17),I.set((Z===1?1.25:.75)*z,.01,.42*z),Ne.setMatrixAt(q*3+Z,Je.compose(Xe,D,I))}),Ne.computeBoundingSphere(),t.add(Ne),g.push(Ne);let te=new In({color:"#edf3ef",roughness:1,transparent:!0,opacity:.66,depthWrite:!1});f.push(te);let W=new $n(n,te,15);[[-19,9.5,-27],[-3,12.5,-32],[19,11.2,-25]].forEach(([A,he,z],q)=>{for(let Z=0;Z<5;Z++)Xe.set(A+(Z-2)*1.7,he+Z%2*.55,z+Z%3*.35),I.set(3,.58+a(q,Z)*.55,1.6),W.setMatrixAt(q*5+Z,Je.compose(Xe,D,I))}),W.computeBoundingSphere(),t.add(W),g.push(W);let R=new un({color:"#d6e7f1",transparent:!0,opacity:.6,depthWrite:!1});f.push(R);let F=new $n(n,R,640);F.instanceMatrix.setUsage(lh),F.frustumCulled=!1,t.add(F),g.push(F);let K=new L(0,0,1),Q=Array.from({length:640},(A,he)=>{let z,q,Z=0;do z=a(he,11,Z)*40-19,q=a(he,12,Z++)*40-17;while(o(z,q,.8));return{x:z,z:q,phase:a(he,13),size:.72+a(he,14)*.55}}),Me={classic:C,cabin:P,coastal:k,french:G,loft:O,washitsu:Y},ge="clear",$="day",pe="",xe=0,ye=0;function we(A){let he=ge==="snow",z=he?.072:ge==="storm"?.94:.66;for(let q=0;q<ye;q++){let Z=Q[q],J=(Z.phase+A*z)%1;Xe.set(Z.x+(he?Math.sin(A*.8+q)*.18:0),i+.06+(1-J)*10.5,Z.z),he?(I.setScalar(.066*Z.size),D.setFromAxisAngle(hn.DEFAULT_UP,A*.22+q)):(I.set(.017,(ge==="storm"?.52:.35)*Z.size,.017),D.setFromAxisAngle(K,-.12)),F.setMatrixAt(q,Je.compose(Xe,D,I))}F.instanceMatrix.needsUpdate=!0}function Oe(){let A=E[pe]||E.classic;for(let[Ce,He]of Object.entries(E))He.group.visible=Ce===pe;let he=ge==="snow",z=["rain","storm"].includes(ge),q=$==="night",Z=["cloudy","rain","storm","snow","mist"].includes(ge),J=pe==="coastal",ae=pe==="loft";x.position.y=ae?-10.5:i,s.setWorld(pe,A,$,ge,xe),x.visible=!J;let B=he?"snow":A.textureKey;x.visible&&v[B]&&(p[B]??(p[B]=v[B]()),M.map||(M.needsUpdate=!0),M.map=p[B]);let be=he?"#ffffff":z?"#a2b9bc":ge==="mist"?"#d7e2db":q&&pe==="french"?"#6c7f99":q&&ae?"#4e5663":A.lawnTint;M.color.set(be),M.roughness=z?.62:.96,A.material.color.set(z?"#b5c5ca":"#ffffff"),A.material.roughness=z?Math.max(.55,A.roughness-.25):A.roughness,A.snowCaps.visible=he,A.glowMesh&&(A.glowMesh.visible=!0,A.glowMat.color.set(q||ae?"#ffffff":$==="dusk"?"#fff2d8":"#d8d0be"),A.setWindows?.($)),Ne.visible=z&&!J,Ne.position.y=ae?-10.5-i:0,W.visible=Z||pe==="french",te.color.set(q?"#748799":ge==="storm"?"#8c9da7":ge==="rain"?"#becdd2":$==="dusk"?"#f2cfc0":"#e9f0f0"),te.opacity=ge==="mist"?.35:.68,ye=he?240:ge==="storm"?640:z?430:0,F.visible=ye>0,F.count=ye,R.color.set(he?"#ffffff":q?"#b1c5df":"#d6e7f1"),R.opacity=he?.9:ge==="storm"?.63:.5,ke.color.set(A.ambientParticleColor);let Ie=!["rain","storm","snow"].includes(ge);Fe.visible=Ie&&($==="night"||$==="dusk"||A.ambientAlwaysOn),A.animated.forEach(Ce=>Ce.update(xe,$)),we(xe)}function Ye(A,he,z){let q=Object.hasOwn(Me,A)?A:"classic";pe===q&&ge===he&&$===z||(E[q]||Me[q](),pe=q,ge=he,$=z,Oe())}return{setEnvironment:Ye,captureWater:s.capture,tick(A){let he=E[pe]||E.classic,z=he.animated.length>0,q=s.tick(A);return!ye&&!Fe.visible&&!z&&!q?!1:(xe=A,ye&&we(A),Fe.visible&&me(A),z&&he.animated.forEach(Z=>Z.update(A,$)),!0)},getState(){let A=E[pe]||E.classic;return{worldStyle:pe,condition:ge,light:$,particles:ye,elapsed:xe,snowCover:A.snowCaps.visible,wetGround:Ne.visible,clouds:W.visible,fireflies:Fe.visible}},dispose(){t.removeFromParent(),s.dispose(),g.forEach(A=>A.dispose()),u.forEach(A=>A.dispose()),f.forEach(A=>A.dispose()),Object.values(p).forEach(A=>A.dispose()),ie.dispose()}}}function a0(r,e){let t=r.getContext();if(!r.extensions.has("EXT_color_buffer_float"))return null;let n=d=>t.getInternalformatParameter(t.RENDERBUFFER,d,t.SAMPLES)?.includes(4);if(!n(t.RGBA16F)||!n(t.DEPTH_COMPONENT24))return null;let i=new Cn(1,1,{type:Ti,samples:4,depthTexture:new Zi(1,1,Ui)}),s=new Lt;s.setAttribute("position",new nt([-1,-1,0,3,-1,0,-1,3,0],3));let a=new Ue,o=new qn({depthWrite:!1,depthTest:!1,uniforms:{frameColor:{value:i.texture},frameDepth:{value:i.depthTexture},pixels:{value:a},viewToWorld:{value:e.matrixWorld},invProjection:{value:e.projectionMatrixInverse},focus:{value:1},aperture:{value:1}},vertexShader:`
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
    `}),c=new Dt(s,o);c.frustumCulled=!1;let l=new Xr;return{render(d,p,v,_){r.getDrawingBufferSize(a),i.setSize(a.x,a.y),o.uniforms.focus.value=p;let M=["loft","coastal","cabin","washitsu"].includes(_);o.uniforms.aperture.value=v?0:M?.59:1,r.setRenderTarget(i);try{r.render(d,e)}finally{r.setRenderTarget(null)}r.render(c,l)},dispose(){i.dispose(),s.dispose(),o.dispose()}}}window.PrivateCompanionHomeRoom3D=(()=>{let r=new WeakMap,e={calendar:{label:"生活日历",target:[-5.2,2.4,-2.85],position:[3.1,5.4,5.1],fov:38},desk:{label:"日记与便签",target:[-3.7,1.35,-3.25],position:[2.3,6.4,4.5],fov:36},shelf:{label:"故事书架",target:[-4.8,1.9,-.3],position:[5.2,4.8,5.8],fov:37},wardrobe:{label:"衣柜 · 房间陈设",target:[-.25,1.9,-3.2],position:[5.9,4.6,6.3],fov:35},bed:{label:"睡眠与梦境",target:[3.8,.9,-2.1],position:[9.4,6.1,6.3],fov:36},radio:{label:"见闻电台",target:[-4.8,1,3],position:[3.5,3.7,9.1],fov:36},garden:{label:"慢慢成长",target:[4.35,.9,2.95],position:[9.9,4.3,10.5],fov:34},game:{label:"游戏伴侣"},image:{label:"生图工作室"},together:{label:"在一起"},art:{label:"相框与照片"}},t={desk:"窗边书桌",shelf:"故事书架",wardrobe:"衣柜",bed:"床与床头柜",radio:"电台边柜",garden:"阶梯花架",lounge:"阅读扶手椅",readingLamp:"落地灯",stool:"茶几",rug:"编织地毯",game:"游戏伴侣摆件",image:"生图摆件",together:"在一起电话",calendar:"生活挂历",art:"植物装饰画"},n={floor:"地面","back-wall":"后墙","left-wall":"左墙"},i=["back-wall","left-wall"],s={game:{chess:{label:"双人棋桌",surfaces:["floor"]},arcade:{label:"复古街机",surfaces:["floor"]},console:{label:"游戏挂屏",surfaces:i}},image:{camera:{label:"三脚架相机",surfaces:["floor"]},instant:{label:"拍立得展台",surfaces:["floor"]},gallery:{label:"照片挂架",surfaces:i}},together:{telephone:{label:"转盘电话柜",surfaces:["floor"]},wallPhone:{label:"壁挂电话",surfaces:i}},calendar:{calendar:{label:"便签挂历",surfaces:i}},art:{botanical:{label:"植物装饰画",surfaces:i}}},a={minX:-5.62,maxX:5.7,minZ:-4.2,maxZ:5.46,wallTop:4.65,lowWallTop:1.38,lowWallStart:1.62},o={oak:"原木日常",cream:"奶油轻居",ink:"墨蓝复古",rattan:"日式藤编",walnut:"胡桃中古",loft:"工业拼搭",blossom:"樱色软装",nordic:"北欧几何"},c=["rattan","walnut","loft","blossom","nordic"],l={oak:{note:"温润木色，保留熟悉的生活细节。",models:["窗边书桌","开放书格","竖纹双门柜","木栅床头","格栅边柜","阶梯花架","木扶手阅读椅","层叠布罩灯","编织矮茶几","椭圆织毯"]},cream:{note:"浅色饰面和饱满轮廓，让角落更轻柔。",models:["浅木围板桌","错层书格","素面分格柜","三片软包床","浅色包边柜","方柱花架","宽背软椅","方筒布罩灯","奶油方茶几","奶油条纹毯"]},ink:{note:"墨蓝与暖金搭配，点缀复古细节。",models:["金属脚书桌","宽檐书架","金线双门柜","高低栅格床","金边收音柜","细脚花架","高背阅读椅","锥形层叠灯","金脚矮茶几","墨蓝织纹毯"]},rattan:{note:"藤编格纹、细木框与竹节，带一点庭院气息。",models:["藤编抽屉桌","竹格书架","藤芯双门柜","藤编屏风床","藤编唱片柜","竹梯花架","藤背休闲椅","竹编宫灯","藤篮茶几","流苏草编毯"]},walnut:{note:"深胡桃木、收分轮廓与黄铜细节。",models:["中古抽屉桌","胡桃分区书柜","雕线胡桃柜","翼形木床头","中古唱片柜","胡桃陈列架","翼背扶手椅","琥珀蘑菇灯","椭圆双层茶几","复古菱格毯"]},loft:{note:"深色钢架、铆钉和交叉撑杆，结构清晰利落。",models:["钢架工作台","桁架书架","铆钉储物柜","钢管框架床","铆钉器材柜","钢架植物台","悬臂框架椅","折臂工作灯","框架工作茶几","拼色方格毯"]},blossom:{note:"樱粉软包和花瓣轮廓，配细腻的浅色木脚。",models:["樱色梳写桌","花瓣顶书架","花窗双门柜","花瓣软包床","樱色小边柜","花瓣托盘架","花瓣靠背椅","花苞落地灯","花瓣矮茶几","花朵簇绒毯"]},nordic:{note:"白蜡木、鼠尾草绿与几何留白，轻巧通透。",models:["A 字支架桌","几何分格架","拼色平板柜","三角拼板床","拼色几何柜","A 字花架","曲折木框椅","三脚折纸灯","三脚圆茶几","山形几何毯"]}},d={rattan:{wood:"#c6a16a",edge:"#876740",accent:"#91a17a",dark:"#596d4d",light:"#d6c59c",fabric:"#cebd92",rose:"#bb8765"},walnut:{wood:"#76503a",edge:"#48392f",accent:"#986d46",dark:"#543f34",light:"#bc996e",fabric:"#ad845f",rose:"#ba754f"},loft:{wood:"#b49a79",edge:"#38474b",accent:"#72888a",dark:"#3d4e53",light:"#b9c4bf",fabric:"#879b98",rose:"#c68a50"},blossom:{wood:"#e1c6ad",edge:"#a48a7c",accent:"#d99fac",dark:"#9c6c80",light:"#f0c6ca",fabric:"#e2b1bc",rose:"#b66f89"},nordic:{wood:"#d0b589",edge:"#786e58",accent:"#91a899",dark:"#506b63",light:"#e4eadb",fabric:"#adc2b5",rose:"#c29569"}},p={classic:{label:"庭院木屋",materials:"暖木花庭 · 绿墙裙 · 拱架花园",note:"熟悉且温润的原木小屋，窗外是花架、石径与漫步的阳光。"},cabin:{label:"森林木屋",materials:"深林松杉 · 溪流木桥 · 外露木梁",note:"隐于深林松涛与林间溪畔的横木小屋，窗外萤光点点。"},coastal:{label:"海畔白屋",materials:"碧海灯塔 · 蓝白花砖 · 百叶窗",note:"坐落海角崖边的白灰小屋，木栈道伸向波光粼粼的海面。"},french:{label:"山巅云屋",materials:"雪峰云海 · 法式线板 · 拱形观景窗",note:"云海与雪峰环绕的山巅石台，晨昏时分云雾在窗沿流动。"},loft:{label:"城市天台",materials:"天际霓虹 · 红砖原木 · 钢格窗",note:"从花栏边望向街区，水塔和信号塔之间，写字楼的灯随着暮色亮起。"},washitsu:{label:"竹林和室",materials:"竹影红枫 · 枯山水 · 榻榻米纸窗",note:"细木格与柔光纸窗，窗外是竹林、锦鲤池与静谧枯山水。"}},v={washitsu:{wall:"#e4dfc9",lower:"#d2c9aa",wood:"#a88855",edge:"#635b3e",accent:"#788369",floor:["#b7b185","#c9c39a","#c1bb90"]},loft:{wall:"#ad5f47",lower:"#994d3a",wood:"#99694b",edge:"#313c4c",accent:"#ba8152",floor:["#b18a68","#be936d","#a87955"]},french:{wall:"#f2e9da",lower:"#e4d8c2",wood:"#d9c7a9",edge:"#b59b77",accent:"#b8b89e",floor:["#bf9870","#d1b18b","#c8a67f"]},coastal:{wall:"#f0f0df",lower:"#e3e9dd",wood:"#5e8d9b",edge:"#3d6f84",accent:"#74a0ad",floor:["#e5dfc7","#f0e9d6","#dcd5bd"]},cabin:{wall:"#b28b60",lower:"#ac8056",wood:"#7e5c3f",edge:"#543f30",accent:"#799079",floor:["#b88d5f","#c6a173","#ac8257"]}},_={classic:{sky:{day:"#c7d6d8",dawn:"#e0dacc",dusk:"#dcc8bb",night:"#253a49"},fog:[27,66],hemiSky:{day:"#e9f2ef",dawn:"#e9e2d9",dusk:"#f0d8cf",night:"#b6cce6"},hemiGround:{day:"#6d5c46",dawn:"#6b5a4a",dusk:"#6d5347",night:"#4d4a55"},sunColor:{day:"#ffe0b0",dawn:"#ffd9a3",dusk:"#ffb27a",night:"#a8c9ef"},sunScale:1,hemiScale:1,fillTint:"#cfe3e7",rimTint:"#c9e0e2",lampBoost:1,exposure:1.05},cabin:{sky:{day:"#9cb5a4",dawn:"#c8d0be",dusk:"#9e9888",night:"#172926"},fog:[18,50],hemiSky:{day:"#c5ded0",dawn:"#dbe2ce",dusk:"#d7c9b3",night:"#82ada2"},hemiGround:{day:"#44543c",dawn:"#4c5640",dusk:"#4d4234",night:"#29352b"},sunColor:{day:"#f3e7b8",dawn:"#ffe0a8",dusk:"#f4a86e",night:"#8ec4be"},sunScale:.78,hemiScale:.94,fillTint:"#9ec2b0",rimTint:"#a8cfba",lampBoost:1.42,exposure:1.02},coastal:{sky:{day:"#a6d4e6",dawn:"#ebd9cd",dusk:"#e6b39c",night:"#1c334b"},fog:[30,82],hemiSky:{day:"#dff4ff",dawn:"#f7e5d9",dusk:"#f7cbb6",night:"#9ec4ea"},hemiGround:{day:"#528a99",dawn:"#6d7b85",dusk:"#78696c",night:"#2c4c63"},sunColor:{day:"#fff0cb",dawn:"#ffdbad",dusk:"#ff9b6b",night:"#b4d6ff"},sunScale:1.12,hemiScale:1.08,fillTint:"#a6dce8",rimTint:"#b8e6f2",lampBoost:.95,exposure:1.08},french:{sky:{day:"#bed4e8",dawn:"#e9d7d3",dusk:"#d8b4bc",night:"#1d2942"},fog:[24,72],hemiSky:{day:"#e8f2fc",dawn:"#f7e4df",dusk:"#efd0d5",night:"#a8bee6"},hemiGround:{day:"#8e99a6",dawn:"#8f848c",dusk:"#827380",night:"#434c63"},sunColor:{day:"#fff4dc",dawn:"#ffd8c2",dusk:"#ffab8f",night:"#bfd4ff"},sunScale:1.08,hemiScale:1.04,fillTint:"#d4e3f5",rimTint:"#e2eeff",lampBoost:1.08,exposure:1.07},loft:{sky:{day:"#88b7e4",dawn:"#f2b2aa",dusk:"#875fa5",night:"#463877"},fog:[21,53],hemiSky:{day:"#d4dde6",dawn:"#e8d6d8",dusk:"#b6a9cf",night:"#7b91c4"},hemiGround:{day:"#585a64",dawn:"#625861",dusk:"#5a4d5c",night:"#33364a"},sunColor:{day:"#ffe2be",dawn:"#ffcaa6",dusk:"#ff8c66",night:"#8cb3e8"},sunScale:.95,hemiScale:1.04,fillTint:"#adc1ef",rimTint:"#f694ad",lampBoost:1.28,exposure:1.08},washitsu:{sky:{day:"#c7d4ca",dawn:"#e3dcd0",dusk:"#d5bfb2",night:"#1e2e30"},fog:[20,56],hemiSky:{day:"#e5eee6",dawn:"#eee6d8",dusk:"#ebd4c4",night:"#9ab8be"},hemiGround:{day:"#6b6e56",dawn:"#6c6554",dusk:"#67574c",night:"#3b4340"},sunColor:{day:"#ffebc4",dawn:"#ffe0b2",dusk:"#f5aa7a",night:"#a6c5cc"},sunScale:.88,hemiScale:1,fillTint:"#c8ddd2",rimTint:"#d5e4d8",lampBoost:1.25,exposure:1.03}},M={classic:"classic",courtyard:"classic",forest:"cabin",cabin:"cabin",ocean:"coastal",sea:"coastal",coastal:"coastal",mountain:"french",peak:"french",french:"french",city:"loft",urban:"loft",loft:"loft",zen:"washitsu",bamboo:"washitsu",washitsu:"washitsu"},x=[{label:"01 / 越过屋檐 · 俯冲入室",points:[[0,18,2],[8,12,10],[6,5,9],[3,2.3,6]],target:[0,1,0],fovs:[46,50,58,64],bank:-.075,seconds:8},{label:"02 / 桌沿掠影 · 推拉变焦",anchor:"desk",points:[[2.5,2.1,4.1],[1.2,1.8,2.8],[-.4,2.7,2.9],[-1,4.6,4.8]],target:[0,1.4,.1],fovs:[50,67,54,36],bank:.045,seconds:8},{label:"03 / 书脊长廊 · 横移掠过",anchor:"shelf",points:[[-2,2.5,4.3],[0,1.85,3.6],[2.3,2.7,4]],target:[0,1.8,.1],fovs:[55,62,49],bank:-.035,seconds:7},{label:"04 / 床边低语 · 半环绕升起",anchor:"bed",points:[[-.7,1.8,4.5],[-1.8,2.4,4.1],[-2.8,3.5,2.8],[-1.6,6,1.4]],target:[0,.9,0],fovs:[59,57,50,43],bank:.075,seconds:8},{label:"05 / 叶间光线 · 低位环绕",anchor:"garden",points:[[2.4,1.7,3],[0,2.1,3.1],[-2.1,1.7,2.2],[-2.4,3.8,.6]],target:[0,1,0],fovs:[55,63,58,46],bank:-.06,seconds:7},{label:"06 / 一间生活 · 螺旋拉远",points:[[0,8,7],[-1,16,9],[12.9,12.2,15.1]],target:[0,1.15,0],fovs:[48,44,38],bank:.06,seconds:7}],u={wood:"#ad6a40",edge:"#684032",oak:"#cea06b",cream:"#f6e7ca",paper:"#fff4d8",teal:"#397c79",tealLight:"#8ab6a1",tealDark:"#234c4c",rose:"#d15b42",mustard:"#eca638",navy:"#384969",green:"#458052",leaf:"#a6bf5d",dark:"#2b3036",brass:"#efb754"},f=(E,T,C)=>{let P=parseInt(E.slice(1),16),k=parseInt(T.slice(1),16),G=O=>Math.round((P>>O&255)*(1-C)+(k>>O&255)*C);return"#"+(G(16)<<16|G(8)<<8|G(0)).toString(16).padStart(6,"0")};function g(E,T={}){var Gp;let C=structuredClone(e),P={...t},k=structuredClone(s),G=new Map,O=new Map,Y=new Map,re={},ne=new Set,ee=new Set,ie=0,ce=0,ue=null,oe=new mo,ve=new _n(38,1,.1,110),Se=new fh({antialias:!0,powerPreference:"high-performance"}),ke=Se.getContext();Se.setPixelRatio(Math.min(window.devicePixelRatio||1,1.65)),Se.shadowMap.enabled=!0,Se.shadowMap.type=gs,Se.shadowMap.autoUpdate=!1,Se.shadowMap.needsUpdate=!0,Se.outputColorSpace=mn,Se.toneMapping=Go,Se.toneMappingExposure=1.05;let Fe=a0(Se,ve);E.replaceChildren(Se.domElement),Se.domElement.setAttribute("aria-label","体素小屋。可拖动旋转、滚轮缩放，也可使用下方家具按钮浏览内容。");let me=new vh(ve,Se.domElement);me.enableDamping=!0,me.dampingFactor=.085,me.enablePan=!1,me.minDistance=1.5,me.maxDistance=36,me.minPolarAngle=.06,me.maxPolarAngle=Math.PI*.49,me.minAzimuthAngle=-.17,me.maxAzimuthAngle=Math.PI*.59;let Te=new Pn(1,1,1),Le=new In({roughness:.79,metalness:.015,fog:!1}),Ne=new In({roughness:1,emissive:"#ffad45",fog:!1}),Je=new un({color:"#fff2be",toneMapped:!1,fog:!1}),Xe=document.createElement("canvas");Xe.width=Xe.height=64;let D=Xe.getContext("2d"),I=D.createRadialGradient(32,32,0,32,32,32);for(let[h,m]of[[0,1],[.12,.7],[.32,.28],[.65,.06],[1,0]])I.addColorStop(h,`rgba(255,255,255,${m})`);D.fillStyle=I,D.fillRect(0,0,64,64);let te=new ci(Xe),W=[];function R(h,m,S,y="#ff9d40"){let w=new Lt;w.setAttribute("position",new nt(m.flat(),3));let j=new Vr({map:te,color:y,size:S,transparent:!0,opacity:0,blending:vs,depthWrite:!1,toneMapped:!1,fog:!1});j.onBeforeCompile=H=>{H.uniforms.haloOffset={value:S*.07},H.vertexShader=`uniform float haloOffset;
`+H.vertexShader.replace("#include <project_vertex>",`
          vec4 mvPosition = modelViewMatrix * vec4(transformed, 1.0);
          mvPosition.xyz -= normalize(mvPosition.xyz) * haloOffset;
          gl_Position = projectionMatrix * mvPosition;
        `)};let N=new hs(w,j);N.renderOrder=4,h.add(N),W.push(N)}let F=document.createElement("canvas");F.width=F.height=128;let K=F.getContext("2d"),Q=K.createRadialGradient(64,64,5,64,64,64);Q.addColorStop(0,"rgba(0,0,0,.97)"),Q.addColorStop(.48,"rgba(0,0,0,.81)"),Q.addColorStop(.75,"rgba(0,0,0,.32)"),Q.addColorStop(1,"rgba(0,0,0,0)"),K.fillStyle=Q,K.fillRect(0,0,128,128);let Me=new ci(F),ge=new un({map:Me,color:"#2c2118",transparent:!0,depthWrite:!1,toneMapped:!1,fog:!1}),$=new Xn(1,1),pe=new wn(new L(0,-1,0),-1.05),xe=[pe],ye=Se.clippingPlanes.slice(),we=1,Oe=new Map,Ye=[],A={},he=[],z={},q={},Z={},J={},ae=new ct,B=new sn,be=new L,Ie=new L,Ce=new We,He=0;function De(h,m=0,S=0,y=0,w=0,j=oe){let N=new cn;return N.position.set(m,S,y),N.rotation.y=w,N.userData.station=h,j.add(N),N}function it(h){let m=h.userData.station,S=De(m,0,0,0,0,h);return(q[m]||(q[m]=[])).push(S),S}let _t=De(""),an=De(""),X=De(""),mt=De(""),ze=De("");function b(h,m,S,y,w,j,N,H=u.oak,le=0,Re=0){Oe.has(h)||Oe.set(h,[]),Oe.get(h).push({x:m,y:S,z:y,w,h:j,d:N,tint:H,ry:le,rz:Re}),He++}function se(h,m,S,y,w,j){b(h,m,S,y,w,w,w,j)}function qe(h,m,S,y,w=1,j=u.rose,N=null){for(let H=0;H<4;H++){let le=(.36+H*.055)*w;b(h,m,S+(.08+H*.13)*w,y,le,.13*w,le,H===3?u.cream:j)}b(h,m,S+.54*w,y,.43*w,.024*w,.43*w,u.edge);for(let H=0;H<7;H++){let le=H*2.4,Re=.72+H%3*.22,V=Math.cos(le)*.34,fe=Math.sin(le)*.34;for(let at=0;at<5;at++){let Pe=at/4;b(h,m+V*Pe*w,S+(.57+Re*Pe*.51)*w,y+fe*Pe*w,.086*w,.18*w,.088*w,u.tealDark)}let rt=S+(.48+Re*.64)*w;for(let at=0;at<3;at++){let Pe=m+V*w,Be=y+(fe+.025)*w;if(b(h,Pe,rt+at*.085*w,Be,.205*w,.13*w,.18*w,at===2?u.leaf:u.green),at===1)for(let je of[-1,1])se(h,m+(V+je*.1)*w,rt+.085*w,Be,.13*w,u.green)}!N||H%3===0||(b(h,m+V*w,rt+.18*w,y+(fe+.025)*w,.26*w,.088*w,.177*w,N),b(h,m+V*w,rt+.206*w,y+(fe+.025)*w,.1*w,.058*w,.1*w,u.mustard))}}function st(h,m,S,y,w,j=.64,N=.16){b(h,m,S+j/2,y,N,j,.43,w),b(h,m,S+j/2,y+.221,N*.62,.024,.012,u.brass),b(h,m,S+j-.09,y+.221,N*.72,.022,.012,u.paper),b(h,m,S+j-.015,y,N*.7,.018,.38,u.paper)}function ht(h,m,S,y,w=1){b(h,m,S+.06*w,y,.48*w,.12*w,.48*w,u.brass),b(h,m,S+.4*w,y,.075*w,.65*w,.075*w,u.edge);let j=De(h.userData.station,m,S,y,0,h);j.userData.material=Ne;for(let N=0;N<5;N++){let H=(.68-N*.075)*w;b(j,0,(.6+N*.085)*w,0,H,.087*w,H,N===0?"#e59342":"#ffe4a7")}b(h,m,S+.968*w,y,.26*w,.029*w,.26*w,u.brass),R(h,[[m,S+.8*w,y]],5.3*w)}function Qe(h,m,S=u.cream,y=u.teal,w=u.oak){b(h,0,1.48,m,3.96,.068,.075,w);for(let j of[-1,1]){se(h,j*1.99,1.48,m,.14,u.brass);for(let N=0;N<6;N++){se(h,j*(1.12+N*.15),1.45,m,.072,u.brass);for(let H=0;H<13;H++){let le=.34+.57*Math.pow(Math.abs(H-9)/9,1.4),Re=j*(1.91-le*(N+.5)/6),V=m+(N%2?.1:.05),fe=N%2?S:f(S,w,.24);b(h,Re,1.28-H*.212,V,le/6+.012,.215,.09,H===12?y:fe)}}b(h,j*1.73,-.59,m+.1,.44,.13,.2,y),b(h,j*1.73,-.59,m+.21,.45,.034,.025,u.brass),b(h,j*1.56,-.78,m+.18,.052,.31,.052,u.brass),se(h,j*1.56,-.95,m+.18,.11,y)}}function Ke(h,m,S,y,w){b(h,0,4.67,0,m,.16,.4,S),b(h,0,4.77,0,m+.06,.065,.49,w),b(h,0,4.86,0,m+.16,.13,.56,S);let j=Math.round(m/.36),N=m/j;for(let H=0;H<j;H++){let le=(H-(j-1)/2)*N;b(h,le,4.967,-.045,N-.009,.12,.55,H%3?y:f(y,w,.15)),b(h,le,4.88,-.38,N-.009,.11,.22,y),H%3===1&&b(h,le,4.57,.07,.13,.17,.32,S)}}function ot(h,m,S,y){let w=De("",0,0,0,0,h),j=[];w.userData.material=Je;let N=m/S,H=le=>-y*4*le*(1-le);for(let le=0;le<S;le++){let Re=(le+.5)*N-m/2,V=H((le+.5)/S),fe=H((le+1)/S)-H(le/S);b(h,Re,V,0,Math.hypot(N,fe)+.012,.025,.025,u.edge,0,Math.atan2(fe,N)),b(h,Re,V-.054,0,.065,.115,.065,u.brass),b(w,Re,V-.16,0,.12,.13,.12,u.paper),j.push([Re,V-.16,0])}R(h,j,2.55)}function Ut(h,m,S,y,w){for(let j=0;j<w;j++){let N=Math.sin(j*1.24)*.063,H=j%2?1:-1;b(h,m+N,S-j*.128,y,.071,.17,.074,"#365442"),b(h,m+N+H*.077,S-j*.128,y+.04,.162,.126,.117,["#488052","#659646","#a6b741","#377358"][j%4],0,.37*H)}}b(_t,0,-.49,.6,12.05,.44,10.45,u.tealDark),b(_t,0,-.23,.6,12.14,.31,10.52,u.edge),b(_t,0,-.33,.6,12.19,.055,10.57,u.oak),b(_t,0,-.112,.6,12.23,.086,10.61,u.wood);for(let h of[-5.88,5.88])for(let m of[-4.45,5.65])b(_t,h,-.43,m,.46,.59,.46,u.edge),b(_t,h,-.26,m,.48,.13,.48,u.brass);let Ct=["#be8156","#cf9561","#dca675","#dfa969","#d19b69","#cf8f60","#d99d6b"];for(let h=0;h<27;h++)for(let m=0;m<7;m++){let S=-5.98+m*2.15-h*.85%2.15,y=Math.max(-5.98,S),w=Math.min(5.98,S+2.14);if(w<=y)continue;let j=-4.39+h*.378,N=w-y,H=h*37+m*11+h*m,le=Ct[H%Ct.length];b(an,(y+w)/2,-.043,j,N,.065,.369,le);for(let Re=0;Re<3;Re++){let V=(H+Re*7)%19/19;b(an,y+(.24+V*.52)*N,-.009,j+(Re-1)*.081,N*(.18+V*.27),.003,.013,f(le,Re===1?u.edge:u.cream,.18))}}b(X,0,.79,-4.47,12,1.58,.22,"#598578"),b(X,-5.62,3.16,-4.47,.76,3.2,.22,"#f0d6ae"),b(X,2.02,3.16,-4.47,7.96,3.2,.22,"#f0d6ae"),b(X,-3.6,4.49,-4.47,3.29,.53,.22,"#f0d6ae"),b(mt,-5.9,.78,.6,.22,1.56,10.18,"#598578"),b(mt,-5.9,3.15,-1.35,.22,3.2,6.3,"#ebcda7");for(let h=-5.5;h<5.8;h+=.52)b(X,h,.83,-4.31,.065,1.28,.1,"#92afa0");for(let h=-4.2;h<5.7;h+=.52)b(mt,-5.74,.83,h,.1,1.28,.065,"#92afa0");for(let[h,m]of[[.19,u.tealDark],[1.45,u.tealDark],[1.55,u.oak]])b(X,0,h,-4.29,12,.1,.19,m),b(mt,-5.72,h,.6,.19,.1,10.2,m);for(let h of[-5.8,-1.65,5.84])b(X,h,2.39,-4.36,.22,4.76,.38,u.wood);for(let[h,m]of[[1.72,4.7],[5.62,1.55]])b(mt,-5.87,m/2,h,.4,m,.21,u.wood);b(mt,-5.85,1.59,3.72,.47,.1,4.04,u.wood);for(let h=0;h<6;h++)for(let m=0;m<12;m++){let S=-1.25+m*.59+h%2*.295;b(X,S,1.9+h*.47,-4.353,.085,.085,.016,"#dbb688",0,Math.PI/4)}Ke(De("",0,0,-4.46,0,X),12.24,u.edge,u.tealDark,u.oak),Ke(De("",-5.9,0,-1.27,Math.PI/2,mt),6.14,u.edge,u.tealDark,u.oak),ot(De("",3.59,4.58,-4.04),4.36,9,.42),ot(De("",-5.52,4.55,-1.35,Math.PI/2),5.86,11,.34);for(let[h,m]of[[5.73,9],[5.4,5],[-1.82,6],[-5.38,8]])Ut(ze,h,4.65,-4.03,m);for(let[h,m]of[[1.56,9],[1.25,5]])Ut(ze,-5.52,4.62,h,m);let Tt=De("",-3.6,2.94,-4.45),dn=De("",0,0,0,0,Tt);for(let h of[-1.65,1.65])b(dn,h,0,.06,.16,2.83,.32,u.wood);for(let h of[-1.39,1.39])b(dn,0,h,.07,3.49,.14,.34,u.wood);for(let h of[-.54,.54])b(dn,h,0,.13,.074,2.72,.14,u.cream);for(let h of[-.31,.72])b(dn,0,h,.13,3.24,.078,.14,u.cream);b(dn,0,-1.48,.29,3.78,.14,.68,u.oak);for(let h of[-1.08,0,1.08])b(dn,h,1.03,.17,.35,.35,.045,u.brass,0,Math.PI/4),b(dn,h,1.03,.197,.23,.23,.022,u.teal,0,Math.PI/4);Qe(dn,.34,"#fff0d1",u.rose,u.edge),qe(Tt,-1.05,-1.4,.33,.48);let Kt=De("",0,0,0,0,Tt);b(Kt,.7,-1.38,.41,.16,.3,.12,u.brass),b(Kt,.7,-1.24,.41,.1,.06,.1,u.mustard),b(Kt,.94,-1.38,.41,.06,.22,.06,u.cream),b(Kt,1.18,-1.39,.41,.32,.035,.23,u.teal),b(Kt,1.18,-1.355,.41,.29,.03,.2,u.rose),b(Kt,1.18,-1.32,.41,.24,.03,.16,u.paper);let pt=new In({color:"#d7e9e7",roughness:.16,metalness:0,transparent:!0,fog:!1,opacity:.13,depthWrite:!1,side:Yn}),rn=new Xn(3.16,2.62),ti=new Dt(rn,pt);ti.position.set(-3.6,2.93,-4.415),ti.renderOrder=0,oe.add(ti);for(let[h,m,S,y,w,j,N]of[[0,.075,-4.325,11.86,.13,.07,u.cream],[-5.755,.075,.62,.07,.13,10.02,u.cream],[0,.148,-4.325,11.86,.022,.082,u.edge],[-5.755,.148,.62,.082,.022,10.02,u.edge],[0,4.735,-4.325,11.86,.055,.06,u.cream],[-5.76,2.4,-4.33,.055,4.55,.055,u.cream],[-5.17,2.93,-4.47,.072,2.7,.22,u.cream],[-1.98,2.93,-4.47,.072,2.7,.22,u.cream],[-3.575,4.235,-4.47,3.26,.075,.22,u.cream],[-3.575,1.61,-4.47,3.26,.075,.22,u.cream],[-5.16,2.93,-4.345,.018,2.74,.028,u.edge],[-1.99,2.93,-4.345,.018,2.74,.028,u.edge],[-3.575,4.242,-4.345,3.26,.018,.028,u.edge]])b(ze,h,m,S,y,w,j,N);let Yt={x:1.38,y:3.36,z:-4.31,cell:.071};for(let h=-3;h<=3;h++)for(let m=-3;m<=3;m++){let S=Math.hypot(m,h);S>3.22||b(ze,Yt.x+m*Yt.cell,Yt.y+h*Yt.cell,Yt.z,Yt.cell-.006,Yt.cell-.006,.035,S>2.55?u.edge:u.paper)}b(ze,Yt.x,Yt.y+.035,Yt.z+.022,.022,.16,.018,u.dark),b(ze,Yt.x+.045,Yt.y,Yt.z+.022,.12,.022,.018,u.dark),se(ze,Yt.x,Yt.y,Yt.z+.028,.034,u.brass),b(ze,Yt.x,Yt.y+.25,Yt.z,.026,.09,.022,u.brass);for(let[h,m,S]of[[2.12,.4,u.rose],[4.46,.57,u.teal],[5.32,.41,u.oak]])qe(ze,-5.77,1.63,h,m,S,h===4.46?u.cream:u.rose);for(let[h,m]of[[2.42,1.37],[5.12,1.04]]){b(ze,h,3.005,-4.195,m,.104,.326,u.oak);for(let S of[-1,1])b(ze,h+S*(m/2-.115),2.847,-4.25,.076,.22,.164,u.edge)}for(let h=0;h<4;h++)st(ze,1.943+h*.145,3.055,-4.21,[u.teal,u.rose,u.mustard,u.navy][h],.478-h*.043,.124);qe(ze,2.866,3.052,-4.178,.434,u.teal),qe(ze,4.963,3.052,-4.178,.52,u.rose,u.cream),Ut(ze,4.782,3.17,-3.974,5),b(ze,5.385,3.221,-4.16,.156,.321,.176,u.cream),se(ze,5.385,3.42,-4.16,.085,u.mustard);let kt=A.desk=De("desk",-3.7,0,-3.45),Qi=it(kt);b(kt,0,1.22,0,3.3,.18,1.3,u.oak);for(let h=0;h<11;h++)b(kt,-1.49+h*.298,1.318,0,.285,.017,1.27,h%3?"#d8b68b":"#c9a779");for(let h of[-1.42,1.42])for(let m of[-.46,.46])b(Qi,h,.58,m,.14,1.16,.14,u.edge);for(let h=0;h<3;h++)b(Qi,1.03,.43+h*.25,.02,.68,.235,1,u.teal),b(Qi,1.03,.43+h*.25,.55,.19,.05,.06,u.brass);for(let h of[-1,1]){b(kt,h*.3-.12,1.365,.07,.59,.055,.76,u.rose,0,h*.045);for(let m=0;m<4;m++)b(kt,h*.29-.12,1.397+m*.009,.07,.54,.008,.7,u.paper,0,h*.035);for(let m=0;m<6;m++)b(kt,h*.29-.12,1.442,-.17+m*.073,.38,.007,.012,"#acb3a0")}b(kt,.5,1.37,.28,.04,.045,.57,u.navy,-.26),ht(kt,-1.13,1.32,-.24,.76),b(kt,.77,1.49,-.36,.26,.34,.26,u.cream);for(let h=0;h<4;h++)b(kt,.69+h*.05,1.76,-.37,.027,.41,.03,h%2?u.rose:u.navy,0,(h-1)*.1);for(let h=0;h<3;h++)b(kt,.34+h*.02,1.35+h*.028,-.42,.3,.023,.23,[u.mustard,u.rose,u.tealLight][h]);b(kt,-1.34,1.42,.32,.17,.22,.17,u.cream),b(kt,-1.45,1.47,.32,.05,.08,.05,u.cream),b(kt,-1.34,1.53,.32,.12,.02,.12,u.edge),b(kt,1.34,1.38,-.5,.38,.055,.29,u.teal),b(kt,1.34,1.435,-.5,.34,.045,.26,u.rose),b(kt,1.34,1.49,-.5,.28,.045,.22,u.paper);let ni=De("desk",-.4,0,1.27,-.18,kt);b(ni,0,.7,0,.87,.17,.82,u.teal);for(let h of[-.34,.34])for(let m of[-.29,.29])b(ni,h,.34,m,.1,.68,.1,u.edge);for(let h=0;h<5;h++)b(ni,-.35+h*.176,1.18,.33,.12,.86,.12,u.teal);b(ni,0,1.59,.33,.9,.13,.16,u.tealDark),b(ni,0,.8,.02,.78,.065,.72,u.rose);let er=A.calendar=De("calendar",-5.69,2.84,-2.98,Math.PI/2);b(er,0,0,0,1.9,1.72,.09,u.edge),b(er,0,0,.06,1.72,1.54,.08,"#b59265"),b(er,-.25,.11,.12,1,1.23,.07,u.paper),b(er,-.25,.63,.17,1.01,.23,.05,u.rose);for(let h=0;h<7;h++)for(let m=0;m<4;m++)b(er,-.65+h*.128,.34-m*.18,.17,.065,.064,.012,m===1&&h===3?u.rose:"#b6b5a2");for(let h=0;h<3;h++)b(er,.58,.46-h*.43,.16,.4,.32,.03,[u.mustard,u.tealLight,u.cream][h],0,(h-1)*.08),se(er,.58,.56-h*.43,.19,.043,u.rose);let U=A.shelf=De("shelf",-5.19,0,-.1,Math.PI/2),de=it(U);b(de,0,1.74,-.32,2.68,3.45,.09,u.edge);for(let h of[-1.37,1.37])b(de,h,1.77,0,.16,3.54,.78,u.oak);for(let h=0;h<5;h++)if(b(U,0,.18+h*.84,0,2.9,.12,.85,u.oak),h!==4){for(let m=0;m<(h===2?6:11);m++)st(U,-1.17+m*.228,.245+h*.84,.035,[u.teal,u.rose,u.navy,u.mustard,u.cream][(m+h*2)%5],.49+(m*7+h)%4*.065,.15+m%2*.025);if(h===2){for(let m=0;m<3;m++)b(U,.7,1.99+m*.12,.1,.65,.1,.42,m%2?u.tealLight:u.cream);b(U,.7,2.42,.1,.35,.13,.3,u.brass)}}qe(U,.87,3.6,0,.68,u.teal);for(let h of[-1,1]){for(let m of[.19,3.54])b(de,h*1.36,m,0,.17,.18,.84,u.wood);for(let m of[.18,1.02,1.86,2.7,3.54])se(de,h*1.363,m,.382,.081,u.brass)}for(let h=0;h<5;h++)b(de,0,.128+h*.84,.395,2.79,.053,.059,u.wood);for(let h=0;h<3;h++)b(U,-.67,3.67+h*.12,0,.66,.1,.47,[u.teal,u.paper,u.rose][h]);let _e=A.wardrobe=De("wardrobe",-.25,0,-3.63);b(_e,0,1.68,-.39,2.55,3.25,.1,u.tealDark);for(let h of[-1.32,1.32])b(_e,h,1.7,0,.16,3.4,1.05,u.teal);for(let h of[.2,3.4])b(_e,0,h,0,2.85,.18,1.15,u.teal);b(_e,0,2.83,0,2.53,.06,.06,u.brass);for(let h=0;h<6;h++){let m=-.91+h*.36;b(_e,m,2.67,0,.04,.28,.04,u.brass);for(let S=0;S<9;S++)b(_e,m,2.48-S*.125,.04,.21+(S<2?.1:S*.009),.122,.51,[u.rose,u.cream,u.navy,u.mustard,u.tealLight,u.paper][h])}for(let h of[-.67,.67])b(_e,h,.51,0,1.15,.5,.89,u.oak),b(_e,h,.54,.48,.26,.06,.06,u.brass);for(let h of[-1,1]){let m=De("wardrobe",h*1.31,0,.56,0,_e);he.push({group:m,side:h});let S=it(m);b(S,-h*.647,1.84,0,1.28,2.92,.095,u.teal);let y=-h*.647;for(let w of[-.538,.538])b(S,y+w,1.84,.078,.082,2.69,.056,u.tealDark);for(let w of[.51,1.17,3.16])b(S,y,w,.078,1.12,.082,.06,u.tealDark);for(let[w,j]of[[.84,.465],[2.165,1.806]]){b(S,y,w,.065,.918,j,.06,"#498985");for(let N of[-.415,.415])b(S,y+N,w,.099,.021,j-.08,.018,u.tealLight);for(let N of[-1,1])b(S,y,w+N*(j/2-.04),.1,.85,.023,.018,u.tealLight)}b(S,y,2.42,.104,.313,.313,.022,u.tealDark,0,Math.PI/4),b(S,y,2.42,.12,.212,.212,.02,u.brass,0,Math.PI/4);for(let w=0;w<8;w++){let j=w*Math.PI/4;b(S,y+Math.cos(j)*.298,2.42+Math.sin(j)*.298,.11,w%2?.079:.112,.03,.021,u.brass,0,j)}for(let w of[1.56,1.91])b(m,-h*1.142,w,.102,.112,.091,.073,u.brass);b(m,-h*1.142,1.74,.117,.054,.37,.056,u.brass)}for(let[h,m,S]of[[-.58,1.04,u.wood],[.56,.88,u.mustard]]){b(_e,h,3.69,-.05,m,.38,.73,S),b(_e,h,3.88,-.05,m+.042,.073,.774,f(S,u.cream,.3));for(let y of[-.28,.28])b(_e,h+y*m,3.71,-.05,.067,.439,.79,u.edge);b(_e,h,3.78,.34,.14,.14,.048,u.brass)}b(_e,.88,3.99,.18,.18,.16,.18,u.edge),b(_e,.88,4.1,.18,.23,.045,.23,u.brass);for(let h=0;h<4;h++)b(_e,.8+h*.055,4.15+h*.055,.18,.12,.1,.12,h%2?u.leaf:u.tealDark);Ut(_e,.89,4.09,.444,5),Ut(_e,1.136,3.92,.45,3);let Ee=A.bed=De("bed",3.9,0,-2.2);for(let h of[-1.18,1.18])for(let m of[-1.64,1.64])b(Ee,h,.21,m,.17,.43,.17,u.edge);b(Ee,0,.43,0,2.81,.24,3.78,u.oak);let Ae=it(Ee);b(Ae,0,1.01,-1.89,2.7,1.18,.09,u.edge);for(let h=-6;h<=6;h++){let m=1.34-Math.abs(h)*.035;b(Ae,h*.198,.39+m/2,-1.82,.193,m,.15,u.teal),b(Ae,h*.198,.39+m,-1.82,.196,.07,.18,u.oak),h%2===0&&se(Ae,h*.198,1.22,-1.739,.04,u.brass)}for(let h of[-1,1])b(Ae,h*1.317,1.06,-1.83,.15,1.37,.2,u.wood),b(Ae,h*1.317,1.74,-1.83,.17,.08,.21,u.brass);b(Ee,0,.325,0,2.72,.075,3.64,u.edge),b(Ee,0,.68,0,2.65,.28,3.59,u.paper),b(Ee,0,.645,0,2.68,.048,3.61,"#dabd98");for(let h=-11;h<=11;h++)for(let m=0;m<24;m++){let S=-.87+m*.115,y=Math.abs(h)===11,w=.995-(y?.06:0)+.019*Math.cos(h*1.19)-(m===23?.055:0),j=y||m===23?.57:.805,N=Math.abs((h+15)%6-3),H=Math.abs((m+2)%6-3),Re=m===0||m===1||m===22||N+H===3?"#a9c3ac":N+H===0?u.paper:N+H<3?"#6e9990":u.teal;b(Ee,h*.12,(j+w)/2,S,.12,w-j,.115,Re)}for(let h of[-1,1]){let m=h*.67;b(Ee,m,.93,-1.38,1.12,.17,.61,u.cream),b(Ee,m,1.03,-1.38,.98,.16,.55,u.paper),b(Ee,m,1.12,-1.38,.74,.055,.44,u.paper);for(let S of[-1,1])b(Ee,m+S*.47,1.04,-1.38,.05,.15,.58,u.tealLight)}b(Ee,.02,1.19,-1.16,.55,.5,.22,u.mustard,0,-.13),b(Ee,.02,1.2,-1.04,.22,.22,.03,u.cream,0,.68);for(let h=0;h<24;h++){let m=-1.39+h*.12,S=h%6===2,y=h===23?.115:.12,w=1.056+Math.sin(h*1.45)*.014;b(Ee,m,w,1.26,y,.106,.76,S?"#dc9b79":u.rose);for(let j of[-1,1])b(Ee,m,w+.056,1.26+j*.27,y,.016,.039,u.cream);h%2&&b(Ee,m,w-.045,1.712,.056,.045,.16,u.cream),(h===0||h===23)&&b(Ee,m,.82,1.26,y,.48,.76,u.rose)}b(Ee,.62,1.058,.28,.41,.062,.53,u.navy,-.26),b(Ee,.62,1.097,.28,.33,.036,.47,u.paper,-.26),b(Ee,.62,1.128,.28,.41,.026,.53,u.tealDark,-.26),b(Ee,.62,1.145,.24,.23,.012,.092,u.brass,-.26);for(let h of[-2.25,-1.71])for(let m of[-1.4,-.78])b(Ee,h,.12,m,.09,.24,.09,u.edge);b(Ee,-1.98,.535,-1.09,.69,.76,.76,u.wood),b(Ee,-1.98,.953,-1.09,.75,.102,.85,u.oak);for(let h of[.36,.707])b(Ee,-1.98,h,-.687,.59,.297,.076,u.cream),b(Ee,-1.98,h,-.606,.17,.052,.09,u.brass);ht(Ee,-1.98,1.01,-1.09,.79);let Ge=it(A.rug=De("rug",-1.65,0,1.62));for(let h=-22;h<=22;h++)for(let m=-16;m<=16;m++){let S=Math.hypot(h/23,m/17);if(S>1)continue;let y=Math.cos(Math.atan2(m,h)*10),w=Math.abs((h+27)%9-4)+Math.abs((m+18)%9-4),j="#e5d8b8";S>.951?j=u.tealDark:S>.845?j=y>.46?u.mustard:u.rose:S>.78?j=u.paper:S>.725+y*.038?j=u.teal:w===2?j="#dbcaab":w===0&&(j=u.rose),b(Ge,h*.115,.025,m*.115,.112,.036,.112,j)}let Ve=A.radio=De("radio",-5.12,0,3,Math.PI/2),$e=it(Ve);for(let h of[-.94,.94])for(let m of[-.34,.34])b($e,h,.17,m,.12,.34,.12,u.edge);b($e,0,.64,0,2.34,.78,.95,u.oak);for(let h=0;h<16;h++)b($e,-.97+h*.129,.65,.495,.06,.58,.07,u.edge);b(Ve,-.35,1.37,-.02,1.3,.64,.5,u.tealDark),b(Ve,-.55,1.38,.25,.69,.44,.035,u.cream);for(let h=0;h<7;h++)for(let m=0;m<4;m++)se(Ve,-.81+h*.088,1.24+m*.091,.278,.027,u.edge);b(Ve,.055,1.45,.253,.24,.15,.04,u.mustard);for(let h=0;h<6;h++)b(Ve,-.036+h*.036,1.46,.278,.012,h%2?.042:.081,.018,u.edge);b(Ve,-.35,1.667,-.02,1.3,.06,.5,u.wood);for(let h of[-.68,-.021])b(Ve,h,1.767,-.039,.078,.171,.086,u.brass);b(Ve,-.35,1.84,-.039,.736,.083,.103,u.edge);for(let h of[-.01,.13])se(Ve,h,1.23,.29,.09,u.brass);b(Ve,-.86,1.99,-.09,.027,.72,.027,u.brass,0,-.22);for(let h=0;h<4;h++)b(Ve,.73,1.09+h*.075,.04,.49,.057,.51,h%2?u.paper:u.rose);qe(Ve,.71,1.35,-.03,.47);let tt=A.garden=De("garden",4.4,0,3.4),vt=it(tt);for(let h=0;h<3;h++){let m=.18+h*.26,S=-.62+h*.55;b(vt,S,m,-.13,.62,.09,.8,u.oak);for(let y of[-.45,.17])b(vt,S,m/2,y,.07,m,.07,u.edge);qe(tt,S,m+.05,-.11,[.73,.92,1.15][h],[u.teal,u.rose,u.oak][h],[u.cream,"#e9605c","#faf2cb"][h])}let ut=it(A.lounge=De("lounge",-2.85,0,1.3,Math.PI/2));for(let h of[-.57,.57])for(let m of[-.5,.5])b(ut,h,.17,m,.13,.34,.13,u.edge);b(ut,0,.46,0,1.44,.25,1.5,u.oak);for(let h=0;h<10;h++)for(let m=0;m<9;m++)se(ut,-.58+h*.13,.69+(h>0&&h<9&&m>0&&m<8?.04:0),-.48+m*.13,.132,(h+m)%4?"#c89669":"#d4a87a");for(let h=-5;h<=5;h++){let m=1.24-Math.abs(h)*.039;b(ut,h*.13,.53+m/2,-.64,.129,m,.2,h%2?u.rose:"#c97149")}for(let h of[-1,1]){let m=h*.76;b(ut,m,.8,0,.2,.75,1.45,u.wood),b(ut,m,1.2,.02,.24,.11,1.51,u.edge),b(ut,m,1.234,.02,.2,.067,1.45,u.oak),b(ut,h*.862,.823,.03,.023,.47,1.08,u.oak);for(let S=0;S<8;S++)b(ut,h*.875,.82,-.435+S*.134,.008,.37,.038,u.wood)}for(let h=-2;h<=2;h++)for(let m=-2;m<=2;m++){let S=Math.abs(h)+Math.abs(m);b(ut,h*.125,1.12+m*.125,-.397,.125,.125,S>=3?.16:.238,S===2?u.cream:u.mustard)}b(ut,0,1.668,-.64,1.304,.133,.217,u.wood),b(ut,-.36,1.811,-.6,.46,.153,.28,u.teal);for(let h=0;h<6;h++)b(ut,-.55+h*.078,1.47,-.47,.076,.55,.09,h%3?u.teal:u.tealLight),b(ut,-.55+h*.078,1.16,-.47,.035,.096,.06,u.paper);b(ut,.19,.833,.26,.42,.06,.45,u.paper,.26),b(ut,.19,.874,.26,.45,.021,.47,u.tealDark,.26);let It=it(A.readingLamp=De("readingLamp",-4.1,0,.16));ht(It,0,1.13,0,1.08),b(It,0,.61,0,.07,1.25,.07,u.edge),b(It,0,.065,0,.5,.13,.5,u.brass);let lt=it(A.stool=De("stool",-.95,0,1.6));for(let h=0;h<5;h++)b(lt,0,.16+h*.095,0,.95-Math.abs(h-2)*.09,.095,.83,h%2?"#c89963":"#d9b486");b(lt,0,.67,0,1.25,.1,1,u.edge),b(lt,-.14,.75,.03,.74,.045,.56,u.oak);for(let h of[-.32,.02])b(A.stool,h,.796,.02,.256,.032,.258,u.cream),b(A.stool,h,.85,.02,.17,.102,.17,u.paper),b(A.stool,h,.9,.02,.13,.015,.13,u.edge),b(A.stool,h+.104,.87,.02,.067,.066,.041,u.paper);b(A.stool,.343,.801,-.106,.244,.055,.263,u.teal);for(let h=0;h<3;h++)b(A.stool,.343,.837+h*.027,-.106,.166,.027,.185,u.mustard,h*.4);let Rt=A.art=De("art",3.92,2.99,-4.25);b(Rt,0,0,0,.58,.82,.08,u.edge),b(Rt,0,0,.05,.46,.68,.04,u.paper),b(Rt,0,-.03,.074,.024,.41,.014,u.tealDark,0,-.13);for(let h=0;h<4;h++){let m=h%2?-1:1;b(Rt,m*.067,-.136+h*.068,.084,.153,.069,.022,h%2?u.green:u.teal,0,m*.55)}b(Rt,.038,.185,.097,.142,.142,.032,u.rose),b(Rt,.038,.185,.118,.067,.067,.028,u.mustard);let en=A.entrance=De("entrance",5.89,0,1.25,-Math.PI/2),Bt=De("entrance",0,0,0,0,en);for(let h of[-1,1]){b(Bt,h*1.21,1.72,0,.29,3.45,.35,u.edge),b(Bt,h*1.22,1.72,-.18,.17,3.42,.08,u.oak);for(let m of[.22,3.14])b(Bt,h*1.21,m,0,.37,.19,.52,u.tealDark)}b(Bt,0,3.33,0,2.82,.22,.52,u.edge),b(Bt,0,3.43,0,3,.092,.64,u.oak);for(let h=-5;h<=5;h++)b(Bt,h*.28,3.53,-.06,.273,.12,.66,u.tealDark),b(Bt,h*.28,3.45,-.49,.273,.11,.24,u.tealDark);b(Bt,0,.025,-.16,2.2,.05,.58,u.edge);for(let h=0;h<3;h++){let m=-.13-h*.17,S=-.54-h*.36;b(Bt,0,m,S,2.48,.17,.4,"#c6cab9"),b(Bt,0,m+.061,S,2.56,.06,.43,u.oak)}let Wt=De("entrance",1.2,2.6,-.48,0,Bt);b(Wt,0,.38,.14,.08,.08,.54,u.edge),b(Wt,0,.25,0,.045,.29,.045,u.brass);for(let h of[-.21,.21])b(Wt,0,h,0,.37,.065,.37,u.edge);let Pt=De("entrance",0,0,0,0,Wt);Pt.userData.material=Ne,b(Pt,0,0,0,.28,.37,.28,"#ffe095"),R(Wt,[[0,0,0]],5.1);let jt=De("entrance",-1.04,0,.03,0,en),pn=De("entrance",0,0,0,0,jt),ft=new Dt(rn,pt);ft.scale.set(1.65/3.16,1.86/2.62,1),ft.position.set(1.025,2.065,0),ft.userData.station="entrance",jt.add(ft);function xt(h,m,S,y,w=3,j=2){b(h,1.025,.59,0,2.03,1.12,.13,m),b(h,1.025,3.11,0,2.03,.24,.13,m);for(let N of[.11,1.94])b(h,N,2.07,0,.2,1.86,.13,m);for(let N=1;N<w;N++)b(h,.21+N*1.63/w,2.07,0,.052,1.87,.075,y);for(let N=1;N<j;N++)b(h,1.025,1.15+N*1.84/j,0,1.65,.058,.081,y);for(let N of[-1,1]){for(let H of[.18,1.87])b(h,H,1.62,N*.08,.067,2.91,.046,S);for(let H of[.19,1.14,3.02])b(h,1.025,H,N*.08,1.76,.076,.052,S);for(let H=0;H<7;H++)b(h,.34+H*.228,.66,N*.075,.185,.77,.04,f(m,S,.19));b(h,1.85,1.54,N*.14,.105,.31,.07,u.brass),b(h,1.73,1.6,N*.19,.31,.064,.087,u.brass)}}xt(pn,u.tealDark,u.oak,u.tealDark),b(en,0,.06,.63,1.76,.045,.66,u.rose);for(let h=0;h<10;h++)b(en,-.76+h*.169,.086,.63,.02,.006,.54,u.cream);for(let[h,m]of Object.entries(A))if(P[h]&&(z[h]={},!k[h]))for(let S of["cream","ink"]){let y=De(h,0,0,0,0,m);y.visible=!1,z[h][S]=y;let w=S==="cream",j=w?u.cream:u.navy;if(h==="bed"){for(let N=0;N<(w?3:9);N++)b(y,w?-.84+N*.84:-1.2+N*.3,1.18,-1.73,w?.8:.2,w?1.45:1.65-Math.abs(N-4)*.1,.23,j);b(y,0,.26,0,2.64,.24,3.58,w?u.paper:u.navy)}else if(h==="lounge"){b(y,0,1.17,-.49,1.23,w?1.12:1.48,.25,j);for(let N of[-.76,.76])b(y,N,.93,.05,.25,w?.62:.34,1.48,j)}else if(h==="desk")if(b(y,0,.95,-.47,2.64,.36,.12,j),w)b(y,1.04,1.17,.02,.74,.13,1.07,u.cream);else for(let N of[-1.43,1.43])b(y,N,.32,0,.16,.07,1.14,u.brass);else if(h==="shelf"){for(let N=0;N<4;N++)b(y,(N%2?1:-1)*.27,.59+N*.84,.05,.075,.72,.72,j);b(y,0,3.64,0,w?2.9:3.12,.13,w?.87:1,j)}else if(h==="wardrobe"){b(y,0,3.51,0,w?2.86:3.06,w?.1:.18,1.2,j);for(let N of he){let H=De(h,0,0,0,0,N.group);H.visible=!1,((Gp=y.userData).doorPanels||(Gp.doorPanels=[])).push(H);for(let le=0;le<3;le++)b(H,-N.side*.65,.98+le*.87,.077,1.08,w?.71:.025,.035,j)}}else if(h==="stool"){b(y,0,.7,0,w?1.38:1.27,.12,w?1.1:1.04,j);for(let N of[-.5,.5])b(y,N,.28,0,.09,.53,.78,w?u.cream:u.brass)}else if(h==="radio"){b(y,0,1.04,0,2.5,.12,1.06,j);for(let N of[-1.06,1.06])b(y,N,.63,.55,.07,.7,.1,w?u.cream:u.brass)}else if(h==="readingLamp")for(let N=0;N<3;N++)b(y,0,1.95+N*.1,0,w?.62:.8-N*.18,.1,w?.62:.8-N*.18,j);else if(h==="garden")for(let N=0;N<3;N++)b(y,-.62+N*.55,.1+N*.13,-.13,w?.42:.08,.18+N*.26,.56,j);else if(h==="rug")for(let N=-15;N<=15;N++)b(y,N*.14,.05,0,.06,.014,2.4*Math.sqrt(1-(N/18)**2),w?u.paper:N%3?u.navy:u.brass)}function Zt(h,m,S,y,w){let j=new L(...m),N=new L(...S),H=j.distanceTo(N),le=Math.ceil(H/(y*.7));for(let Re=0;Re<=le;Re++){let V=j.clone().lerp(N,Re/le);se(h,V.x,V.y,V.z,y,w)}}function di(h,m,S,y,w,j,N){for(let H=0;H<=Math.floor(w/.13);H++)b(h,m-w/2+H*.13,S,y,.035,j,.038,N);for(let H=0;H<=Math.floor(j/.13);H++)b(h,m,S-j/2+H*.13,y+.021,w,.035,.025,N)}function Oi(h,m,S,y,w,j,N,H,le=0){for(let Re=-w;Re<=w;Re+=.11)for(let V=-j;V<=j;V+=.11){let fe=Math.hypot(Re/w,V/j),rt=le?.88+.12*Math.cos(Math.atan2(V/j,Re/w)*le):1;fe<=rt&&b(h,m+Re,S,y+V,.113,N,.113,H)}}function $r(h,m){var Re;let S=A[h],y=d[m],w=De(h,0,0,0,0,S);w.visible=!1,w.userData.variant=m,z[h][m]=w;let j=m==="rattan",N=m==="walnut",H=m==="loft",le=m==="blossom";if(h==="desk"){for(let V of[-1.39,1.39])if(H){for(let fe of[-.46,.46])b(w,V,.58,fe,.1,1.16,.1,y.edge);b(w,V,.08,0,.11,.1,1.02,y.edge),Zt(w,[V,.14,-.4],[V,1.13,.4],.07,y.edge)}else if(m==="nordic"){for(let fe of[-.48,.48])Zt(w,[V,.08,fe],[V,1.17,0],.11,y.wood);b(w,V,.43,0,.09,.09,.69,y.edge)}else for(let fe of[-.43,.43])Zt(w,[V,.07,fe],[V*.95,1.17,fe*.85],le?.14:.11,y.edge);if(b(w,N||le?0:.99,1,.03,N||le?2.55:.81,.33,.98,y.wood),j)di(w,.99,1,.54,.69,.25,y.light);else for(let V=0;V<(N||le?3:1);V++){let fe=N||le?-.85+V*.85:.99;b(w,fe,1,.535,N||le?.79:.68,.27,.05,y.accent),b(w,fe,1,.58,le?.09:.2,.045,.05,le?u.cream:u.brass)}H&&Zt(w,[-1.28,.18,-.47],[1.28,1.12,-.47],.065,y.edge)}else if(h==="shelf"){for(let V of[-1.36,1.36])for(let fe of[-.31,.3])b(w,V,1.77,fe,H?.085:.12,3.54,.12,y.edge);if(j)di(w,0,1.81,-.35,2.59,3.25,y.wood);else if(H)Zt(w,[-1.27,.26,-.35],[1.27,3.5,-.35],.06,y.edge),Zt(w,[1.27,.26,-.35],[-1.27,3.5,-.35],.06,y.edge);else{b(w,0,1.78,-.36,2.63,3.38,.075,N?y.dark:y.light);for(let V=0;V<4;V++)b(w,(V%2?1:-1)*.52,.6+V*.84,.04,.09,.73,.68,y.wood)}if(le)for(let V=-6;V<=6;V++)b(w,V*.21,3.5+.22*Math.sqrt(1-(V/7)**2),0,.205,.18,.79,y.accent);N&&(b(w,0,3.52,0,2.85,.15,.9,y.wood),b(w,0,.06,0,2.7,.12,.8,y.dark))}else if(h==="wardrobe"){for(let V of he){let fe=De(h,0,0,0,0,V.group),rt=-V.side*.647;fe.visible=!1,fe.userData.variant=m,((Re=w.userData).doorPanels||(Re.doorPanels=[])).push(fe),b(fe,rt,1.84,-.015,1.28,2.92,.08,j?y.dark:y.accent);for(let at of[-.59,.59])b(fe,rt+at,1.84,.045,.075,2.92,.07,y.wood);for(let at of[.43,3.25])b(fe,rt,at,.045,1.22,.08,.07,y.wood);if(j)di(fe,rt,1.84,.052,1.1,2.66,y.light);else if(N)for(let at=0;at<8;at++)b(fe,rt-.49+at*.14,1.84,.06,.06,2.6,.04,at%2?y.wood:y.dark);else if(H){for(let at of[-.53,.53])for(let Pe of[.62,1.4,2.22,3.06])se(fe,rt+at,Pe,.087,.06,u.brass);for(let at=0;at<6;at++)b(fe,rt,2.36+at*.11,.042,.72,.035,.026,y.dark)}else if(le){for(let at=-4;at<=4;at++)b(fe,rt+at*.11,2.01+.12*Math.sqrt(1-(at/5)**2),.05,.105,1.84+.24*Math.sqrt(1-(at/5)**2),.04,y.light);for(let at=0;at<4;at++)se(fe,rt+Math.cos(at*Math.PI/2)*.1,2.66+Math.sin(at*Math.PI/2)*.1,.09,.12,u.cream)}else b(fe,rt-V.side*.23,1.84,.045,.53,2.74,.04,y.light),b(fe,rt,.97,.075,1.12,.06,.03,y.wood)}(N||le)&&b(w,0,3.49,0,2.92,.12,1.16,y.wood)}else if(h==="bed"){if(j){b(w,0,1.22,-1.87,2.65,1.68,.08,y.dark),di(w,0,1.26,-1.8,2.42,1.38,y.light);for(let V of[-1.3,1.3])b(w,V,1.14,-1.83,.11,1.94,.15,y.wood);for(let V of[.53,2.03])b(w,0,V,-1.8,2.7,.1,.13,y.wood)}else if(H){for(let V of[-1.27,1.27])b(w,V,1.05,-1.86,.1,1.91,.1,y.edge);for(let V of[.8,1.98])b(w,0,V,-1.86,2.58,.08,.1,y.edge);for(let V=-5;V<=5;V++)b(w,V*.22,1.4,-1.86,.055,1.12,.055,y.edge)}else for(let V=-7;V<=7;V++){let fe=le?1.22+.6*Math.sqrt(1-(V/8)**2):N?1.25+.35*Math.abs(V/7):1.12+.5*(1-Math.abs(V/7));b(w,V*.175,.43+fe/2,-1.84,.17,fe,le?.26:.16,le?V%3?y.accent:y.light:N?y.wood:V<0?y.accent:y.light)}if(N)for(let V of[-1.35,1.35])b(w,V,1.18,-1.68,.12,1.5,.4,y.wood)}else if(h==="radio"){b(w,0,.98,0,2.36,.12,.98,y.wood),b(w,0,.37,0,2.2,.1,.88,y.wood);for(let V of[-1.06,1.06]){b(w,V,.68,0,.11,.56,.9,y.wood);for(let fe of[-.32,.32])Zt(w,[V,.03,fe],[V*.94,.38,fe*.9],.095,y.edge)}for(let V of[-.54,.54])if(j)b(w,V,.67,.39,.98,.47,.045,y.dark),di(w,V,.67,.43,.93,.43,y.light);else{if(b(w,V,.67,.43,.97,.47,.05,N?y.wood:V<0?y.accent:y.light),b(w,V+.32,.7,.49,.09,.055,.04,u.brass),H)for(let fe of[-.4,.4])for(let rt of[.5,.84])se(w,V+fe,rt,.48,.05,y.edge);if(N)for(let fe=0;fe<7;fe++)b(w,V-.41+fe*.137,.67,.47,.025,.42,.025,y.light)}}else if(h==="garden"){for(let V=0;V<3;V++){let fe=-.62+V*.55,rt=.18+V*.26;le?Oi(w,fe,rt,-.13,.4,.43,.08,V%2?y.light:y.accent,5):b(w,fe,rt,-.13,.66,.08,.79,y.wood);for(let at of[-.43,.16])m==="nordic"&&Zt(w,[fe-.24,.04,at],[fe,rt,at],.065,y.edge),b(w,fe+(m==="nordic"?.24:0),rt/2,at,H?.06:.09,rt,.07,y.edge)}(j||H)&&(Zt(w,[-.88,.1,-.48],[.78,.94,-.48],.065,y.edge),Zt(w,[-.88,.08,-.48],[-.88,.6,-.48],.07,y.edge))}else if(h==="lounge"){for(let V of[-.55,.55])for(let fe of[-.49,.49])Zt(w,[V,.05,fe],[V*.9,.63,fe*.83],H?.075:.1,y.edge);if(b(w,0,.56,0,1.36,.18,1.35,y.wood),b(w,0,.71,.02,1.25,.19,1.19,y.fabric),j){di(w,0,1.27,-.59,1.25,1.02,y.light);for(let V of[-.66,.66])b(w,V,1.26,-.6,.09,1.2,.11,y.wood);b(w,0,1.85,-.6,1.42,.08,.13,y.wood)}else if(le||N){for(let V=-4;V<=4;V++){let fe=.83+.45*Math.sqrt(1-(V/5)**2);b(w,V*.15,.65+fe/2,-.55,.145,fe,.22,le&&V%2?y.light:y.accent)}for(let V of[-.7,.7])b(w,V,1.32,-.38,.16,.88,.48,y.accent)}else{b(w,0,1.24,-.58,1.23,.98,.16,y.accent);for(let V of[-.68,.68])Zt(w,[V,.12,.6],[V,1.8,-.6],H?.08:.12,y.edge)}for(let V of[-.75,.75])b(w,V,.98,.1,.13,.47,.12,y.edge),b(w,V,1.19,0,.2,.1,1.43,N?y.wood:y.light);b(w,.12,1.01,-.31,.57,.49,.18,le?u.cream:y.light,0,-.13)}else if(h==="readingLamp"){if(m==="nordic")for(let V=0;V<3;V++){let fe=V*Math.PI*2/3;Zt(w,[Math.cos(fe)*.36,.06,Math.sin(fe)*.36],[0,1.78,0],.07,y.wood)}else Oi(w,0,.07,0,.3,.3,.12,y.edge),b(w,0,.91,0,.07,1.76,.07,y.edge);if(j){for(let V of[1.7,2.31])b(w,0,V,0,.64,.08,.64,y.wood);for(let V of[-.29,.29])for(let fe=-.27;fe<.3;fe+=.09)b(w,V,2,fe,.045,.59,.045,y.wood);for(let V of[-.29,.29])for(let fe=-.27;fe<.3;fe+=.09)b(w,fe,2,V,.045,.59,.045,y.wood);b(w,0,2,0,.42,.49,.42,"#ffdfa0")}else if(H){Zt(w,[0,1.7,0],[.35,2.16,0],.08,y.edge),se(w,0,1.7,0,.15,u.brass);for(let V=0;V<4;V++)b(w,.29,1.98+V*.09,0,.56-V*.1,.095,.47-V*.075,y.accent)}else for(let V=0;V<7;V++){let fe=N?.44*Math.sqrt(1-(V/8)**2):le?.16+Math.sin(V/6*Math.PI)*.19:.43-V*.039;Oi(w,0,1.78+V*.077,0,fe,fe,.079,V===0?"#ffe2a6":le?V%2?y.light:y.accent:N?"#c58d49":y.light,le?5:0)}}else if(h==="stool")if(j){for(let V of[-.39,.39])di(w,0,.35,V,.91,.48,y.light);for(let V of[-.47,.47])b(w,V,.34,0,.07,.55,.8,y.wood);b(w,0,.69,0,1.25,.12,1.02,y.wood)}else{if(H){b(w,0,.69,0,1.29,.12,1.02,y.wood);for(let V of[-.52,.52]){for(let fe of[-.39,.39])b(w,V,.33,fe,.07,.59,.07,y.edge);b(w,V,.08,0,.075,.075,.86,y.edge)}}else{Oi(w,0,.69,0,N?.76:.7,.56,.11,le?y.light:y.wood,le?5:0);for(let V=0;V<3;V++){let fe=V*Math.PI*2/3;Zt(w,[Math.cos(fe)*.49,.04,Math.sin(fe)*.4],[Math.cos(fe)*.31,.66,Math.sin(fe)*.3],.095,y.edge)}}N&&Oi(w,0,.23,0,.61,.43,.07,y.wood)}else if(h==="rug"){for(let V=-22;V<=22;V++)for(let fe=-16;fe<=16;fe++){let rt=V/22,at=fe/16,Pe=Math.hypot(rt,at);if(!(le?Pe<=.87+.13*Math.cos(Math.atan2(at,rt)*6):H?!0:Pe<=1))continue;let je=j?fe%3?y.light:y.wood:N?(Math.abs(V)+Math.abs(fe))%9<3?y.accent:y.light:H?(Math.floor((V+22)/6)+Math.floor((fe+16)/6))%2?y.dark:y.fabric:le?Pe<.24?u.mustard:Pe>.68?y.accent:y.light:fe+16<Math.abs(V)*.8?y.light:fe%9<3?y.dark:y.fabric;b(w,V*.113,.027,fe*.113,.111,.04,.111,je)}if(j)for(let V=-11;V<=11;V++)for(let fe of[-1,1])b(w,V*.14,.023,fe*(1.76-Math.abs(V)*.038),.045,.028,.24,y.light)}}function pi(h){let m=v[h],S=De("");S.visible=!1,Z[h]=S;let y=De("",0,0,0,0,Tt),w=De("entrance",0,0,0,0,jt);y.visible=!1,w.visible=!1,S.userData.parts=[y,w];let j=h==="washitsu",N=h==="loft",H=h==="french",le=h==="coastal",Re=h==="cabin",V=Re?.28:N?.23:.3,fe=N?.59:Re?1.47:.6;for(let Pe=0,Be=V/2;Be<4.8;Pe++,Be+=V){for(let je=-5.98+(N&&Pe%2?-fe/2:0);je<5.99;je+=fe){let Mt=Math.max(-5.98,je),wt=Math.min(5.99,je+fe),Vt=Be-V/2,Ci=Be+V/2>1.6&&Vt<4.29?[[Mt,Math.min(wt,-5.25)],[Math.max(Mt,-1.93),wt]]:[[Mt,wt]];for(let[Gi,Ws]of Ci)if(Ws-Gi>.018){let _l=N?[m.wall,m.lower,"#c17a56","#a95947"][Math.abs(Pe+Math.round(je*10+60))%4]:Re?[m.wall,m.lower,"#bc956e"][(Pe+60+Math.round(je))%3]:Be<1.48?m.lower:m.wall;b(S,(Gi+Ws)/2,Be,-4.47,Ws-Gi-.012,V-.012,Re?.27:.22,_l)}}for(let je=-4.5+(N&&Pe%2?-fe/2:0);je<5.7;je+=fe){let Mt=Math.max(-4.5,je),wt=Math.min(5.7,je+fe);if(Be>1.48&&(Mt+wt)/2>1.7)continue;let Vt=N?[m.wall,m.lower,"#ba704d"][(Pe+Math.round(je*10+60))%3]:Be<1.48?m.lower:m.wall;b(S,-5.9,Be,(Mt+wt)/2,Re?.27:.22,V-.012,wt-Mt-.012,Vt)}}for(let Pe of[.13,4.8])b(S,0,Pe,-4.29,12,Re?.2:.09,Re?.3:.14,m.edge);if(b(S,-5.72,.13,.6,.14,.09,10.2,m.edge),b(S,-5.86,4.8,-1.35,Re?.35:.2,Re?.23:.1,6.1,m.edge),j||Re||N){for(let Pe of[-5.77,-1.73,5.79])b(S,Pe,2.43,-4.25,Re?.22:.13,4.8,Re?.28:.14,m.edge);for(let Pe of[-4.36,1.62])b(S,-5.7,2.41,Pe,.16,4.7,Re?.22:.14,m.edge)}if(N){for(let Pe of[-5.78,-1.73,5.78])for(let Be=.35;Be<4.65;Be+=.52)se(S,Pe,Be,-4.16,.065,"#a1a69c");b(S,0,.76,-4.47,11.96,1.52,.16,"#67433e");for(let[Pe,Be]of[[-5.62,.72],[2.03,7.91]])b(S,Pe,3.12,-4.47,Be,3.2,.16,"#67433e");b(S,-3.6,4.53,-4.47,3.32,.46,.16,"#67433e"),b(S,-5.9,.76,.59,.16,1.52,10.17,"#67433e"),b(S,-5.9,3.1,-1.4,.16,3.2,6.2,"#67433e");for(let Pe of[4.44,4.65])b(S,0,Pe,-4.29,11.84,.055,.18,Pe>4.5?m.edge:m.accent);for(let Pe of[-5.77,-1.73,5.79]){b(S,Pe,2.44,-4.15,.059,4.75,.047,m.accent);for(let Be of[.24,1.65,3.01,4.6])b(S,Pe,Be,-4.137,.118,.081,.09,m.edge)}}if(H){for(let Pe of[.25,1.48,4.54,4.7])b(S,0,Pe,-4.28,11.85,.07,.08,"#fff4df"),b(S,-5.71,Math.min(Pe,1.48),.6,.08,.07,10.06,"#fff4df");for(let Pe=-5.23;Pe<5.6;Pe+=1.32){for(let Be of[-.5,.5])b(S,Pe+Be,.86,-4.23,.032,.97,.026,"#fff3db");for(let Be of[.37,1.34])b(S,Pe,Be,-4.23,1.03,.03,.026,"#fff3db")}for(let Pe of[2.35,4.68]){for(let Be of[-.96,.96])b(S,Pe+Be,3.07,-4.26,.04,2.17,.05,"#fff5e3");for(let Be of[1.97,4.17])b(S,Pe,Be,-4.26,1.96,.04,.05,"#fff5e3")}}if(le){b(S,0,1.5,-4.26,11.85,.075,.12,m.wood),b(S,-5.7,1.5,.6,.12,.075,10.09,m.wood);for(let Pe=-5.7;Pe<5.9;Pe+=.36)b(S,Pe,.78,-4.27,.026,1.3,.03,"#bccdc2")}if(j)for(let Pe=0;Pe<7;Pe++)for(let Be=0;Be<4;Be++){let je=-4.47+Be*2.98,Mt=-3.75+Pe*1.455;b(S,je,-.038,Mt,2.96,.065,1.435,m.edge),b(S,je,-.006,Mt,2.81,.012,1.285,m.floor[(Pe+Be)%3]);for(let wt=0;wt<11;wt++)b(S,je,.001,Mt-.55+wt*.11,2.76,.004,.018,"#a9a578")}else if(N){for(let Pe=0;Pe<21;Pe++){let Be=-4.47+(Pe+.5)*.483;for(let je=0;je<=5;je++){let Mt=-5.94+je*2.38-Pe%3*.793,wt=Math.max(-5.94,Mt),Vt=Math.min(5.94,Mt+2.364);if(Vt<=wt)continue;let vn=(wt+Vt)/2;b(S,vn,-.032,Be,Vt-wt,.054,.472,m.floor[(Pe*7+je*5)%3]),b(S,vn,-.004,Be+.103,(Vt-wt)*.62,.003,.017,m.wood)}}for(let Pe of[-5.98,5.98])b(S,Pe,-.03,.6,.138,.063,10.35,m.edge);for(let Pe of[-4.51,5.72])b(S,0,-.03,Pe,12.02,.063,.14,m.edge)}else if(le)for(let Be=0;Be<17;Be++)for(let je=0;je<20;je++){let Mt=-5.662+je*.596,wt=-4.47+.596/2+Be*.596,Vt=Be===0||Be===16||je===0||je===19,vn=Math.min(.596,5.68-(wt-.596/2));b(S,Mt,-.032,wt-(.596-vn)/2,.596-.017,.05,vn-.017,Vt?m.edge:m.floor[(Be*2+je)%3]),Vt&&b(S,Mt,-.004,wt,.2,.006,.2,"#eee9d5",Math.PI/4)}else for(let Pe=0;Pe<23;Pe++)for(let Be=0;Be<8;Be++){let je=-5.96+Be*1.49,Mt=-4.46+Pe*.442;if(H){let wt=(Pe+Be)%2===0;for(let Vt=0;Vt<3;Vt++)b(S,je+.745+(wt?(Vt-1)*.49:0),-.032,Mt+.223+(wt?0:(Vt-1)*.145),wt?.48:1.47,.05,wt?.432:.139,m.floor[Vt])}else{b(S,je+.745,-.032,Mt+.223,1.474,.05,.432,m.floor[(Pe+Be)%3]);for(let wt of[-.12,.12])b(S,je+.745,-.005,Mt+.223+wt,1.2,.004,.009,m.wood)}}for(let Pe of[-1.65,1.65])b(y,Pe,0,.1,Re?.2:.12,2.9,.28,m.wood);for(let Pe of[-1.4,1.4])b(y,0,Pe,.1,3.5,Re?.18:.12,.28,m.wood);if(b(y,0,-1.48,.24,3.7,.14,.68,m.wood),j)b(y,0,0,.014,3.19,2.67,.03,"#eee9cb"),di(y,0,0,.11,3.15,2.62,m.wood);else if(H){for(let Pe of[-.52,.52])b(y,Pe,-.22,.15,.055,2.25,.08,"#fff5df");for(let Pe=-14;Pe<=14;Pe++){let Be=Pe/14,je=.62+.72*Math.sqrt(Math.max(0,1-Be*Be));b(y,Be*1.53,je,.17,.117,.12,.12,"#fff6e2"),je<1.28&&b(y,Be*1.53,(je+1.36)/2,.06,.114,1.36-je,.1,m.wall)}b(y,0,-.24,.15,3.16,.055,.08,"#fff5df")}else{for(let Pe=1;Pe<(N?5:3);Pe++)b(y,-1.65+Pe*3.3/(N?5:3),0,.14,N?.05:.07,2.7,.09,m.edge);for(let Pe of N?[-.68,0,.68]:[0])b(y,0,Pe,.14,3.24,.06,.09,m.edge)}if(le)for(let Pe of[-1,1]){b(y,Pe*1.85,0,.25,.38,2.88,.11,m.edge);for(let Be=0;Be<19;Be++)b(y,Pe*1.85,-1.29+Be*.143,.33,.34,.065,.1,m.accent)}if(Re){b(y,0,1.52,.05,3.96,.21,.45,m.edge);for(let Pe of[-1.74,1.74])for(let Be of[-1.32,1.32])se(y,Pe,Be,.27,.09,"#343f37")}j||Qe(y,.34,H?"#fff6e6":le?"#f3f0dd":Re?"#d8c29f":N?"#d8cbb7":m.wall,le?m.wood:m.accent,m.wood);let rt=j?"#e2ddbe":N?m.edge:H?m.wall:m.wood;xt(w,rt,m.edge,j?m.wood:m.edge,j?6:N?4:3,j?6:H?3:2);let at=N?"#485464":H?"#688080":le?"#477f98":Re?"#3c594c":"#595455";Ke(De("",0,0,-4.46,0,S),12.24,m.edge,at,m.wood),Ke(De("",-5.9,0,-1.27,Math.PI/2,S),6.14,m.edge,at,m.wood),b(S,-5.85,1.59,3.72,.47,.1,4.04,m.wood),zn()}function Fi(h,m){let S=A[h],y=De(h,0,0,0,0,S);(J[h]||(J[h]={}))[m]=y;let w=(H=1.15)=>{b(y,0,.76,0,H,.12,.8,u.oak),b(y,0,.694,0,H-.038,.045,.777,u.wood),(m==="telephone"||m==="instant")&&(b(y,0,.479,0,H-.265,.42,.61,u.wood),b(y,0,.49,.32,H-.338,.329,.05,u.cream),b(y,0,.533,.367,.168,.04,.046,u.brass));for(let le of[-1,1])for(let Re of[-1,1])b(y,le*(H/2-.12),.37,Re*.28,.12,.74,.12,u.edge)},j=(H,le,Re=1.45,V=.9)=>{b(y,0,H,le,Re+.16,V+.16,.16,u.dark),b(y,0,H,le+.09,Re,V,.035,u.tealDark);for(let fe=0;fe<8;fe++)se(y,-.52+fe*.14,H-.25+fe%3*.15,le+.115,.1,fe%2?u.mustard:u.tealLight)},N=(H,le)=>{b(y,0,H,0,.8,le?.94:.19,le?.22:.57,u.teal),le||(b(y,0,H-.143,0,.74,.108,.52,u.tealDark),b(y,0,H+.097,.07,.41,.036,.37,u.cream),b(y,0,H+.12,.07,.17,.028,.16,u.tealDark));for(let V=0;V<10;V++){let fe=V*Math.PI/5;se(y,Math.cos(fe)*.16,le?H-.07+Math.sin(fe)*.16:H+.13,le?.14:.07+Math.sin(fe)*.16,.065,u.brass)}let Re=le?.23:-.146;b(y,0,H+(le?.3:.23),Re,.72,.11,.125,u.rose);for(let V of[-.34,.34])b(y,V,H+(le?.25:.19),le?.25:Re,.184,.23,.225,u.rose),b(y,V,H+(le?.223:.105),le?.25:Re,.2,.042,.24,u.edge);for(let V=0;V<16;V++)se(y,.44+V%2*.06,H-.04-V*.035,.1,.06,u.dark)};if(m==="chess"){w(1.55),b(y,0,.87,0,1.5,.12,1.3,u.edge);for(let H=0;H<8;H++)for(let le=0;le<8;le++)b(y,-.56+H*.16,.94,-.56+le*.16,.155,.025,.155,(H+le)%2?u.cream:u.tealDark);for(let H=0;H<8;H++)for(let le of[-1,1]){let Re=-.56+H*.16,V=le*.56,fe=le<0?u.cream:u.rose;b(y,Re,.978,V,.122,.049,.122,fe),b(y,Re,1.044,V,.07,.12,.07,fe),se(y,Re,1.1+H%3*.015,V,.08,fe),b(y,Re,.982,le*.4,.093,.058,.093,fe),se(y,Re,1.046,le*.4,.072,fe)}for(let H of[-1,1])b(y,H*.689,.933,0,.032,.018,1.27,u.brass),b(y,0,.627,H*.292,1.25,.183,.072,u.wood),b(y,0,.612,H*.358,.217,.051,.093,u.brass)}else if(m==="arcade"){b(y,0,.64,0,1.14,1.28,.95,u.teal),b(y,0,1.43,-.26,1.14,1.62,.44,u.teal),j(1.62,.005,.88,.66),b(y,0,2.25,-.06,1.2,.27,.8,u.rose),b(y,0,1.22,.31,1.2,.13,.62,u.dark),b(y,-.3,1.38,.37,.055,.22,.055,u.edge),se(y,-.3,1.5,.37,.13,u.rose);for(let H=0;H<3;H++)se(y,.13+H*.17,1.31,.39,.1,H%2?u.mustard:u.tealLight);for(let H=0;H<6;H++)se(y,-.4+H*.16,2.25,.35,.08,u.cream)}else if(m==="console"){j(.1,.03),b(y,0,-.63,.16,1.62,.1,.45,u.oak),b(y,0,-.51,.19,.7,.15,.28,u.cream);for(let H of[-.22,.22])se(y,H,-.42,.3,.1,u.rose)}else if(m==="camera"||m==="instant"){let H=m==="camera"?1.65:1.08;if(m==="instant")w();else{b(y,0,.95,0,.07,1.18,.07,u.edge);for(let[le,Re]of[[-.5,.32],[.5,.32],[0,-.5]])Zt(y,[0,1.25,0],[le,.07,Re],.065,u.edge)}b(y,0,H,0,.88,.57,.37,m==="instant"?u.cream:u.teal);for(let le of[-1,1])b(y,0,H+le*.222,0,.88,.078,.38,u.oak);b(y,-.06,H,.225,.412,.412,.131,u.dark),b(y,-.06,H,.305,.352,.352,.056,u.brass),b(y,-.06,H,.356,.286,.286,.079,u.navy),b(y,-.06,H,.395,.183,.183,.035,u.tealDark),b(y,-.108,H+.053,.409,.057,.057,.007,u.paper),b(y,.286,H+.103,.203,.133,.098,.048,u.cream),m==="camera"&&(b(y,0,1.319,0,.387,.106,.295,u.brass),b(y,0,1.225,0,.192,.083,.161,u.navy)),b(y,-.21,H+.33,-.02,.28,.11,.2,u.dark),se(y,.28,H+.3,0,.12,u.rose),m==="instant"&&(b(y,0,H-.36,.23,.6,.025,.45,u.paper),b(y,0,H-.34,.23,.45,.012,.29,u.tealLight))}else if(m==="gallery"){b(y,0,.48,0,1.75,.065,.1,u.edge);for(let H=-1;H<=1;H++)b(y,H*.57,.07-H%2*.1,.04,.49,.67,.07,u.cream),b(y,H*.57,.12-H%2*.1,.085,.37,.43,.02,H===0?u.tealLight:u.rose),se(y,H*.57,.44,.08,.09,u.brass)}else if(m==="telephone")w(),N(1.02,!1);else if(m==="wallPhone")N(0,!0),b(y,0,0,-.15,1.08,1.44,.1,u.oak);else if(m==="monitor")w(.9),b(y,0,1.08,0,.14,.35,.15,u.navy),b(y,0,1.48,0,1.13,.73,.12,u.navy),b(y,0,1.48,.071,.97,.57,.025,u.teal),b(y,-.18,1.56,.09,.47,.04,.025,u.paper),b(y,-.25,1.44,.09,.33,.04,.025,u.tealLight),b(y,0,.955,.32,.63,.04,.2,u.cream);else if(m==="pedestal")w(.8),b(y,0,.99,0,.52,.34,.44,u.teal),b(y,0,1.18,0,.58,.045,.5,u.paper),se(y,0,1.28,0,.16,u.brass);else if(m==="globe"){b(y,0,.78,0,.86,.08,.86,u.oak),b(y,0,.72,0,.76,.05,.76,u.wood),b(y,0,.23,0,.66,.055,.66,u.wood);for(let Be of[-.3,.3])for(let je of[-.3,.3])b(y,Be,.38,je,.09,.76,.09,u.edge);b(y,-.09,.29,.08,.36,.065,.075,u.paper),b(y,-.09,.295,.08,.045,.072,.082,u.brass),b(y,.17,.28,-.08,.13,.045,.13,u.brass),b(y,.17,.305,-.08,.08,.016,.08,u.tealDark),b(y,0,.85,0,.44,.06,.44,u.edge),b(y,0,.905,0,.3,.05,.3,u.wood),b(y,0,.97,0,.1,.09,.1,u.brass);let H=De(h,0,1.42,0,0,y);H.rotation.z=et.degToRad(-23.5);for(let Be=-7;Be<=7;Be++){let je=Be/7*(Math.PI*.52);se(H,Math.cos(je)*.44,Math.sin(je)*.44,0,.055,u.brass)}b(H,0,.41,0,.05,.12,.05,u.brass),b(H,0,-.41,0,.05,.12,.05,u.brass),se(H,0,.48,0,.078,u.brass),se(H,0,-.475,0,.066,u.brass);let le=De(h,0,0,0,0,H);le.userData.variant="globe";let Re=.078,V=(Be,je)=>Be>.14&&Be<.78&&je>.2&&je<2.25||Be>-.48&&Be<.24&&je>-.22&&je<.75||Be>.18&&Be<.76&&je>-2.35&&je<-1.05||Be>-.58&&Be<.14&&je>-1.38&&je<-.58||Be>-.52&&Be<-.18&&je>1.85&&je<2.65,fe=[[.55,2.08],[.69,2.03],[.39,1.99],[.84,.28],[.89,.01],[.71,-.06],[.71,-1.29],[.6,-2.06],[.34,1.27],[-.41,-.81],[-.59,2.64],[.52,.54]],rt=[];for(let Be=-4;Be<=4;Be++)for(let je=-4;je<=4;je++)for(let Mt=-4;Mt<=4;Mt++){let wt=Be*Be+je*je+Mt*Mt;if(wt>18.2||wt<10.2)continue;let Vt=Math.sqrt(wt)||1,vn=Be/Vt,Ci=je/Vt,Gi=Mt/Vt,Ws=Math.asin(Ci),_l=Math.atan2(Gi,vn),Ka,xl,Vp=!1;if(Math.abs(je)>=4||Math.abs(je)===3&&(Be+Mt&1)===0)Ka="#edf4f6",xl="#6a8198";else if(V(Ws,_l)){let Wp=(Be+je+Mt&3)===0;Ka=Wp?"#cfa96c":(Be^Mt)&1?"#6aa063":"#87b575",xl=Wp?"#49493f":"#274142",Vp=fe.some(([I0,L0])=>Math.abs(Ws-I0)<.19&&Math.abs(_l-L0)<.24)}else Ka=Be+je+Mt&1?"#3b7ea4":"#2f6a8d",xl=Be+je+Mt&1?"#193550":"#142a40";se(le,Be*Re,je*Re,Mt*Re,Re*1.03,Ka),rt.push({nx:vn,ny:Ci,nz:Gi,dayTint:Ka,nightTint:xl,isCity:Vp})}zn();let at=le.children.find(Be=>Be.isInstancedMesh)||null,Pe=new cn;Pe.userData.station=h,le.add(Pe),O.set(h,{spinner:le,earthMesh:at,voxelMeta:rt,overlay:Pe,overlayDisposables:[],beacons:[],traveler:null,arcCurve:null,spinSpeed:.38,hoverLift:0}),ul(h),vp(h,Y.get(h)||null);return}zn()}for(let[h,m,S]of[["game",.6,3.5],["image",2.9,4.65],["together",-2.2,4.5]])A[h]=De(h,m,0,S),z[h]={},Fi(h,Object.keys(k[h])[0]);function zn(){for(let[h,m]of Oe){let S=new $n(Te,h.userData.material||Le,m.length);m.forEach((y,w)=>{be.set(y.x,y.y,y.z),Ie.set(y.w,y.h,y.d),B.setFromEuler(new Kn(0,y.ry,y.rz)),ae.compose(be,B,Ie),S.setMatrixAt(w,ae),S.setColorAt(w,Ce.set(y.tint))}),S.castShadow=!0,S.receiveShadow=!0,S.userData.station=h.userData.station,S.userData.baseColors=m.map(y=>y.tint),S.userData.variant=h.userData.variant||"",h.add(S),Ye.push(S)}Oe.clear(),E.dataset.voxelCount=String(He)}zn();let Tr=new Oo,on=new ms;on.castShadow=!0,on.shadow.mapSize.set(2048,2048),Object.assign(on.shadow.camera,{left:-15,right:15,top:15,bottom:-15,near:.5,far:52}),on.shadow.normalBias=.023,on.shadow.bias=-12e-5,on.shadow.radius=3.5;let As=new ms;As.position.set(5,6,10);let Qr=new ms;Qr.position.set(-8,3,3),oe.add(Tr,on,As,Qr);let Cs=new qr("#ffad5f",1,6,1.6);Cs.position.set(-1.98,1.78,-.97),Ee.add(Cs);let La=new qr("#ffb663",1,5,1.6);La.position.set(-1.13,2.07,-.11),kt.add(La);let St=new qr("#ffb459",1,6,1.6);St.position.set(.15,2,.12),A.readingLamp.add(St);let wi=new qr("#ffb05b",1,6.75,1.7);wi.position.set(1.13,2.65,-.37),en.add(wi);let Ln=document.createElement("canvas");Ln.width=Ln.height=64;let Ai=Ln.getContext("2d"),Rs=Ai.createLinearGradient(0,0,0,64);Rs.addColorStop(0,"rgba(0,0,0,.34)"),Rs.addColorStop(1,"rgba(0,0,0,0)"),Ai.fillStyle=Rs,Ai.fillRect(0,0,64,64);let wr=new ci(Ln),Ar=document.createElement("canvas");Ar.width=Ar.height=64;let $t=Ar.getContext("2d"),fi=$t.createLinearGradient(0,0,64,0);fi.addColorStop(0,"rgba(0,0,0,.34)"),fi.addColorStop(1,"rgba(0,0,0,0)"),$t.fillStyle=fi,$t.fillRect(0,0,64,64);let Ps=new ci(Ar),Zn=new Xn(1,1),kn=new un({map:wr,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1}),Dn=new un({map:Ps,color:"#2b2118",transparent:!0,opacity:.62,depthWrite:!1,toneMapped:!1}),tr=new Dt(Zn,kn);tr.rotation.x=-Math.PI/2,tr.position.set(0,.012,-3.86),tr.scale.set(11.86,1.05,1),tr.renderOrder=1;let es=new Dt(Zn,Dn);es.rotation.x=-Math.PI/2,es.position.set(-5.29,.012,.62),es.scale.set(1.05,10.02,1),es.renderOrder=1,oe.add(tr,es);let nr=s0(oe,R);E.dataset.environment="courtyard";let ii=new zo(new Rn,"#dfb55d");ii.material.depthTest=!0,ii.material.transparent=!0,ii.material.opacity=.32,ii.visible=!1,ii.renderOrder=8,oe.add(ii);let Xt=document.createElement("div");Xt.className="home-room-hover-title",Xt.hidden=!0,Xt.setAttribute("role","tooltip"),E.appendChild(Xt);let ir=!1,mi="",Mh="",Is=0,Ko=()=>{Is&&(clearTimeout(Is),Is=0)},rr=()=>{Ko(),ir=!1,mi="",Mh="",Xt.hidden=!0,Xt.classList.remove("is-interactive")},ip=()=>{Is||!mi||(Is=setTimeout(()=>{Is=0,!ir&&ln!==mi&&rr()},180))},rp=()=>{mi&&(ir=!0,Ko())},sp=()=>{mi&&!ir&&(ir=!0,Ko())},ap=()=>{ir=!1,ln!==mi&&ip()},op=h=>{h.stopPropagation()},lp=h=>{if(!h.target?.closest?.("[data-globe-tip-action]")||!mi)return;h.preventDefault(),h.stopPropagation();let S=mi;rr(),T.onSelect?.(S)};Xt.addEventListener("pointerenter",rp),Xt.addEventListener("pointermove",sp),Xt.addEventListener("pointerleave",ap),Xt.addEventListener("pointerdown",op),Xt.addEventListener("click",lp),ii.material.fog=!1;let Bi=new Bo(12,48,"#547d71","#8ba698");Bi.material.fog=!1,Bi.position.set(0,.04,.6),Bi.scale.z=.85,Bi.visible=!1,Bi.material.transparent=!0,Bi.material.opacity=.3,oe.add(Bi);let Hn=!1,Jn=!1,Cr=0,Gn="overview",ln="",Nt=!0,sr=!0,bh=!0,Rr=null,Da=0,$o=!1,Qo=0,gi=!1,Ua=-1,Ot=null,Sh=0,ar=!1,Ls=0,Na=0,Ds=0,or=!1,Pr=0,yt=!1,Un="lounge",Ir=[],Us=[],Vn=null,ri="classic",Ht=null,zi={},lr={},vi={},ki={},cr={},Ns={},_i="",hr=!1,Oa=[],el=!!T.reducedMotion,Tn=el||!!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,Eh=window.matchMedia?.("(prefers-reduced-motion: reduce)"),Fa=new xa,Th=new xa,tl=new Ue,nl={x:0,y:0},Gt=null,ur=null,Ba={},za={photo:null,work:null},wh=0,bn=t0(oe,()=>({bounds:a,obstacles:[{id:"door-sweep",x:4.8,z:1.365,halfX:1.18,halfZ:1.285,angle:0},...Object.keys(P).filter(h=>h!=="rug"&&A[h]?.visible&&vi[h]==="floor").map(h=>{let m=Ih(h);return{id:h,x:m.center.x,z:m.center.z,halfX:m.half.x,halfZ:m.half.z,angle:A[h].rotation.y}})],desk:A.desk.visible?{approach:A.desk.localToWorld(new L(-.4,0,2.28)),seat:A.desk.localToWorld(new L(-.4,.795,1.27)),angle:A.desk.rotation.y+Math.PI-.18}:null}),h=>T.onResidentChange?.(h)),Ah=0,cp=new wn(new L(0,1,0),0);for(let h of Object.keys(P)){let m=A[h];m.updateWorldMatrix(!0,!0);let S=m.matrixWorld.clone().invert(),y=new Rn;m.traverse(w=>{w.isInstancedMesh&&(w.computeBoundingBox(),y.union(w.boundingBox.clone().applyMatrix4(S.clone().multiply(w.matrixWorld))))}),cr[h]=y,Ns[h]={legacy:y.clone()},lr[h]=k[h]?Object.keys(k[h])[0]:"default",vi[h]=h==="calendar"?"left-wall":h==="art"?"back-wall":"floor",ki[h]={x:m.position.x,y:m.position.y,z:m.position.z,rotation:m.rotation.y*180/Math.PI,style:"oak",model:lr[h],surface:vi[h]},zi[h]="oak"}function o0(h,m){if(h==="rug")return;let S=A[h],y=S.userData.contactShade;if(m!=="floor"){y&&(y.visible=!1);return}let w=cr[h];if(w.isEmpty())return;y||(y=new Dt($,ge),y.rotation.x=-Math.PI/2,y.renderOrder=2,S.add(y),S.userData.contactShade=y);let j=w.getCenter(be),N=w.getSize(Ie);y.visible=!0,y.position.set(j.x,.053,j.z),y.scale.set(N.x*1.33+.46,N.z*1.33+.46,1)}let hp=[];function xi(h,m,S,y,w=1){let j=new un({color:y,transparent:w<1,opacity:w,depthWrite:w===1});hp.push(j);let N=new Dt(Te,j);return N.position.set(...m),N.scale.set(...S),h.add(N),N}let up=De("",-.32,.94,.02,0,A.stool),dp=Array.from({length:7},(h,m)=>xi(up,[0,m*.1,0],[.08,.07,.07],"#f9eee0",.35)),ka=De("",0,1.8,0,0,A.garden);xi(ka,[0,0,0],[.07,.2,.07],"#6b533c");let l0=[-1,1].map(h=>{let m=De("",h*.04,0,0,0,ka);return xi(m,[h*.11,.045,0],[.22,.21,.045],"#e3b15e"),xi(m,[h*.08,-.09,0],[.15,.11,.045],"#e6d5a3"),xi(m,[h*.16,.08,.025],[.06,.07,.025],"#825f4e"),m}),Lr=De("",.86,-1.23,.41,0,Tt);xi(Lr,[0,0,0],[.3,.25,.23],"#8c9e9a"),xi(Lr,[.14,.13,0],[.19,.2,.2],"#cabca0"),xi(Lr,[.24,.11,0],[.12,.065,.1],"#cb9a4c"),xi(Lr,[.19,.17,.105],[.035,.035,.02],"#344a47"),xi(Lr,[-.18,-.01,0],[.18,.08,.14],"#607d78");for(let h of[-.07,.07])xi(Lr,[h,-.15,.01],[.045,.1,.05],"#b08b52");let pp=De("",0,1.4,0,0,A.garden),c0=Array.from({length:8},(h,m)=>xi(pp,[Math.sin(m*2.4)*.6,m%3*.24,Math.cos(m*2.4)*.6],[.06,.06,.06],"#e6f4ae")),il={steam:up,butterfly:ka,bird:Lr,fireflies:pp};Object.values(il).forEach(h=>{h.visible=!1});let h0={steam:"杯口升起一缕热气，慢慢散在小屋里。",butterfly:"一只小蝴蝶绕着绿植，轻轻停了一会儿。",bird:"窗沿落下一只小鸟，歪着脑袋看了看。",fireflies:"叶片间亮起几粒萤火，像藏起来的小星星。"},Wn=T.light||"day",dr=T.weather||"unknown",Os=!0,Fs=!0,rl=0,Bs=0,sl=0,gn="",Ch="",Ha=40+Math.random()*35;function Rh(){return!Jn||yt||gi}function u0(){return{condition:dr,light:Wn,motion:Os&&!Tn,events:Fs,paused:Rh(),weatherPaused:!Jn||yt||!Os||Tn,event:gn||null,eventElapsed:Bs,nextIn:Ha,elapsed:rl,precipitation:nr.getState().particles>0,courtyard:nr.getState(),fog:{near:oe.fog?.near,far:oe.fog?.far}}}function Ga(){Object.values(il).forEach(h=>{h.visible=!1}),gn="",Bs=0,sl=0,Ha=90+Math.random()*150,Nt=!0,T.onMoment?.(null)}function fp(h=!1){if(Hn||Rh()||gn||h&&!Fs)return!1;let m=!["rain","snow","storm","mist"].includes(dr),S=["steam"];Wn==="night"&&m&&S.push("fireflies"),Wn!=="night"&&m&&S.push("bird"),Wn!=="night"&&["clear","cloudy"].includes(dr)&&S.push("butterfly");let y=S.filter(w=>w!==Ch);return gn=(y.length?y:S)[Math.floor(Math.random()*(y.length||S.length))],Ch=gn,Bs=0,sl=12,il[gn].visible=!0,al(0),Nt=!0,zt(),T.onMoment?.({id:gn,caption:h0[gn]}),!0}function al(h){gn==="steam"&&dp.forEach((m,S)=>{let y=(S/dp.length+h*.2)%1;m.position.set(Math.sin(y*7+S)*.08,y*.72,Math.cos(y*6)*.025),m.material.opacity=Math.sin(y*Math.PI)*.46}),gn==="butterfly"&&(ka.position.set(Math.sin(h*.7)*.52,1.85+Math.sin(h*.9)*.18,Math.cos(h*.7)*.42),ka.rotation.y=-h*.7,l0.forEach((m,S)=>{m.rotation.y=(S?1:-1)*(.4+Math.sin(h*9)*.55)})),gn==="bird"&&(Lr.rotation.y=Math.sin(h*.6)*.25),gn==="fireflies"&&c0.forEach((m,S)=>{m.position.set(Math.sin(S*2.4+h*.3)*.65,S%3*.24+Math.sin(h*.6+S)*.1,Math.cos(S*2.4+h*.3)*.6)})}function ol(h,m=!1){let S=Rh();for(let[w,j]of Object.entries(il)){let N=w===gn&&!S;j.visible!==N&&(j.visible=N,Nt=!0)}if(!Jn||yt)return;let y=Math.min(h,Tn?.5:.1);gn&&!S?(sl-=y,sl<=0&&Ga()):!S&&Fs&&!Gt&&!Ot&&(Ha-=y,Ha<=0&&fp(!0)),!(!Os||Tn)&&(rl+=y,gn&&!S&&(Bs+=y),m&&(nr.tick(rl)&&(Nt=!0),gn&&!S&&(al(Bs),Nt=!0)))}function d0(h={}){let m=["clear","cloudy","rain","snow","storm","mist"].includes(h.condition)?h.condition:"unknown",S=Os!==(h.motion!==!1),y=Fs!==(h.events!==!1);Os=h.motion!==!1,Fs=h.events!==!1,m!==dr&&(dr=m,gn&&Ga(),Za(Wn,!0)),y&&!Fs&&gn&&Ga(),S&&(Os||al(0),Nt=!0,zt()),T.onAtmosphereChange?.()}function p0(){Ga(),Ch="",rl=0,Bs=0,Ha=40+Math.random()*35,dr="unknown",Za(Wn,!0)}let ts=h=>Math.round(h*100)/100;function si(){return{version:1,houseStyle:Ht?.target||ri,items:{...structuredClone(re),...Object.fromEntries(Object.keys(P).map(h=>[h,{x:ts(A[h].position.x),y:ts(A[h].position.y),z:ts(A[h].position.z),rotation:ts(et.radToDeg(A[h].rotation.y)),style:zi[h],model:lr[h],surface:vi[h],...ee.has(h)?{stored:!0}:{}}]))}}}function ll(h){return A[h].updateWorldMatrix(!0,!0),cr[h].clone().applyMatrix4(A[h].matrixWorld)}function f0(){return _i||(ee.has(Un)?"已收纳。位置与外观仍保留，功能可以从清单打开。":vi[Un]!=="floor"?"沿墙拖动；方向键左右移动、上下调高低。挂件会避开窗户和家具。":Un==="rug"?"地毯可铺在家具下。拖动摆放，空白处旋转视角。":"拖动摆放，重叠时保留上一个位置。方向键微调，R 旋转，Ctrl / ⌘ Z 撤销。")}function ns(){E.dataset.placementBlocked=String(hr),T.onEditorChange?.({editing:yt,houseStyle:ri,id:Un,label:P[Un],item:si().items[Un],canUndo:Ir.length>0,canRedo:Us.length>0,hint:f0(),blocked:hr})}function zs(h){JSON.stringify(h)!==JSON.stringify(si())&&(Ir.push(h),Ir.length>60&&Ir.shift(),Us=[]),ns()}function cl(h){if(typeof h!="string")return"classic";let m=M[h]||h;return Object.hasOwn(p,m)?m:"classic"}function Va(h){let m=cl(h);if(E.dataset.houseStyle=m,m===ri){Za(Wn,!0);return}m!=="classic"&&!Z[m]&&pi(m),ri=m;for(let w of[an,X,mt,dn,pn])w.visible=m==="classic";for(let[w,j]of Object.entries(Z))j.visible=w===m,j.userData.parts.forEach(N=>{N.visible=j.visible});let S=v[m],y=S?{[u.tealDark]:S.edge,[u.edge]:S.edge,[u.wood]:S.wood,[u.oak]:S.wood,"#c6cab9":S.floor[1]}:{};for(let w of[_t,Bt])w.traverse(j=>{!j.isInstancedMesh||j.material!==Le||(j.userData.baseColors.forEach((N,H)=>{j.setColorAt(H,Ce.set(y[N]||N))}),j.instanceColor.needsUpdate=!0)});if(oe.updateMatrixWorld(!0),ln="",Nt=!0,Se.shadowMap.needsUpdate=!0,ar&&Gn==="overview"&&!yt&&!gi&&!Ot&&Hi===null){let w=Xa();ve.position.fromArray(w.position),me.target.fromArray(w.target),ve.fov=w.fov,ve.updateProjectionMatrix()}Za(Wn,!0)}function Ph(h,m){let S=cl(h);if(S===ri&&!Ht){m?.();return}if(Tn||!Jn){Ht=null,fr(1),Va(S),m?.(),zt();return}let y=Ht?we:1;Ht={target:S,phase:"degrade",elapsed:0,degradeDuration:Math.max(.18,.44*y),growDuration:.62,startProgress:y,onCommitted:m},zt()}function m0(h){if(!Ht)return;Ht.elapsed+=Math.min(h,.06);let m=S=>S<.5?2*S*S:1-Math.pow(-2*S+2,2)/2;if(Ht.phase==="degrade"){let S=Math.min(1,Ht.elapsed/Ht.degradeDuration),y=et.lerp(Ht.startProgress,0,m(S));fr(y),S>=1&&(Va(Ht.target),Ht.onCommitted?.(),Ht.onCommitted=null,Ht.phase="grow",Ht.elapsed=0,fr(0))}else{let S=Math.min(1,Ht.elapsed/Ht.growDuration),y=1-Math.pow(1-S,3);fr(y),S>=1&&(Ht=null,fr(1),Se.shadowMap.needsUpdate=!0)}Nt=!0}function g0(h){if(!yt)return;let m=si(),S=cl(h);S===ri&&!Ht||Ph(S,()=>zs(m))}function mp(h,m){if(zi[h]===m)return;let S=!k[h]&&c.includes(m),y=d[m];S&&!z[h][m]&&($r(h,m),zn()),zi[h]=m;let w=m==="cream"?{[u.oak]:"#e6ddc6",[u.wood]:"#c8b696",[u.edge]:"#ab987d",[u.teal]:"#d5cdb5",[u.tealDark]:"#879287",[u.tealLight]:"#e8dcc5",[u.rose]:"#cfa796"}:m==="ink"?{[u.oak]:"#78654f",[u.wood]:"#675541",[u.edge]:"#3f464b",[u.teal]:"#3f546c",[u.tealDark]:"#293b50",[u.tealLight]:"#74899b",[u.rose]:"#bc794f"}:y?{[u.oak]:y.wood,[u.wood]:y.wood,[u.edge]:y.edge,[u.teal]:y.accent,[u.tealDark]:y.dark,[u.tealLight]:y.light,[u.rose]:y.rose,"#d8b68b":y.wood,"#c9a779":y.light,"#dc9b79":y.rose}:{};m==="oak"&&G.has(h)&&(w[u.teal]=G.get(h).accent);let j=["#6e9990","#82a89a","#a9c3ac","#c89669","#d4a87a","#bd895d","#e5d8b8","#dbcaab","#6b9890","#498985","#c97149"];A[h].traverse(N=>{!N.isInstancedMesh||N.userData.variant||(N.userData.baseColors.forEach((H,le)=>{let Re=m!=="oak"&&j.includes(H)?y?.fabric||(m==="cream"?"#e1d7c4":"#546c85"):H;N.setColorAt(le,Ce.set(w[H]||Re))}),N.instanceColor.needsUpdate=!0)});for(let[N,H]of Object.entries(z[h])){H.visible=N===m;for(let le of H.userData.doorPanels||[])le.visible=H.visible}for(let N of q[h]||[])N.visible=!S}function v0(h){let m=`${lr[h]}:${zi[h]}`;if(!Ns[h][m]){let S=he.map(N=>N.group.rotation.y);for(let N of he)N.group.rotation.y=0;let y=A[h];y.updateWorldMatrix(!0,!0);let w=y.matrixWorld.clone().invert(),j=new Rn;y.traverse(N=>{if(N.isInstancedMesh){for(let H=N;H!==y;H=H.parent)if(!H.visible)return;N.boundingBox||N.computeBoundingBox(),j.union(N.boundingBox.clone().applyMatrix4(w.clone().multiply(N.matrixWorld)))}}),Ns[h][m]=j,he.forEach((N,H)=>{N.group.rotation.y=S[H]})}cr[h]=Ns[h][m].clone()}function _0(h){return k[h]?.[lr[h]]?.surfaces||["floor"]}function pr(h,m={}){let S=A[h],y=ki[h],w=(fe,rt)=>typeof fe=="number"&&Number.isFinite(fe)?fe:rt,j=k[h]&&typeof m.model=="string"&&Object.hasOwn(k[h],m.model)?m.model:y.model;if(j!==lr[h]){(G.has(h)||["game","image","together"].includes(h))&&!J[h]?.[j]&&Fi(h,j);for(let[fe,rt]of Object.entries(J[h]||{}))rt.visible=fe===j;lr[h]=j,zi[h]=""}mp(h,typeof m.style=="string"&&Object.hasOwn(o,m.style)?m.style:"oak"),v0(h);let N=_0(h);vi[h]=N.includes(m.surface)?m.surface:N.includes(y.surface)?y.surface:N[0];let H=vi[h],le=H!=="floor";o0(h,H),S.rotation.y=le?H==="left-wall"?Math.PI/2:0:et.degToRad((w(m.rotation,y.rotation)%360+360)%360);let Re=cr[h].clone().applyMatrix4(new ct().makeRotationY(S.rotation.y));S.position.x=ts(et.clamp(w(m.x,y.x),a.minX-Re.min.x,a.maxX-Re.max.x)),S.position.z=ts(et.clamp(w(m.z,y.z),a.minZ-Re.min.z,a.maxZ-Re.max.z)),H==="back-wall"&&(S.position.z=a.minZ-Re.min.z),H==="left-wall"&&(S.position.x=a.minX-Re.min.x);let V=H==="left-wall"&&S.position.z+Re.max.z>a.lowWallStart?a.lowWallTop:a.wallTop;S.position.y=le?ts(et.clamp(w(m.y,y.y||2.8),.22-Re.min.y,V-Re.max.y)):0,S.updateWorldMatrix(!0,!0),Nt=!0,Se.shadowMap.needsUpdate=!0}function Ih(h){let m=A[h],S=cr[h],y=S.getCenter(new L),w=S.getSize(new L).multiplyScalar(.5),j=m.localToWorld(y),N=m.rotation.y;return{center:j,half:w,axes:[new L(Math.cos(N),0,-Math.sin(N)),new L(Math.sin(N),0,Math.cos(N))]}}function x0(h,m){let S=m.center.clone().sub(h.center);return Math.abs(S.y)>=h.half.y+m.half.y-.025?!1:[...h.axes,...m.axes].every(y=>{let w=j=>j.half.x*Math.abs(j.axes[0].dot(y))+j.half.z*Math.abs(j.axes[1].dot(y));return Math.abs(S.dot(y))<w(h)+w(m)-.025})}function Wa(h,m=Object.keys(P)){let S=ll(h),y=vi[h];if(S.min.x<a.minX-.015||S.max.x>a.maxX+.015||S.min.z<a.minZ-.015||S.max.z>a.maxZ+.015||S.min.y<-.1||S.max.y>a.wallTop+.015)return"超出房间边界";if(y==="left-wall"&&S.max.z>a.lowWallStart&&S.max.y>a.lowWallTop+.015)return"此处是矮墙，挂件需要降低或移向里侧";if(y==="back-wall"&&S.max.x>-5.55&&S.min.x<-1.55&&S.max.y>1.38&&S.min.y<4.55)return"这里是窗户，请移到窗边的实墙";if(h!=="rug"&&S.max.x>3.62&&S.max.z>.08&&S.min.z<2.65&&S.min.y<3.48)return"请给房门留出开合空间";if(h==="rug")return"";let w=Ih(h),j=m.find(N=>N!==h&&N!=="rug"&&A[N]?.visible&&x0(w,Ih(N)));return j?`与${P[j]}重叠`:""}function hl(h,m,S){if(pr(h,m),!Wa(h,S))return!0;let y=A[h].position.clone(),w=vi[h],j=[],N=w!=="floor";for(let H=-48;H<=48;H++)for(let le=N?-19:-40;le<=(N?19:40);le++)j.push([H,le]);j.sort((H,le)=>H[0]**2+H[1]**2-le[0]**2-le[1]**2);for(let[H,le]of j){let Re=w==="left-wall"?y.x:y.x+H*.25,V=w==="back-wall"?y.z:y.z+(N?-H:le)*.25;if(pr(h,{...m,x:Re,z:V,y:N?y.y+le*.25:0}),!Wa(h,S))return!0}return!1}function Lh(h,m,S=!1){let y=si().items[h];if(ee.has(h))return pr(h,m),!0;pr(h,m);let w=Wa(h);return hr=!1,_i="",w&&!(S&&hl(h,m))?(pr(h,y),hr=!0,_i=`${w}，已保留原位。可先移动家具再切换外观。`,!1):(w&&(_i="已放到附近的空位，可继续拖动微调。"),A[h].visible=!0,ne.delete(h),!0)}function ks(h){let m=h?.version===1&&h.items&&typeof h.items=="object"?h.items:ki;for(let y of Object.keys(re))delete re[y];for(let[y,w]of Object.entries(m))/^ext-[0-9a-f]{24}$/.test(y)&&!P[y]&&w&&typeof w=="object"&&(re[y]=structuredClone(w));Va(h?.version===1?h.houseStyle:"classic"),_i="",hr=!1,Oa=[];let S=[];for(let y of Object.keys(P)){A[y].visible=!0,ne.delete(y),ee.delete(y);let w=m[y]&&typeof m[y]=="object"?m[y]:ki[y];if(pr(y,w),w.stored===!0){ee.add(y),A[y].visible=!1;continue}if(Wa(y,S)&&(Oa.push(y),!hl(y,w,S)&&!hl(y,ki[y],S))){if(G.has(y)){pr(y,w),A[y].visible=!1,ne.add(y);continue}if(m!==ki){ks(null),_i="原布局没有足够空位，已恢复默认布置；浏览器中的原记录仍保留。",ns();return}}S.push(y)}Oa.length&&(_i=`已为${Oa.map(y=>P[y]).join("、")}避让重叠或门窗；保存后记住新位置。`),ns(),zt()}function Dh(h){if(h){for(let m of h.overlayDisposables||[])try{m.dispose?.()}catch{}h.overlayDisposables=[],h.beacons=[],h.traveler=null,h.arcCurve=null,h.overlay&&h.overlay.clear()}}function gp(h,m,S=.355){let y=et.degToRad(et.clamp(Number(h)||0,-90,90)),w=et.degToRad(et.clamp(Number(m)||0,-180,180));return new L(S*Math.cos(y)*Math.cos(w),S*Math.sin(y),S*Math.cos(y)*Math.sin(w))}function y0(){let h=new Date,m=Date.UTC(h.getUTCFullYear(),0,0),S=Math.floor((h.getTime()-m)/864e5),y=et.degToRad(-23.44*Math.cos(2*Math.PI*(S+10)/365)),w=h.getUTCHours()+h.getUTCMinutes()/60,j=et.degToRad((12-w)*15);return new L(Math.cos(y)*Math.cos(j),Math.sin(y),Math.cos(y)*Math.sin(j)).normalize()}function ul(h){let m=O.get(h);if(!m?.earthMesh||!m.voxelMeta?.length)return;let S=y0(),y=Wn==="night"?1:Wn==="dusk"?.72:.42,w=new We,j=new We,N=new We("#efb468"),H=new We("#f6d67a"),le=m.voxelMeta;for(let Re=0;Re<le.length;Re++){let V=le[Re],fe=V.nx*S.x+V.ny*S.y+V.nz*S.z;if(fe>.14)w.set(V.dayTint);else if(fe>=-.14){let rt=(fe+.14)/.28;w.set(V.nightTint).lerp(j.set(V.dayTint),rt).lerp(N,(1-Math.abs(rt*2-1))*.34)}else V.isCity?w.set(V.nightTint).lerp(H,.55+y*.42):w.set(V.nightTint);m.earthMesh.setColorAt(Re,w)}m.earthMesh.instanceColor&&(m.earthMesh.instanceColor.needsUpdate=!0),Nt=!0}function vp(h,m){let S=O.get(h);if(!S?.overlay)return;Dh(S);let y=S.overlay,w=Pe=>(S.overlayDisposables.push(Pe),Pe),j=Pe=>Pe&&Number.isFinite(Number(Pe.lat))&&Number.isFinite(Number(Pe.lon)),N=w(new Pn(.038,.062,.038)),H=w(new Pn(.056,.056,.056)),le=new L(0,1,0),Re=(Pe,Be,je,Mt,wt=.355)=>{let Vt=gp(Pe,Be,1).normalize(),vn=new cn;vn.userData={station:h,baseRadius:wt,dir:Vt};let Ci=new Dt(N,w(new un({color:je,toneMapped:!1})));Ci.position.y=.028,Ci.userData.station=h;let Gi=new Dt(H,w(new un({color:Mt,toneMapped:!1})));return Gi.position.y=.074,Gi.userData.station=h,vn.add(Ci,Gi),vn.position.copy(Vt).multiplyScalar(wt),vn.quaternion.setFromUnitVectors(le,Vt),y.add(vn),S.beacons.push(vn),vn.position.clone()},V=m?.primary;if(!j(V)){Re(35,118,"#d97a58","#f4ca64",.345),Nt=!0;return}let fe=Re(Number(V.lat),Number(V.lon),"#e06d53","#f4ca64"),rt=Array.isArray(m?.waypoints)?m.waypoints.slice(0,6).filter(j):[];if(rt.length){let Pe=w(new Pn(.028,.028,.028)),Be=w(new un({color:"#fff6df",toneMapped:!1}));for(let je of rt){let Mt=new Dt(Pe,Be);Mt.position.copy(gp(Number(je.lat),Number(je.lon),.362)),Mt.userData.station=h,y.add(Mt)}}let at=m?.companion_peer;if(m?.arc?.same_city||at?.co_present){let Pe=fe.clone().normalize(),Be=new L().crossVectors(Pe,Math.abs(Pe.y)<.9?le:new L(1,0,0)).normalize(),je=new L().crossVectors(Pe,Be).normalize(),Mt=Array.from({length:25},(Vt,vn)=>{let Ci=vn/24*Math.PI*2;return fe.clone().addScaledVector(Pe,.042).addScaledVector(Be,Math.cos(Ci)*.085).addScaledVector(je,Math.sin(Ci)*.085)}),wt=new cs(w(new Lt().setFromPoints(Mt)),w(new Sr({color:"#f6d67a",transparent:!0,opacity:.9,toneMapped:!1})));wt.userData.station=h,y.add(wt)}else if(j(at)){let Pe=Re(Number(at.lat),Number(at.lon),"#4f9d95","#a7e6dc"),Be=fe.distanceTo(Pe);if(Be>.03){let je=fe.clone().add(Pe).multiplyScalar(.5);je.lengthSq()<1e-4&&je.set(0,1,0),je.normalize().multiplyScalar(.355*(1.34+Math.min(.32,Be*.35)));let Mt=new ds(fe.clone().multiplyScalar(1.06),je,Pe.clone().multiplyScalar(1.06)),wt=new cs(w(new Lt().setFromPoints(Mt.getPoints(22))),w(new Sr({color:"#f4ca64",transparent:!0,opacity:.82,toneMapped:!1})));wt.userData.station=h;let Vt=new Dt(w(new Pn(.036,.036,.036)),w(new un({color:"#fff6df",toneMapped:!1})));Vt.position.copy(Mt.getPoint(0)),Vt.userData.station=h,y.add(wt,Vt),S.arcCurve=Mt,S.traveler=Vt}}Nt=!0}function M0(h,m){Hn||!h||!m&&!Y.get(h)||(Y.set(h,m?structuredClone(m):null),O.has(h)&&(vp(h,m||null),ul(h),zt()))}function _p(h){re[h]=si().items[h],Dh(O.get(h)),A[h].traverse(m=>{if(!m.isInstancedMesh)return;let S=Ye.indexOf(m);S>=0&&Ye.splice(S,1),He-=m.count,m.dispose()}),A[h].removeFromParent();for(let m of[A,P,C,k,z,J,zi,lr,vi,ki,cr,Ns])delete m[h];G.delete(h),O.delete(h),ne.delete(h),ee.delete(h)}function xp(h){if(Hn||!Array.isArray(h))return;if(yt){ue=structuredClone(h);return}let m=h.filter(y=>/^ext-[0-9a-f]{24}$/.test(y?.id)),S=new Set(m.map(y=>y.id));for(let y of G.keys())S.has(y)||_p(y);for(let y of m){let w=y.id,j=["pedestal","camera","telephone","chess","gallery","monitor","globe"].includes(y.model)?y.model:"pedestal",N={...y,model:j,accent:/^#[0-9a-f]{6}$/i.test(y.accent)?y.accent:u.teal},H=G.get(w);if(H&&H.model!==j&&_p(w),G.set(w,N),P[w]=String(N.label||"拓展家具"),C[w]={...C[w]||{},label:P[w],...N.richTooltip?{richTooltip:N.richTooltip}:{}},A[w]){if(H.accent!==N.accent){let fe=zi[w];zi[w]="",mp(w,fe)}continue}let le=j==="gallery"?i:["floor"];k[w]={[j]:{label:P[w],surfaces:le}},A[w]=De(w),z[w]={},Ns[w]={},lr[w]=j,zi[w]="",vi[w]=le[0];let Re=j==="globe"?{x:2.1,z:1.2}:{x:0,z:.5};ki[w]={x:Re.x,y:j==="gallery"?3.4:0,z:j==="gallery"?-4.2:Re.z,rotation:0,style:"oak",model:j,surface:le[0]},Fi(w,j);let V=re[w]||ki[w];V.stored===!0?(pr(w,V),A[w].visible=!1,ee.add(w)):hl(w,V,Object.keys(P).filter(fe=>fe!==w))||(pr(w,V),A[w].visible=!1,ne.add(w)),delete re[w]}P[Un]||(Un="lounge"),C[Gn]||(Gn="overview"),ln="",ur=null,Se.shadowMap.needsUpdate=!0,Nt=!0,E.dataset.voxelCount=String(He),ns(),zt()}function ja(h){let m=Ba[h];m&&(m.removeFromParent(),m.geometry.dispose(),m.material.map?.dispose(),m.material.dispose(),delete Ba[h])}function yp(h,m,S){ja(h),m.colorSpace=mn;let y=h==="photo",w=new Dt(new Xn(y?.47:.78,y?.69:.62),new un({map:m,side:Yn,fog:!1}));w.userData={station:y?"art":"desk",roomObject:structuredClone(S.ref),title:S.title},y?(w.position.set(0,0,.16),A.art.add(w)):(w.rotation.x=-Math.PI/2,w.rotation.z=-.12,w.position.set(.96,1.45,.27),A.desk.add(w)),Ba[h]=w,Nt=!0,zt()}function dl(h){let m=h?.ref;return m?[m.kind,m.id,m.revision,m.scope].join("\0"):""}function b0(h){if(!(Hn||!h)){if(Object.hasOwn(h,"work")&&dl(h.work)!==dl(za.work)&&(za.work=h.work,ja("work"),h.work)){let m=document.createElement("canvas");m.width=520,m.height=410;let S=m.getContext("2d");S.fillStyle="#fff4d8",S.fillRect(0,0,520,410),S.fillStyle="#3e514a",S.font="bold 30px sans-serif",S.fillText(String(h.work.title||"原稿").slice(0,14),32,62),S.font="24px sans-serif";let y=[...String(h.work.summary||"")];for(let w=0;w<5;w++)S.fillText(y.slice(w*17,w*17+17).join(""),32,125+w*46);yp("work",new ci(m),h.work)}if(Object.hasOwn(h,"photo")&&(dl(h.photo)!==dl(za.photo)||h.photo?.image!==za.photo?.image)){let m=++Ah;za.photo=h.photo,ja("photo");let S=h.photo;if(S&&/^data:image\/(jpeg|png);base64,/.test(S.image||"")){let y=new Image;y.onload=()=>{if(Hn||m!==Ah)return;let w=document.createElement("canvas");w.width=470,w.height=690;let j=w.getContext("2d"),N=Math.min(450/y.width,670/y.height);j.fillStyle="#fff4d8",j.fillRect(0,0,470,690),j.drawImage(y,(470-y.width*N)/2,(690-y.height*N)/2,y.width*N,y.height*N),yp("photo",new ci(w),S)},y.src=S.image}}Nt=!0,zt()}}function S0(h){if(!yt)return;let m=si(),S={...m.items[Un],...h};h.model&&h.model!==m.items[Un].model&&(delete S.surface,S.y=2.8),Lh(Un,S,!!(h.model||h.surface||h.style)),zs(m),zt()}function E0(h){if(!yt||!P[Un])return;let m=si(),S=Un;hr=!1,_i="",h?(ee.add(S),ne.delete(S),A[S].visible=!1):(ee.delete(S),Lh(S,m.items[S],!0)||(m.items[S].stored&&ee.add(S),A[S].visible=!1,_i="房间暂时没有合适空位，仍保留在收纳中。可先移动或收纳其他家具。")),ln="",Se.shadowMap.needsUpdate=!0,Nt=!0,zs(m),zt()}function Uh(h){!yt||!P[h]||(Un=h,ln="",_i="",hr=!1,ns(),zt())}function T0(h){if(Ja(),!h&&Ht){let m=Ht;Ht=null,fr(1),Va(m.target),m.onCommitted?.()}if(yt=!!h,Bi.visible=yt,Ir=[],Us=[],Gn="overview",ln="",rr(),qa("overview"),ns(),!yt&&ue){let m=ue;ue=null,xp(m)}ol(0),T.onAtmosphereChange?.(),zt()}function w0(h=!1){if(!yt)return;let m=h?Us:Ir,S=h?Ir:Us;m.length&&(S.push(si()),ks(m.pop()))}function Xa(){let h=Math.max(1,1.23/ve.aspect),m=["coastal","washitsu","cabin"].includes(ri),S=m?17.34:15.6,y=et.radToDeg(2*Math.atan(Math.tan(et.degToRad(S))*h));return{position:[11.6,14.7,20.43],target:[0,.72,m?1.86:.63],fov:y,framed:!0}}let Hi=null,Mp=.7;function fr(h){if(Hn)return;let m=et.clamp(Number(h)||0,0,1),S=Ht?m:Math.min(1,m/Mp);if(S>=1)Se.clippingPlanes=ye,Se.shadowMap.enabled||(Se.shadowMap.enabled=!0,Se.shadowMap.needsUpdate=!0);else{if(Ht){let y=ri==="loft"?.16:0;pe.constant=m<y?et.lerp(-10.5-.05,-1.05,m/y):et.lerp(-1.05,18.5,(m-y)/(1-y))}else pe.constant=S<.78?et.lerp(.06,5.05,S/.78):et.lerp(5.05,18.5,(S-.78)/(1-.78));Se.clippingPlanes=xe,Se.shadowMap.enabled&&(Se.shadowMap.enabled=!1)}we=m,Lp(),Nt=!0}function Nh(h){if(Hn)return;let m=et.clamp(Number(h)||0,0,1);gi&&Hs(),Hi=m<1?m:null,Gn="overview",ln="",Ot=null,Oh(),ar=!0;let S=pl(Xa()),y=we<1?.66:.38;ve.position.copy(S.t).lerp(S.p,y+(1-y)*m),me.target.copy(S.t),ve.fov=S.fov,ve.updateProjectionMatrix(),zt()}function bp(h){if(h==="overview")return yt?{position:[7.8,17,12.8],target:[0,0,0],fov:40}:Xa();let m=A[h];if(!m||!m.visible)return Xa();let S=cr[h]?.getCenter(new L)||new L(0,1.6,0),y=m.localToWorld(S),w=new L(h==="bed"?-2.55:2.7,3.4,7.2).applyAxisAngle(new L(0,1,0),m.rotation.y);return{position:Ya(y.clone().add(w)).toArray(),target:y.toArray(),fov:40,focusId:h}}function Sp(){return[...Ye,ft,...Object.values(Ba),...yt?[]:bn.meshes].filter(h=>{for(let m=h;m;m=m.parent)if(!m.visible)return!1;return!0})}function pl(h){let m=new L(...h.position),S=new L(...h.target);if(!h.framed&&ve.aspect<1.25&&m.sub(S).multiplyScalar(1+(1.25-ve.aspect)*.64).add(S),h.focusId){oe.updateMatrixWorld(!0);let y=Sp(),w=m.clone().sub(S),j=[[0,0],[-.5,0],[.5,0],[-.9,1],[.9,1],[0,4]],N=ll(h.focusId).getSize(new L).multiplyScalar(.37),H=[S,S.clone().add(new L(N.x,0,0)),S.clone().add(new L(-N.x,0,0)),S.clone().add(new L(0,0,N.z)),S.clone().add(new L(0,0,-N.z)),S.clone().add(new L(0,N.y,0))],le=-1;for(let[Re,V]of j){let fe=Ya(w.clone().applyAxisAngle(new L(0,1,0),Re).add(S));fe.y+=V;let rt=0;for(let at of H){Th.set(fe,at.clone().sub(fe).normalize()),Th.far=fe.distanceTo(at)+.1;let Pe=Th.intersectObjects(y,!1)[0];(!Pe||Pe.object.userData.station===h.focusId)&&rt++}if(rt>le&&(le=rt,m.copy(fe)),rt===H.length)break}}return{p:m,t:S,fov:h.fov||38}}function Oh(){ar||(me.enableDamping=!1,me.update(),me.enableDamping=!0),ve.up.set(0,1,0)}function Ep(h,m=1.45){let S=pl(h);if(Oh(),ar=!0,ln="",Tn||ve.position.distanceToSquared(S.p)<1e-5)ve.position.copy(S.p),me.target.copy(S.t),ve.fov=S.fov,ve.updateProjectionMatrix(),Ot=null;else{let y=ve.position.clone(),w=me.target.clone(),j=y.clone().lerp(S.p,.5),N=y.distanceTo(S.p);j.y+=Math.min(4,N*.26),j.x+=Math.min(2.8,N*.18),Ot={curve:new us([y,j,S.p]),start:w,end:S.t,fov:ve.fov,endFov:S.fov,duration:m,time:0}}zt()}function Hs(){gi=!1,Nt=!0,T.onTourChange?.(!1),T.onShotChange?.("自由观察"),T.onAtmosphereChange?.()}function qa(h,m={}){Hi=null,Hs(),ln="",Gn=C[h]?h:"overview",T.onFocusChange?.(Gn);let S=typeof m?.duration=="number"&&Number.isFinite(m.duration)&&m.duration>=0?m.duration:1.45;Ep(bp(Gn),S)}function Tp(h){if(h==="resident"&&!yt){bn.greet(ve.position),T.onResidentSelect?.();return}if(h==="entrance"){Bp();return}if(yt){Uh(h);return}C[h]&&(qa(h),T.onSelect?.(h==="art"?"album":h))}function Ya(h){h.x=Math.max(-5.25,h.x),h.z=Math.max(-3.85,h.z),h.y=Math.max(1.35,h.y);for(let m of Object.keys(P).filter(S=>S!=="rug"&&A[S].visible)){let S=ll(m).expandByScalar(.3);h.x>S.min.x&&h.x<S.max.x&&h.z>S.min.z&&h.z<S.max.z&&(h.y=Math.max(h.y,S.max.y+.3))}return h}function Fh(){Ua=(Ua+1)%x.length;let h=x[Ua],m=A[h.anchor],S=new L(...h.target);m&&m.localToWorld(S);let y=h.points.map(N=>{let H=new L(...N);return m&&m.localToWorld(H),Ya(H)});Oh(),ar=!0;let w=ve.position.clone(),j=w.clone().lerp(y[0],.5);j.y=Math.max(w.y,y[0].y)+1,Ot={curve:new us([w,j,...y],!1,"centripetal"),start:me.target.clone(),end:S,fov:ve.fov,fovs:[ve.fov,ve.fov,...h.fovs],endFov:h.fovs.at(-1),duration:h.seconds,time:0,bank:h.bank,cinematic:!0},T.onShotChange?.(h.label),ol(0),T.onAtmosphereChange?.()}function A0(){return gi?(Hs(),Ot=null,!1):yt?!1:Tn?(T.onShotChange?.("已开启减少动态效果 · 可手动选择家具"),!1):(gi=!0,ln="",Gn="overview",Ua=-1,T.onTourChange?.(!0),T.onFocusChange?.("overview"),Fh(),!0)}function C0(h,m,S,y,w,j){let H=Math.max(1,w),le=Math.max(1,j),Re=Math.min(S,Math.max(120,H-10*2)),V=Math.min(y,Math.max(28,le-10*2)),fe=h+14,rt=m-V-12;return(fe+Re>H-10||rt<58&&fe+Re>H-148)&&(fe=h-Re-14),rt<10&&(rt=m+18),fe<248&&rt+V>le-54&&(rt=Math.min(rt,le-54-V-6)),{left:Math.round(et.clamp(fe,10,Math.max(10,H-Re-10))),top:Math.round(et.clamp(rt,10,Math.max(10,le-V-10)))}}function Bh(){if(gi||Gt||Ot){rr();return}let h=ln||(ir?mi:""),m=h==="resident"?{label:bn.getState().label+" · 查看角色"}:h==="entrance"?{label:or?"关上房门":"打开房门"}:yt&&P[h]?{label:P[h]}:C[h];if(!m){if(mi&&!yt){ip();return}rr();return}Ko();let S=!yt&&!ur?.title&&m.richTooltip&&typeof m.richTooltip=="object"?m.richTooltip:null,y=!!(S&&S.connected&&S.actionLabel);y?(mi=h,Xt.classList.add("is-interactive")):(mi="",ir=!1,Xt.classList.remove("is-interactive")),Xt.hidden=!1,Xt.classList.toggle("is-rich-globe",!!S);let w=S?JSON.stringify([h,S.title,S.line1,S.line2,S.weatherText,S.actionLabel,S.connected]):`p:${h}:${!yt&&ur?.title?ur.title:m.label}`;if(w!==Mh)if(Mh=w,S){let j=(H,le,Re)=>{let V=document.createElement(H);return le&&(V.className=le),Re&&(V.textContent=String(Re)),V};Xt.replaceChildren();let N=j("div","globe-tip-head");if(S.connected){let H=j("span","globe-tip-dot");H.setAttribute("aria-hidden","true"),N.appendChild(H)}if(N.appendChild(j("strong","",S.title||m.label||"")),Xt.appendChild(N),S.line1&&Xt.appendChild(j("div","globe-tip-line",S.line1)),y){let H=j("div","globe-tip-foot");S.weatherText&&H.appendChild(j("span","globe-tip-weather",S.weatherText));let le=j("button","globe-tip-action",`${S.actionLabel} ↗`);le.type="button",le.setAttribute("data-globe-tip-action","1"),H.appendChild(le),Xt.appendChild(H)}else S.line2&&Xt.appendChild(j("div","globe-tip-meta",S.line2))}else Xt.textContent=!yt&&ur?.title?ur.title:m.label;if(!ir){let j=Xt.offsetWidth||(S?236:138),N=Xt.offsetHeight||(S?74:34),H=C0(nl.x,nl.y,j,N,Ls,Na);Xt.style.left=`${H.left}px`,Xt.style.top=`${H.top}px`}}function Gs(){Hn||!Ls||Cr||document.hidden||!Jn&&!sr||(clearTimeout(Qo),Cr=requestAnimationFrame(Ap))}function zt(){Nt=!0,Gs()}function wp(){if($o=!ar&&me.enabled&&me.update(),!$o&&!Nt)return;if(Rr){if(ke.clientWaitSync(Rr,0,0)===ke.TIMEOUT_EXPIRED){Nt=!0;return}ke.deleteSync(Rr),Rr=null}bh&&(Se.setSize(Ls,Na,!1),bh=!1),Nt=!1;let h=yt?Un:ln,m=A[h];ii.visible=!!m?.visible&&!gi&&!Ot&&(yt||!Gt),ii.material.opacity=yt?.85:.32,ii.material.color.set(hr&&yt?"#ca6859":"#dfb55d"),m&&ii.box.copy(cr[h]?ll(h):new Rn().setFromObject(m)).expandByScalar(.035),ar&&ve.lookAt(me.target);let S=ve.position.distanceTo(me.target);oe.fog&&(oe.fog.near=Math.max(.1,S+Cp),oe.fog.far=oe.fog.near+Rp);try{nr.captureWater(Se,ve,on.shadow.intensity),Fe?Fe.render(oe,S,yt,ri):Se.render(oe,ve)}catch(y){console.warn("小屋绘制失败",y),sr=!1,ml(!1),T.onError?.("小屋绘制失败，请重试加载");return}Rr=ke.fenceSync(ke.SYNC_GPU_COMMANDS_COMPLETE,0),sr=Jn&&Hi!==null,Bh()}function Ap(h){if(Hn||document.hidden||!Jn){Cr=0,!Hn&&!document.hidden&&sr&&(wp(),Nt&&Gs());return}let m=Ot||Ht||Gt||$o||Hi!==null||Math.abs(Pr-Number(or))>.001||Math.abs(Ds-+(Gn==="wardrobe"))>.001,S=h>=Da-.5;if(!m&&!Nt&&!S){Cr=requestAnimationFrame(Ap);return}if(S){let N=41.666666666666664;Da=(h-Da>=N?h:Da)+N}let y=Math.max(0,(h-Sh)/1e3);if(Sh=h,Ot){Nt=!0,Ot.time+=y;let N=Math.min(1,Ot.time/Ot.duration),H=Ot.cinematic?N:et.clamp(N*N*N*(N*(N*6-15)+10),0,1);if(ve.position.copy(Ot.curve.getPointAt(H)),Ot.cinematic&&Ya(ve.position),me.target.lerpVectors(Ot.start,Ot.end,Ot.cinematic?Math.min(1,N*2.6)**.7:H),Ot.fovs){let le=N*(Ot.fovs.length-1),Re=Math.min(Ot.fovs.length-2,Math.floor(le));ve.fov=et.lerp(Ot.fovs[Re],Ot.fovs[Re+1],le-Re)}else ve.fov=et.lerp(Ot.fov,Ot.endFov,H);ve.up.set(Math.sin(Math.PI*N)*(Ot.bank||0),1,0).normalize(),ve.updateProjectionMatrix(),N>=1&&(Ot=null,gi&&Fh())}let w=Ds;Ds=Tn?Gn==="wardrobe"?1:0:et.damp(Ds,Gn==="wardrobe"?1:0,5,y),Math.abs(w-Ds)>1e-4&&(Nt=!0,Se.shadowMap.needsUpdate=!0);for(let N of he)N.group.rotation.y=N.side*Ds*1.65;let j=Pr;if(Pr=Tn?Number(or):et.damp(Pr,Number(or),4.5,y),jt.rotation.y=Pr===0?0:-Pr*Math.PI*.55,Math.abs(j-Pr)>1e-4&&(Nt=!0,Se.shadowMap.needsUpdate=!0),m0(y),ol(y,S),wh+=y,bn.tick(y,{paused:yt,reduced:Tn,viewer:ve.position})&&(Nt=!0,wh>=.16&&(Se.shadowMap.needsUpdate=!0,wh=0)),!yt&&O.size){if(ie+=y,ce+=y,ce>=60){ce=0;for(let N of O.keys())ul(N)}if(!Tn){let N=!1;for(let[H,le]of O){if(!A[H]?.visible||!le.spinner?.parent?.visible)continue;let Re=ln===H;if(le.spinSpeed=et.damp(le.spinSpeed,Re?.105:.38,6,y),le.hoverLift=et.damp(le.hoverLift,Re?.028:0,8,y),le.spinner.rotation.y=(le.spinner.rotation.y+y*le.spinSpeed)%(Math.PI*2),le.spinner.position.y=le.hoverLift,le.traveler&&le.arcCurve){let V=ie*.22%1;le.traveler.position.copy(le.arcCurve.getPoint(V))}if(le.beacons.length){let V=Math.sin(ie*2.6)*.009;for(let fe of le.beacons)fe.position.copy(fe.userData.dir).multiplyScalar(fe.userData.baseRadius+V)}N=!0}N&&(Nt=!0)}}wp(),Cr=0,!(!Jn||Hn)&&((Tn||yt)&&!m&&!$o&&!Nt?Qo=setTimeout(Gs,250):Gs())}function fl(){if(Hn||!Jn&&!sr)return;let h=Math.max(1,E.clientWidth),m=Math.max(1,E.clientHeight);if(!(h===Ls&&m===Na)){if(Ls=h,Na=m,bh=!0,ve.aspect=Ls/Na,ve.updateProjectionMatrix(),Hi!==null){Nh(Hi);return}if(!gi){let S=pl(bp(Gn));ve.position.copy(S.p),me.target.copy(S.t),ve.up.set(0,1,0),ve.fov=S.fov,ve.updateProjectionMatrix(),ar=!0,Ot=null}zt()}}function ml(h){let m=!!h&&!document.hidden;if(!Hn){if(m===Jn){!Jn&&sr&&Gs();return}Jn=m,Jn?(fl(),Sh=performance.now(),Da=0,zt()):(Ja(),rr(),clearTimeout(Qo),cancelAnimationFrame(Cr),Cr=0,sr&&Gs()),ol(0),T.onAtmosphereChange?.()}}let Cp=0,Rp=24,Pp={clear:{hemi:1,sun:1,fog:1,tint:"#ffffff",mix:0,lamp:0},cloudy:{hemi:1.1,sun:.54,fog:.7,tint:"#c2d8f0",mix:.3,lamp:.1},rain:{hemi:.9,sun:.32,fog:.48,tint:"#92abc8",mix:.45,lamp:.4},storm:{hemi:.66,sun:.16,fog:.38,tint:"#6577a4",mix:.55,lamp:.6},snow:{hemi:1.06,sun:.61,fog:.6,tint:"#d3e6fa",mix:.47,lamp:.24},mist:{hemi:1.05,sun:.4,fog:.29,tint:"#c0d9db",mix:.55,lamp:.28}},Ip=0,gl=0;function Lp(){let h=Ht?1:we,m=et.smoothstep(h,Mp,1),S=et.smoothstep(h,.24,.91);on.shadow.intensity=m,on.intensity=Ip*(.56+.44*m);let y=gl*(.42+.58*S),w=y*_[ri].lampBoost;Cs.intensity=8.6*w,La.intensity=6.4*w,St.intensity=8*w,wi.intensity=8.45*w,Ne.emissiveIntensity=.23+y*2.65;for(let j of W)j.material.opacity=y*.88,j.visible=gl>.12}function Za(h,m=!1){let S=["night","dusk","dawn"].includes(h)?h:"day";if(!m&&S===Wn&&oe.background)return;S!==Wn&&gn&&Ga(),Wn=S;let y=S==="night",w=S==="dusk",j=S==="dawn",N=_[ri],H=Pp[dr]||Pp.clear,le=new We(H.tint),Re=new We(N.sky[S]);Re.lerp(new We(y?"#1e2351":w?"#ea8475":j?"#f8beb1":"#99dbeb"),.46),Re.lerp(le,H.mix*(y?.08:w?.47:.9)),oe.background=Re,oe.fog=new fo(Re),Cp=(N.fog[0]-24)*.55-4*(1-H.fog),Rp=(N.fog[1]-N.fog[0])*.63*H.fog+5,Se.toneMappingExposure=N.exposure*(y?.96:.91),Tr.intensity=(y?1.32:w?1.67:j?1.82:2.04)*N.hemiScale*H.hemi,Tr.color.set(N.hemiSky[S]).lerp(new We(y?"#7086e8":"#cadbff"),y?.83:.42),Tr.groundColor.set(N.hemiGround[S]),Ip=(y?1.22:w?5.3:j?4.6:5.25)*N.sunScale*H.sun,on.position.set(...j?[14,10,-11]:w?[-12,8,-14]:y?[12,17,-9]:[-10,16,-14]),on.color.set(N.sunColor[S]).lerp(le,H.mix),y&&on.color.set("#889aff"),As.intensity=(y?.93:w?1.19:1.54)*H.hemi,As.color.set(N.fillTint).lerp(new We(y?"#c1b5f9":w?"#ff9762":"#ffe1c7"),.8),Qr.intensity=(y?.46:.62)*H.hemi,Qr.color.set(N.rimTint),gl=Math.max(H.lamp,y?1:w?.76:j?.42:.08),Lp(),Je.color.set(gl>.35?"#fff2bb":"#ffdb8b"),ge.opacity=Fe?.61:.47,kn.opacity=Dn.opacity=.92,pt.opacity=y?.08:.13,nr.setEnvironment(ri,dr,Wn);for(let V of O.keys())ul(V);E.dataset.weather=dr,E.dataset.light=Wn,Se.shadowMap.needsUpdate=!0,zt()}function Vs(h){let m=Se.domElement.getBoundingClientRect();tl.set((h.clientX-m.left)/m.width*2-1,-(h.clientY-m.top)/m.height*2+1),Fa.setFromCamera(tl,ve),oe.updateMatrixWorld(!0);let S=Fa.intersectObjects(Sp(),!1)[0]?.object?.userData;ur=!yt&&S?.roomObject?{ref:S.roomObject,title:S.title}:null;let y=S?.station||"";return C[y]||y==="entrance"||!yt&&y==="resident"||yt&&P[y]?y:""}function Dp(h,m){Vs(h);let S=vi[m],y=A[m],w=S==="back-wall"?new wn(new L(0,0,1),-y.position.z):S==="left-wall"?new wn(new L(1,0,0),-y.position.x):cp;return Fa.ray.intersectPlane(w,new L)}function R0(h){let m=Se.domElement.getBoundingClientRect();tl.set((h.clientX-m.left)/m.width*2-1,-(h.clientY-m.top)/m.height*2+1),Fa.setFromCamera(tl,ve);let S=Fa.ray.intersectPlane(cp,new L);return S?{x:S.x,z:S.z}:null}function P0(h){Gt!==h||h.moved||!bn.canPickUp()||(h.residentHeld=bn.pickUp(),h.residentHeld&&(me.enabled=!1,Se.domElement.style.cursor="grabbing",Se.domElement.hasPointerCapture(h.id)||Se.domElement.setPointerCapture(h.id),zt()))}function Up(h){if(h.button!==0)return;if(yt){let y=Vs(h),w=P[y]?Dp(h,y):null;P[y]&&w&&(h.stopImmediatePropagation(),h.preventDefault(),Ot=null,Uh(y),me.enabled=!1,Vn={id:y,before:si(),offset:A[y].position.clone().sub(w),pointerId:h.pointerId},Se.domElement.setPointerCapture(h.pointerId))}let m=yt?"":Vs(h),S=Gt={x:h.clientX,y:h.clientY,id:h.pointerId,moved:!1,residentPress:m==="resident"&&bn.canPickUp(),residentHeld:!1,pickupTimer:null};S.residentPress&&(Se.domElement.style.cursor="grab",S.pickupTimer=setTimeout(()=>P0(S),440)),ln="",rr(),zt()}function Np(h){if(Gt&&Math.hypot(h.clientX-Gt.x,h.clientY-Gt.y)>7&&(Gt.moved=!0,!Gt.residentHeld&&Gt.pickupTimer&&(clearTimeout(Gt.pickupTimer),Gt.pickupTimer=null)),Gt?.residentHeld&&h.pointerId===Gt.id){let m=R0(h);m&&bn.moveHeld(m),zt();return}if(Vn&&h.pointerId===Vn.pointerId){let m=Dp(h,Vn.id);m&&Gt?.moved&&(m.add(Vn.offset),Lh(Vn.id,{...si().items[Vn.id],x:Math.round(m.x*4)/4,y:Math.round(m.y*4)/4,z:Math.round(m.z*4)/4}),ns(),zt());return}if(!Gt&&h.pointerType!=="touch"){let m=Se.domElement.getBoundingClientRect();nl.x=h.clientX-m.left,nl.y=h.clientY-m.top;let S=Vs(h);ln!==S&&zt(),ln=S,Se.domElement.style.cursor=ln?"pointer":"grab",Bh()}}function Op(h){if(Vn&&h.pointerId===Vn.pointerId){let m=Vn.before;Vn=null,Gt=null,me.enabled=!0,Se.domElement.hasPointerCapture(h.pointerId)&&Se.domElement.releasePointerCapture(h.pointerId),zs(m),zt();return}if(Gt?.residentPress&&Gt.id===h.pointerId){let m=Gt;if(m.pickupTimer&&clearTimeout(m.pickupTimer),Gt=null,m.residentHeld){bn.putDown(ve.position),setTimeout(()=>{me.enabled=!yt,zt()},0),zt();return}!m.moved&&Vs(h)==="resident"&&Tp("resident");return}if(Gt&&Gt.id===h.pointerId&&!Gt.moved){let m=Vs(h);!yt&&ur?T.onObjectSelect?.(structuredClone(ur.ref)):m&&Tp(m)}Gt=null}function Ja(){if(Vn){let{before:h,pointerId:m}=Vn;Vn=null,me.enabled=!0,ks(h),Se.domElement.hasPointerCapture(m)&&Se.domElement.releasePointerCapture(m)}Gt=null}function vl(h){if(!(Vn&&h.type==="pointerleave")){if(Gt?.residentPress){let m=Gt;m.pickupTimer&&clearTimeout(m.pickupTimer),Gt=null,m.residentHeld&&(bn.putDown(ve.position),setTimeout(()=>{me.enabled=!yt,zt()},0))}Ja(),ln="",zt(),Bh()}}function Fp(){Hs(),Ot=null,ar=!1,ve.up.set(0,1,0),ln="",rr(),zt()}function Bp(h,m=!0){let S=typeof h=="boolean"?h:!or;return S===or?or:(or=S,E.dataset.doorOpen=String(S),Nt=!0,Tn&&(Pr=Number(S),jt.rotation.y=S?-Math.PI*.55:0,Se.shadowMap.needsUpdate=!0,zt()),m&&T.onDoorChange?.(S),S)}function zh(h){if(Tn=el||h.matches,Tn){if(Hs(),Ot=null,Ht){let m=Ht;Ht=null,fr(1),Va(m.target),m.onCommitted?.()}qa(Gn),al(0)}Nt=!0,zt(),T.onAtmosphereChange?.()}function zp(h){h.preventDefault(),Rr=null,sr=!1,ml(!1),T.onError?.("显卡连接中断，请重试加载小屋")}let yi=Se.domElement;yi.addEventListener("pointerdown",Up,!0),yi.addEventListener("pointermove",Np),yi.addEventListener("pointerup",Op),yi.addEventListener("pointercancel",vl),yi.addEventListener("pointerleave",vl),yi.addEventListener("webglcontextlost",zp),me.addEventListener("start",Fp),Eh?.addEventListener?.("change",zh);let kp=new ResizeObserver(fl);kp.observe(E);let Hp=pl(Xa());return ve.position.copy(Hp.p),me.target.copy(Hp.t),ks(T.layout),fl(),T.onTourChange?.(!1),T.onShotChange?.("自由观察"),E.dataset.doorOpen="false",{setTheme(h){let m=cl(h);if(yt){let S=si();Ph(m,()=>zs(S))}else Ph(m)},focus:qa,resize:fl,setActive:ml,setLight:Za,toggleTour:A0,setEntranceProgress:Nh,setConstructionProgress:fr,setStationLabels(h){for(let[m,S]of Object.entries(h||{}))if(P[m]){if(typeof S=="string")C[m]={...C[m],label:S,richTooltip:null};else if(S&&typeof S=="object"){let y=typeof S.label=="string"&&S.label?S.label:C[m]?.label||P[m];C[m]={...C[m],label:y,richTooltip:S.richTooltip||null}}}Nt=!0,zt()},setGlobeTelemetry:M0,setReducedMotion(h){el!==!!h&&(el=!!h,zh({matches:!!Eh?.matches}))},setAtmosphere:d0,getAmbientState:u0,resetAtmosphere:p0,encounter:fp,nextShot(){return yt||Tn?!1:(gi=!0,Gn="overview",ln="",T.onTourChange?.(!0),Fh(),!0)},getLayout:si,setEditing:T0,selectFurniture:Uh,updateFurniture:S0,setFurnitureStored:E0,updateHouseStyle:g0,undoEdit:w0,toggleDoor:Bp,setFurnitureCatalog:xp,setRoomTraces:b0,setResident(h){bn.setContext(h);for(let m of bn.meshes)m.material.fog=!1;bn.tick(0,{paused:yt,reduced:Tn}),Nt=!0,Se.shadowMap.needsUpdate=!0,zt()},getResidentState(){return bn.getState()},focusResident(){if(yt||!bn.getState().visible)return;let h=bn.getState(),{x:m,z:S}=h.position,y=h.appearance?.height||1,w=h.phase==="seated"?h.facing-1.05:h.facing+.6,j=h.phase==="seated"?2.25:3,N=Ya(new L(m+Math.sin(w)*j,2.2*y,S+Math.cos(w)*j));Hs(),Ep({position:N.toArray(),target:[m,1.35*y,S],fov:42}),bn.greet(N)},getCatalog(){return{furniture:{...P},styles:{...o},surfaces:{...n},objectModels:structuredClone(k),houseStyles:Object.fromEntries(Object.entries(p).map(([h,m])=>[h,{...m}])),styleDetails:Object.fromEntries(Object.entries(l).map(([h,m])=>[h,{note:m.note,models:Object.fromEntries(Object.keys(P).map((S,y)=>[S,m.models[y]]))}]))}},setLayout(h){Ja(),Ht=null,Ir=[],Us=[],Hi===null&&fr(1),Jn||(sr=!0),ks(h),Hi!==null&&Nh(Hi)},restoreDefaults(){if(!yt)return;let h=si();ks({version:1,items:ki}),zs(h)},reset(){Ja(),qa("overview")},getState(){return{editing:yt,editId:Un,houseStyle:ri,placementBlocked:hr,placementMessage:_i,storedFurniture:[...ee,...ne],roomTraces:Object.fromEntries(Object.entries(Ba).map(([h,m])=>[h,structuredClone(m.userData.roomObject)])),layoutRepairs:[...Oa],placementIssues:Object.fromEntries(Object.keys(P).filter(h=>A[h].visible).map(h=>[h,Wa(h)]).filter(([,h])=>h)),doorOpen:or,doorAngle:jt.rotation.y,tourRunning:gi,shotIndex:Ua,moving:!!Ot,constructionProgress:we,camera:{position:ve.position.toArray(),target:me.target.toArray(),fov:ve.fov,up:ve.up.toArray()}}},dispose(){if(!Hn){ml(!1),Hn=!0,kp.disconnect(),Eh?.removeEventListener?.("change",zh),cancelAnimationFrame(Cr),clearTimeout(Qo),Rr&&ke.deleteSync(Rr),Ah++,ja("photo"),ja("work"),bn.dispose(),nr.dispose(),me.removeEventListener("start",Fp),me.dispose(),yi.removeEventListener("pointerdown",Up,!0),yi.removeEventListener("pointermove",Np),yi.removeEventListener("pointerup",Op),yi.removeEventListener("pointercancel",vl),yi.removeEventListener("pointerleave",vl),yi.removeEventListener("webglcontextlost",zp),rr(),Xt.removeEventListener("pointerenter",rp),Xt.removeEventListener("pointermove",sp),Xt.removeEventListener("pointerleave",ap),Xt.removeEventListener("pointerdown",op),Xt.removeEventListener("click",lp),Ye.forEach(h=>h.dispose()),Te.dispose(),Le.dispose(),W.forEach(h=>{h.geometry.dispose(),h.material.dispose()}),te.dispose(),Je.dispose(),Ne.dispose(),on.shadow.dispose();for(let h of O.values())Dh(h);O.clear(),Y.clear(),hp.forEach(h=>h.dispose()),$.dispose(),ge.dispose(),Me.dispose(),Zn.dispose(),kn.dispose(),Dn.dispose(),wr.dispose(),Ps.dispose(),rn.dispose(),pt.dispose(),ii.geometry.dispose(),ii.material.dispose(),Bi.geometry.dispose(),Bi.material.dispose(),Fe?.dispose(),Se.dispose(),ke.isContextLost()||Se.forceContextLoss(),E.replaceChildren(),r.delete(E)}}}}return{mount(E,T={}){if(r.has(E))return r.get(E);let C=g(E,T);return r.set(E,C),C}}})();})();
/**
 * @license
 * Copyright 2010-2026 Three.js Authors
 * SPDX-License-Identifier: MIT
 */
