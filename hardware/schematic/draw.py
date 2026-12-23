# Draws two schematic pictures as SVG. Helpers first, then the two sheets.
INK="#7a1f1f"; WIRE="#0b7a3b"; TXT="#1d1b16"; MUT="#5f5a4d"; FLAG="#0d4f8b"
class Sheet:
    def __init__(s,w,h,title,sub):
        s.w,s.h=w,h; s.back=[]; s.o=[]
        s.t(40,52,title,30,"start",TXT,700); s.t(40,80,sub,17,"start",MUT)
    def t(s,x,y,text,size=15,a="start",c=TXT,wt=500):
        text=text.replace("&","&amp;").replace("<","&lt;")
        s.o.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{a}" fill="{c}" font-weight="{wt}">{text}</text>')
    def band(s,x,y,w,h,title,note,fill):
        s.back.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}"/>')
        s.t(x+16,y+27,title,19,wt=700); 
        if note: s.t(x+16,y+49,note,15,c=MUT)
    def wire(s,*p,c=WIRE):
        s.o.append(f'<polyline points="{" ".join(f"{x},{y}" for x,y in p)}" fill="none" stroke="{c}" stroke-width="2.2"/>')
    def dot(s,x,y): s.o.append(f'<circle cx="{x}" cy="{y}" r="5" fill="{WIRE}"/>')
    def box(s,x,y,w,h,fill="#fffbe0"): s.o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{INK}" stroke-width="2.2"/>')
    def chip(s,x,y,w,name,left,right,pitch=34,sub=""):
        n=max(len(left),len(right)); h=n*pitch+(50 if sub else 32); s.box(x,y,w,h)
        s.t(x+w/2,y+22,name,17,"middle",wt=700)
        if sub: s.t(x+w/2,y+40,sub,13,"middle",MUT)
        P={}; y0=y+(58 if sub else 44)
        for side,pins in ((0,left),(1,right)):
            for i,p in enumerate(pins):
                if not p: continue
                num,nm=p; py=y0+i*pitch; ex=x if side==0 else x+w; e=ex-26 if side==0 else ex+26
                s.wire((ex,py),(e,py),c=INK)
                s.t(ex+8 if side==0 else ex-8,py+5,nm,14,"start" if side==0 else "end")
                if num: s.t(ex-5 if side==0 else ex+5,py-5,num,12,"end" if side==0 else "start",INK)
                P[nm]=(e,py)
        return P
    def flag(s,x,y,text,note="",side="l",w=None):   # net label whose tip touches x,y
        w=w or len(text)*8.6+18; d=-1 if side=="l" else 1
        s.o.append(f'<path d="M{x} {y}l{d*9} -12h{d*w}v24h{-d*w}z" fill="#e4effa" stroke="{FLAG}" stroke-width="1.6"/>')
        s.t(x+d*(9+w/2),y+5,text,14,"middle",FLAG,700)
        if note: s.t(x+d*(w+17),y+5,note,13,"end" if d<0 else "start",MUT)
    def pwr(s,x,y,text,side="r"):
        d=1 if side=="r" else -1; s.wire((x,y),(x+d*14,y)); s.t(x+d*19,y+5,text,14,"start" if d>0 else "end","#b3261e",700)
    def gnd(s,x,y,drop=14):
        s.wire((x,y),(x,y+drop)); y+=drop
        for i,k in enumerate((13,8,3)): s.wire((x-k,y+i*5),(x+k,y+i*5),c=INK)
    def res(s,x,y,text,vert=False,side="r"):  # centre
        w,h=(14,38) if vert else (42,14); s.box(x-w/2,y-h/2,w,h,"#fff")
        if vert: s.t(x+(13 if side=="r" else -13),y+5,text,13,"start" if side=="r" else "end")
        else: s.t(x,y-12,text,13,"middle")
    def cap(s,x,y,text,side="r"):  # vertical, plates at y-4,y+4
        for k in (-4,4): s.wire((x-13,y+k),(x+13,y+k),c=INK)
        s.t(x+(19 if side=="r" else -19),y+5,text,13,"start" if side=="r" else "end")
    def diode(s,x,y,text): # points right
        s.o.append(f'<path d="M{x-10} {y-10}v20l18 -10z" fill="#fff" stroke="{INK}" stroke-width="2.2"/>'); s.wire((x+8,y-10),(x+8,y+10),c=INK); s.t(x,y-17,text,13,"middle")
    def switch(s,x1,x2,y): # open relay contact
        m=(x1+x2)/2; s.wire((x1,y),(m-20,y)); s.wire((m+20,y),(x2,y)); s.wire((m-20,y),(m+15,y-17),c=INK)
        for k in (-20,20): s.o.append(f'<circle cx="{m+k}" cy="{y}" r="3.5" fill="#fff" stroke="{INK}" stroke-width="2"/>')
    def save(s,f):
        open(f,"w").write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{s.w}" height="{s.h}" viewBox="0 0 {s.w} {s.h}" font-family="Liberation Sans, Arial, sans-serif"><rect width="100%" height="100%" fill="#fff"/>{"".join(s.back)}{"".join(s.o)}</svg>')

