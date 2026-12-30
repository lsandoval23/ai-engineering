# Guía de Despliegue de Nimbus Core

**Nimbus Core** es el servicio central de la plataforma: resuelve el enrutamiento de
expediciones, mantiene la máquina de estados de cada envío y publica los eventos que
consumen el resto de servicios. Por su posición, cualquier despliegue de **Nimbus
Core** afecta a toda la plataforma, y por eso su procedimiento es más estricto que el
del resto de componentes.

Esta guía describe los entornos, el procedimiento de despliegue, el mecanismo de
reversión y las ventanas de mantenimiento. Está dirigida al equipo de plataforma y a
cualquier persona de guardia que pueda necesitar intervenir.

## Entornos

Existen tres entornos permanentes. **Desarrollo** recibe cada fusión a la rama
principal de forma automática y no ofrece garantía de estabilidad. **Preproducción**
replica la topología de producción con datos anonimizados y es donde se validan las
migraciones de esquema. **Producción** atiende el tráfico real.

Preproducción se sincroniza con un volcado anonimizado de producción cada domingo por
la noche. Los datos de prueba que se creen a mano se pierden en esa sincronización, de
modo que nada que deba conservarse debería vivir únicamente allí.

Cada entorno tiene su propio conjunto de credenciales y su propia clave de la API. No
existe ninguna ruta de red entre preproducción y producción: un servicio desplegado en
preproducción no puede alcanzar la base de datos productiva ni por error ni a
propósito.

## La herramienta nimbusctl

Los despliegues se realizan con la herramienta de línea de comandos **`nimbusctl`**,
que envuelve las llamadas al orquestador y aplica las comprobaciones previas
obligatorias.

`nimbusctl` verifica, antes de tocar nada, que la imagen que se pretende desplegar
exista en el registro y esté firmada, que las migraciones pendientes sean compatibles
hacia atrás, que la persona que ejecuta el comando tenga permiso sobre el entorno de
destino, y que no haya otro despliegue en curso sobre el mismo servicio. Si alguna
comprobación falla, el comando se detiene sin haber aplicado ningún cambio.

El comando habitual es `nimbusctl deploy core --version <etiqueta> --entorno
<destino>`. La etiqueta debe ser una versión publicada; **`nimbusctl`** rechaza
desplegar una imagen construida desde una rama sin fusionar salvo en desarrollo.

`nimbusctl status core` muestra la versión activa en cada entorno, el porcentaje de
tráfico que recibe cada revisión y el tiempo transcurrido desde el último cambio.

## Procedimiento de despliegue

El despliegue a producción es progresivo. La revisión nueva se publica primero como
**canary**, recibiendo un cinco por ciento del tráfico durante quince minutos. Durante
esa fase se vigilan cuatro señales: tasa de error HTTP 5xx, latencia en el percentil
noventa y nueve, retraso de consumo en la cola de eventos y uso de memoria.

Si las cuatro señales se mantienen dentro de sus umbrales, el reparto pasa al
veinticinco por ciento durante otros quince minutos, después al cincuenta y finalmente
al cien. El proceso completo dura en torno a una hora y `nimbusctl` lo conduce sin
intervención manual mientras no haya alertas.

Cualquier alerta durante la fase **canary** detiene la progresión automáticamente y
devuelve el tráfico a la revisión anterior. No hace falta que nadie intervenga para que
eso ocurra: la detención es el comportamiento por defecto ante la duda.

Las migraciones de esquema se despliegan siempre en dos pasos separados por al menos un
despliegue completo: primero el cambio compatible hacia atrás, después el código que lo
usa y, en una tercera entrega, la retirada de lo antiguo. Nunca se despliega una
migración destructiva en el mismo paso que el código que la necesita.

Todo despliegue a producción requiere una persona que lo ejecute y otra que lo
acompañe. Quien acompaña no teclea: vigila los paneles y tiene la responsabilidad
explícita de pedir la reversión si algo no le cuadra.

## Reversión

La reversión se ejecuta con `nimbusctl rollback core`, que devuelve el tráfico a la
revisión anterior conocida como buena. La operación tarda menos de dos minutos y no
requiere aprobación adicional: revertir es siempre una decisión segura y nunca se pide
justificación por haberlo hecho.

La reversión del código no revierte las migraciones de esquema. Ese es el motivo del
procedimiento en dos pasos descrito arriba: si cada migración es compatible hacia
atrás, la revisión anterior sigue funcionando sobre el esquema nuevo sin más.

Tras una reversión hay que abrir un parte de incidente aunque no haya habido impacto
visible para clientes. El objetivo es entender por qué la fase canary no bastó para
detectar el problema antes, no señalar a nadie.

## Ventanas de mantenimiento

Las operaciones que requieren indisponibilidad —migraciones destructivas,
actualizaciones del motor de base de datos, cambios de topología de red— se realizan en
la ventana de mantenimiento programada: **los domingos de 02:00 a 05:00**, hora
peninsular.

La ventana se comunica a clientes con setenta y dos horas de antelación a través del
panel de estado y por correo a los contactos técnicos registrados. Durante la ventana,
la API responde con el código de error de mantenimiento programado y la cabecera que
indica cuándo volver a intentarlo.

Fuera de esa ventana no se realizan despliegues con indisponibilidad. Los despliegues
progresivos ordinarios sí pueden hacerse en horario laboral, y de hecho es lo
recomendado: hay más gente disponible para reaccionar que a las tres de la madrugada.

Se evita desplegar los viernes por la tarde y la víspera de festivos. No es una
prohibición formal, pero quien lo haga debe asegurarse de que hay guardia informada y
disponible durante las horas siguientes.

## Indicadores y umbrales

Los umbrales que detienen una fase canary no son negociables durante el despliegue: se
acuerdan antes y se revisan trimestralmente, nunca en caliente para dejar pasar una
entrega concreta.

La tasa de error HTTP 5xx no puede superar el cero coma cinco por ciento de las
peticiones en la revisión nueva, ni duplicar la tasa de la revisión anterior en la misma
ventana, lo que resulte más restrictivo. La segunda condición importa porque un uno por
ciento de error puede ser normal en un momento de incidencia externa y anómalo en una
tarde tranquila.

La latencia en el percentil noventa y nueve no puede superar en más de un veinte por
ciento la de la revisión anterior. Se mide sobre la misma mezcla de tráfico, que el
reparto por porcentaje garantiza de forma natural.

El retraso de consumo en la cola de eventos no puede crecer de forma sostenida durante
más de cinco minutos. Un pico breve al arrancar las réplicas nuevas es esperable; una
pendiente positiva mantenida indica que la revisión nueva consume más despacio de lo que
produce el sistema.

El uso de memoria no puede superar el ochenta por ciento del límite asignado en régimen
estacionario. Este umbral detecta fugas que en preproducción no se manifiestan por falta
de volumen.

Todos los umbrales se evalúan sobre ventanas de cinco minutos, con un mínimo de mil
peticiones. Por debajo de ese volumen las señales son demasiado ruidosas para decidir, y
`nimbusctl` alarga la fase en lugar de progresar con datos insuficientes.

Los paneles correspondientes están enlazados desde la salida del propio comando de
despliegue, de modo que quien acompaña no tenga que buscarlos.
