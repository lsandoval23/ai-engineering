# Catálogo de Códigos de Error

Este catálogo recoge el significado de cada identificador de error devuelto por los
servicios de Nimbus Logística, la causa habitual y la acción recomendada. Los
identificadores son estables: una vez publicados no se reutilizan ni cambian de
significado, aunque su mensaje asociado pueda reformularse.

La numeración sigue tres familias. La serie 1xxx agrupa los errores de autenticación y
autorización, la serie 4xxx los de validación de la petición, y la serie 5xxx los de
infraestructura y dependencias internas. El estado HTTP acompaña al identificador pero
no lo sustituye: varios identificadores distintos comparten el mismo estado.

## Errores de autenticación (serie 1xxx)

**ERR-1001** — Cabecera de autenticación ausente. La petición no incluye la cabecera
requerida. Estado HTTP 401. Revisa que el cliente la esté enviando también en las
peticiones de consulta, que es donde suele olvidarse.

**ERR-1002** — Clave con formato inválido. El valor recibido no corresponde a ninguna
clave emitida. Estado HTTP 401. La causa más frecuente es un salto de línea o un
espacio final arrastrado al copiar la clave desde el panel.

**ERR-1003** — Clave revocada o caducada. La clave existió pero ya no es válida.
Estado HTTP 401. Ocurre tras una rotación de claves en la que alguna integración se
quedó sin actualizar. Emite una clave nueva desde el panel de integraciones y
despliégala; la clave revocada no se puede reactivar.

**ERR-1004** — Entorno incorrecto. Se ha usado una clave de pruebas contra producción o
al revés. Estado HTTP 401. Comprueba el prefijo de la clave.

**ERR-1010** — Permisos insuficientes. La clave es válida pero no tiene alcance sobre
el recurso solicitado. Estado HTTP 403. Revisa los permisos asignados a la clave en el
panel; ampliarlos no requiere emitir una clave nueva.

## Errores de validación (serie 4xxx)

**ERR-4001** — Cuerpo de la petición mal formado. El JSON no se puede interpretar.
Estado HTTP 400. Suele deberse a una coma sobrante o a una codificación distinta de
UTF-8.

**ERR-4002** — Campo obligatorio ausente. El campo concreto se indica en la propiedad
`campo` de la respuesta. Estado HTTP 400.

**ERR-4008** — Referencia externa duplicada. Ya existe una expedición con esa
referencia en la cuenta. Estado HTTP 409. No es un fallo: es la protección que hace
seguros los reintentos. Consulta la expedición existente en lugar de crear otra.

**ERR-4012** — Peso declarado fuera de rango. El peso de la expedición debe estar
comprendido entre un gramo y treinta y dos kilogramos. Estado HTTP 400. El error
**ERR-4012** aparece casi siempre por enviar el peso en kilogramos cuando la API lo
espera en gramos: un paquete de dos kilos declarado como `2` se interpreta como dos
gramos y no supera la validación mínima. Multiplica por mil antes de enviar.

**ERR-4013** — Dimensiones fuera de rango. Alguna dimensión supera los dos mil
milímetros o la suma de las tres excede el límite del transportista. Estado HTTP 400.

**ERR-4020** — Código postal no cubierto. El destino no pertenece a ninguna zona de
reparto activa. Estado HTTP 422. Consulta el mapa de cobertura antes de ofrecer el
servicio al cliente final.

**ERR-4031** — Cancelación no permitida en el estado actual. La expedición ya está en
tránsito. Estado HTTP 409. Tramita una devolución en lugar de una cancelación.

**ERR-4040** — Recurso no encontrado. El identificador no existe o pertenece a otra
cuenta. Estado HTTP 404. Por diseño no se distingue entre ambos casos, para no revelar
la existencia de recursos ajenos.

## Errores de infraestructura (serie 5xxx)

**ERR-5001** — Error interno no clasificado. Estado HTTP 500. Reintenta con espera
exponencial. Si persiste más de cinco minutos, abre un ticket adjuntando el
identificador de correlación que acompaña a la respuesta.

**ERR-5010** — Dependencia de almacén no disponible. El sistema de gestión de almacén
no responde. Estado HTTP 503. Las consultas siguen funcionando; las creaciones se
rechazan. Reintenta pasados unos minutos.

**ERR-5021** — Tiempo de espera agotado contra el transportista. La consulta de tarifas
o el alta en el sistema del transportista no respondió dentro del margen. Estado HTTP
504. El error **ERR-5021** no implica que la expedición no se haya creado: consulta por
referencia externa antes de reintentar, para no generar un duplicado innecesario.

**ERR-5030** — Servicio en mantenimiento programado. Estado HTTP 503. Coincide con las
ventanas de mantenimiento publicadas. La cabecera `Retry-After` indica cuándo volver.

## Cómo tratar los errores en una integración

Los errores de la serie 1xxx nunca deben reintentarse de forma automática: la petición
volverá a fallar hasta que se corrija la credencial. Registrarlos y alertar es la
respuesta correcta.

Los de la serie 4xxx tampoco deben reintentarse sin cambios, con la excepción de
ERR-4008, donde el reintento es innecesario porque la operación previa ya tuvo éxito.

Los de la serie 5xxx sí admiten reintento con espera exponencial y aleatorización. Se
recomienda un máximo de cinco intentos y un tope de sesenta segundos entre ellos, junto
a un interruptor que abra el circuito si la tasa de fallo se mantiene alta durante más
de un minuto.

## Errores del canal de webhooks

Los identificadores de la serie 6xxx no los devuelve la API a quien la llama, sino que
se registran en el panel de integraciones cuando falla la entrega de un webhook. Sirven
para diagnosticar por qué una notificación no llegó.

**ERR-6001** — Destino inalcanzable. No se pudo establecer conexión con la URL
configurada. Revisa que el dominio resuelva y que el servicio esté publicado.

**ERR-6002** — Certificado TLS no válido. El certificado del destino ha caducado, no
corresponde al dominio o lo emite una autoridad no reconocida. No se admiten
certificados autofirmados en producción.

**ERR-6003** — Tiempo de espera agotado. El destino no respondió dentro de los cinco
segundos. Es con diferencia el fallo más frecuente y casi siempre indica que la
integración procesa el evento de forma síncrona en lugar de encolarlo.

**ERR-6004** — Respuesta con estado de error. El destino respondió, pero con un estado
distinto de 2xx. El panel conserva el estado y el cuerpo recibido para facilitar el
diagnóstico.

**ERR-6010** — Firma rechazada por el emisor. El secreto compartido se rotó y la
configuración no se actualizó en ambos lados. Vuelve a generar el secreto desde el
panel y despliégalo en la integración.

## Identificadores de correlación

Toda respuesta, sea correcta o errónea, incluye la cabecera `X-Correlation-Id` con un
identificador único de esa petición. Ese identificador es la referencia que permite a
soporte localizar la traza completa en los registros internos.

Conviene registrarlo en el lado de la integración junto a cada error, porque sin él la
investigación de un fallo puntual ocurrido días atrás resulta mucho más lenta. Al abrir
un ticket, incluir el identificador de correlación, la marca de tiempo con zona horaria
y el identificador del error reduce el tiempo de diagnóstico de horas a minutos.

Los registros internos se conservan treinta días para las peticiones correctas y
noventa para las que terminaron en error de la serie 5xxx.
