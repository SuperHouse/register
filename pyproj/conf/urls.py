"""
URL configuration.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic.base import RedirectView

from api.app import api
from authuser import api as authuser_api  # noqa: F401 — registers authuser endpoints on the shared router
from device import api as device_api  # noqa: F401 — registers device endpoints on the shared router
from crm.views import api as crm_api  # noqa: F401 — registers crm endpoints on the shared router
from reflow import api as reflow_api  # noqa: F401 — registers reflow endpoints on the shared router
from testing import api as testing_api  # noqa: F401 — registers testing endpoints on the shared router
from crm import views as crm_views
from conf.media import serve_media
from device import views as device_views

urlpatterns = [
    path('', device_views.dashboard, name='home'),
    path('dashboard/', device_views.dashboard, name='dashboard'),

    path('design/', device_views.design_list, name='design_list'),
    path('design/toggle-org/', device_views.design_org_toggle_collapse, name='design_org_toggle_collapse'),
    path('design/add/', device_views.design_add, name='design_add'),
    path('design/<int:design_id>/', device_views.design_detail, name='design_detail'),
    path('design/<int:design_id>/add-asset/', device_views.design_asset_add, name='design_asset_add'),
    path('design/da/<int:asset_id>/', device_views.design_asset_edit, name='design_asset_edit'),
    path('design/da/<int:asset_id>/delete/', device_views.design_asset_delete, name='design_asset_delete'),
    path('design/<int:design_id>/swap-pcb-images/', device_views.design_swap_pcb_images, name='design_swap_pcb_images'),
    path('design/<int:design_id>/toggle-obsolete/', device_views.design_toggle_obsolete, name='design_toggle_obsolete'),
    path('design/<int:design_id>/update/', device_views.design_update, name='design_update'),
    path('organisation/', crm_views.organisation_list, name='organisation_list'),
    path('organisation/<int:client_id>/', crm_views.organisation_detail, name='organisation_detail'),
    path('organisation/<int:client_id>/edit/', crm_views.organisation_edit, name='organisation_edit'),
    path('organisation/<int:client_id>/branding/add/', crm_views.branded_host_add, name='branded_host_add'),
    path('organisation/branding/<int:branded_host_id>/', crm_views.branded_host_edit, name='branded_host_edit'),
    path('organisation/branding/<int:branded_host_id>/delete/', crm_views.branded_host_delete, name='branded_host_delete'),
    path('users/', crm_views.user_list, name='user_list'),
    path('users/add/', crm_views.user_add, name='user_add'),
    path('users/<int:user_id>/', crm_views.user_edit, name='user_edit'),
    path('users/<int:user_id>/regenerate-key/', crm_views.user_regenerate_key, name='user_regenerate_key'),
    path('', include('erp.urls')),
    path('', include('testing.urls')),
    path('', include('project.urls')),
    path('', include('reflow.urls')),
    path('office/', admin.site.urls),
    path('accounts/', include('authuser.urls')),
    path('favicon.ico', crm_views.favicon, name='favicon'),
    path('hijack/', include('hijack.urls')),
    path('device/', include('device.urls')),
    path('api/v1/', api.urls),
    # Short-link form used on board stickers, e.g. https://d.superlab.au/5678
    path('<int:device_number>/', RedirectView.as_view(pattern_name='device:device_detail', permanent=False), name='device_detail_short'),

    # Uploaded files are always served by Django, never directly by the web server,
    # so that each request is checked against the file's owner. See conf/media.py.
    re_path(r'^media/(?P<path>.*)$', serve_media, name='media'),
]

if settings.DEBUG:
    urlpatterns += [path("__debug__/", include("debug_toolbar.urls"))]
