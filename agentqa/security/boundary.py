"""Local dashboard request boundary and consistent response hardening."""
import re
from fastapi.responses import JSONResponse

HEADERS={
 "Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'",
 "X-Content-Type-Options":"nosniff",
 "X-Frame-Options":"DENY",
 "Cache-Control":"no-store",
 "Referrer-Policy":"no-referrer",
 "Cross-Origin-Resource-Policy":"same-origin",
 "Permissions-Policy":"camera=(), microphone=(), geolocation=()",
}
HOST=re.compile(r"^(?:localhost|127\.0\.0\.1|\[::1\])(?::([0-9]{1,5}))?$",re.I)

def harden(response):
    for k,v in HEADERS.items():response.headers[k]=v
    return response

def deny(message,code=403):
    return harden(JSONResponse({"detail":message},status_code=code))

def boundary(request):
    hosts=request.headers.getlist("host")
    match=HOST.fullmatch(hosts[0]) if len(hosts)==1 else None
    if not match or (match.group(1) and not 1<=int(match.group(1))<=65535):
        return deny("Loopback only")
    if request.method in ("GET","HEAD"):return None
    if request.method!="POST":return deny("Local mutation method not permitted",405)
    origins=request.headers.getlist("origin")
    fetch=request.headers.getlist("sec-fetch-site")
    auth=request.headers.getlist("x-agentqa-local")
    origin=f"{request.url.scheme}://{hosts[0]}"
    if auth!=["1"] or (origins and origins!=[origin]) or (fetch and fetch not in (["same-origin"],["none"])):
        return deny("Local same-origin request required")
    media=request.headers.getlist("content-type")
    # No-body requests cannot satisfy any mutation schema. Let the router
    # return its established 405 for read-only routes and 422 for absent
    # required bodies. Any supplied body still requires JSON.
    supplied=bool(media or request.headers.get("content-length","0")!="0" or request.headers.get("transfer-encoding"))
    if supplied and (len(media)!=1 or media[0].split(";",1)[0].strip().lower()!="application/json"):
        return deny("JSON request required",415)
    return None
