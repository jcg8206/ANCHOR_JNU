@echo off
chcp 65001 > nul
title 공모과제 예산통합관리시스템
cd /d "%~dp0"

echo ==================================================
echo 예산 관리 시스템을 시작합니다...
echo (필요한 프로그램을 자동 점검/설치 중입니다.)
echo ==================================================
echo.

python -m pip install -r requirements.txt
python -m streamlit run app.py

echo.
echo [안내] 오류가 있거나 프로그램이 종료되었습니다.
pause