# ---------------- Sheet 1: port A ----------------
s=Sheet(2010,1500,"BeeDuo-Link schematic, sheet 1: port A","First draft from the pin list. Blue labels are ESP32-S3 pins. Port B is the same circuit with its own pins.")
A1,A2=1400,1455; L=30; BW=1300
def out(p,q,x=None):          # joins two chip outputs to the shared wires
    s.wire(p,(A1,p[1])); s.dot(A1,p[1]); s.wire(q,(A2,q[1])); s.dot(A2,q[1])
def pins(P,rows):
    for nm,f,note in rows: x,y=P[nm]; s.wire((x,y),(x-14,y)); s.flag(x-14,y,f,note)
# RS485
s.band(L,105,BW,250,"RS485","Always wired to the terminals. Goes silent when switched off.","#eef6ee")
P=s.chip(640,150,230,"THVD2410",[("4","D"),("1","R"),("3","DE"),("2","RE")],[("6","A"),("7","B"),("8","VCC"),("5","GND")],38)
pins(P,[("D","GPIO15","TX, shared"),("R","GPIO16","RX, shared"),("DE","GPIO47","send on, pull-down"),("RE","GPIO33","receive on (low), pull-up")])
out(P["A"],P["B"]); s.pwr(*P["VCC"],"3.3 V"); s.gnd(*P["GND"])
# CAN
s.band(L,370,BW,300,"CAN and CAN FD","Always wired to the terminals. Goes silent in standby.","#eef3fb")
P=s.chip(410,425,210,"MCP2518FD",[("10","SCK"),("11","SDI"),("12","SDO"),("13","CS"),("4","INT")],[("1","TXCAN"),("2","RXCAN"),("9","XSTBY"),("6","OSC1"),("5","OSC2")],38)
pins(P,[("SCK","GPIO12","clock"),("SDI","GPIO11","data out"),("SDO","GPIO13","data in"),("CS","GPIO10","select, pull-up"),("INT","GPIO14","interrupt")])
Q=s.chip(850,425,230,"TCAN3413",[("1","TXD"),("4","RXD"),("8","STB")],[("7","CANH"),("6","CANL"),("3","VCC"),("5","VIO"),("2","GND")],38)
for a,b in (("TXCAN","TXD"),("RXCAN","RXD"),("XSTBY","STB")): s.wire(P[a],Q[b])
x,y=P["OSC1"]; x2,y2=P["OSC2"]; s.box(x+14,y-6,66,y2-y+12,"#fff"); s.wire((x,y),(x+14,y)); s.wire((x2,y2),(x2+14,y2)); s.t(x+47,y+16,"40",14,"middle"); s.t(x+47,y+33,"MHz",14,"middle")
s.t(515,662,"VDD (14) to 3.3 V, VSS (7) to GND",13,"middle",MUT)
out(Q["CANH"],Q["CANL"]); s.pwr(*Q["VCC"],"3.3 V"); s.pwr(*Q["VIO"],"3.3 V"); s.gnd(*Q["GND"])
# relay pair
def relays(y1,y2,x,gpio,note):
    s.box(x,y1-34,150,y2-y1+52,"#fff"); s.switch(x,x+150,y1); s.switch(x,x+150,y2)
    yb=y2+18; s.wire((x+75,yb),(x+75,yb+24),(x+60,yb+24)); s.flag(x+60,yb+24,gpio,note)
    s.t(x+75,y1-42,"2 relays (GAQY212GSX)",13,"middle")
