# Manual del Panel de Cliente

El Panel de Cliente es la interfaz web desde la que las empresas integradoras gestionan su
cuenta en Nimbus Logística sin escribir una sola línea de código: consultan expediciones,
administran claves, configuran notificaciones y revisan el estado del servicio.

Está disponible en `https://panel.nimbus.example` y admite castellano, catalán, inglés y
portugués. El idioma se selecciona por usuario, no por cuenta.

## Acceso y usuarios

El acceso se realiza con correo electrónico y contraseña, con segundo factor obligatorio
desde la revisión de 2025. También se admite la federación con el proveedor de identidad
del cliente, que es lo recomendado para cuentas con más de diez usuarios.

Cada cuenta tiene al menos una persona con el rol de administración, que es la única que
puede invitar a nuevos usuarios, cambiar roles y generar claves de aplicación.

Los roles disponibles son administración, operación, finanzas y solo lectura. Una persona
puede acumular varios roles, y el conjunto de permisos es la unión de todos ellos.

El rol de finanzas es el único que ve tarifas, facturas y notas de crédito. La separación
existe porque muchas cuentas tienen equipos de operación numerosos que no deben ver la
información económica.

Una invitación caduca a los siete días. Las cuentas de usuario sin actividad durante seis
meses se desactivan automáticamente y se reactivan con una petición a la persona
administradora.

## Consulta de expediciones

La pantalla principal lista las expediciones de los últimos treinta días, con filtros por
estado, por rango de fechas, por referencia externa y por código postal de destino.

El buscador acepta tanto el identificador interno como la referencia propia del cliente, y
detecta cuál es por su formato, de modo que no hay que elegir el tipo de búsqueda.

Cada expedición muestra su historial completo de eventos con marca de tiempo, la
documentación asociada y, cuando existe, la incidencia de entrega registrada con su
motivo.

La exportación a CSV está limitada a diez mil filas por descarga. Para volúmenes mayores
está la interfaz de programación, que es más adecuada para ese uso.

## Gestión de claves

Las claves de aplicación se generan desde el apartado de integraciones. Al crearla se
elige el entorno, pruebas o producción, y el conjunto de permisos que otorga.

La clave se muestra una sola vez, en el momento de la creación. No se puede recuperar
después: si se pierde, se revoca y se emite otra.

Se recomienda una clave por integración, de modo que revocar una no interrumpa las demás.
El panel muestra la fecha del último uso de cada clave, que es la forma práctica de
detectar las que ya no hace falta mantener.

La revocación es inmediata y no tiene periodo de gracia. Antes de revocar conviene
comprobar la fecha de último uso y avisar a quien mantenga esa integración.

Las claves de la interfaz de facturación se gestionan en un apartado separado y requieren
el rol de finanzas.

## Configuración de notificaciones

Desde el panel se configuran los webhooks, uno por entorno, y se seleccionan los eventos a
los que la cuenta se suscribe.

La pantalla de entregas muestra el histórico de las últimas cuarenta y ocho horas, con el
estado de cada intento, el código de respuesta recibido y el cuerpo devuelto por el
destino. Es la primera pantalla que hay que mirar cuando una notificación no llega.

Las entregas fallidas pueden reenviarse manualmente desde esa misma pantalla, de una en
una o en bloque para un rango de tiempo.

También se configuran las alertas por correo: resumen diario de expediciones, aviso de
incidencias de entrega y aviso de proximidad al límite de uso.

## Estado del servicio

El panel de estado es público y no requiere identificarse. Está en
`https://estado.nimbus.example` y muestra la situación en tiempo real de cada componente,
el histórico de los últimos veinticuatro meses y los mantenimientos programados.

Cada incidente publicado incluye su cronología de actualizaciones, y los cerrados conservan
el resumen final con la duración total.

Desde el panel de cliente se puede suscribir una dirección de correo a las actualizaciones
del panel de estado, de modo que los avisos lleguen sin tener que consultarlo.

El informe mensual de disponibilidad de la cuenta se publica en el panel durante los cinco
primeros días laborables del mes siguiente. Es el documento que sirve de referencia ante
cualquier discrepancia sobre el cumplimiento del acuerdo de nivel de servicio, y desde ahí
se tramita la solicitud del crédito correspondiente.

## Soporte desde el panel

El formulario de soporte está integrado en el panel y adjunta automáticamente el contexto
de la pantalla desde la que se abre, incluido el identificador de correlación de la última
petición fallida.

Los casos abiertos y su histórico se consultan en el mismo apartado, con el estado y el
tiempo transcurrido desde la última respuesta.

El formulario no es el canal adecuado para una caída total del servicio: para eso está el
teléfono de guardia, publicado en la cabecera del propio panel.
