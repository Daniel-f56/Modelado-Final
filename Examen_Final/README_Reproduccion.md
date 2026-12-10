# Microsimulación del corredor vial de Ocaña

Modelo de microsimulación (Python) del corredor Parque San Agustín – Parque Central (Ocaña), con visualizador web en tiempo real.

## 1. Herramienta y versión

- Python **3.14.1** (probado; se espera 3.10+).
- Bibliotecas: `numpy 2.4.4`, `matplotlib 3.10.9`, `pytest 9.2.0`.
- Sin servicios externos ni base de datos.

## 2. Requisitos

- Python 3.10 o superior instalado y disponible como `py` (o `python`).
- `pip` para instalar dependencias.
- Navegador web moderno (para el visualizador).

## 3. Instalación o apertura

```bash
cd C:\Proyectos\Modelo_Fuente
pip install -r requirements.txt
```

Nota: el entorno `.venv` del repositorio no incluye `numpy`. Use el Python del sistema (`py`) o instale las dependencias en su entorno.

## 4. Comando o procedimiento de ejecución

### Escenario principal (red completa)

```bash
py ejecutar_visual.py --puerto 8050 --no-browser
```

Luego abra `http://127.0.0.1:8050` y pulse **"Ejecutar todo"** (o envíe `POST /api/run_all`). La simulación corre hasta el final (3900 s simulados).

Alternativa por consola (sin navegador):

```bash
py -c "import sys; sys.path.insert(0,'.'); from modelo import SimulacionRed, cargar_config_red, resumir_red; c=cargar_config_red('configuracion/red_ocana.json'); s=SimulacionRed(c,semilla=42); 
while s.t < s.duracion-1e-12: s.paso(); print(resumir_red(s,s.res))"
```

### Verificación de las 9 pruebas

```bash
py ejecutar_verificacion.py
```

Genera `../Pruebas_Verificacion/resultados_pruebas.csv`.

### Corrida base (modelo de un tramo)

```bash
py ejecutar_corrida.py
```

Genera archivos en `../Experimentos_Resultados/resultados_sin_editar/corrida_base/`.

### Configuración reducida (aula, sin recursos pesados)

```bash
py ejecutar_visual.py --config configuracion/red_reducida.json --puerto 8050 --no-browser
```

## 5. Estructura de archivos

```
Modelo_Fuente/
├── configuracion/
│   ├── base.json              # modelo de un tramo
│   ├── red_ocana.json         # red completa (escenario principal)
│   └── red_reducida.json      # configuración reducida para aula
├── modelo/
│   ├── config.py              # carga y validación de configuración
│   ├── simulacion.py          # simulación de un tramo (Gipps)
│   ├── red.py                 # simulación de la red
│   ├── graficas.py            # diagramas espacio-tiempo y colas
│   └── verificacion.py        # 9 pruebas de verificación
├── tests/
│   └── test_red.py            # 20 pruebas automatizadas
├── visualizador/
│   ├── index.html, app.js, styles.css
├── ejecutar_corrida.py
├── ejecutar_verificacion.py
├── ejecutar_visual.py
├── variacion_flujo.py
└── requirements.txt
```

## 6. Datos / configuración de entrada

- `configuracion/red_ocana.json`: nodos A0, A, B, C, C0, D, E, F, tramos, accesos, salidas, semáforos, demanda, composición vehicular, categorías y parámetros de Gipps.
- Composición definitiva: auto 41 %, moto 52 %, buseta 7 %.
- Flujo hora pico: corredor 2400 veh/h, red 4000 veh/h.
- Velocidades deseadas: auto 8,33 m/s (30 km/h), moto 11,11 m/s (40 km/h), buseta 6,94 m/s (25 km/h).

## 7. Semilla

- Semilla por defecto: **42** (`simulacion.semilla` en el JSON).
- Para reproducir exactamente, use la misma semilla y la misma configuración.

## 8. Tiempo aproximado

- Corrida completa de la red (3900 s simulados): ~4 s reales.
- Verificación (9 pruebas): ~85 s reales.
- Configuración reducida (300 s simulados): < 1 s real.

## 9. Salida esperada

- Red: `salidos` ≈ 3968 vehículos, tiempo de recorrido medio ≈ 92,5 s, velocidad promedio ≈ 10,8 km/h (semilla 42).
- Verificación: las 9 pruebas deben marcar **"Cumple"**.
- Pruebas automatizadas: `20 passed`.

## 10. Ubicación de resultados

- Visualizador / exportación: `../Experimentos_Resultados/resultados_sin_editar/corrida_red/` (`vehiculos_red.csv`, `colas_red.csv`, `resumen_red.json`, `config_red_usada.json`).
- Verificación: `../Pruebas_Verificacion/resultados_pruebas.csv`.
- Corrida base: `../Experimentos_Resultados/resultados_sin_editar/corrida_base/`.
- Comparación de corridas en navegador: `localStorage` (clave `ocana_corridas_v1`), exportación CSV `comparacion_corridas_<fecha>.csv`.

## 11. Problemas conocidos

- El `.venv` del repositorio no tiene `numpy`; use el Python del sistema.
- El puerto 8050 puede estar ocupado por un servidor anterior; use otro puerto con `--puerto`.
- Las clics sintéticos del navegador no siempre disparan los manejadores; use `element.click()` si automatiza.
- La pantalla completa usa CSS (no la API Fullscreen del navegador).

## 12. Procedimiento para reproducir una figura o tabla principal

### Tabla de verificación (T1–T9)

```bash
py ejecutar_verificacion.py
```

Abra `../Pruebas_Verificacion/resultados_pruebas.csv`.

### Figura / tabla de resultados de la red

1. `py ejecutar_visual.py --puerto 8050 --no-browser`
2. Abra `http://127.0.0.1:8050`.
3. Pulse **"Ejecutar todo"**.
4. Revise las tablas y gráficas de resultados; use **"Exportar CSV"** para guardar `vehiculos_red.csv` y `colas_red.csv`.

### Pruebas automatizadas

```bash
py -m pytest -q
```