# UART
s.band(L,685,BW,260,"UART","Joined to the terminals only when its relays close.","#fdf5e2")
P=s.chip(560,735,230,"TXU0202",[("5","A1"),("4","A2Y"),("6","OE"),("3","VCCA")],[("8","B1Y"),("1","B2"),("7","VCCB"),("2","GND")],42)
pins(P,[("A1","GPIO15","TX, shared"),("A2Y","GPIO16","RX, shared, pull-up"),("OE","GPIO34","UART on, pull-down")]); s.pwr(*P["VCCA"],"3.3 V","l")
s.pwr(*P["VCCB"],"VA, 1.2 to 5 V (sheet 2)"); s.gnd(*P["GND"])
a,b=P["B1Y"],P["B2"]; s.wire(a,(1090,a[1])); s.wire(b,(1090,b[1]))
s.box(905,a[1]-14,76,b[1]-a[1]+28,"#fff"); s.t(943,(a[1]+b[1])/2-2,"5.6 V",14,"middle"); s.t(943,(a[1]+b[1])/2+14,"clamps",14,"middle")
s.res(860,a[1],"330 Ω"); s.box(839,b[1]-7,42,14,"#fff"); s.res(1035,a[1],"1k, 0.5 W"); s.box(1014,b[1]-7,42,14,"#fff")
relays(a[1],b[1],1090,"GPIO34","UART on"); out((1240,a[1]),(1240,b[1]))
# RS232
s.band(L,960,BW,250,"RS232","Joined to the terminals only when its relays close.","#f8eef6")
P=s.chip(560,1010,230,"SP3232E",[("11","T1IN"),("12","R1OUT"),("16","VCC")],[("14","T1OUT"),("13","R1IN"),("15","GND")],42)
pins(P,[("T1IN","GPIO15","TX, shared"),("R1OUT","GPIO17","RS232 RX")]); s.pwr(*P["VCC"],"3.3 V","l"); s.gnd(*P["GND"])
a,b=P["T1OUT"],P["R1IN"]; s.wire(a,(1090,a[1])); s.wire(b,(1090,b[1])); s.res(1000,a[1],"330 Ω, 0.5 W"); s.box(979,b[1]-7,42,14,"#fff"); relays(a[1],b[1],1090,"GPIO48","RS232 on"); out((1240,a[1]),(1240,b[1]))
s.t(500,1194,"The other half of this chip (pins 7 to 10) serves port B. Five charge-pump capacitors not shown.",13,"start",MUT)
# terminator
s.band(L,1225,BW,150,"120 Ω terminator","For RS485 and CAN when the device is at the end of the cable.","#f0efe9")
for i,l in enumerate(["Turned on or off from the port menu on the display.","The relay has two MOSFETs back to back inside, so it blocks","current both ways. Each relay input needs its own 330 Ω resistor."]): s.t(46,1300+i*21,l,14,c=TXT)
y1,y2=1285,1335; s.wire((A1,y1),(1240,y1)); s.dot(A1,y1); s.box(1090,y1-30,150,48,"#fff"); s.switch(1090,1240,y1); s.t(1165,y1-38,"1 relay",13,"middle")
s.wire((1090,y1),(1000,y1),(1000,y2),(A2,y2)); s.dot(A2,y2); s.box(993,1291,14,38,"#fff"); s.t(985,1315,"120 Ω, 0.5 W",14,"end")
s.wire((1165,y1+18),(1165,y1+32),(1150,y1+32)); s.flag(1150,y1+32,"GPIO26","")
# shared wires and connector
s.wire((A1,170),(A1,y1)); s.wire((A2,P0:=210),(A2,y2)); 
cy=560; P=s.chip(1570,cy,150,"Screw connector",[("1","A1"),("2","A2"),("3","GND"),("4","B1"),("5","B2")],[],44)
s.wire(P["A1"],(A1,P["A1"][1])); s.dot(A1,P["A1"][1]); s.wire(P["A2"],(A2,P["A2"][1])); s.dot(A2,P["A2"][1]); x,y=P["GND"]; s.wire((x,y),(x-20,y)); s.gnd(x-20,y,10)
s.t(1530,P["B2"][1]-17,"to port B",13,"end",MUT)
s.band(1490,930,490,445,"Voltage check","Measures both terminals before any relay closes.","#fbe9e7")
P=s.chip(1690,1000,140,"ADS1015",[("4","AIN0"),("5","AIN1"),("6","AIN2"),("7","AIN3")],[("9","SDA"),("10","SCL"),("8","VDD"),("3","GND"),("1","ADDR")],40)
for n,X in (("AIN0",A1),("AIN1",A2)):
    x,y=P[n]; s.wire((x,y),(X,y)); s.dot(X,y); s.res(1580,y,"1M")
