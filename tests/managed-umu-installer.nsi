Unicode true
Name "GameUnfold installer fixture"
OutFile "setup.exe"
InstallDir "C:\Games\GameUnfoldFixture"
SilentInstall silent
RequestExecutionLevel user
Section
  SetOutPath "$INSTDIR"
  ClearErrors
  File /oname=Demo.exe "launch-fixture.exe"
  IfErrors failed
  FileOpen $0 "$INSTDIR\installed.txt" w
  IfErrors failed
  FileWrite $0 "GU_INSTALL_OK"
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
