@echo off
chcp 936 >nul
cd /d "%~dp0"
title 学习库

echo ============================================================
echo   学习库 —— 一键启动
echo ============================================================
echo.
echo   起来后会自动打开浏览器，在里面：
echo     - 看课件、拖框标记、框上提问
echo     - 事实问题先给答案，再按需要检查理解
echo     - 标记 / 提问 / 自评 直接进账本，不用再导出再导入
echo.
echo   重复打开会复用现有学习库，不关闭旧窗口。
echo   正常关闭应用窗口会停止本次自建服务。
echo ============================================================
echo.

python scripts\launch_app.py
set RC=%errorlevel%

if not "%RC%"=="0" (
  echo.
  echo [出错] 服务没能起来，退出码 %RC%。常见原因：
  echo   1) 没装 Python，或者 python 不在 PATH 上
  echo   2) 启动器会自动处理端口冲突，并显示本地诊断页
  echo      日志：.app-launch.log 和 .app-server.log
  echo.
)
pause