s.flag(*P["AIN2"],"B1"); s.flag(*P["AIN3"],"B2"); s.flag(*P["SDA"],"SDA",side="r"); s.flag(*P["SCL"],"SCL",side="r"); s.pwr(*P["VDD"],"3.3 V")
g,a=P["GND"],P["ADDR"]; s.wire(g,(g[0]+20,g[1]),(g[0]+20,a[1])); s.wire(a,(g[0]+20,a[1])); s.gnd(g[0]+20,a[1],8)
for i,l in enumerate(["Each input also has 68k to 3.3 V and 68k to GND,","so it can read about -50 V to +50 V.","If the voltage is too high for the chosen mode,","the relays stay open and the display shows a warning.","B1 and B2 connect through 1M resistors too."]): s.t(1506,1270+i*21,l,14,c=TXT if i in(2,3) else MUT)
s.t(A1-8,140,"A1",18,"middle",WIRE,700); s.t(A2+4,140,"A2",18,"middle",WIRE,700)
for i,l in enumerate(["Only one circuit works at a time.","The ESP32-S3 turns the old one off before","it turns the new one on."]): s.t(1500,440+i*22,l,16,wt=700 if i==0 else 500)
s.t(40,1412,"A dot means wires are joined. Wires that cross without a dot are not. Relays are drawn open, which is how they are when the device starts.",15,c=MUT)
s.t(40,1436,"Pull-up and pull-down resistors are about 10 kΩ. Every chip also needs a 0.1 µF capacitor beside its supply pin.",15,c=MUT)
s.t(40,1460,"Not tested on hardware. Check every pin against the datasheets before ordering a board.",15,c="#b3261e",wt=700)
s.save("sheet1.svg")

