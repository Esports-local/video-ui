from django.urls import path

from . import views

urlpatterns = [
    path("", views.games, name="home"),
    path("skills/", views.skills, name="skills"),
    path("skills/action/", views.skills_action, name="skills_action"),
    path("games/new/", views.game_new, name="game_new"),
    path("games/<int:game_id>/", views.game_detail, name="game"),
    path("games/<int:game_id>/action/", views.game_action, name="game_action"),
    path("games/<int:game_id>/lines/<int:line_id>/review/", views.line_review, name="line_review"),
    path("games/<int:game_id>/cuts/<int:transition_id>/review/", views.cut_review, name="cut_review"),
]
