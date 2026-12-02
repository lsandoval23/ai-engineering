# Política de Continuidad de Negocio

Esta política define cómo Nimbus Logística mantiene o restablece sus servicios ante un
suceso grave: la pérdida de un centro de datos, la caída prolongada de un proveedor, un
ataque que cifre sistemas internos o la indisponibilidad simultánea de buena parte de la
plantilla.

Se distingue del runbook de incidentes por su alcance. El runbook cubre el fallo
ordinario que el equipo de guardia resuelve en horas; esta política cubre el suceso que
desborda esa capacidad y obliga a decidir qué se sacrifica.

## Objetivos de recuperación

Para cada servicio se fijan dos objetivos. El objetivo de tiempo de recuperación es el
máximo que puede transcurrir hasta restablecerlo. El objetivo de punto de recuperación es
la cantidad máxima de información que se acepta perder, medida en tiempo.

Para el servicio central de enrutamiento, el objetivo de tiempo de recuperación es de
cuatro horas y el de punto de recuperación de quince minutos. Es el servicio más exigente
porque sin él no se crea ninguna expedición.

Para la interfaz de facturación, el objetivo de tiempo de recuperación es de veinticuatro
horas y el de punto de recuperación de una hora. La facturación admite un retraso que la
operativa no admite.

Para los paneles internos de análisis, el objetivo es de setenta y dos horas, sin
compromiso de punto de recuperación más allá de la copia diaria.

Estos objetivos son internos y más exigentes que los compromisos contractuales. La
diferencia es deliberada: el margen entre lo que se promete y lo que se persigue es lo
que absorbe un imprevisto sin convertirlo en un incumplimiento.

## Copias de seguridad

Las bases de datos se replican de forma continua a una segunda zona de disponibilidad, y
se respalda una copia completa diaria que se conserva treinta y cinco días. Las copias
mensuales se conservan trece meses.

Las copias se almacenan cifradas en una cuenta separada, con permisos de escritura pero
no de borrado, de modo que un acceso comprometido en la cuenta principal no pueda
destruirlas. Esta separación es la defensa concreta frente a un cifrado malicioso.

Una copia que no se ha restaurado nunca no es una copia, es una suposición. Por eso se
realiza una restauración de prueba mensual sobre un entorno aislado, y se mide y registra
el tiempo que tarda. Si ese tiempo se acerca al objetivo de recuperación, se trata como
un riesgo abierto.

## Escenarios previstos

La pérdida de una zona de disponibilidad se resuelve con la conmutación automática a la
zona secundaria. Está probada trimestralmente mediante un simulacro que retira la zona
principal en horario laboral y con aviso previo al equipo, pero sin aviso a clientes.

La pérdida completa de la región exige una reconstrucción en otra región a partir de las
copias, que es el escenario con el objetivo de cuatro horas. Se ensaya una vez al año.

La caída prolongada de un transportista no tiene solución técnica: se activa el
enrutamiento alternativo hacia los transportistas de respaldo contratados, con la
consiguiente comunicación comercial a los clientes afectados.

Un incidente de cifrado malicioso activa el protocolo específico: aislamiento inmediato
de la red afectada, restauración desde la copia inmutable más reciente anterior al
compromiso, y notificación a las autoridades competentes en los plazos legales.

La indisponibilidad de personal se cubre con la regla de dos personas: ninguna función
crítica puede depender de una sola persona, y la suplencia está nombrada por escrito.

## Activación y responsabilidades

La activación del plan la decide la persona responsable de plataforma o, en su ausencia,
la dirección técnica. Es una decisión explícita y registrada, no algo que ocurra por
deriva mientras se alarga un incidente ordinario.

Activado el plan, se constituye un comité reducido con una persona de plataforma, una de
soporte, una de comunicación y una de dirección. El comité se reúne cada hora mientras
dure la situación.

Las decisiones que el comité puede tomar sin consulta adicional incluyen degradar
funcionalidades no esenciales, suspender los despliegues ordinarios, y comunicar a
clientes una estimación de restablecimiento.

## Pruebas y revisión

El plan se revisa anualmente y siempre después de cualquier activación real. La revisión
incluye una comprobación de que los objetivos siguen correspondiendo a la realidad del
negocio, que es la parte que más suele quedar desactualizada.

Los simulacros se planifican con un calendario anual publicado y sus resultados se
documentan con el mismo formato que un análisis posterior de incidente, incluidas las
acciones correctoras con persona responsable y fecha.

Un simulacro que sale perfecto a la primera suele indicar que era demasiado fácil, no que
el plan sea sólido.
