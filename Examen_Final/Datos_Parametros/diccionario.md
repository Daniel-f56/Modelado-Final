# Diccionario de datos (salidas)

## vehiculos_red.csv / muestra_vehiculos_red.csv
- `id`: identificador del vehículo.
- `categoria`: auto, moto o buseta.
- `origen_entrada`: nodo de entrada (A, C, E, G, H).
- `t_generado_s`: tiempo de generación [s].
- `t_entrada_red_s`: tiempo de entrada a la red [s].
- `t_salida_s`: tiempo de salida [s].
- `distancia_interna_m`: distancia recorrida dentro de la red [m].
- `tiempo_recorrido_s`: tiempo de recorrido [s].
- `ruta`: tramos recorridos (separados por " -> ").

## colas_red.csv
- Variables por intervalo de tiempo y nodo: longitud de cola [m], número de vehículos en cola, velocidad media.

## resumen_red.json
- `generados`, `salidos`, `en_red`, `en_espera_entrada`.
- `tiempo_recorrido_medio_s`, `velocidad_promedio_kmh`.
- `cola_max_m`, `cola_max_vehiculos`, `cola_mediana_m`.
- `generados_por_nodo`, `salidos_por_nodo`.