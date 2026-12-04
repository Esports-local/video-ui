"""ui 테스트. 장르 정의는 api 를 가짜로 바꿔 쓰므로 화면 쪽 캐시를 끈다 (테스트마다 다른 장르 정의)."""
from web.views import common

common._DEFS_TTL = -1
