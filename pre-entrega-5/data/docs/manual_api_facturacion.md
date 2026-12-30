# Manual de la API de Facturación

La API de Facturación expone la información económica asociada a las expediciones:
tarifas aplicadas, facturas emitidas, notas de crédito y conciliación de pagos. Es una
interfaz distinta de la de envíos, con su propio ciclo de versiones, y está disponible
en `https://api.nimbus.example/facturacion/v1`.

Comparte con el resto de la plataforma el formato de las respuestas: JSON en UTF-8,
fechas en ISO 8601 con zona horaria e importes en céntimos como enteros. Los importes
nunca se expresan en coma flotante, porque el redondeo binario introduce diferencias de
un céntimo que en una conciliación mensual se acumulan y obligan a cuadrar a mano.

## Autenticación

La autenticación usa la cabecera `X-Billing-Key`, distinta de la que emplea la interfaz
de envíos. Son dos sistemas de claves separados: una clave de envíos no sirve aquí y
devuelve un error de autenticación aunque pertenezca a la misma cuenta.

La separación es deliberada. La información económica tiene un perímetro de acceso más
estrecho que la operativa, y muchas integraciones necesitan crear expediciones sin ver
jamás una tarifa. Emitir dos claves permite dar a cada sistema exactamente lo que
necesita.

Las claves de facturación se generan desde el panel, en un apartado distinto al de las
claves de envíos, y requieren que la persona tenga el rol financiero asignado. Caducan a
los dieciocho meses y el aviso de renovación se envía con treinta días de antelación.

Solo se admiten dos claves activas por cuenta de forma simultánea, para que la rotación
sea posible sin interrupción pero el inventario de credenciales no crezca sin control.

## Consulta de tarifas

`GET /facturacion/v1/tarifas` devuelve el cuadro de tarifas vigente para la cuenta,
desglosado por zona de destino y tramo de peso. Admite un parámetro `fecha` para
consultar el cuadro que estaba vigente en un momento pasado, lo que resulta necesario al
revisar una factura antigua.

`POST /facturacion/v1/tarifas/simular` calcula el importe de una expedición hipotética
sin crearla. Recibe origen, destino, peso y dimensiones, y devuelve el desglose entre
porte base, recargos aplicables e impuestos. Es la llamada recomendada para mostrar un
precio al cliente final antes de confirmar el envío.

La simulación no reserva capacidad ni fija el precio. Entre la simulación y la creación
real puede cambiar el cuadro de tarifas, aunque en la práctica los cuadros se revisan
trimestralmente y los cambios se comunican con un mes de antelación.

Los recargos por combustible se recalculan mensualmente y se publican el día veinticinco
del mes anterior a su aplicación.

## Facturas

`GET /facturacion/v1/facturas` lista las facturas emitidas, con filtros por periodo y
por estado. La paginación es por cursor, igual que en la interfaz de envíos, con un
tamaño de página por defecto de veinticinco y un máximo de cien.

`GET /facturacion/v1/facturas/{id}` devuelve el detalle de una factura, incluidas todas
las líneas y la referencia de cada expedición facturada. Una factura con varios miles de
líneas se devuelve paginada dentro del propio detalle.

`GET /facturacion/v1/facturas/{id}/pdf` descarga el documento en formato PDF. La
respuesta es un enlace temporal válido durante quince minutos, no el binario en el
cuerpo, para no penalizar el tiempo de respuesta de la llamada.

Las facturas se emiten mensualmente, el primer día laborable del mes siguiente al
periodo facturado, y quedan disponibles en la interfaz en las veinticuatro horas
siguientes a su emisión.

## Notas de crédito y conciliación

Una nota de crédito corrige una factura ya emitida. Se consulta en
`GET /facturacion/v1/notas-credito` y siempre referencia la factura que corrige: no
existen notas de crédito sueltas.

Los motivos posibles son la incidencia de entrega reconocida, el error de tarificación y
el crédito por incumplimiento del acuerdo de nivel de servicio. Este último se genera
tras la solicitud correspondiente y no de forma automática.

`GET /facturacion/v1/movimientos` devuelve el extracto de la cuenta: facturas, notas de
crédito y pagos registrados, ordenados por fecha. Es el endpoint que conviene usar para
conciliar contra la contabilidad propia, porque suma cero cuando todo está cuadrado.

La conciliación automática compara el extracto con los pagos recibidos y marca las
diferencias. Cualquier discrepancia superior a un euro genera una alerta al contacto
financiero de la cuenta.

## Límites y errores

Los límites de uso son más bajos que los de la interfaz de envíos: ciento veinte
peticiones por minuto y clave, y veinte por minuto en los endpoints de descarga de
documentos, que son considerablemente más costosos de servir.

Las cabeceras de límite son las mismas del resto de la plataforma, y el comportamiento
ante un rechazo también: espera exponencial con aleatorización, sin reintentar de
inmediato.

Los identificadores de error siguen el catálogo general, con una familia propia de la
serie 7xxx para los casos específicamente económicos: factura inexistente, periodo aún
no cerrado, y solicitud de nota de crédito fuera del plazo de treinta días.