# ---------------- Sheet 2: main ----------------
s=Sheet(1780,1400,"BeeDuo-Link schematic, sheet 2: controller and power","First draft from the pin list. Labels with the same name are joined.")
s.band(30,105,560,640,"ESP32-S3-MINI-1-N8","","#eef6ee")
L_=[("23","GPIO19"),("24","GPIO20"),("8","GPIO4"),("9","GPIO5"),("10","GPIO6"),("11","GPIO7"),("12","GPIO8"),("5","GPIO1"),("6","GPIO2"),("22","GPIO18"),("38","GPIO42"),("7","GPIO3"),("41","GPIO45")]
R_=[("16","GPIO12"),("15","GPIO11"),("17","GPIO13"),("19","GPIO15"),("20","GPIO16"),("21","GPIO17"),("4","GPIO0"),("39","GPIO43"),("40","GPIO44"),("45","EN"),("","3V3"),("","GND")]
P=s.chip(205,150,190,"ESP32-S3",L_,R_,40)
N={"GPIO19":"USB D-","GPIO20":"USB D+","GPIO4":"SDA","GPIO5":"SCL","GPIO6":"KNOB A","GPIO7":"PRESS","GPIO8":"KNOB B","GPIO1":"BATT","GPIO2":"USB/CHG","GPIO18":"BUZZER","GPIO42":"5V ON","GPIO3":"VSET A","GPIO45":"VSET B",
"GPIO12":"SPI CLOCK","GPIO11":"SPI OUT","GPIO13":"SPI IN","GPIO15":"PORT A TX","GPIO16":"PORT A RX","GPIO17":"RS232 RX","GPIO0":"BOOT","GPIO43":"DEBUG TX","GPIO44":"DEBUG RX","EN":"RESET"}
for p in L_: s.flag(*P[p[1]],N[p[1]])
for p in R_:
    if p[1] in N: s.flag(*P[p[1]],N[p[1]],side="r")
s.pwr(*P["3V3"],"3.3 V"); s.gnd(*P["GND"])
s.t(46,728,"The other port pins are on sheet 1.",14,c=MUT)
# USB + power
s.band(610,105,1140,360,"USB-C, charging and 3.3 V supply","Runs from USB when plugged in, and from the battery when not.","#fdf5e2")
P=s.chip(640,185,130,"USB-C",[],[("","VBUS"),("","D-"),("","D+"),("","CC1"),("","CC2"),("","GND")],36)
x,y=P["VBUS"]; TOP=y
for n in("D-","D+"):
    a=P[n]; s.wire(a,(850,a[1])); s.box(812,a[1]-7,30,14,"#fff"); s.flag(850,a[1],"USB "+n,side="r")
s.t(827,P["D-"][1]-10,"22 Ω",12,"middle")
yc1,yc2=P["CC1"][1],P["CC2"][1]
for n in("CC1","CC2"):
    a=P[n]; s.wire(a,(890,a[1])); s.box(832,a[1]-7,38,14,"#fff")
