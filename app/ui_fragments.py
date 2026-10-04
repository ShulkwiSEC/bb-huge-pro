"""Small session-authenticated HTML updates for existing portal views."""
import hashlib

from flask import abort, g, jsonify, render_template, request


def requested_fragment(allowed):
    name = request.headers.get('X-BB-Fragment')
    if name and name not in allowed:
        abort(400, description='Unknown page fragment')
    return name


def fragment_response(template, *, metadata=None, **context):
    g.ui_fragment = True
    html = render_template(template, **context)
    response = jsonify({'html': html, **(metadata or {})})
    response.set_etag(hashlib.sha256(response.get_data()).hexdigest())
    response.cache_control.private = True
    response.cache_control.no_store = True
    response.vary.add('X-BB-Fragment')
    return response.make_conditional(request)
