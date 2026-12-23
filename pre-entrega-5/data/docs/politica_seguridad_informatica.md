# Política de Seguridad Informática

Esta política define los controles mínimos de seguridad que toda persona empleada,
contratista o proveedora de Nimbus Logística debe cumplir al utilizar sistemas,
equipos y datos de la compañía. Se aplica a todos los entornos, incluidos los
equipos personales autorizados. El incumplimiento reiterado puede derivar en la
suspensión de los accesos y en las medidas disciplinarias previstas en el convenio.

El marco de referencia interno es la **Directiva SEC-07**, aprobada por el Comité de
Seguridad en enero de 2025. La Directiva SEC-07 aplica a la totalidad de la plantilla
sin excepción, incluidas las personas del comité de dirección, y es de obligada
lectura durante el primer mes de incorporación. El área de Seguridad publica una
revisión anual y comunica los cambios por el canal interno de anuncios.

## Autenticación en dos factores (2FA)

El segundo factor de autenticación, **2FA**, es obligatorio en todas las aplicaciones
corporativas: correo, repositorios de código, panel de administración, herramienta de
tickets y consola de la nube. No existe ningún sistema interno exento.

El método admitido por defecto es una aplicación de códigos temporales instalada en el
teléfono de empresa. Las llaves físicas de seguridad están permitidas y son el método
recomendado para las cuentas con privilegios de administración. El envío de códigos
por SMS quedó descartado en la revisión de 2024 por su vulnerabilidad al intercambio
de tarjeta SIM, y ya no se acepta como segundo factor en ningún sistema.

Si se pierde el dispositivo que genera los códigos, hay que abrir un ticket con
prioridad alta al equipo de Seguridad. La reposición del segundo factor exige una
verificación de identidad por videollamada con la persona responsable directa; nunca
se restablece por correo electrónico ni por mensajería interna.

Cada persona dispone de diez códigos de recuperación de un solo uso, que se entregan
en el momento del alta. Deben guardarse fuera del teléfono, preferentemente impresos
en un lugar cerrado con llave. Guardar los códigos de recuperación en el mismo
dispositivo que genera el segundo factor anula por completo su utilidad.

## Gestión de contraseñas

Las contraseñas corporativas deben tener un mínimo de **doce caracteres** y combinar
mayúsculas, minúsculas, dígitos y al menos un símbolo. Se recomienda usar frases de
paso largas en lugar de palabras cortas con sustituciones previsibles.

La renovación es obligatoria **cada noventa días**. El sistema avisa por correo diez
días antes del vencimiento y bloquea el acceso a las cuatro horas de haber expirado.
No se puede reutilizar ninguna de las últimas cinco contraseñas de la misma cuenta.

Está prohibido compartir credenciales entre personas, incluso dentro del mismo equipo
y de forma temporal. Cuando varias personas necesitan operar un mismo servicio se
solicita una cuenta de servicio con permisos acotados, que Seguridad audita cada
trimestre. El gestor de contraseñas corporativo es la única herramienta autorizada
para almacenar secretos; las hojas de cálculo compartidas y las notas del móvil no lo
son en ningún caso.

Si sospechas que tus **credenciales fueron comprometidas** —por ejemplo tras recibir
un correo de suplantación, perder un dispositivo o detectar un inicio de sesión que no
reconoces— debes cambiar la contraseña de inmediato desde un equipo limpio, revocar
las sesiones activas desde el panel de cuenta y abrir un ticket al equipo de Seguridad
en la misma jornada. No esperes a confirmar la sospecha: el coste de un aviso en falso
es nulo y el de un aviso tardío es alto.

## Gestión de dispositivos (MDM)

Todo equipo que acceda a datos corporativos debe estar inscrito en la plataforma de
gestión de dispositivos, **MDM**. La inscripción se realiza durante la primera semana
de incorporación y la verifica el equipo de Sistemas antes de conceder el acceso al
correo.

