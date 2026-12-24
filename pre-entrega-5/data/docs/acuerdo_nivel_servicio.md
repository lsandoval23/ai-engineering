# Acuerdo de Nivel de Servicio (SLA)

Este documento recoge los compromisos de servicio que Nimbus Logística asume frente a
sus clientes de integración: qué se garantiza, cómo se mide, qué ocurre cuando no se
cumple y qué queda fuera. Es el contrato de referencia y prevalece sobre cualquier
descripción comercial.

El **SLA** se aplica por cuenta y por mes natural. Los compromisos que siguen
corresponden al plan Empresa; los planes Básico y Profesional tienen umbrales propios
recogidos en sus anexos respectivos.

## Disponibilidad comprometida

Se garantiza una disponibilidad mensual del **99,9 %** para los endpoints de consulta y
creación de la API. Ese porcentaje equivale a un margen aproximado de cuarenta y tres
minutos de indisponibilidad al mes.

La disponibilidad se mide desde tres sondas externas situadas en regiones distintas,
con una comprobación por minuto. Un minuto se contabiliza como no disponible cuando al
menos dos de las tres sondas registran un fallo o un tiempo de respuesta superior a
diez segundos. El informe mensual de disponibilidad está publicado en el panel de
cliente y es la fuente de verdad ante cualquier discrepancia.

El panel de estado público refleja la situación en tiempo real y conserva el histórico
de los últimos veinticuatro meses. Los periodos de mantenimiento programado y
comunicado con antelación suficiente no computan como indisponibilidad.

## Tiempos de respuesta

Los tiempos comprometidos se cuentan desde que el caso queda registrado en el sistema
de soporte, no desde que ocurre el problema.

Para una caída total del servicio, el tiempo de respuesta comprometido es de **quince
minutos**, las veinticuatro horas del día, todos los días del año. El objetivo de
restablecimiento en ese supuesto es de cuatro horas.

Para una degradación grave con vía alternativa disponible, el tiempo de respuesta
comprometido es de una hora en horario laboral, con un objetivo de restablecimiento de
un día laborable.

Para las consultas ordinarias y los fallos sin impacto en la operativa, el compromiso
es de un día laborable para la primera respuesta y de cinco días laborables para la
resolución o para una fecha planificada.

Conviene distinguir el tiempo de respuesta del tiempo de resolución. El primero es un
compromiso firme y medible; el segundo es un objetivo, porque la duración real de una
reparación no siempre depende de Nimbus Logística.

Además se compromete un rendimiento de la API: la latencia en el percentil noventa y
cinco se mantiene por debajo de trescientos milisegundos para las consultas y por
debajo de ochocientos para las creaciones, medida en el perímetro del servicio y
excluyendo el tiempo de red del cliente.

## Penalizaciones

El incumplimiento del compromiso de disponibilidad da derecho a un **crédito de
servicio**, que se aplica como descuento sobre la factura del mes siguiente.

La escala es la siguiente. Entre el 99,0 % y el 99,9 % de disponibilidad, el crédito de
servicio es del diez por ciento de la cuota mensual. Entre el 95,0 % y el 99,0 %, del
veinticinco por ciento. Por debajo del 95,0 %, del cincuenta por ciento.

El crédito de servicio se solicita dentro de los treinta días naturales siguientes al
cierre del mes afectado, aportando la referencia del incidente. No se aplica de oficio.
El crédito es la única compensación prevista por incumplimiento de disponibilidad y no
es canjeable por dinero.

Si la disponibilidad queda por debajo del 95,0 % durante tres meses consecutivos, el
cliente puede resolver el contrato sin penalización y con devolución proporcional de lo
abonado por adelantado.

## Exclusiones

No computan como indisponibilidad ni dan derecho a crédito de servicio los siguientes
supuestos.

El mantenimiento programado comunicado con al menos setenta y dos horas de antelación,
dentro de la ventana publicada.

Los fallos atribuibles a la integración del cliente: credenciales caducadas, superación
de los límites de uso, peticiones mal formadas o versiones de la API ya retiradas tras
el periodo de aviso.

Las interrupciones causadas por terceros fuera del control razonable de Nimbus
Logística, incluidos los operadores de red del cliente y los sistemas de los
transportistas, siempre que exista una vía alternativa documentada.

Los entornos de pruebas, que se prestan tal cual y sin compromiso de disponibilidad de
ningún tipo.

Los supuestos de fuerza mayor, entendidos en el sentido estricto y no como una cláusula
general de exoneración.

## Revisión

El SLA se revisa anualmente. Cualquier modificación que reduzca los compromisos
requiere un preaviso de noventa días y da derecho al cliente a resolver el contrato sin
penalización durante ese plazo. Las mejoras se aplican de forma inmediata y no
requieren aceptación.

## Soporte y canales

El canal de soporte depende de la severidad y del plan contratado, y usar el canal que
corresponde es lo que activa el compromiso de tiempo de respuesta.

Para una caída total del servicio, el canal es el teléfono de guardia publicado en el
panel de cliente. Un aviso de caída total enviado únicamente por correo no activa el
compromiso de quince minutos, porque el correo no despierta a nadie de madrugada. Esta
es la confusión más frecuente y la que más reclamaciones genera.

Para una degradación grave, el canal es el formulario de soporte con la severidad
marcada como alta, que genera una alerta inmediata en horario laboral.

Para consultas ordinarias, incidencias sin impacto y peticiones de cambio, el canal es
el formulario de soporte ordinario o el correo de la cuenta asignada.

Cada cliente del plan Empresa tiene asignada una persona de referencia técnica, que
participa en la revisión trimestral del servicio y es el punto de contacto para las
peticiones que no encajan en el circuito ordinario. No es un canal de incidencias: un
mensaje directo a esa persona fuera de su horario no activa ningún compromiso.

## Revisión trimestral del servicio

Cada trimestre se celebra una reunión de revisión con los clientes del plan Empresa, de
una hora, en la que se repasan cuatro puntos.

La disponibilidad real frente a la comprometida, con el detalle de cada periodo de
indisponibilidad y su causa.

Los incidentes abiertos en el trimestre, su duración y las acciones correctoras
derivadas, incluidas las que siguen pendientes.

El consumo frente a los límites de uso contratados, con una proyección a seis meses que
permita anticipar una ampliación antes de empezar a recibir rechazos.

Las novedades previstas en la API, en especial cualquier retirada de funcionalidad, que
se comunica siempre con al menos seis meses de antelación además de anunciarse en esta
reunión.

El acta se envía dentro de los cinco días laborables siguientes e incluye los
compromisos adquiridos por ambas partes con fecha.
