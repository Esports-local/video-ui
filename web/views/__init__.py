"""화면 뷰. 화면마다 모듈 하나 (urls.py 는 views.<이름> 으로 부른다).

- common: 오류 화면, 단계·장르 이름표
- videos: 영상 목록 · 올리기 · 상세 · 분석 실행, 시작·타이틀 화면
- lines · cuts · shorts · characters: 영상 상세의 탭
- skills: 스킬 평가
"""
from .. import api_client as api  # 테스트가 web.views.api.<함수> 를 바꿔 끼운다
from .characters import _characters_context, character_fix, characters
from .common import _error, _genre, _genre_defs, _run_stages, stage_label, stage_note
from .cuts import _cut_source, _cuts_context, cut_add, cut_added_remove, cut_apply, cut_review
from .lines import _diff, _filter_lines, line_review
from .shorts import _make_context, _short_segments, _shorts_context, short_remove, short_status
from .skills import skills, skills_action
from .videos import _card, _game_tabs, game_action, game_detail, game_new, games, intro, landing, old_games_url
