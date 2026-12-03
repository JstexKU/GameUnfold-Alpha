Unicode true
Name "GameUnfold launch fixture"
OutFile "launch-fixture.exe"
SilentInstall silent
RequestExecutionLevel user
Section
  FileOpen $0 "$EXEDIR\launch-result.txt" w
  IfErrors failed
  FileWrite $0 "GU_GAMEUNFOLD_LAUNCH_OK"
  IfErrors failed_close
  FileClose $0
  SetErrorLevel 0
  Quit
failed_close:
  FileClose $0
failed:
  SetErrorLevel 1
  Quit
SectionEnd