s.wire((890,yc1),(890,yc2)); s.gnd(890,yc2,14); s.t(851,yc1-10,"5.1k each",12,"middle"); s.gnd(*P["GND"])
C=s.chip(1010,TOP+20,170,"MCP73832",[("4","VDD"),("1","STAT")],[("3","VBAT"),("5","PROG"),("2","VSS")],38,"battery charger")
s.wire((x,TOP),(1330,TOP)); s.t(806,TOP-9,"USB 5 V",14,c="#b3261e",wt=700)
vx,vy=C["VDD"]; s.wire((vx,vy),(vx-12,vy),(vx-12,TOP)); s.dot(vx-12,TOP); s.flag(*C["STAT"],"STAT")
s.diode(1350,TOP,"Schottky"); s.wire((1340,TOP),(1330,TOP)); s.wire((1358,TOP),(1550,TOP))
BY=C["VBAT"][1]; s.wire(C["VBAT"],(1400,BY)); s.box(1400,BY-20,96,40,"#fff"); s.t(1448,BY-2,"P-MOSFET",13,"middle"); s.t(1448,BY+13,"DMP1045U",11,"middle",MUT)
s.wire((1496,BY),(1520,BY),(1520,TOP)); s.dot(1520,TOP)
s.wire((1448,BY-20),(1448,BY-34),(1300,BY-34),(1300,TOP)); s.dot(1300,TOP); s.t(1374,BY-39,"gate, 100k to GND",12,"middle",MUT)
g=C["PROG"]; s.wire(g,(1250,g[1])); s.res(1229,g[1],""); s.t(1229,g[1]-10,"8.2k",12,"middle"); s.wire((1250,g[1]),(1270,g[1])); s.gnd(1270,g[1],10); s.gnd(*C["VSS"],8)
s.wire((1340,BY),(1340,BY+50)); s.dot(1340,BY); 
for k,w in ((50,16),(58,8),(66,16),(74,8)): s.wire((1340-w,BY+k),(1340+w,BY+k),c=INK)
s.gnd(1340,BY+74,12); s.t(1364,BY+66,"Battery, 3.7 V cell",13)
V=s.chip(1576,TOP-44,120,"ME6217",[("","VIN")],[],36); s.gnd(1636,TOP+24,8)
s.t(1530,TOP-9,"VSYS",13,"middle","#b3261e",700); s.wire((1696,TOP),(1708,TOP),(1708,TOP+34)); s.t(1708,TOP+52,"3.3 V",15,"middle","#b3261e",700); s.t(1688,TOP+5,"OUT",13,"end")
# 5V and UART voltage
s.band(610,480,1140,265,"UART voltage for each port","A fast on-off signal becomes a steady voltage, then the op amp raises it about 1.6 times.","#eef3fb")
P=s.chip(730,565,150,"TPS60150",[("","VIN"),("6","ENA")],[("","5V OUT"),("","GND")],44)
s.pwr(*P["VIN"],"VSYS","l"); s.flag(*P["ENA"],"5V ON"); s.pwr(*P["5V OUT"],"5 V"); s.gnd(*P["GND"],8); s.t(805,700,"makes 5 V, pull-down on ENA",13,"middle",MUT)
O=s.chip(1300,560,170,"TLV9062",[("3","IN A+"),("5","IN B+")],[("1","OUT A"),("7","OUT B"),("8","V+")],42)
for i,(n,f) in enumerate((("IN A+","VSET A"),("IN B+","VSET B"))):
    a=O[n]; s.flag(1110,a[1],f); s.wire((1110,a[1]),a); s.res(1155,a[1],"10k"); s.dot(1225,a[1]); s.wire((1225,a[1]),(1225,a[1]+12)); s.cap(1225,a[1]+16,"1 µF","l"); s.gnd(1225,a[1]+20,4)
s.flag(*O["OUT A"],"VA",side="r"); s.flag(*O["OUT B"],"VB",side="r"); s.pwr(*O["V+"],"5 V"); s.t(1585,O["OUT A"][1]+5,"to TXU0202, port A",13,c=MUT); s.t(1585,O["OUT B"][1]+5,"to TXU0202, port B",13,c=MUT)
for i,l in enumerate(["Two resistors on each half set the 1.6 times.","V- (4) to GND. VSET B also has a pull-down."]): s.t(985,712+i*19,l,13,c=MUT)
# bottom row
def panel(x,w,title,fill): s.band(x,760,w,520,title,"",fill)
panel(30,400,"Display and knob","#f8eef6")
P=s.chip(200,810,170,'1.3" OLED',[("","SDA"),("","SCL"),("","VCC"),("","GND")],[],38)
s.flag(*P["SDA"],"SDA"); s.flag(*P["SCL"],"SCL"); s.pwr(*P["VCC"],"3.3 V","l"); s.gnd(*P["GND"],8); s.t(46,1022,"4.7 kΩ to 3.3 V on each. Also on sheet 1.",13,c=MUT)
P=s.chip(200,1045,170,"Rotary encoder",[("","A"),("","B"),("","Switch"),("","Common")],[],38)
s.flag(*P["A"],"KNOB A"); s.flag(*P["B"],"KNOB B"); s.flag(*P["Switch"],"PRESS"); s.gnd(*P["Common"],8); s.t(46,1265,"A, B and Switch each have 10 kΩ to 3.3 V.",13,c=MUT)
panel(450,400,"Buzzer","#fdf5e2")
s.pwr(680,840,"3.3 V"); s.wire((680,840),(680,870)); s.box(645,870,70,56,"#fff"); s.t(680,903,"Buzzer",14,"middle",wt=700)
s.wire((680,926),(680,1010)); s.box(630,1010,100,50,"#fff"); s.t(680,1040,"NPN",15,"middle",wt=700); s.gnd(680,1060,14)
s.t(680,1023,"C",11,"middle",INK); s.t(680,1057,"E",11,"middle",INK); s.t(636,1039,"B",11,c=INK)
s.wire((630,1035),(560,1035)); s.res(596,1035,"1k"); s.flag(560,1035,"BUZZER")
s.wire((566,1035),(566,1070)); s.dot(566,1035); s.res(566,1089,"10k",True); s.gnd(566,1108,8)
s.wire((680,855),(760,855),(760,940),(680,940)); s.dot(680,855); s.dot(680,940)
s.o.append(f'<path d="M750 906h20l-10 -18z" fill="#fff" stroke="{INK}" stroke-width="2.2"/>'); s.wire((750,888),(770,888),c=INK); s.t(778,902,"diode",13)
s.t(466,1180,"The 10k keeps it silent at start-up.",13,c=MUT); s.t(466,1200,"The diode is needed only for a magnetic buzzer.",13,c=MUT)
def divider(x,y,top,flag,rt,rb,extra):
    s.t(x,y-10,top,14,"middle","#b3261e",700); s.wire((x,y),(x,y+140)); s.res(x,y+34,rt,True); s.res(x,y+106,rb,True); s.gnd(x,y+140,6); s.dot(x,y+70); extra(x,y+70)
