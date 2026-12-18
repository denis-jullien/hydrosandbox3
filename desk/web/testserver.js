// server.js
import { WebSocketServer } from 'ws';

const wss = new WebSocketServer({ port: 8080 });

// ... (Paste the large CONFIG JSON object from your prompt here) ...
const config = {
    "8448": {
        "name": "PID Pitch",
        "subIndices": {
            "0": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 255,
                "lowLimit": 0,
                "name": "NrOfObjects"
            },
            "1": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "Kp"
            },
            "2": {
                "dataTypeCode": "REAL32",
                "highLimit": 1,
                "lowLimit": 0,
                "name": "Ki"
            },
            "3": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "Kd"
            }
        }
    },
    "8449": {
        "name": "PID Roll",
        "subIndices": {
            "0": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 255,
                "lowLimit": 0,
                "name": "NrOfObjects"
            },
            "1": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "PID P"
            },
            "2": {
                "dataTypeCode": "REAL32",
                "highLimit": 1,
                "lowLimit": 0,
                "name": "PID I"
            },
            "3": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "PID D"
            }
        }
    },
    "8450": {
        "name": "PID Alti",
        "subIndices": {
            "0": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 255,
                "lowLimit": 0,
                "name": "NrOfObjects"
            },
            "1": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "PID P"
            },
            "2": {
                "dataTypeCode": "REAL32",
                "highLimit": 1,
                "lowLimit": 0,
                "name": "PID I"
            },
            "3": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "PID D"
            }
        }
    },
    "8451": {
        "name": "Cons Alti",
        "subIndices": {
            "0": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 255,
                "lowLimit": 0,
                "name": "NrOfObjects"
            },
            "1": {
                "dataTypeCode": "REAL32",
                "highLimit": 2,
                "lowLimit": -2,
                "name": "Flight Height"
            },
            "2": {
                "dataTypeCode": "REAL32",
                "highLimit": 2,
                "lowLimit": -2,
                "name": "Base Height"
            }
        }
    },
    "8452": {
        "name": "Cons Attitude",
        "subIndices": {
            "0": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 255,
                "lowLimit": 0,
                "name": "NrOfObjects"
            },
            "1": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "Pitch Amplitude"
            },
            "2": {
                "dataTypeCode": "REAL32",
                "highLimit": 5,
                "lowLimit": -5,
                "name": "Pitch Offset"
            },
            "3": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "Pitch Coef"
            },
            "4": {
                "dataTypeCode": "REAL32",
                "highLimit": 10,
                "lowLimit": 0,
                "name": "Roll Amplitude"
            },
            "5": {
                "dataTypeCode": "REAL32",
                "highLimit": 5,
                "lowLimit": -5,
                "name": "Roll Offset"
            },
            "6": {
                "dataTypeCode": "REAL32",
                "highLimit": 3,
                "lowLimit": 0,
                "name": "Pitch Saturation Gain"
            }
        }
    },
    "8453": {
        "name": "Takeoff",
        "subIndices": {
            "0": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 255,
                "lowLimit": 0,
                "name": "NrOfObjects"
            },
            "1": {
                "dataTypeCode": "REAL32",
                "highLimit": 15,
                "lowLimit": 0,
                "name": "Speed Takeoff"
            },
            "2": {
                "dataTypeCode": "REAL32",
                "highLimit": 15,
                "lowLimit": 0,
                "name": "False Speed"
            }
        }
    },
    "8454": {
        "name": "False Speed Activate",
        "subIndices": {
            "0": {
                "dataTypeCode": "BOOLEAN",
                "highLimit": true,
                "lowLimit": false,
                "name": "False Speed Activate"
            }
        }
    },
    "8455": {
        "name": "PID D Bandwidth",
        "subIndices": {
            "0": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 255,
                "lowLimit": 0,
                "name": "NrOfObjects"
            },
            "1": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 100,
                "lowLimit": 1,
                "name": "Pitch D Bandwidth"
            },
            "2": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 100,
                "lowLimit": 1,
                "name": "Roll D Bandwidth"
            },
            "3": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 100,
                "lowLimit": 1,
                "name": "Height D Bandwidth"
            }
        }
    },
    "8456": {
        "name": "Pitch Optimal Activate",
        "subIndices": {
            "0": {
                "dataTypeCode": "BOOLEAN",
                "highLimit": true,
                "lowLimit": false,
                "name": "Pitch Optimal Activate"
            }
        }
    },
    "8457": {
        "name": "Vehicule Parameters",
        "subIndices": {
            "0": {
                "dataTypeCode": "UNSIGNED8",
                "highLimit": 255,
                "lowLimit": 0,
                "name": "NrOfObjects"
            },
            "1": {
                "dataTypeCode": "UNSIGNED16",
                "highLimit": 10000,
                "lowLimit": 0,
                "name": "pitch inertia"
            },
            "2": {
                "dataTypeCode": "UNSIGNED16",
                "highLimit": 10000,
                "lowLimit": 0,
                "name": "roll inertia"
            },
            "3": {
                "dataTypeCode": "UNSIGNED16",
                "highLimit": 10000,
                "lowLimit": 0,
                "name": "mass"
            }
        }
    }
}; // truncated for brevity

