import { WebSocketServer } from 'ws';

const wss = new WebSocketServer({ port: 8081 }); // Note different port

wss.on('connection', function connection(ws) {
  console.log('BMS Connected');
  
  // BMS might send voltage/temp configs, or rely on main config.
  // Here we just stream data.

  let t = 0;
  setInterval(() => {
    t += 0.1; // 10Hz
    const payload = {
        // Important: If you want to graph this against the other data, 
        // you ideally want a synchronized timestamp.
        // For this mock, we just use a separate time or the same relative t
        time: t, 
        voltage: 48 + Math.random(),
        cell_temp: 35 + Math.sin(t)*2
    };
    ws.send(JSON.stringify({ type: 'data', payload }));
  }, 100);
});

console.log("BMS Server running on ws://localhost:8081");