panel(870,430,"Battery and USB sensing","#eef6ee")
def e1(x,y): s.flag(x-40,y,"BATT"); s.wire((x-40,y),(x+100,y)); s.wire((x+100,y),(x+100,y+14)); s.cap(x+100,y+18,"0.1 µF"); s.gnd(x+100,y+22,6)
divider(1040,840,"Battery +","BATT","100k","100k",e1)
def e2(x,y): s.flag(x-40,y,"USB/CHG"); s.wire((x-40,y),(x+130,y)); s.res(x+85,y,"47k"); s.flag(x+130,y,"STAT",side="r")
divider(1040,1060,"USB 5 V","x","100k","100k",e2)
for i,l in enumerate(["0 V: no USB. 1.2 V: charging.","2.5 V: USB connected, not charging."]): s.t(886,1244+i*19,l,13,c=MUT)
panel(1320,430,"Reset, boot and debug","#eef3fb")
s.t(1500,836,"3.3 V",14,"middle","#b3261e",700); s.wire((1500,844),(1500,940)); s.res(1500,874,"10k",True); s.dot(1500,910); s.flag(1460,910,"RESET"); s.wire((1460,910),(1500,910)); s.cap(1500,944,"1 µF"); s.gnd(1500,948,8)
s.t(1500,1026,"3.3 V",14,"middle","#b3261e",700); s.wire((1500,1034),(1500,1130)); s.res(1500,1064,"10k",True); s.dot(1500,1100); s.flag(1460,1100,"BOOT"); s.wire((1460,1100),(1500,1100)); s.box(1470,1130,60,26,"#fff"); s.t(1500,1148,"button",13,"middle"); s.gnd(1500,1156,8)
for i,n in enumerate(("DEBUG TX","DEBUG RX")): s.flag(1460,1212+i*34,n); s.wire((1460,1212+i*34),(1490,1212+i*34)); s.o.append(f'<circle cx="1497" cy="{1212+i*34}" r="7" fill="#fff" stroke="{INK}" stroke-width="2.2"/>'); s.t(1514,1217+i*34,"test pad",13)
s.t(40,1318,"Values such as 8.2k, 5.1k and 1 µF are starting points. Every chip also needs a 0.1 µF capacitor beside its supply pin, and the supplies need larger ones.",15,c=MUT)
s.t(40,1342,"Not shown: USB surge protection, and the port B pins.",15,c=MUT)
s.t(40,1366,"Not tested on hardware. Check every pin against the datasheets before ordering a board.",15,c="#b3261e",wt=700)
s.save("sheet2.svg")
