# Política de Acceso Remoto

Esta política regula cómo se conecta el personal de Nimbus Logística a la red interna
y a los entornos productivos desde fuera de las oficinas. Complementa a la Política de
Seguridad Informática y no la sustituye: los requisitos de contraseñas, segundo factor
e inscripción de dispositivos siguen siendo aplicables íntegramente a cualquier
conexión remota.

Toda conexión remota a sistemas internos se realiza a través de la red privada
corporativa, denominada **VPN-CORP**. No existe ninguna vía alternativa autorizada, y
exponer un servicio interno directamente a Internet para evitar la VPN se considera un
incidente de seguridad grave.

## Solicitud y alta en VPN-CORP

El acceso a **VPN-CORP** se solicita mediante un ticket al equipo de Sistemas con el
formulario "Alta de acceso remoto". La solicitud debe indicar el usuario corporativo,
el equipo desde el que se va a conectar, los entornos a los que se necesita llegar y la
aprobación explícita de la persona responsable del área.

El alta requiere tres condiciones previas: el segundo factor activo en la cuenta
corporativa, el equipo inscrito y conforme en la plataforma de gestión de dispositivos,
y la formación de seguridad del año en curso completada. Si falta alguna de las tres,
el ticket se devuelve sin tramitar indicando cuál.

Cumplidos los requisitos, Sistemas entrega el perfil de configuración y un certificado
de cliente personal e intransferible. El plazo habitual de tramitación es de un día
laborable. El certificado caduca cada doce meses y su renovación se avisa con quince
días de antelación; una vez caducado, la conexión deja de establecerse sin mensaje de
error descriptivo, por lo que conviene atender el aviso.

La autenticación en VPN-CORP combina el certificado de cliente con las credenciales
corporativas y el segundo factor. Los tres elementos son obligatorios en cada conexión;
no hay sesiones recordadas ni excepciones para redes consideradas de confianza.

## Requisitos de red y del puesto

La conexión remota funciona sobre cualquier acceso a Internet estable. No se exige un
operador concreto ni una tecnología determinada, pero sí una latencia razonable hacia
los centros de datos europeos: por encima de ciento cincuenta milisegundos la consola
de administración resulta incómoda y las sesiones interactivas se cortan con
frecuencia.

No está permitido conectarse a VPN-CORP desde redes públicas abiertas —aeropuertos,
cafeterías, hoteles— sin haber activado antes el perfil de red restringida que impone
el MDM. Las redes compartidas de espacios de trabajo flexible se consideran públicas a
estos efectos.

El uso de dispositivos personales no inscritos está prohibido, incluso para consultas
rápidas de correo. Tampoco se permite el reenvío de puertos desde el equipo corporativo
hacia otros equipos de la red doméstica mientras la VPN está levantada, porque
convierte cualquier dispositivo del hogar en un punto de entrada a la red interna.

## Accesos temporales y a producción

El acceso a los servidores de producción no se concede de forma permanente. Se solicita
por ventanas de tiempo acotadas a través del bastión SSH corporativo, cuyo nombre de
host es **bastion-nl**. Toda sesión hacia producción pasa obligatoriamente por
**bastion-nl**, que registra y graba la sesión completa.

Una ventana de acceso a producción dura como máximo cuatro horas y requiere la
aprobación de una segunda persona con permisos de administración. Las ventanas se
solicitan con una antelación mínima de treinta minutos, salvo en incidentes de
severidad alta, donde la aprobación puede ser posterior a la conexión pero debe quedar
registrada en el parte del incidente.

Los accesos para personal externo o contratado temporalmente se conceden siempre con
fecha de caducidad explícita, que nunca puede superar la duración del contrato. No se
admiten accesos sin fecha de fin: el sistema rechaza la solicitud automáticamente.

La revocación de un acceso remoto es inmediata en tres supuestos: baja de la persona,
cambio de área que deje de justificar el permiso, y sospecha de compromiso de las
credenciales. En el primer caso la revocación la dispara el proceso de baja de Personas
sin intervención manual.

## Auditoría de sesiones

Todas las conexiones a VPN-CORP quedan registradas con usuario, marca de tiempo,
dirección de origen, entornos alcanzados y duración. Los registros se conservan durante
doce meses y solo son accesibles para el equipo de Seguridad y, previa solicitud
motivada, para auditoría interna.

Las sesiones hacia producción a través de bastion-nl se graban en su totalidad,
incluidos los comandos ejecutados y su salida. Esta grabación se comunica a cada
persona en el momento del alta y su aceptación es condición para obtener el acceso.

Seguridad revisa mensualmente los accesos concedidos y retira los que no se hayan
utilizado en noventa días. La retirada se notifica con una semana de antelación y el
acceso puede recuperarse con un ticket ordinario si vuelve a ser necesario.

Cualquier patrón anómalo —conexiones fuera del horario habitual de la persona, orígenes
geográficos inesperados, intentos repetidos de autenticación fallida— genera una alerta
automática que Seguridad revisa dentro de la jornada.

## Trabajo desde el extranjero

La conexión a VPN-CORP desde fuera del país de contratación requiere autorización
previa y tiene implicaciones fiscales y legales que exceden lo técnico.

Las estancias de hasta treinta días naturales al año dentro del Espacio Económico
Europeo se autorizan con un simple aviso a Personas y a Sistemas, con al menos dos
semanas de antelación. Sistemas necesita ese aviso porque las conexiones desde
geografías inhabituales generan una alerta automática que, sin contexto previo, se
trata como posible compromiso de credenciales y puede acabar en una revocación
preventiva del acceso.

Las estancias superiores a treinta días, o cualquier estancia fuera del Espacio
Económico Europeo, requieren una autorización expresa que valora Personas junto con
asesoría laboral y fiscal. El plazo de resolución es de tres semanas y la respuesta
puede ser negativa por motivos ajenos a lo técnico.

Determinados países quedan excluidos por restricciones legales sobre el tratamiento de
datos o por el nivel de riesgo de sus redes. La lista está publicada en la intranet y se
revisa trimestralmente. Desde esos destinos no se autoriza el acceso a sistemas
internos bajo ninguna circunstancia, tampoco para consultas de correo.

Durante cualquier estancia en el extranjero se aplican dos medidas adicionales. El
equipo se configura en modo de viaje, que reduce los datos almacenados localmente al
mínimo imprescindible y fuerza el cifrado de todo el perfil. Y el acceso a producción a
través del bastión queda suspendido salvo autorización nominal para una ventana
concreta.

Al regresar, conviene avisar de nuevo para que la alerta geográfica vuelva a su estado
habitual. No hacerlo no tiene consecuencias, pero genera ruido innecesario en la
revisión diaria de Seguridad.

Quien viaje con frecuencia puede solicitar un perfil permanente de viajero, que
simplifica el trámite a una notificación en el calendario compartido.
