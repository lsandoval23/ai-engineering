# Manual de la API Atlas

La **API Atlas** es la interfaz pública de Nimbus Logística para la gestión de envíos.
Permite crear expediciones, consultar su estado, registrar incidencias de entrega y
descargar la documentación asociada. Este manual cubre la versión 2, disponible en
`https://api.nimbus.example/v2`. La versión 1 quedó en modo de solo mantenimiento en
marzo de 2025 y dejará de responder al final del ejercicio en curso.

Todas las respuestas son JSON codificado en UTF-8. Las fechas siguen el formato ISO
8601 con zona horaria explícita. Los importes se expresan en céntimos como enteros,
nunca como decimales en coma flotante, para evitar errores de redondeo en la
facturación.

## Autenticación

La **API Atlas** se autentica mediante una clave de aplicación que se envía en la
cabecera HTTP **`X-Atlas-Key`**. La cabecera **`X-Atlas-Key`** es obligatoria en todas
las llamadas sin excepción, incluidas las de consulta. No se admite autenticación
básica, ni claves en la cadena de consulta, ni cookies de sesión.

Cada clave está asociada a un entorno concreto. Una clave de pruebas devuelve siempre
el error de autenticación correspondiente si se utiliza contra producción, y a la
inversa. Las claves de pruebas empiezan por `atk_test_` y las de producción por
`atk_live_`, de modo que un vistazo al prefijo evita la mayoría de las confusiones.

Las claves se generan desde el panel de integraciones y se muestran una sola vez en el
momento de la creación. Si se pierde, no se recupera: hay que revocarla y emitir una
nueva. Una clave revocada deja de funcionar de forma inmediata, sin periodo de gracia.

Se recomienda emitir una clave distinta por integración, de modo que revocar una no
interrumpa las demás. Las claves no deben incluirse en repositorios de código ni en
capturas de pantalla adjuntas a tickets.

## Endpoints de envíos

El recurso principal es **`/v2/envios`**.

`POST /v2/envios` crea una expedición. El cuerpo requiere el origen, el destino, el
peso en gramos, las dimensiones en milímetros y una referencia externa propia de quien
integra. La referencia externa debe ser única por cuenta: repetirla devuelve un error
de validación en lugar de crear un duplicado, lo que hace la operación segura ante
reintentos de red.

`GET /v2/envios/{id}` devuelve el detalle de una expedición, incluido su estado actual,
el historial de eventos y la fecha estimada de entrega. El identificador es el que
devuelve la creación, no la referencia externa.

`GET /v2/envios` lista las expediciones de la cuenta. Admite filtros por estado, por
rango de fechas de creación y por referencia externa. Los filtros se combinan con AND.

`POST /v2/envios/{id}/incidencias` registra una incidencia de entrega sobre una
expedición existente. Requiere un código de motivo del catálogo publicado y un texto
libre opcional de hasta quinientos caracteres.

`DELETE /v2/envios/{id}` cancela una expedición. Solo es posible mientras el estado sea
`pendiente` o `preparando`; a partir de `en_transito` la cancelación se rechaza y hay
que tramitar una devolución.

## Paginación

Las respuestas de listado están paginadas mediante cursor, no mediante números de
página. El parámetro `limite` controla el tamaño de la página, con un valor por defecto
de cincuenta elementos y un máximo de doscientos.

Cada respuesta incluye un objeto `paginacion` con el campo `siguiente`. Para obtener la
página siguiente se repite la llamada pasando ese valor en el parámetro `cursor`.
Cuando `siguiente` llega vacío, se ha alcanzado el final del listado.

La paginación por cursor es estable frente a inserciones: los elementos creados
mientras se recorre un listado no desplazan los resultados ni provocan duplicados,
a diferencia de lo que ocurre con los números de página. Un cursor caduca a los quince
minutos; recorridos largos deben reanudarse desde el principio o acotarse por fechas.

No se debe construir el valor del cursor manualmente. Su formato es interno y puede
cambiar sin previo aviso entre versiones menores.

## Límites de uso

El límite general es de seiscientas peticiones por minuto y clave, medidas en una
ventana deslizante. Los endpoints de creación tienen un límite adicional más estricto
de sesenta peticiones por minuto, porque cada una desencadena trabajo en los sistemas
de almacén.

Cada respuesta incluye las cabeceras `X-RateLimit-Limit`, `X-RateLimit-Remaining` y
`X-RateLimit-Reset`, esta última con el número de segundos que faltan para que la
ventana se reinicie. Conviene leerlas y espaciar las llamadas antes de agotar el
margen, en lugar de esperar al rechazo.

Al superar el límite, la API responde con el estado HTTP 429 y la cabecera
`Retry-After`. El comportamiento recomendado es una espera exponencial con
aleatorización, empezando en un segundo y sin superar los sesenta. Reintentar de
inmediato y en bucle prolonga el bloqueo en lugar de resolverlo.

Las integraciones que necesiten un límite superior de forma sostenida pueden
solicitarlo a través del equipo comercial, aportando una estimación de volumen y el
patrón horario esperado. Los aumentos se conceden por escrito y quedan asociados a una
clave concreta.

## Errores

Toda respuesta de error incluye un cuerpo JSON con los campos `codigo`, `mensaje` y,
cuando procede, `campo`. El campo `codigo` contiene el identificador estable del error,
que es el que conviene usar en la lógica de la integración; el `mensaje` es texto
orientado a personas y puede cambiar en cualquier momento.

El significado de cada identificador está documentado en el Catálogo de Códigos de
Error, que se mantiene como documento aparte y se actualiza con cada versión menor de
la API.

## Webhooks

Además de la consulta activa, la API Atlas puede notificar los cambios de estado
mediante webhooks, lo que evita el sondeo constante del listado y reduce el consumo del
límite de peticiones.

El endpoint de destino se configura desde el panel de integraciones, uno por entorno.
Debe responder con un estado HTTP 2xx en menos de cinco segundos; cualquier otra
respuesta se considera un fallo de entrega.

Los eventos disponibles son la creación de la expedición, cada cambio de estado, el
registro de una incidencia y la confirmación de entrega. Se seleccionan
individualmente: suscribirse a todos cuando solo interesa la entrega genera carga
inútil en ambos lados.

Cada notificación incluye la cabecera `X-Atlas-Signature`, que contiene una firma
calculada sobre el cuerpo con el secreto compartido del webhook. La verificación de esa
firma es obligatoria antes de procesar el contenido: sin ella, cualquiera que conozca la
URL puede inyectar eventos falsos. El secreto se muestra una sola vez al crear el
webhook, igual que las claves de la API.

Las entregas fallidas se reintentan con espera exponencial durante veinticuatro horas,
con un máximo de doce intentos. Transcurrido ese plazo el evento se descarta y queda
registrado como no entregado en el panel, desde donde puede reenviarse manualmente.

El orden de entrega no está garantizado. Dos cambios de estado muy próximos pueden
llegar invertidos, de modo que la integración debe apoyarse en la marca de tiempo del
evento y no en el orden de recepción. Cada evento incluye además un identificador
único: procesar dos veces el mismo identificador debe ser inocuo, porque un reintento
tras un tiempo de espera agotado en el lado del cliente es perfectamente posible aunque
la entrega original hubiese tenido éxito.

Se recomienda responder de inmediato con un 200 y encolar el procesamiento, en lugar de
procesar de forma síncrona dentro de la petición. Un procesamiento lento provoca
tiempos de espera agotados y, con ellos, reintentos y duplicados.
