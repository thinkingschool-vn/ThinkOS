@echo off
chcp 65001 >nul
title Dung ThinkOS
echo Dang tim va tat ThinkOS...
REM Logic nam trong stop-javis.ps1: chi tat server chay tu DUNG thu muc nay, khong dung toi ban Javis OS cung may.
REM KHONG dung timeout o day: chay an qua VBS se loi "Input redirection is not supported".
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop-javis.ps1"
echo Xong.
exit /b 0
