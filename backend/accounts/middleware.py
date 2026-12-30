class NoStoreMiddleware:
    """Tells browsers not to keep a copy of anything from the API. Computers and phones are often shared."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
