import { useState, useEffect } from 'react';
import { Card, CardContent } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { getClinicInfo } from '../lib/api';
import { Phone, Mail, MapPin, Clock, ExternalLink } from 'lucide-react';

export default function ContactPage() {
  const [clinicInfo, setClinicInfo] = useState(null);

  useEffect(() => {
    const loadInfo = async () => {
      try {
        const data = await getClinicInfo();
        setClinicInfo(data);
      } catch (error) {
        console.error('Error loading clinic info:', error);
      }
    };
    loadInfo();
  }, []);

  const info = clinicInfo || {
    name: 'PodoclinicAM',
    address: 'Imán, Miguel Hidalgo, 43998 Cd Sahagún, Hgo.',
    phone: '+52 1 595 108 9300',
    email: 'danielortegalozano@gmail.com',
    description: 'Clínica especializada en podología y cuidado de los pies'
  };

  const mapUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(info.address)}`;

  return (
    <div className="min-h-screen bg-background py-12" data-testid="contact-page">
      <div className="max-w-5xl mx-auto px-4">
        <div className="text-center mb-12">
          <h1 className="font-heading text-4xl md:text-5xl font-bold text-foreground mb-4">
            Contacto
          </h1>
          <p className="text-muted-foreground text-lg max-w-2xl mx-auto">
            {info.description}
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          {/* Contact Info */}
          <div className="space-y-6">
            <Card className="border border-border">
              <CardContent className="p-6">
                <h2 className="font-heading text-xl font-semibold mb-6">Información de Contacto</h2>
                <div className="space-y-5">
                  <a
                    href={`tel:${info.phone.replace(/\s/g, '')}`}
                    className="flex items-start gap-4 group"
                    data-testid="contact-phone"
                  >
                    <div className="w-10 h-10 bg-primary/10 rounded-xl flex items-center justify-center flex-shrink-0 group-hover:bg-primary/20 transition-colors">
                      <Phone className="w-5 h-5 text-primary" />
                    </div>
                    <div>
                      <p className="text-sm text-muted-foreground">Teléfono</p>
                      <p className="font-medium text-foreground group-hover:text-primary transition-colors">
                        {info.phone}
                      </p>
                    </div>
                  </a>

                  <a
                    href={`mailto:${info.email}`}
                    className="flex items-start gap-4 group"
                    data-testid="contact-email"
                  >
                    <div className="w-10 h-10 bg-primary/10 rounded-xl flex items-center justify-center flex-shrink-0 group-hover:bg-primary/20 transition-colors">
                      <Mail className="w-5 h-5 text-primary" />
                    </div>
                    <div>
                      <p className="text-sm text-muted-foreground">Email</p>
                      <p className="font-medium text-foreground group-hover:text-primary transition-colors">
                        {info.email}
                      </p>
                    </div>
                  </a>

                  <a
                    href={mapUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-start gap-4 group"
                    data-testid="contact-address"
                  >
                    <div className="w-10 h-10 bg-primary/10 rounded-xl flex items-center justify-center flex-shrink-0 group-hover:bg-primary/20 transition-colors">
                      <MapPin className="w-5 h-5 text-primary" />
                    </div>
                    <div>
                      <p className="text-sm text-muted-foreground">Dirección</p>
                      <p className="font-medium text-foreground group-hover:text-primary transition-colors">
                        {info.address}
                      </p>
                    </div>
                  </a>
                </div>
              </CardContent>
            </Card>

            <Card className="border border-border">
              <CardContent className="p-6">
                <h2 className="font-heading text-xl font-semibold mb-6 flex items-center gap-2">
                  <Clock className="w-5 h-5 text-primary" />
                  Horarios de Atención
                </h2>
                <div className="space-y-3">
                  <div className="flex justify-between items-center py-2 border-b border-border">
                    <span className="text-foreground">Lunes a Viernes</span>
                    <span className="text-muted-foreground">9:00 AM - 5:00 PM</span>
                  </div>
                  <div className="flex justify-between items-center py-2 border-b border-border">
                    <span className="text-foreground">Hora de comida</span>
                    <span className="text-muted-foreground">2:00 PM - 3:00 PM</span>
                  </div>
                  <div className="flex justify-between items-center py-2">
                    <span className="text-foreground">Sábado y Domingo</span>
                    <span className="text-accent">Cerrado</span>
                  </div>
                </div>
              </CardContent>
            </Card>

            <Button
              asChild
              className="w-full rounded-full gap-2"
              data-testid="open-maps-btn"
            >
              <a href={mapUrl} target="_blank" rel="noopener noreferrer">
                <MapPin className="w-4 h-4" />
                Ver en Google Maps
                <ExternalLink className="w-4 h-4" />
              </a>
            </Button>
          </div>

          {/* Map Embed */}
          <Card className="border border-border overflow-hidden h-[500px]">
            <iframe
              title="Ubicación de PodoclinicAM"
              src={`https://www.google.com/maps/embed/v1/place?key=AIzaSyBFw0Qbyq9zTFTd-tUY6dZWTgaQzuU17R8&q=${encodeURIComponent(info.address)}&zoom=15`}
              width="100%"
              height="100%"
              style={{ border: 0 }}
              allowFullScreen
              loading="lazy"
              referrerPolicy="no-referrer-when-downgrade"
              data-testid="google-map"
            />
          </Card>
        </div>
      </div>
    </div>
  );
}
