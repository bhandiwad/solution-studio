import {LoaderCircle} from 'lucide-react';

export default function PanelLoading(){
 return <div className="ntt-empty" role="status" aria-label="Loading view"><LoaderCircle size={24} className="ntt-spin"/></div>;
}
