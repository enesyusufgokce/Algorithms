import requests
import json
import os

def fetch_mugla_roads():
    # Overpass sorgusu: Muğla sınırlarındaki trunk (ana arter), primary (birincil) ve secondary (ikincil) yolları getirir.
    # "out geom;" komutu, yolların GPS koordinatlarını doğrudan dahil etmemizi sağlar.
    query = """
    [out:json][timeout:50];
    area["name"="Muğla"]->.searchArea;
    (
      way["highway"~"trunk|primary|secondary"](area.searchArea);
    );
    out geom;
    """

    url = "https://overpass-api.de/api/interpreter"
    print("Muğla yol verileri Overpass API üzerinden çekiliyor. Lütfen bekleyin (10-20 sn sürebilir)...")
    
    try:
        headers = {'User-Agent': 'MuglaSmartCity/1.0', 'Accept': '*/*'}
        response = requests.post(url, data=query.encode('utf-8'), headers=headers)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        print(f"API Hatası: {e}")
        return

    features = []
    for element in data.get('elements', []):
        if element['type'] == 'way':
            # Koordinatları al
            coords = [[node['lon'], node['lat']] for node in element.get('geometry', [])]
            if coords:
                tags = element.get('tags', {})
                feature = {
                    "type": "Feature",
                    "properties": {
                        "osm_id": element['id'],
                        "name": tags.get('name', 'İsimsiz Yol'),
                        "highway": tags.get('highway', 'unknown'),
                        "surface": tags.get('surface', 'unknown'),
                        "width": tags.get('width', None),
                        "lanes": tags.get('lanes', None)
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": coords
                    }
                }
                features.append(feature)

    geojson = {
        "type": "FeatureCollection",
        "features": features
    }

    # Dosyayı data/mugla_main_roads.geojson olarak kaydet
    output_dir = os.path.join(os.path.dirname(__file__), "..", "data")
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "mugla_main_roads.geojson")
    
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(geojson, f, ensure_ascii=False, indent=2)

    print(f"Başarılı! Toplam {len(features)} adet yol segmenti {output_path} dosyasına kaydedildi.")

if __name__ == "__main__":
    fetch_mugla_roads()