// ... (Paste the VALUES JSON object here) ...
let currentParams = {
    "8448": [
        1.43,
        0,
        0
    ],
    "8449": [
        0,
        0,
        0
    ],
    "8450": [
        0,
        0,
        0
    ],
    "8451": [
        0.7,
        0.3
    ],
    "8452": [
        0.86,
        -2.85,
        3.64,
        5,
        2.15,
        2.67
    ],
    "8453": [
        4.03,
        6.08
    ],
    "8455": [
        28,
        17,
        1
    ],
    "8457": [
        0,
        0,
        4200
    ],
    "8454_0": true,
    "8456_0": false
};

wss.on('connection', function connection(ws) {
  console.log('Client connected');

  // 1. Send Config (Structure)
  ws.send(JSON.stringify({ type: 'config', payload: config }));

  // 2. Send Graph Layout Config (NEW)
const graphConfig = {
    "apitchtorque": { "plot_number": 2, "range": "auto", "units": "N/m" },
    "arolltorque": { "plot_number": 2, "range": "auto", "units": "N/m" },
    "azforce": { "plot_number": 2, "range": "auto", "units": "N" },
    "cheight": { "plot_number": 0, "range": "auto", "units": "m" },
    "cpitch": { "plot_number": 1, "range": "auto", "units": "deg" },
    "croll": { "plot_number": 1, "range": "auto", "units": "deg" },
    "height": { "plot_number": 0, "range": "auto", "units": "m" },
    "pitch": { "plot_number": 1, "range": "auto", "units": "deg" },
    "roll": { "plot_number": 1, "range": "auto", "units": "deg" },
    "speed": { "plot_number": 0, "range": "auto", "units": "m/s" },
    "zforce": { "plot_number": 2, "range": "auto", "units": "N" }
};
  ws.send(JSON.stringify({ type: 'graph_config', payload: graphConfig }));
  
  // 2. Send Values
  ws.send(JSON.stringify({ type: 'params', payload: currentParams }));

  ws.on('message', function message(data) {
    const msg = JSON.parse(data);
    if (msg.type === 'set_param') {
        // Handle updates (simplified logic for array vs key)
        console.log(`Set ${msg.objectId} sub ${msg.subIndex} to ${msg.value}`);
        
        // Logic to update currentParams in memory would go here
        // so new clients get correct values
    }
  });

  // Stream Boat Data (Simulated Physics)
  let t = 0;
  const interval = setInterval(() => {
    t += 0.05; // 20Hz
    const payload = {
        time: t,
        height: Math.sin(t) * 0.5 + 1 + (Math.random() * 0.05), // Simulated noise
        cheight: Math.sin(t * 0.3) * 2,
        pitch: Math.cos(t * 0.5) * 5,
        roll: Math.sin(t * 0.3) * 2,
        flap_angle: Math.sin(t) * 10 , // Params affect physics
        rudder_angle: 0,
        rpm: 2000 + Math.sin(t)*100,
        current: 50 + Math.random()*5,
        speed: Math.sin(t) * 0.5 + 2 + (Math.random() * 0.2),
    };
    
    ws.send(JSON.stringify({ type: 'data', payload }));
  }, 50);

  ws.on('close', () => clearInterval(interval));
});

console.log("WS Server running on ws://localhost:8080");