# Guía de Observabilidad de la Plataforma

Esta guía describe cómo se instrumenta y se vigila la plataforma de Nimbus Logística: qué
señales se recogen, dónde se consultan, cómo se define una alerta y qué se espera de un
servicio nuevo antes de considerarlo listo para producción.

La distinción de partida es entre vigilar y observar. Vigilar responde a preguntas
previstas de antemano, como si la tasa de error supera un umbral. Observar permite
responder preguntas que nadie anticipó, que son precisamente las que aparecen durante un
incidente de verdad.

## Las tres señales

Las métricas son series numéricas agregadas: peticiones por segundo, latencia por
percentil, uso de memoria, profundidad de cola. Son baratas de almacenar y permiten
retención larga, pero no explican un caso concreto.

Los registros son eventos textuales con contexto. Son caros en volumen y su retención es
corta, pero son lo único que permite reconstruir qué le pasó a una petición determinada.

Las trazas siguen una petición a través de todos los servicios que la atienden, con el
tiempo consumido en cada salto. Son la herramienta adecuada cuando la latencia total es
mala y no está claro qué componente la produce.

Las tres se enlazan por el identificador de correlación, que se genera en el perímetro y
se propaga a cada llamada interna. Desde una métrica anómala se llega a las trazas de ese
intervalo, y desde una traza a los registros de esa petición exacta.

## Convenciones de instrumentación

Todo servicio expone las cuatro señales de oro: tasa de peticiones, tasa de errores,
duración y saturación del recurso que primero se agota.

Los registros se emiten en formato estructurado, un objeto JSON por línea, nunca texto
libre. Un registro sin estructura no es consultable y su valor durante un incidente es
casi nulo.

Cada registro incluye obligatoriamente la marca de tiempo en UTC, el nivel, el nombre del
servicio, la versión desplegada y el identificador de correlación. La versión es lo que
permite comparar el comportamiento entre dos revisiones durante un despliegue progresivo.

Está prohibido registrar datos personales, credenciales, claves de aplicación o cuerpos
completos de peticiones. Para diagnosticar basta con los identificadores, y un registro con
una dirección de entrega dentro es una brecha de datos esperando a ocurrir.

Los niveles se usan con criterio: error para lo que requiere intervención humana, aviso
para lo anómalo que el sistema ha resuelto por sí mismo, e información para los hitos del
flujo. Registrar todo como error hace que nadie mire los errores.

## Retención y coste

Las métricas se conservan trece meses con resolución decreciente: un minuto durante siete
días, cinco minutos durante un mes y una hora después.

Los registros se conservan treinta días en el sistema consultable y un año en
almacenamiento frío, del que se recuperan bajo petición en unas horas.

Las trazas se muestrean. Se conserva el uno por ciento de las peticiones correctas y el
cien por cien de las que terminan en error o superan el percentil noventa y nueve de
latencia, que son las que interesan.

El coste de observabilidad se reparte por servicio y aparece en el informe mensual de
infraestructura. Un servicio cuyo volumen de registros crece de forma desproporcionada
recibe un aviso automático, casi siempre porque alguien dejó activo un registro de
depuración.

## Alertas

Una alerta debe corresponder a algo que una persona pueda y deba hacer al recibirla. Una
alerta que no tiene acción asociada es ruido, y el ruido entrena al equipo a ignorar el
canal.

Las alertas se definen sobre síntomas visibles para quien usa el servicio, no sobre causas
internas. Alertar sobre la tasa de error del extremo público es útil; alertar sobre el uso
de CPU de una réplica concreta casi nunca lo es.

Cada alerta lleva enlazado el procedimiento que hay que seguir. Una alerta sin
procedimiento se considera incompleta y no se despliega.

Las alertas se clasifican en dos niveles. Las que despiertan llaman al teléfono de guardia
y se reservan a lo que no puede esperar a mañana. Las que no despiertan generan una tarea
que se revisa en horario laboral.

Cada trimestre se revisan las alertas disparadas: las que nunca saltaron se cuestionan y
las que saltaron sin requerir acción se ajustan o se eliminan.

## Requisitos para un servicio nuevo

Antes de recibir tráfico de producción, un servicio debe exponer las cuatro señales de oro,
emitir registros estructurados con el identificador de correlación, propagar las trazas,
tener un panel con las señales que su procedimiento de guardia menciona, y al menos una
alerta sobre un síntoma visible.

La comprobación la realiza el equipo de plataforma en la revisión previa al primer
despliegue, y forma parte de la misma lista que verifica los umbrales del despliegue
progresivo.
