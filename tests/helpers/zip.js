// Fabrique une archive ZIP en memoire (methode 8 "deflate" par defaut, 0
// "stocke" sur demande), pour tester la lecture des exports phyphox sans
// dependance externe. fichiers : [{ nom, contenu (string|Buffer), stocke? }].
const zlib = require("zlib");

const TABLE_CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = TABLE_CRC[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function construireZip(fichiers) {
  const locaux = [], central = [];
  let offset = 0;
  for (const f of fichiers) {
    const nom = Buffer.from(f.nom, "utf8");
    const donnees = Buffer.isBuffer(f.contenu) ? f.contenu : Buffer.from(f.contenu, "utf8");
    const methode = f.stocke ? 0 : 8;
    const comp = methode === 8 ? zlib.deflateRawSync(donnees) : donnees;
    const crc = crc32(donnees);

    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);           // noms en UTF-8
    local.writeUInt16LE(methode, 8);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(comp.length, 18);
    local.writeUInt32LE(donnees.length, 22);
    local.writeUInt16LE(nom.length, 26);
    locaux.push(local, nom, comp);

    const cd = Buffer.alloc(46);
    cd.writeUInt32LE(0x02014b50, 0);
    cd.writeUInt16LE(20, 4);
    cd.writeUInt16LE(20, 6);
    cd.writeUInt16LE(0x0800, 8);
    cd.writeUInt16LE(methode, 10);
    cd.writeUInt32LE(crc, 16);
    cd.writeUInt32LE(comp.length, 20);
    cd.writeUInt32LE(donnees.length, 24);
    cd.writeUInt16LE(nom.length, 28);
    cd.writeUInt32LE(offset, 42);
    central.push(cd, nom);
    offset += 30 + nom.length + comp.length;
  }
  const tailleCentral = central.reduce((s, b) => s + b.length, 0);
  const fin = Buffer.alloc(22);
  fin.writeUInt32LE(0x06054b50, 0);
  fin.writeUInt16LE(fichiers.length, 8);
  fin.writeUInt16LE(fichiers.length, 10);
  fin.writeUInt32LE(tailleCentral, 12);
  fin.writeUInt32LE(offset, 16);
  return Buffer.concat([...locaux, ...central, fin]);
}

module.exports = { construireZip, crc32 };
