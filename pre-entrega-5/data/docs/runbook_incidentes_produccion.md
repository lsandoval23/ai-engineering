# Runbook de Incidentes en Producción

Este runbook describe qué hacer cuando un servicio de Nimbus Logística falla en
producción: cómo clasificar lo que ocurre, a quién avisar, en qué orden, qué comunicar
hacia fuera y qué hacer después. Está pensado para leerse a las tres de la madrugada,
así que las decisiones están tomadas de antemano.

La primera regla es que nadie gestiona un incidente en solitario. La segunda es que
restablecer el servicio tiene prioridad sobre entender la causa: el diagnóstico puede
esperar, el servicio no.

## Clasificación de severidad

**SEV-1** es una caída total o una degradación que impide operar a la mayoría de
clientes: la API no responde, las expediciones no se crean, o hay pérdida o corrupción
de datos. Un **SEV-1** se atiende de inmediato a cualquier hora, en fin de semana y en
festivo.

**SEV-2** es una degradación grave que afecta a una parte de los clientes o a una
funcionalidad importante, con una vía alternativa disponible. Se atiende de inmediato
en horario laboral y a primera hora del día siguiente si ocurre de madrugada.

**SEV-3** es un fallo acotado, sin impacto en la operativa central: un informe que no
se genera, un panel que muestra datos desactualizados. Se trata como trabajo ordinario
y entra en la planificación del equipo.

Ante la duda entre dos niveles, se elige siempre el más grave. Bajar la severidad de un
incidente ya abierto es trivial; subirla treinta minutos tarde cuesta mucho más.

## A quién avisar y en qué orden

La detección puede venir de una alerta automática, de un aviso de soporte o de una
persona que se da cuenta por casualidad. El origen no cambia el procedimiento.

Lo primero, siempre, es avisar a la **guardia rotativa**. La **guardia rotativa** es un
turno semanal que cubre las veinticuatro horas y que se publica cada lunes en el canal
del equipo de plataforma y en el calendario compartido. Se contacta por el teléfono de
guardia, no por mensajería ni por correo: la mensajería no despierta a nadie.

Si la guardia no responde en diez minutos, se escala a la segunda persona del turno,
publicada en el mismo calendario. Si tampoco responde en otros diez minutos, se llama
directamente a la persona responsable de plataforma, a cualquier hora y sin pedir
disculpas por ello.

En un SEV-1, en paralelo al aviso a guardia, se abre el canal del incidente y se avisa
a la persona responsable de soporte para que prepare la comunicación externa. En un
SEV-2 el aviso a soporte puede esperar a que haya un diagnóstico preliminar.

Quien recibe el aviso asume el papel de coordinación hasta que lo entregue
explícitamente a otra persona. Coordinar no es arreglar: es mantener el relato de lo
que se sabe, decidir a quién más se llama y proteger a quien está investigando de las
interrupciones.

## Comunicación

En un SEV-1, el panel de estado público se actualiza dentro de los primeros quince
minutos, aunque todavía no se sepa la causa. El primer mensaje reconoce el problema,
indica qué está afectado y anuncia la siguiente actualización; no especula sobre causas
ni promete plazos de resolución.

Las actualizaciones posteriores se publican cada treinta minutos mientras el incidente
siga abierto, incluso cuando no haya novedades. Un "seguimos trabajando en ello" a la
hora prevista transmite control; el silencio, lo contrario.

La comunicación interna vive en el canal del incidente. Todo lo relevante se escribe
allí, incluidas las hipótesis descartadas, con marca de tiempo. Las conversaciones
paralelas por privado se resumen en el canal en cuanto terminan.

El cierre se comunica cuando el servicio está restablecido y verificado, no cuando se
cree que lo está. El mensaje de cierre indica la duración total y anuncia el análisis
posterior.

## Análisis posterior

Todo SEV-1 y todo SEV-2 requieren un análisis posterior escrito dentro de los cinco
días laborables siguientes. Lo redacta quien coordinó el incidente, con la ayuda de
quienes intervinieron.

El documento recoge la cronología con marcas de tiempo, el impacto medido en clientes
afectados y duración, la causa raíz, qué funcionó bien en la respuesta y qué no, y una
lista de acciones correctoras con persona responsable y fecha.

El análisis es explícitamente libre de culpa. Se describen sistemas y decisiones, no
personas: si alguien pudo ejecutar un comando destructivo sin una segunda confirmación,
el problema es la ausencia de la confirmación. Las acciones correctoras que solo
consisten en "tener más cuidado" no se aceptan, porque no cambian nada.

Las acciones correctoras entran en la planificación del equipo con la misma prioridad
que el trabajo comprometido con clientes. Se revisan mensualmente y las que llevan más
de un trimestre abiertas se elevan a la persona responsable del área.

## Primeras comprobaciones

Antes de formular hipótesis conviene recorrer una lista corta y fija. El orden importa:
va de lo más probable y barato de descartar a lo más costoso.

Primero, ¿ha cambiado algo? El noventa por ciento de los incidentes siguen a un cambio.
Revisa los despliegues de la última hora en todos los servicios, no solo en el que
parece fallar, y los cambios de configuración, que suelen olvidarse porque no pasan por
el mismo circuito que el código.

Segundo, ¿falla para todo el mundo o para una parte? Comprueba si el fallo afecta a
todas las regiones, a todos los clientes y a todos los endpoints. Un fallo parcial
apunta a una réplica concreta, a una zona de disponibilidad o a un cliente con un patrón
de uso particular.

Tercero, ¿qué dicen las dependencias? Revisa el estado de la base de datos, de la cola
de eventos, del sistema de almacén y de los transportistas. Una parte considerable de
lo que parece un fallo propio es la manifestación del fallo de un tercero.

Cuarto, ¿hay saturación? Comprueba conexiones a base de datos, memoria, espacio en disco
y profundidad de las colas. El disco lleno sigue siendo, año tras año, una de las causas
más frecuentes y una de las últimas que se miran.

Si las cuatro comprobaciones no señalan nada, se abre la investigación en profundidad y
se pide ayuda sin esperar más. Quince minutos sin avance con un SEV-1 abierto es
suficiente para llamar a otra persona.

La opción de revertir el último despliegue está disponible en todo momento y no requiere
haber entendido el problema. Ante un SEV-1 posterior a una entrega, revertir primero y
entender después es la conducta correcta.
