from rest_framework.metadata import SimpleMetadata


class Metadata(SimpleMetadata):
    """OPTIONS also says whether this person may delete records here, so that the website only offers what works."""

    def determine_metadata(self, request, view):
        found = super().determine_metadata(request, view)
        model = getattr(getattr(view, "queryset", None), "model", None)
        if model:
            right = f"{model._meta.app_label}.delete_{model._meta.model_name}"
            found["can_delete"] = hasattr(view, "destroy") and request.user.has_perm(right)
        return found
