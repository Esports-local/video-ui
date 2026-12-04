from django.urls import path

from . import views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("videos/", views.games, name="home"),
    path("intro/", views.intro, name="intro"),
    path("skills/", views.skills, name="skills"),
    path("skills/action/", views.skills_action, name="skills_action"),
    path("videos/new/", views.game_new, name="game_new"),
    path("videos/<int:game_id>/", views.game_detail, name="game"),
    path("videos/<int:game_id>/characters/", views.characters, name="characters"),
    path("videos/<int:game_id>/characters/<str:face_id>/", views.character_fix, name="character_fix"),
    path("videos/<int:game_id>/action/", views.game_action, name="game_action"),
    path("shorts/<int:short_id>/status/", views.short_status, name="short_status"),
    path("shorts/<int:short_id>/remove/", views.short_remove, name="short_remove"),
    path("videos/<int:game_id>/lines/<int:line_id>/review/", views.line_review, name="line_review"),
    path("videos/<int:game_id>/lines/add/", views.line_add, name="line_add"),
    path("videos/<int:game_id>/lines/added/<int:added_id>/", views.line_added, name="line_added"),
    path("videos/<int:game_id>/cuts/<int:transition_id>/review/", views.cut_review, name="cut_review"),
    path("videos/<int:game_id>/cuts/add/", views.cut_add, name="cut_add"),
    path("videos/<int:game_id>/cuts/added/<int:added_id>/remove/", views.cut_added_remove, name="cut_added_remove"),
    path("videos/<int:game_id>/cuts/apply/", views.cut_apply, name="cut_apply"),
    path("games/<path:rest>", views.old_games_url),  # 예전 주소 (12-01 영상으로 통일)
]
