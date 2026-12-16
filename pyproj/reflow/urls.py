# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 SuperHouse Automation Pty Ltd <info@superhouse.tv>
from django.urls import path

from . import views

app_name = 'reflow'

urlpatterns = [
    path('reflow/ovens/', views.oven_list, name='oven_list'),
    path('reflow/ovens/add/', views.oven_add, name='oven_add'),
    path('reflow/ovens/<int:oven_id>/', views.oven_edit, name='oven_edit'),
    path('reflow/ovens/<int:oven_id>/regenerate-key/', views.oven_regenerate_key, name='oven_regenerate_key'),
    path('reflow/ovens/<int:oven_id>/delete/', views.oven_delete, name='oven_delete'),

    path('settings/oven-types/', views.oven_type_list, name='oven_type_list'),
    path('settings/oven-types/add/', views.oven_type_add, name='oven_type_add'),
    path('settings/oven-types/<int:oven_type_id>/', views.oven_type_edit, name='oven_type_edit'),
    path('settings/oven-types/<int:oven_type_id>/delete/', views.oven_type_delete, name='oven_type_delete'),

    path('reflow/profiles/', views.profile_list, name='profile_list'),
    path('reflow/profiles/add/', views.profile_add, name='profile_add'),
    path('reflow/profiles/<int:profile_id>/', views.profile_detail, name='profile_detail'),
    path('reflow/profiles/<int:profile_id>/edit/', views.profile_edit, name='profile_edit'),
    path('reflow/profiles/<int:profile_id>/delete/', views.profile_delete, name='profile_delete'),
    path('reflow/profiles/<int:profile_id>/draft/', views.profile_draft_edit, name='profile_draft_edit'),
    path('reflow/profiles/<int:profile_id>/draft/save/', views.profile_draft_save, name='profile_draft_save'),
    path('reflow/profiles/<int:profile_id>/draft/discard/', views.profile_draft_discard, name='profile_draft_discard'),
    path('reflow/profiles/<int:profile_id>/versions/<int:version>/', views.profile_version_detail, name='profile_version_detail'),

    path('reflow/profiles/<int:profile_id>/settings/add/', views.settings_add, name='settings_add'),
    path('reflow/settings/<int:settings_id>/rename/', views.settings_rename, name='settings_rename'),
    path('reflow/settings/<int:settings_id>/delete/', views.settings_delete, name='settings_delete'),
    path('reflow/settings/<int:settings_id>/draft/', views.settings_draft_edit, name='settings_draft_edit'),
    path('reflow/settings/<int:settings_id>/draft/save/', views.settings_draft_save, name='settings_draft_save'),
    path('reflow/settings/<int:settings_id>/draft/discard/', views.settings_draft_discard, name='settings_draft_discard'),
    path('reflow/settings/<int:settings_id>/versions/<int:version>/', views.settings_version_detail, name='settings_version_detail'),
]
