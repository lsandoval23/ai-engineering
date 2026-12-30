# Guía de Integración para Clientes

Esta guía acompaña a una empresa cliente desde la firma del contrato hasta el primer envío
real creado por su propio sistema. Describe las fases, quién interviene en cada una y qué
se espera de ambas partes. Los detalles de cada llamada están en los manuales de las
interfaces; aquí se describe el camino.

La duración habitual del proceso completo es de tres a seis semanas, casi siempre marcada
por la disponibilidad del equipo técnico del cliente y no por la plataforma.

## Fase 1: preparación

Tras la firma, el equipo comercial abre la cuenta y designa a la persona de referencia
técnica que acompañará la integración. En paralelo, el cliente designa a su interlocutor
técnico, que es quien recibirá los accesos.

Se celebra una reunión inicial de una hora en la que se repasan el volumen esperado, los
países de destino, los sistemas de origen del cliente y el calendario deseado. De esa
reunión sale un plan con fechas tentativas.

El cliente recibe el acceso al panel con un usuario de administración y las credenciales
del entorno de pruebas. El entorno de pruebas está disponible desde el primer día y no
tiene coste asociado ni límite de uso más allá del técnico.

## Fase 2: desarrollo contra pruebas

El cliente desarrolla contra el entorno de pruebas, cuyos datos son ficticios y se
reinician cada domingo. Las expediciones creadas allí no generan movimiento físico ni
facturación.

El orden recomendado de implementación es: autenticación, creación de una expedición
sencilla, consulta de su estado, manejo de errores y, por último, notificaciones. Dejar el
manejo de errores para el final es el patrón que más retrasos provoca, porque obliga a
rehacer la capa de cliente entera.

Conviene implementar desde el principio el uso de la referencia externa propia como clave
de idempotencia. Es el mecanismo que hace seguros los reintentos y evita duplicados en
producción, y añadirlo después implica revisar toda la lógica de reintento.

La persona de referencia técnica mantiene un canal compartido con el equipo del cliente
durante toda esta fase y responde en horario laboral.

## Fase 3: validación

Antes de pasar a producción se ejecuta una lista de comprobación conjunta. No es un
trámite: cada punto corresponde a un fallo que alguna integración ha sufrido en
producción.

Se comprueba que la integración maneja correctamente los errores de validación sin
reintentar, que aplica espera exponencial ante los errores de infraestructura, y que no
reintenta de forma automática ante un error de autenticación.

Se comprueba que verifica la firma de los webhooks antes de procesarlos, que responde en
menos de cinco segundos y que procesa de forma asíncrona.

Se comprueba que tolera la llegada de notificaciones desordenadas y repetidas, apoyándose
en la marca de tiempo y en el identificador único del evento.

Se comprueba que las credenciales no están escritas en el código y que existe un
procedimiento de rotación.

Se realiza por último una prueba de carga acordada, habitualmente el triple del volumen
punta esperado, contra el entorno de pruebas.

## Fase 4: puesta en producción

La activación en producción se programa de común acuerdo, preferentemente un martes o un
miércoles por la mañana, nunca un viernes ni la víspera de un festivo.

Se emiten las claves de producción, que el cliente despliega en su sistema. Las claves de
pruebas siguen activas y no se revocan: son necesarias para el mantenimiento posterior.

La primera semana se opera en modo acompañado. La persona de referencia técnica revisa
diariamente los registros de la cuenta y avisa de forma proactiva de cualquier patrón
anómalo, sin esperar a que el cliente lo detecte.

Se recomienda empezar con un porcentaje reducido del volumen real, en torno al diez por
ciento, y aumentarlo a lo largo de la semana. Una integración que arranca al cien por cien
convierte cualquier error pequeño en un incidente grande.

## Después de la puesta en marcha

A las dos semanas se celebra una reunión de cierre en la que se revisan los errores
registrados, el consumo frente a los límites contratados y las dudas pendientes.

La cuenta pasa entonces al régimen ordinario: soporte por los canales generales y, en el
plan Empresa, revisión trimestral del servicio con la persona de referencia técnica.

Los cambios posteriores en la integración no requieren repetir el proceso, pero se
recomienda avisar cuando impliquen un aumento de volumen superior al cincuenta por ciento,
para revisar los límites antes de que empiecen a rechazarse peticiones.

## Errores frecuentes

Enviar el peso en kilogramos cuando la interfaz lo espera en gramos es, con diferencia, el
fallo más repetido en las primeras semanas.

Generar una referencia externa aleatoria en cada reintento anula la protección contra
duplicados y produce expediciones repetidas.

Procesar los webhooks de forma síncrona provoca tiempos de espera agotados y, con ellos,
reintentos que el sistema del cliente interpreta como eventos nuevos.

Usar una sola clave para todas las integraciones obliga a interrumpirlas todas cuando hay
que rotarla.
