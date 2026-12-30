# Guía de Entornos de Pruebas

Esta guía describe los entornos no productivos de Nimbus Logística, para qué sirve cada
uno, qué datos contienen y qué garantías ofrecen. Complementa a la guía de despliegue,
que cubre el procedimiento; aquí se describe el terreno sobre el que ese procedimiento
opera.

La regla general es que un entorno no productivo nunca contiene datos personales reales.
Cualquier volcado procedente de producción pasa antes por el proceso de anonimización, sin
excepciones ni atajos para una prueba urgente.

## Entorno de desarrollo

Recibe cada fusión a la rama principal de forma automática, sin aprobación ni ventana. No
ofrece ninguna garantía de estabilidad y puede estar roto durante horas sin que nadie lo
considere un incidente.

Sus datos son sintéticos, generados por un script que crea un conjunto pequeño y
determinista: cincuenta clientes, mil expediciones y un cuadro de tarifas de ejemplo. El
script se ejecuta cada noche y reemplaza el contenido anterior.

Al ser determinista, cualquier persona del equipo obtiene el mismo conjunto y puede
reproducir un caso descrito por otra sin intercambiar volcados.

No conviene usar desarrollo para demostraciones a clientes. Para eso existe el entorno de
demostración, que sí tiene datos presentables y no cambia bajo los pies.

## Entorno de demostración

Contiene un conjunto de datos curado a mano, coherente y estable: nombres verosímiles,
expediciones en todos los estados posibles y un histórico de doce meses que permite
mostrar los paneles con contenido.

Se congela salvo petición expresa. Los cambios los aplica el equipo de producto, no el de
plataforma, y se anuncian con una semana de antelación.

La versión desplegada es siempre la última que llegó a producción, nunca la de la rama
principal, para que lo que se enseña coincida con lo que se puede vender.

## Entorno de preproducción

Replica la topología de producción: mismo número de servicios, misma configuración de
réplicas, mismos límites de recursos. Lo que no replica es la escala, porque mantener el
volumen completo costaría casi lo mismo que producción.

Es donde se validan las migraciones de esquema antes de aplicarlas en producción. Una
migración que no se ha ejecutado en preproducción sobre un volcado reciente no se aplica
en producción, sin discusión.

Los datos provienen de un volcado anonimizado de producción que se refresca cada domingo
por la noche. La anonimización sustituye nombres, direcciones, teléfonos y correos por
valores generados, manteniendo la forma y la distribución de longitudes para que los
casos límite sigan apareciendo.

Todo lo que se cree a mano en preproducción se pierde en el refresco semanal. Nada que
deba conservarse debería vivir únicamente allí, y esa es la causa más frecuente de
sorpresa los lunes por la mañana.

## Aislamiento entre entornos

No existe ninguna ruta de red entre preproducción y producción. Un servicio desplegado en
preproducción no puede alcanzar la base de datos productiva ni por error ni a propósito, y
el intento queda registrado como alerta de seguridad.

Cada entorno tiene sus propias credenciales, sus propias claves de aplicación y su propio
conjunto de secretos. Una clave de un entorno devuelve un error de autenticación en
cualquier otro, comprobación que evita la confusión más cara de todas.

Los correos salientes de los entornos no productivos se capturan en un buzón interno y
nunca llegan a destinatarios reales. Las notificaciones a webhooks sí salen, pero solo
hacia los destinos configurados por quien integra en su propio entorno de pruebas.

## Entornos efímeros

Cada rama con una solicitud de cambio abierta puede levantar un entorno efímero bajo
demanda, con su propia base de datos sembrada con el conjunto sintético de desarrollo.

Se crean con un comando y tardan unos ocho minutos en estar disponibles. Se destruyen
automáticamente al cerrar la solicitud de cambio, o a los siete días de inactividad, lo
que ocurra antes.

Son la forma recomendada de enseñar un cambio en curso a alguien de producto o de soporte
sin ocupar desarrollo ni esperar a una fusión.

Su coste se imputa al equipo que los levanta y aparece en el informe mensual de gasto de
infraestructura, no para reprochar nada sino para que el coste sea visible.

## Acceso

El acceso a desarrollo y a los entornos efímeros está incluido en el perfil técnico
ordinario y no requiere solicitud.

El acceso a preproducción requiere solicitud, porque aunque los datos estén anonimizados
su estructura sigue siendo la de producción. Se concede por perfil y se revisa en la
revisión trimestral general.

El acceso de escritura a demostración está restringido al equipo de producto.
