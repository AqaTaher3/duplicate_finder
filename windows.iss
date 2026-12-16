[Setup]
AppName=Duplicate Finder
AppVersion=2.0.0
DefaultDirName={localappdata}\Programs\DuplicateFinder
PrivilegesRequired=lowest
OutputDir=installer
OutputBaseFilename=DuplicateFinder-2.0-Setup
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\DuplicateFinder.exe

[Files]
Source: "dist\DuplicateFinder\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\Duplicate Finder"; Filename: "{app}\DuplicateFinder.exe"
