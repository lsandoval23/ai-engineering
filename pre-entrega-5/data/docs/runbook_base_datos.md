# Runbook de Base de Datos

Este runbook cubre las intervenciones sobre el motor de base de datos de la plataforma:
qué hacer ante saturación de conexiones, consultas lentas, retraso de replicación y
agotamiento de espacio. Está dirigido al equipo de plataforma y a quien esté de turno.

El motor es PostgreSQL, con una instancia primaria y dos réplicas de solo lectura, una
por zona de disponibilidad. Las lecturas analíticas van siempre a réplica; la primaria
atiende solo escrituras y lecturas que requieren consistencia inmediata.

## Saturación de conexiones

El síntoma es un aumento brusco de errores al abrir conexión y un crecimiento de la
latencia en todos los endpoints a la vez, no solo en los que tocan una tabla concreta.

Lo primero es mirar el número de conexiones activas frente al límite configurado. El
agrupador de conexiones mantiene un máximo por servicio, y la suma de todos ellos deja un
margen del veinte por ciento sobre el límite del motor; si ese margen desaparece, algún
servicio ha escalado el número de réplicas sin ajustar su cuota.

La causa más frecuente no es un exceso de tráfico sino una consulta lenta que retiene
conexiones. Mientras una consulta de treinta segundos ocupa su conexión, el agrupador no
puede reutilizarla y las peticiones se encolan.

La acción inmediata es identificar y cancelar las consultas con más de sesenta segundos
de ejecución. Cancelar una consulta de lectura es seguro; cancelar una escritura larga
requiere entender antes qué está haciendo, porque la reversión puede tardar más que la
propia consulta.

Si la saturación persiste tras cancelar, se reduce temporalmente la cuota de los
servicios no críticos para devolver margen a los que atienden tráfico de clientes.

## Consultas lentas

El registro de consultas lentas recoge todo lo que supera los quinientos milisegundos.
Se revisa semanalmente como trabajo ordinario, no solo durante los incidentes.

Ante una consulta lenta nueva, el orden de comprobación es: si cambió el plan de
ejecución, si faltan estadísticas actualizadas, si falta un índice, y por último si la
consulta es simplemente inadecuada para el volumen actual.

Un plan de ejecución que cambia de un día para otro sin que cambie la consulta suele
indicar estadísticas desactualizadas tras una carga masiva. Actualizarlas es barato y se
hace en caliente.

Crear un índice en producción se hace siempre en modo concurrente, que no bloquea
escrituras aunque tarde bastante más. Un índice creado en modo bloqueante sobre una tabla
grande deja el servicio detenido durante minutos.

No se añaden índices durante un incidente salvo que el índice sea la causa raíz
identificada. Un índice creado con prisas resuelve el síntoma de hoy y se convierte en
una sorpresa en la siguiente migración.

## Retraso de replicación

El retraso de replicación se vigila de forma continua y su umbral de alerta son treinta
segundos. Un retraso creciente significa que las réplicas devuelven datos antiguos, con
el efecto visible de que una expedición recién creada no aparece en el listado.

Las causas habituales son una escritura masiva en curso, una consulta muy larga en la
réplica que bloquea la aplicación de los cambios, o un problema de red entre zonas.

Mientras el retraso supere el umbral, conviene dirigir a la primaria las lecturas que el
cliente percibe como inmediatas. El cambio se hace por configuración y no requiere
despliegue.

Una réplica que acumula horas de retraso se reconstruye desde cero en lugar de esperar a
que alcance a la primaria, porque el tiempo de reconstrucción es predecible y el de
alcance no.

## Espacio en disco

El disco lleno sigue siendo una de las causas más frecuentes de caída y una de las
últimas que se revisan. La alerta salta al ochenta por ciento de ocupación, lo que da un
margen de días, no de horas.

Los tres consumidores habituales son el registro de escritura anticipada cuando una
réplica no consume, las tablas temporales de consultas analíticas mal acotadas, y la
retención de versiones antiguas de filas cuando el proceso de limpieza no avanza.

Antes de ampliar el disco conviene entender cuál de los tres es. Ampliar sin diagnosticar
compra unos días y repite el incidente.

El proceso de limpieza no avanza cuando existe una transacción abierta muy antigua.
Localizar y cerrar esa transacción libera espacio sin tocar nada más, y es la primera
comprobación.

## Mantenimiento

Las operaciones que requieren indisponibilidad del motor se realizan en la ventana de
mantenimiento general de la plataforma, coordinadas con el equipo de despliegue.

Las actualizaciones de versión menor se aplican primero a una réplica, se observan
durante una semana completa y solo después se promueven. Las de versión mayor requieren
un ensayo completo en preproducción con un volcado reciente de producción.

Toda intervención manual sobre la base de datos de producción se realiza a través del
bastión, queda grabada, y se anota en el canal del equipo antes de empezar, no después.
