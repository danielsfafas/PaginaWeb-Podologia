import { useState, useEffect } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Label } from '../components/ui/label';
import { Checkbox } from '../components/ui/checkbox';
import { Calendar } from '../components/ui/calendar';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '../components/ui/dialog';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '../components/ui/table';
import { getSchedule, updateSchedule, getCalendarExceptions, createCalendarException, deleteCalendarException } from '../lib/api';
import { toast } from 'sonner';
import { Clock, CalendarDays, Plus, Trash2, Save } from 'lucide-react';
import { format } from 'date-fns';
import { es } from 'date-fns/locale';

const DAYS_OF_WEEK = [
  { id: 1, name: 'Lunes' },
  { id: 2, name: 'Martes' },
  { id: 3, name: 'Miércoles' },
  { id: 4, name: 'Jueves' },
  { id: 5, name: 'Viernes' },
  { id: 6, name: 'Sábado' },
  { id: 7, name: 'Domingo' }
];

export default function AdminSchedule() {
  const [schedule, setSchedule] = useState({
    opening_time: '09:00',
    closing_time: '17:00',
    lunch_start: '14:00',
    lunch_end: '15:00',
    working_days: [1, 2, 3, 4, 5],
    appointment_duration: 30
  });
  const [exceptions, setExceptions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [newException, setNewException] = useState({
    date: null,
    reason: ''
  });

  useEffect(() => {
    loadData();
  }, []);

  const loadData = async () => {
    try {
      const [scheduleData, exceptionsData] = await Promise.all([
        getSchedule(),
        getCalendarExceptions()
      ]);
      setSchedule(scheduleData);
      setExceptions(exceptionsData);
    } catch (error) {
      toast.error('Error al cargar configuración');
    } finally {
      setLoading(false);
    }
  };

  const handleScheduleChange = (field, value) => {
    setSchedule(prev => ({ ...prev, [field]: value }));
  };

  const handleDayToggle = (dayId) => {
    setSchedule(prev => {
      const days = prev.working_days.includes(dayId)
        ? prev.working_days.filter(d => d !== dayId)
        : [...prev.working_days, dayId].sort((a, b) => a - b);
      return { ...prev, working_days: days };
    });
  };

  const handleSaveSchedule = async () => {
    setSaving(true);
    try {
      await updateSchedule(schedule);
      toast.success('Horarios actualizados');
    } catch (error) {
      toast.error('Error al guardar horarios');
    } finally {
      setSaving(false);
    }
  };

  const handleAddException = async () => {
    if (!newException.date || !newException.reason) {
      toast.error('Completa todos los campos');
      return;
    }
    try {
      await createCalendarException({
        date: format(newException.date, 'yyyy-MM-dd'),
        reason: newException.reason,
        is_closed: true
      });
      toast.success('Excepción agregada');
      setDialogOpen(false);
      setNewException({ date: null, reason: '' });
      loadData();
    } catch (error) {
      toast.error('Error al agregar excepción');
    }
  };

  const handleDeleteException = async (id) => {
    if (!window.confirm('¿Eliminar esta excepción?')) return;
    try {
      await deleteCalendarException(id);
      toast.success('Excepción eliminada');
      loadData();
    } catch (error) {
      toast.error('Error al eliminar excepción');
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-pulse text-muted-foreground">Cargando configuración...</div>
      </div>
    );
  }

  return (
    <div data-testid="admin-schedule">
      <div className="mb-8">
        <h1 className="font-heading text-3xl font-bold text-foreground">Horarios</h1>
        <p className="text-muted-foreground">Configura los horarios del consultorio</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Schedule Configuration */}
        <Card className="border border-border">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Clock className="w-5 h-5 text-primary" />
              Horarios de Atención
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-6">
            <div className="grid grid-cols-2 gap-4">
              <div>
                <Label htmlFor="opening_time">Hora de apertura</Label>
                <Input
                  id="opening_time"
                  type="time"
                  value={schedule.opening_time}
                  onChange={(e) => handleScheduleChange('opening_time', e.target.value)}
                  className="h-11 mt-1"
                  data-testid="input-opening-time"
                />
              </div>
              <div>
                <Label htmlFor="closing_time">Hora de cierre</Label>
                <Input
                  id="closing_time"
                  type="time"
                  value={schedule.closing_time}
                  onChange={(e) => handleScheduleChange('closing_time', e.target.value)}
                  className="h-11 mt-1"
                  data-testid="input-closing-time"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <Label htmlFor="lunch_start">Inicio de comida</Label>
                <Input
                  id="lunch_start"
                  type="time"
                  value={schedule.lunch_start}
                  onChange={(e) => handleScheduleChange('lunch_start', e.target.value)}
                  className="h-11 mt-1"
                  data-testid="input-lunch-start"
                />
              </div>
              <div>
                <Label htmlFor="lunch_end">Fin de comida</Label>
                <Input
                  id="lunch_end"
                  type="time"
                  value={schedule.lunch_end}
                  onChange={(e) => handleScheduleChange('lunch_end', e.target.value)}
                  className="h-11 mt-1"
                  data-testid="input-lunch-end"
                />
              </div>
            </div>

            <div>
              <Label htmlFor="appointment_duration">Duración de cita (minutos)</Label>
              <Input
                id="appointment_duration"
                type="number"
                min="15"
                step="15"
                value={schedule.appointment_duration}
                onChange={(e) => handleScheduleChange('appointment_duration', parseInt(e.target.value))}
                className="h-11 mt-1 w-32"
                data-testid="input-duration"
              />
            </div>

            <div>
              <Label className="mb-3 block">Días laborables</Label>
              <div className="grid grid-cols-2 gap-2">
                {DAYS_OF_WEEK.map((day) => (
                  <label
                    key={day.id}
                    className="flex items-center gap-2 p-3 bg-sage-50 rounded-lg cursor-pointer hover:bg-sage-100 transition-colors"
                  >
                    <Checkbox
                      checked={schedule.working_days.includes(day.id)}
                      onCheckedChange={() => handleDayToggle(day.id)}
                      data-testid={`checkbox-day-${day.id}`}
                    />
                    <span className="text-sm">{day.name}</span>
                  </label>
                ))}
              </div>
            </div>

            <Button
              onClick={handleSaveSchedule}
              className="w-full rounded-full gap-2"
              disabled={saving}
              data-testid="save-schedule-btn"
            >
              <Save className="w-4 h-4" />
              {saving ? 'Guardando...' : 'Guardar Horarios'}
            </Button>
          </CardContent>
        </Card>

        {/* Calendar Exceptions */}
        <Card className="border border-border">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="flex items-center gap-2">
              <CalendarDays className="w-5 h-5 text-primary" />
              Excepciones del Calendario
            </CardTitle>
            <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
              <DialogTrigger asChild>
                <Button size="sm" className="rounded-full gap-1" data-testid="add-exception-btn">
                  <Plus className="w-4 h-4" />
                  Agregar
                </Button>
              </DialogTrigger>
              <DialogContent>
                <DialogHeader>
                  <DialogTitle>Agregar Día de Cierre</DialogTitle>
                </DialogHeader>
                <div className="space-y-4">
                  <div>
                    <Label>Fecha</Label>
                    <Calendar
                      mode="single"
                      selected={newException.date}
                      onSelect={(date) => setNewException(prev => ({ ...prev, date }))}
                      fromDate={new Date()}
                      locale={es}
                      className="rounded-lg border mt-2"
                      data-testid="exception-calendar"
                    />
                  </div>
                  <div>
                    <Label htmlFor="exception_reason">Motivo</Label>
                    <Input
                      id="exception_reason"
                      value={newException.reason}
                      onChange={(e) => setNewException(prev => ({ ...prev, reason: e.target.value }))}
                      placeholder="Ej: Día festivo, Vacaciones"
                      className="h-11 mt-1"
                      data-testid="exception-reason-input"
                    />
                  </div>
                  <Button
                    onClick={handleAddException}
                    className="w-full rounded-full"
                    data-testid="save-exception-btn"
                  >
                    Agregar Excepción
                  </Button>
                </div>
              </DialogContent>
            </Dialog>
          </CardHeader>
          <CardContent>
            {exceptions.length === 0 ? (
              <div className="text-center py-8 text-muted-foreground">
                <CalendarDays className="w-12 h-12 mx-auto mb-2 opacity-50" />
                <p>No hay excepciones configuradas</p>
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Fecha</TableHead>
                    <TableHead>Motivo</TableHead>
                    <TableHead className="w-12"></TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {exceptions.map((exception) => (
                    <TableRow key={exception.id} data-testid={`exception-row-${exception.id}`}>
                      <TableCell>
                        {format(new Date(exception.date), "d MMM yyyy", { locale: es })}
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {exception.reason}
                      </TableCell>
                      <TableCell>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="text-accent hover:text-accent"
                          onClick={() => handleDeleteException(exception.id)}
                          data-testid={`delete-exception-${exception.id}`}
                        >
                          <Trash2 className="w-4 h-4" />
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
