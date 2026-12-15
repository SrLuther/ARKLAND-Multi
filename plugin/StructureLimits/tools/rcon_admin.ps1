param([string]$InstancePath='E:\Mapas\05',[string]$Command='StructureLimits.Status',[string]$CertificateFile='')
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
if($CertificateFile){
 if($Command -ne 'StructureLimits.Status'){throw 'Choose a command or a certificate file'}
 $file=Get-Item -LiteralPath $CertificateFile
 if($file.Length -gt 8192){throw 'Certificate exceeds RCON payload limit'}
 $raw=(Get-Content -LiteralPath $CertificateFile -Raw -Encoding UTF8).Trim()
 $proof=$raw|ConvertFrom-Json
 if($proof.format -ne 'arkland-inventory-certificate-v1'){throw 'Wrong certificate format'}
 $fields=@('format','instance','canonical_instance_path','run_id','inventory_revision','inventory_digest','ownership_scope','owned_count','verified_unowned_count','checkpoint_matches','run_scoped_checkpoint','issues_clear','parser_commit','save_sha256','report_sha256')
 foreach($name in $fields){if(!$proof.PSObject.Properties[$name]){throw ('Certificate field missing: '+$name)}}
 $values=@($fields|ForEach-Object {$proof.$_})
 $compact=ConvertTo-Json -InputObject $values -Depth 5 -Compress
 $Command='StructureLimits.Certify '+$compact
}elseif($Command -notmatch '^(StructureLimits\.(Status|Reload)|StructureLimits\.License (grant [0-9]{17}( [0-9]{1,2})?|expire [0-9]{17})|StructureLimits\.Enforcement (stop|prepare [0-9]{17} [/A-Za-z0-9_.]+)|StructureLimits\.Pilot (cancel|[0-9]{17} (next|[/A-Za-z0-9_.]+))|StructureLimits\.Quota (stop|license (grant|expire|renew)|start [0-9]{17} [/A-Za-z0-9_.]+ (global|specific|global-extra|specific-extra|configured)))$'){
 throw 'Only structure inventory certification and controlled pilot commands are allowed'
}
if([Text.Encoding]::UTF8.GetByteCount($Command) -gt 480){throw 'Command exceeds the conservative native RCON transport budget'}
$ini=Get-Content -LiteralPath (Join-Path ([IO.Path]::GetFullPath($InstancePath)) 'ShooterGame\Saved\Config\WindowsServer\GameUserSettings.ini')
$password=($ini|Where-Object {$_ -match '^ServerAdminPassword='}|Select-Object -Last 1) -replace '^ServerAdminPassword=',''
$password=($password -split '\?ServerPassword=',2)[0].Trim()
$port=($ini|Where-Object {$_ -match '^RCONPort='}|Select-Object -Last 1) -replace '^RCONPort=',''
if(!$password -or !$port){throw 'Pilot RCON unavailable'}
$tcp=[Net.Sockets.TcpClient]::new();$tcp.Connect('127.0.0.1',[int]$port)
$stream=$tcp.GetStream();$stream.ReadTimeout=8000;$stream.WriteTimeout=8000
function Send-Packet([int]$id,[int]$type,[string]$body){
 $bytes=[Text.Encoding]::UTF8.GetBytes($body);$memory=[IO.MemoryStream]::new();$writer=[IO.BinaryWriter]::new($memory)
 $writer.Write([int]($bytes.Length+10));$writer.Write($id);$writer.Write($type);$writer.Write($bytes);$writer.Write([byte]0);$writer.Write([byte]0)
 $packet=$memory.ToArray();$stream.Write($packet,0,$packet.Length);$stream.Flush();$writer.Dispose();$memory.Dispose()
}
function Read-Exact([int]$count){
 $buffer=[byte[]]::new($count);$offset=0
 while($offset -lt $count){$read=$stream.Read($buffer,$offset,$count-$offset);if(!$read){throw 'RCON closed'};$offset+=$read}
 return ,$buffer
}
function Read-Packet {
 $length=[BitConverter]::ToInt32((Read-Exact 4),0)
 if($length -lt 10 -or $length -gt 1048576){throw 'Invalid RCON packet'}
 $bytes=Read-Exact $length
 return @{id=[BitConverter]::ToInt32($bytes,0);type=[BitConverter]::ToInt32($bytes,4);body=[Text.Encoding]::UTF8.GetString($bytes,8,$length-10)}
}
try{
 Send-Packet 100 3 $password
 $authenticated=$false
 for($attempt=0;$attempt -lt 4;$attempt++){$packet=Read-Packet;if($packet.id -eq -1){throw 'Pilot RCON authentication failed'};if($packet.type -eq 2 -and $packet.id -eq 100){$authenticated=$true;break}}
 if(!$authenticated){throw 'Pilot authentication not confirmed'}
 Send-Packet 103 2 $Command
 for($attempt=0;$attempt -lt 8;$attempt++){
  $packet=Read-Packet
  if($packet.id -eq 103 -and $packet.body){if($Command -eq 'StructureLimits.Status'){$state=$packet.body|ConvertFrom-Json;$state|ConvertTo-Json -Depth 5 -Compress}else{$packet.body};$received=$true;break}
 }
 if(!$received){throw 'StructureLimits status reply absent'}
}finally{$tcp.Dispose();$password=$null}