El MDM exige cifrado del disco completo, bloqueo automático de pantalla a los cinco
minutos de inactividad y sistema operativo con los parches de seguridad al día. Un
equipo que lleve más de treinta días sin aplicar actualizaciones críticas pierde el
acceso al correo y a los repositorios hasta que se regularice.

El MDM permite el borrado remoto exclusivamente del perfil corporativo. En equipos
personales autorizados no se borra ni se inventaría el contenido privado, y el área de
Sistemas no tiene visibilidad sobre las aplicaciones personales instaladas.

La instalación de software fuera del catálogo aprobado requiere una solicitud previa
con justificación técnica. El catálogo se revisa cada semestre y cualquier persona
puede proponer altas.

## Reporte de incidentes

Un incidente de seguridad es cualquier hecho que comprometa o pueda comprometer la
confidencialidad, la integridad o la disponibilidad de la información: un correo de
suplantación, la pérdida de un equipo, un acceso no reconocido, la publicación
accidental de un secreto en un repositorio o la recepción de datos que no deberían
haber llegado a tu bandeja.

El plazo máximo para reportar un incidente de seguridad es de **dos horas** desde su
detección. El canal es el formulario interno de incidentes; fuera del horario laboral
existe un teléfono de guardia publicado en la intranet. Reportar tarde un incidente
real se considera una falta más grave que provocarlo.

El reporte debe incluir qué se observó, cuándo, en qué sistema y qué acciones se han
tomado ya. No hace falta un diagnóstico: la investigación corresponde al equipo de
Seguridad. Nunca se debe intentar reproducir el incidente ni borrar evidencias, por
incómodas que resulten.

Seguridad acusa recibo en un plazo de treinta minutos dentro del horario laboral y
comunica la clasificación del incidente en las primeras veinticuatro horas. Los
incidentes que afecten a datos personales se escalan además al responsable de
protección de datos dentro de las setenta y dos horas exigidas por la normativa.

## Clasificación y tratamiento de la información

La información de la compañía se clasifica en cuatro niveles, y el nivel determina cómo
puede almacenarse, compartirse y destruirse.

La información **pública** es la que puede difundirse sin restricción: notas de prensa,
documentación abierta de la API, ofertas de empleo. No requiere control alguno.

La información **interna** es la que circula dentro de la compañía sin restricción por
áreas: procedimientos, políticas como esta, actas de reuniones generales. Puede
almacenarse en las herramientas corporativas y compartirse con cualquier persona
empleada, pero no fuera sin autorización.

La información **confidencial** requiere necesidad justificada de conocer: datos de
clientes, contratos, información económica no publicada, código fuente de los servicios
propios. Se almacena únicamente en los repositorios corporativos, nunca en servicios
personales de almacenamiento en la nube, y su envío por correo a direcciones externas
exige cifrado del adjunto y una autorización previa.

La información **restringida** afecta a un número muy reducido de personas: datos
personales de categoría especial, credenciales de producción, información de
operaciones societarias. Se almacena exclusivamente en los sistemas designados por
Seguridad, con registro de cada acceso, y su tratamiento fuera de esos sistemas está
prohibido sin excepción.

Cada documento debe llevar su nivel indicado de forma visible. Un documento sin
clasificar se trata por defecto como interno, lo que resulta insuficiente si en realidad
era confidencial: clasificar es responsabilidad de quien crea el documento.

La destrucción de soportes físicos con información confidencial o restringida se
realiza mediante los contenedores de destrucción segura disponibles en cada centro. No
se depositan en papeleras ordinarias, ni siquiera tras romperlos a mano.

El envío de información a herramientas de terceros no aprobadas, incluidos los
asistentes de inteligencia artificial de uso público, se considera una cesión no
autorizada cuando la información es confidencial o restringida. El catálogo de
herramientas aprobadas y sus niveles admitidos está publicado en la intranet.
