; ---------------------------------------------------------------------------
;  Control Horario · instalador de Windows (Inno Setup)
;
;  Produce un único .exe que instala el programa completo: no hace falta que
;  el equipo de destino tenga Python ni nada más.
;
;  Se instala para el usuario actual (sin pedir permisos de administrador) y
;  los datos van a %APPDATA%\ControlHorario, aparte del programa, para que
;  actualizar o desinstalar no toque nunca los registros de jornada.
; ---------------------------------------------------------------------------

#ifndef MiVersion
  #define MiVersion "2026.1.1"
#endif
#ifndef MiOrigen
  #define MiOrigen "..\dist\ControlHorario"
#endif
#ifndef MiSalida
  #define MiSalida "..\dist"
#endif

#define MiNombre       "Control Horario"
#define MiEditor       "PharmaJava"
#define MiEjecutable   "ControlHorario.exe"

[Setup]
; El AppId identifica el programa entre versiones: no cambiarlo nunca, o
; Windows tratará una actualización como un programa distinto.
AppId={{8F3A1C42-7B9E-4D58-A6C1-2E5F9B0D7A34}
AppName={#MiNombre}
AppVersion={#MiVersion}
AppVerName={#MiNombre} {#MiVersion}
AppPublisher={#MiEditor}
DefaultDirName={autopf}\ControlHorario
DefaultGroupName={#MiNombre}
DisableProgramGroupPage=yes
DisableDirPage=auto
; "lowest" evita el aviso de administrador: se instala en la carpeta del
; usuario, que es donde puede escribir sin permisos especiales.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#MiSalida}
OutputBaseFilename=ControlHorario-Instalador-{#MiVersion}
SetupIconFile=..\recursos\icono.ico
UninstallDisplayIcon={app}\{#MiEjecutable}
UninstallDisplayName={#MiNombre}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
MinVersion=10.0
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[CustomMessages]
spanish.CrearAccesoEscritorio=Crear un acceso directo en el &Escritorio
spanish.ArranqueAutomatico=Abrir Control Horario al &encender el equipo
spanish.GrupoTerminal=Terminal de fichaje
spanish.DescripcionTerminal=Marca esta opción si este ordenador es donde ficha la plantilla.
spanish.AbrirPrograma=Abrir {#MiNombre}
spanish.DatosConservados=Los registros de jornada NO se borran al desinstalar.

[Tasks]
Name: "escritorio"; Description: "{cm:CrearAccesoEscritorio}"; \
    GroupDescription: "{cm:AdditionalIcons}"; Check: not EsActualizacion
Name: "arranque"; Description: "{cm:ArranqueAutomatico}"; \
    GroupDescription: "{cm:GrupoTerminal}"; Flags: unchecked; \
    Check: not EsActualizacion

[Files]
; La carpeta que genera PyInstaller, con el .exe y todas sus dependencias.
Source: "{#MiOrigen}\*"; DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\docs\NORMATIVA.md"; DestDir: "{app}\docs"; Flags: ignoreversion
Source: "..\README.md";         DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MiNombre}";  Filename: "{app}\{#MiEjecutable}"
Name: "{autodesktop}\{#MiNombre}";   Filename: "{app}\{#MiEjecutable}"; \
    Tasks: escritorio
Name: "{userstartup}\{#MiNombre}";   Filename: "{app}\{#MiEjecutable}"; \
    Tasks: arranque

[Run]
Filename: "{app}\{#MiEjecutable}"; Description: "{cm:AbrirPrograma}"; \
    Flags: nowait postinstall skipifsilent
; Cuando se actualiza desde el propio programa, se vuelve a abrir solo.
Filename: "{app}\{#MiEjecutable}"; Flags: nowait; Check: EsActualizacion

[UninstallDelete]
; Sólo se borra lo que instalamos. La carpeta de datos de %APPDATA% queda
; intacta a propósito: el art. 34.9 del Estatuto de los Trabajadores obliga
; a conservar los registros cuatro años.
Type: filesandordirs; Name: "{app}\_internal"

[Code]

{ El preprocesador de Inno interpreta como directiva cualquier línea que
  empiece por '#', así que escribir #13#10 al principio de una línea rompe la
  compilación. Con una constante el problema desaparece y además se lee mejor. }
const
  SALTO = #13#10;
  SALTO2 = #13#10#13#10;

{ El programa se actualiza a sí mismo lanzando este instalador con
  /ACTUALIZACION=1. Ahí no hay nadie para contestar preguntas, y los accesos
  directos se dejan como los tenga cada cual. }
function EsActualizacion: Boolean;
begin
  Result := ExpandConstant('{param:ACTUALIZACION|0}') = '1';
end;

{ ---------------------------------------------------------------------------
  Limpieza de la versión de 2024

  Aquella versión era un fichero control.py suelto, sin instalador: Windows no
  la tiene registrada y este instalador no puede desinstalarla. Lo único que la
  hace visible son los accesos directos que se crearan a mano, así que se
  buscan y se ofrece quitarlos para no acabar con dos programas en el menú.

  Nunca se toca la base de datos: los registros de 2024 hay que conservarlos
  cuatro años (art. 34.9 ET).
  --------------------------------------------------------------------------- }

function EsDelProgramaViejo(const Destino: String): Boolean;
var
  Nombre, Todo: String;
begin
  Todo := Lowercase(Destino);
  Nombre := Lowercase(ExtractFileName(Destino));

  { Acceso directo al script suelto, como se distribuía en 2024. }
  if Pos('control.py', Todo) > 0 then
  begin
    Result := True;
    Exit;
  end;

  { Nada de lo que viva en la carpeta de Windows: «Panel de control» es un
    acceso directo a System32\control.exe y encajaría en la regla de abajo. }
  if (Pos(Lowercase(ExpandConstant('{sys}')), Todo) > 0)
     or (Pos(Lowercase(ExpandConstant('{win}')), Todo) > 0) then
  begin
    Result := False;
    Exit;
  end;

  { Ni lo que acabamos de instalar. }
  if Pos(Lowercase(ExpandConstant('{app}')), Todo) > 0 then
  begin
    Result := False;
    Exit;
  end;

  { O al .exe que se generase con auto-py-to-exe, PyInstaller o similar. El
    nombre lo eligió quien lo creó, así que se acepta cualquier ejecutable que
    empiece por «control». Se enseña la ruta completa antes de borrar nada,
    para poder descartar cualquier otro falso positivo. }
  Result := (Copy(Nombre, 1, 7) = 'control') and (Pos('.exe', Nombre) > 0);
end;

function DestinoDelAcceso(const RutaEnlace: String): String;
var
  Shell, Enlace: Variant;
begin
  Result := '';
  try
    Shell := CreateOleObject('WScript.Shell');
    Enlace := Shell.CreateShortcut(RutaEnlace);
    Result := Enlace.TargetPath;
    if Enlace.Arguments <> '' then
      Result := Result + ' ' + Enlace.Arguments;
  except
    { Un acceso directo ilegible simplemente no cuenta. }
    Result := '';
  end;
end;

procedure BuscarAccesosViejos(const Carpeta: String; Enlaces, Destinos: TStringList);
var
  Encontrado: TFindRec;
  Ruta, Destino: String;
begin
  if not DirExists(Carpeta) then
    Exit;
  if FindFirst(AddBackslash(Carpeta) + '*.lnk', Encontrado) then
  begin
    try
      repeat
        Ruta := AddBackslash(Carpeta) + Encontrado.Name;
        Destino := DestinoDelAcceso(Ruta);
        if (Destino <> '') and EsDelProgramaViejo(Destino)
           and (Enlaces.IndexOf(Ruta) < 0) then
        begin
          Enlaces.Add(Ruta);
          Destinos.Add(Destino);
        end;
      until not FindNext(Encontrado);
    finally
      FindClose(Encontrado);
    end;
  end;
end;

procedure RetirarVersionAntigua;
var
  Enlaces, Destinos: TStringList;
  Detalle, Programas: String;
  i: Integer;
begin
  Enlaces := TStringList.Create;
  Destinos := TStringList.Create;
  try
    try
      BuscarAccesosViejos(ExpandConstant('{userdesktop}'), Enlaces, Destinos);
      BuscarAccesosViejos(ExpandConstant('{commondesktop}'), Enlaces, Destinos);
      BuscarAccesosViejos(ExpandConstant('{userprograms}'), Enlaces, Destinos);
      BuscarAccesosViejos(ExpandConstant('{commonprograms}'), Enlaces, Destinos);
      BuscarAccesosViejos(ExpandConstant('{userstartup}'), Enlaces, Destinos);
      BuscarAccesosViejos(ExpandConstant('{userappdata}') +
        '\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar',
        Enlaces, Destinos);
    except
      Exit;
    end;

    if Enlaces.Count = 0 then
      Exit;

    Detalle := '';
    for i := 0 to Enlaces.Count - 1 do
      Detalle := Detalle + '  • ' + ExtractFileName(Enlaces[i]) + SALTO +
                 '      → ' + Destinos[i] + SALTO;

    if MsgBox(
      'Se han encontrado accesos directos que parecen de la versión anterior:'
      + SALTO2 + Detalle + SALTO +
      '¿Quieres quitarlos para que sólo quede el programa nuevo?' + SALTO2 +
      'Comprueba las rutas antes de aceptar. Se borran únicamente los accesos ' +
      'directos: ni el programa antiguo ni los registros de jornada se tocan.',
      mbConfirmation, MB_YESNO) <> IDYES then
      Exit;

    Programas := '';
    for i := 0 to Enlaces.Count - 1 do
    begin
      DeleteFile(Enlaces[i]);
      if Pos('.exe', Lowercase(Destinos[i])) > 0 then
        Programas := Programas + '  ' + Destinos[i] + SALTO;
    end;

    { El ejecutable antiguo no se borra: es un fichero del usuario y puede
      estar en una carpeta con más cosas. Pero conviene decir dónde está,
      porque se construyó a partir del control.py que llevaba la contraseña
      escrita dentro y de un .exe se puede extraer. }
    if Programas <> '' then
      MsgBox(
        'Accesos directos retirados.' + SALTO2 +
        'El programa antiguo sigue en el equipo:' + SALTO2 + Programas +
        SALTO + 'Conviene borrarlo a mano: se generó a partir del código que ' +
        'llevaba la contraseña escrita dentro, y de un ejecutable se puede ' +
        'extraer.' + SALTO2 +
        'No borres la carpeta de datos: ahí están los registros de jornada.',
        mbInformation, MB_OK);
  finally
    Destinos.Free;
    Enlaces.Free;
  end;
end;

procedure AvisarDelHistorico;
var
  BaseAntigua: String;
begin
  BaseAntigua := ExpandConstant('{userappdata}\ControlHorario\time_tracker.db');
  if not FileExists(BaseAntigua) then
    Exit;

  MsgBox(
    'Se ha encontrado la base de datos de la versión anterior.' + SALTO2 +
    'Al abrir el programa te ofrecerá importarla: acepta, y tus registros ' +
    'desde 2024 estarán todos dentro.' + SALTO2 +
    'NO borres este fichero:' + SALTO +
    BaseAntigua + SALTO2 +
    'Es el registro original y la ley obliga a conservarlo cuatro años. El ' +
    'programa lo abre en modo sólo lectura y nunca lo modifica.',
    mbInformation, MB_OK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and not EsActualizacion then
  begin
    RetirarVersionAntigua;
    AvisarDelHistorico;
  end;
end;

{ Avisa al desinstalar de que los datos se conservan y dónde están. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  CarpetaDatos: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    CarpetaDatos := ExpandConstant('{userappdata}\ControlHorario');
    if DirExists(CarpetaDatos) then
      MsgBox(
        'Control Horario se ha desinstalado.' + SALTO2 +
        'Los registros de jornada, la clave de cifrado y las copias de ' +
        'seguridad se conservan en:' + SALTO2 +
        CarpetaDatos + SALTO2 +
        'La ley obliga a guardarlos cuatro años, por eso no se borran. ' +
        'Si de verdad quieres eliminarlos, borra esa carpeta a mano.',
        mbInformation, MB_OK);
  end;
end;
