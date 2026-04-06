import { Link } from 'react-router-dom';
import { Button } from '../components/ui/button';
import { Card, CardContent } from '../components/ui/card';
import { StarRating } from '../components/StarRating';
import { Calendar, Clock, Shield, Heart, ArrowRight, CheckCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { getProducts, getReviews, getClinicInfo } from '../lib/api';

const HERO_IMAGE = "https://images.unsplash.com/photo-1758654859934-2a03792260a0?crop=entropy&cs=srgb&fm=jpg&ixid=M3w3NTY2Njd8MHwxfHNlYXJjaHwxfHxwb2RpYXRyaXN0JTIwZm9vdCUyMGNsaW5pYyUyMHBhdGllbnR8ZW58MHx8fHwxNzc1NDgwNzE2fDA&ixlib=rb-4.1.0&q=85&w=1200";
const CLINIC_IMAGE = "https://images.unsplash.com/photo-1648775507324-b48dd3791fa5?crop=entropy&cs=srgb&fm=jpg&ixid=M3w4NjA2MjJ8MHwxfHNlYXJjaHwyfHxtb2Rlcm4lMjBjbGluaWMlMjByZWNlcHRpb24lMjBsaWdodCUyMHdvb2QlMjBwbGFudHN8ZW58MHx8fHwxNzc1NDgwNzE2fDA&ixlib=rb-4.1.0&q=85&w=800";

export default function HomePage() {
  const [products, setProducts] = useState([]);
  const [reviews, setReviews] = useState([]);
  const [clinicInfo, setClinicInfo] = useState(null);

  useEffect(() => {
    const loadData = async () => {
      try {
        const [productsData, reviewsData, clinicData] = await Promise.all([
          getProducts(),
          getReviews(),
          getClinicInfo()
        ]);
        setProducts(productsData.slice(0, 3));
        setReviews(reviewsData.slice(0, 3));
        setClinicInfo(clinicData);
      } catch (error) {
        console.error('Error loading data:', error);
      }
    };
    loadData();
  }, []);

  const features = [
    { icon: Shield, title: 'Profesionalismo', desc: 'Personal certificado y capacitado' },
    { icon: Heart, title: 'Cuidado Integral', desc: 'Atención personalizada para cada paciente' },
    { icon: Clock, title: 'Puntualidad', desc: 'Respetamos tu tiempo' },
    { icon: Calendar, title: 'Flexibilidad', desc: 'Horarios que se adaptan a ti' },
  ];

  const services = [
    'Tratamiento de uñas encarnadas',
    'Cuidado de callos y durezas',
    'Tratamiento de hongos',
    'Podología deportiva',
    'Cuidado del pie diabético',
    'Plantillas personalizadas',
  ];

  return (
    <div className="min-h-screen" data-testid="home-page">
      {/* Hero Section */}
      <section className="relative overflow-hidden bg-gradient-to-br from-sage-50 to-background" data-testid="hero-section">
        <div className="max-w-7xl mx-auto px-4 py-16 md:py-24">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 items-center">
            <div className="space-y-6 animate-fadeIn">
              <div className="inline-flex items-center gap-2 bg-primary/10 text-primary px-4 py-2 rounded-full text-sm font-medium">
                <CheckCircle className="w-4 h-4" />
                Especialistas en Podología
              </div>
              <h1 className="font-heading text-4xl sm:text-5xl lg:text-6xl font-bold text-foreground tracking-tight leading-tight">
                Cuidamos la salud de{' '}
                <span className="text-primary">tus pies</span>
              </h1>
              <p className="text-lg text-muted-foreground leading-relaxed max-w-lg">
                En PodoclinicAM brindamos atención profesional y personalizada para el cuidado integral de tus pies. Tu bienestar es nuestra prioridad.
              </p>
              <div className="flex flex-wrap gap-4 pt-2">
                <Link to="/agendar">
                  <Button size="lg" className="rounded-full text-base px-8 gap-2" data-testid="hero-book-btn">
                    Agendar Cita
                    <ArrowRight className="w-4 h-4" />
                  </Button>
                </Link>
                <Link to="/productos">
                  <Button variant="outline" size="lg" className="rounded-full text-base px-8" data-testid="hero-services-btn">
                    Ver Servicios
                  </Button>
                </Link>
              </div>
            </div>
            <div className="relative">
              <div className="absolute inset-0 bg-primary/20 rounded-3xl transform rotate-3"></div>
              <img
                src={HERO_IMAGE}
                alt="Podología profesional"
                className="relative rounded-3xl shadow-ambient-lg w-full h-[400px] object-cover"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Features Section */}
      <section className="py-16 bg-white" data-testid="features-section">
        <div className="max-w-7xl mx-auto px-4">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-6">
            {features.map((feature, index) => (
              <Card key={index} className="border border-border p-6 text-center card-hover">
                <CardContent className="p-0 space-y-3">
                  <div className="w-12 h-12 mx-auto bg-primary/10 rounded-xl flex items-center justify-center">
                    <feature.icon className="w-6 h-6 text-primary" />
                  </div>
                  <h3 className="font-heading font-semibold text-foreground">{feature.title}</h3>
                  <p className="text-sm text-muted-foreground">{feature.desc}</p>
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      </section>

      {/* Services Section */}
      <section className="py-16 bg-sage-50/50" data-testid="services-section">
        <div className="max-w-7xl mx-auto px-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 items-center">
            <div>
              <h2 className="font-heading text-3xl md:text-4xl font-bold text-foreground mb-6">
                Nuestros Servicios
              </h2>
              <p className="text-muted-foreground mb-8">
                Ofrecemos una amplia gama de tratamientos podológicos para cuidar la salud de tus pies.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                {services.map((service, index) => (
                  <div key={index} className="flex items-center gap-3 bg-white p-4 rounded-xl border border-border">
                    <CheckCircle className="w-5 h-5 text-success flex-shrink-0" />
                    <span className="text-foreground">{service}</span>
                  </div>
                ))}
              </div>
              <div className="mt-8">
                <Link to="/productos">
                  <Button variant="outline" className="rounded-full gap-2">
                    Ver todos los servicios
                    <ArrowRight className="w-4 h-4" />
                  </Button>
                </Link>
              </div>
            </div>
            <div>
              <img
                src={CLINIC_IMAGE}
                alt="Interior de la clínica"
                className="rounded-3xl shadow-ambient w-full h-[400px] object-cover"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Products Preview */}
      {products.length > 0 && (
        <section className="py-16 bg-white" data-testid="products-preview">
          <div className="max-w-7xl mx-auto px-4">
            <div className="text-center mb-12">
              <h2 className="font-heading text-3xl md:text-4xl font-bold text-foreground mb-4">
                Servicios Destacados
              </h2>
              <p className="text-muted-foreground max-w-2xl mx-auto">
                Conoce algunos de nuestros tratamientos más solicitados
              </p>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              {products.map((product) => (
                <Card key={product.id} className="border border-border overflow-hidden card-hover" data-testid={`product-card-${product.id}`}>
                  {product.image_url && (
                    <img
                      src={`${process.env.REACT_APP_BACKEND_URL}${product.image_url}`}
                      alt={product.name}
                      className="w-full h-48 object-cover"
                    />
                  )}
                  {!product.image_url && (
                    <div className="w-full h-48 bg-sage-100 flex items-center justify-center">
                      <span className="text-sage-400 text-sm">Sin imagen</span>
                    </div>
                  )}
                  <CardContent className="p-6">
                    <h3 className="font-heading font-semibold text-lg mb-2">{product.name}</h3>
                    <p className="text-muted-foreground text-sm mb-4 line-clamp-2">{product.description}</p>
                    <div className="flex items-center justify-between">
                      <span className="text-xl font-bold text-primary">${product.price.toFixed(2)}</span>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
            <div className="text-center mt-8">
              <Link to="/productos">
                <Button className="rounded-full gap-2">
                  Ver todos los servicios
                  <ArrowRight className="w-4 h-4" />
                </Button>
              </Link>
            </div>
          </div>
        </section>
      )}

      {/* Reviews Preview */}
      {reviews.length > 0 && (
        <section className="py-16 bg-sage-50/50" data-testid="reviews-preview">
          <div className="max-w-7xl mx-auto px-4">
            <div className="text-center mb-12">
              <h2 className="font-heading text-3xl md:text-4xl font-bold text-foreground mb-4">
                Lo que dicen nuestros pacientes
              </h2>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              {reviews.map((review) => (
                <Card key={review.id} className="border border-border p-6" data-testid={`review-card-${review.id}`}>
                  <CardContent className="p-0 space-y-4">
                    <StarRating rating={review.rating} />
                    <p className="text-foreground italic">"{review.comment}"</p>
                    <p className="text-sm text-muted-foreground font-medium">— {review.patient_name}</p>
                  </CardContent>
                </Card>
              ))}
            </div>
            <div className="text-center mt-8">
              <Link to="/resenas">
                <Button variant="outline" className="rounded-full gap-2">
                  Ver todas las reseñas
                  <ArrowRight className="w-4 h-4" />
                </Button>
              </Link>
            </div>
          </div>
        </section>
      )}

      {/* CTA Section */}
      <section className="py-16 bg-primary" data-testid="cta-section">
        <div className="max-w-4xl mx-auto px-4 text-center">
          <h2 className="font-heading text-3xl md:text-4xl font-bold text-primary-foreground mb-4">
            ¿Listo para cuidar tus pies?
          </h2>
          <p className="text-primary-foreground/80 text-lg mb-8">
            Agenda tu cita hoy y da el primer paso hacia el bienestar de tus pies.
          </p>
          <Link to="/agendar">
            <Button size="lg" variant="secondary" className="rounded-full text-base px-8 gap-2 bg-white text-primary hover:bg-white/90" data-testid="cta-book-btn">
              Agendar Cita Ahora
              <ArrowRight className="w-4 h-4" />
            </Button>
          </Link>
        </div>
      </section>

      {/* Contact Info */}
      <section className="py-16 bg-white" data-testid="contact-section">
        <div className="max-w-7xl mx-auto px-4">
          <div className="text-center mb-12">
            <h2 className="font-heading text-3xl md:text-4xl font-bold text-foreground mb-4">
              Encuéntranos
            </h2>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-8">
            <Card className="border border-border p-8">
              <CardContent className="p-0 space-y-4">
                <h3 className="font-heading text-xl font-semibold">Información de Contacto</h3>
                <div className="space-y-3 text-muted-foreground">
                  <p><strong className="text-foreground">Dirección:</strong> {clinicInfo?.address || 'Imán, Miguel Hidalgo, 43998 Cd Sahagún, Hgo.'}</p>
                  <p><strong className="text-foreground">Teléfono:</strong> {clinicInfo?.phone || '+52 1 595 108 9300'}</p>
                  <p><strong className="text-foreground">Email:</strong> {clinicInfo?.email || 'danielortegalozano@gmail.com'}</p>
                </div>
              </CardContent>
            </Card>
            <Card className="border border-border p-8">
              <CardContent className="p-0 space-y-4">
                <h3 className="font-heading text-xl font-semibold">Horarios de Atención</h3>
                <div className="space-y-3 text-muted-foreground">
                  <p><strong className="text-foreground">Lunes a Viernes:</strong> 9:00 AM - 5:00 PM</p>
                  <p><strong className="text-foreground">Hora de comida:</strong> 2:00 PM - 3:00 PM</p>
                  <p><strong className="text-foreground">Sábado y Domingo:</strong> Cerrado</p>
                </div>
              </CardContent>
            </Card>
          </div>
        </div>
      </section>
    </div>
  );
}
