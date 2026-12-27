import type { SettingsHelpContent } from './settingsHelp';

// Turkish copy only; examples, docs and showFieldKey come from the English entry.
type SettingsHelpCopy = Pick<SettingsHelpContent, 'title' | 'summary' | 'usage' | 'valueNotes' | 'impact' | 'notes'>;

export const settingsHelpTr: Record<string, SettingsHelpCopy> = {
  'settings.base.STOCK_LIST': {
    title: 'İzleme Listesi',
    summary: 'Analiz görevlerinde ve bildirim raporlarında kullanılan hisse kodlarını belirler.',
    usage: 'Kodları virgülle ayırmanız önerilir. Yapıştırılan metindeki Çince virgüller, noktalı virgüller, boşluklar ve satır sonları da tanınır ve kaydederken virgüle çevrilir.',
    valueNotes: [
      'Zamanlama modu her çalışmadan önce kayıtlı STOCK_LIST değerini yeniden okur.',
      'Komut satırındaki geçici --stocks seçeneği yalnızca o elle çalıştırmayı etkiler.',
      'STOCK_GROUP_N, STOCK_LIST\'in bir alt kümesi olmalıdır ve yalnızca gruplu e-posta alıcılarını etkiler.',
    ],
    impact: [
      'Analiz kapsamını, bildirim içeriğini ve kayıtlı geçmiş raporları etkiler.',
    ],
    notes: [
      'Kaydedilen STOCK_LIST değerleri virgülle yazılır.',
      'Sonraki görevlerin yeni listeyi okuması için ayarı kaydedin.',
    ],
  },
  'settings.ai_model.GENERATION_BACKEND': {
    title: 'Analiz Üretim Yöntemi',
    summary: 'Hisse analizlerinin, piyasa özetlerinin ve normal metin yanıtlarının hangi yöntemle üretileceğini seçer.',
    usage: 'Genellikle Varsayılan model ayarlarında bırakın. Yerel CLI seçeneklerini yalnızca ilgili program bu cihazda kurulu ve oturumu açıksa, analiz içeriğini işlemesine de güveniyorsanız seçin.',
    valueNotes: [
      'Yerel CLI seçenekleri çevrimdışı model değil, yerel komut satırı programlarıdır. Arkalarındaki servis hisse kodlarını, haberleri, pozisyon bilgisini, analiz isteklerini ve rapor taslaklarını işleyebilir.',
      'Docker, bulut sunucular ve CI, bilgisayarınızdaki oturumu kendiliğinden kullanamaz. DSA; Codex/Claude/OpenCode/Gemini kimlik dosyalarını okumaz, ancak ilgili CLI kendi oturumunu kullanabilir.',
    ],
    impact: [
      'Normal analizi, piyasa özetini ve metin üretimini etkiler. AI Sor\'un araçları nasıl çalıştırdığını değiştirmez.',
    ],
    notes: [
      'Varsayılan davranışa dönmek için “Varsayılan model ayarları”nı seçip kaydedin.',
      'Yerel CLI seçenekleri hâlâ deneyseldir. Çıktı kararsızsa veya sık hata oluyorsa Varsayılan model ayarlarına dönün.',
      'Varsayılan model ayarları mevcut API anahtarlarınızı, model kanallarınızı ve yedek modellerinizi kullanmaya devam eder.',
    ],
  },
  'settings.ai_model.OPENCODE_CLI_MODEL': {
    title: 'OpenCode CLI Modeli',
    summary: 'OpenCode run komutuna --model ile verilen isteğe bağlı model adı.',
    usage: 'Yalnızca Analiz Üretim Yöntemi OpenCode CLI ise geçerlidir. Boş bırakırsanız DSA --model göndermez ve OpenCode kendi yerel varsayılan modelini kullanır.',
    valueNotes: [
      'Modelin kullanılabilirliği ve oturum açma, yerel OpenCode kurulumunuza bağlıdır.',
      'Girilen değer tek bir komut parametresi olarak gönderilir; boşluk veya kabuk özel karakteri içeremez.',
    ],
    impact: [
      'OpenCode CLI ile yapılan normal analizi, piyasa özetini ve metin üretimini etkiler. AI Sor\'u etkilemez.',
    ],
  },
  'settings.ai_model.GENERATION_FALLBACK_BACKEND': {
    title: 'Yedek Üretim Yöntemi',
    summary: 'Ana yöntem başarısız olduğunda hangi üretim yöntemlerinin hangi sırayla deneneceğini belirler.',
    usage: 'gemini_cli,codex_cli,litellm gibi virgülle ayrılmış sıralı bir liste girin; ana yöntem başarısız olunca sırayla denenir. Boş bırakılırsa hata hemen döndürülür; litellm, Varsayılan model ayarları demektir ve normal modelinizi dener.',
    valueNotes: [
      'Bir modelden diğerine geçiş için yedek modelleri kullanın; bu alan yalnızca yerel CLI ile Varsayılan model ayarları arasındaki geçişi yönetir.',
      'Ana yöntem zaten Varsayılan model ayarlarıysa bu alanın ek bir etkisi yoktur.',
      'Ana yöntemle aynı olan ve tekrar eden değerler yok sayılır; yedeğe geçilemeyen bir hata zinciri durdurur.',
    ],
    impact: [
      'Hisse analizi, piyasa özeti ve serbest metin üretiminde yerel CLI hatalarının nasıl ele alınacağını etkiler.',
    ],
    notes: [
      'Yerel CLI hatalarını hemen görmek istiyorsanız Devre dışı\'nı, bulut modeline geçiş uygunsa Varsayılan model ayarlarını seçin.',
    ],
  },
  'settings.ai_model.GENERATION_BACKEND_TIMEOUT_SECONDS': {
    title: 'Üretim Zaman Aşımı (Saniye)',
    summary: 'Tek bir model üretiminin en fazla ne kadar bekleyebileceğini sınırlar.',
    usage: 'Varsayılan 300 saniyedir. Daha çok yerel CLI ile üretimde geçerlidir.',
    valueNotes: [
      'Süre dolunca üretim durdurulur ve açık bir zaman aşımı hatası kaydedilir.',
    ],
  },
  'settings.ai_model.GENERATION_BACKEND_MAX_OUTPUT_BYTES': {
    title: 'En Büyük Çıktı Boyutu (Bayt)',
    summary: 'Tek bir yerel komut satırı üretiminden en fazla ne kadar çıktı okunacağını sınırlar.',
    usage: 'Varsayılan 1048576 bayttır. Daha büyük çıktı çözümlenmez ve çıktının çok büyük olduğu hatası kaydedilir.',
    valueNotes: [
      'Günlüklerde yalnızca gizlenmiş kısa parçalar görünür; analizin tamamı, ortam değişkenleri, gizli anahtarlar veya yerel yollar yazılmaz.',
    ],
  },
  'settings.ai_model.GENERATION_BACKEND_MAX_CONCURRENCY': {
    title: 'Eşzamanlı Üretim Sınırı',
    summary: 'Aynı anda en fazla kaç model üretiminin çalışabileceğini sınırlar.',
    usage: 'Varsayılan 1\'dir. Yerel CLI kullanılırken gerçek sayı, Yerel CLI Eşzamanlılık Sınırı ile de kısıtlanır.',
    valueNotes: [
      'Varsayılan model ayarlarında eşzamanlı analiz sayısını değiştirmez.',
    ],
  },
  'settings.ai_model.LOCAL_CLI_BACKEND_MAX_CONCURRENCY': {
    title: 'Yerel CLI Eşzamanlılık Sınırı',
    summary: 'Aynı anda en fazla kaç yerel komut satırı üretiminin çalışabileceğini sınırlar.',
    usage: 'Aynı anda birden fazla yerel CLI açılıp bilgisayarı yavaşlatmasın diye varsayılan 1\'dir.',
    valueNotes: [
      'Sonuçtaki sayı hiçbir zaman Eşzamanlı Üretim Sınırı\'nı aşmaz.',
    ],
  },
  'settings.ai_model.LITELLM_MODEL': {
    title: 'Ana Model',
    summary: 'Normal analizlerde kullanılan varsayılan LLM modelini seçer.',
    usage: 'deepseek/deepseek-v4-flash, gemini/gemini-3.1-pro-preview veya ollama/qwen3:8b gibi sağlayıcı/model biçimini kullanın.',
    valueNotes: [
      'Çalışma önceliği: LITELLM_CONFIG > LLM_CHANNELS > eski sağlayıcı anahtarları.',
      'Boş bırakılırsa sistem, mevcut API anahtarlarından veya kanallardan bir model belirlemeye çalışır.',
      'Ajan için AGENT_LITELLM_MODEL kullanılabilir; boşsa ana model geçerli olur.',
    ],
    impact: [
      'Normal hisse analizini, piyasa özetini, rapor üretimini ve ayrı modeli olmayan Ajan çağrılarını etkiler.',
    ],
    notes: [
      'Sağlayıcı öneki yazılmazsa LiteLLM hangi API anahtarını kullanacağını bilemeyebilir.',
      'Ollama için OPENAI_BASE_URL yerine OLLAMA_API_BASE veya bir Ollama kanalı kullanın.',
    ],
  },
  'settings.ai_model.AGENT_LITELLM_MODEL': {
    title: 'Ajan Ana Modeli',
    summary: 'Ajan akışları için ayrı bir model belirler.',
    usage: 'Sağlayıcı/model biçimini kullanın. Boşsa Ajan normal ana modeli kullanır. AI Sor\'da Codex yerel Ajan seçiliyken değer korunur ama kullanılmaz.',
    valueNotes: [
      'Ajanın daha güçlü akıl yürütmeye veya daha uzun bağlama ihtiyacı olduğunda işe yarar.',
      'Yalnızca Ajan akışlarını etkiler.',
    ],
    impact: [
      'Varsayılan modelle çalışan Ajan sohbetini, strateji seçimini ve Ajan araç çağrılarını etkiler; Codex yerel Ajan\'ı etkilemez.',
    ],
    notes: [
      'Modele etkin kanallardan, YAML yönlendirmesinden veya eski sağlayıcı anahtarlarından erişilebildiğinden emin olun.',
    ],
  },
  'settings.ai_model.LITELLM_FALLBACK_MODELS': {
    title: 'Yedek Modeller',
    summary: 'Ana model başarısız olduğunda sırayla denenen modeller.',
    usage: 'Virgülle ayrılmış sağlayıcı/model değerleri girin.',
    valueNotes: [
      'Yedekler yalnızca ana model başarısız olunca çalışır.',
      'Kanal düzenleyici kaydederken, erişilemeyen yönetilen sağlayıcı kayıtlarını listeden çıkarır.',
    ],
    impact: [
      'LLM erişimini daha güvenilir yapar; ancak maliyeti, gecikmeyi ve sağlayıcı davranışını değiştirebilir.',
    ],
    notes: [
      'Ana modeli yedek listesinde tekrar etmeyin.',
    ],
  },
  'settings.ai_model.LITELLM_CONFIG': {
    title: 'Gelişmiş Yönlendirme YAML\'ı',
    summary: 'Uzman kurulumlar için LiteLLM\'in kendi YAML yönlendirme dosyasını gösterir.',
    usage: './litellm_config.yaml gibi, çalışan sürecin erişebildiği bir yol girin.',
    valueNotes: [
      'Geçerli bir model_list, kanallardan ve eski anahtarlardan önceliklidir.',
      'Web\'deki kanal düzenleyici YAML dosyasını değiştirmez.',
    ],
    impact: [
      'Model yönlendirmesini, yedekleri ve kullanılabilir modelleri etkiler.',
    ],
    notes: [
      'YAML okunamazsa sistem kanallara veya eski ayarlara döner.',
    ],
  },
  'settings.ai_model.LLM_CHANNELS': {
    title: 'LLM Kanalları',
    summary: 'Birden fazla sağlayıcı, anahtar ve yedek için model kanallarını tanımlar; kanallar görsel olarak da yönetilebilir.',
    usage: 'deepseek,aihubmix gibi virgülle ayrılmış adlar girin; ardından her kanal için LLM_<NAME>_BASE_URL, LLM_<NAME>_API_KEY(S) ve LLM_<NAME>_MODELS değerlerini ayarlayın.',
    valueNotes: [
      'Kanal modu etkinken sistem önce kanal ayarlarını okur.',
      'Docker veya GitHub Actions\'ın verdiği ortam değişkenleri, Web ayarlar sayfasından kaydedilen değerleri geçersiz kılabilir.',
      'Kanal düzenleyicide kaydetmek yalnızca gönderilen anahtarları günceller; eski ayarları sessizce taşımaz.',
    ],
    impact: [
      'Ana, Ajan, yedek ve Vision modellerinin seçilebileceği kaynakları etkiler.',
    ],
    notes: [
      'Eski anahtarların ve kanalların aynı anda etkin olmasını beklemeyin.',
      'GitHub Actions\'ta özel kanal adları için genellikle workflow\'da açık env eşlemesi gerekir.',
    ],
  },
  'settings.ai_model.LLM_TEMPERATURE': {
    title: 'Sıcaklık (Temperature)',
    summary: 'Çıktının ne kadar rastgele olacağını belirler.',
    usage: '0.0 ile 2.0 arasında bir değer girin. Düşük değerler daha tutarlı, yüksek değerler daha çeşitli sonuç verir.',
    valueNotes: [
      'Kararlı ve yapılandırılmış çıktı için düşük değer kullanın.',
      'Genel varsayılan 0.7\'dir.',
    ],
    impact: [
      'Raporların dilini ve yapılandırılmış çıktının kararlılığını etkiler.',
    ],
    notes: [
      'Sınırlar sağlayıcıya göre değişebilir.',
    ],
  },
  'settings.ai_model.LLM_PROMPT_CACHE_TELEMETRY_ENABLED': {
    title: 'İstem Önbelleği Kaydı',
    summary: 'Sağlayıcının istem önbelleği kullanımını ve standart biçime çevrilmiş teşhis bilgisini kaydeder.',
    usage: 'Varsayılan olarak açıktır. Kapatılırsa sağlayıcının ham kullanım JSON\'u, standart önbellek alanları ve önbellek kararı teşhisleri saklanmaz; temel token kullanımı etkilenmez.',
    valueNotes: [
      'Sağlayıcının kendi örtük önbelleğini yönetmez ve istek parametrelerini değiştirmez.',
    ],
    impact: [
      'llm_usage içindeki sağlayıcı ve önbellek kayıtlarının eksiksizliğini etkiler.',
    ],
    notes: [
      'Önbellek isabetlerini veya sağlayıcı kullanım biçimlerini incelerken açık tutun.',
    ],
  },
  'settings.ai_model.LLM_PROMPT_CACHE_HINTS_ENABLED': {
    title: 'İstem Önbelleği İpuçları',
    summary: 'Ana analiz yolunun, doğrulanmış sağlayıcılara özel önbellek ipuçları göndermesine izin verir.',
    usage: 'Varsayılan olarak kapalıdır. Açıkken prompt_cache_key, cache_control veya user_id gibi ipuçları yalnızca kayıtta doğrulanmış ya da denenmiş sağlayıcı/yol kayıtlarına gönderilir.',
    valueNotes: [
      'Bilinmeyen OpenAI uyumlu ağ geçitlerinde yalnızca kayıt tutulur; önbellek parametresi kendiliğinden gönderilmez.',
    ],
    impact: [
      'Yalnızca ana analiz yolunda sağlayıcıya giden isteğin biçimini değiştirebilir. Ajan yolu şu anda teşhis kaydeder ama ipucu göndermez.',
    ],
    notes: [
      'Yalnızca mevcut LiteLLM sürümü ve sağlayıcı yolu istek biçimi testlerini geçtikten sonra açın.',
    ],
  },
  'settings.ai_model.LLM_PROMPT_CACHE_DIAGNOSTICS_LEVEL': {
    title: 'İstem Önbelleği Teşhisi',
    summary: 'İstem önbelleği yeteneği ve ipucu kararlarına ait teşhis düzeyini belirler.',
    usage: 'İzin verilen değerler off, basic ve debug\'dır. Geçersiz değerler off sayılır.',
    valueNotes: [
      'basic yalnızca sağlayıcı, API yüzeyi, doğrulama durumu, ipucu uygulandı mı ve kapatılma nedeni gibi sabit değerleri içerir.',
      'debug, HMAC\'ten türetilen yol/önbellek teşhislerini ve eşleşen caps id\'yi içerebilir; ham istemleri, istek gövdelerini, mesaj içeriğini, webhook\'ları ve API anahtarlarını yine içermez.',
    ],
    impact: [
      'Bakım yapanların önbellek yeteneği eşleşmesini ve ipucu uygulamasını ne kadar görebileceğini etkiler.',
    ],
    notes: [
      'debug teşhisleri yalnızca gizlenmiş günlükler ve testte gözlenebilen nesneler içindir; provider_usage_json\'a yazılmaz.',
    ],
  },
  'settings.ai_model.LLM_USAGE_HMAC_SECRET': {
    title: 'LLM Kullanım HMAC Anahtarı',
    summary: 'LLM kullanım kayıtlarındaki mesaj düzeyi HMAC parmak izlerini imzalar.',
    usage: 'Genellikle boş bırakın; sunucu yerel bir gizli anahtar dosyası oluşturur. Yalnızca birden fazla kurulumun HMAC\'lerini karşılaştırmak istiyorsanız girin ve openssl rand -hex 32 çıktısı gibi güçlü, rastgele bir değer kullanın.',
    valueNotes: [
      'Bu anahtar sağlayıcılara gönderilmez; istemleri, model parametrelerini veya raporları değiştirmez.',
      'Anahtarı değiştirirken LLM_USAGE_HMAC_KEY_VERSION değerini de güncelleyin.',
    ],
    impact: [
      'llm_usage içindeki messages_hmac, system_message_hmac ve user_message_hmac değerlerinin karşılaştırılabilirliğini etkiler.',
    ],
    notes: [
      'Oturum açma gizli anahtarını burada kullanmayın; gerçek değeri sürüm kontrolüne, issue\'lara, günlüklere veya ekran görüntülerine koymayın.',
    ],
  },
  'settings.ai_model.LLM_USAGE_HMAC_KEY_VERSION': {
    title: 'LLM Kullanım HMAC Anahtar Sürümü',
    summary: 'Kullanılan LLM kullanım HMAC anahtarının sürüm etiketidir.',
    usage: 'LLM_USAGE_HMAC_SECRET değiştiğinde güncelleyin, örneğin prod-2026-06.',
    valueNotes: [
      'Ayarlanmazsa varsayılan local-v1\'dir.',
    ],
    impact: [
      'Farklı HMAC anahtarlarının veya kurulumların yanlışlıkla karşılaştırılmasını önler.',
    ],
    notes: [
      'Bu yalnızca bir sürüm etiketidir, gizli anahtar değildir.',
    ],
  },
  'settings.ai_model.provider_keys': {
    title: 'Sağlayıcı API Anahtarı',
    summary: 'Model sağlayıcıları veya ağ geçitleri için erişim anahtarlarını ayarlar.',
    usage: 'Anahtarı sağlayıcının panelinden oluşturun. Çoklu anahtar alanlarında dönüşümlü kullanım veya yük dağıtımı için anahtarları virgülle ayırın.',
    valueNotes: [
      'Gizli alanlar Web ayarlar sayfasında maskelenir.',
      'Kanal modu önce LLM_<NAME>_API_KEY(S) değerini okur.',
    ],
    impact: [
      'Bu sağlayıcının model çağrılarını, bağlantı denemelerini ve model keşfini etkiler.',
    ],
    notes: [
      'Gerçek anahtarları issue\'larda, günlüklerde veya ekran görüntülerinde paylaşmayın.',
    ],
  },
  'settings.ai_model.anspire_llm': {
    title: 'Anspire LLM Ağ Geçidi',
    summary: 'Anspire API anahtarlarını OpenAI uyumlu bir LLM ağ geçidi olarak kullanır.',
    usage: 'ANSPIRE_LLM_ENABLED bu yolu açıp kapatır; ANSPIRE_LLM_BASE_URL ağ geçidi adresini, ANSPIRE_LLM_MODEL ise ana model açıkça seçilmediğinde kullanılacak varsayılan modeli belirler.',
    valueNotes: [
      'Bu yol daha çok LLM_CHANNELS veya LITELLM_MODEL kullanılmayan basit kurulumlar içindir.',
      'LITELLM_CONFIG, LLM_CHANNELS veya açık bir LITELLM_MODEL varsa mevcut öncelik sırası geçerlidir.',
    ],
    impact: [
      'Anspire anahtarları LLM çağrılarında kullanıldığında geçerli olan varsayılan ağ geçidini ve modeli etkiler.',
    ],
    notes: [
      'Anspire anahtarını kullanırken Base URL\'yi başka bir sağlayıcıya yönlendirmeyin.',
    ],
  },
  'settings.data_source.TUSHARE_TOKEN': {
    title: 'Tushare Token',
    summary: 'Tushare Pro verilerine erişim için kullanılan token.',
    usage: 'Tushare hesabınızdaki token\'ı yapıştırın.',
    valueNotes: [
      'Kullanabileceğiniz API\'ler Tushare yetki düzeyinize bağlıdır.',
    ],
    impact: [
      'Bazı Çin A hissesi temel verilerini, hisse listelerini ve ek verileri etkiler.',
    ],
    notes: [
      'Token\'ı depoya eklemeyin veya herkese açık günlüklere yazdırmayın.',
    ],
  },
  'settings.data_source.TICKFLOW_API_KEY': {
    title: 'TickFlow API Anahtarı',
    summary: 'Çin A hisseleri için isteğe bağlı TickFlow günlük mumlarını, canlı fiyatları, hisse listesi/adı sorgusunu ve piyasa özeti verisini açar.',
    usage: 'TickFlow API anahtarınızı buraya yapıştırın. Boşsa sistem diğer veri kaynakları ve yedek yollarla devam eder.',
    valueNotes: [
      'Bu anahtar isteğe bağlıdır, ana analiz için gerekmez.',
      'Toplu günlük mum, canlı fiyat, düzeltme katsayısı ve derinlik hakları TickFlow planına göre değişebilir.',
    ],
    impact: [
      'Çin A hisselerinin günlük veri yedeğini, canlı fiyatları, hisse listesi/adı sorgusunu ve piyasa özeti kapsamını etkiler.',
    ],
    notes: [
      'Gerçek anahtarları issue\'larda, günlüklerde veya ekran görüntülerinde paylaşmayın.',
    ],
  },
  'settings.data_source.TICKFLOW_PRIORITY': {
    title: 'TickFlow Günlük Mum Önceliği',
    summary: 'TickFlow\'un, Çin A hisselerinin günlük mum veri kaynakları sırasındaki yerini belirler.',
    usage: 'Tam sayı girin. Küçük sayılar daha önce denenir. Varsayılan 2\'dir. TICKFLOW_API_KEY ayarlı değilse etkisi yoktur.',
    valueNotes: [
      'Bu ayar yalnızca günlük mum ve genel veri kaynağı sırasını etkiler; canlı fiyat kaynaklarının sırasını belirlemez.',
    ],
    impact: [
      'Çin A hisselerinde günlük mumların hangi sırayla alınacağını etkiler. Canlı fiyatlar ayrıca REALTIME_SOURCE_PRIORITY ile yönetilir.',
    ],
    notes: [
      'Bu değeri yalnızca TickFlow günlük mumlarının daha önce denenmesini istiyorsanız düşürün. TickFlow canlı fiyatlarını da kullanmak için REALTIME_SOURCE_PRIORITY\'ye tickflow ekleyin.',
    ],
  },
  'settings.data_source.TICKFLOW_KLINE_ADJUST': {
    title: 'TickFlow Mum Düzeltmesi',
    summary: 'TickFlow günlük mumlarının düzeltme biçimini belirler.',
    usage: 'İzin verilen değerler none, forward, backward, forward_additive ve backward_additive\'dir. Varsayılan none\'dır.',
    valueNotes: [
      'none, mevcut düzeltmesiz teknik gösterge temelini korur.',
    ],
    impact: [
      'TickFlow günlük mumlarından hesaplanan hareketli ortalamaları, fiyat değişimlerini ve diğer teknik göstergeleri etkiler.',
    ],
    notes: [
      'Bilerek düzeltilmiş mum kullanmak istemiyorsanız varsayılan none\'da bırakın.',
    ],
  },
  'settings.data_source.TICKFLOW_BATCH_DAILY_ENABLED': {
    title: 'TickFlow Toplu Günlük Ön Yükleme',
    summary: 'Toplu analizde günlük mum önbelleğinin önce TickFlow toplu API\'siyle doldurulup doldurulmayacağını belirler.',
    usage: 'Varsayılan olarak açıktır. Planınızda toplu günlük veri hakkı yoksa sistem bu hatayı kısa süre hatırlar ve yedek kaynaklarla devam eder.',
    valueNotes: [
      'Dışa açık get_daily_data çağrı yolunu değiştirmez; yalnızca hisse çağrılarından önce süreç içi önbelleği doldurur.',
    ],
    impact: [
      'Toplu veri hakkı varsa, birden fazla Çin A hissesi analiz edilirken tekrarlanan günlük mum isteklerini azaltabilir.',
    ],
    notes: [
      'Yetki hataları akışı durdurmaz ve mevcut yedek kaynakları engellemez.',
    ],
  },
  'settings.data_source.TICKFLOW_BATCH_SIZE': {
    title: 'TickFlow Toplu İstek Boyutu',
    summary: 'Günlük mum ve canlı fiyatlarda, tek bir TickFlow toplu isteğindeki en fazla hisse sayısını belirler.',
    usage: 'Pozitif tam sayı girin. Varsayılan 100\'dür. Daha uzun listeler birden fazla isteğe bölünür.',
    valueNotes: [
      'Çok büyük gruplar plan veya sunucu sınırına takılabilir; varsayılan genellikle uygundur.',
    ],
    impact: [
      'TickFlow toplu ön yüklemesindeki istek sayısını ve istek başına yükü etkiler.',
    ],
    notes: [
      'Bu ayar yalnızca TickFlow toplu yollarını etkiler.',
    ],
  },
  'settings.data_source.stock_index_remote': {
    title: 'Uzak Hisse Dizini',
    summary: 'Hisse adı tamamlama dizininin en son halini GitHub main dalından alır ve yerelde saklar.',
    usage: 'Varsayılan olarak açıktır. GitHub raw\'a erişilemiyorsa kapatın. Adres, denetim sıklığı ve zaman aşımı sistemde sabittir.',
    valueNotes: [
      'Sistem GitHub\'a sık erişmemek için güncellemeleri 48 saatte bir denetler.',
      'Uzak denetim hataları Web arayüzünü veya analizi engellemez.',
    ],
    impact: [
      'Web\'deki otomatik tamamlamada ve sunucudaki hisse adı çözümlemesinde adların güncelliğini etkiler.',
    ],
    notes: [
      'Uzaktan indirme başarısız olursa uygulama mevcut önbelleği veya birlikte gelen dizini kullanır.',
    ],
  },
  'settings.base.SCREENING_ENABLED': {
    title: 'Hisse Tarama',
    summary: 'AlphaSift örnek alınarak hazırlanan Tarama sayfasını açıp kapatır.',
    usage: 'Varsayılan olarak kapalıdır. Tarama sayfasını ve tarama stratejilerini kullanmak için true yapın.',
    valueNotes: [
      'Tarama sonuçları yalnızca araştırma desteği içindir, yatırım tavsiyesi değildir.',
    ],
    impact: [
      'Web\'deki tarama girişini, strateji yüklemeyi ve tarama API\'sini etkiler.',
    ],
    notes: [
      'Kapatmak mevcut analizi, raporları veya bildirimleri etkilemez.',
    ],
  },
  'settings.data_source.REALTIME_SOURCE_PRIORITY': {
    title: 'Canlı Fiyat Kaynak Önceliği',
    summary: 'Canlı fiyatlar için kaynakların sırasını belirler.',
    usage: 'Kaynak adlarını virgülle ayırarak girin; sistem onları sırayla dener.',
    valueNotes: [
      'Öndeki kaynaklar tercih edilir; başarısız olursa sonrakine geçilir.',
    ],
    impact: [
      'Güncel fiyatı, seans içi analizi ve canlı fiyata dayanan rapor alanlarını etkiler.',
    ],
    notes: [
      'Tek bir kaynağın hatasında sonraki kaynağa geçilir.',
    ],
  },
  'settings.data_source.realtime_quotes': {
    title: 'Canlı Fiyatlar',
    summary: 'Canlı fiyatların ve seans içi teknik göstergelerin kullanılıp kullanılmayacağını belirler.',
    usage: 'Aç/kapa alanları true/false alır. Kaynak sırası ayrıca REALTIME_SOURCE_PRIORITY ile belirlenir.',
    valueNotes: [
      'Canlı fiyatlar kapatılırsa geçmiş kapanış fiyatları kullanılır.',
      'Canlı teknik göstergeler seans içi fiyatları kullanır.',
    ],
    impact: [
      'Güncel fiyatı, teknik göstergeleri, seans içi analizi ve rapor alanlarını etkiler.',
    ],
    notes: [
      'Tek bir kaynağın hatasında sonraki kaynağa geçilir.',
    ],
  },
  'settings.data_source.search_api_keys': {
    title: 'Arama API Anahtarları',
    summary: 'Haber ve web bilgisi için kullanılan dış arama servislerini ayarlar.',
    usage: 'Çoklu anahtar alanlarında anahtarları virgülle ayırın.',
    valueNotes: [
      'Arama sonuçları haberleri, duyuruları ve piyasa bağlamını zenginleştirir.',
    ],
    impact: [
      'Raporlardaki ve Ajan akışlarındaki haber kapsamını ve dış bilgiyi etkiler.',
    ],
    notes: [
      'Arama servislerinin kotası, hız sınırı ve bölgesel erişimi farklı olabilir.',
    ],
  },
  'settings.data_source.SEARXNG_BASE_URLS': {
    title: 'SearXNG Adresleri',
    summary: 'Kendi kurduğunuz veya güvendiğiniz SearXNG arama sunucularını ayarlar.',
    usage: 'Adresleri virgülle ayırın. Kendi sunucunuzda JSON çıktısı açık olmalıdır.',
    valueNotes: [
      'Herkese açık sunucu keşfi kapalıysa yalnızca bu sunucular kullanılır.',
    ],
    impact: [
      'Ücretli arama anahtarı yokken yapılan yedek web aramasını etkiler.',
    ],
    notes: [
      'Sürekli kullanımda herkese açık sunucular yerine kendi sunucunuzu veya güvendiklerinizi tercih edin.',
    ],
  },
  'settings.data_source.ENABLE_CHIP_DISTRIBUTION': {
    title: 'Maliyet Dağılımı Analizi',
    summary: 'Yatırımcıların maliyet dağılımı (chip distribution) analizini açıp kapatır.',
    usage: 'Bulut kurulumunda veya veri kaynaklarında sorun yaşanıyorsa false yapın.',
    valueNotes: [
      'Kapatmak ilgili veri çağrılarını ve hata kayıtlarını azaltır.',
    ],
    impact: [
      'Raporlardaki maliyet dağılımı ve maliyet bölgesi analizini etkiler.',
    ],
    notes: [
      'Bu özellik dış veri kaynağının kararlılığına bağlıdır.',
    ],
  },
  'settings.data_source.news_window': {
    title: 'Haber Penceresi',
    summary: 'Hangi yaştan eski haberlerin analize alınmayacağını belirler.',
    usage: 'NEWS_MAX_AGE_DAYS üst sınırı, NEWS_STRATEGY_PROFILE ise profili belirler.',
    valueNotes: [
      'Geçerli pencere iki değerle birlikte sınırlanır.',
    ],
    impact: [
      'Haber miktarını, haberlerin güncelliğini ve rapor uzunluğunu etkiler.',
    ],
    notes: [
      'Çok geniş pencere eski haberleri katabilir; çok dar pencere yavaş gelişen olayları kaçırabilir.',
    ],
  },
  'settings.data_source.BIAS_THRESHOLD': {
    title: 'MA5 Sapma Eşiği',
    summary: 'Fiyatın MA5\'ten (5 günlük ortalama) sapması için risk uyarısı eşiğini belirler.',
    usage: 'Yüzde girin. Fiyatın MA5\'ten sapması eşiği aşarsa rapor, yükselişi kovalamaya karşı uyarabilir veya ortalamaya dönüş riskini belirtebilir.',
    valueNotes: [
      'Güçlü trenddeki hisselerde eşik, çalışma kurallarına göre genişletilebilir.',
    ],
    impact: [
      'Yükselişi kovalama, ortalamadan sapma ve işlem önerileriyle ilgili teknik uyarıları etkiler.',
    ],
    notes: [
      'Çok düşük değer gereksiz uyarı üretir; çok yüksek değer yükselişi kovalama uyarılarını zayıflatır.',
    ],
  },
  'settings.data_source.pytdx': {
    title: 'Pytdx Sunucuları',
    summary: 'Tongdaxin fiyat sunucularını ayarlar ve yerleşik varsayılanların yerine geçer.',
    usage: 'Tek sunucu için PYTDX_HOST/PYTDX_PORT, birden fazla ip:port için PYTDX_SERVERS kullanın. PYTDX_SERVERS önceliklidir.',
    valueNotes: [
      'Birden fazla sunucuyu virgülle ayırın; sistem onları ayardaki gibi dener.',
    ],
    impact: [
      'Pytdx veri kaynağı kullanılırken fiyat bağlantısını ve erişilebilirliği etkiler.',
    ],
    notes: [
      'Bir sunucuya erişilemezse yedek veri kaynaklarına güvenin; tek ve kararsız bir sunucuya bağlı kalmayın.',
    ],
  },
  'settings.ai_model.legacy_provider_params': {
    title: 'Eski Sağlayıcı Parametreleri',
    summary: 'Eski, sağlayıcıya özel yollar için model adını, sıcaklığı veya token sınırını ayarlar.',
    usage: 'Bu alanlar eski ayarları korumak içindir. Yeni kurulumlarda LITELLM_MODEL, LITELLM_FALLBACK_MODELS, VISION_MODEL, LLM_TEMPERATURE veya LLM Kanallarını tercih edin.',
    valueNotes: [
      'LLM Kanalları etkinken ilgili eski alanlar genellikle bu formda gizlenir.',
      'Bu alanlar yalnızca eşleşen eski sağlayıcı yolunu etkiler ve kanallara kendiliğinden taşınmaz.',
    ],
    impact: [
      'Kanal/YAML yönlendirmesi kullanılmadığında eski sağlayıcının model seçimini ve örnekleme parametrelerini etkiler.',
    ],
    notes: [
      'Hem eski alanlar hem de Kanallar varsa ayarlar sayfasında gösterilen çalışma kaynağı geçerlidir.',
    ],
  },
  'settings.ai_model.OPENAI_BASE_URL': {
    title: 'OpenAI Uyumlu Base URL',
    summary: 'OpenAI uyumlu bir servisin kök adresini belirler.',
    usage: 'Genellikle /v1 ile biter. Resmî API\'ler, ağ geçitleri ve yerel servisler farklı adresler kullanır.',
    valueNotes: [
      'Base URL, API anahtarının sağlayıcısıyla aynı olmalıdır.',
      'Gemini veya Anthropic\'in resmî yolları genellikle OPENAI_BASE_URL kullanmaz.',
    ],
    impact: [
      'Eski OpenAI uyumlu model çağrılarını etkiler.',
    ],
    notes: [
      'Kanal modunda her kanalın kendi LLM_<NAME>_BASE_URL değerini tercih edin.',
    ],
  },
  'settings.notification.webhooks': {
    title: 'WeChat Work Webhook',
    summary: 'Rapor gönderimi için WeChat Work (kurumsal WeChat) grup botu webhook\'unu ayarlar.',
    usage: 'WeChat Work\'te bir grup botu oluşturun ve qyapi.weixin.qq.com/cgi-bin/webhook/send ile başlayan Webhook URL\'sini yapıştırın.',
    valueNotes: [
      'Webhook adresleri çoğu zaman gizli token içerir.',
      'Platformların mesaj uzunluğu, biçimi ve hız sınırları farklıdır.',
    ],
    impact: [
      'İlgili webhook kanalına gönderimi etkiler.',
    ],
    notes: [
      'Tek bir bildirim hatası ana analizi durdurmaz.',
    ],
  },
  'settings.notification.chat_bots': {
    title: 'Sohbet Platformu Botları',
    summary: 'Discord, Slack, Pushover, ServerChan ve benzeri kanalları ayarlar.',
    usage: 'Platform için Webhook veya Bot Token yöntemini seçin; Bot yönteminde genellikle kanal kimliği de gerekir.',
    valueNotes: [
      'Hem Bot hem Webhook ayarlıysa mevcut kod yöntemlerden birine öncelik verebilir.',
    ],
    impact: [
      'İlgili sohbet bildirim kanalını etkiler.',
    ],
    notes: [
      'Bot token\'ları, webhook adresleri ve SendKey\'ler gizli bilgidir.',
    ],
  },
  'settings.notification.DINGTALK_STREAM_ENABLED': {
    title: 'DingTalk Stream Modu',
    summary: 'DingTalk uygulama botunun uzun bağlantı modunu açar. Normal DingTalk grup webhook\'unun anahtarı değildir.',
    usage: 'Önce bir DingTalk uygulama botu oluşturun, ardından DINGTALK_APP_KEY ve DINGTALK_APP_SECRET değerlerini girin.',
    valueNotes: [
      'true, DingTalk uygulama botunun stream/uzun bağlantı modunda çalışmasına izin verir.',
      'false bu modu kapatır; CUSTOM_WEBHOOK_URLS içindeki DingTalk grup webhook\'ları özel webhook yolunu kullanmaya devam eder.',
    ],
    impact: [
      'DingTalk uygulama botuyla etkileşimi ve uzun bağlantı yollarını etkiler.',
      'Özel webhook bildirimlerini değiştirmez.',
    ],
    notes: [
      'Kaydettikten sonra ilgili bot/servis sürecini yeniden başlatın; mevcut uzun bağlantılar kendiliğinden yenilenmez.',
      'Stream modunu ve grup botu Webhook\'unu aynı gönderim yolu sanmayın.',
    ],
  },
  'settings.notification.DINGTALK_WEBHOOK_URL': {
    title: 'DingTalk Grup Botu Webhook',
    summary: 'Bildirimleri, App/Stream modundan ayrı olarak normal bir DingTalk grup botu webhook\'uyla gönderir.',
    usage: 'DingTalk grubuna özel bir bot ekleyin ve oapi.dingtalk.com/robot/send ile başlayan webhook adresini yapıştırın.',
    valueNotes: [
      'Webhook bir access_token içerir ve gizli bilgi olarak ele alınmalıdır.',
      'Anahtar kelime güvenliği açıksa bildirim içeriğinde ayarlı anahtar kelime bulunmalıdır.',
    ],
    impact: [
      'DingTalk grup botu bildirimlerinin nereye gideceğini belirler.',
    ],
    notes: [
      'Buraya App Key girmeyin; App/Stream modunun ayarları ayrıdır.',
    ],
  },
  'settings.notification.DINGTALK_SECRET': {
    title: 'DingTalk Grup Botu İmza Anahtarı',
    summary: 'DingTalk grup botunun güvenlik ayarlarındaki SEC ile başlayan imza anahtarını ayarlar.',
    usage: 'Yalnızca bot için imzalama açıksa girin; değilse boş bırakın.',
    valueNotes: [
      'Bu gizli bir bilgidir ve Web ayarlarında maskelenir.',
    ],
    impact: [
      'Ayarlandığında her webhook isteğine timestamp ve sign parametreleri eklenir.',
    ],
    notes: [
      'DingTalk hem anahtar kelime hem imza güvenliği isteyebilir; ikisini ayrı ayrı ayarlayın.',
    ],
  },
  'settings.notification.CUSTOM_WEBHOOK_URLS': {
    title: 'Özel Webhook\'lar',
    summary: 'Raporları POST JSON kabul eden herhangi bir servise gönderir.',
    usage: 'Adresleri virgülle ayırın. JSON gövdesi CUSTOM_WEBHOOK_BODY_TEMPLATE ile özelleştirilebilir.',
    valueNotes: [
      'Şablonun sonucu bir JSON nesnesi olmalıdır.',
      'Geçersiz JSON oluşmaması için $content_json ve $title_json kullanmayı tercih edin.',
      'Docker bu yer tutucuları .env dosyasına $$content_json / $$title_json olarak kaydeder; çalışırken tek $ biçimine döner.',
      'Bu ayar yalnızca özel webhook içeriğini etkiler; LLM sağlayıcısını, modelini, Base URL\'yi veya yönlendirme önceliğini değiştirmez.',
    ],
    impact: [
      'AstrBot, NapCat veya kendi kurduğunuz gönderim servislerini etkiler.',
    ],
    notes: [
      'Birden fazla hedef eklemeden önce tek bir webhook\'u deneyin.',
    ],
  },
  'settings.notification.WEBHOOK_VERIFY_SSL': {
    title: 'Webhook SSL Doğrulaması',
    summary: 'Webhook isteklerinde HTTPS sertifikasının doğrulanıp doğrulanmayacağını belirler.',
    usage: 'Varsayılan true\'da bırakın. false\'u yalnızca güvendiğiniz iç ağdaki kendinden imzalı sertifikalar için kullanın.',
    valueNotes: [
      'Doğrulamayı kapatmak, araya girme (MITM) saldırılarına karşı korumayı zayıflatır.',
    ],
    impact: [
      'Özel webhook HTTPS isteklerindeki TLS doğrulamasını etkiler.',
    ],
    notes: [
      'İnternete açık ağlarda SSL doğrulamasını kapatmayın.',
    ],
  },
  'settings.report.REPORT_SUMMARY_ONLY': {
    title: 'Yalnızca Özet',
    summary: 'Hisse ayrıntılarını göndermeden yalnızca analiz özetini gönderir. Çok hisse izlerken hızlı bakış için kullanışlıdır.',
    usage: 'Açıkken bildirimde yalnızca genel özet yer alır. Kapalıyken her hissenin ayrıntılı analizi de eklenir.',
    valueNotes: [
      'Çok hisse izliyorsanız bildirimleri kısaltmak için açın.',
    ],
    impact: [
      'Bildirimlerin ayrıntı düzeyini etkiler.',
    ],
    notes: [
      'Web arayüzünde rapor görüntülemeyi etkilemez.',
    ],
  },
  'settings.report.REPORT_SHOW_LLM_MODEL': {
    title: 'Raporda Model Adını Göster',
    summary: 'Raporların altında kullanılan LLM modelinin adını gösterir.',
    usage: 'Açıkken bildirimin altında model adı görünür. Kapalıyken gizlenir.',
    valueNotes: [
      'Yalnızca rapor görünümünü etkiler; model seçimini, yönlendirmeyi veya ayar taşımayı etkilemez.',
    ],
    impact: [
      'Bildirim raporlarında model bilgisinin görünmesini etkiler.',
    ],
    notes: [
      'Model geçişi sorunlarını incelerken geçici olarak açabilirsiniz.',
    ],
  },
  'settings.notification.FEISHU_WEBHOOK_URL': {
    title: 'Feishu Webhook URL',
    summary: 'Analiz raporlarını özel bot webhook\'uyla bir Feishu grubuna gönderir.',
    usage: 'Hedef Feishu grubunda özel bir bot oluşturun ve open-apis/bot/v2/hook webhook adresini buraya yapıştırın.',
    valueNotes: [
      'İmzalama açıksa FEISHU_WEBHOOK_SECRET değerini de girin.',
      'Anahtar kelime koruması açıksa FEISHU_WEBHOOK_KEYWORD değerini de girin; gönderirken mesajın başına kendiliğinden eklenir.',
      'FEISHU_APP_ID / FEISHU_APP_SECRET uygulama, bulut belge veya Stream Bot modları içindir; grup webhook gönderimini açmaz.',
    ],
    impact: [
      'Yalnızca Feishu bildirim kanalını etkiler; gönderim hatası ana analizi durdurmaz.',
    ],
    notes: [
      'FEISHU_WEBHOOK_SECRET yerine FEISHU_APP_SECRET kullanmayın.',
      'Feishu\'da IP izin listesi açıksa çalışma ortamınızın dış IP adresini ekleyin.',
    ],
  },
  'settings.notification.FEISHU_STREAM_ENABLED': {
    title: 'Feishu Stream Modu',
    summary: 'Feishu uygulama botu / Stream Bot uzun bağlantı modunu açar. Feishu grup webhook\'unun anahtarı değildir.',
    usage: 'Yalnızca Feishu uygulaması oluşturulup yayımlandıktan, izinleri verildikten ve olayları ayarlandıktan sonra açın. FEISHU_APP_ID ve FEISHU_APP_SECRET de gereklidir.',
    valueNotes: [
      'true, Feishu uygulama botunun stream modunda çalışmasına izin verir.',
      'false stream modunu kapatır; grup mesajları FEISHU_WEBHOOK_URL ile gönderilmeye devam eder.',
      'Uygulama bilgileri veya bu ayar tek başına grup webhook gönderimini açmaz.',
    ],
    impact: [
      'Feishu uygulama botuyla etkileşimi veya Stream Bot yollarını etkiler.',
      'FEISHU_WEBHOOK_URL ile grup gönderiminin işleyişini değiştirmez.',
    ],
    notes: [
      'Kaydettikten sonra ilgili bot/servis sürecini yeniden başlatın; mevcut uzun bağlantılar kendiliğinden yenilenmez.',
      'Hatalar ana analizi değil, yalnızca Feishu uygulama botu yolunu etkiler.',
    ],
  },
  'settings.notification.FEISHU_CHAT_ID': {
    title: 'Feishu Uygulama Botu Hedefi',
    summary: 'Feishu uygulama botu bildirimleri için hedef chat_id (grup) veya open_id (birebir) değerini ayarlar.',
    usage: 'FEISHU_APP_ID ve FEISHU_APP_SECRET de ayarlı olmalıdır. Grup için oc_ ile başlayan chat_id kullanın. Birebir mesaj için ou_ ile başlayan open_id kullanın ve FEISHU_RECEIVE_ID_TYPE değerini open_id yapın.',
    valueNotes: [
      'FEISHU_APP_ID / FEISHU_APP_SECRET tek başına grup webhook gönderimini açmaz.',
      'Uygulama botu ve Webhook aynı anda kullanılmaz: webhook adresi önceliklidir; uygulama botu yalnızca webhook adresi yoksa kullanılır.',
    ],
    impact: [
      'Feishu uygulama botu bildirimlerinin nereye gideceğini etkiler.',
      'Gönderim hatası ana analizi durdurmaz.',
    ],
    notes: [
      'Uygulama botunun im:message:send_as_bot iznine ihtiyacı vardır.',
      'Birebir mesaj için hedef kullanıcının Feishu\'da uygulama botuyla daha önce sohbet açmış olması gerekir.',
    ],
  },
  'settings.notification.FEISHU_RECEIVE_ID_TYPE': {
    title: 'Feishu Alıcı Kimlik Türü',
    summary: 'FEISHU_CHAT_ID değerinin türünü belirtir: grup için chat_id, birebir mesaj için open_id.',
    usage: 'Gruplar için chat_id, belirli bir kullanıcıya birebir mesaj için open_id seçin.',
    valueNotes: [
      'Yalnızca FEISHU_CHAT_ID de ayarlıysa geçerlidir.',
      'Tür gerçek kimlikle uyuşmazsa gönderim, geçersiz receive_id hatasıyla başarısız olur.',
    ],
    impact: [
      'Feishu uygulama botu mesajlarının yönlendirilmesini etkiler.',
    ],
    notes: [
      'Çoğu durumda chat_id yeterlidir. Değer chat_id veya open_id değilse chat_id kullanılır.',
    ],
  },
  'settings.notification.FEISHU_DOMAIN': {
    title: 'Feishu API Alan Adı',
    summary: 'Feishu API bölgesini seçer: Çin için feishu (feishu.cn), uluslararası kullanım için lark (larksuite.com).',
    usage: 'Çin\'deki kullanıcılar feishu, uluslararası / Lark kullanıcıları lark seçer.',
    valueNotes: [
      'Yalnızca uygulama botu bildirimlerinin API adresini etkiler; webhook adreslerini etkilemez.',
      'Yanlış seçim API hatalarına yol açar (SDK yanlış sunucuya bağlanır).',
    ],
    impact: [
      'Feishu uygulama botu bildirimlerinin API bağlantısını etkiler.',
    ],
    notes: [
      'Değer feishu veya lark değilse feishu kullanılır.',
    ],
  },
  'settings.notification.telegram': {
    title: 'Telegram Gönderimi',
    summary: 'Raporları bir Telegram botuyla gönderir.',
    usage: '@BotFather ile bir bot oluşturun, ardından Bot Token ve Sohbet Kimliğini girin. Bir konuya göndermek için Konu Kimliğini de ekleyebilirsiniz.',
    valueNotes: [
      'Bot hedef gruba eklenmiş olmalı ve mesaj gönderme izni bulunmalıdır.',
    ],
    impact: [
      'Telegram bildirimlerini etkiler.',
    ],
    notes: [
      'Grup sohbet kimlikleri çoğunlukla eksi işaretlidir veya -100 ile başlar.',
    ],
  },
  'settings.notification.email': {
    title: 'E-posta Gönderimi',
    summary: 'Analiz raporlarını SMTP ile gönderir.',
    usage: 'Göndereni, SMTP uygulama şifresini ve virgülle ayrılmış alıcıları girin.',
    valueNotes: [
      'EMAIL_PASSWORD genellikle web giriş şifresi değil, uygulama şifresidir.',
      'STOCK_GROUP_N ve EMAIL_GROUP_N ile gruplar farklı alıcılara gönderilebilir.',
    ],
    impact: [
      'E-posta raporlarını, gruplu alıcıları ve piyasa özeti e-postalarını etkiler.',
    ],
    notes: [
      'Önce e-posta sağlayıcınızda SMTP\'yi açın.',
    ],
  },
  'settings.report.SINGLE_STOCK_NOTIFY': {
    title: 'Hisse Başına Anında Bildirim',
    summary: 'Bütün sonuçları toplu göndermek yerine her hisse analizi biter bitmez bildirim gönderir.',
    usage: 'Açıkken her hisse için ayrı bildirim gider. Kapalıyken sonuçlar toplu gönderilir.',
    valueNotes: [
      'Açık mod daha hızlıdır ama bildirim sayısını artırır.',
    ],
    impact: [
      'Bildirim zamanlamasını ve sıklığını etkiler.',
    ],
    notes: [
      'Çok hisse izliyorsanız açıkken çok sayıda bildirim gelebilir.',
    ],
  },
  'settings.notification.report_output': {
    title: 'Rapor Çıktısı',
    summary: 'Bildirimlerin ayrıntı düzeyini, varsayılan dilini ve şablon çıktısını belirler.',
    usage: 'REPORT_TYPE simple/full/brief, REPORT_LANGUAGE ise zh/en/ko/tr değerlerini destekler. AI Sor bu varsayılanı yalnızca context.report_language verilmediğinde kullanır.',
    valueNotes: [
      'Rapor dili; varsayılan şablonları, bildirim metnini ve dili açıkça belirtilmemiş AI Sor yanıtlarını etkiler. Web arayüzünün dilini değiştirmez.',
    ],
    impact: [
      'Bildirimlerin uzunluğunu, dilini ve varsayılan dili kullanan AI Sor yanıtlarının okunabilirliğini etkiler.',
    ],
    notes: [
      'Tam raporlar uzun olabilir ve bazı platformlarda bölünebilir.',
    ],
  },
  'settings.report.REPORT_TEMPLATES_DIR': {
    title: 'Rapor Şablon Klasörü',
    summary: 'Jinja2 rapor şablonlarının bulunduğu klasör.',
    usage: 'Proje köküne göre bir yol girin ve Jinja2 şablon dosyalarını bu klasöre koyun.',
    valueNotes: [
      'Şablonların kullanılması için REPORT_RENDERER_ENABLED de açık olmalıdır.',
    ],
    impact: [
      'Rapor oluştururken kullanılan şablon kaynağını etkiler.',
    ],
    notes: [
      'Özel şablonlar Jinja2 söz dizimine uymalı ve gerekli değişkenleri içermelidir.',
    ],
  },
  'settings.report.REPORT_RENDERER_ENABLED': {
    title: 'Rapor Şablon Motoru',
    summary: 'Rapor çıktısı için Jinja2 şablon motorunu açar.',
    usage: 'Varsayılan olarak kapalıdır. Açıkken raporlar, özel biçimlendirme için Jinja2 şablonlarıyla oluşturulur.',
    valueNotes: [
      'Mevcut raporlar bozulmasın diye varsayılan kapalıdır.',
    ],
    impact: [
      'Raporun son biçimini etkiler.',
    ],
    notes: [
      'Açmadan önce REPORT_TEMPLATES_DIR içinde geçerli şablon dosyaları olduğundan emin olun.',
    ],
  },
  'settings.report.REPORT_INTEGRITY_ENABLED': {
    title: 'Rapor Bütünlük Denetimi',
    summary: 'LLM çıktısından sonra zorunlu alanları denetler; eksik alan varsa tekrar dener veya yer tutucu kullanır.',
    usage: 'Açıkken sistem, raporda gerekli analiz alanlarının bulunup bulunmadığını denetler. Tekrar sayısını REPORT_INTEGRITY_RETRY belirler.',
    valueNotes: [
      'Eksik alanlar yer tutucuyla doldurulur.',
      'Tekrar denemeler LLM çağrı sayısını ve süreyi artırır.',
    ],
    impact: [
      'Raporların eksiksizliğini ve LLM çağrı sayısını etkiler.',
    ],
    notes: [
      'REPORT_INTEGRITY_RETRY=0 tekrar denemeyi kapatır, yalnızca yer tutucu kullanılır.',
    ],
  },
  'settings.report.REPORT_HISTORY_COMPARE_N': {
    title: 'Geçmiş Sinyal Karşılaştırması',
    summary: 'Her hisse için son N analizin sinyal karşılaştırmasını gösterir. Kapatmak için 0 girin.',
    usage: 'Açıkken raporlara son N analiz sinyalinin karşılaştırma tablosu eklenir.',
    valueNotes: [
      'Büyük N daha geniş karşılaştırma sağlar ama tabloyu uzatır.',
    ],
    impact: [
      'Raporlardaki geçmiş sinyal karşılaştırması bölümünü etkiler.',
    ],
    notes: [
      'Kapatmak için 0 yapın.',
    ],
  },
  'settings.report.MERGE_EMAIL_NOTIFICATION': {
    title: 'E-postaları Birleştir',
    summary: 'Hisse analizini ve piyasa özetini tek e-postada birleştirir.',
    usage: 'Açıkken hisse analizi ve piyasa özeti tek e-postada gelir.',
    valueNotes: [
      'Yalnızca hem hisse analizi hem piyasa özeti açıksa geçerlidir.',
    ],
    impact: [
      'E-posta sayısını ve içerik düzenini etkiler.',
    ],
    notes: [
      'Kapalıyken hisse analizi ve piyasa özeti ayrı e-postalarla gönderilir.',
    ],
  },
  'settings.notification.channel_routing': {
    title: 'Bildirim Kanalı Yönlendirmesi',
    summary: 'Farklı bildirim türlerinin hangi kanallara gideceğini belirler.',
    usage: 'Üç alan; rapor, alarm ve sistem hatası bildirimlerinin hedef kanallarını yönetir. Kanal adlarını virgülle ayırın. Boş bırakılırsa ayarlı bütün kanallara gönderilir.',
    valueNotes: [
      'NOTIFICATION_REPORT_CHANNELS günlük analiz raporlarını yönetir.',
      'NOTIFICATION_ALERT_CHANNELS olay alarmlarını yönetir.',
      'NOTIFICATION_SYSTEM_ERROR_CHANNELS sistem hatalarını yönetir.',
      'Kullanılabilir kanallar, ayarladığınız bildirim kanallarına bağlıdır (örneğin email, feishu, telegram).',
    ],
    impact: [
      'Farklı bildirim türlerinin nereye gönderileceğini etkiler.',
    ],
    notes: [
      'Seçilen kanallar doğru ayarlanmış olmalıdır, yoksa çalışmaz.',
    ],
  },
  'settings.notification.dedup': {
    title: 'Tekrar Engelleme ve Bekleme Süresi',
    summary: 'Sabit bildirimler için tekrar engelleme penceresini ve bekleme süresini belirler.',
    usage: 'NOTIFICATION_DEDUP_TTL_SECONDS, aynı bildirimin yalnızca bir kez gönderildiği süreyi belirler. NOTIFICATION_COOLDOWN_SECONDS ise aynı bekleme anahtarı için bekleme süresini belirler.',
    valueNotes: [
      'İki mekanizma birbirinden bağımsız çalışır.',
      'Birini 0 yapmak o mekanizmayı kapatır.',
    ],
    impact: [
      'Bildirim sıklığını ve tekrarların engellenmesini etkiler.',
    ],
    notes: [
      'Dinamik bildirimlerin (örneğin alarmların) kendi tetikleme ve bekleme mantığı vardır.',
    ],
  },
  'settings.notification.quiet_hours': {
    title: 'Sessiz Saatler',
    summary: 'Belirlenen saat aralığında bildirim gönderilmesini engeller.',
    usage: 'NOTIFICATION_QUIET_HOURS, HH:MM-HH:MM biçimini kullanır ve gece yarısını aşan aralıkları destekler. NOTIFICATION_TIMEZONE saat dilimini belirler.',
    valueNotes: [
      'Sessiz saatleri kapatmak için boş bırakın.',
      'Saat dilimi boşsa sistemin yerel saat dilimi kullanılır.',
    ],
    impact: [
      'Bildirimlerin ne zaman gönderileceğini etkiler.',
    ],
    notes: [
      'Sessiz saatlerdeki sabit bildirimler atlanır; daha sonra gönderilmek üzere sıraya alınmaz.',
    ],
  },
  'settings.notification.MIN_SEVERITY': {
    title: 'En Düşük Bildirim Önemi',
    summary: 'Seçilen önem düzeyinin altındaki sabit bildirimleri eler.',
    usage: 'warning seçilirse yalnızca warning ve üzeri gönderilir. Mevcut davranış için boş bırakın.',
    valueNotes: [
      'Düşükten yükseğe önem düzeyleri: info, warning, error, critical.',
    ],
    impact: [
      'Sabit bildirimlerin sayısını etkiler.',
    ],
    notes: [
      'Dinamik bildirimlerin (örneğin alarmların) olay ve önem değerlendirmesi ayrıdır.',
    ],
  },
  'settings.notification.DAILY_DIGEST_ENABLED': {
    title: 'Günlük Bildirim Özeti (Ayrılmış)',
    summary: 'İleride kullanılmak üzere ayrılmış bir ayar. Şu anda günlük özet göndermez.',
    usage: 'Bu, P4 aşaması için ayrılmış bir özelliktir. Şimdilik açmanın etkisi yoktur.',
    valueNotes: [
      'İleride eklenecek günlük bildirim özeti için saklanmıştır.',
    ],
    impact: [
      'Şu anda etkisi yoktur.',
    ],
    notes: [
      'İleriki bir sürüm, günün bildirimlerini tek bir özet bildirimde toplayacak.',
    ],
  },
  'settings.system.schedule': {
    title: 'Zamanlama',
    summary: 'Günlük zamanlanmış analizi ve başlangıçta hemen çalışıp çalışmayacağını belirler.',
    usage: 'SCHEDULE_TIME, 24 saatlik HH:MM biçimini kullanır. SCHEDULE_TIMES virgülle ayrılmış HH:MM değerleri alır. SCHEDULE_ENABLED zamanlayıcıyı açıp kapatır.',
    valueNotes: [
      'Çalışan zamanlama modu, yeni SCHEDULE_TIME / SCHEDULE_TIMES değerlerini bir sonraki denetimde okur ve günlük görevleri yeniden kurar.',
      'Uzun süre çalışan Web/API/Masaüstü süreçleri; SCHEDULE_ENABLED, SCHEDULE_TIME veya SCHEDULE_TIMES kaydedilince zamanlayıcıyı başlatır, durdurur veya yeniden kurar.',
      'Zamanlanmış çalışmalar o an kayıtlı STOCK_LIST değerini okur.',
    ],
    impact: [
      'Zamanlama modunda otomatik analiz sıklığını, başlangıç davranışını ve bildirim saatlerini etkiler.',
    ],
    notes: [
      'Özellikle kapsayıcılarda ve sunucularda saat dilimini kontrol edin.',
      'SCHEDULE_RUN_IMMEDIATELY yalnızca başlangıçta geçerlidir; kaydetmek hemen analiz başlatmaz.',
    ],
  },
  'settings.system.HTTP_PROXY': {
    title: 'Ağ Proxy\'si',
    summary: 'Dış API, model veya arama istekleri için proxy belirler.',
    usage: 'http://host:port biçimini kullanın. HTTPS için HTTPS_PROXY kullanılabilir.',
    valueNotes: [
      'Geçerli olup olmaması kullanılan kütüphaneye ve ortam ayarlarına bağlıdır.',
    ],
    impact: [
      'Veri kaynağı, LLM, arama ve bildirim ağ çağrılarını etkiler.',
    ],
    notes: [
      'Kapsayıcı içinde 127.0.0.1 ana bilgisayarı değil, kapsayıcının kendisini gösterir.',
    ],
  },
  'settings.system.LOG_LEVEL': {
    title: 'Günlük Düzeyi',
    summary: 'Uygulama günlüklerinin ne kadar ayrıntılı olacağını belirler.',
    usage: 'DEBUG, INFO, WARNING, ERROR veya CRITICAL seçin. Yüksek düzeyler daha az kayıt üretir.',
    valueNotes: [
      'DEBUG en ayrıntılı kayıtları verir ve sorun gidermede işe yarar.',
      'Bazı bileşenlerin yeni düzeyi tam uygulaması için yeniden başlatma gerekebilir.',
    ],
    impact: [
      'Günlüklerin miktarını ve ayrıntısını etkiler.',
    ],
    notes: [
      'Tam etki için bazı bileşenleri yeniden başlatmak gerekebilir.',
    ],
  },
  'settings.system.LOG_DIR': {
    title: 'Günlük Klasörü',
    summary: 'Uygulama günlüklerinin nereye yazılacağını belirler.',
    usage: 'Çalışan kullanıcının veya kapsayıcının yazabildiği bir klasör kullanın. Yerel varsayılan ./logs\'tur; kapsayıcı kurulumlarında genellikle /app/logs kullanılır.',
    valueNotes: [
      'Göreli yollar, sürecin çalışma klasörüne göre çözülür.',
      'Longbridge SDK gibi bileşenler de bu klasöre günlük yazabilir.',
    ],
    impact: [
      'Uygulama günlüklerini, bazı SDK günlüklerini ve sorun giderme dosyalarını etkiler.',
    ],
    notes: [
      'Bu alanı değiştirdikten sonra süreci yeniden başlatın; açılmış günlük kayıtları hemen geçiş yapmayabilir.',
      'Docker, masaüstü ve kaynak koddan kurulumların yazabildiği yollar farklı olabilir.',
    ],
  },
  'settings.system.WEBUI_ENABLED': {
    title: 'Web Arayüzüyle Başlatma',
    summary: 'Uygulamanın varsayılan olarak Web arayüzü/API modunda başlayıp başlamayacağını belirler.',
    usage: 'Bu, başlangıçta okunan bir uyumluluk ayarıdır. Kaydetmek, çalışan Web arayüzünü hemen başlatmaz veya durdurmaz.',
    valueNotes: [
      'true, sonraki varsayılan başlatmalarda Web arayüzü/API modunu tercih eder.',
      'false, Web arayüzü olmadan başlatma davranışını korur; açık komut satırı seçenekleri bunu yine de değiştirebilir.',
    ],
    impact: [
      'main.py veya servis bir sonraki başlatıldığında geçerli olacak varsayılan modu etkiler.',
    ],
    notes: [
      'Değişikliğin geçerli olması için ilgili süreci yeniden başlatın.',
      'Bu anahtarı, açık olan ayarlar sayfasını hemen açıp kapatan bir düğme olarak görmeyin.',
    ],
  },
  'settings.system.WEBUI_AUTO_BUILD': {
    title: 'Web Arayüzünü Otomatik Derle',
    summary: 'Web arayüzü sunucusu başlarken ön yüz dosyalarının kendiliğinden denetlenip derlenmesini belirler.',
    usage: 'Kaynak koddan kurulumlarda true bırakın. Hazır imajlar, çevrimdışı veya kısıtlı ortamlar için false yapın.',
    valueNotes: [
      'true, başlangıçta apps/dsa-web dosyalarını hazırlar.',
      'false yalnızca mevcut derlemeyi denetler; dosyalar eksikse Web arayüzü açılmayabilir veya yalnızca sunucu uyarısı yazılır.',
    ],
    impact: [
      'Web arayüzü sunucusunun bir sonraki başlatılmasında ön yüz dosyalarının hazırlanmasını etkiler.',
    ],
    notes: [
      'Kaydetmek hemen derleme başlatmaz; sunucu sürecini yeniden başlatın.',
      'Docker\'da veya hazır paketlerde kapatmadan önce derlenmiş dosyaların pakete dahil olduğundan emin olun.',
    ],
  },
  'settings.system.WEBUI_HOST': {
    title: 'Web Arayüzü Adresi',
    summary: 'Web arayüzü servisinin dinleyeceği ağ adresini belirler.',
    usage: 'Yalnızca bu bilgisayardan erişim için 127.0.0.1; bulut, Docker veya dış erişim için 0.0.0.0 kullanın.',
    valueNotes: [
      'Başlatırken açıkça verilen --host önceliklidir; --host verilmezse WEBUI_HOST ayarı (veya varsayılanı) kullanılır.',
      'Ayarlar sayfasından kaydetmek .env dosyasını yazar ve ayarları yeniden yükler; ancak çalışan Web/API süreci adresini değiştirmez.',
      'Docker Compose genellikle kapsayıcı içinde 0.0.0.0\'ı dinler; ana bilgisayardan erişim port eşlemesine de bağlıdır.',
    ],
    impact: [
      'Yeniden başlatmadan sonra Web arayüzüne yerelden, yerel ağdan veya internetten erişilip erişilemeyeceğini etkiler.',
    ],
    notes: [
      'WEBUI_HOST değişince süreci, Docker kapsayıcısını veya servis yöneticisini yeniden başlatın.',
      'Servisi internete açarken ADMIN_AUTH_ENABLED ayarını açın.',
      'Ters proxy arkasında, giriş denemesi sınırı ve gerçek IP tespiti için TRUST_X_FORWARDED_FOR ayarını da değerlendirin.',
    ],
  },
  'settings.system.WEBUI_PORT': {
    title: 'Web Arayüzü Portu',
    summary: 'Web arayüzü servisinin dinleyeceği portu belirler.',
    usage: 'Varsayılan 8000\'dir. Gerekirse 1-65535 aralığında başka bir port kullanın.',
    valueNotes: [
      'Başlatırken açıkça verilen --port önceliklidir; --port verilmezse WEBUI_PORT ayarı (veya varsayılanı) kullanılır.',
      'Docker veya bulut erişimi, port eşlemelerine ve güvenlik duvarı kurallarına da bağlıdır.',
      'Ayarlar sayfasından kaydetmek yalnızca .env dosyasını yazar; çalışan Web/API sürecinin portunu değiştirmez.',
    ],
    impact: [
      'Yeniden başlatmadan sonra Web arayüzünü açmak için kullanılan tarayıcı adresini etkiler.',
    ],
    notes: [
      'WEBUI_PORT değişince süreci, Docker kapsayıcısını veya servis yöneticisini yeniden başlatın.',
    ],
  },
  'settings.system.RUN_IMMEDIATELY': {
    title: 'Başlangıçta Hemen Çalıştır',
    summary: 'Zamanlama dışı başlatmada hemen bir analiz yapılıp yapılmayacağını belirler.',
    usage: 'Servisi analiz yapmadan başlatmak istiyorsanız false yapın.',
    valueNotes: [
      'Zamanlama modu ayrıca SCHEDULE_RUN_IMMEDIATELY ile yönetilir.',
    ],
    impact: [
      'Servis başladıktan sonraki ilk analizi etkiler.',
    ],
    notes: [
      'Bu, zamanlama dışı mod için bir başlangıç ayarıdır; kaydetmek, çalışan Web/API sürecinde analiz başlatmaz.',
      'Komut satırı seçenekleri ve çalışma modu da sonucu etkileyebilir. Değişikliğin geçerli olması için zamanlama dışı süreci yeniden başlatın.',
    ],
  },
  'settings.system.ADMIN_AUTH_ENABLED': {
    title: 'Web Giriş Koruması',
    summary: 'Web arayüzünü yönetici şifresiyle korur.',
    usage: 'Bunu Web arayüzündeki giriş koruması bölümünden açıp kapatın. Gerekirse şifreyi python -m src.auth reset_password ile sıfırlayın.',
    valueNotes: [
      'İnternete açık, ortak yerel ağdaki veya ters proxy arkasındaki kurulumlarda önerilir.',
      'Giriş koruması adımları atlanmasın diye bu alan genel ayar sayfasında salt okunurdur.',
    ],
    impact: [
      'Web arayüzüne girişi, ayarlara erişimi ve yönetici işlemlerini etkiler.',
    ],
    notes: [
      'Giriş verilerinin kurulum ortamında kalıcı olduğundan emin olun. .env dosyasını elle değiştirirseniz süreci yeniden başlatmanız veya giriş koruması bölümünden durumu yenilemeniz gerekir.',
    ],
  },
  'settings.system.TRUST_X_FORWARDED_FOR': {
    title: 'X-Forwarded-For Başlığına Güven',
    summary: 'Güvenilir bir ters proxy arkasında, istemci IP\'sini X-Forwarded-For başlığından belirler.',
    usage: 'Yalnızca tek bir güvenilir ters proxy arkasındaysanız true yapın. Doğrudan internet erişiminde false bırakın.',
    valueNotes: [
      'Birden fazla proxy veya CDN varsa hız sınırı anahtarları uçtaki proxy IP\'lerinde birleşebilir.',
    ],
    impact: [
      'Giriş denemesi sınırını, denetim kayıtlarını ve istemci IP tespitini etkiler.',
    ],
    notes: [
      'Güvenilmeyen bir proxy zincirinde açmayın.',
    ],
  },
  'settings.system.SCHEDULE_ANALYZE_AFTER_CLOSE': {
    title: 'Her Borsayı Kapanışından Sonra Analiz Et',
    summary: 'Her zamanlanmış saat, yalnızca bir önceki zamanlanmış saatten beri kapanan borsaları analiz eder.',
    usage: 'Varsayılan false\'tur. İzleme listeniz farklı saat dilimlerindeki borsaları içeriyorsa birden fazla zamanlama saatiyle birlikte açın.',
    valueNotes: [
      'Borsa takvimlerini kullanır; yaz saati, yarım günler ve tatiller hesaba katılır, her seans bir kez analiz edilir.',
      'Saatleri kapanıştan yaklaşık 30 dakika sonrasına koyun. Yeni kapanan borsa yoksa o saat atlanır.',
    ],
    impact: [
      'Yalnızca zamanlanmış çalışmaları etkiler; elle çalıştırma, hemen çalıştırma ve --force-run değişmez.',
    ],
    notes: [
      'İşlem günü kontrolü kapalıysa etkisi yoktur.',
    ],
  },
  'settings.system.TRADING_DAY_CHECK_ENABLED': {
    title: 'İşlem Günü Kontrolü',
    summary: 'İşlem yapılmayan günlerde analizin atlanıp atlanmayacağını belirler.',
    usage: 'Varsayılan true\'dur. Atlamayı kapatmak için false yapın veya --force-run kullanın.',
    valueNotes: [
      'Çin A, Hong Kong, ABD ve desteklenen diğer borsaların takvimlerini kullanır.',
    ],
    impact: [
      'Tatillerde zamanlanmış görevleri, komut satırı çalıştırmalarını ve elle başlatılan GitHub Actions çalıştırmalarını etkiler; Web/API piyasa özeti düğmesi doğrudan gönderir.',
    ],
    notes: [
      'Kapatılırsa, borsalar kapalıyken canlı fiyatı eksik raporlar oluşabilir.',
    ],
  },
  'settings.system.market_review': {
    title: 'Piyasa Özeti',
    summary: 'Piyasa özetini açıp kapatır, hangi piyasaları kapsayacağını ve renk düzenini belirler.',
    usage: 'MARKET_REVIEW_ENABLED piyasa özetini açıp kapatır; DAILY_MARKET_CONTEXT_ENABLED varsayılan olarak açıktır ve günlük piyasa özetinin hisse analizi istemlerine ve temkinli kurallara eklenmesini yönetir; MARKET_REVIEW_REGION virgülle ayrılmış bölgeler alır (örneğin cn,us,jp, cn,us,jp,kr veya us,tr), `both` ise ilk beş piyasayı kapsar (cn,hk,us,jp,kr; tr\'yi ayrıca ekleyin); geçersiz veya boş değerler `cn` sayılır; MARKET_REVIEW_COLOR_SCHEME renkleri seçer.',
    valueNotes: [
      'cn Çin A hisselerini, hk Hong Kong\'u, us ABD\'yi, jp Japonya\'yı, kr Kore\'yi, tr Türkiye\'yi kapsar; both ise cn,hk,us,jp,kr demektir.',
      'MARKET_REVIEW_REGION serbest metin alanıdır; cn,us veya cn,us,jp,kr gibi virgülle ayrılmış bir liste girebilirsiniz.',
      'DAILY_MARKET_CONTEXT_ENABLED varsayılan olarak açıktır; false yapılırsa piyasa özeti raporları sürer, ancak özet hisse analizine eklenmez ve al/ekle önerilerini yumuşatmaz.',
      'Renk düzeni endeks değişimlerinin rengini belirler: green_up = yükseliş yeşil/düşüş kırmızı; red_up = yükseliş kırmızı/düşüş yeşil.',
    ],
    impact: [
      'Analiz raporlarındaki piyasa genel görünümü bölümünü etkiler.',
    ],
    notes: [
      'Piyasa özeti, seçilen piyasaların endeks veri kaynaklarına erişilebilmesine bağlıdır.',
    ],
  },
  'settings.system.MAX_WORKERS': {
    title: 'Eşzamanlı Analiz Sayısı',
    summary: 'Aynı anda kaç hissenin analiz edileceğini belirler.',
    usage: 'Paralel analiz sayısını girin. Yüksek değer hızı artırır ama API hız sınırına takılma riskini de yükseltir.',
    valueNotes: [
      'Veri kaynağı veya LLM API sınırlarına takılmamak için düşük tutun.',
      'API kotaları ve ağ hızıyla sınırlıdır.',
    ],
    impact: [
      'Toplam analiz süresini ve API çağrı sıklığını etkiler.',
    ],
    notes: [
      'Çok yüksek değer API hız sınırı hatalarına yol açabilir.',
    ],
  },
  'settings.system.ANALYSIS_DELAY': {
    title: 'Analizler Arası Bekleme',
    summary: 'Hız sınırlarına takılmamak için hisse analizleri arasında beklenecek süre (saniye).',
    usage: 'Beklememek için 0 girin. Pozitif değer, her hisseden sonra sıradakine başlamadan o kadar saniye bekler.',
    valueNotes: [
      'API\'lerin hız sınırı katıysa işe yarar.',
    ],
    impact: [
      'Toplam analiz süresini etkiler.',
    ],
    notes: [
      'Toplam süre ≈ hisse sayısı × hisse başına süre + (hisse sayısı-1) × ANALYSIS_DELAY.',
    ],
  },
  'settings.system.SAVE_CONTEXT_SNAPSHOT': {
    title: 'Analiz Bağlamını Kaydet',
    summary: 'Analiz geçmişindeki tam context_snapshot kaydının veritabanında saklanıp saklanmayacağını belirler.',
    usage: 'Varsayılan olarak açıktır. Kapatılırsa yeni geçmiş kayıtlarında enhanced_context, market_phase_summary, AnalysisContextPack özeti, teşhis kayıtları ve diğer context_snapshot içeriği saklanmaz.',
    valueNotes: [
      'Kapatılırsa geçmiş ayrıntıları, tamamlanan görev durumu ve Web rapor sayfaları, düşük hassasiyetli girdi özetlerini kayıtlardan okuyamaz.',
      'Bu ayar, o anki çalışmada AnalysisContextPack oluşturulmasını engellemez ve düşük hassasiyetli paket özetini LLM istemlerinden çıkarmaz.',
      'Komut satırındaki --no-context-snapshot seçeneği, saklama açısından bunu false yapmakla aynıdır.',
    ],
    impact: [
      'Geçmişin izlenebilirliğini, bağlam kayıtlarına dayanan teşhisleri ve Web raporundaki veri kaynağı özetlerini etkiler.',
    ],
    notes: [
      'P3-P5 paket entegrasyonunun kendisini kapatmak için ilgili kodu geri almak gerekir; çalışma sırasında kapatan bir ana anahtar yoktur.',
    ],
  },
  'settings.system.DEBUG': {
    title: 'Hata Ayıklama Modu',
    summary: 'Ayrıntılı günlük tutan hata ayıklama modunu açar.',
    usage: 'Açıkken daha fazla iç durum ve hata ayıklama bilgisi yazılır.',
    valueNotes: [
      'Günlük miktarını azaltmak için canlı ortamda kapatın.',
    ],
    impact: [
      'Günlük ayrıntısını ve çalışma davranışını etkiler.',
    ],
    notes: [
      'Hata ayıklama modu performansı etkileyebilir; uzun süre açık tutmanız önerilmez.',
    ],
  },
  'settings.backtest.BACKTEST_ENABLED': {
    title: 'Geriye Dönük Test',
    summary: 'Geçmiş analizlerin geriye dönük test edilmesini açıp kapatır.',
    usage: 'Açıkken sistem, geçmiş analiz sonuçlarını sonraki gerçek fiyat hareketleriyle düzenli olarak karşılaştırıp strateji isabetini değerlendirir.',
    valueNotes: [
      'Test kayıtları geçmiş değerlendirmeyi ve mevcut hafıza kalibrasyonunu desteklemeye devam eder; otomatik strateji ağırlığı ise ayrı, stratejiye bağlanabilen Outcome verilerini kullanır.',
      'Kapatmak yeni değerlendirmeleri durdurur ama mevcut kayıtları korur.',
    ],
    impact: [
      'Geriye dönük testleri, hafıza kalibrasyonunu ve test raporlarını etkiler; Skill Outcome ağırlıklarını doğrudan yönetmez.',
    ],
    notes: [
      'AGENT_SKILL_AUTOWEIGHT artık genel geriye dönük test isabet oranına bağlı değildir.',
    ],
  },
  'settings.backtest.eval_params': {
    title: 'Değerlendirme Parametreleri',
    summary: 'Değerlendirme penceresini, en az kayıt yaşını ve nötr getiri bandını belirler.',
    usage: 'BACKTEST_EVAL_WINDOW_DAYS pencereyi işlem günü olarak belirler; BACKTEST_MIN_AGE_DAYS yalnızca bundan eski kayıtları değerlendirir; BACKTEST_NEUTRAL_BAND_PCT nötr sayılan getiri yüzdesini belirler.',
    valueNotes: [
      'Uzun pencereler daha çok işlem gününü kapsar; sonuç daha kararlı olur ama geç gelir.',
      'BACKTEST_MIN_AGE_DAYS, yeterli fiyat verisi oluşana kadar çok yeni analizleri dışarıda bırakır.',
      'BACKTEST_NEUTRAL_BAND_PCT içindeki getiriler nötr sayılır; doğru veya yanlış diye değerlendirilmez.',
    ],
    impact: [
      'Test ölçütlerini, kapsamı ve strateji ağırlığı hesaplarını etkiler.',
    ],
    notes: [
      'Üç parametre sonucu birlikte etkiler; birlikte ayarlayın.',
    ],
  },
  'settings.backtest.BACKTEST_ENGINE_VERSION': {
    title: 'Test Motoru Sürümü',
    summary: 'Geriye dönük test motorunun sürüm etiketi.',
    usage: 'Genellikle değiştirmek gerekmez. Etiket, geçerli değerlendirme mantığının sürümünü gösterir.',
    valueNotes: [
      'Farklı sürümler farklı değerlendirme yöntemleri veya kuralları kullanabilir.',
    ],
    impact: [
      'Değerlendirme yöntemini ve sonuçları etkiler.',
    ],
    notes: [
      'Sürüm değiştirmeniz istenmedikçe varsayılanda bırakın.',
    ],
  },
  'settings.backtest.PAPER_TRADING': {
    title: 'Sanal İşlem',
    summary: 'Hisse analizinden gelen al/sat sinyallerini ayrı bir sanal deftere işler; böylece AI önerilerinin nasıl sonuç vereceğini izlersiniz.',
    usage: 'Açmak için PAPER_TRADING_ENABLED=true yapın; PAPER_TRADING_POSITION_SIZE her alımın tutarını hissenin kendi para biriminde belirler. buy/add, pozisyon yokken alım açar; reduce yarısını satar; sell kapatır; diğer sinyaller işlem yapmaz.',
    valueNotes: [
      'Sanal defter Portföy\'den tamamen ayrıdır; varlıkları, portföy riskini veya analizde kullanılan pozisyon bilgisini etkilemez.',
      'Gerçek emir gönderilmez; işlemler analiz anındaki fiyattan, komisyon ve fiyat kayması olmadan kaydedilir.',
    ],
    impact: [
      'Sanal işlem defterini ve /api/v1/paper-trading/summary ucunu etkiler.',
    ],
    notes: [
      'Varsayılan olarak kapalıdır; her sinyal en fazla bir kez işlenir.',
    ],
  },
  'settings.agent.AGENT_MODE': {
    title: 'Ajan Modu',
    summary: 'Hisse analizinde tek seferlik LLM akışı yerine ReAct Ajan\'ı kullanır.',
    usage: 'Açıkken sistem araç çağırabilen, haber arayabilen ve karmaşık akıl yürütme zincirleri kurabilen çok adımlı bir Ajan kullanır.',
    valueNotes: [
      'Kapalıyken normal, tek seferlik LLM analizi kullanılır.',
      'Ajan modu AGENT_ARCH ile birlikte kullanılabilir: single (klasik ReAct) veya multi (orkestratör akışı).',
    ],
    impact: [
      'Hisse analizi akışını, rapor kalitesini ve LLM çağrı sayısını etkiler.',
    ],
    notes: [
      'Ajan modu daha çok token ve zaman harcar; derin akıl yürütme gereken durumlar için uygundur.',
    ],
  },
  'settings.agent.AGENT_BACKEND': {
    title: 'AI Sor Yöntemi',
    summary: 'AI Sor sohbetinin varsayılan model ayarlarını mı, DSA\'nın çalıştığı cihazdaki Codex\'i mi kullanacağını seçer.',
    usage: 'DSA\'nın çalıştığı cihazda Codex kurulu ve oturumu açık değilse Otomatik (önerilen) seçeneğinde bırakın. Otomatik, deneysel Codex yolunu hiçbir zaman açmaz.',
    valueNotes: [
      'Otomatik (önerilen) ve Varsayılan model ayarları, mevcut model ve API yolunu korur.',
      'Codex yerel Ajan (deneysel) şu anda yalnızca tek ajanlı sohbeti destekler; Codex Çoklu Ajan veya Codex Derin Araştırma yoktur.',
      'Codex yerel Ajan şu anda macOS, Linux ve tamamı WSL içinde çalışan DSA sunucusunu destekler; doğrudan Windows üzerinde çalışan sunucular henüz desteklenmez.',
      'Yerel Ajan çevrimdışı bir model değildir; hisse soruları ve araç sonuçları Codex\'te ayarlı servislerce işlenebilir.',
    ],
    impact: [
      'Yalnızca AI Sor sohbetini etkiler. Normal raporlar, zamanlanmış analiz, mevcut Çoklu Ajan ve Derin Araştırma değişmez.',
    ],
    notes: [
      'DSA, Codex kimlik bilgilerini okumaz veya saklamaz. Codex süreci kendi oturumunu kullanır.',
      'Ayarlar sayfası yalnızca yapılandırmayı, Codex komutunu ve gerekli protokolü denetler. Oturum açmaz, model çağırmaz, hisse verisi okumaz; “Denenebilir” başarının doğrulandığı anlamına gelmez.',
      'Kaydettikten sonra AI Sor\'da doğrudan soru sorun. İlk soru, ilk gerçek çalıştırmadır; oturum veya Codex servisi hata verirse sohbet soruyu korur ve ne olduğunu açıklar.',
      'İlk davranışa dönmek için Otomatik (önerilen) seçeneğini seçip kaydedin.',
    ],
  },
  'settings.agent.AGENT_GENERATION_BACKEND': {
    title: 'AI Sor Üretim Yöntemi',
    summary: 'AI Sor\'un yanıtları nasıl üreteceğini ve piyasa, haber, geçmiş araçlarını nasıl sorgulayacağını seçer.',
    usage: 'Genellikle Otomatik\'te bırakın. Sistem soruları yanıtlamak ve veri araçlarını çağırmak için o an uygun yöntemi seçer; yalnızca yöntemi sabitlemek istiyorsanız değiştirin.',
    valueNotes: [
      'Emin değilseniz Otomatik\'i seçin.',
      '“Varsayılan model ayarları”nı yalnızca AI Sor\'u normal model ayarlarına sabitlemek istiyorsanız seçin.',
      'Yerel CLI yöntemleri şu anda AI Sor\'un veri aracı çağrılarını doğrudan çalıştıramaz; elle ayarlanırsa bu yetenek kullanılamıyor olarak bildirilir.',
    ],
    impact: [
      'AI Sor\'un yanıt yolunu ve araç giriş noktasını etkiler. Hangi araçları kullanabileceğini değiştirmez.',
    ],
    notes: [
      'Varsayılan davranışa dönmek için Otomatik\'i seçip kaydedin.',
      'Bu ayar yalnızca AI Sor\'u etkiler. Normal hisse analizi veya piyasa özeti üretimini değiştirmez.',
    ],
  },
  'settings.agent.AGENT_MAX_STEPS': {
    title: 'Ajan Adım Sınırı',
    summary: 'Varsayılan modelli Ajan\'ın akıl yürütme adımlarını ve AI Sor\'da tur başına Codex araç çağrılarını sınırlar.',
    usage: 'Varsayılan modelli Ajan\'da varsayılan değer, her alt ajanın kendi sınırını korur; değeri artırmak bütün alt ajanların sınırını yükseltir, düşürmek ise büyük sınırları kısar. Codex\'te bu değer, bir AI Sor turunda yapılabilecek veri aracı çağrısı sayısını sınırlar.',
    valueNotes: [
      'Fazla adım daha derin akıl yürütme sağlar ama süreyi ve token maliyetini artırır.',
      'Karmaşık durumlar (örneğin çok stratejili çalışma) daha yüksek değer gerektirebilir.',
    ],
    impact: [
      'Varsayılan modelin akıl yürütme derinliğini veya Codex\'in tur başına veri aracı çağrılarını, ayrıca süreyi ve token tüketimini etkiler.',
    ],
    notes: [
      'Çok düşük değerler akıl yürütmenin yarım kalmasına yol açabilir.',
    ],
  },
  'settings.agent.AGENT_SKILLS': {
    title: 'Ajan Stratejileri',
    summary: 'Ajan\'ın kullandığı strateji listesini belirler.',
    usage: 'Strateji adlarını virgülle ayırın. Varsayılan (bull_trend) için boş bırakın. Bütün stratejileri açmak için all yazın.',
    valueNotes: [
      'Belirli stratejiler seçilirse (all değil) zamanlanmış görevler kendiliğinden Ajan akışını kullanır.',
      'Kullanılabilir stratejiler, strategies/ klasöründeki tanım dosyalarına bağlıdır.',
    ],
    impact: [
      'Ajan analizinde strateji seçimini ve son sinyalin birleştirilmesini etkiler.',
    ],
    notes: [
      'Özel stratejiler AGENT_SKILL_DIR klasöründe bulunmalıdır.',
    ],
  },
  'settings.agent.AGENT_SKILL_DIR': {
    title: 'Strateji Klasörü',
    summary: 'Ajan strateji tanım dosyalarının bulunduğu klasör.',
    usage: 'Proje köküne göre bir yol girin. Klasörde YAML veya SKILL.md strateji tanımları bulunabilir.',
    valueNotes: [
      'Varsayılan strategies klasörü yerleşik stratejileri içerir.',
    ],
    impact: [
      'Ajan\'ın hangi stratejileri bulabileceğini etkiler.',
    ],
    notes: [
      'Klasörü değiştirdikten sonra içinde geçerli strateji tanım dosyaları olduğundan emin olun.',
    ],
  },
  'settings.agent.AGENT_NL_ROUTING': {
    title: 'Doğal Dil Yönlendirmesi',
    summary: 'Botun, doğal dille yazılan hisse sorularını Ajan\'a yönlendirmesine izin verir.',
    usage: 'Açıkken özel sohbetteki (veya gruplarda @ ile bahsedilen) hisseyle ilgili olduğu yüksek güvenle anlaşılan mesajlar, ayrı bir komut gerekmeden Ajan\'a yönlendirilir.',
    valueNotes: [
      'Yalnızca bot bağlantılarını (Feishu, Telegram vb.) etkiler, Web API\'yi etkilemez.',
    ],
    impact: [
      'Botla etkileşimi ve Ajan\'ın nasıl tetiklendiğini etkiler.',
    ],
    notes: [
      'Hem Ajan modunun hem de ilgili bot kanalının açık olması gerekir.',
    ],
  },
  'settings.agent.AGENT_ARCH': {
    title: 'Ajan Mimarisi',
    summary: 'Ajan\'ın çalışma mimarisini seçer.',
    usage: 'single klasik ReAct yürütücüsünü, multi ise uzman alt ajanlardan oluşan orkestratör akışını kullanır.',
    valueNotes: [
      'single, kısa akıl yürütme zincirli basit durumlar için uygundur.',
      'multi; teknik analiz, haber/istihbarat, risk ve diğer uzman alt ajanların birlikte çalışmasını destekler.',
    ],
    impact: [
      'Ajan analiz akışını, alt ajanların sırasını ve rapor yapısını etkiler.',
    ],
    notes: [
      'multi seçiliyken akışı AGENT_ORCHESTRATOR_MODE ile ayarlayın.',
    ],
  },
  'settings.agent.AGENT_ORCHESTRATOR_MODE': {
    title: 'Orkestratör Modu',
    summary: 'Yalnızca AGENT_ARCH=multi iken geçerlidir. Akışa hangi alt ajanların katılacağını belirler.',
    usage: 'quick: teknik→karar; standard: teknik→haber→karar; full: teknik→haber→risk→karar; specialist: full + strateji başına ajan; debate: teknik→haber→boğa araştırmacı→ayı araştırmacı→risk→karar.',
    valueNotes: [
      'Daha kapsamlı modlar daha derin analiz üretir ama daha çok zaman ve token harcar.',
      'specialist modu her strateji için ayrı bir Ajan başlatır.',
    ],
    impact: [
      'Çoklu Ajan analizinin derinliğini ve kaynak tüketimini etkiler.',
    ],
    notes: [
      'Bu alan yalnızca AGENT_ARCH=multi iken geçerlidir.',
    ],
  },
  'settings.agent.AGENT_ORCHESTRATOR_TIMEOUT_S': {
    title: 'Ajan Zaman Aşımı',
    summary: 'Ajan çalışması için ortak süre bütçesi (saniye).',
    usage: 'single modda ReAct döngüsünün toplam süresi, multi modda bütün akışın ortak süresidir. Kapatmak için 0 girin.',
    valueNotes: [
      'Süre dolunca Ajan, elindeki kısmi sonucu döndürür.',
      'Çok hisseli analizde veya specialist modunda yükseltmeyi düşünün.',
    ],
    impact: [
      'Ajan analizi için en uzun bekleme süresini etkiler.',
    ],
    notes: [
      'Zaman aşımı, analiz sırasındaki diğer hisseleri etkilemez.',
    ],
  },
  'settings.agent.AGENT_RISK_OVERRIDE': {
    title: 'Risk Ajanı Vetosu',
    summary: 'Kritik risk işareti bulunduğunda risk ajanının al sinyalini veto etmesine izin verir.',
    usage: 'Açıkken full/specialist modundaki risk ajanı, al önerisini tut veya sat\'a düşürebilir.',
    valueNotes: [
      'Yalnızca AGENT_ORCHESTRATOR_MODE risk aşamasını içeriyorsa geçerlidir.',
    ],
    impact: [
      'Son yatırım önerisinin risk açısından ne kadar temkinli olacağını etkiler.',
    ],
    notes: [
      'Kapalıyken risk ajanının görüşü yalnızca tavsiyedir, kararı değiştiremez.',
    ],
  },
  'settings.agent.AGENT_SKILL_CONCURRENCY': {
    title: 'Eşzamanlı Strateji Sayısı',
    summary: 'specialist modunda aynı anda kaç strateji ajanının çalışabileceğini belirler.',
    usage: 'Varsayılan 3, izin verilen aralık 1-4\'tür. Düşük değerler model yükünü azaltır; yüksek değerler çok stratejili çalışmayı kısaltabilir.',
    valueNotes: [
      'Yalnızca specialist grubunun eşzamanlılığını sınırlar; hangi stratejilerin sonuca katılacağını değiştirmez.',
      'Toplam Ajan süresi ortak bütçedir; strateji sayısı eşzamanlılığı aşarsa her strateji, tur sayısına göre bütçeden pay alır.',
    ],
    impact: [
      'specialist modunda eşzamanlılığı, süreyi ve en yüksek model çağrısı sayısını etkiler.',
    ],
    notes: [
      'Tek bir stratejinin hatası veya zaman aşımı teşhis kaydına yazılır; diğer stratejileri veya son kararı engellemez.',
    ],
  },
  'settings.agent.DEEP_RESEARCH': {
    title: 'Derin Araştırma',
    summary: 'Derin Araştırma\'nın token bütçesini ve zaman aşımını belirler.',
    usage: 'AGENT_DEEP_RESEARCH_BUDGET en yüksek token bütçesini, AGENT_DEEP_RESEARCH_TIMEOUT saniye olarak zaman aşımını belirler.',
    valueNotes: [
      'Bütçe planlamayı, ek araştırmayı ve son birleştirmeyi kapsar.',
      'Yüksek bütçe daha derin araştırma sağlar ama maliyeti artırır.',
    ],
    impact: [
      'Derin Araştırma\'nın derinliğini ve süresini etkiler.',
    ],
    notes: [
      'Derin Araştırma Ajan modunda kullanılabilir.',
    ],
  },
  'settings.agent.AGENT_MEMORY_ENABLED': {
    title: 'Ajan Hafızası',
    summary: 'Tahmin isabetini zaman içinde izleyen hafıza ve kalibrasyon sistemini açar.',
    usage: 'Açıkken sistem her tahmini kaydeder ve gerçek sonuçla karşılaştırarak sonraki güven düzeylerini ayarlar.',
    valueNotes: [
      'Kalibrasyon, yeterli tahmin verisi birikince devreye girer.',
    ],
    impact: [
      'Ajan\'ın güven kalibrasyonunu ve uzun vadeli analiz kalitesini etkiler.',
    ],
    notes: [
      'En iyi sonucu geriye dönük testle birlikte kullanıldığında verir.',
    ],
  },
  'settings.agent.AGENT_SKILL_AUTOWEIGHT': {
    title: 'Otomatik Strateji Ağırlığı',
    summary: 'Stratejileri, yeterli örneği olan ve stratejiye bağlanabilen gerçek Skill Outcome sonuçlarına göre temkinli biçimde ağırlıklandırır.',
    usage: 'Açıkken, Bayes yöntemiyle ortalamaya çekilmiş performans, sinyal ağırlığını yalnızca aynı strateji, vade ve değerlendirici sürümü tek başına 30 değerlendirilmiş Outcome\'a ulaştıktan sonra değiştirir.',
    valueNotes: [
      'Outcome yoksa, örnek yetersizse veya istatistik geçersizse nötr ağırlık olan 1.0 korunur.',
    ],
    impact: [
      'Çok stratejili birleştirmede göreli ağırlıkları etkiler; her performans katsayısı yaklaşık 0.833 ile 1.2 arasında sınırlıdır.',
    ],
    notes: [
      'Genel geriye dönük test isabet oranı, strateji performansının yerine hiçbir zaman kullanılmaz; ortalama yönlü getiri şu anda yalnızca bilgi amaçlıdır.',
    ],
  },
  'settings.agent.AGENT_SKILL_ROUTING': {
    title: 'Strateji Seçimi',
    summary: 'Stratejilerin nasıl seçileceğini belirler.',
    usage: 'auto, piyasa rejimini algılayıp uygun stratejileri seçer; manual yalnızca AGENT_SKILLS listesindeki stratejileri kullanır.',
    valueNotes: [
      'auto, strateji seçimini piyasa koşullarına (boğa/ayı/yatay) göre değiştirir.',
    ],
    impact: [
      'Ajan analizinde kullanılan stratejilerin kapsamını etkiler.',
    ],
    notes: [
      'manual modda AGENT_SKILLS\'in doğru ayarlandığından emin olun.',
    ],
  },
  'settings.agent.context_compression': {
    title: 'Sohbet Geçmişi Sıkıştırma',
    summary: 'Görünen AI Sor sohbet geçmişinin özetlenerek sıkıştırılmasını yönetir. Mevcut davranış korunsun diye varsayılan kapalıdır.',
    usage: 'AGENT_CONTEXT_COMPRESSION_ENABLED açıkken yalnızca aynı session_id altındaki görünen kullanıcı/asistan metinleri sıkıştırılır; varsayılan eşiği ve korunan tur sayısını profil belirler.',
    valueNotes: [
      'cost, balanced ve long_context_raw_first sırasıyla token tasarrufuna, dengeli davranışa ve daha çok ham geçmiş korumaya öncelik verir.',
      'AGENT_CONTEXT_COMPRESSION_TRIGGER_TOKENS ve AGENT_CONTEXT_PROTECTED_TURNS boşsa profilin değerleri, doluysa sizin girdiğiniz değerler geçerlidir.',
    ],
    impact: [
      'Uzun AI Sor sohbetlerinde token kullanımını azaltır; eski ayrıntılar sonraki yanıtlara özet olarak katılabilir.',
    ],
    notes: [
      'Bu özellik sağlayıcı izlerini, düşünme bloklarını, araç çağrılarını veya araç sonuçlarını işlemez; aynı turdaki araç aktarımını değiştirmez.',
      'Yalnızca görünen AI Sor geçmişini etkiler; LLM sağlayıcısını, modelini, Base URL\'yi, kayıt temizliğini veya öncelik sırasını değiştirmez.',
      'Bu sıkıştırma şu anda yalnızca Varsayılan modelle çalışan AI Sor\'da geçerlidir. Codex Ajanı her zaman kullanıcıya görünen son 20 mesajı kullanır ve özet için Ajan ana modelini çağırmaz. Kayıtlı ayar saklanır ve Varsayılan modele dönünce yeniden geçerli olur.',
    ],
  },
  'settings.agent.event_monitor': {
    title: 'Olay İzleme',
    summary: 'Zamanlama modunda arka planda olay izlemeyi açar ve kuralları düzenli aralıklarla denetler.',
    usage: 'AGENT_EVENT_MONITOR_ENABLED izlemeyi açar; AGENT_EVENT_MONITOR_INTERVAL_MINUTES denetim aralığını belirler.',
    valueNotes: [
      'Yalnızca zamanlama modunda geçerlidir.',
      'Çok kısa aralıklar API çağrı sıklığını artırabilir.',
    ],
    impact: [
      'Arka plandaki alarm denetiminin sıklığını ve bildirim zamanını etkiler.',
    ],
    notes: [
      'Alarm kurallarıyla birlikte kullanılmalıdır.',
    ],
  },
  'settings.agent.EVENT_ALERT_RULES_JSON': {
    title: 'Olay Alarm Kuralları (Eski JSON)',
    summary: 'Temel fiyat ve hacim alarm kurallarını bir JSON dizisiyle ayarlar.',
    usage: 'JSON dizisi biçimindedir. Her kuralda alert_type, stock_code ve koşul alanları bulunur. Yalnızca price_cross, price_change_percent ve volume_spike desteklenir.',
    valueNotes: [
      'Teknik gösterge, izleme listesi, portföy ve piyasa ışığı kuralları bu JSON\'dan değil, Alarm API\'sinden veya Web\'deki Alarmlar sayfasından yönetilir.',
      'Kurallar, zamanlama modunda olay izleme tarafından düzenli olarak değerlendirilir.',
    ],
    impact: [
      'Arka plandaki alarm denetimini ve bildirim gönderimini etkiler.',
    ],
    notes: [
      'Bu eski bir ayar yöntemidir. Gelişmiş kurallar için Alarmlar sayfasını kullanın.',
    ],
  },
  'settings.llm_channel.channel_name': {
    title: 'Kanal Adı',
    summary: 'LLM_<NAME>_* ortam değişkenlerinin adını oluşturur.',
    usage: 'Yalnızca küçük harf, rakam ve alt çizgi kullanın. Kaydetmek LLM_CHANNELS değerini de yazar.',
    valueNotes: [
      'deepseek adı; LLM_DEEPSEEK_BASE_URL, LLM_DEEPSEEK_API_KEY(S) ve LLM_DEEPSEEK_MODELS değişkenlerine karşılık gelir.',
    ],
    impact: [
      'Ortam değişkeni adlarını, çalışma sırasındaki seçimi ve GitHub Actions eşlemelerini etkiler.',
    ],
    notes: [
      'Adı değiştirmek, dışarıda tanımlı ortam değişkenlerinin hepsini kendiliğinden taşımaz.',
    ],
  },
  'settings.llm_channel.protocol': {
    title: 'Kanal Protokolü',
    summary: 'Kanalın hangi uyumluluk protokolünü kullandığını belirtir.',
    usage: 'Çoğu ağ geçidi için OpenAI Uyumlu uygundur. Resmî Gemini, Anthropic ve DeepSeek kendi protokollerini kullanabilir.',
    valueNotes: [
      'Protokol, model önekinin düzenlenmesini, bağlantı denemelerini ve model keşfini etkiler.',
    ],
    impact: [
      'İstek uyarlamasını, model adının çözümlenmesini ve çalışma sırasındaki model seçimini etkiler.',
    ],
    notes: [
      'Protokol, Base URL ve API anahtarı aynı servise ait olmalıdır.',
    ],
  },
  'settings.llm_channel.api_surface': {
    title: 'API Yüzeyi',
    summary: 'Kanalın Chat Completions mı, Responses API mi çağıracağını seçer.',
    usage: 'Uyumlu servislerin çoğunda varsayılanı koruyun. Responses\'ı yalnızca model bunu gerektiriyorsa seçin.',
    valueNotes: [
      'Bir kanaldaki bütün modeller aynı API yüzeyini kullanır. Aynı yönlendirme adı da kanallar arasında farklı yüzeylerle kullanılamaz; ikisi de gerekiyorsa farklı adlar verin.',
    ],
    impact: [
      'Bağlantı denemelerinin, analizin, Ajan\'ın, akış çıktısının ve araç çağrılarının kullandığı gerçek adresi etkiler.',
    ],
    notes: [
      'Responses şu anda OpenAI Uyumlu protokolünü gerektirir ve modellerde anthropic/, gemini/ veya xai/ gibi başka LiteLLM sağlayıcı önekleri açıkça kullanılamaz. Hatadan sonra kendiliğinden yüzey değiştirmez.',
    ],
  },
  'settings.llm_channel.base_url': {
    title: 'Base URL',
    summary: 'Bu kanalın kök adresi.',
    usage: 'OpenAI uyumlu servisler genellikle /v1 içeren bir adres kullanır. Bazı resmî SDK kanallarında boş bırakılabilir.',
    valueNotes: [
      'Sağlayıcı ön ayarları yalnızca yol gösterir; gerçek erişim hesaba, bölgeye ve sağlayıcının API\'lerine bağlıdır.',
    ],
    impact: [
      'Bağlantı denemelerini, model keşfini ve bu kanaldan yapılan bütün çağrıları etkiler.',
    ],
    notes: [
      'Bir sağlayıcının anahtarını başka bir sağlayıcının Base URL\'siyle kullanmayın.',
    ],
  },
  'settings.llm_channel.api_key': {
    title: 'API Anahtarı',
    summary: 'Bu kanalın kullandığı erişim anahtarı.',
    usage: 'Tek anahtarı doğrudan, birden fazla anahtarı virgülle ayırarak girin.',
    valueNotes: [
      'Ollama gibi kimlik doğrulaması olmayan yerel servislerde boş bırakılabilir.',
    ],
    impact: [
      'Bağlantı denemelerini, model keşfini, çalışma sırasındaki çağrıları ve anahtar dönüşümünü etkiler.',
    ],
    notes: [
      'Gerçek anahtarları ekran görüntülerinde, günlüklerde veya issue\'larda paylaşmayın.',
    ],
  },
  'settings.llm_channel.models': {
    title: 'Kanal Modelleri',
    summary: 'Çalışma sırasında seçilebilecek modelleri tanımlar.',
    usage: '/models destekleniyorsa model keşfini kullanın veya model adlarını virgülle ayırarak elle girin.',
    valueNotes: [
      'Ana, Ajan, Vision ve yedek model seçenekleri bu listeden gelir.',
    ],
    impact: [
      'Seçilebilecek modelleri, eski modellerin temizlenmesini ve yönlendirmeyi etkiler.',
    ],
    notes: [
      'Gerçek erişim yine de sağlayıcı izinlerine ve çalışma denemelerine bağlıdır.',
    ],
  },
  'settings.llm_channel.capability_checks': {
    title: 'Çalışma Zamanı Yetenek Testi',
    summary: 'Geçerli kanal modelinin JSON, araç, akış veya görsel desteğini elle denetler.',
    usage: 'Yetenekleri seçip denetimi başlatın. Gerçek LLM istekleri gönderilir.',
    valueNotes: [
      'Birden fazla denetim 20-40 saniye sürebilir ve kotanızı kullanabilir.',
    ],
    impact: [
      'Yalnızca sayfadaki teşhisi etkiler; kayıtlı ayarları değiştirmez.',
    ],
    notes: [
      'Yetenek etiketleri ipucudur; kesin sonucu çalışma denetimleri ve gerçek çağrılar verir.',
    ],
  },
  'settings.llm_channel.temperature': {
    title: 'Sıcaklık (Temperature)',
    summary: 'Çalışma sırasında bütün modeller için geçerli örnekleme sıcaklığı.',
    usage: 'Kaydırıcı 0 ile 2 arasındadır. Düşük değer daha tutarlı, yüksek değer daha rastgele sonuç verir.',
    valueNotes: [
      'Kaydetmek LLM_TEMPERATURE değerini yazar.',
    ],
    impact: [
      'Normal analizi, Ajan çıktısını ve raporları etkiler.',
    ],
    notes: [
      'Yapılandırılmış çıktı kararsızsa önce bunu düşürün.',
    ],
  },
  'settings.llm_channel.primary_model': {
    title: 'Ana Model',
    summary: 'Normal analiz için varsayılan çalışma modeli.',
    usage: 'Etkin kanal modellerinden seçin. Otomatik, ilk uygun modeli kullanır.',
    valueNotes: [
      'Kaydetmek LITELLM_MODEL değerini yazar.',
    ],
    impact: [
      'Hisse analizini, piyasa özetini ve varsayılan rapor üretimini etkiler.',
    ],
    notes: [
      'Erişilemeyen yönetilen sağlayıcı modelleri kaydederken temizlenebilir.',
    ],
  },
  'settings.llm_channel.agent_primary_model': {
    title: 'Ajan Ana Modeli',
    summary: 'Ajan akışları için ayrı ana model.',
    usage: 'Ayrı bir model seçin veya normal ana modelin kendiliğinden kullanılmasına izin verin.',
    valueNotes: [
      'Kaydetmek AGENT_LITELLM_MODEL değerini yazar.',
    ],
    impact: [
      'Ajan sohbetini, strateji akışlarını ve araç çağrılarını etkiler.',
    ],
    notes: [
      'Daha güçlü bir Ajan modeli maliyeti ve gecikmeyi de artırabilir.',
    ],
  },
  'settings.llm_channel.fallback_models': {
    title: 'Yedek Modeller',
    summary: 'Ana model başarısız olduğunda kullanılan modeller.',
    usage: 'Bir veya daha fazla model işaretleyin. Ana model yedeklere tekrar eklenmez.',
    valueNotes: [
      'Kaydetmek LITELLM_FALLBACK_MODELS değerini yazar.',
    ],
    impact: [
      'LLM hatalarından kurtulmayı ve sağlayıcılar arası davranışı etkiler.',
    ],
    notes: [
      'Yedek modelleri önce bağlantı denemesiyle veya gerçek çağrıyla doğrulayın.',
    ],
  },
  'settings.llm_channel.vision_model': {
    title: 'Vision Modeli',
    summary: 'Görsel veya ekran görüntüsü girdileri için kullanılan model.',
    usage: 'Görsel girdiyi destekleyen bir model seçin veya otomatik Vision varsayılanını kullanın.',
    valueNotes: [
      'Kaydetmek VISION_MODEL değerini yazar.',
    ],
    impact: [
      'Ekran görüntüsünden veri çıkarmayı ve görsel analizi etkiler.',
    ],
    notes: [
      'Yalnızca metin destekleyen modeller görseli desteklemeyebilir; yetenek denetimiyle doğrulayın.',
    ],
  },
};
